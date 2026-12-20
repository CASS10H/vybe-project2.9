"""2.2: rádio manual, tops e área de dados (LGPD); controles de recomendação foram removidos.

Os testes rodam a função real no Node quando ele existe; o resto é conferência
estrutural de HTML/JS/CSS, que pega id trocado ou botão sem listener.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

PASTA = Path(__file__).resolve().parents[2] / "assets" / "bot-musica"
PAINEL_JS = PASTA / "js" / "painel.js"
PAINEL_HTML = PASTA / "painel.html"
PAINEL_CSS = PASTA / "css" / "painel.css"


def _js() -> str:
    return PAINEL_JS.read_text(encoding="utf-8")


def _html() -> str:
    return PAINEL_HTML.read_text(encoding="utf-8")


def _corpo(funcao: str) -> str:
    """Trecho da função; aceita `function x()` e a forma `const x = () =>`."""
    js = _js()
    for marca in (f"function {funcao}(", f"const {funcao} = "):
        if marca in js:
            inicio = js.index(marca)
            if js[:inicio].rstrip().endswith("async"):
                inicio = js.rindex("async", 0, inicio)
            if marca.startswith("const"):
                return js[inicio:js.index(";\n", inicio) + 1]
            return js[inicio:js.index("\n}\n", inicio) + 3]
    raise AssertionError(f"{funcao} não existe no painel.js")


class BotoesTests(unittest.TestCase):
    def test_card_da_biblioteca_preserva_radio_manual_sem_feedback_de_recomendacao(self):
        corpo = _corpo("cardLib")

        self.assertIn("data-radio=", corpo)
        self.assertNotIn("data-naogostei=", corpo)

    def test_handler_da_radio_manual_permanece_sem_feedback_automatico(self):
        js = _js()

        self.assertIn("d.radio !== undefined", js)
        self.assertIn("await iniciarRadio(+d.radio)", js)
        self.assertNotIn("d.naogostei", js)
        self.assertNotIn("/feedback', {gostei: false}", js)


class AreaDeDadosTests(unittest.TestCase):
    def test_ids_do_html_existem(self):
        html = _html()
        for ident in ("dados-baixar", "dados-excluir", "dados-exclusao", "dados-codigo",
                      "dados-confirmar", "dados-cancelar", "dados-status", "stats-tops",
                      "stats-resumo"):
            self.assertIn(f'id="{ident}"', html)

    def test_cada_botao_novo_tem_listener(self):
        js = _js()
        for ident in ("dados-baixar", "dados-excluir", "dados-confirmar", "dados-cancelar"):
            self.assertIn(f"$('#{ident}').addEventListener", js)

    def test_exclusao_usa_metodo_delete(self):
        corpo = _corpo("confirmarExclusaoConta")

        self.assertIn("'/api/conta/exclusao', {codigo}, 'DELETE'", corpo)

    def test_exclusao_cancela_quando_codigo_nao_tem_seis_digitos(self):
        corpo = _corpo("confirmarExclusaoConta")

        self.assertIn(r"\d{6}", corpo)
        self.assertIn("Digite os 6 dígitos", corpo)

    def test_tops_e_chamado_ao_abrir_sistema(self):
        self.assertIn("loadEscuta(); loadStatsResumo();", _js())


class CSSTests(unittest.TestCase):
    def test_classes_novas_estao_no_css(self):
        css = PAINEL_CSS.read_text(encoding="utf-8")

        for classe in (".stats-tops", ".stats-top"):
            self.assertIn(classe, css)


HARNESS = "global.esc = v => String(v ?? '');\n"


@unittest.skipUnless(shutil.which("node"), "Node.js não instalado")
class ResumoNoNodeTests(unittest.TestCase):
    def test_resumo_mostra_tops_e_tempo(self):
        corpo = _corpo("loadStatsResumo")
        alvo = {"innerHTML": "", "textContent": ""}
        script = f"""
{HARNESS}
const alvo = {json.dumps(alvo)};
global.document = {{}};
global.$ = sel => sel === '#stats-resumo' || sel === '#stats-tops' ? alvo : null;
global.api = async () => ({{
  ok: true, dias: 30, total_segundos: 5400, total_faixas: 9,
  artistas: [{{artista: 'Ana', faixas: 3, segundos: 3600}}],
  faixas: [{{id: 'x', titulo: 'Hit', artista: 'Ana', vezes: 4, segundos: 900}}],
}});
{corpo}
loadStatsResumo().then(() => console.log(JSON.stringify(alvo)));
"""
        saida = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(saida.returncode, 0, saida.stderr)
        resultado = json.loads(saida.stdout.strip().splitlines()[-1])
        self.assertIn("1,5 h", resultado["textContent"])
        self.assertIn("Ana", resultado["innerHTML"])
        self.assertIn("Hit", resultado["innerHTML"])

    def test_sem_escuta_mostra_texto_neutro(self):
        corpo = _corpo("loadStatsResumo")
        alvo = {"innerHTML": "sujo", "textContent": ""}
        script = f"""
{HARNESS}
const alvo = {json.dumps(alvo)};
global.document = {{}};
global.$ = sel => sel === '#stats-resumo' || sel === '#stats-tops' ? alvo : null;
global.api = async () => ({{ok: true, total_segundos: 0, total_faixas: 0, artistas: [], faixas: []}});
{corpo}
loadStatsResumo().then(() => console.log(JSON.stringify(alvo)));
"""
        saida = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(saida.returncode, 0, saida.stderr)
        resultado = json.loads(saida.stdout.strip().splitlines()[-1])
        self.assertEqual(resultado["textContent"], "Nada registrado nos últimos 30 dias.")
        self.assertEqual(resultado["innerHTML"], "")


if __name__ == "__main__":
    unittest.main()
