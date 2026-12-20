from html.parser import HTMLParser
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT.parent / "assets" / "bot-musica"
HTML = (ASSETS / "painel.html").read_text(encoding="utf-8")
CSS = (ASSETS / "css" / "vybe-player-refresh.css").read_text(encoding="utf-8")
JS = (ASSETS / "js" / "painel.js").read_text(encoding="utf-8")


class _Ids(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attrs):
        value = dict(attrs).get("id")
        if value:
            self.ids.append(value)


class PlayerVisualRefreshTests(unittest.TestCase):
    def test_player_refresh_e_a_ultima_folha_visual(self):
        self.assertGreater(HTML.index('css/vybe-player-refresh.css'), HTML.index('css/vybe-ux-polish.css'))

    def test_ids_do_player_continuam_unicos_e_presentes(self):
        parser = _Ids()
        parser.feed(HTML)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        for value in ("vybe-mini-player", "vmp-play", "vmp-queue", "vybe-fullplayer",
                      "vfp-cover", "vfp-play", "vfp-prev", "vfp-next", "vfp-shuffle",
                      "vfp-repeat", "vfp-fav", "vfp-download", "vfp-queue", "ftray"):
            self.assertIn(value, parser.ids)

    def test_controles_reais_do_player_preservados(self):
        for selector in ("/api/pausa", "/api/anterior", "/api/pular", "/api/modos", "/api/fav"):
            self.assertIn(selector, JS)
        self.assertIn("abrirFilaTray", JS)
        self.assertIn("baixarManual", JS)

    def test_capa_tem_proporcao_quadrada_e_enquadramento(self):
        self.assertIn("aspect-ratio: 1 / 1", CSS)
        self.assertIn("object-fit: cover!important", CSS)
        self.assertIn("object-position: 50% 50%!important", CSS)

    def test_responsividade_e_movimento_reduzido(self):
        self.assertIn("@media (max-height: 720px)", CSS)
        self.assertIn("@media (max-width: 370px)", CSS)
        self.assertIn("@media (prefers-reduced-motion: reduce)", CSS)

    def test_letras_sincronizadas_tem_provedor_e_estado_de_fallback(self):
        self.assertIn('id="vfp-lyrics"', HTML)
        self.assertIn('https://lrclib.net/api/get?', JS)
        self.assertIn('syncedLyrics', JS)
        self.assertIn('atualizarLinhaLetra', JS)
        self.assertIn('Não encontramos letras para esta música.', JS)

    def test_visualizador_removido_e_gestos_preservados(self):
        NEXT = (ASSETS / 'css' / 'vybe-player-next.css').read_text(encoding='utf-8')
        self.assertNotIn('vfp-visualizer', HTML)
        self.assertNotIn('vfp-visualizer', JS)
        self.assertNotIn('visualizer-open', JS)
        self.assertNotIn('Visualizador', HTML)
        self.assertIn('repeat(3,minmax(0,1fr))', NEXT)
        self.assertIn("api('/api/pular',{})", JS)
        self.assertIn("api('/api/anterior',{})", JS)
        self.assertIn("fecharPlayer()", JS)

    def test_cores_dinamicas_nao_sao_sobrepostas_por_verde_fixo(self):
        NEXT = (ASSETS / 'css' / 'vybe-player-next.css').read_text(encoding='utf-8')
        REFRESH = (ASSETS / 'css' / 'vybe-player-refresh.css').read_text(encoding='utf-8')
        REDESIGN = (ASSETS / 'css' / 'vybe-redesign.css').read_text(encoding='utf-8')
        self.assertIn("const imagemCapa = thumb(a.id || a.vid || '')", JS)
        self.assertIn("--track-accent", JS)
        self.assertIn("--cover-image", JS)
        self.assertIn("var(--c1", REFRESH)
        self.assertIn("var(--cover-image,none)", REFRESH)
        bloco_player = REDESIGN.split("#vybe-fullplayer .vfp-bg {", 1)[1].split("}", 1)[0]
        self.assertNotIn("rgba(30, 215, 96", bloco_player)
        self.assertIn("var(--track-accent", NEXT)


if __name__ == "__main__":
    unittest.main()
