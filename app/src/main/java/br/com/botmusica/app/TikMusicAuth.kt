package br.com.botmusica.app

import android.content.Context
import android.webkit.JavascriptInterface
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties

/** Autenticação Supabase. Access/refresh tokens são cifrados com Android Keystore. */
class TikMusicAuth(context: Context) {
    private val app = context.applicationContext
    private val prefs = app.getSharedPreferences("tikmusic_auth", Context.MODE_PRIVATE)

    @JavascriptInterface
    @Synchronized
    fun registrar(nome: String, email: String, senha: String, convite: String): String {
        return try {
        val n = nome.trim()
        val e = email.trim().lowercase()
        if (!Regex("[a-zA-Z0-9_.-]{3,20}").matches(n)) return erro("Use um nome de usuário com 3 a 20 letras, números, ponto, hífen ou sublinhado.")
        if (!android.util.Patterns.EMAIL_ADDRESS.matcher(e).matches()) return erro("E-mail inválido.")
        if (senha.length < 8) return erro("A senha precisa ter pelo menos 8 caracteres.")
        // O código é de uso único e nasce na tela "Convites" da conta administradora:
        // quem decide se ele vale é o servidor, nunca uma constante no aplicativo.
        val codigo = normalizarConvite(convite)
        if (!Regex("^[A-Z0-9-]{6,20}$").matches(codigo)) return erro("Informe o código de convite que você recebeu.")
        val body = JSONObject().put("name", n).put("email", e).put("password", senha).put("inviteCode", codigo)
        val created = request("POST", "$BASE_URL/functions/v1/register-with-invite", body)
        if (created.first !in 200..299) return erro(mensagem(created.second, "Não foi possível criar a conta."))
        autenticar(e, senha)
    } catch (t: Throwable) { erro(t.message ?: "Falha ao cadastrar.") }
    }

    @JavascriptInterface
    @Synchronized
    fun entrar(identificador: String, senha: String): String {
        return try {
        val v = identificador.trim()
        if (v.contains('@')) {
            val e = v.lowercase()
            if (!android.util.Patterns.EMAIL_ADDRESS.matcher(e).matches()) return erro("Informe um e-mail válido.")
            autenticar(e, senha)
        } else {
            // Nome de usuário (@): o servidor troca o handle pelo e-mail e valida a senha.
            val handle = normalizarHandle(v)
            if (!Regex("[a-z0-9_.]{3,20}").matches(handle)) return erro("Informe seu nome de usuário ou e-mail.")
            entrarComHandle(handle, senha)
        }
    } catch (t: Throwable) { erro(t.message ?: "Falha no login.") }
    }

    @JavascriptInterface
    @Synchronized
    fun obterAccessToken(): String {
        return try {
        val token = decrypt("token") ?: return ""
        val exp = jwtExpiry(token)
        if (exp > System.currentTimeMillis() / 1000 + 90) return token
        val refresh = decrypt("refresh") ?: return ""
        val result = request("POST", "$BASE_URL/auth/v1/token?grant_type=refresh_token", JSONObject().put("refresh_token", refresh))
        if (result.first !in 200..299) {
            prefs.edit().clear().apply()
            return ""
        }
        val data = JSONObject(result.second)
        val access = data.optString("access_token")
        val newRefresh = data.optString("refresh_token")
        if (access.isBlank() || newRefresh.isBlank()) return ""
        saveEncrypted("token", access)
        saveEncrypted("refresh", newRefresh)
        access
    } catch (_: Throwable) { "" }
    }

    @JavascriptInterface fun temSessao(): Boolean = obterAccessToken().isNotBlank()

    /** Verdadeiro quando o token atual traz app_metadata.role = "admin". */
    @JavascriptInterface fun souAdmin(): Boolean = try {
        val token = obterAccessToken()
        token.isNotBlank() && jwtPayload(token)?.optJSONObject("app_metadata")?.optString("role") == "admin"
    } catch (_: Throwable) { false }

    /** Cria códigos de convite de uso único para esta conta administradora. */
    @JavascriptInterface
    @Synchronized
    fun gerarConvites(quantidade: Int, dias: Int): String {
        return try {
            val token = obterAccessToken()
            if (token.isBlank()) return erro("Entre na sua conta para gerar convites.")
            val uid = userIdAtual()
            if (uid.isBlank()) return erro("A sessão não tem identificador de conta. Entre novamente.")
            val qtd = quantidade.coerceIn(1, 20)
            val validade = dias.coerceIn(0, 365)
            val expira = if (validade == 0) null
                         else java.time.Instant.now().plusSeconds(validade * 86_400L).toString()
            var resposta = Pair(0, "")
            for (tentativa in 0 until 2) {
                val lote = (0 until qtd).joinToString(",", "[", "]") {
                    JSONObject().put("codigo", novoCodigoConvite())
                        .put("criado_por", uid)
                        .apply { if (expira != null) put("expira_em", expira) }.toString()
                }
                resposta = enviar("POST", "$BASE_URL/rest/v1/convites", lote, token,
                    mapOf("Prefer" to "return=representation"))
                if (resposta.first != 409) break
            }
            if (resposta.first !in 200..299) return falhaConvite(resposta.first, resposta.second)
            """{"ok":true,"convites":${resposta.second}}"""
        } catch (t: Throwable) { erro(t.message ?: "Falha ao gerar convites.") }
    }

    /** Lista os convites criados (o RLS só devolve o que este administrador pode ver). */
    @JavascriptInterface
    @Synchronized
    fun listarConvites(): String {
        return try {
            val token = obterAccessToken()
            if (token.isBlank()) return erro("Entre na sua conta para ver os convites.")
            val resposta = enviar(
                "GET",
                "$BASE_URL/rest/v1/convites?select=codigo,criado_em,usado_em,expira_em&order=criado_em.desc&limit=200",
                null, token)
            if (resposta.first !in 200..299) return falhaConvite(resposta.first, resposta.second)
            """{"ok":true,"convites":${resposta.second}}"""
        } catch (t: Throwable) { erro(t.message ?: "Falha ao consultar convites.") }
    }

    /** Apaga um convite pelo código (livre, expirado ou já usado). */
    @JavascriptInterface
    @Synchronized
    fun apagarConvite(codigo: String): String {
        return try {
            val token = obterAccessToken()
            if (token.isBlank()) return erro("Entre na sua conta para apagar convites.")
            val alvo = normalizarConvite(codigo)
            if (!Regex("^[A-Z0-9-]{6,20}$").matches(alvo)) return erro("Código de convite inválido.")
            val resposta = enviar(
                "DELETE",
                "$BASE_URL/rest/v1/convites?codigo=eq.${java.net.URLEncoder.encode(alvo, "UTF-8")}",
                null, token, mapOf("Prefer" to "return=representation"))
            if (resposta.first !in 200..299) return falhaConvite(resposta.first, resposta.second)
            // RLS que barra a linha devolve 200 com lista vazia: só o corpo prova a exclusão.
            if (linhas(resposta.second) == 0) return erro(SEM_EXCLUSAO)
            """{"ok":true}"""
        } catch (t: Throwable) { erro(t.message ?: "Falha ao apagar o convite.") }
    }
    /** Apaga de uma vez todos os convites já usados (o histórico não serve mais). */
    @JavascriptInterface
    @Synchronized
    fun apagarConvitesUsados(): String {
        return try {
            val token = obterAccessToken()
            if (token.isBlank()) return erro("Entre na sua conta para apagar convites.")
            val resposta = enviar(
                "DELETE",
                "$BASE_URL/rest/v1/convites?usado_em=not.is.null",
                null, token, mapOf("Prefer" to "return=representation"))
            if (resposta.first !in 200..299) return falhaConvite(resposta.first, resposta.second)
            val apagados = linhas(resposta.second)
            """{"ok":true,"apagados":$apagados}"""
        } catch (t: Throwable) { erro(t.message ?: "Falha ao apagar os convites.") }
    }

    @JavascriptInterface fun emailAtual(): String = decrypt("email") ?: ""
    @JavascriptInterface fun userIdAtual(): String = decrypt("user_id") ?: ""

    @JavascriptInterface
    @Synchronized
    fun sair(): String {
        try {
            val token = decrypt("token")
            if (!token.isNullOrBlank()) request("POST", "$BASE_URL/auth/v1/logout", JSONObject(), token)
        } catch (_: Throwable) { }
        prefs.edit().clear().apply()
        return "{\"ok\":true}"
    }

    /** Pede o e-mail de redefinição. A resposta é a mesma exista ou não a conta. */
    @JavascriptInterface
    @Synchronized
    fun recuperarSenha(email: String): String {
        return try {
            val e = email.trim().lowercase()
            if (!android.util.Patterns.EMAIL_ADDRESS.matcher(e).matches()) return erro("Informe um e-mail válido.")
            val resposta = request("POST", "$BASE_URL/auth/v1/recover", JSONObject().put("email", e))
            if (resposta.first == 429) return erro("Muitos pedidos de recuperação. Tente de novo em alguns minutos.")
            if (resposta.first !in 200..299) {
                return erro(mensagem(resposta.second, "Não foi possível enviar o e-mail de recuperação."))
            }
            """{"ok":true,"email":${JSONObject.quote(e)}}"""
        } catch (t: Throwable) { erro(t.message ?: "Falha ao pedir a recuperação.") }
    }

    /**
     * Troca a senha com o link (ou código) recebido por e-mail. A sessão da verificação
     * autoriza só a troca: não é gravada, então o login segue sendo com a senha nova.
     */
    @JavascriptInterface
    @Synchronized
    fun redefinirSenha(link: String, senha: String): String {
        return try {
            if (senha.length < 8) return erro("A senha precisa ter pelo menos 8 caracteres.")
            val sessao = sessaoDoLink(link).ifBlank {
                val token = extrairTokenRecuperacao(link)
                if (token.isBlank()) return erro("Cole o link do e-mail ou o código de 6 dígitos.")
                verificarRecuperacao(token)
                    ?: return erro("O link de recuperação expirou ou já foi usado. Peça outro.")
            }
            val troca = enviarCompleto(
                "PUT", "$BASE_URL/auth/v1/user",
                JSONObject().put("password", senha).toString(), sessao)
            if (troca.first == 401 || troca.first == 403) {
                return erro("O link de recuperação expirou ou já foi usado. Peça outro.")
            }
            if (troca.first !in 200..204) {
                return erro(mensagem(troca.second, "Não foi possível definir a nova senha."))
            }
            "{\"ok\":true}"
        } catch (t: Throwable) { erro(t.message ?: "Falha ao redefinir a senha.") }
    }

    /** Mesma regra do `normalizar_handle` do banco: sem acento, minúsculo, só [a-z0-9_.]. */
    private fun normalizarHandle(texto: String): String {
        val semAcento = java.text.Normalizer.normalize(texto.trim(), java.text.Normalizer.Form.NFD)
            .replace(Regex("\\p{Mn}+"), "")
        return semAcento.lowercase().replace(Regex("[^a-z0-9_.]+"), "_").trim('_').take(20)
    }

    private fun autenticar(email: String, senha: String): String {
        val result = request("POST", "$BASE_URL/auth/v1/token?grant_type=password", JSONObject().put("email", email).put("password", senha))
        if (result.first !in 200..299) return erro(mensagem(result.second, "E-mail ou senha incorretos."))
        return salvarSessao(JSONObject(result.second), email)
    }

    /** Login pelo @: a função do servidor resolve o e-mail e devolve a sessão do Auth. */
    private fun entrarComHandle(handle: String, senha: String): String {
        val result = request("POST", "$BASE_URL/functions/v1/login-with-handle",
            JSONObject().put("handle", handle).put("password", senha))
        if (result.first == 429) return erro("Muitas tentativas de login. Tente de novo em alguns minutos.")
        if (result.first !in 200..299) return erro(mensagem(result.second, "Usuário ou senha incorretos."))
        val data = JSONObject(result.second)
        return salvarSessao(data, data.optJSONObject("user")?.optString("email").orEmpty())
    }

    private fun salvarSessao(data: JSONObject, email: String): String {
        val access = data.optString("access_token")
        val refresh = data.optString("refresh_token")
        if (access.isBlank() || refresh.isBlank()) return erro("A Supabase não retornou uma sessão. Verifique a confirmação de e-mail no Auth.")
        val user = data.optJSONObject("user") ?: JSONObject()
        val userId = user.optString("id")
        if (userId.isBlank()) return erro("A Supabase não retornou o identificador da conta.")
        saveEncrypted("token", access)
        saveEncrypted("refresh", refresh)
        saveEncrypted("email", email)
        saveEncrypted("user_id", userId)
        return """{"ok":true,"userId":${JSONObject.quote(userId)},"email":${JSONObject.quote(email)}}"""
    }

    private fun request(method: String, endpoint: String, body: JSONObject, bearer: String? = null): Pair<Int, String> =
        // GET/DELETE não levam corpo: setDoOutput(true) trocaria o método para POST.
        enviar(method, endpoint,
               if (method == "GET" || method == "DELETE") null else body.toString(), bearer)

    private fun enviar(method: String, endpoint: String, corpo: String?, bearer: String? = null,
                       extra: Map<String, String> = emptyMap()): Pair<Int, String> {
        val (codigo, texto, _) = enviarCompleto(method, endpoint, corpo, bearer, extra)
        return codigo to texto
    }

    /** Igual a `enviar`, mas devolve também o `Location` (o /verify redireciona com os tokens). */
    private fun enviarCompleto(method: String, endpoint: String, corpo: String?, bearer: String? = null,
                               extra: Map<String, String> = emptyMap(),
                               seguir: Boolean = true): Triple<Int, String, String?> {
        val conn = URL(endpoint).openConnection() as HttpURLConnection
        try {
            conn.requestMethod = method
            conn.instanceFollowRedirects = seguir
            conn.connectTimeout = 15000
            conn.readTimeout = 20000
            conn.setRequestProperty("apikey", PUBLISHABLE_KEY)
            conn.setRequestProperty("Authorization", "Bearer ${bearer ?: PUBLISHABLE_KEY}")
            conn.setRequestProperty("Content-Type", "application/json")
            conn.setRequestProperty("Accept", "application/json")
            for ((chave, valor) in extra) conn.setRequestProperty(chave, valor)
            if (corpo != null) {
                conn.doOutput = true
                conn.outputStream.use { it.write(corpo.toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val texto = stream?.bufferedReader()?.use { it.readText() } ?: "{}"
            return Triple(code, texto, conn.getHeaderField("Location"))
        } finally { conn.disconnect() }
    }

    /** Token de acesso devolvido pela verificação: no corpo JSON ou no `Location`. */
    private fun sessaoDaResposta(resposta: Triple<Int, String, String?>): String? {
        val (codigo, corpo, local) = resposta
        if (codigo in 200..299) {
            runCatching { JSONObject(corpo) }.getOrNull()?.optString("access_token")
                ?.takeIf { it.isNotBlank() }?.let { return it }
        }
        if (local.isNullOrBlank()) return null
        val bruto = local.substringAfter('#', "").ifBlank { local.substringAfter('?', "") }
        for (par in bruto.split('&')) {
            val corte = par.indexOf('=')
            if (corte <= 0 || par.substring(0, corte) != "access_token") continue
            val valor = java.net.URLDecoder.decode(par.substring(corte + 1), "UTF-8")
            if (valor.isNotBlank()) return valor
        }
        return null
    }

    /**
     * Verifica o token do e-mail tentando os dois nomes de campo da Supabase: o template
     * "Reset Password" manda `token` (ConfirmationURL) ou `token_hash` (TokenHash), e o app
     * não tem como saber qual gerou o link. O código de 6 dígitos só existe como `token`.
     */
    private fun verificarRecuperacao(token: String): String? {
        val campos = if (Regex("\\d{6}").matches(token)) listOf("token") else listOf("token", "token_hash")
        for (campo in campos) {
            val verificacao = enviarCompleto(
                "POST", "$BASE_URL/auth/v1/verify",
                JSONObject().put("type", "recovery").put(campo, token).toString(), null,
                emptyMap(), seguir = false)
            sessaoDaResposta(verificacao)?.let { return it }
        }
        return null
    }

    private fun jwtExpiry(token: String): Long = jwtPayload(token)?.optLong("exp", 0) ?: 0

    private fun jwtPayload(token: String): JSONObject? = try {
        val part = token.split('.').getOrNull(1) ?: return null
        JSONObject(String(Base64.decode(part, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING), Charsets.UTF_8))
    } catch (_: Throwable) { null }

    private fun falhaConvite(status: Int, corpo: String): String = when (status) {
        404 -> erro("A tabela de convites ainda não existe no Supabase. Rode supabase/convites.sql no projeto.")
        401, 403 -> erro("Esta conta não é administradora. Marque seu e-mail como admin no Supabase e entre de novo.")
        409 -> erro("Já existe um convite com esse código; gere outro.")
        else -> erro(mensagem(corpo, "O Supabase recusou a operação (HTTP $status)."))
    }

    /** Quantas linhas o PostgREST devolveu (DELETE barrado por RLS responde 200 com `[]`). */
    private fun linhas(corpo: String): Int = try { JSONArray(corpo).length() } catch (_: Throwable) { 0 }

    private fun mensagem(raw: String, fallback: String): String = try {
        val j = JSONObject(raw)
        j.optString("msg").takeIf { it.isNotBlank() }
            ?: j.optString("message").takeIf { it.isNotBlank() }
            ?: j.optString("error_description").takeIf { it.isNotBlank() }
            ?: j.optString("error").takeIf { it.isNotBlank() } ?: fallback
    } catch (_: Exception) { fallback }

    private fun erro(msg: String) = """{"ok":false,"erro":${JSONObject.quote(msg)}}"""

    private fun saveEncrypted(name: String, value: String) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, getKey())
        val encrypted = cipher.doFinal(value.toByteArray(Charsets.UTF_8))
        prefs.edit().putString(name, Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" + Base64.encodeToString(encrypted, Base64.NO_WRAP)).apply()
    }

    private fun decrypt(name: String): String? {
        return try {
            val raw = prefs.getString(name, null) ?: return null
            val parts = raw.split(":", limit = 2)
            if (parts.size != 2) return null
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, getKey(), GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)))
            String(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)), Charsets.UTF_8)
        } catch (_: Throwable) { null }
    }

    private fun getKey(): SecretKey {
        val ks = java.security.KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build())
        return generator.generateKey()
    }

    companion object {
        const val BASE_URL = "https://fpqzxqkgkpkbykfceihb.supabase.co"
        const val PUBLISHABLE_KEY = "sb_publishable_3B2nNM9mJqpXXYy5xQxVJw_tmkxaZhx"
        private const val KEY_ALIAS = "tikmusic_supabase_session_v1"
        /** RLS ativa e a linha não sai: o app avisa em vez de fingir que apagou. */
        private const val SEM_EXCLUSAO =
            "O Supabase não apagou o convite. Rode o supabase/convites.sql atualizado no SQL Editor " +
                "(a política de exclusão ainda bloqueia convites já usados)."
        private const val ALFABETO_CONVITE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

        /** Aceita o link inteiro do e-mail, o token colado ou o código de 6 dígitos. */
        fun extrairTokenRecuperacao(entrada: String?): String {
            val texto = (entrada ?: "").trim()
            if (texto.isEmpty()) return ""
            if (Regex("\\d{6}").matches(texto)) return texto
            if (texto.startsWith("http", ignoreCase = true)) {
                val consulta = runCatching { java.net.URI(texto).rawQuery }.getOrNull() ?: return ""
                for (par in consulta.split('&')) {
                    val corte = par.indexOf('=')
                    if (corte <= 0) continue
                    val chave = par.substring(0, corte)
                    if (chave != "token" && chave != "token_hash") continue
                    val valor = java.net.URLDecoder.decode(par.substring(corte + 1), "UTF-8").trim()
                    if (valor.isNotEmpty()) return valor
                }
                return ""
            }
            return if (Regex("[A-Za-z0-9_.\\-]{20,200}").matches(texto)) texto else ""
        }

        /**
         * Sessão embutida no link de recuperação. Com a Site URL da Supabase no padrão
         * (`http://localhost:3000`), o botão do e-mail cai em `#access_token=…&type=recovery`
         * em vez do `/auth/v1/verify`; aí o próprio access_token autoriza a troca.
         */
        fun sessaoDoLink(entrada: String?): String {
            val texto = (entrada ?: "").trim()
            if (!texto.startsWith("http", ignoreCase = true)) return ""
            val uri = runCatching { java.net.URI(texto) }.getOrNull() ?: return ""
            val bruto = if (!uri.rawFragment.isNullOrBlank()) uri.rawFragment else uri.rawQuery.orEmpty()
            var acesso = ""
            var tipo = "recovery"
            for (par in bruto.split('&')) {
                val corte = par.indexOf('=')
                if (corte <= 0) continue
                val valor = runCatching {
                    java.net.URLDecoder.decode(par.substring(corte + 1), "UTF-8")
                }.getOrNull().orEmpty()
                when (par.substring(0, corte)) {
                    "access_token" -> acesso = valor.trim()
                    "type" -> tipo = valor.trim()
                }
            }
            return if (acesso.isNotEmpty() && tipo.equals("recovery", ignoreCase = true)) acesso else ""
        }

        fun normalizarConvite(valor: String?): String =
            (valor ?: "").uppercase().replace(Regex("\\s+"), "").trim()

        /** Código no formato ABCD-EFGH: 40 bits sorteados, sem letras ambíguas (I, O, 0, 1). */
        fun novoCodigoConvite(): String {
            val sorteio = java.security.SecureRandom()
            val texto = StringBuilder(9)
            repeat(8) { indice ->
                if (indice == 4) texto.append('-')
                texto.append(ALFABETO_CONVITE[sorteio.nextInt(ALFABETO_CONVITE.length)])
            }
            return texto.toString()
        }
    }
}
