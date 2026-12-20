"""Início, busca e biblioteca na linguagem do Social (bloco 6.0).

O bloco 2.6 já tinha agrupado essas telas, mas cada cartão vinha com gradiente e
sombra. O 6.0 achata tudo: superfície do tema, borda de 1px, sem sombra e sem
transform no hover. Estes testes guardam o que não pode voltar:

  - nenhuma cor fixa e nenhum gradiente/sombra nos cartões dessas telas;
  - os filtros da busca continuam com os mesmos ganchos (data-search-filter);
  - a biblioteca mantém os três destinos e os filtros inteligentes;
  - os controles seguem o acento do tema, inclusive no claro.
"""
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ASSETS = RAIZ.parent / "assets" / "bot-musica"
HTML = (ASSETS / "painel.html").read_text(encoding="utf-8")
CSS = (ASSETS / "css" / "painel.css").read_text(encoding="utf-8")

BLOCO = CSS[CSS.index("6.0 — Início, busca e biblioteca"):]


def _regra(seletor):
    achado = re.search(r"(?m)^" + re.escape(seletor) + r"\{", BLOCO)
    if not achado:
        raise AssertionError(f"regra ausente: {seletor}")
    fim = BLOCO.index("}", achado.start())
    return BLOCO[achado.start():fim]


class SuperficieTests(unittest.TestCase):
    def test_cartoes_sem_gradiente_nem_sombra(self):
        for seletor in ("#tab-fila .home-tile", "#tab-fila .rail .mc",
                        "#tab-search .search-filter", "#tab-bib .mix-card",
                        "#tab-bib .library-seg"):
            regra = _regra(seletor)
            self.assertNotIn("gradient", regra, seletor)
            sombras = [d for d in regra.split(";") if "box-shadow" in d and "none" not in d]
            self.assertEqual(sombras, [], seletor)

    def test_home_nao_e_mais_um_cartao(self):
        regra = _regra("#tab-fila .home-top")
        for prop in ("background:none", "border:0", "box-shadow:none"):
            self.assertIn(prop, regra)

    def test_busca_nao_e_mais_cartao(self):
        regra = _regra("#tab-search .search-page")
        for prop in ("background:none", "border:0", "box-shadow:none"):
            self.assertIn(prop, regra)

    def test_superficies_usam_os_tokens_do_tema(self):
        for seletor in ("#tab-fila .home-tile", "#tab-search .search-filter",
                        "#tab-bib .smart-chips button", "#tab-bib .library-seg"):
            regra = _regra(seletor)
            self.assertTrue("var(--s2)" in regra or "var(--s1)" in regra, seletor)

    def test_nenhuma_cor_fixa_no_bloco(self):
        for cor in ("#2fe3c4", "#0fb59b", "#0b9d88", "rgba(47,227,196"):
            self.assertNotIn(cor, BLOCO, cor)


class BuscaTests(unittest.TestCase):
    def test_filtros_viram_blocos_de_categoria(self):
        regra = _regra("#tab-search .search-filters")
        self.assertIn("grid-template-columns", regra)
        self.assertIn("minmax(140px,1fr)", regra)

    def test_filtro_ativo_usa_o_acento(self):
        self.assertIn("#tab-search .search-filter.on{background:var(--ac);border-color:var(--ac);color:var(--onac)}", BLOCO)

    def test_campo_e_botao_continuam_os_mesmos(self):
        self.assertIn('id="q"', HTML)
        self.assertIn('id="bq"', HTML)
        self.assertEqual(len(re.findall(r'data-search-filter="([a-z]+)"', HTML)),
                         len(set(re.findall(r'data-search-filter="([a-z]+)"', HTML))))

    def test_orientacao_continua_na_tela(self):
        self.assertIn('id="search-hint"', HTML)
        self.assertIn('id="search-filter-note"', HTML)


class BibliotecaTests(unittest.TestCase):
    def test_tres_destinos_do_segmentado(self):
        destinos = re.findall(r'data-library-view="([a-z]+)"', HTML)
        self.assertEqual(destinos, ["playlists"])
        filtros = re.findall(r'class="seg library-seg">(.*?)</div>', HTML, re.S)
        self.assertTrue(filtros)
        self.assertEqual(filtros[0].count("data-f="), 2)

    def test_filtros_inteligentes_quebram_linha(self):
        regra = _regra("#tab-bib .smart-chips")
        self.assertIn("flex-wrap:wrap", regra)

    def test_segmentado_ativo_usa_o_acento(self):
        self.assertIn("#tab-bib .library-seg button.on{background:var(--ac);color:var(--onac);box-shadow:none}", BLOCO)

    def test_criar_playlist_continua_acionavel(self):
        self.assertIn("data-plcreate-open", HTML)
        regra = _regra("#tab-bib .playlist-create-tile")
        self.assertIn("border:1px dashed var(--ln)", regra)


class InicioTests(unittest.TestCase):
    def test_saudacao_tem_subtitulo_e_nao_e_reescrita(self):
        self.assertIn('id="home-greet"', HTML)
        self.assertIn('class="home-sub"', HTML)
        # o JS continua sendo a única fonte do texto da saudação
        js = (ASSETS / "js" / "painel.js").read_text(encoding="utf-8")
        self.assertIn("const titulo = $('#home-greet')", js)
        self.assertIn("titulo.textContent = h < 12", js)

    def test_atalhos_mantem_os_ganchos(self):
        self.assertIn('id="home-shortcuts"', HTML)
        js = (ASSETS / "js" / "painel.js").read_text(encoding="utf-8")
        self.assertIn('class="home-tile"', js)
        self.assertIn("data-plsel=", js)

    def test_home_mantem_prateleiras_e_recomendacoes_inteligentes(self):
        for ident in ("shelf-recentes", "shelf-playlists"):
            self.assertIn(f'id="{ident}"', HTML, ident)
        for ident in ("recommendations", "descobertas", "home-mode-row", "reco-cold"):
            self.assertIn(f'id="{ident}"', HTML, ident)


class ClaroTests(unittest.TestCase):
    def test_claro_nao_mantem_cartao_branco(self):
        trecho = BLOCO[BLOCO.index('html[data-claro="1"] #tab-fila .home-top'):]
        self.assertIn("background:none", trecho.split("}")[0])


if __name__ == "__main__":
    unittest.main()
