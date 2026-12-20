"""Regressões da Home inteligente, das abas e do player (VYBE 2026)."""
import pathlib
import re
import unittest
from html.parser import HTMLParser

RAIZ = pathlib.Path(__file__).resolve().parents[2] / "assets" / "bot-musica"
HTML = (RAIZ / "painel.html").read_text(encoding="utf-8")
JS = (RAIZ / "js" / "painel.js").read_text(encoding="utf-8")
CSS = (RAIZ / "css" / "vybe-home-player.css").read_text(encoding="utf-8")
REMAKE = (RAIZ / "css" / "vybe-ui-remake.css").read_text(encoding="utf-8")
REFINED = (RAIZ / "css" / "vybe-refined.css").read_text(encoding="utf-8")


class IDs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.values.append(values["id"])


class HomeRemakeTests(unittest.TestCase):
    def test_home_com_recomendacao_automatica_e_controles(self):
        home = HTML[HTML.index('id="tab-fila"'):HTML.index('id="tab-search"')]
        for ident in ("home-smart-title", "home-mode-row", "recommendations", "descobertas", "reco-cold"):
            self.assertIn(f'id="{ident}"', home)
        self.assertIn('id="reco-card"', HTML)
        self.assertIn("renderHomeInteligente", JS)
        self.assertIn("data-home-mode", HTML)
        self.assertIn("mais_como_isto", JS)
        self.assertIn("nao_gostei", JS)

    def test_home_com_apresentacao_fixa_e_acessos_reais(self):
        for ident in ("home-date", "home-greet", "home-shortcuts", "shelf-recentes", "shelf-playlists"):
            self.assertIn(f'id="{ident}"', HTML)
        for tab in ("search", "bib", "downloads", "social"):
            self.assertIn(f'data-tab="{tab}"', HTML)
        self.assertIn("home-hero", HTML)
        self.assertIn("home-quick-item", HTML)

    def test_home_carrega_recomendacoes_ao_abrir(self):
        self.assertIn("if (tab === 'fila') { loadHomeShelves(); loadRecommendations(); loadDescobertas(); }", JS)
        self.assertIn("loadRecommendations(true)", JS)
        self.assertIn("loadDescobertas()", JS)

    def test_home_oferece_inicio_personalizado_sem_historico(self):
        self.assertIn("reco-cold", HTML)
        self.assertIn("cold_start", JS)
        self.assertIn("catalogo/buscar", JS)

    def test_recomendacoes_sao_atualizadas_quando_a_faixa_muda(self):
        trecho = JS[JS.index("function sincronizarAudio(s)"):JS.index("async function refresh()")]
        self.assertIn("loadRecommendations(true)", trecho)

    def test_ganchos_das_prateleiras_reais_preservados(self):
        for ident in ("shelf-recentes", "shelf-playlists", "home-shortcuts"):
            self.assertIn(f'id="{ident}"', HTML)

    def test_ids_nao_duplicados(self):
        parser = IDs()
        parser.feed(HTML)
        duplicados = sorted({x for x in parser.values if parser.values.count(x) > 1})
        self.assertEqual(duplicados, [])


class PlayerTests(unittest.TestCase):
    def test_status_do_player_e_dinamico(self):
        self.assertIn('id="vfp-state-label"', HTML)
        self.assertIn("const estadoPlayer = !a ? 'AGUARDANDO MÚSICA'", JS)
        self.assertIn("'PAUSADO'", JS)

    def test_controles_nativos_permanecem(self):
        for ident in ("vfp-close", "vfp-more", "vfp-cover", "vfp-fav", "vfp-seek",
                      "vfp-shuffle", "vfp-prev", "vfp-play", "vfp-next", "vfp-repeat",
                      "vfp-download", "vfp-queue"):
            self.assertIn(f'id="{ident}"', HTML)

    def test_estilos_responsivos_e_acessibilidade_de_movimento(self):
        self.assertIn("@media (max-width:560px)", (RAIZ / "css" / "vybe-interface-5.css").read_text(encoding="utf-8"))
        self.assertIn("@media (max-height:650px)", CSS)
        self.assertIn("prefers-reduced-motion:reduce", CSS)
        self.assertIn("var(--ac)", CSS)

    def test_nova_folha_carregada_por_ultimo(self):
        self.assertLess(HTML.index('css/vybe-redesign.css'), HTML.index('css/vybe-home-player.css'))
        self.assertLess(HTML.index('css/vybe-home-player.css'), HTML.index('css/vybe-interface-5.css'))
        self.assertLess(HTML.index('css/vybe-interface-5.css'), HTML.index('css/vybe-ui-remake.css'))
        self.assertLess(HTML.index('css/vybe-pro-screens.css'), HTML.index('css/vybe-refined.css'))
        self.assertIn('css/vybe-refined.css', HTML)

    def test_nova_composicao_tem_todas_as_telas_principais(self):
        interface = (RAIZ / "css" / "vybe-interface-5.css").read_text(encoding="utf-8")
        for seletor in (".home-hero", ".home-quick", "#tab-search .search-row", "#tab-bib .library-seg", "#tab-downloads .dl-head", "#tab-social .soc-nav", "#tab-mais .more-grid", ".tabs"):
            self.assertIn(seletor, interface)

    def test_acabamento_visual_sutil_preserva_home_player_e_telas(self):
        for seletor in ("#tab-fila .home-hero", "#tab-fila .home-mode-row", "#tab-search .search-row",
                        "#tab-bib .library-seg", "#tab-downloads .downloads-overview",
                        "#tab-social .soc-nav", "#tab-mais .more-grid", ".vybe-mini-player", ".tabs"):
            self.assertIn(seletor, REFINED)
        self.assertIn("has-featured-cover", JS)
        self.assertIn("prefers-reduced-motion:reduce", REFINED)
        self.assertNotIn(":has(", REFINED)

    def test_camadas_sem_color_mix_para_webview(self):
        interface = (RAIZ / "css" / "vybe-interface-5.css").read_text(encoding="utf-8")
        self.assertNotIn("color-mix", REMAKE)
        self.assertNotIn("color-mix", interface)


if __name__ == "__main__":
    unittest.main()
