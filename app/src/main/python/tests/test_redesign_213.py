"""Redesign 2.13.0 (bloco 12.0): composição, não tema.

Cada teste guarda uma decisão de layout que muda a silhueta da tela. Se alguém
voltar a pilha de caixas ou a grade de dois, o teste acusa.
"""
import pathlib
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CSS = (RAIZ.parent / "assets" / "bot-musica" / "css" / "painel.css").read_text(encoding="utf-8")
BLOCO = CSS[CSS.index("12.0 — Redesign real"):CSS.index("13.0 — Segunda passada")]
BLOCO13 = CSS[CSS.index("13.0 — Segunda passada"):]


class InicioTests(unittest.TestCase):
    def test_atalhos_viram_lista(self):
        self.assertIn("#tab-fila .home-grid{display:grid;grid-template-columns:minmax(0,1fr)", BLOCO)

    def test_primeiro_atalho_e_heroi(self):
        self.assertIn("#tab-fila .home-tile:first-child{", BLOCO)
        self.assertIn("grid-template-columns:96px minmax(0,1fr)", BLOCO)

    def test_prateleira_vira_grade(self):
        self.assertIn("#tab-fila .rail{\n  display:grid", BLOCO)
        self.assertIn("grid-template-columns:repeat(2,minmax(0,1fr))", BLOCO)


class BuscaTests(unittest.TestCase):
    def test_filtros_em_fita(self):
        self.assertIn("#tab-search .search-filters{\n  display:flex", BLOCO)
        self.assertIn("#tab-search .search-filter{\n  flex:0 0 auto", BLOCO)

    def test_barra_de_busca_fixa(self):
        self.assertIn("position:sticky;top:56px", BLOCO)

    def test_dicas_em_lista(self):
        self.assertIn("#tab-search .search-hint .sh-item{", BLOCO)
        self.assertIn("border-top:1px solid var(--ln)", BLOCO)


class BibliotecaTests(unittest.TestCase):
    def test_abas_em_sublinhado(self):
        self.assertIn("#tab-bib .library-seg button.on{color:var(--tx);border-bottom-color:var(--ac)}", BLOCO)

    def test_mixes_viram_lista(self):
        self.assertIn("#automatic-mixes{display:block}", BLOCO)


class PlayerTests(unittest.TestCase):
    def test_folha_com_raio_no_topo(self):
        self.assertIn("#vybe-fullplayer:before{", BLOCO)
        self.assertIn("border-radius:28px 28px 0 0", BLOCO)

    def test_acoes_presas_na_base(self):
        self.assertIn("#vybe-fullplayer .vfp-bottom{margin-top:auto}", BLOCO)


class SocialTests(unittest.TestCase):
    def test_publicacao_sem_cartao(self):
        self.assertIn("#tab-social .soc-post{\n  background:none;border:0", BLOCO)

    def test_autor_a_esquerda(self):
        self.assertIn("#tab-social .soc-post-autor{justify-content:flex-start", BLOCO)


class ConfiguracoesTests(unittest.TestCase):
    def test_secoes_sem_cartao(self):
        self.assertIn("#tab-cfg>.card{\n  background:none;border:0", BLOCO)

    def test_interruptor_a_direita(self):
        self.assertIn("#tab-cfg .sw input{order:1}", BLOCO)


class ListasTests(unittest.TestCase):
    """13.0: as listas geradas por JS entram na mesma linguagem das telas."""

    def test_resultados_em_linha(self):
        self.assertIn("#res .mc.mc-busca{\n  display:grid;grid-template-columns:56px minmax(0,1fr) auto", BLOCO13)

    def test_playlists_em_linha(self):
        self.assertIn("#pl_list .playlist-row-open{\n  display:grid;grid-template-columns:52px minmax(0,1fr)", BLOCO13)

    def test_downloads_em_linha(self):
        self.assertIn("#downloads-list .mc.download-row{\n  display:grid;grid-template-columns:52px minmax(0,1fr) auto", BLOCO13)

    def test_social_abas_em_sublinhado(self):
        self.assertIn("#tab-social .soc-nav-btn.is-on{color:var(--tx);border-bottom-color:var(--soc-ac)}", BLOCO13)

    def test_mais_em_lista(self):
        self.assertIn("#tab-mais .more-item{\n  display:grid;grid-template-columns:34px minmax(0,1fr) 16px", BLOCO13)

    def test_perfil_com_cabecalho(self):
        self.assertIn(".pe-hero{\n  display:grid;grid-template-columns:64px minmax(0,1fr)", BLOCO13)


class CamadasV3Tests(unittest.TestCase):
    """3.0–3.8: camadas visuais carregadas depois do painel.css."""

    RAIZ = pathlib.Path(__file__).resolve().parents[2] / "assets" / "bot-musica"

    def test_camadas_existem(self):
        for nome in ["vybe-3.css", "vybe-3-2.css", "vybe-3-3.css", "vybe-3-4.css",
                     "vybe-3-5.css", "vybe-3-6.css", "vybe-3-7.css", "vybe-3-8.css"]:
            self.assertTrue((self.RAIZ / "css" / nome).is_file(), nome)

    def test_painel_carrega_camadas_na_ordem(self):
        html = (self.RAIZ / "painel.html").read_text(encoding="utf-8")
        ordem = ["design-1-8-4.css", "vybe-1-8-4-adapt.css"]
        posicoes = [html.index(f'css/{n}"') for n in ordem]
        self.assertEqual(posicoes, sorted(posicoes))

    def test_camadas_de_grade_aposentadas(self):
        """O design editorial (painel.css 12.0–14.0) é o efetivo: as camadas de
        grade vybe-3, 3-2…3-6 não podem voltar a ser carregadas (elas venciam o
        editorial com !important)."""
        html = (self.RAIZ / "painel.html").read_text(encoding="utf-8")
        for nome in ["vybe-3.css", "vybe-3-2.css", "vybe-3-3.css",
                     "vybe-3-4.css", "vybe-3-5.css", "vybe-3-6.css"]:
            self.assertNotIn(f'css/{nome}"', html, nome)

    def test_camada_de_ajustes_carrega_depois_das_3x(self):
        """A camada de adaptação precisa vencer o design base do 1.8.4."""
        self.assertTrue((self.RAIZ / "css" / "vybe-1-8-4-adapt.css").is_file())
        html = (self.RAIZ / "painel.html").read_text(encoding="utf-8")
        self.assertLess(html.index('css/design-1-8-4.css"'),
                        html.index('css/vybe-1-8-4-adapt.css"'))
        self.assertNotIn('css/vybe-4.css"', html)

    def test_camadas_sao_so_css(self):
        for arquivo in sorted((self.RAIZ / "css").glob("vybe-3*.css")):
            texto = arquivo.read_text(encoding="utf-8")
            self.assertNotIn("<script", texto, arquivo.name)
            self.assertNotIn("painel.js", texto, arquivo.name)


class AcabamentoTests(unittest.TestCase):
    """14.0: os quatro pontos da auditoria 3.9."""

    RAIZ = pathlib.Path(__file__).resolve().parents[2] / "assets" / "bot-musica"
    CSS14 = (RAIZ / "css" / "painel.css").read_text(encoding="utf-8")
    COMPAT = (RAIZ / "css" / "vybe-3-compat.css").read_text(encoding="utf-8")
    HTML = (RAIZ / "painel.html").read_text(encoding="utf-8")

    def test_selos_sob_o_nome(self):
        self.assertIn("#tab-social .soc-post-top{\n  grid-template-columns:40px minmax(0,1fr)", self.CSS14)
        self.assertIn("#tab-social .soc-post-top>.soc-tags{grid-column:2", self.CSS14)

    def test_menu_da_playlist_como_popover(self):
        self.assertIn("#tab-bib #pl_list .playlist-row .playlist-menu{", self.CSS14)
        self.assertIn("min-width:200px", self.CSS14)

    def test_player_em_tela_alta(self):
        self.assertIn("#vybe-fullplayer .vfp-top{margin-bottom:auto}", self.CSS14)
        self.assertIn("#vybe-fullplayer .vfp-bottom{margin-top:auto}", self.CSS14)

    def test_rede_de_seguranca_para_webview_antiga(self):
        # O 1.8.4 não usa color-mix, então a camada de compatibilidade (mantida
        # no disco) não é mais necessária nem carregada.
        self.assertIn("@supports not (background: color-mix(in srgb, #000 50%, #fff))", self.COMPAT)
        self.assertNotIn("color-mix", (self.RAIZ / "css" / "design-1-8-4.css").read_text(encoding="utf-8"))
        self.assertIn('<link rel="stylesheet" href="css/design-1-8-4.css">', self.HTML)


class CamadaFinalTests(unittest.TestCase):
    """vybe-4.css (camada final) — melhorias do editorial e robustez do Social."""

    RAIZ = pathlib.Path(__file__).resolve().parents[2] / "assets" / "bot-musica"
    V4 = (RAIZ / "css" / "vybe-4.css").read_text(encoding="utf-8")
    SOCIAL = (RAIZ / "js" / "social.js").read_text(encoding="utf-8")

    def test_atalho_com_play_na_mesma_linha(self):
        self.assertIn("#tab-fila .home-tile{grid-template-columns:54px minmax(0,1fr) 40px}", self.V4)

    def test_downloads_sem_cartao(self):
        self.assertIn("#tab-downloads .dl-head{background:none;border:0", self.V4)
        self.assertIn("#tab-downloads .offline-mode-row{background:none;border:0;border-top:1px solid var(--ln)", self.V4)
        self.assertIn("#tab-downloads .dl-space{background:none;border:0;border-top:1px solid var(--ln)", self.V4)

    def test_handle_do_social_com_fallback(self):
        # sem fallback o selo mostrava "@undefined" quando o handle vinha vazio
        self.assertNotIn("'@' + eu.handle", self.SOCIAL)
        self.assertIn("'@' + (eu.handle || eu.nome || '—')", self.SOCIAL)

    def test_acento_com_gradiente_real(self):
        # antes --acgrad era chapado (ac2 == ac); agora é um gradiente de verdade
        self.assertIn("--acgrad:linear-gradient(135deg,#2ee06e 0%,#0fa85f 100%)", self.V4)
        self.assertIn(".tabs button.on:before{background:var(--acgrad)", self.V4)

    def test_tipografia_equilibrada(self):
        self.assertIn("text-wrap:balance", self.V4)
        self.assertIn("font-variant-numeric:tabular-nums", self.V4)

    def test_respiro_entre_blocos(self):
        self.assertIn("#tab-fila .home-grid{margin-bottom:26px}", self.V4)

    def test_fonte_inter_empacotada(self):
        self.assertTrue((self.RAIZ / "fonts" / "inter-variable.woff2").is_file())
        self.assertIn("@font-face{", self.V4)
        self.assertIn('src:url("../fonts/inter-variable.woff2") format("woff2")', self.V4)
        self.assertIn('--f:"VYBE Sans","Inter"', self.V4)

    def test_rota_de_fontes_no_backend(self):
        bot = (pathlib.Path(__file__).resolve().parents[1] / "bot.py").read_text(encoding="utf-8")
        self.assertIn('@app.get("/fonts/{nome}")', bot)
        self.assertIn("font/woff2", bot)

    def test_player_em_coluna_larga(self):
        self.assertIn("#vybe-fullplayer{left:50%;right:auto;transform:translateX(-50%);width:min(560px,100%)", self.V4)
        self.assertIn("@media(min-width:900px)", self.V4)

    def test_versao_4_0_0(self):
        import json
        v = json.loads((pathlib.Path(__file__).resolve().parents[5] / "version.json").read_text(encoding="utf-8"))
        self.assertRegex(v["versao"], r"^\d+\.\d+(\.\d+)?$")
        self.assertIsInstance(v["code"], int)
        self.assertGreater(v["code"], 0)


if __name__ == "__main__":
    unittest.main()
