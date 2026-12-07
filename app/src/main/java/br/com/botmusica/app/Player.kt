package br.com.botmusica.app

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.MimeTypes
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Faixa que entra depois da atual. Vai junto com o /api/estado para o ExoPlayer deixar a
 * próxima pronta enquanto a atual toca — pular deixa de esperar a resolução do stream.
 */
data class FaixaProxima(
    val id: String,
    val titulo: String,
    val artista: String,
    val duracao: Double,
    val mime: String,
    val baixada: Boolean = false,
) {
    companion object {
        fun de(o: JSONObject?): FaixaProxima? {
            if (o == null) return null
            val id = o.optString("id").orEmpty()
            if (id.isBlank()) return null
            return FaixaProxima(
                id = id,
                titulo = o.optString("titulo"),
                artista = o.optString("artista"),
                duracao = o.optDouble("duracao", 0.0),
                mime = o.optString("mime"),
                baixada = o.optBoolean("baixada"),
            )
        }
    }
}

/** Estado compartilhado entre o serviço de reprodução, a ponte JS e a Activity. */
object PlayerHub {
    private val main = Handler(Looper.getMainLooper())

    @Volatile var exo: ExoPlayer? = null
    @Volatile var player: Player? = null

    /** Envia o estado do player para o painel; nulo quando a interface não está aberta. */
    @Volatile var paraJs: ((Map<String, Any?>) -> Unit)? = null

    /** Último sinal de vida do painel: WebView em segundo plano pode parar de rodar JS. */
    @Volatile var ultimoPing = 0L

    /**
     * Faixa (e o "seq" do servidor) já entregue ao ExoPlayer. Serve para duas coisas: o painel
     * não recarrega o que o serviço já carregou, e o serviço não recarrega o que o painel carregou.
     */
    @Volatile var idCarregado = ""
    @Volatile var seqCarregado = -1

    /** Faixa seguinte segundo o servidor: o player a deixa pronta antes da vez. */
    @Volatile var proxima: FaixaProxima? = null

    /** Id da faixa já anexada ao ExoPlayer como "a próxima" (vazio quando não há). */
    @Volatile var idPreCarregado = ""

    /** Cookie de sessão do WebView, copiado na thread principal para uso nas threads de I/O. */
    @Volatile var cookie: String? = null

    /** Velocidade escolhida no painel; reaplicada sempre que uma faixa nova é carregada. */
    @Volatile var velocidade = 1f

    fun atualizarCookie() {
        val ler = { runCatching { CookieManager.getInstance().getCookie(BASE_HTTP) }.getOrNull() }
        if (Looper.myLooper() == Looper.getMainLooper()) cookie = ler()
        else main.post { cookie = ler() }
    }

    private var doPainel = false

    /** Verdadeiro enquanto uma ordem tomada pelo painel/servidor está sendo aplicada. */
    val comandoDoPainel: Boolean get() = doPainel

    /**
     * Ordens que vêm do painel já refletem a decisão do servidor Python: aplicam direto no
     * ExoPlayer, sem o desvio que devolve o comando ao painel (evitaria ida e volta infinita).
     */
    fun doPainel(bloco: (Player) -> Unit) {
        main.post {
            doPainel = true
            try {
                player?.let { p -> runCatching { bloco(p) } }
            } finally {
                doPainel = false
            }
        }
    }

    fun avisarJs(estado: Map<String, Any?>) {
        paraJs?.invoke(estado)
    }

    fun limpar() {
        player = null
        exo = null
        paraJs = null
    }

    val BASE_HTTP: String get() = ServidorLocal.url()
}

/**
 * Envolve o ExoPlayer para expor "anterior/próxima" mesmo com uma única faixa carregada:
 * a fila de verdade mora no backend Python, então esses comandos voltam para o servidor
 * em vez de mexer na timeline nativa.
 */
class VybePlayer(
    exo: ExoPlayer,
    private val aoComandar: (String) -> Boolean,
    private val aoSoltarFila: (String) -> Unit,
) : androidx.media3.common.ForwardingPlayer(exo) {

    override fun hasNextMediaItem(): Boolean = true
    override fun hasPreviousMediaItem(): Boolean = true

    /**
     * A notificação, a tela de bloqueio e o Android Auto montam os botões a partir daqui
     * (`player.getAvailableCommands()`), não de `isCommandAvailable`. Com uma única faixa na
     * timeline nativa, o ExoPlayer não reporta "anterior/próxima" e os botões somem.
     */
    override fun getAvailableCommands(): Player.Commands {
        val base = super.getAvailableCommands()
        val builder = Player.Commands.Builder().addAll(base)
        for (comando in COMANDOS_DE_FILA) if (!base.contains(comando)) builder.add(comando)
        return builder.build()
    }

    override fun isCommandAvailable(command: Int): Boolean = when (command) {
        Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM,
        Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM -> true
        else -> super.isCommandAvailable(command)
    }

    override fun play() {
        if (PlayerHub.comandoDoPainel) return super.play()
        if (playWhenReady) return
        // Com a interface aberta, quem manda é o servidor: o painel chama /api/pausa e
        // sincroniza o player. Sem interface, aplica direto aqui.
        if (!aoComandar("play")) {
            super.play()
            aoSoltarFila("play")
        }
    }

    override fun pause() {
        if (PlayerHub.comandoDoPainel) return super.pause()
        if (!playWhenReady) return
        if (!aoComandar("pausa")) {
            super.pause()
            aoSoltarFila("pausa")
        }
    }

    // `comandoDoPainel` marca as ordens que já vieram do servidor: devolvê-las ao painel
    // faria o pulo pedir outro pulo (o servidor avançaria a fila duas vezes).
    override fun seekToNext() {
        if (PlayerHub.comandoDoPainel) return super.seekToNext()
        if (!aoComandar("proximo")) aoSoltarFila("proximo")
    }

    override fun seekToNextMediaItem() {
        if (PlayerHub.comandoDoPainel) return super.seekToNextMediaItem()
        if (!aoComandar("proximo")) aoSoltarFila("proximo")
    }

    override fun seekToPrevious() {
        if (PlayerHub.comandoDoPainel) return super.seekToPrevious()
        if (!aoComandar("anterior")) aoSoltarFila("anterior")
    }

    override fun seekToPreviousMediaItem() {
        if (PlayerHub.comandoDoPainel) return super.seekToPreviousMediaItem()
        if (!aoComandar("anterior")) aoSoltarFila("anterior")
    }

    private companion object {
        val COMANDOS_DE_FILA = intArrayOf(
            Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM,
            Player.COMMAND_SEEK_TO_PREVIOUS, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM,
        )
    }
}

/** Ponte exposta ao painel como window.VybePlayer. */
class VybeBridge(private val contexto: Context) {

    @JavascriptInterface
    fun disponivel(): Boolean = true

    @JavascriptInterface
    fun vivo() {
        PlayerHub.ultimoPing = android.os.SystemClock.elapsedRealtime()
    }

    @JavascriptInterface
    fun tocar(id: String, titulo: String, artista: String, duracao: Double, seq: Int, mime: String) {
        // Cookie e serviço na thread principal: a sonda de tipo (Tocador) só roda depois,
        // já com o cookie da sessão em mãos (o /audio/ responde 401 sem ele).
        Handler(Looper.getMainLooper()).post {
            PlayerHub.atualizarCookie()
            iniciarServico()
            Tocador.tocar(id, titulo, artista, duracao, seq, mime)
        }
    }

    /** "seq" que já está no player nativo, para o painel não recarregar a mesma faixa. */
    @JavascriptInterface
    fun seqCarregado(): Int = PlayerHub.seqCarregado

    /** Faixa seguinte (JSON do /api/estado): o ExoPlayer a prepara antes da vez. */
    @JavascriptInterface
    fun proxima(json: String) {
        PlayerHub.proxima = runCatching {
            FaixaProxima.de(if (json.isBlank() || json == "null") null else JSONObject(json))
        }.getOrNull()
    }

    @JavascriptInterface
    fun retomar() = PlayerHub.doPainel { p ->
        // Depois de um erro o ExoPlayer fica em IDLE e o play() sozinho não faz nada:
        // o usuário apertava play e a música continuava parada até trocar de faixa.
        if (p.playbackState == Player.STATE_IDLE || p.playbackState == Player.STATE_ENDED) {
            PlayerHub.idCarregado = ""
            PlayerHub.seqCarregado = -1
            p.prepare()
            Backend.sincronizar()
        }
        p.play()
    }

    @JavascriptInterface
    fun pausar() = PlayerHub.doPainel { it.pause() }

    @JavascriptInterface
    fun buscar(ms: Double) = PlayerHub.doPainel { it.seekTo(ms.toLong().coerceAtLeast(0)) }

    @JavascriptInterface
    fun volume(valor: Double) =
        PlayerHub.doPainel { it.volume = valor.toFloat().coerceIn(0f, 1f) }

    /** 0,5× a 2×: o painel aplica no <audio> e aqui no ExoPlayer. */
    @JavascriptInterface
    fun velocidade(valor: Double) {
        val v = valor.toFloat().coerceIn(0.5f, 2f)
        PlayerHub.velocidade = v
        PlayerHub.doPainel { it.setPlaybackSpeed(v) }
    }

    /** Presets que o aparelho oferece; lista vazia quando o equalizador não abre. */
    @JavascriptInterface
    fun equalizadores(): String =
        runCatching { org.json.JSONArray(Equalizador.presets()).toString() }.getOrDefault("[]")

    @JavascriptInterface
    fun equalizador(nome: String): Boolean = Equalizador.aplicar(nome)

    @JavascriptInterface
    fun parar() = PlayerHub.doPainel { it.stop(); it.clearMediaItems() }

    private fun iniciarServico() {
        val falha = runCatching {
            contexto.startService(android.content.Intent(contexto, PlaybackService::class.java))
        }.exceptionOrNull()
        if (falha != null) {
            PlayerHub.avisarJs(
                mapOf("erro" to "SERVICO", "detalhe" to (falha.message ?: falha.javaClass.simpleName))
            )
        }
    }

}

/**
 * Carrega faixas no ExoPlayer sem depender do WebView.
 *
 * O painel só roda JavaScript enquanto a tela está acesa e o app em primeiro plano; com o
 * celular bloqueado os timers do WebView são congelados. Se a troca de faixa dependesse dele,
 * a música terminaria e a próxima só começaria quando o app voltasse. Aqui o serviço de
 * reprodução carrega a faixa que o backend apontou como atual, com o painel vivo ou não.
 */
object Tocador {
    private val BASE: String get() = ServidorLocal.url()
    private const val ID_VALIDO = "^[0-9A-Za-z_-]{1,64}$"

    /** Tipo já descoberto por faixa: a sonda custa uma resolução do yt-dlp no servidor. */
    private val mimes = java.util.concurrent.ConcurrentHashMap<String, String>()

    /** Faixa em processo de carga ("seq:id"), para não abrir duas cargas ao mesmo tempo. */
    private var emCurso = ""

    @Synchronized
    private fun reservar(chave: String): Boolean {
        if (chave == emCurso) return false
        emCurso = chave
        return true
    }

    @Synchronized
    private fun liberar() {
        emCurso = ""
    }

    fun tocar(faixa: String, titulo: String, artista: String, duracao: Double, seq: Int, mime: String = "") {
        val id = faixa.trim()
        if (!Regex(ID_VALIDO).matches(id)) return
        if (id == PlayerHub.idCarregado && seq == PlayerHub.seqCarregado) return
        // O ExoPlayer já avançou sozinho para a faixa pré-carregada e o servidor confirmou:
        // só registra o "seq", sem recarregar (recarregar jogaria fora o buffer pronto).
        if (id == PlayerHub.idCarregado && PlayerHub.seqCarregado < 0) {
            liberar()
            PlayerHub.seqCarregado = seq
            PlayerHub.doPainel { it.play() }
            return
        }
        // Pulo para a faixa que já estava preparada: troca de item sem abrir o stream de novo.
        if (id == PlayerHub.idPreCarregado && id != PlayerHub.idCarregado) {
            liberar()
            PlayerHub.idCarregado = id
            PlayerHub.seqCarregado = seq
            PlayerHub.idPreCarregado = ""
            PlayerHub.doPainel { p ->
                runCatching { p.seekToNextMediaItem() }
                p.setPlaybackSpeed(PlayerHub.velocidade)
                p.play()
            }
            return
        }
        if (!reservar("$seq:$id")) return
        val conhecido = mime.ifBlank { mimes[id] ?: "" }
        if (conhecido.isNotBlank()) {
            Handler(Looper.getMainLooper()).post { carregar(id, titulo, artista, duracao, conhecido, seq) }
            return
        }
        Thread {
            val tipo = mimeDoStream(id)
            if (tipo != null) mimes[id] = tipo
            Handler(Looper.getMainLooper()).post { carregar(id, titulo, artista, duracao, tipo, seq) }
        }.start()
    }

    private fun carregar(
        id: String, titulo: String, artista: String, duracao: Double, mime: String?, seq: Int,
        tentativas: Int = 25,
    ) {
        val player = PlayerHub.player
        if (player == null) {
            if (tentativas <= 0) { liberar(); return }
            Handler(Looper.getMainLooper())
                .postDelayed({ carregar(id, titulo, artista, duracao, mime, seq, tentativas - 1) }, 200)
            return
        }
        val item = montarItem(id, titulo, artista, duracao, mime)
        PlayerHub.idCarregado = id
        PlayerHub.seqCarregado = seq
        PlayerHub.idPreCarregado = ""
        liberar()
        PlayerHub.doPainel {
            it.setMediaItems(listOf(item))
            it.setPlaybackSpeed(PlayerHub.velocidade)
            it.prepare()
            it.play()
        }
    }

    private fun montarItem(
        id: String, titulo: String, artista: String, duracao: Double, mime: String?,
    ): MediaItem = MediaItem.Builder()
        .setMediaId(id)
        .setUri("$BASE/audio/$id")
        .apply { mime?.takeIf { it.isNotBlank() }?.let { setMimeType(it) } }
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle(titulo.ifBlank { "VYBE" })
                .setArtist(artista.ifBlank { "Artista desconhecido" })
                .setAlbumTitle("VYBE")
                .setAlbumArtist("VYBE")
                .setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
                .setIsBrowsable(false)
                .setIsPlayable(true)
                .setArtworkUri(Uri.parse("https://i.ytimg.com/vi/$id/hqdefault.jpg"))
                .apply {
                    val ms = (duracao * 1000).toLong()
                    if (ms > 0) setDurationMs(ms)
                }
                .build()
        )
        .build()

    /**
     * Anexa a faixa seguinte à timeline do ExoPlayer (índice 1). O ExoPlayer prepara e
     * pré-carrega a próxima enquanto a atual toca, então pular não espera o stream abrir.
     * Só entra com tipo conhecido e faixa que precisa da rede: download local já começa na hora.
     */
    fun anexarProxima() {
        val alvo = PlayerHub.proxima
        if (alvo == null || alvo.baixada || alvo.mime.isBlank()) {
            if (PlayerHub.idPreCarregado.isNotEmpty()) removerProxima()
            return
        }
        if (alvo.id == PlayerHub.idPreCarregado) return
        val item = montarItem(alvo.id, alvo.titulo, alvo.artista, alvo.duracao, alvo.mime)
        PlayerHub.idPreCarregado = alvo.id
        PlayerHub.doPainel { p ->
            runCatching {
                while (p.currentMediaItemIndex > 0) p.removeMediaItem(0)   // o que já tocou sai
                if (p.mediaItemCount > 1) p.removeMediaItem(1)      // troca a próxima antiga
                p.addMediaItem(item)
            }
        }
    }

    private fun removerProxima() {
        PlayerHub.idPreCarregado = ""
        // Só o índice 1 é a pré-carregada; com o player já no índice 1 ele é a faixa atual.
        PlayerHub.doPainel { p ->
            runCatching {
                if (p.currentMediaItemIndex == 0 && p.mediaItemCount > 1) p.removeMediaItem(1)
            }
        }
    }

    /**
     * O backend entrega ora áudio progressivo, ora um manifesto HLS (o YouTube escolhe por
     * cliente). O ExoPlayer precisa do MIME certo para não tratar um .m3u8 como MP3.
     */
    private fun mimeDoStream(faixa: String): String? {
        val tipo = runCatching {
            val conn = URL("$BASE/audio/$faixa").openConnection() as HttpURLConnection
            conn.connectTimeout = 8000
            conn.readTimeout = 8000
            conn.setRequestProperty("Range", "bytes=0-0")
            conn.setRequestProperty("User-Agent", "VYBE/1.5.7 (Android)")
            PlayerHub.cookie?.let { conn.setRequestProperty("Cookie", it) }
            try {
                if (conn.responseCode !in 200..399) return@runCatching null
                (conn.contentType ?: "").substringBefore(';').trim().lowercase()
            } finally {
                conn.disconnect()
            }
        }.getOrNull()
        return when (tipo) {
            "application/vnd.apple.mpegurl", "application/x-mpegurl",
            "audio/mpegurl", "audio/x-mpegurl" -> MimeTypes.APPLICATION_M3U8
            "application/dash+xml" -> MimeTypes.APPLICATION_MPD
            "audio/mp4", "audio/mpeg", "audio/webm", "audio/ogg", "audio/flac",
            "audio/wav", "audio/x-wav", "audio/aac" -> tipo
            else -> null
        }
    }
}

/**
 * Equalizador do sistema sobre a sessão de áudio do ExoPlayer. Os presets são os do
 * aparelho (cada fabricante expõe os seus); "Desligado" só desabilita o efeito.
 */
object Equalizador {
    private var efeito: android.media.audiofx.Equalizer? = null
    private var sessao = -1

    @Volatile var preset = "Desligado"
        private set

    private fun garantir(): android.media.audiofx.Equalizer? {
        val id = PlayerHub.exo?.audioSessionId ?: 0
        if (id == 0) return null
        if (efeito != null && sessao == id) return efeito
        runCatching { efeito?.release() }
        efeito = null
        sessao = id
        efeito = runCatching {
            android.media.audiofx.Equalizer(0, id).apply { enabled = true }
        }.getOrNull()
        return efeito
    }

    fun presets(): List<String> {
        val eq = garantir() ?: return emptyList()
        return runCatching {
            (0 until eq.numberOfPresets.toInt()).map { eq.getPresetName(it.toShort()).trim() }
        }.getOrDefault(emptyList())
    }

    fun aplicar(nome: String): Boolean {
        if (nome == "Desligado") {
            runCatching { efeito?.enabled = false }
            preset = nome
            return true
        }
        val eq = garantir() ?: return false
        return runCatching {
            val indice = (0 until eq.numberOfPresets.toInt()).firstOrNull {
                eq.getPresetName(it.toShort()).trim().equals(nome, ignoreCase = true)
            } ?: return false
            eq.enabled = true
            eq.usePreset(indice.toShort())
            preset = nome
            true
        }.getOrDefault(false)
    }
}

/** Chamadas ao backend Python quando a interface do app não está aberta. */
object Backend {
    private val BASE: String get() = ServidorLocal.url()

    fun pausa() = assincrono { post("/api/pausa") }

    // Pular, voltar e fim de faixa mudam a música no servidor; logo depois carregamos aqui a
    // faixa que ele apontou como atual, sem esperar o painel (que pode estar congelado).
    fun pular() = assincrono { post("/api/pular"); seguirFila() }
    fun anterior() = assincrono { post("/api/anterior"); seguirFila() }

    fun terminou(seq: Int) = assincrono {
        // "seq" é o da faixa que terminou: se o servidor já avançou, ele ignora o aviso.
        post("/api/terminou", "{\"seq\":$seq}")
        seguirFila()
    }

    /** Faixa que não tocou de jeito nenhum: o servidor pula em vez de esperar o fim. */
    fun falhou(seq: Int, motivo: String) = assincrono {
        val texto = JSONObject.quote(motivo.take(120))
        post("/api/falhou", "{\"seq\":$seq,\"motivo\":$texto}")
        seguirFila()
    }

    /**
     * Posição da faixa para o servidor. O painel já fazia isso, mas com a tela apagada o
     * WebView congela e o servidor ficava sem saber se a música andava ou tinha travado.
     */
    fun posicao(seq: Int, posMs: Long, durMs: Long) = assincrono {
        post("/api/posicao", "{\"seq\":$seq,\"pos\":${posMs / 1000.0},\"dur\":${durMs / 1000.0}}")
    }

    @Volatile private var sincronizando = false

    fun sincronizar() = assincrono { sincronizarAgora() }

    /**
     * Depois de pedir a troca de faixa o servidor ainda prepara o arquivo, então tentamos por
     * alguns segundos até o player receber a faixa nova (a espera roda fora da thread principal).
     */
    private fun seguirFila(tentativas: Int = 10) {
        repeat(tentativas) {
            if (sincronizarAgora()) return
            runCatching { Thread.sleep(700) }
        }
    }

    /**
     * Pergunta ao backend qual é a música atual e, se ela ainda não está no ExoPlayer, carrega.
     * É o que mantém a fila andando com a tela apagada, quando o painel não executa JavaScript.
     */
    private fun sincronizarAgora(): Boolean {
        if (sincronizando) return false
        sincronizando = true
        try {
            val estado = estadoCompleto() ?: return false
            PlayerHub.proxima = FaixaProxima.de(estado.optJSONObject("proximo"))
            if (!estado.optBoolean("tocando")) return false
            val atual = estado.optJSONObject("atual") ?: return false
            val id = atual.optString("id")
            if (id.isBlank()) return false
            val seq = estado.optInt("seq", -1)
            if (id == PlayerHub.idCarregado && seq == PlayerHub.seqCarregado) return false
            Tocador.tocar(
                id, atual.optString("titulo"), atual.optString("artista"),
                atual.optDouble("duracao", 0.0), seq, atual.optString("mime"),
            )
            return PlayerHub.idCarregado == id && PlayerHub.seqCarregado == seq
        } finally {
            sincronizando = false
        }
    }

    private fun estadoCompleto(): JSONObject? = runCatching {
        val conn = conexao("/api/estado")
        try {
            if (conn.responseCode !in 200..299) return@runCatching null
            JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
        } finally {
            conn.disconnect()
        }
    }.getOrNull()

    fun comando(nome: String) {
        when (nome) {
            "play", "pausa" -> pausa()
            "proximo" -> pular()
            "anterior" -> anterior()
        }
    }

    private fun assincrono(bloco: () -> Unit) {
        Thread { runCatching(bloco) }.start()
    }

    private fun conexao(caminho: String): HttpURLConnection {
        val conn = URL(BASE + caminho).openConnection() as HttpURLConnection
        conn.connectTimeout = 4000
        conn.readTimeout = 6000
        conn.setRequestProperty("User-Agent", "VYBE/1.5.7 (Android)")
        (PlayerHub.cookie ?: CookieManager.getInstance().getCookie(BASE))?.let {
            conn.setRequestProperty("Cookie", it)
        }
        return conn
    }

    private fun post(caminho: String, corpo: String = "{}") {
        val conn = conexao(caminho)
        conn.requestMethod = "POST"
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/json")
        conn.outputStream.use { it.write(corpo.toByteArray()) }
        try { conn.inputStream.close() } catch (_: Exception) { }
        conn.disconnect()
    }
}
