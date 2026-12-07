"""Tela "Tags de perfil" do painel: comportamento do JS com um DOM mínimo.

Extrai o bloco `// ---- tags de perfil (administração)` do `painel.js` e roda no
Node, provando o que o admin vê e o que o app envia: lista com contagem, formulário
que não deixa mudar o código, botões de conceder/retirar com `aria-pressed`, apagar
em dois toques e a tela escondida para quem não é admin.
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
const ini = fonte.indexOf('// ---------------- tags de perfil (administração)');
const fim = fonte.indexOf('async function carregarConvites()');
if (ini < 0 || fim < 0) { console.log(JSON.stringify({erro: 'bloco não encontrado'})); process.exit(0); }
const bloco = fonte.slice(ini, fim);

const elementos = new Map();
const chamadas = [];
const toasts = [];
let respostaApi = {};
let respostaApiErro = null;

function criarEl(id) {
  const el = {
    id, value: '', checked: false, disabled: false, hidden: true,
    style: {}, dataset: {}, ouvintes: {},
    _txt: '', _html: '',
    get textContent() { return this._txt; },
    set textContent(v) { this._txt = String(v); },
    get innerHTML() { return this._html; },
    set innerHTML(v) { this._html = String(v); },
    classList: {
      _c: new Set(),
      add(c) { this._c.add(c); }, remove(c) { this._c.delete(c); },
      contains(c) { return this._c.has(c); },
    },
    addEventListener(tipo, fn) { (this.ouvintes[tipo] = this.ouvintes[tipo] || []).push(fn); },
    setAttribute(k, v) { this['attr_' + k] = String(v); },
    getAttribute(k) { return this['attr_' + k] === undefined ? null : this['attr_' + k]; },
    focus() { focos.push(id); },
    closest(sel) {
      const chave = sel.replace(/[[\]]/g, '').replace('data-', '')
        .replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      return this.dataset[chave] ? this : null;
    },
  };
  return el;
}
const focos = [];
function $(sel) {
  const id = sel.replace(/^#/, '');
  if (!elementos.has(id)) elementos.set(id, criarEl(id));
  return elementos.get(id);
}

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ic = nome => '<svg data-ic="' + nome + '"></svg>';
const toast = (msg, tipo) => toasts.push({msg, tipo});
const api = async (caminho, corpo, metodo) => {
  chamadas.push({caminho, corpo, metodo: metodo || (corpo === undefined ? 'GET' : 'POST')});
  if (respostaApiErro) throw new Error(respostaApiErro);
  if (typeof respostaApi === 'function') return respostaApi(caminho, corpo, metodo);
  return respostaApi;
};
const setTimeoutStub = () => 0;
const clearTimeoutStub = () => {};

const corpo = bloco + `
return {carregarTagsAdmin, renderTagsAdmin, abrirFormTag, fecharFormTag, salvarTagUI,
        apagarTagUI, renderPessoasTags, buscarPessoasTags, alternarTag, ligarTagsAdmin,
        catalogo: () => tagsCatalogo, editando: () => tagsEditando};`;

const fabrica = new Function('$', 'esc', 'ic', 'toast', 'api', 'setTimeout', 'clearTimeout', corpo);
const tags = fabrica($, esc, ic, toast, api, setTimeoutStub, clearTimeoutStub);

const CATALOGO = [
  {codigo: 'membro', rotulo: 'MEMBRO', descricao: 'Conta registrada', ordem: 1, concedivel: true,
   simbolo: 'user', classe: 't-membro', cor: '', usuarios: 3},
  {codigo: 'dj', rotulo: 'DJ <b>x</b>', descricao: '', ordem: 9, concedivel: true,
   simbolo: 'tag', classe: 't-custom', cor: '#f2c94c', usuarios: 1},
  {codigo: 'premium', rotulo: 'PREMIUM', descricao: 'Reservado', ordem: 9, concedivel: false,
   simbolo: 'tag', classe: 't-custom', cor: '#7ee787', usuarios: 0},
];

const resultados = {};
const testes = [];
const teste = (nome, fn) => testes.push({nome, fn});
const igual = (a, b, msg) => {
  if (JSON.stringify(a) !== JSON.stringify(b)) {
    throw new Error((msg || '') + ' esperado ' + JSON.stringify(b) + ', veio ' + JSON.stringify(a));
  }
};
const verdade = (v, msg) => { if (!v) throw new Error(msg || 'esperado verdadeiro'); };

teste('lista mostra contagem, descrição e escapa o rótulo', () => {
  respostaApi = {ok: true, catalogo: CATALOGO};
  return tags.carregarTagsAdmin().then(() => {
    const html = $('#tags-lista').innerHTML;
    verdade(html.includes('MEMBRO'));
    verdade(html.includes('3 pessoas'), 'contagem de pessoas');
    verdade(html.includes('1 pessoa'), 'singular');
    verdade(html.includes('DJ &lt;b&gt;x&lt;/b&gt;'), 'rótulo escapado');
    verdade(html.includes('não concedível'), 'aviso de tag reservada');
    verdade(html.includes('--tg-cor:#f2c94c'), 'cor estável na pílula');
    verdade(!$('#sis-tags').style.display, 'bloco de admin visível');
  });
});

teste('não admin não vê o bloco', () => {
  respostaApi = {ok: false, erro: 'Apenas o administrador gerencia tags.'};
  return tags.carregarTagsAdmin().then(() => {
    igual($('#sis-tags').style.display, 'none');
  });
});

teste('editar preenche o formulário e trava o código', () => {
  respostaApi = {ok: true, catalogo: CATALOGO};
  return tags.carregarTagsAdmin().then(() => {
    tags.abrirFormTag('dj');
    igual($('#tag-codigo').value, 'dj');
    igual($('#tag-codigo').disabled, true);
    igual($('#tag-rotulo').value, 'DJ <b>x</b>');
    igual($('#tags-form').hidden, false);
    verdade($('#tags-form-titulo').textContent.startsWith('Editar'));
    tags.fecharFormTag();
    igual($('#tags-form').hidden, true);
    tags.abrirFormTag('');
    igual($('#tag-codigo').disabled, false);
    igual($('#tag-codigo').value, '');
    igual($('#tag-concedivel').checked, true);
    igual($('#tag-ordem').value, '10');
  });
});

teste('salvar envia PUT com o código na rota', () => {
  respostaApi = {ok: true, tag: {codigo: 'dj', rotulo: 'DJ'}};
  chamadas.length = 0;
  tags.abrirFormTag('');
  $('#tag-codigo').value = 'dj';
  $('#tag-rotulo').value = '  DJ  ';
  $('#tag-desc').value = 'Toca sets';
  $('#tag-ordem').value = '7';
  $('#tag-concedivel').checked = false;
  return tags.salvarTagUI().then(() => {
    const envio = chamadas[0];
    igual(envio.caminho, '/api/admin/tags/dj');
    igual(envio.metodo, 'PUT');
    igual(envio.corpo.rotulo, 'DJ');
    igual(envio.corpo.descricao, 'Toca sets');
    igual(envio.corpo.ordem, 7);
    igual(envio.corpo.concedivel, false);
    verdade(toasts.some(t => t.msg.includes('DJ')), 'aviso de salvo');
  });
});

teste('salvar sem código avisa e não chama a API', () => {
  chamadas.length = 0;
  tags.abrirFormTag('');
  $('#tag-codigo').value = '';
  return tags.salvarTagUI().then(() => {
    igual(chamadas.length, 0);
    verdade($('#tag-msg').textContent.includes('código'));
  });
});

teste('erro do servidor aparece na mensagem', () => {
  respostaApi = {ok: false, erro: 'O código da tag precisa ter 2 a 20 caracteres.'};
  tags.abrirFormTag('');
  $('#tag-codigo').value = '9x';
  $('#tag-rotulo').value = 'DJ';
  return tags.salvarTagUI().then(() => {
    verdade($('#tag-msg').textContent.includes('2 a 20'), $('#tag-msg').textContent);
  });
});

teste('pessoas mostram só tags concedíveis e marcam o que a pessoa tem', () => {
  respostaApi = {ok: true, catalogo: CATALOGO};
  return tags.carregarTagsAdmin().then(() => {
    tags.renderPessoasTags([
      {handle: 'ana', nome: 'Ana', tags: [{codigo: 'membro'}]},
      {handle: 'bia', nome: 'Bia', tags: [{codigo: 'membro'}, {codigo: 'dj'}]},
    ]);
    const html = $('#tags-pessoas').innerHTML;
    verdade(html.includes('@ana') && html.includes('@bia'));
    verdade(!html.includes('PREMIUM'), 'tag não concedível não aparece');
    const membroAna = html.split('@ana')[1].split('</div>')[1];
    verdade(membroAna.includes('aria-pressed="true"'), 'ana tem MEMBRO');
    verdade(membroAna.includes('aria-pressed="false"'), 'ana não tem DJ');
  });
});

teste('conceder manda POST e retirar manda DELETE', () => {
  respostaApi = {ok: true, catalogo: CATALOGO, pessoas: []};
  chamadas.length = 0;
  return tags.alternarTag('ana', 'dj', true).then(() => {
    igual(chamadas[0].caminho, '/api/admin/tags');
    igual(chamadas[0].metodo, 'POST');
    igual(chamadas[0].corpo, {handle: 'ana', tag: 'dj'});
    chamadas.length = 0;
    return tags.alternarTag('ana', 'dj', false);
  }).then(() => {
    igual(chamadas[0].caminho, '/api/admin/tags/dj/ana');
    igual(chamadas[0].metodo, 'DELETE');
  });
});

teste('apagar exige dois toques', () => {
  respostaApi = {ok: true, catalogo: CATALOGO};
  chamadas.length = 0;
  return tags.apagarTagUI('dj', $('botao')).then(() => {
    igual(chamadas.length, 0, 'primeiro toque só arma');
    verdade($('#tag-msg').textContent.includes('Toque de novo'));
    return tags.apagarTagUI('dj', $('botao'));
  }).then(() => {
    igual(chamadas[0].caminho, '/api/admin/tags/dj');
    igual(chamadas[0].metodo, 'DELETE');
  });
});

teste('busca usa o termo digitado e desenha o resultado', () => {
  respostaApi = {ok: true, catalogo: CATALOGO,
                 pessoas: [{handle: 'aninha', nome: 'Aninha', tags: []}]};
  chamadas.length = 0;
  $('#tags-busca').value = '@anin';
  return tags.buscarPessoasTags().then(() => {
    verdade(chamadas[0].caminho.startsWith('/api/admin/tags/usuarios?busca='));
    verdade(chamadas[0].caminho.includes('anin'));
    verdade($('#tags-pessoas').innerHTML.includes('@aninha'));
  });
});

teste('clique no botão da pessoa alterna a tag', () => {
  respostaApi = {ok: true, catalogo: CATALOGO, pessoas: []};
  tags.renderPessoasTags([{handle: 'ana', nome: 'Ana', tags: [{codigo: 'membro'}]}]);
  tags.ligarTagsAdmin();
  const ouvinte = $('#tags-pessoas').ouvintes.click[0];
  chamadas.length = 0;
  const alvo = criarEl('botao-dj');
  alvo.dataset = {tagToggle: 'dj', handle: 'ana'};
  alvo.setAttribute('aria-pressed', 'false');
  ouvinte({target: alvo});
  igual(alvo.getAttribute('aria-pressed'), 'true');
  return new Promise(r => setImmediate(r)).then(() => {
    verdade(chamadas.some(c => c.metodo === 'POST' && c.corpo.tag === 'dj'));
  });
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
        self.assertNotIn("erro", json.loads(self.saida))

    def test_todos_os_casos(self):
        if not self.saida:
            self.skipTest("o harness não produziu saída; veja test_harness_rodou")
        falhas = {k: v for k, v in json.loads(self.saida).items() if v != "ok"}
        self.assertFalse(falhas, f"casos com falha: {falhas}")


class EstruturaTests(unittest.TestCase):
    def setUp(self):
        self.html = PAINEL_HTML.read_text(encoding="utf-8")
        self.js = PAINEL_JS.read_text(encoding="utf-8")
        self.css = CSS.read_text(encoding="utf-8")

    def test_card_de_tags_no_sistema(self):
        self.assertIn('id="sis-tags"', self.html)
        trecho = self.html[self.html.index('id="sis-tags"'):]
        trecho = trecho[:trecho.index("</details>")]
        for alvo in ('id="tags-lista"', 'id="tags-nova"', 'id="tags-form"', 'id="tag-codigo"',
                     'id="tag-rotulo"', 'id="tag-desc"', 'id="tag-ordem"', 'id="tag-concedivel"',
                     'id="tag-salvar"', 'id="tag-cancelar"', 'id="tags-busca"', 'id="tags-buscar"',
                     'id="tags-pessoas"', 'id="tag-msg"'):
            self.assertIn(alvo, trecho)
        self.assertIn('style="display:none"', trecho.split(">", 1)[0] + ">")

    def test_campos_tem_rotulo(self):
        for campo in ("tag-codigo", "tag-rotulo", "tag-desc", "tag-ordem"):
            self.assertIn(f'for="{campo}"', self.html)

    def test_css_da_pilula_e_da_tela(self):
        for regra in (".tg {", ".tg.t-custom", ".tags-lista", ".tag-item", ".tags-form",
                      ".tag-toggle", ".tag-pessoa"):
            self.assertIn(regra, self.css)

    def test_ligado_no_boot(self):
        self.assertIn("ligarTagsAdmin(); carregarTagsAdmin();", self.js)
        self.assertIn("if (tagsLigadas) return;", self.js)

    def test_usa_as_rotas_de_admin(self):
        for rota in ("'/api/admin/tags'", "'/api/admin/tags/'", "'/api/admin/tags/usuarios?busca='"):
            self.assertIn(rota, self.js)

    def test_sintaxe(self):
        if not shutil.which("node"):
            self.skipTest("Node não está instalado")
        for arquivo in (PAINEL_JS, ASSETS / "js" / "social.js"):
            processo = subprocess.run(["node", "--check", str(arquivo)],
                                      capture_output=True, text=True, timeout=60)
            self.assertEqual(processo.returncode, 0, processo.stderr[:400])


if __name__ == "__main__":
    unittest.main()
