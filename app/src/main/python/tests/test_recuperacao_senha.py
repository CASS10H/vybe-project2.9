"""Recuperação de senha da conta VYBE (Supabase), sem mock no código da aplicação.

A Supabase é substituída por um servidor HTTP local de verdade: o teste exercita as
mesmas chamadas que o app faz (`/auth/v1/recover`, `/auth/v1/verify`, `/auth/v1/user`).
"""
from __future__ import annotations

import asyncio
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import conta_supabase
from conta_supabase import (Conta, ContaError, extrair_token_recuperacao,
                            sessao_da_resposta, sessao_do_link)


class SupabaseFalsa(BaseHTTPRequestHandler):
    recuperacoes: list[str] = []
    senhas: list[str] = []
    verificacoes: list[str] = []
    TOKEN_VALIDO = "TOKEN-BOM-0123456789abcdef"
    TOKEN_REDIRECIONA = "TOKEN-REDIRECIONA-0123456789abcdef"
    HASH_VALIDO = "hash-bom-0123456789abcdef"
    ACESSO_VENCIDO = "acesso-vencido"

    def log_message(self, *args):
        pass

    def _responder(self, status: int, corpo=None, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for chave, valor in (extra or {}).items():
            self.send_header(chave, valor)
        self.end_headers()
        if corpo is not None:
            self.wfile.write(json.dumps(corpo).encode())

    def _corpo(self):
        tamanho = int(self.headers.get("content-length") or 0)
        if not tamanho:
            return {}
        try:
            return json.loads(self.rfile.read(tamanho) or b"{}")
        except ValueError:
            return {}

    def do_POST(self):
        rota = urlparse(self.path)
        corpo = self._corpo()
        if rota.path == "/auth/v1/recover":
            email = str(corpo.get("email") or "")
            SupabaseFalsa.recuperacoes.append(email)
            if email == "limite@exemplo.com":
                return self._responder(429, {"message": "email rate limit exceeded"})
            return self._responder(200, {})
        if rota.path == "/auth/v1/verify":
            # Como a Supabase: `token` e `token_hash` são campos distintos. Mandar o
            # token do link em `token_hash` (ou vice-versa) é recusado.
            campo = "token_hash" if "token_hash" in corpo else "token"
            token = str(corpo.get(campo) or "")
            SupabaseFalsa.verificacoes.append(f"{campo}={token}")
            if corpo.get("type") != "recovery":
                return self._responder(400, {"message": "tipo inválido"})
            if campo == "token_hash":
                if token == SupabaseFalsa.HASH_VALIDO:
                    return self._responder(200, {"access_token": "acesso-hash", "refresh_token": "r3",
                                                 "user": {"id": "u-1", "email": "eu@exemplo.com"}})
                return self._responder(401, {"message": "Token has expired or is invalid"})
            if token == SupabaseFalsa.TOKEN_REDIRECIONA:
                return self._responder(303, None, {
                    "Location": "http://127.0.0.1/#access_token=acesso-redirect&refresh_token=r2&type=recovery"})
            if token in (SupabaseFalsa.TOKEN_VALIDO, "123456"):
                return self._responder(200, {"access_token": "acesso-1", "refresh_token": "r1",
                                             "user": {"id": "u-1", "email": "eu@exemplo.com"}})
            return self._responder(401, {"message": "Token has expired or is invalid"})
        return self._responder(404, {"message": "rota desconhecida"})

    def do_PUT(self):
        rota = urlparse(self.path)
        if rota.path != "/auth/v1/user":
            return self._responder(404, {"message": "rota desconhecida"})
        autorizacao = str(self.headers.get("authorization", ""))
        if not autorizacao.startswith("Bearer "):
            return self._responder(401, {"message": "JWT ausente"})
        if autorizacao == "Bearer " + SupabaseFalsa.ACESSO_VENCIDO:
            return self._responder(401, {"message": "JWT expired"})
        corpo = self._corpo()
        senha = str(corpo.get("password") or "")
        if len(senha) < 8:
            return self._responder(422, {"message": "Password should be at least 8 characters."})
        SupabaseFalsa.senhas.append(senha)
        return self._responder(200, {"id": "u-1"})


class RecuperacaoSenhaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servidor = ThreadingHTTPServer(("127.0.0.1", 0), SupabaseFalsa)
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.servidor.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()

    def setUp(self):
        self._url_original = conta_supabase.SUPABASE_URL
        conta_supabase.SUPABASE_URL = self.url
        SupabaseFalsa.recuperacoes = []
        SupabaseFalsa.senhas = []
        SupabaseFalsa.verificacoes = []
        self.dir = tempfile.TemporaryDirectory()
        self.arquivo = Path(self.dir.name) / "conta.json"
        self.conta = Conta(self.arquivo)

    def rodar(self, corrotina):
        return asyncio.run(corrotina)

    def tearDown(self):
        conta_supabase.SUPABASE_URL = self._url_original
        self.dir.cleanup()

    def test_recuperar_pede_o_email_e_nao_revela_se_a_conta_existe(self):
        resultado = self.rodar(self.conta.recuperar("eu@exemplo.com"))
        self.assertTrue(resultado["ok"])
        self.assertEqual(SupabaseFalsa.recuperacoes, ["eu@exemplo.com"])
        # Mesma resposta para um e-mail que não existe: nada de enumeração de contas.
        outro = self.rodar(self.conta.recuperar("ninguem@exemplo.com"))
        self.assertEqual(set(resultado), set(outro))
        self.assertTrue(resultado["ok"] and outro["ok"])

    def test_recuperar_valida_o_email(self):
        with self.assertRaises(ContaError):
            self.rodar(self.conta.recuperar("sem-arroba"))
        self.assertEqual(SupabaseFalsa.recuperacoes, [])

    def test_recuperar_avisa_quando_a_supabase_limita_o_envio(self):
        with self.assertRaises(ContaError) as ctx:
            self.rodar(self.conta.recuperar("limite@exemplo.com"))
        self.assertEqual(ctx.exception.status, 429)
        self.assertIn("Muitos pedidos", str(ctx.exception))

    def test_redefinir_com_o_link_do_email(self):
        link = f"{self.url}/auth/v1/verify?token={SupabaseFalsa.TOKEN_VALIDO}&type=recovery&redirect_to=https://vybe.app"
        resultado = self.rodar(self.conta.redefinir(link, "senhaNova123"))
        self.assertTrue(resultado["ok"])
        self.assertEqual(SupabaseFalsa.senhas, ["senhaNova123"])

    def test_redefinir_com_link_que_usa_token_hash(self):
        """Template com `{{ .TokenHash }}`: o valor só vale no campo `token_hash`."""
        link = f"{self.url}/auth/v1/verify?token_hash={SupabaseFalsa.HASH_VALIDO}&type=recovery"
        self.assertTrue(self.rodar(self.conta.redefinir(link, "senhaNova123"))["ok"])
        self.assertEqual(SupabaseFalsa.senhas, ["senhaNova123"])
        self.assertIn(f"token_hash={SupabaseFalsa.HASH_VALIDO}", SupabaseFalsa.verificacoes)

    def test_redefinir_manda_o_token_do_link_no_campo_token(self):
        """O link padrão da Supabase usa `token`; mandar em `token_hash` é recusado."""
        link = f"{self.url}/auth/v1/verify?token={SupabaseFalsa.TOKEN_VALIDO}&type=recovery"
        self.rodar(self.conta.redefinir(link, "senhaNova123"))
        self.assertEqual(SupabaseFalsa.verificacoes[0], f"token={SupabaseFalsa.TOKEN_VALIDO}")

    def test_redefinir_com_codigo_de_seis_digitos(self):
        self.assertTrue(self.rodar(self.conta.redefinir("123456", "senhaNova123"))["ok"])
        self.assertEqual(SupabaseFalsa.senhas, ["senhaNova123"])

    def test_redefinir_aceita_sessao_vinda_no_redirecionamento(self):
        self.assertTrue(self.rodar(self.conta.redefinir(SupabaseFalsa.TOKEN_REDIRECIONA, "senhaNova123"))["ok"])

    def test_redefinir_com_o_link_localhost_que_o_email_entrega(self):
        """Site URL padrão da Supabase: o botão do e-mail cai em http://localhost:3000/#…."""
        link = ("http://localhost:3000/#access_token=acesso-do-link&refresh_token=r9"
                "&expires_in=3600&type=recovery")
        self.assertTrue(self.rodar(self.conta.redefinir(link, "senhaNova123"))["ok"])
        self.assertEqual(SupabaseFalsa.senhas, ["senhaNova123"])
        self.assertEqual(SupabaseFalsa.verificacoes, [])

    def test_redefinir_com_link_de_sessao_vencida(self):
        link = f"http://localhost:3000/#access_token={SupabaseFalsa.ACESSO_VENCIDO}&type=recovery"
        with self.assertRaises(ContaError) as ctx:
            self.rodar(self.conta.redefinir(link, "senhaNova123"))
        self.assertEqual(ctx.exception.status, 401)
        self.assertIn("expirou", str(ctx.exception))
        self.assertEqual(SupabaseFalsa.senhas, [])

    def test_sessao_do_link_le_fragmento_e_consulta(self):
        self.assertEqual(
            sessao_do_link("http://localhost:3000/#access_token=abc&refresh_token=def&type=recovery"),
            {"access_token": "abc", "refresh_token": "def"})
        self.assertEqual(
            sessao_do_link("https://vybe.app/#access_token=a%2Bb&type=recovery")["access_token"], "a+b")
        self.assertEqual(
            sessao_do_link("https://vybe.app/?access_token=xyz&type=recovery")["access_token"], "xyz")
        self.assertEqual(sessao_do_link("https://vybe.app/#access_token=abc&type=signup"), {})
        self.assertEqual(sessao_do_link("https://vybe.app/#refresh_token=abc&type=recovery"), {})
        self.assertEqual(sessao_do_link("TOKEN-COLADO-0123456789abcdef"), {})
        self.assertEqual(sessao_do_link(""), {})

    def test_redefinir_link_expirado(self):
        with self.assertRaises(ContaError) as ctx:
            self.rodar(self.conta.redefinir("TOKEN-VELHO-0123456789abcdef", "senhaNova123"))
        self.assertEqual(ctx.exception.status, 401)
        self.assertIn("expirou", str(ctx.exception))
        self.assertEqual(SupabaseFalsa.senhas, [])

    def test_redefinir_exige_senha_com_tamanho_minimo(self):
        with self.assertRaises(ContaError):
            self.rodar(self.conta.redefinir(SupabaseFalsa.TOKEN_VALIDO, "curta"))
        self.assertEqual(SupabaseFalsa.senhas, [])

    def test_redefinir_nao_grava_sessao(self):
        self.rodar(self.conta.redefinir(SupabaseFalsa.TOKEN_VALIDO, "senhaNova123"))
        self.assertFalse(self.arquivo.exists())
        self.assertEqual(self.conta.resumo()["token"], "")

    def test_extrair_token_do_link_do_codigo_e_do_token_colado(self):
        link = "https://x.supabase.co/auth/v1/verify?token=abc123&type=recovery"
        self.assertEqual(extrair_token_recuperacao(link), "abc123")
        self.assertEqual(extrair_token_recuperacao("123456"), "123456")
        self.assertEqual(extrair_token_recuperacao(SupabaseFalsa.TOKEN_VALIDO), SupabaseFalsa.TOKEN_VALIDO)
        self.assertEqual(extrair_token_recuperacao("curto"), "")
        self.assertEqual(extrair_token_recuperacao("https://x.supabase.co/sem-token"), "")
        self.assertEqual(extrair_token_recuperacao(""), "")

    def test_sessao_da_resposta_le_o_fragmento_do_redirecionamento(self):
        import httpx
        resposta = httpx.Response(303, headers={
            "location": "https://vybe.app/#access_token=abc&refresh_token=def&type=recovery"})
        sessao = sessao_da_resposta(resposta)
        self.assertEqual(sessao["access_token"], "abc")
        self.assertEqual(sessao["refresh_token"], "def")
        self.assertIsNone(sessao_da_resposta(httpx.Response(400, json={"message": "erro"})))


if __name__ == "__main__":
    unittest.main()
