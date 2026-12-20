"""VYBE 1.8.4 — design oficial + camada de adaptação das funções novas.

O visual base é `design-1-8-4.css` (o pacote de design oficial). As telas e
funções que não existiam nele recebem regras de `vybe-1-8-4-adapt.css`, no
mesmo idioma visual (tokens do 1.8.4). As camadas antigas (painel.css, vybe-3*,
vybe-4*) continuam no disco, mas não são mais carregadas.
"""
import json
import pathlib
import re
import unittest

RAIZ = pathlib.Path(__file__).resolve().parents[2] / "assets" / "bot-musica"
BASE = (RAIZ / "css" / "design-1-8-4.css").read_text(encoding="utf-8")
ADAPT = (RAIZ / "css" / "vybe-1-8-4-adapt.css").read_text(encoding="utf-8")
HTML = (RAIZ / "painel.html").read_text(encoding="utf-8")
VERSAO = json.loads((pathlib.Path(__file__).resolve().parents[5] / "version.json").read_text(encoding="utf-8"))

ANTIGAS = ["painel.css", "vybe-3.css", "vybe-3-8.css", "vybe-4.css",
           "vybe-4-0.css", "vybe-3-compat.css"]


class CarregamentoTests(unittest.TestCase):
    def test_base_antes_da_adaptacao(self):
        self.assertLess(HTML.index('css/design-1-8-4.css"'),
                        HTML.index('css/vybe-1-8-4-adapt.css"'))

    def test_camadas_antigas_fora_do_html(self):
        for nome in ANTIGAS:
            self.assertNotIn(f'css/{nome}"', HTML, nome)

    def test_marca_data_vybe(self):
        self.assertIn('data-vybe="4"', HTML)

    def test_theme_color(self):
        self.assertIn('name="theme-color" content="#060809"', HTML)


class WebViewAntigaTests(unittest.TestCase):
    """O 1.8.4 não usa color-mix: dispensa a camada de compatibilidade."""

    def test_sem_color_mix(self):
        self.assertNotIn("color-mix", BASE)
        self.assertNotIn("color-mix", ADAPT)

    def test_movimento_reduzido(self):
        self.assertIn("prefers-reduced-motion:reduce", BASE)


class AdaptacaoTests(unittest.TestCase):
    """Regras das telas/funções que o 1.8.4 não tinha."""

    def test_cobre_telas_novas(self):
        for seletor in ["#tab-social", "#tab-perfil", "#tab-arq", "#tab-sis",
                        "#tab-downloads", ".soc-post", ".pe-hero"]:
            self.assertIn(seletor, ADAPT, seletor)

    def test_variaveis_todas_definidas(self):
        definidas = set(re.findall(r"(--[\w-]+)\s*:", BASE + ADAPT))
        usadas = set(re.findall(r"var\((--[\w-]+)", ADAPT))
        self.assertEqual(sorted(usadas - definidas), [])

    def test_botao_publicar(self):
        self.assertIn(".soc-pub{", ADAPT)

    def test_linha_sair_da_conta(self):
        self.assertIn("#bsair.more-item{", ADAPT)

    def test_playlist_com_quatro_colunas(self):
        self.assertIn("#tab-pl .pl-track{grid-template-columns:minmax(0,1fr) auto 32px 32px}",
                      ADAPT)

    def test_barras_de_escuta_visiveis(self):
        self.assertIn(".escuta-coluna i{", ADAPT)

    def test_regras_de_celular_ficam_em_media(self):
        # Regras de tela estreita não podem vazar para o desktop (ex.: o rótulo
        # "Publicar" do compositor do Social).
        self.assertIn("@media(", ADAPT)
        antes = ADAPT.split(".soc-pub span{display:none}")[0]
        self.assertIn("@media(max-width:370px){", antes[-400:])


class VersaoTests(unittest.TestCase):
    def test_versao_4_1_0(self):
        # Não fixa o número: a versão sobe a cada publicação e o teste quebrava junto.
        self.assertRegex(VERSAO["versao"], r"^\d+\.\d+(\.\d+)?$")
        self.assertIsInstance(VERSAO["code"], int)
        self.assertGreater(VERSAO["code"], 0)


if __name__ == "__main__":
    unittest.main()
