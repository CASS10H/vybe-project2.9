package br.com.botmusica.app

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.DocumentsContract
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowInsets
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.MimeTypeMap
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

class MainActivity : Activity() {
    private lateinit var web: WebView
    private var tentativas = 0
    private var pendingNotificationCommand: String? = null
    private var pendingRecuperacaoLink: String? = null
    private var pageReady = false

    // Tela de carregamento nativa: cobre o WebView até o backend local responder. Antes o
    // app abria o painel antes do servidor subir e o usuário via a página preta de erro.
    private lateinit var splash: View
    private lateinit var splashStatus: TextView
    private lateinit var splashBotao: TextView
    private var erroPrincipal = false

    // Seletor de arquivos (<input type="file"> do painel)
    private var filePathCallback: ValueCallback<Array<Uri>>? = null

    // Exportação de texto (CSV/TXT) aguardando o usuário escolher onde salvar
    private var pendingExportContent: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        ServidorLocal.carregar(this)
        ServidorLocal.escolher(this)
        askNotificationPermission()
        pendingNotificationCommand = notificationCommand(intent?.action)
        pendingRecuperacaoLink = linkRecuperacao(intent)
        // A chave do cofre precisa existir antes de qualquer download ou reprodução.
        runCatching { MusicVault.garantirChave() }
            .onFailure { android.util.Log.e("VYBE", "Cofre indisponível", it) }
        // O backend Python lê esta versão para comparar com o canal de atualizações.
        runCatching { Atualizador(this).gravarVersao(File(filesDir, "bot-musica")) }
        val service = Intent(this, BotService::class.java)
        ContextCompat.startForegroundService(this, service)

        web = WebView(this)
        web.settings.javaScriptEnabled = true
        web.addJavascriptInterface(TikMusicAuth(this), "TikMusicAuth")
        web.addJavascriptInterface(FilesBridge(), "TikMusicFiles")
        web.addJavascriptInterface(VybeBridge(this), "VybePlayer")
        web.addJavascriptInterface(Atualizador(this), "VybeApp")
        PlayerHub.paraJs = { estado -> runOnUiThread { enviarParaJs(estado) } }
        PlayerHub.atualizarCookie()
        web.settings.domStorageEnabled = true
        web.settings.mediaPlaybackRequiresUserGesture = false
        web.settings.allowFileAccess = false
        // Necessário para o WebView ler os arquivos content:// devolvidos pelo seletor do Android.
        web.settings.allowContentAccess = true
        web.setBackgroundColor(ContextCompat.getColor(this, R.color.tikmusic_bg))
        web.webChromeClient = object : WebChromeClient() {
            // Sem este método o <input type="file"> do WebView simplesmente não abre nada.
            override fun onShowFileChooser(
                webView: WebView?,
                callback: ValueCallback<Array<Uri>>?,
                params: FileChooserParams?
            ): Boolean {
                filePathCallback?.onReceiveValue(null)
                filePathCallback = callback
                val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = "*/*"
                    putExtra(Intent.EXTRA_MIME_TYPES, mimeTypesFrom(params?.acceptTypes))
                    putExtra(
                        Intent.EXTRA_ALLOW_MULTIPLE,
                        params?.mode == FileChooserParams.MODE_OPEN_MULTIPLE
                    )
                }
                return try {
                    startActivityForResult(intent, REQ_PICK)
                    true
                } catch (e: Exception) {
                    filePathCallback = null
                    callback?.onReceiveValue(null)
                    Toast.makeText(
                        this@MainActivity,
                        "Não foi possível abrir o seletor de arquivos do Android.",
                        Toast.LENGTH_LONG
                    ).show()
                    false
                }
            }
        }
        web.webViewClient = object : WebViewClient() {
            override fun onReceivedError(
                view: WebView?, request: WebResourceRequest?, error: WebResourceError?
            ) {
                // O servidor local pode cair (ou ainda estar subindo): a tela de carregamento
                // continua na frente e tenta de novo, em vez de mostrar a página preta de erro.
                if (request?.isForMainFrame != true) return
                erroPrincipal = true
                if (tentativas < MAX_TENTATIVAS) {
                    tentativas++
                    web.postDelayed({
                        erroPrincipal = false
                        web.loadUrl(URL_LOCAL)
                    }, 1500)
                } else {
                    mostrarFalhaSplash()
                }
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                if (erroPrincipal) return
                tentativas = 0
                pageReady = true
                PlayerHub.atualizarCookie()
                runPendingNotificationCommand()
                runPendingRecuperacaoLink()
                esconderSplash()
            }

            // Links para fora do painel (ex.: TikTok, YouTube) abrem no navegador, não dentro do app.
            override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                val uri = request?.url ?: return false
                if (uri.host == "127.0.0.1" || uri.host == "localhost") return false
                return try {
                    startActivity(Intent(Intent.ACTION_VIEW, uri))
                    true
                } catch (_: Exception) {
                    false
                }
            }
        }
        CookieManager.getInstance().setAcceptCookie(true)

        // O app desenha de borda a borda em qualquer versão do Android: quem reserva o
        // espaço das barras do sistema é este container, não o CSS. A faixa das barras
        // fica com o fundo escuro do app (contraste dos ícones preservado) e o painel
        // recebe exatamente a área livre — sem contar a área segura duas vezes.
        //
        // Contrato com o painel: como o espaço é descontado aqui, as folhas de estilo
        // mantêm --inset-* em 0 e nunca usam env(safe-area-inset-*) direto. Somar o
        // env() do WebView por cima era o que abria o vão acima da barra de navegação
        // em aparelhos com 3 botões (o WebView informa o recorte mesmo já deslocado).
        val root = FrameLayout(this)
        root.setBackgroundColor(ContextCompat.getColor(this, R.color.tikmusic_bg))
        root.systemUiVisibility = if (Build.VERSION.SDK_INT < 30) {
            @Suppress("DEPRECATION")
            (View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION)
        } else {
            root.systemUiVisibility
        }
        if (Build.VERSION.SDK_INT >= 30) window.setDecorFitsSystemWindows(false)
        var ultimosInsets = intArrayOf(-1, -1, -1, -1)
        root.setOnApplyWindowInsetsListener { v, insets ->
            val barras = if (Build.VERSION.SDK_INT >= 30) {
                // tappableElement cobre fabricantes que informam a barra de 3 botões
                // só nesse tipo; a união fica com o maior valor de cada lado.
                insets.getInsets(
                    WindowInsets.Type.systemBars() or
                        WindowInsets.Type.displayCutout() or
                        WindowInsets.Type.tappableElement() or
                        WindowInsets.Type.ime()
                ).let { intArrayOf(it.left, it.top, it.right, it.bottom) }
            } else {
                @Suppress("DEPRECATION")
                intArrayOf(
                    insets.systemWindowInsetLeft, insets.systemWindowInsetTop,
                    insets.systemWindowInsetRight, insets.systemWindowInsetBottom
                )
            }
            if (!barras.contentEquals(ultimosInsets)) {
                ultimosInsets = barras
                v.setPadding(barras[0], barras[1], barras[2], barras[3])
            }
            insets
        }
        root.addView(web)
        splash = montarSplash()
        root.addView(splash)
        setContentView(root)
        iniciarServidorEEntrar()
    }

    override fun onNewIntent(intent: Intent?) {
        super.onNewIntent(intent)
        setIntent(intent)
        pendingNotificationCommand = notificationCommand(intent?.action)
        pendingRecuperacaoLink = linkRecuperacao(intent) ?: pendingRecuperacaoLink
        runPendingNotificationCommand()
        runPendingRecuperacaoLink()
    }

    /** Link do e-mail de recuperação de senha aberto pelo Android (página do VYBE). */
    private fun linkRecuperacao(intent: Intent?): String? {
        val uri = intent?.data ?: return null
        val esquema = uri.scheme.orEmpty().lowercase()
        val url = when {
            esquema == "vybe" && uri.host.equals("recuperacao", true) ->
                uri.getQueryParameter("link").orEmpty()
            esquema == "https" && uri.host.equals("cass10h.github.io", true) &&
                uri.path.orEmpty().startsWith("/Vybe-project/") -> uri.toString()
            else -> return null
        }
        val conteudo = url.contains("access_token=") || url.contains("token=") || url.contains("type=recovery")
        return if (conteudo) url else null
    }

    private fun runPendingRecuperacaoLink() {
        val link = pendingRecuperacaoLink ?: return
        if (!::web.isInitialized || !pageReady) return
        pendingRecuperacaoLink = null
        val js = "window.vybeRecuperacao&&window.vybeRecuperacao(" + JSONObject.quote(link) + ")"
        web.post { if (::web.isInitialized) web.evaluateJavascript(js, null) }
    }


    private fun notificationCommand(action: String?): String? = when (action) {
        ACTION_NOTIF_PREVIOUS -> "/api/anterior"
        ACTION_NOTIF_TOGGLE -> "/api/pausa"
        ACTION_NOTIF_NEXT -> "/api/pular"
        else -> null
    }


    private fun runPendingNotificationCommand() {
        val path = pendingNotificationCommand ?: return
        if (!::web.isInitialized || !pageReady) return
        pendingNotificationCommand = null
        val js = "fetch(" + JSONObject.quote(path) + ",{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',credentials:'include'}).then(async r=>{let d={};try{d=await r.json()}catch(e){};if(!r.ok||d.ok===false)throw new Error(d.detail||d.msg||'Player não aceitou o comando');if(window.tmToast)window.tmToast(d.msg||'Comando executado');}).catch(e=>{if(window.tmToast)window.tmToast(e.message||'Não foi possível controlar o player')})"
        web.post { web.evaluateJavascript(js, null) }
    }


    // Converte o atributo accept do <input> (extensões como .csv/.txt ou tipos MIME) em tipos MIME para o seletor.
    // Obs.: não escrever barra+asterisco dentro de comentários /** */ — em Kotlin eles aninham e quebram a compilação.
    private fun mimeTypesFrom(accept: Array<String>?): Array<String> {
        val out = linkedSetOf<String>()
        accept?.map { it.trim().lowercase() }?.filter { it.isNotEmpty() }?.forEach { a ->
            if (a.startsWith(".")) {
                MimeTypeMap.getSingleton().getMimeTypeFromExtension(a.substring(1))?.let { out.add(it) }
                if (a == ".csv" || a == ".txt") {
                    out.addAll(
                        listOf(
                            "text/plain", "text/csv", "text/comma-separated-values",
                            "application/csv", "application/vnd.ms-excel"
                        )
                    )
                }
                if (a == ".m3u" || a == ".m3u8") {
                    out.addAll(
                        listOf(
                            "audio/x-mpegurl", "audio/mpegurl", "application/x-mpegurl",
                            "application/vnd.apple.mpegurl"
                        )
                    )
                }
            } else {
                out.add(a)
            }
        }
        if (out.isEmpty()) return arrayOf("*/*")
        // Muitos gerenciadores de arquivos classificam CSV/M3U como "octet-stream".
        out.add("application/octet-stream")
        return out.toTypedArray()
    }

    /** Ponte JavaScript → Android para salvar arquivos com o seletor nativo (SAF). */
    inner class FilesBridge {
        /** Download fica no armazenamento privado do aplicativo; não abre seletor externo. */
        @JavascriptInterface
        fun salvarDownload(token: String, nomeArquivo: String, id: String, titulo: String, artista: String) {
            if (!TOKEN_OK.matches(token) || !Regex("[A-Za-z0-9_-]{6,20}").matches(id)) {
                avisarJs(token, -1, true, "Download inválido.")
                return
            }
            Thread { copiarDownloadInterno(token, nomeArquivo, id, titulo, artista, "", "", "", "") }.start()
        }

        /** Salva áudio licenciado preservando a atribuição e a licença junto ao arquivo offline. */
        @JavascriptInterface
        fun salvarDownloadLicenciado(token: String, nomeArquivo: String, id: String,
                                     titulo: String, artista: String, licencaUrl: String,
                                     fonteUrl: String, provedor: String, licencaNome: String) {
            if (!TOKEN_OK.matches(token) || !Regex("[A-Za-z0-9_-]{6,20}").matches(id) ||
                !Regex("https?://creativecommons\\.org/(licenses/(by|by-sa)/[0-9.]+/|publicdomain/zero/1\\.0/?)", RegexOption.IGNORE_CASE).matches(licencaUrl) ||
                provedor != "Wikimedia Commons") {
                avisarJs(token, -1, true, "Metadados de licença inválidos.")
                return
            }
            Thread { copiarDownloadInterno(token, nomeArquivo, id, titulo, artista,
                licencaUrl, fonteUrl, provedor, licencaNome) }.start()
        }

        /** Salva texto (ex.: lista em CSV) no local escolhido pelo usuário. */
        @JavascriptInterface
        fun exportarTexto(nomeArquivo: String, mime: String, conteudo: String) {
            runOnUiThread {
                pendingExportContent = conteudo
                val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = if (mime.isBlank()) "text/plain" else mime
                    putExtra(Intent.EXTRA_TITLE, nomeArquivo)
                }
                try {
                    startActivityForResult(intent, REQ_EXPORT_TEXT)
                } catch (e: Exception) {
                    pendingExportContent = null
                    avisarJs("export", -1, true, "Não foi possível abrir o seletor de arquivos.")
                }
            }
        }
    }

    private fun mimeDoNome(nome: String): String {
        val ext = nome.substringAfterLast('.', "").lowercase()
        return MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext)
            ?: when (ext) {
                "m4a", "mp4" -> "audio/mp4"
                "ogg", "oga", "opus" -> "audio/ogg"
                "flac" -> "audio/flac"
                "wav" -> "audio/wav"
                "aac" -> "audio/aac"
                else -> "application/octet-stream"
            }
    }

    /** Avisa o painel: pct 0..100 (andamento), -1 com fim=true (terminou; ok=false/true na mensagem). */
    private fun avisarJs(id: String, pct: Int, fim: Boolean, msg: String, ok: Boolean = false) {
        val js = "window.tmArquivoEvento && window.tmArquivoEvento(" +
            JSONObject.quote(id) + "," + pct + "," + fim + "," + ok + "," + JSONObject.quote(msg) + ")"
        if (!::web.isInitialized) return
        web.post { if (::web.isInitialized) web.evaluateJavascript(js, null) }
    }

    @Deprecated("Deprecated in Android")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        when (requestCode) {
            REQ_PICK -> {
                val uris = WebChromeClient.FileChooserParams.parseResult(resultCode, data)
                filePathCallback?.onReceiveValue(uris)
                filePathCallback = null
            }
            REQ_EXPORT_TEXT -> {
                val conteudo = pendingExportContent
                pendingExportContent = null
                val uri = data?.data
                if (conteudo == null) return
                if (resultCode != RESULT_OK || uri == null) {
                    avisarJs("export", -1, true, "Exportação cancelada.")
                    return
                }
                try {
                    contentResolver.openOutputStream(uri, "wt")?.use { it.write(conteudo.toByteArray(Charsets.UTF_8)) }
                        ?: throw IllegalStateException("não foi possível gravar o arquivo")
                    avisarJs("export", 100, true, "Arquivo exportado.", true)
                } catch (e: Exception) {
                    android.util.Log.e("VYBE", "Falha ao exportar", e)
                    avisarJs("export", -1, true, "Falha ao exportar: ${e.message ?: "erro desconhecido"}")
                }
            }
        }
    }

    /** Salva em filesDir/bot-musica/downloads: pasta privada e gerenciada pelo VYBE. */
    private fun copiarDownloadInterno(token: String, nomeOriginal: String, id: String, titulo: String, artista: String,
                                     licencaUrl: String, fonteUrl: String, provedor: String, licencaNome: String) {
        var conn: HttpURLConnection? = null
        var arquivoFinal: File? = null
        var arquivoTemp: File? = null
        try {
            conn = URL(ServidorLocal.url("/dl/$token")).openConnection() as HttpURLConnection
            conn.connectTimeout = 10_000
            conn.readTimeout = 180_000
            if (conn.responseCode != 200) throw IllegalStateException("o servidor local respondeu ${conn.responseCode}")
            val pasta = File(filesDir, "bot-musica/downloads")
            if (!pasta.exists() && !pasta.mkdirs()) throw IllegalStateException("não foi possível criar o armazenamento do app")
            val extRaw = nomeOriginal.substringAfterLast('.', "m4a").lowercase()
            val ext = if (extRaw in setOf("m4a", "mp4", "webm", "opus", "mp3", "ogg", "oga", "flac", "wav", "aac")) extRaw else "mp3"
            val baseRaw = nomeOriginal.substringBeforeLast('.', nomeOriginal)
            val base = baseRaw.replace(Regex("[^A-Za-z0-9 ._-]"), "_").trim().take(100).ifBlank { "musica" }
            val baseFile = File(pasta, "$id-$base.$ext")
            val finalFile = File(pasta, baseFile.name + MusicVault.EXTENSAO)
            val tempFile = File(pasta, "$id-$base.$ext.part")
            arquivoFinal = finalFile
            arquivoTemp = tempFile
            val total = conn.contentLengthLong
            var copiado = 0L
            var pctAnterior = -1
            // O áudio sai do servidor local já cifrado para o disco: não existe cópia em
            // claro no armazenamento do aparelho em nenhum momento.
            val cifrada = MusicVault.abrirEscrita(tempFile)
            try {
                conn.inputStream.use { input ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        cifrada.escrever(buffer, n)
                        copiado += n
                        if (total > 0) {
                            val pct = (copiado * 100 / total).toInt()
                            if (pct != pctAnterior) { pctAnterior = pct; avisarJs(token, pct, false, "Salvando dentro do app… $pct%") }
                        }
                    }
                }
                cifrada.concluir()
            } finally {
                cifrada.close()
            }
            if (copiado <= 0L || (total > 0L && copiado != total)) throw IllegalStateException("download incompleto: $copiado de $total bytes")
            // Sem cofre o arquivo fica em claro, mas com o nome sem ".enc" (o servidor
            // decide pelo metadado `iv`, não pela extensão).
            val iv = cifrada.ivBase64
            val destino = if (iv != null) {
                if (baseFile.exists() && !baseFile.delete()) throw IllegalStateException("não foi possível substituir o arquivo anterior")
                finalFile
            } else baseFile
            if (destino.exists() && !destino.delete()) throw IllegalStateException("não foi possível substituir o arquivo anterior")
            if (!tempFile.renameTo(destino)) throw IllegalStateException("não foi possível finalizar o arquivo baixado")
            val metadados = JSONObject().put("id", id).put("titulo", titulo).put("artista", artista)
                .put("arquivo", destino.name)
            if (iv != null) metadados.put("cifrado", MusicVault.MARCA).put("iv", iv)
            if (provedor.isNotBlank()) {
                metadados.put("provedor", provedor)
                    .put("licenca_url", licencaUrl)
                    .put("fonte_url", fonteUrl)
                    .put("licenca_nome", licencaNome)
                    .put("atribuicao", "$artista — $titulo. Wikimedia Commons. Licença: $licencaUrl")
            }
            val metaTemp = File(pasta, "$id.json.tmp")
            metaTemp.writeText(metadados.toString(), Charsets.UTF_8)
            if (!metaTemp.renameTo(File(pasta, "$id.json"))) throw IllegalStateException("não foi possível finalizar os dados do download")
            fimNoServidor(token)
            avisarJs(token, 100, true, "Salvo dentro do VYBE.", true)
            runOnUiThread { Toast.makeText(this, "Música salva dentro do VYBE", Toast.LENGTH_SHORT).show() }
        } catch (e: Exception) {
            android.util.Log.e("VYBE", "Falha ao salvar download interno", e)
            try { arquivoFinal?.delete() } catch (_: Exception) {}
            try { arquivoTemp?.delete() } catch (_: Exception) {}
            fimNoServidor(token)
            avisarJs(token, -1, true, "Falha ao salvar no app: ${e.message ?: "erro desconhecido"}")
        } finally {
            conn?.disconnect()
        }
    }


    private fun fimNoServidor(token: String) {
        try {
            val c = URL(ServidorLocal.url("/dl/$token/fim")).openConnection() as HttpURLConnection
            c.requestMethod = "POST"
            c.connectTimeout = 5_000
            c.readTimeout = 5_000
            c.doOutput = true
            c.outputStream.use { }
            c.responseCode
            c.disconnect()
        } catch (_: Exception) {
        }
    }

    private fun askNotificationPermission() {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
            != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 7)
        }
    }

    @Deprecated("Deprecated in Android")
    override fun onBackPressed() {
        if (::web.isInitialized && web.canGoBack()) web.goBack() else super.onBackPressed()
    }

    override fun onDestroy() {
        // O serviço continua ativo mesmo quando a tela do painel é fechada.
        PlayerHub.paraJs = null
        filePathCallback?.onReceiveValue(null)
        filePathCallback = null
        if (::web.isInitialized) {
            web.destroy()
        }
        super.onDestroy()
    }

    /** Tela de carregamento: logo, progresso e um recado — nunca a página preta de erro. */
    private fun montarSplash(): View {
        val caixa = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.parseColor("#000000"))
            setPadding(dp(32), dp(32), dp(32), dp(32))
        }
        caixa.addView(ImageView(this).apply {
            setImageResource(R.mipmap.ic_launcher_foreground)
            contentDescription = null
            layoutParams = LinearLayout.LayoutParams(dp(136), dp(136))
        })
        caixa.addView(TextView(this).apply {
            text = "VYBE"
            setTextColor(Color.WHITE)
            textSize = 30f
            letterSpacing = 0.32f
            gravity = Gravity.CENTER
            typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
            setPadding(0, dp(16), 0, 0)
        })
        caixa.addView(TextView(this).apply {
            text = "Sua música, do seu jeito ♪"
            setTextColor(Color.parseColor("#9AA0A6"))
            textSize = 13f
            gravity = Gravity.CENTER
            setPadding(0, dp(8), 0, dp(28))
        })
        caixa.addView(ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            isIndeterminate = true
            indeterminateTintList = ColorStateList.valueOf(Color.parseColor("#00E0A0"))
            layoutParams = LinearLayout.LayoutParams(dp(200), dp(4))
        })
        splashStatus = TextView(this).apply {
            text = "Carregando…"
            setTextColor(Color.WHITE)
            textSize = 13f
            gravity = Gravity.CENTER
            setPadding(0, dp(14), 0, 0)
        }
        caixa.addView(splashStatus)
        splashBotao = TextView(this).apply {
            text = "Tentar de novo"
            setTextColor(Color.BLACK)
            textSize = 14f
            gravity = Gravity.CENTER
            setBackgroundColor(Color.parseColor("#00E0A0"))
            setPadding(dp(22), dp(10), dp(22), dp(10))
            visibility = View.GONE
            setOnClickListener { iniciarServidorEEntrar() }
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(20) }
        }
        caixa.addView(splashBotao)
        return caixa
    }

    /**
     * Só abre o painel quando o backend local responde: o WebView mostrava a página de erro
     * do Android se o Python ainda estivesse subindo (o app levava ~5 s para ficar pronto).
     */
    private fun iniciarServidorEEntrar() {
        if (::splash.isInitialized) {
            splash.animate().cancel()
            splash.alpha = 1f
            splashBotao.visibility = View.GONE
            splashStatus.text = "Carregando…"
        }
        Thread {
            val limite = System.currentTimeMillis() + ESPERA_SERVIDOR
            var passos = 0
            while (System.currentTimeMillis() < limite) {
                if (servidorPronto()) {
                    runOnUiThread { if (!isFinishing) web.loadUrl(URL_LOCAL) }
                    return@Thread
                }
                passos++
                if (passos % 10 == 0) {
                    val segundos = passos * 300 / 1000
                    runOnUiThread {
                        if (::splashStatus.isInitialized && splash.parent != null) {
                            splashStatus.text = "Preparando o player… ${segundos}s"
                        }
                    }
                }
                try {
                    Thread.sleep(300)
                } catch (_: InterruptedException) {
                    return@Thread
                }
            }
            runOnUiThread { mostrarFalhaSplash() }
        }.start()
    }

    private fun servidorPronto(): Boolean = try {
        val conn = URL(ServidorLocal.url("/health")).openConnection() as HttpURLConnection
        conn.connectTimeout = 900
        conn.readTimeout = 900
        try { conn.responseCode in 200..299 } finally { conn.disconnect() }
    } catch (_: Exception) {
        false
    }

    private fun mostrarFalhaSplash() {
        if (!::splashStatus.isInitialized) return
        splashStatus.text = "Não consegui iniciar o serviço local.\nToque em tentar de novo."
        splashBotao.visibility = View.VISIBLE
    }

    private fun esconderSplash() {
        if (!::splash.isInitialized || splash.parent == null) return
        splash.animate().alpha(0f).setDuration(200).withEndAction {
            (splash.parent as? ViewGroup)?.removeView(splash)
        }.start()
    }

    private fun dp(valor: Int): Int = (valor * resources.displayMetrics.density).toInt()

    /** Entrega ao painel o estado do player nativo (posição, duração, play/pause, fim). */
    private fun enviarParaJs(estado: Map<String, Any?>) {
        if (!::web.isInitialized) return
        val comando = estado["comando"] as? String
        val js = if (comando != null) {
            "window.tmPlayerComando&&window.tmPlayerComando(${JSONObject.quote(comando)});"
        } else {
            val o = JSONObject()
            for ((chave, valor) in estado) {
                when (valor) {
                    null -> o.put(chave, JSONObject.NULL)
                    is Boolean, is Number -> o.put(chave, valor)
                    else -> o.put(chave, valor.toString())
                }
            }
            "window.tmPlayerEstado&&window.tmPlayerEstado($o);"
        }
        try { web.evaluateJavascript(js, null) } catch (_: Exception) { }
    }

    companion object {
        private val URL_LOCAL: String get() = ServidorLocal.url("/")
        const val ACTION_NOTIF_PREVIOUS = "br.com.botmusica.app.NOTIF_PREVIOUS"
        const val ACTION_NOTIF_TOGGLE = "br.com.botmusica.app.NOTIF_TOGGLE"
        const val ACTION_NOTIF_NEXT = "br.com.botmusica.app.NOTIF_NEXT"
        private const val MAX_TENTATIVAS = 40
        /** Tempo que a tela de carregamento espera o backend local antes de oferecer "tentar de novo". */
        private const val ESPERA_SERVIDOR = 60_000L
        private const val REQ_PICK = 101
        private const val REQ_EXPORT_TEXT = 103
        private val TOKEN_OK = Regex("[A-Za-z0-9_-]{20,64}")
    }
}
