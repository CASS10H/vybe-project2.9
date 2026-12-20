from html.parser import HTMLParser
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT.parent / "assets" / "bot-musica"
HTML = (ASSETS / "painel.html").read_text(encoding="utf-8")
JS = (ASSETS / "js" / "painel.js").read_text(encoding="utf-8")
CSS = (ASSETS / "css" / "vybe-ux-polish.css").read_text(encoding="utf-8")


class IdParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attrs):
        value = dict(attrs).get("id")
        if value:
            self.ids.append(value)


class UxPolishTests(unittest.TestCase):
    def test_ultima_folha_visual_carregada(self):
        self.assertLess(HTML.index('css/vybe-personalizacao.css'), HTML.index('css/vybe-ux-polish.css'))

    def test_ids_permanecem_unicos(self):
        parser = IdParser()
        parser.feed(HTML)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))

    def test_mix_por_estilo_so_existe_dentro_da_criacao(self):
        create = HTML.index('id="pl-create-form"')
        mixes = HTML.index('id="mixes-card"')
        playlists = HTML.index('id="pl_list"')
        self.assertLess(create, mixes)
        self.assertLess(mixes, playlists)
        self.assertIn('id="mixes-card" style="display:none"', HTML)
        self.assertIn("data-mixes-toggle", HTML)
        self.assertIn("b.dataset.mixesToggle", JS)

    def test_mais_nao_repete_configuracoes(self):
        more = HTML[HTML.index('id="tab-mais"'):HTML.index('id="tab-chat"')]
        self.assertNotIn('data-tab="cfg"', more)
        self.assertIn('class="top-gear" data-tab="cfg"', HTML)
        self.assertIn('use href="#i-more"', HTML)

    def test_busca_na_colecao_reutiliza_filtro_existente(self):
        self.assertIn('id="library-search-open"', HTML)
        self.assertIn("if (b.id === 'library-search-open')", JS)
        self.assertIn("await loadLib()", JS)

    def test_filtros_avancados_recolhidos(self):
        self.assertIn('<details class="library-filter-details">', HTML)
        self.assertIn('id="smart-chips"', HTML)

    def test_fotos_e_capas_tem_enquadramento_consistente(self):
        self.assertIn("object-fit:cover!important", CSS)
        self.assertIn("object-position:50% 50%!important", CSS)

    def test_tamanhos_de_texto_e_areas_de_toque(self):
        self.assertIn("body { font-size:15px; }", CSS)
        self.assertIn(".top-gear .ic { width:22px; height:22px; }", CSS)


if __name__ == "__main__":
    unittest.main()
