package br.com.botmusica.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.atomic.AtomicBoolean

class BotService : Service() {
    private var wakeLock: PowerManager.WakeLock? = null
    private val stopRequested = AtomicBoolean(false)

    override fun onCreate() {
        super.onCreate()
        createChannel()
        // O backend é um servidor local, não mídia: no Android 14+ o tipo precisa ser explícito.
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, notification("Iniciando o mecanismo local…"),
                android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(NOTIF_ID, notification("Iniciando o mecanismo local…"))
        }
        acquireWakeLock()
        Thread {
            try {
                if (stopRequested.get()) return@Thread
                // O backend decifra os downloads: a chave do Keystore tem de existir antes
                // de o Python subir (o serviço pode iniciar sem a tela do app aberta).
                runCatching { MusicVault.garantirChave() }
                    .onFailure { android.util.Log.e("VYBE", "Cofre indisponível", it) }
                copyAssets("bot-musica", File(filesDir, "bot-musica"))
                ServidorLocal.carregar(this)
                val porta = ServidorLocal.escolher(this)
                if (stopRequested.get()) return@Thread
                if (!Python.isStarted()) Python.start(AndroidPlatform(this))
                if (stopRequested.get()) return@Thread
                Python.getInstance()
                    .getModule("app")
                    .callAttr("start", File(filesDir, "bot-musica").absolutePath, porta)
                if (stopRequested.get()) {
                    requestPythonStop()
                    return@Thread
                }
                val backendOk = waitForBackend(25_000L)
                if (!stopRequested.get()) {
                    updateNotification(if (backendOk) "Ativo neste celular" else "Backend não respondeu. Abra o VYBE para tentar novamente.")
                }
            } catch (e: Exception) {
                updateNotification("Erro ao iniciar: ${e.message ?: "verifique os arquivos"}")
                android.util.Log.e("VYBE", "Falha ao iniciar Python", e)
            }
        }.start()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopRequested.set(true)
                requestPythonStop()
                releaseWakeLock()
                stopForeground(true) // compatível com Android 7.1+
                stopSelf()
                return START_NOT_STICKY
            }
        }
        return START_STICKY
    }

    private fun waitForBackend(timeoutMs: Long): Boolean {
        val deadline = System.currentTimeMillis() + timeoutMs
        while (System.currentTimeMillis() < deadline && !stopRequested.get()) {
            try {
                val conn = (URL(ServidorLocal.url("/health")).openConnection() as HttpURLConnection)
                conn.requestMethod = "GET"
                conn.connectTimeout = 900
                conn.readTimeout = 900
                val ok = conn.responseCode in 200..299
                conn.disconnect()
                if (ok) return true
            } catch (_: Exception) { }
            try { Thread.sleep(650) } catch (_: InterruptedException) { return false }
        }
        return false
    }


    private fun acquireWakeLock() {
        try {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "VYBE::bot").apply {
                setReferenceCounted(false)
                // Sem prazo: a expiração em 12 h derrubava a reprodução de quem ouve o dia todo.
                // O serviço é encerrado (e a trava solta) pelo botão "Parar".
                acquire()
            }
        } catch (e: Exception) {
            android.util.Log.w("VYBE", "WakeLock indisponível", e)
        }
    }

    /** A ponte Python pode aguardar o GIL; nunca bloqueia a thread principal do serviço. */
    private fun requestPythonStop() {
        if (!Python.isStarted()) return
        Thread {
            try {
                if (Python.isStarted()) {
                    Python.getInstance().getModule("app").callAttr("stop")
                }
            } catch (e: Exception) {
                android.util.Log.w("VYBE", "Não foi possível solicitar a parada do backend", e)
            }
        }.start()
    }

    private fun releaseWakeLock() {
        try {
            wakeLock?.let { if (it.isHeld) it.release() }
        } catch (_: Exception) {
        }
        wakeLock = null
    }

    private fun copyAssets(assetPath: String, destination: File) {
        destination.mkdirs()
        val children = assets.list(assetPath) ?: emptyArray()
        for (child in children) {
            val childAsset = "$assetPath/$child"
            val out = File(destination, child)
            val nested = assets.list(childAsset) ?: emptyArray()
            if (nested.isNotEmpty()) {
                copyAssets(childAsset, out)
            } else {
                assets.open(childAsset).use { input ->
                    out.outputStream().use { output -> input.copyTo(output) }
                }
            }
        }
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID, "VYBE em execução",
                NotificationManager.IMPORTANCE_LOW
            )
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }


    private fun notification(message: String): Notification {
        val openApp = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val stop = PendingIntent.getService(
            this, 1,
            Intent(this, BotService::class.java).setAction(ACTION_STOP),
            pendingIntentFlags()
        )
        val stopAction = Notification.Action.Builder(
            Icon.createWithResource(this, R.drawable.ic_stat_vybe), "Parar", stop
        ).build()
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            Notification.Builder(this, CHANNEL_ID)
        else Notification.Builder(this)
        return builder.setContentTitle("VYBE")
            .setContentText(message)
            .setSmallIcon(R.drawable.ic_stat_vybe)
            .setContentIntent(openApp)
            // Anterior/Play/Próxima agora vivem na notificação de mídia do PlaybackService.
            .setCategory(Notification.CATEGORY_SERVICE)
            .addAction(stopAction)
            .setOngoing(true)
            .build()
    }

    private fun pendingIntentFlags(): Int {
        return PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= 23) PendingIntent.FLAG_IMMUTABLE else 0)
    }

    private fun updateNotification(message: String) {
        getSystemService(NotificationManager::class.java).notify(NOTIF_ID, notification(message))
    }

    override fun onDestroy() {
        stopRequested.set(true)
        requestPythonStop()
        releaseWakeLock()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        private const val CHANNEL_ID = "bot_musica_local"
        private const val NOTIF_ID = 42
        private const val ACTION_STOP = "br.com.botmusica.app.STOP"
        private const val ACTION_PREVIOUS = "br.com.botmusica.app.NOTIF_PREVIOUS"
        private const val ACTION_TOGGLE = "br.com.botmusica.app.NOTIF_TOGGLE"
        private const val ACTION_NEXT = "br.com.botmusica.app.NOTIF_NEXT"
    }
}
