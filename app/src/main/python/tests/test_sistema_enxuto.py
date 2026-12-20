"""Tela Sistema enxuta: poucos itens à vista, o resto em blocos recolhíveis.

O diagnóstico saiu do menu "Mais" e passou a abrir com cinco toques na versão instalada.
"""
import json
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

PASTA = Path(__file__).resolve().parents[2] / "assets" / "bot-musica"
HTML = (PASTA / "painel.html").read_text(encoding="utf-8")
JS = (PASTA / "js" / "painel.js").read_text(encoding="utf-8")
CSS = (PASTA / "css" / "painel.css").read_text(encoding="utf-8")
VAZIAS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
          "meta", "param", "source", "track", "wbr", "use"}


class _Filhos(HTMLParser):
    def __init__(self, painel="tab-sis"):
        super().__init__(convert_charrefs=True)
        self.alvo = painel
        self.profundidade = 0
        self.dentro = False
        self.base = 0
        self.filhos = []

    def handle_starttag(self, tag, attrs):
        if tag in VAZIAS:
            return
        self.profundidade += 1
        atributos = dict(attrs)
        if not self.dentro and atributos.get("id") == self.alvo:
            self.dentro, self.base = True, self.profundidade
            return
        if self.dentro and self.profundidade == self.base + 1:
            self.filhos.append((tag, atributos.get("id") or "", atributos.get("class") or ""))

    def handle_endtag(self, tag):
        if tag in VAZIAS:
            return
        if self.dentro and self.profundidade == self.base:
            self.dentro = False
        self.profundidade -= 1


def _filhos(painel="tab-sis"):
    parser = _Filhos(painel)
    parser.feed(HTML)
    return parser.filhos


class SistemaEnxutoTest(unittest.TestCase):
    def test_poucos_itens_abertos(self):
        cartoes = [f for f in _filhos() if f[0] == "div" and "card" in f[2].split()]
        self.assertEqual([f[1] for f in cartoes], ["update-card", "privacidade-card"])

    def test_grupos_recolhiveis(self):
        grupos = [f for f in _filhos() if f[0] == "details"]
        self.assertEqual([f[1] for f in grupos], ["sis-aparelhos", "sis-admin", "sis-tags", "sis-sobre"])
        for _, ident, classe in grupos:
            self.assertIn("sis-mais", classe.split(), ident)

    def test_administracao_comeca_oculta(self):
        for ident in ("sis-admin", "sis-tags"):
            trecho = HTML[HTML.index('id="%s"' % ident):]
            self.assertIn('style="display:none"', trecho[:60], ident)

    def test_nada_sumiu_de_verdade(self):
        for ident in ("update-card", "privacidade-card", "offline-card", "remoto-card",
                      "backup-card", "escuta-card", "convites-card", "vybe-about"):
            self.assertIn(f'id="{ident}"', HTML, ident)
        # a lista de contas saiu do app: sobrou só o convite de acesso
        for fora in ("admin-card", "admin-lista", "admin-atualizar"):
            self.assertNotIn(f'id="{fora}"', HTML)

    def test_sem_textao_no_topo(self):
        inicio = HTML.index('id="tab-sis"')
        hero = HTML[inicio:HTML.index('id="update-card"', inicio)]
        # O remake padronizou overline + título + uma linha de apoio nas sete telas;
        # o que não pode voltar é o parágrafo longo que empurrava o conteúdo para baixo.
        for texto in re.findall(r"<p[^>]*>(.*?)</p>", hero, re.S):
            self.assertLess(len(texto.strip()), 140, texto.strip()[:80])

    def test_diagnostico_fora_do_menu(self):
        self.assertNotIn('id="bdiag"', HTML)
        self.assertIn("cinco toques", JS)
        self.assertIn("$('#up_resumo').addEventListener", JS)
        self.assertIn('id="diag"', HTML)

    def test_bloco_admin_acompanha_os_convites(self):
        self.assertIn("function atualizarBlocoAdmin()", JS)
        self.assertEqual(JS.count("atualizarBlocoAdmin();"), 2)

    def test_arquivos_e_aba_propria(self):
        cartoes = [f[1] for f in _filhos("tab-arq") if f[0] == "div" and "card" in f[2].split()]
        self.assertEqual(cartoes, ["", "backup-card", "escuta-card"])
        self.assertFalse([f for f in _filhos("tab-arq") if f[0] == "details"])

    def test_menu_abre_a_aba_de_arquivos(self):
        self.assertIn('data-tab="arq"', HTML)
        self.assertIn("Arquivos e backup", HTML)
        self.assertIn("'arq']", JS)          # TAB_IDS
        self.assertIn("'cfg','arq'].includes(tab) ? 'mais'", JS)   # PRIMARY_TAB
        self.assertIn("if (tab === 'arq') { loadCache(); loadEspaco(); loadBackups(); loadEscuta(); loadStatsResumo(); }", JS)
        self.assertNotIn("if (tab === 'sis') { loadCache();", JS)

    def test_css_dos_grupos(self):
        self.assertIn("details.sis-mais>summary", CSS)
        self.assertIn("details.sis-mais[open]>summary .chev", CSS)


HARNESS = r"""
global.window = global;
const ouvintes = {};
global.$ = (sel) => ({addEventListener: (evento, fn) => { ouvintes[sel] = fn; }});
let aberturas = 0;
global.abrirDiagnostico = () => { aberturas += 1; };
"""

DRIVER = r"""
(async () => {
  const tocar = () => ouvintes['#up_resumo']({});
  const cenario = process.argv.slice(1)[0];
  if (cenario === 'cinco') { for (let i = 0; i < 5; i++) tocar(); }
  if (cenario === 'quatro') { for (let i = 0; i < 4; i++) tocar(); }
  if (cenario === 'lento') {
    for (let i = 0; i < 4; i++) tocar();
    await new Promise(r => setTimeout(r, 3200));
    tocar();
  }
  console.log(JSON.stringify({aberturas}));
})();
"""


def _bloco_toques(js):
    inicio = js.index("let toquesVersao = 0")
    return js[inicio:js.index("$('#diag_fechar')")]


@unittest.skipUnless(shutil.which("node"), "Node.js não instalado")
class DiagnosticoPorToquesTest(unittest.TestCase):
    def rodar(self, cenario):
        script = f"{HARNESS}\n{_bloco_toques(JS)}\n{DRIVER}"
        saida = subprocess.run(["node", "-e", script, cenario],
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(saida.returncode, 0, saida.stderr)
        return json.loads(saida.stdout.strip().splitlines()[-1])["aberturas"]

    def test_cinco_toques_abrem(self):
        self.assertEqual(self.rodar("cinco"), 1)

    def test_quatro_toques_nao_abrem(self):
        self.assertEqual(self.rodar("quatro"), 0)

    def test_toques_espacados_nao_contam(self):
        self.assertEqual(self.rodar("lento"), 0)


if __name__ == "__main__":
    unittest.main()
