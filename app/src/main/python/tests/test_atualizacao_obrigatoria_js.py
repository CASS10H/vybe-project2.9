"""Tela de atualização obrigatória (HTML/CSS/JS) sem aparelho.

O bloco de JS é extraído do `painel.js` e rodado no Node com um DOM mínimo, para
provar o comportamento: mensagem por `textContent`, fundo inerte, foco no botão,
`Esc` que não fecha, erro de rede que não bloqueia e instalação pela ponte nativa.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[2] / "assets" / "bot-musica"
PAINEL_JS = ASSETS / "js" / "painel.js"
PAINEL_HTML = ASSETS / "painel.html"
CSS = ASSETS / "css" / "vybe-redesign.css"

HARNESS = r"""
const fs = require('fs');
const fonte = fs.readFileSync(process.argv[process.argv.length - 1], 'utf8');
const ini = fonte.indexOf('/* ---- atualização obrigatória');
const fim = fonte.indexOf('function m3uParaTexto');
if (ini < 0 || fim < 0 || fim < ini) { console.log(JSON.stringify({erro: 'bloco não encontrado'})); process.exit(0); }
const bloco = fonte.slice(ini, fim);

const escritos = {};
const elementos = new Map();
const focos = [];
const eventos = {};
const intervalos = [];
let fetchChamadas = 0;
let respostaFetch = null;
let respostaApi = {};

function criarEl(id) {
  const attrs = new Map();
  const classes = new Set();
  const el = {
    id, style: {}, filhos: [], disabled: false,
    get textContent() { return this._txt || ''; },
    set textContent(v) { this._txt = v; escritos[id + '.textContent'] = v; },
    get innerHTML() { return this._html || ''; },
    set innerHTML(v) { this._html = v; escritos[id + '.innerHTML'] = v; this.filhos = []; },
    classList: {
      add: c => classes.add(c),
      remove: c => classes.delete(c),
      contains: c => classes.has(c),
      toggle: (c, on) => { if (on === undefined) { classes.has(c) ? classes.delete(c) : classes.add(c); } else if (on) { classes.add(c); } else { classes.delete(c); } },
    },
    setAttribute: (k, v) => attrs.set(k, String(v)),
    removeAttribute: k => attrs.delete(k),
    getAttribute: k => (attrs.has(k) ? attrs.get(k) : null),
    hasAttribute: k => attrs.has(k),
    appendChild: n => { el.filhos.push(n); },
    addEventListener: (tipo, fn) => { el.ouvintes = el.ouvintes || {}; el.ouvintes[tipo] = fn; },
    focus: () => { focos.push(id); documento.activeElement = el; },
    getClientRects: () => [{}],
    closest: sel => (sel === '.hide' && classes.has('hide') ? el : null),
    classes,
  };
  return el;
}

function el(sel) {
  const id = sel.replace(/^#/, '');
  if (!elementos.has(id)) elementos.set(id, criarEl(id));
  return elementos.get(id);
}

const documento = {
  activeElement: null,
  documentElement: { classList: criarEl('html').classList },
  querySelector: sel => (sel.startsWith('#') ? el(sel) : null),
  querySelectorAll: () => ['uo-baixar', 'uo-tentar', 'uo-instalar', 'uo-link', 'uo-cancelar']
    .map(el).filter(e => !e.classes.has('hide')),
  createElement: () => ({ textContent: '', tagName: 'li' }),
  contains: () => true,
  addEventListener: (tipo, fn) => { eventos[tipo] = fn; },
  visibilityState: 'visible',
};

const janela = { open: () => { janela.abriu = true; },
                 VybeApp: {instalar: c => { janela.instalou = c; }} };
const api = async (caminho) => {
  apiChamadas.push(caminho);
  return respostaApi[caminho] || {};
};
const apiChamadas = [];

const corpo = bloco + `
return {mostrarAtualizacaoObrigatoria, esconderAtualizacaoObrigatoria,
        verificarAtualizacaoObrigatoria, uoBaixar, uoInstalar, uoAbrirLink, uoCancelar,
        estado: () => ({visivel: uoVisivel, dados: uoDados, verificando: uoVerificando})};`;

const fabrica = new Function('$', 'api', 'fmtBytes', 'window', 'document', 'fetch',
  'setInterval', 'clearInterval', 'setTimeout', 'clearTimeout', 'AbortController', 'logado', corpo);
const uo = fabrica(el, api, v => v + ' B', janela, documento,
  async (url) => {
    fetchChamadas += 1;
    if (!respostaFetch) throw new Error('sem rede');
    return respostaFetch(url);
  },
  (fn, ms) => { intervalos.push({fn, ms}); return intervalos.length; },
  () => {}, fn => fn(), () => {}, AbortController, true);

const dados = (extra) => Object.assign({
  ok: true, obrigatoria: true, minima: 89, mensagem: 'Atualize para continuar.',
  atual: {versao: '1.0.7', code: 88, plataforma: 'android'},
  nova: {versao: '1.0.8', code: 89, url: 'https://github.com/x/y/releases/download/v1.0.8/VYBE-1.0.8.apk',
         bytes: 10, notas: ['nota um', 'nota dois']},
  versoes: [],
}, extra || {});

const resultados = {};
const testes = [];
const teste = (nome, fn) => testes.push({nome, fn});
const igual = (a, b, msg) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error((msg || '') + ' esperado ' + JSON.stringify(b) + ', veio ' + JSON.stringify(a)); };
const verdade = (v, msg) => { if (!v) throw new Error(msg || 'esperado verdadeiro'); };

teste('mostra a mensagem do servidor por textContent', () => {
  uo.mostrarAtualizacaoObrigatoria(dados());
  igual(el('#uo-msg').textContent, 'Atualize para continuar.');
  igual(escritos['uo-msg.innerHTML'], undefined, 'a mensagem não pode ir por innerHTML');
  verdade(!el('#update-obrigatoria').classes.has('hide'), 'overlay visível');
  verdade(!el('#update-obrigatoria').hasAttribute('hidden'), 'sem atributo hidden');
});

teste('fundo inerte e foco no botão de atualizar', () => {
  verdade(el('#app').hasAttribute('inert'), '#app inerte');
  igual(el('#app').getAttribute('aria-hidden'), 'true');
  igual(focos[focos.length - 1], 'uo-baixar');
});

teste('versões e notas aparecem', () => {
  const texto = el('#uo-versoes').textContent;
  verdade(texto.includes('1.0.7') && texto.includes('1.0.8'), texto);
  igual(el('#uo-notas').filhos.length, 2);
  igual(el('#uo-notas').filhos[0].textContent, 'nota um');
});

teste('mensagem vazia cai no texto padrão', () => {
  uo.mostrarAtualizacaoObrigatoria(dados({mensagem: '   '}));
  verdade(el('#uo-msg').textContent.startsWith('Esta versão do VYBE'));
});

teste('Esc não fecha o diálogo', () => {
  let bloqueou = false;
  eventos.keydown({key: 'Escape', preventDefault: () => { bloqueou = true; }, stopPropagation: () => {}});
  verdade(bloqueou, 'preventDefault no Esc');
  verdade(!el('#update-obrigatoria').classes.has('hide'), 'continua aberto');
  verdade(uo.estado().visivel);
});

teste('esconder devolve o foco e libera o fundo', () => {
  uo.esconderAtualizacaoObrigatoria();
  verdade(el('#update-obrigatoria').classes.has('hide'));
  verdade(!el('#app').hasAttribute('inert'));
  verdade(!uo.estado().visivel);
});

teste('sem ponte nativa (PC) oferece o link do APK', () => {
  const ponte = janela.VybeApp;
  delete janela.VybeApp;
  uo.mostrarAtualizacaoObrigatoria(dados());
  verdade(el('#uo-link').classes.has('hide') === false, 'link visível');
  verdade(el('#uo-baixar').classes.has('hide') === true, 'sem instalar no PC');
  igual(focos[focos.length - 1], 'uo-link');
  uo.esconderAtualizacaoObrigatoria();
  janela.VybeApp = ponte;
});

teste('com ponte nativa o botão de baixar aparece', () => {
  uo.mostrarAtualizacaoObrigatoria(dados());
  verdade(el('#uo-baixar').classes.has('hide') === false);
  verdade(el('#uo-link').classes.has('hide') === true);
});

teste('verificar mostra quando o servidor manda bloquear', async () => {
  uo.esconderAtualizacaoObrigatoria();
  respostaFetch = async () => ({ok: true, json: async () => dados()});
  await uo.verificarAtualizacaoObrigatoria();
  verdade(uo.estado().visivel, 'deveria bloquear');
  uo.esconderAtualizacaoObrigatoria();
});

teste('erro de rede não bloqueia', async () => {
  respostaFetch = async () => { throw new Error('offline'); };
  await uo.verificarAtualizacaoObrigatoria();
  verdade(!uo.estado().visivel, 'não pode bloquear sem manifesto');
});

teste('resposta 401 não bloqueia', async () => {
  respostaFetch = async () => ({ok: false, status: 401, json: async () => ({})});
  await uo.verificarAtualizacaoObrigatoria();
  verdade(!uo.estado().visivel);
});

teste('obrigatoria=false não bloqueia', async () => {
  respostaFetch = async () => ({ok: true, json: async () => dados({obrigatoria: false})});
  await uo.verificarAtualizacaoObrigatoria();
  verdade(!uo.estado().visivel);
});

teste('duas verificações ao mesmo tempo viram uma', async () => {
  const antes = fetchChamadas;
  respostaFetch = async () => ({ok: true, json: async () => dados({obrigatoria: false})});
  await Promise.all([uo.verificarAtualizacaoObrigatoria(), uo.verificarAtualizacaoObrigatoria()]);
  igual(fetchChamadas - antes, 1);
});

teste('baixar mostra progresso e libera instalar', async () => {
  uo.mostrarAtualizacaoObrigatoria(dados());
  respostaApi['/api/atualizacao/baixar'] = {};
  await uo.uoBaixar();
  verdade(apiChamadas.includes('/api/atualizacao/baixar'));
  verdade(!el('#uo-barra-wrap').classes.has('hide'));
  const acompanhar = intervalos[intervalos.length - 1].fn;
  respostaApi['/api/atualizacao/progresso'] = {estado: 'baixando', baixado: 5, total: 10};
  await acompanhar();
  igual(el('#uo-barra').style.width, '50%');
  respostaApi['/api/atualizacao/progresso'] = {estado: 'pronto', baixado: 10, total: 10, caminho: '/dados/atualizacoes/VYBE-1.0.8.apk', versao: '1.0.8'};
  await acompanhar();
  verdade(!el('#uo-instalar').classes.has('hide'), 'botão instalar visível');
  igual(focos[focos.length - 1], 'uo-instalar');
});

teste('instalar chama a ponte nativa com o caminho baixado', () => {
  uo.uoInstalar();
  igual(janela.instalou, '/dados/atualizacoes/VYBE-1.0.8.apk');
});

teste('erro no download mostra "Tentar de novo" e mantém o bloqueio', async () => {
  respostaApi['/api/atualizacao/baixar'] = {erro: 'sem espaço'};
  await uo.uoBaixar();
  igual(el('#uo-erro').textContent, 'sem espaço');
  verdade(!el('#uo-tentar').classes.has('hide'));
  verdade(uo.estado().visivel, 'bloqueio continua');
});

teste('ciclo de 6 horas e retorno ao app estão ligados', () => {
  verdade(intervalos.some(i => i.ms === 6 * 60 * 60 * 1000), 'faltou o ciclo de 6 h');
  verdade(typeof eventos.visibilitychange === 'function', 'faltou visibilitychange');
});

(async () => {
  for (const {nome, fn} of testes) {
    try { await fn(); resultados[nome] = 'ok'; }
    catch (e) { resultados[nome] = 'falhou: ' + e.message; }
  }
  process.stdout.write(JSON.stringify(resultados));
})();
"""


@unittest.skipUnless(shutil.which("node"), "Node não está instalado")
class ComportamentoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        processo = subprocess.run(["node", "-e", HARNESS, str(PAINEL_JS)],
                                  capture_output=True, text=True, timeout=120)
        cls.saida = processo.stdout.strip()
        cls.erro = processo.stderr.strip()

    def test_harness_rodou(self):
        self.assertTrue(self.saida, f"sem saída do Node: {self.erro[:400]}")
        self.resultados = json.loads(self.saida)
        self.assertNotIn("erro", self.resultados)

    def test_todos_os_casos(self):
        if not self.saida:
            self.skipTest("o harness não produziu saída; veja test_harness_rodou")
        self.resultados = json.loads(self.saida)
        falhas = {k: v for k, v in self.resultados.items() if v != "ok"}
        self.assertFalse(falhas, f"casos com falha: {falhas}")


class EstruturaTests(unittest.TestCase):
    def setUp(self):
        self.html = PAINEL_HTML.read_text(encoding="utf-8")
        self.js = PAINEL_JS.read_text(encoding="utf-8")
        self.css = CSS.read_text(encoding="utf-8")

    def test_overlay_fora_do_app(self):
        app = self.html.index('<div id="app"')
        overlay = self.html.index('id="update-obrigatoria"')
        self.assertLess(app, overlay)
        # a barra de abas é o último bloco do #app; o overlay vem depois dela
        self.assertLess(self.html.index('<nav class="tabs"'), overlay)

    def test_dialogo_acessivel(self):
        trecho = self.html[self.html.index('id="update-obrigatoria"'):]
        trecho = trecho[:trecho.index('<script')]
        self.assertIn('role="alertdialog"', trecho)
        self.assertIn('aria-modal="true"', trecho)
        self.assertIn('aria-labelledby="uo-titulo"', trecho)
        self.assertIn('aria-describedby="uo-msg"', trecho)
        self.assertIn('aria-live="polite"', trecho)
        self.assertIn('id="uo-baixar"', trecho)
        self.assertIn('id="uo-instalar"', trecho)
        self.assertIn('id="uo-link"', trecho)

    def test_sem_botao_de_fechar(self):
        self.assertNotIn("uo-fechar", self.html)
        self.assertNotIn("uo_fechar", self.js)
        self.assertNotIn("data-uo-fechar", self.html)

    def test_css_cobre_o_overlay(self):
        self.assertIn("#update-obrigatoria", self.css)
        self.assertIn("#update-obrigatoria[hidden]", self.css)
        self.assertIn(".uo-card", self.css)

    def test_verificacao_no_boot(self):
        inicio = self.js.index("async function iniciar()")
        fim = self.js.index("/* O campo de identificação aceita os dois")
        self.assertIn("verificarAtualizacaoObrigatoria();", self.js[inicio:fim])

    def test_sintaxe_do_painel(self):
        if not shutil.which("node"):
            self.skipTest("Node não está instalado")
        processo = subprocess.run(["node", "--check", str(PAINEL_JS)],
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(processo.returncode, 0, processo.stderr[:400])


if __name__ == "__main__":
    unittest.main()
