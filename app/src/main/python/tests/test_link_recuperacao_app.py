"""Link do e-mail de recuperação abrindo o app direto na tela de nova senha.

O botão do e-mail cai em `https://cass10h.github.io/Vybe-project/` (Site URL da
Supabase). Quando o Android entrega esse link ao app — ou o `vybe://recuperacao`
da página — o painel tem de abrir o passo 2 já preenchido, sem obrigar a pessoa a
copiar e colar o endereço.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[5]
JS = (RAIZ / "app" / "src" / "main" / "assets" / "bot-musica" / "js" / "painel.js").read_text(encoding="utf-8")
MANIFESTO = (RAIZ / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
ATIVIDADE = (RAIZ / "app" / "src" / "main" / "java" / "br" / "com" / "botmusica" / "app" / "MainActivity.kt").read_text(encoding="utf-8")


class LinkDeRecuperacao(unittest.TestCase):
    def test_painel_expoe_a_funcao_que_o_android_chama(self):
        self.assertIn("window.vybeRecuperacao = function (link)", JS)

    def test_funcao_abre_o_passo_2_com_o_link_preenchido(self):
        trecho = JS[JS.index("window.vybeRecuperacao"):]
        trecho = trecho[:trecho.index("\n};")]
        self.assertIn("$('#rec_link').value = alvo", trecho)
        self.assertIn("$('#rec_passo2').classList.remove('hide')", trecho)
        self.assertIn("$('#recuperar').classList.remove('hide')", trecho)
        self.assertIn("$('#login').classList.add('hide')", trecho)

    def test_manifesto_aceita_o_link_https_da_pagina(self):
        self.assertIn('android:host="cass10h.github.io"', MANIFESTO)
        self.assertIn('android:pathPrefix="/Vybe-project/"', MANIFESTO)

    def test_manifesto_aceita_o_esquema_vybe(self):
        self.assertIn('android:scheme="vybe"', MANIFESTO)
        self.assertIn('android:host="recuperacao"', MANIFESTO)

    def test_atividade_entrega_o_link_ao_painel(self):
        self.assertIn("window.vybeRecuperacao&&window.vybeRecuperacao(", ATIVIDADE)
        self.assertIn("pendingRecuperacaoLink = linkRecuperacao(intent)", ATIVIDADE)
        self.assertIn("runPendingRecuperacaoLink()", ATIVIDADE)

    def test_atividade_decodifica_o_esquema_vybe(self):
        self.assertIn('uri.getQueryParameter("link")', ATIVIDADE)

    def test_atividade_so_aceita_link_com_conteudo_de_recuperacao(self):
        trecho = ATIVIDADE[ATIVIDADE.index("private fun linkRecuperacao"):]
        trecho = trecho[:trecho.index("\n    }")]
        self.assertIn('url.contains("access_token=")', trecho)
        self.assertIn('url.contains("token=")', trecho)
        self.assertRegex(trecho, re.compile(r"return if \(conteudo\) url else null"))


if __name__ == "__main__":
    unittest.main()
