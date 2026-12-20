"""Regressão estrutural das telas profissionais do VYBE.

Protege a nova arquitetura visual sem remover as rotas, controles e integrações
que já eram usadas pelo painel.
"""
from html.parser import HTMLParser
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT.parent / "assets" / "bot-musica"
HTML_PATH = ASSETS / "painel.html"
HTML = HTML_PATH.read_text(encoding="utf-8")
JS = (ASSETS / "js" / "painel.js").read_text(encoding="utf-8")
CSS = (ASSETS / "css" / "vybe-pro-screens.css").read_text(encoding="utf-8")


class _Ids(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids.append(values["id"])


class TelasProfissionaisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parser = _Ids()
        parser.feed(HTML)
        cls.ids = parser.ids

    def test_nenhum_id_html_duplicado(self):
        self.assertEqual(len(self.ids), len(set(self.ids)))

    def test_todas_as_areas_principais_tem_tela_propria(self):
        for tab in ("search", "bib", "social", "downloads", "mais", "cfg", "sis", "imp"):
            self.assertIn(f'id="tab-{tab}"', HTML)
        for marker in (
            "search-screen-head", "library-screen-head", "social-screen-head",
            "downloads-screen-head", "more-screen-head", "settings-screen-head",
            "system-screen-head", "import-screen-head",
        ):
            self.assertIn(marker, HTML)
            self.assertIn(marker, CSS)

    def test_busca_preserva_campo_categorias_e_resultados(self):
        for ident in ("q", "bq", "search-title", "search-filter-note", "search-hint", "res"):
            self.assertIn(f'id="{ident}"', HTML)
        for category in ("all", "songs", "artists", "albums", "playlists", "genres"):
            self.assertIn(f'data-search-filter="{category}"', HTML)
        self.assertIn("searchFilter = b.dataset.searchFilter", JS)

    def test_biblioteca_tem_resumo_dinamico_e_destinos_originais(self):
        for ident in ("library-total-tracks", "library-stat-playlists", "library-stat-favorites", "library-stat-plays", "library-playlists-card", "library-tracks-card", "pl_list"):
            self.assertIn(f'id="{ident}"', HTML)
        self.assertIn('data-library-view="playlists"', HTML)
        self.assertIn('data-f="favoritas"', HTML)
        self.assertIn('data-f="historico"', HTML)
        self.assertIn("async function loadLibraryStats()", JS)
        self.assertIn("api('/api/stats')", JS)

    def test_downloads_preservam_modo_offline_e_acoes(self):
        for ident in ("downloads-summary", "offline-mode", "downloads-refresh", "downloads-verificar", "downloads-delete-all", "downloads-check", "downloads-espaco-card", "downloads-list"):
            self.assertIn(f'id="{ident}"', HTML)
        self.assertIn('for="offline-mode"', HTML)
        self.assertIn("loadDownloads(); loadEspaco(); atualizarModoOfflineUI(); verificarSpotDL();", JS)

    def test_social_preserva_abas_feed_e_publicacao(self):
        for ident in ("social-eu-abrir", "social-compose-enviar", "social-compose-texto", "social-feed-lista", "social-pessoas-lista", "social-alta-lista", "social-minhas-lista"):
            self.assertIn(f'id="{ident}"', HTML)
        for section in ("feed", "pessoas", "alta", "minhas"):
            self.assertIn(f'data-social="{section}"', HTML)

    def test_central_mais_preserva_rotas_dos_recursos(self):
        for route in ("cfg", "imp", "chat", "ov", "arq", "sis"):
            self.assertIn(f'data-tab="{route}"', HTML)
        self.assertIn('id="bsair"', HTML)

    def test_home_inteligente_e_player_nativo_continuam_presentes(self):
        for ident in ("recommendations", "descobertas", "home-mode-row", "reco-cold", "vybe-mini-player", "vybe-fullplayer", "vfp-play", "vfp-queue"):
            self.assertIn(f'id="{ident}"', HTML)
        self.assertIn("loadRecommendations()", JS)
        self.assertIn("loadDescobertas()", JS)

    def test_navegacao_mantem_as_seis_abas_principais(self):
        nav = HTML[HTML.index('<nav class="tabs"'):HTML.index("</nav>", HTML.index('<nav class="tabs"'))]
        for route in ("fila", "search", "bib", "downloads", "social", "mais"):
            self.assertIn(f'data-tab="{route}"', nav)

    def test_css_tem_layout_responsivo_e_reducao_de_movimento(self):
        self.assertIn("@media (min-width:760px)", CSS)
        self.assertIn("@media (max-width:560px)", CSS)
        self.assertIn("@media (max-width:360px)", CSS)
        self.assertIn("prefers-reduced-motion:reduce", CSS)


if __name__ == "__main__":
    unittest.main()
