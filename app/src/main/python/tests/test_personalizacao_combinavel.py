"""Testes da personalização modular e combinável do VYBE."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT.parent / "assets" / "bot-musica"
HTML = (ASSETS / "painel.html").read_text(encoding="utf-8")
JS = (ASSETS / "js" / "painel.js").read_text(encoding="utf-8")
CSS = (ASSETS / "css" / "vybe-personalizacao.css").read_text(encoding="utf-8")
DESIGN = (ASSETS / "css" / "design-1-8-4.css").read_text(encoding="utf-8")


class CarregamentoTests(unittest.TestCase):
    def test_folha_nova_carregada_depois_do_acabamento(self):
        self.assertLess(HTML.index('css/vybe-refined.css"'), HTML.index('css/vybe-personalizacao.css"'))
        self.assertTrue((ASSETS / "css" / "vybe-personalizacao.css").is_file())

    def test_todos_os_temas_selecionaveis_tem_regra(self):
        temas = re.findall(r'<option value="([a-z-]+)">', HTML[HTML.index('id="ap_tema"'):HTML.index('</select>', HTML.index('id="ap_tema"'))])
        css = DESIGN + CSS
        for tema in temas:
            if tema != "escuro":
                self.assertIn(f'data-tema="{tema}"', css, tema)


class OpcoesIndependentesTests(unittest.TestCase):
    def test_eixos_de_personalizacao_estao_no_html_e_no_motor(self):
        ids = ("ap_tema", "ap_fonte", "ap_icones", "ap_anim", "ap_texto", "ap_superficie",
               "ap_cantos", "ap_densidade", "ap_capas", "ap_botoes", "ap_barra", "ap_player")
        for ident in ids:
            with self.subTest(ident=ident):
                self.assertIn(f'id="{ident}"', HTML)
                self.assertIn(ident.removeprefix("ap_"), JS)

    def test_as_combinacoes_nao_dependem_de_tema_fechado(self):
        for token in ("superficie", "cantos", "densidade", "texto", "capas", "botoes", "barra"):
            self.assertIn(f"raiz.dataset.{token} = apValor('{token}')", JS)
            self.assertIn(f'data-{token}="', CSS)

    def test_cor_personalizada_tem_calculo_de_contraste(self):
        self.assertIn('id="ap_cor_personalizada"', HTML)
        self.assertIn("function aplicarCorPersonalizada(hex)", JS)
        self.assertIn("contrasteCor(1, l)", JS)
        self.assertIn("contrasteCor(0, l)", JS)
        self.assertIn("--acgrad", JS)

    def test_paletas_padrao_mantem_contraste_de_texto_legivel(self):
        bloco = JS[JS.index("const PALETTES = {"):JS.index("};", JS.index("const PALETTES = {")) + 2]
        def luminancia(cor):
            valores = [int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            valores = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in valores]
            return .2126 * valores[0] + .7152 * valores[1] + .0722 * valores[2]
        def contraste(a, b):
            a, b = luminancia(a), luminancia(b)
            return (max(a, b) + .05) / (min(a, b) + .05)
        pares = re.findall(r"(\w+):\{ac:'(#[0-9a-fA-F]{6})'.*?onac:'(#[0-9a-fA-F]{3,6})'", bloco)
        self.assertGreaterEqual(len(pares), 14)
        for nome, fundo, texto in pares:
            with self.subTest(paleta=nome):
                self.assertGreaterEqual(contraste(fundo, texto), 4.5)


class PresetsESalvamentoTests(unittest.TestCase):
    def test_presets_prontos_estao_disponiveis(self):
        for preset in ("vybe", "oceano", "floresta", "lavanda", "areia", "oled", "vinho", "cafe"):
            self.assertIn(f'data-ap-preset="{preset}"', HTML)
            self.assertIn(f'  {preset}:', JS)

    def test_edicao_depois_do_preset_e_permitida(self):
        self.assertIn("function aplicarPresetAparencia", JS)
        self.assertIn("Você pode alterar qualquer opção depois", JS)
        self.assertIn("Object.keys(APARENCIA).forEach(chave => $('#ap_' + chave)", JS)

    def test_salvar_aplicar_e_excluir_combinacoes(self):
        for ident in ("ap_combo_nome", "ap_combo_save", "ap_combo_select", "ap_combo_apply", "ap_combo_delete"):
            self.assertIn(f'id="{ident}"', HTML)
        for fn in ("salvarComboAparencia", "aplicarComboAparencia", "excluirComboAparencia", "renderCombosAparencia"):
            self.assertIn(f"function {fn}(", JS)
        self.assertIn("vybe_appearance_combos", JS)
        self.assertIn("Object.keys(combos).length >= 8", JS)

    def test_reset_preserva_combinacoes_salvas_mas_restaura_visual(self):
        inicio = JS.index("function restaurarAparencia()")
        fim = JS.index("Object.keys(APARENCIA).forEach(chave", inicio)
        bloco = JS[inicio:fim]
        self.assertIn("localStorage.removeItem('vybe_cor_personalizada')", bloco)
        self.assertIn("setPalette('spotify')", bloco)
        self.assertNotIn("vybe_appearance_combos", bloco)


class AcessibilidadeECompatibilidadeTests(unittest.TestCase):
    def test_previa_e_painel_de_combinacoes_sao_identificaveis(self):
        self.assertIn('id="ap-preview"', HTML)
        self.assertIn('aria-live="polite"', HTML)
        self.assertIn('role="group" aria-label="Combinações de aparência"', HTML)

    def test_barra_iconica_mantem_rotulo_acessivel(self):
        self.assertIn('aria-label="Início"', HTML)
        self.assertIn('html[data-barra="iconica"] .tabs button>span {display:none}', CSS)

    def test_css_novo_nao_exige_color_mix(self):
        self.assertNotIn("color-mix(", CSS)

    def test_temas_claros_ajustam_controles(self):
        self.assertIn('html[data-claro="1"] {color-scheme:light;', CSS)
        self.assertIn('--ref-line:rgba(20,30,24,.11)', CSS)
        self.assertIn('html[data-claro="1"] input', CSS)


if __name__ == "__main__":
    unittest.main()
