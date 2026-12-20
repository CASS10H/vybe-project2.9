"""Contrato da Home inteligente: recomendações automáticas ligadas ao motor real."""
from __future__ import annotations
import shutil
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ASSETS = RAIZ / "assets" / "bot-musica"
PAINEL = ASSETS / "painel.html"
JS = ASSETS / "js" / "painel.js"
CSS = ASSETS / "css" / "vybe-ui-remake.css"
RECOMENDADOR = RAIZ / "python" / "recomendador.py"


class TestHomeInteligente(unittest.TestCase):
    def setUp(self):
        self.html = PAINEL.read_text(encoding="utf-8")
        self.js = JS.read_text(encoding="utf-8")
        self.css = CSS.read_text(encoding="utf-8")
        self.motor = RECOMENDADOR.read_text(encoding="utf-8")

    def test_home_exibe_selecao_e_descobertas(self):
        home = self.html[self.html.index('id="tab-fila"'):self.html.index('id="tab-search"')]
        for ident in ("home-smart-title", "home-smart-play", "home-mode-row",
                      "recommendations", "descobertas", "home-reco-queue", "reco-cold"):
            self.assertIn(f'id="{ident}"', home)

    def test_modo_automatico_e_opcao_padrao_na_interface(self):
        self.assertIn('data-home-mode="automatico"', self.html)
        self.assertIn('<option value="automatico">', self.html)
        self.assertIn("MODO_PADRAO = \"automatico\"", self.motor)

    def test_configuracoes_de_personalizacao_estao_presentes(self):
        for ident in ("reco-card", "reco_modo", "reco_diversidade", "reco_descobertas",
                      "reco-banidos", "reco-salvar", "reco-recomecar"):
            self.assertIn(f'id="{ident}"', self.html)

    def test_painel_reconecta_ao_motor_e_ao_catalogo(self):
        for termo in ("/api/recomendacoes", "/api/descobertas",
                      "/api/recomendacoes/preferencias", "/api/recomendacoes/feedback",
                      "loadRecommendations", "loadDescobertas", "renderRecommendations",
                      "loadRecoPrefs", "salvarRecoPrefs", "enfileirarSelecaoPersonalizada"):
            self.assertIn(termo, self.js)

    def test_feedback_do_usuario_ensina_o_motor(self):
        for termo in ("data-recomais", "data-reconao", "data-desconao", "mais_como_isto", "nao_gostei"):
            self.assertIn(termo, self.js)
        self.assertIn("def escolher_modo_automatico", self.motor)
        self.assertIn("taxa_pulo", self.motor)
        self.assertIn("diversidade", self.motor)

    def test_autoplay_e_radio_continuam_integrados(self):
        self.assertIn("data-radio", self.js)
        self.assertIn("loadRecommendations();", self.js)
        self.assertIn("renderHomeInteligente();", self.js)
        self.assertIn('id="home-auto-state"', self.html)
        self.assertIn('id="auto"', self.html)

    def test_playlist_por_estilo_exige_acao_manual(self):
        self.assertIn('id="style-mixes"', self.html)
        self.assertIn('data-mix="anime"', self.html)
        self.assertIn("createStyleMix", self.js)
        self.assertIn("d.mix", self.js)

    def test_navegacao_principal_preserva_rotas(self):
        for tab in ("fila", "search", "bib", "downloads", "social", "mais"):
            self.assertIn(f'data-tab="{tab}"', self.html)

    def test_folha_visual_e_a_ultima(self):
        self.assertIn('href="css/vybe-ui-remake.css"', self.html)
        self.assertNotIn("sem seleção ou recomendação automática", self.css)

    def test_sintaxe_do_painel(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node não está instalado")
        result = subprocess.run([node, "--check", str(JS)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_css_cobre_home_e_recomendacoes(self):
        for selector in (".home-mode-row", ".home-mode-chips", ".home-reco-queue",
                         ".reco-item", ".reco-chip", "#reco-card", "#tab-fila"):
            self.assertIn(selector, self.css)


if __name__ == "__main__":
    unittest.main()
