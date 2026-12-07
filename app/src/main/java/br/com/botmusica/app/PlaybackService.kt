package br.com.botmusica.app

import android.app.PendingIntent
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import androidx.core.content.ContextCompat
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.DefaultMediaNotificationProvider
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService

/**
 * Player nativo do VYBE: o áudio deixou de tocar no WebView e passou a ser do ExoPlayer.
 * Isso dá notificação com capa e controles, tela de bloqueio, fone/Bluetooth, Android Auto
 * e painel de mídia do sistema. A fila continua no backend Python.
 */
class PlaybackService : MediaSessionService() {

    private companion object {
        /** Tentativas por faixa antes de avisar o servidor para pular. */
        const val MAX_ERROS = 6
    }

    private var exo: ExoPlayer? = null
    private var sessao: MediaSession? = null
    private val main = Handler(Looper.getMainLooper())
    private var ultimoFim = false

    /** Trava de CPU enquanto há intenção de tocar: cobre a troca de faixa com a tela apagada. */
    private var trava: PowerManager.WakeLock? = null
    private var erros = 0
    private var fimSeq = -1
    private var tentativaFim = 0L

    /** Vigia de travamento: faixa que não carrega nem avança não pode esperar o usuário. */
    private var seqVisto = -1
    private var posVisto = -1L
    private var posMudouEm = 0L
    private var bufferDesde = 0L
    private var ultimoPulso = 0L
    private var erroPendente = false
    private var ultimoSeq = -1

    private val ticker = object : Runnable {
        override fun run() {
            val player = PlayerHub.player
            if (player != null && player.isPlaying) avisar(player)
            acompanharTrava(player)
            acompanharFim(player)
            acompanharFaixa()
            vigiarTravamento(player)
            preCarregar(player)
            pulsar(player)
            main.postDelayed(this, 500)
        }
    }

    /**
     * Com a tela apagada o WebView para de rodar JavaScript, e quem carrega a faixa no player
     * passa a ser este vigia: ele pergunta ao backend qual é a música atual e carrega quando
     * muda. Com o painel vivo (ping recente) nada acontece aqui — quem manda é o painel.
     */
    private val vigia = object : Runnable {
        override fun run() {
            val painelVivo = SystemClock.elapsedRealtime() - PlayerHub.ultimoPing < 3000
            if (!painelVivo && PlayerHub.player != null) {
                PlayerHub.atualizarCookie()
                Backend.sincronizar()
            }
            main.postDelayed(this, 3000)
        }
    }

    override fun onCreate() {
        super.onCreate()
        ServidorLocal.carregar(this)
        PlayerHub.atualizarCookie()
        val player = ExoPlayer.Builder(this)
            .setMediaSourceFactory(DefaultMediaSourceFactory(fabricaDados()))
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC)
                    .build(),
                true
            )
            .setHandleAudioBecomingNoisy(true)
            .setWakeMode(C.WAKE_MODE_NETWORK)
            .build()

        val envelope = VybePlayer(
            player,
            aoComandar = { comando -> entregarAoPainel(comando) },
            aoSoltarFila = { comando -> Backend.comando(comando) },
        )

        setMediaNotificationProvider(
            DefaultMediaNotificationProvider.Builder(this).build().apply {
                setSmallIcon(R.drawable.ic_stat_vybe)
            }
        )

        val sessao = MediaSession.Builder(this, envelope)
            .setId("vybe-player")
            .setPeriodicPositionUpdateEnabled(true)
            .setSessionActivity(
                PendingIntent.getActivity(
                    this, 0,
                    Intent(this, MainActivity::class.java)
                        .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
                    PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
                )
            )
            .build()
        this.sessao = sessao

        // Sem registrar a sessão no serviço, o Media3 nunca cria a notificação nem expõe a
        // mídia ao sistema (controles na tela de bloqueio, Android Auto, saída de mídia).
        addSession(sessao)

        player.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(state: Int) {
                if (state == Player.STATE_ENDED) {
                    ultimoFim = true
                    avisar(envelope)
                    // O Backend pergunta ao servidor qual é a próxima faixa e já a carrega aqui,
                    // mesmo que o painel esteja congelado em segundo plano.
                    fimSeq = PlayerHub.seqCarregado
                    tentativaFim = SystemClock.elapsedRealtime()
                    Backend.terminou(fimSeq)
                } else {
                    ultimoFim = false
                    if (state == Player.STATE_READY) erros = 0
                    avisar(envelope)
                }
            }

            /**
             * O ExoPlayer andou sozinho para a faixa pré-carregada: o som já está saindo.
             * O servidor ainda não sabe, então avisamos "terminou" e deixamos o "seq" em -1
             * até ele confirmar (a confirmação só registra o número, sem recarregar).
             */
            override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
                if (reason != Player.MEDIA_ITEM_TRANSITION_REASON_AUTO) return
                val anterior = PlayerHub.seqCarregado
                if (mediaItem == null || anterior < 0) return
                PlayerHub.idCarregado = mediaItem.mediaId
                PlayerHub.seqCarregado = -1
                PlayerHub.idPreCarregado = ""
                Backend.terminou(anterior)
            }

            override fun onIsPlayingChanged(isPlaying: Boolean) {
                avisar(envelope)
                // O usuário apertou play depois de um erro: a tentativa fica pendente
                // porque recuperar() não roda com o player pausado.
                if (isPlaying && erroPendente) {
                    erroPendente = false
                    recuperar("retomada após erro")
                }
            }

            override fun onPlayerError(error: PlaybackException) {
                PlayerHub.avisarJs(
                    mapOf(
                        "erro" to error.errorCodeName,
                        "detalhe" to (error.message ?: error.cause?.message ?: ""),
                    )
                )
                // O áudio vem do servidor local, que repassa o CDN: uma queda de rede ou um
                // link vencido derrubava a faixa para sempre. Tenta de novo, sem o painel.
                recuperar(error.errorCodeName)
            }
        })

        PlayerHub.exo = player
        PlayerHub.player = envelope
        criarTrava()
        main.post(ticker)
        main.post(vigia)
    }

    /**
     * O /audio/ do backend exige o cookie de sessão, e o ExoPlayer não envia cookies.
     * Sem isso o primeiro pedido volta 401 e a faixa nunca começa.
     */
    private fun fabricaDados(): DataSource.Factory {
        val http = DefaultHttpDataSource.Factory()
            .setUserAgent("VYBE/1.5.7 (Android)")
            .setConnectTimeoutMs(20_000)
            .setReadTimeoutMs(30_000)
            .setAllowCrossProtocolRedirects(true)
        return ResolvingDataSource.Factory(http) { spec ->
            val host = spec.uri.host
            if (host != null && host != "127.0.0.1" && host != "localhost") {
                spec
            } else {
                val cookie = PlayerHub.cookie
                if (cookie.isNullOrBlank()) spec
                else spec.withAdditionalHeaders(mapOf("Cookie" to cookie))
            }
        }
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? = sessao

    /** Mantém o serviço vivo com a tela do app fechada (a fila do Python depende disso). */
    override fun onTaskRemoved(rootIntent: Intent?) = Unit

    /**
     * O `setWakeMode` do ExoPlayer vale enquanto há mídia tocando; entre o fim de uma faixa e o
     * carregamento da próxima ele solta a CPU, e o Android pode adormecer antes do servidor
     * preparar a música seguinte. Esta trava cobre justamente essa janela.
     */
    private fun acompanharTrava(player: Player?) {
        val querTocar = player != null && player.playWhenReady && player.playbackState != Player.STATE_IDLE
        val lock = trava ?: return
        try {
            if (querTocar && !lock.isHeld) lock.acquire()
            else if (!querTocar && lock.isHeld) lock.release()
        } catch (_: Exception) {
        }
    }

    /** Se a fila não andou, reenvia o "terminou" da mesma faixa; o servidor ignora seq antigo. */
    private fun acompanharFim(player: Player?) {
        if (fimSeq < 0) return
        if (player == null || PlayerHub.seqCarregado != fimSeq) {
            fimSeq = -1
            return
        }
        val agora = SystemClock.elapsedRealtime()
        if (player.playWhenReady && player.playbackState == Player.STATE_ENDED &&
            agora - tentativaFim > 8000
        ) {
            tentativaFim = agora
            Backend.terminou(fimSeq)
        }
    }

    private fun recuperar(motivo: String = "") {
        val player = PlayerHub.player ?: return
        if (!player.playWhenReady) {
            // Pausado não é travado: tenta de novo quando o usuário der play.
            erroPendente = true
            return
        }
        if (erros >= MAX_ERROS) {
            // Desistiu desta faixa: avisa o servidor para seguir a fila, em vez de deixar
            // o app mudo esperando um "terminou" que nunca vem.
            val seq = if (PlayerHub.seqCarregado >= 0) PlayerHub.seqCarregado else ultimoSeq
            erros = 0
            erroPendente = false
            if (seq >= 0) Backend.falhou(seq, motivo.ifBlank { "o player não conseguiu tocar" })
            return
        }
        erros++
        main.postDelayed({
            if (PlayerHub.player?.playWhenReady != true) return@postDelayed
            // Libera a faixa do cache de "já carregada" para o ExoPlayer pedir de novo.
            PlayerHub.idCarregado = ""
            PlayerHub.seqCarregado = -1
            acordarBackend()
            Backend.sincronizar()
        }, 1200L * erros)
    }

    /**
     * Zera a contagem de erros quando chega uma faixa nova. O -1 é o "sem faixa" que a
     * recuperação grava antes de recarregar: se ele zerasse a contagem, a retentativa
     * nunca terminaria e a faixa ruim ficaria em loop.
     */
    private fun acompanharFaixa() {
        val seq = PlayerHub.seqCarregado
        if (seq < 0) return
        ultimoSeq = seq
        if (seq == seqVisto) return
        seqVisto = seq
        erros = 0
        erroPendente = false
        posVisto = -1L
        posMudouEm = 0L
        bufferDesde = 0L
    }

    /**
     * Duas travas conhecidas do ExoPlayer com stream proxiado: fica em BUFFERING sem
     * receber byte nenhum, ou segue "tocando" com a posição congelada. Nos dois casos
     * nenhum erro é emitido, então nada acontecia até o usuário trocar de música.
     */
    private fun vigiarTravamento(player: Player?) {
        if (player == null || !player.playWhenReady) {
            bufferDesde = 0L
            posMudouEm = 0L
            return
        }
        val agora = SystemClock.elapsedRealtime()
        if (player.playbackState == Player.STATE_BUFFERING) {
            if (bufferDesde == 0L) bufferDesde = agora
            else if (agora - bufferDesde > 15_000) {
                bufferDesde = agora
                recuperar("o áudio demorou demais para carregar")
            }
        } else {
            bufferDesde = 0L
        }
        if (player.playbackState == Player.STATE_READY && player.isPlaying) {
            val pos = player.currentPosition
            if (pos != posVisto) {
                posVisto = pos
                posMudouEm = agora
            } else if (posMudouEm == 0L) {
                posMudouEm = agora
            } else if (agora - posMudouEm > 20_000) {
                posMudouEm = agora
                recuperar("a música parou de avançar")
            }
        } else {
            posMudouEm = 0L
        }
    }

    /**
     * Anexa a próxima faixa à timeline quando a atual já passou de 60%. Antes disso, pular
     * várias músicas seguidas abriria streams que ninguém ouve; depois disso, o ExoPlayer
     * tem tempo de sobra para deixar a próxima pronta antes do fim.
     */
    private fun preCarregar(player: Player?) {
        if (player == null || !player.playWhenReady) return
        if (player.playbackState != Player.STATE_READY) return
        val dur = player.duration
        if (dur <= 0 || dur == C.TIME_UNSET) return
        if (player.currentPosition * 10 < dur * 6) return
        Tocador.anexarProxima()
    }

    /** Posição para o servidor a cada 5 s: sem isso ele não sabe se a fila está andando. */
    private fun pulsar(player: Player?) {
        if (player == null || player.playbackState != Player.STATE_READY) return
        val seq = PlayerHub.seqCarregado
        if (seq < 0) return
        val agora = SystemClock.elapsedRealtime()
        if (agora - ultimoPulso < 5000) return
        ultimoPulso = agora
        val dur = player.duration.takeIf { it > 0 && it != C.TIME_UNSET } ?: 0L
        Backend.posicao(seq, player.currentPosition.coerceAtLeast(0L), dur)
    }

    /** Reergue o servidor local se ele tiver sido encerrado com o app em segundo plano. */
    private fun acordarBackend() {
        runCatching {
            ContextCompat.startForegroundService(this, Intent(this, BotService::class.java))
        }
    }

    private fun criarTrava() {
        runCatching {
            val pm = getSystemService(POWER_SERVICE) as PowerManager
            trava = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "VYBE::play").apply {
                setReferenceCounted(false)
            }
        }
    }

    private fun entregarAoPainel(comando: String): Boolean {
        val enviar = PlayerHub.paraJs ?: return false
        // Sem ping recente, o WebView está parado (tela bloqueada): assume o controle aqui.
        if (SystemClock.elapsedRealtime() - PlayerHub.ultimoPing > 5000) return false
        enviar(mapOf("comando" to comando))
        return true
    }

    private fun avisar(player: Player) {
        val duracao = player.duration.takeIf { it > 0 && it != C.TIME_UNSET } ?: 0L
        PlayerHub.avisarJs(
            mapOf(
                "pos" to player.currentPosition.coerceAtLeast(0L),
                "dur" to duracao,
                "pausado" to !player.playWhenReady,
                "fim" to ultimoFim,
            )
        )
    }

    override fun onDestroy() {
        main.removeCallbacks(ticker)
        main.removeCallbacks(vigia)
        runCatching { trava?.let { if (it.isHeld) it.release() } }
        trava = null
        runCatching { sessao?.release() }
        sessao = null
        runCatching { exo?.release() }
        exo = null
        PlayerHub.limpar()
        super.onDestroy()
    }
}
