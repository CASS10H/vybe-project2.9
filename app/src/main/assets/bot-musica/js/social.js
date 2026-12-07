/* VYBE — Social Music (2.8.0)
   Interface do Social: feed, pessoas, em alta, perfis e playlists compartilhadas.
   Usa os utilitários de js/painel.js ($, esc, ic, api, toast, fmt, navigateTab, S),
   carregado antes deste arquivo. Nenhum contador é calculado aqui: tudo vem do servidor. */
const SOC = {
  atividadeOk: false, eu: null, aba: 'feed', feedAba: 'seguindo', cursor: '', alta: null, perfil: null, playlist: null,
  carregando: false, seguindoAberto: false,
  form: { publico: true, compartilha: true, avatar: '', capa: '' } };

const socQuando = iso => {
  const t = Date.parse(iso || '');
  if (!t) return '';
  const seg = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (seg < 60) return 'agora';
  if (seg < 3600) return `há ${Math.floor(seg / 60)} min`;
  if (seg < 86400) return `há ${Math.floor(seg / 3600)} h`;
  if (seg < 604800) return `há ${Math.floor(seg / 86400)} d`;
  return new Date(t).toLocaleDateString('pt-BR');
};

const socIniciais = p => esc((p.nome || p.handle || '?').trim().charAt(0).toUpperCase() || '?');
const socAvatar = (p, classe = '') => `<span class="av soc-av ${classe}" data-l="${socIniciais(p)}">${p.avatar
  ? `<img src="${esc(p.avatar)}" alt="" referrerpolicy="no-referrer">` : `<b class="soc-ini" aria-hidden="true">${socIniciais(p)}</b>`}</span>`;

const socTag = t => `<span class="tg ${esc(t.classe || '')}"${t.cor ? ` style="--tg-cor:${esc(t.cor)}"` : ''}>${ic(t.simbolo || 'tag')}${esc(t.rotulo)}</span>`;
const socTags = tags => (tags || []).length
  ? `<span class="soc-tags">${tags.map(socTag).join('')}</span>`
  : '';

/* Estados: vazio compacto com ícone (e ação opcional) e esqueleto de carregamento. */
function socVazio(titulo, texto, opcoes = {}) {
  const acao = opcoes.acao
    ? `<button type="button" class="soc-vazio-acao"${opcoes.dado ? ' ' + opcoes.dado : ''}>${esc(opcoes.acao)}</button>`
    : '';
  return `<div class="soc-vazio">
    <span class="soc-vazio-ic">${ic(opcoes.icone || 'disc')}</span>
    <span class="soc-vazio-txt"><b>${esc(titulo)}</b>${texto ? `<p>${esc(texto)}</p>` : ''}</span>
    ${acao}
  </div>`;
}

function socEsqueleto(linhas = 2, tipo = 'post') {
  return `<div class="soc-sk-grupo" role="status" aria-label="Carregando" aria-busy="true">${
    Array.from({ length: linhas }, () => `<div class="soc-sk soc-sk-${tipo}" aria-hidden="true">
      <span class="soc-sk-av"></span>
      <span class="soc-sk-linhas"><i></i><i></i></span>
    </div>`).join('')}</div>`;
}

const socBotaoSeguir = p => `<button type="button" class="soc-seguir ${p.eu_sigo ? 'on' : ''}" data-seguir="${esc(p.id)}" aria-pressed="${p.eu_sigo ? 'true' : 'false'}">${p.eu_sigo ? ic('check') : ic('plus')}${p.eu_sigo ? 'Seguindo' : 'Seguir'}</button>`;

function socPessoa(p) {
  const motivo = p.motivo ? `<p class="soc-motivo">${esc(p.motivo)}</p>` : '';
  return `<article class="soc-pessoa" data-handle="${esc(p.handle)}">
    <button type="button" class="soc-pessoa-abrir" data-perfil="${esc(p.handle)}" aria-label="Abrir perfil de ${esc(p.nome || p.handle)}">
      ${socAvatar(p)}
      <span class="soc-pessoa-txt"><b>${esc(p.nome || p.handle)}</b><small>@${esc(p.handle)}</small>${motivo}
        <span class="soc-pessoa-nums">${p.seguidores} ${p.seguidores === 1 ? 'seguidor' : 'seguidores'} · ${p.publicacoes} ${p.publicacoes === 1 ? 'publicação' : 'publicações'}</span>
      </span>
    </button>
    ${socTags(p.tags)}
    ${socBotaoSeguir(p)}
  </article>`;
}

/* Card de publicação: autor no topo, comentário e a música com a capa em destaque. */
function socPost(p, opcoes = {}) {
  const autor = p.autor || {};
  const meu = SOC.eu && String(autor.id) === String(SOC.eu.id);
  const faixa = p.faixa || {};
  const pl = p.playlist || {};
  const tocar = `data-socplay="${esc(faixa.id || '')}" data-titulo="${esc(faixa.titulo || '')}" data-artista="${esc(faixa.artista || '')}"`;
  const corpo = p.tipo === 'playlist'
    ? `<div class="soc-mus soc-mus-pl">
         <button type="button" class="soc-mus-abrir" data-plsocial="${esc(pl.id || '')}" aria-label="Abrir playlist ${esc(pl.nome || '')}">
           <span class="soc-mus-capa">${pl.capa ? `<img src="${esc(pl.capa)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('lib')}</span>
           <span class="soc-mus-txt"><small>PLAYLIST</small><b>${esc(pl.nome || 'Playlist')}</b><span>${pl.faixas || 0} músicas${pl.publica ? '' : ' · indisponível'}</span></span>
         </button>
         <button type="button" class="soc-mus-play" data-plsocial="${esc(pl.id || '')}" aria-label="Ver playlist">${ic('chevron')}</button>
       </div>`
    : `<div class="soc-mus">
         <button type="button" class="soc-mus-abrir" ${tocar} aria-label="Tocar ${esc(faixa.titulo || 'faixa')}">
           <span class="soc-mus-capa">${faixa.capa ? `<img src="${esc(faixa.capa)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc')}</span>
           <span class="soc-mus-txt"><small>FAIXA</small><b>${esc(faixa.titulo || 'Faixa')}</b><span>${esc(faixa.artista || '')}</span></span>
         </button>
         <button type="button" class="soc-mus-play" ${tocar} aria-label="Tocar agora">${ic('play', 'f')}</button>
       </div>`;
  return `<article class="soc-post">
    <header class="soc-post-top">
      <button type="button" class="soc-post-autor" data-perfil="${esc(autor.handle || '')}" aria-label="Abrir perfil de ${esc(autor.nome || autor.handle || '')}">
        ${socAvatar(autor)}<span><b>${esc(autor.nome || autor.handle || '')}</b><small>@${esc(autor.handle || '')} · ${esc(socQuando(p.criado))}</small></span>
      </button>
      ${opcoes.tags === false ? '' : socTags(autor.tags)}
    </header>
    ${p.texto ? `<p class="soc-post-texto">${esc(p.texto)}</p>` : ''}
    ${corpo}
    ${meu ? `<footer class="soc-post-rodape"><span>Publicado por você</span><button type="button" class="soc-post-apagar" data-apagar="${esc(p.id)}">${ic('trash')}Apagar</button></footer>` : ''}
  </article>`;
}

/* ---------------- navegação ---------------- */
function socPintarAba() {
  $$('[data-social]').forEach(b => {
    const on = b.dataset.social === SOC.aba;
    b.classList.toggle('is-on', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  ['feed', 'pessoas', 'alta', 'minhas'].forEach(nome => $('#social-' + nome)?.classList.toggle('hide', nome !== SOC.aba));
}

function socIrPara(aba) {
  SOC.aba = aba;
  socPintarAba();
  if (aba === 'feed') socCarregarFeed(SOC.feedAba);
  if (aba === 'alta') socCarregarAlta();
  if (aba === 'minhas') socCarregarMinhas();
  if (aba === 'pessoas') socCarregarPessoas($('#social-busca')?.value || '');
}

/* Abrir a aba Social (também pelo histórico/hash, não só pelo toque na barra). */
function socAbrirSocial() {
  socPintarAba();
  socCarregarEu();
  if (SOC.aba === 'feed') socCarregarFeed(SOC.feedAba);
  if (SOC.aba === 'alta') socCarregarAlta();
  if (SOC.aba === 'minhas') socCarregarMinhas();
  if (SOC.aba === 'pessoas') socCarregarPessoas($('#social-busca')?.value || '');
}

/* ---------------- perfil próprio ---------------- */
async function socCarregarEu() {
  try {
    SOC.eu = await api('/api/social/eu', undefined, 'GET', {silencioso: true});
  } catch (e) {
    SOC.eu = null;
    socPintarEu('O Social precisa da sua conta VYBE na nuvem. Saia e entre de novo.', true);
    return;
  }
  socPintarEu();
}

const CAPA_CHAVE = 'vybe.capa.';
const CAPAS = {
  aurora: 'linear-gradient(140deg,#0b3f3a,#124e57 45%,#2f7f8f)',
  entardecer: 'linear-gradient(140deg,#3a1030,#6b2244 50%,#a8412f)',
  oceano: 'linear-gradient(140deg,#062032,#0d3a5c 55%,#116e8c)',
  floresta: 'linear-gradient(140deg,#0a2417,#14512c 55%,#2c7a3f)',
  vinho: 'linear-gradient(140deg,#2a0710,#571226 55%,#8a2130)',
  grafite: 'linear-gradient(140deg,#151a22,#232b36 55%,#3a4453)',
};

const socIniciaisDe = nome => (String(nome || '?').trim()[0] || '?').toUpperCase();

/** Reduz e recorta a imagem no próprio aparelho: nada grande demais sobe. */
function socProcessarImagem(arquivo, lado, proporcao, qualidade) {
  return new Promise((resolve, reject) => {
    if (!arquivo || !/^image\//.test(arquivo.type || '')) {
      reject(new Error('Escolha um arquivo de imagem (PNG, JPEG ou WebP).'));
      return;
    }
    const leitor = new FileReader();
    leitor.onerror = () => reject(new Error('Não foi possível ler a imagem.'));
    leitor.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error('A imagem não abriu. Tente outra.'));
      img.onload = () => {
        const largura = lado;
        const altura = Math.round(lado / proporcao);
        const corte = Math.min(img.width, img.height * proporcao);
        const sx = (img.width - corte) / 2;
        const sy = (img.height - corte / proporcao) / 2;
        const tela = document.createElement('canvas');
        tela.width = largura;
        tela.height = altura;
        const ctx = tela.getContext('2d');
        ctx.drawImage(img, sx, sy, corte, corte / proporcao, 0, 0, largura, altura);
        resolve(tela.toDataURL('image/jpeg', qualidade));
      };
      img.src = String(leitor.result || '');
    };
    leitor.readAsDataURL(arquivo);
  });
}

const socCapaLocal = () => {
  try { return localStorage.getItem(CAPA_CHAVE + (SOC.eu?.handle || '')) || ''; } catch { return ''; }
};
const socGuardarCapaLocal = valor => {
  try {
    const chave = CAPA_CHAVE + (SOC.eu?.handle || '');
    if (valor) localStorage.setItem(chave, valor); else localStorage.removeItem(chave);
  } catch { /* sem espaço: segue só na sessão */ }
};

/** Pinta uma prévia (avatar ou faixa) com o que está escolhido no formulário. */
function socPintarFundo(elemento, valor, { avatar = false, nome = '' } = {}) {
  if (!elemento) return;
  elemento.className = elemento.className.replace(/\s*capa-tema-\S+/g, '');
  elemento.style.backgroundImage = '';
  if (valor && valor.startsWith('tema:')) {
    const tema = valor.slice(5);
    elemento.style.backgroundImage = CAPAS[tema] || '';
    elemento.classList.add('capa-tema-' + tema);
    elemento.innerHTML = avatar ? `<b class="soc-ini">${socIniciaisDe(nome)}</b>` : '';
    return;
  }
  if (valor && valor.startsWith('data:image/')) {
    if (avatar) elemento.innerHTML = `<img src="${esc(valor)}" alt="">`;
    else { elemento.style.backgroundImage = `url("${valor}")`; elemento.innerHTML = ''; }
    return;
  }
  elemento.innerHTML = avatar ? `<b class="soc-ini">${socIniciaisDe(nome)}</b>` : '<span>Sem fundo</span>';
}

function socPintarEu(aviso = '', erro = false) {
  const eu = SOC.eu;
  const chip = $('#social-eu-avatar'); if (chip) chip.innerHTML = eu ? socAvatar(eu) : ic('user');
  const nome = $('#social-eu-nome'); if (nome) nome.textContent = eu ? (eu.nome || eu.handle || 'Meu perfil') : 'Entrar no Social';
  const alvo = $('#social-eu-handle'); if (alvo) alvo.textContent = eu ? '@' + (eu.handle || eu.nome || '—') : '@—';
  const cfgAv = $('#cfg-eu-avatar'); if (cfgAv) cfgAv.innerHTML = eu ? socAvatar(eu) : ic('user');
  const cfgNome = $('#cfg-eu-nome'); if (cfgNome) cfgNome.textContent = eu ? (eu.nome || eu.handle || 'Meu perfil') : 'Meu perfil';
  const cfgHandle = $('#cfg-eu-handle'); if (cfgHandle) cfgHandle.textContent = eu ? '@' + (eu.handle || eu.nome || '—') : '@—';

  const edAv = $('#pe-av'); if (edAv) edAv.innerHTML = eu ? socAvatar(eu, 'av-lg') : ic('user');
  const edNome = $('#pe-nome'); if (edNome) edNome.textContent = eu ? (eu.nome || eu.handle || 'Seu perfil') : 'Seu perfil';
  const edHandle = $('#pe-handle'); if (edHandle) edHandle.textContent = eu ? '@' + (eu.handle || eu.nome || '—') : '@—';
  const tags = $('#social-eu-tags'); if (tags) tags.innerHTML = eu ? socTags(eu.tags) : '';
  const nums = $('#social-eu-numeros');
  if (nums) nums.textContent = eu ? `${eu.seguidores} seguidores · ${eu.seguindo} seguindo · ${eu.publicacoes} publicações` : '';

  const campoNome = $('#pe_nome');
  if (campoNome && eu && document.activeElement !== campoNome) campoNome.value = eu.nome || eu.handle;
  const bio = $('#social-eu-bio');
  if (bio && eu && document.activeElement !== bio) bio.value = eu.bio || '';
  socBioConta();
  const campoh = $('#social-eu-handle-input');
  if (campoh && eu && document.activeElement !== campoh) {
    campoh.value = eu.handle || '';
    campoh.disabled = !!eu.handle_editado;
    campoh.placeholder = eu.handle_editado ? 'já alterado uma vez' : 'seu @';
    const dica = $('#pe-handle-dica');
    if (dica) dica.textContent = eu.handle_editado ? 'O @ já foi alterado uma vez e não muda de novo.' : 'Dá para trocar uma única vez.';
  }
  if (eu) {
    SOC.form = {
      publico: !!eu.publico, compartilha: !!eu.compartilha,
      avatar: eu.avatar || '',
      capa: eu.capa || socCapaLocal(),
    };
  }
  socPintarOpcoes();
  socPintarFoto();
  socComposePintar();
  const st = $('#social-eu-status');
  if (st) { st.textContent = aviso; st.className = 'pe-status' + (erro ? ' bad' : aviso ? ' ok' : ''); }
}

function socBioConta() {
  const bio = $('#social-eu-bio'), conta = $('#pe-bio-conta');
  if (bio && conta) conta.textContent = String((bio.value || '').length);
}

function socPintarOpcoes() {
  $$('.pe-opcoes').forEach(grupo => {
    const valor = SOC.form[grupo.dataset.grupo] ? '1' : '0';
    grupo.querySelectorAll('[data-pe-opcao]').forEach(b => {
      const on = b.dataset.peOpcao === valor;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-checked', on ? 'true' : 'false');
    });
  });
}

function socComposePintar() {
  const eu = SOC.eu;
  const atual = (typeof S !== 'undefined' && S && S.atual) ? S.atual : null;
  const capa = $('#social-compose-capa');
  const titulo = $('#social-compose-titulo');
  const artista = $('#social-compose-artista');
  const rotulo = $('#social-compose-rotulo');
  const dica = $('#social-compose-dica');
  const botao = $('#social-compose-enviar');
  const caixa = $('#social-compose');
  if (!capa) return;
  capa.innerHTML = atual
    ? `<img src="${thumb(atual.id)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : ic('disc');
  if (titulo) titulo.textContent = atual ? atual.titulo : 'Nada tocando';
  if (artista) artista.textContent = atual ? (atual.artista || 'Artista desconhecido') : 'Coloque uma música para compartilhar';
  if (rotulo) rotulo.textContent = atual ? 'TOCANDO AGORA' : 'AGORA';
  const compartilha = eu ? SOC.form.compartilha : false;
  const pode = !!(eu && compartilha && atual);
  if (botao) botao.disabled = !pode;
  if (caixa) caixa.classList.toggle('is-off', !pode);
  if (dica) dica.textContent = !eu ? 'Entre na sua conta VYBE para publicar no Social.'
    : !compartilha ? 'Ative “Compartilhar o que estou ouvindo” em Editar perfil para publicar.'
    : !atual ? 'Toque em uma música para ela virar publicação.'
    : 'A música que está tocando vira uma publicação para quem você segue.';
}

function socIrParaEdicao() {
  socPintarEu();
  navigateTab('perfiledit');
}

/** Fundo escolhido vale no herói do perfil (meu ou de outra pessoa). */
function socAplicarCapaPerfil(p) {
  const hero = document.querySelector('#tab-perfil .soc-hero');
  if (!hero) return;
  let capa = (p && p.capa) || '';
  if (!capa && p && p.sou_eu) capa = socCapaLocal();
  hero.style.backgroundImage = '';
  hero.classList.remove('com-capa');
  hero.classList.toggle('capa-foto', capa.startsWith('data:image/'));
  if (capa.startsWith('tema:')) {
    hero.style.backgroundImage = CAPAS[capa.slice(5)] || '';
    hero.classList.add('com-capa');
  } else if (capa.startsWith('data:image/')) {
    hero.style.backgroundImage = `linear-gradient(180deg,rgba(0,0,0,.42),rgba(0,0,0,.62)),url("${capa}")`;
    hero.classList.add('com-capa');
  }
  const fundo = $('#social-eu-capa-preview');
  if (fundo && p && p.sou_eu) socPintarFundo(fundo, capa);
}

function socPintarFoto() {
  const eu = SOC.eu;
  const previa = $('#social-eu-foto-preview');
  socPintarFundo(previa, SOC.form.avatar, { avatar: true, nome: (eu && (eu.nome || eu.handle)) || '?' });
  const edAv = $('#pe-av');
  if (edAv && eu) edAv.innerHTML = socAvatar({ ...eu, avatar: SOC.form.avatar }, 'av-lg');
  const capa = $('#social-eu-capa-preview');
  socPintarFundo(capa, SOC.form.capa);
  $$('#pe-foto-grupo [data-capa-tema]').forEach(botao => {
    const ativo = (botao.dataset.capaTema || '') === (SOC.form.capa.startsWith('tema:') ? SOC.form.capa.slice(5) : '');
    botao.classList.toggle('is-on', ativo);
    botao.setAttribute('aria-pressed', ativo ? 'true' : 'false');
  });
  const dica = $('#social-eu-capa-dica');
  if (dica) {
    const local = SOC.form.capa && !SOC.eu?.capa_sync;
    dica.textContent = local
      ? 'Sem sincronização na nuvem para o fundo: ele fica neste aparelho.'
      : 'Escolha um fundo padrão ou envie uma imagem sua.';
    dica.classList.toggle('aviso', !!local);
  }
}

async function socEscolherImagem(entrada, { lado, proporcao, qualidade, aplica, rotulo, aviso }) {
  const arquivo = entrada && entrada.files && entrada.files[0];
  if (!arquivo) return;
  const alvo = $('#social-eu-' + (rotulo === 'capa' ? 'capa-dica' : 'foto-status'));
  if (alvo) alvo.textContent = 'Preparando a imagem…';
  try {
    const dados = await socProcessarImagem(arquivo, lado, proporcao, qualidade);
    aplica(dados);
    socPintarFoto();
    if (alvo) alvo.textContent = aviso;
  } catch (e) {
    if (alvo) alvo.textContent = e.message || 'Não foi possível usar essa imagem.';
  } finally {
    entrada.value = '';
  }
}

async function socSalvarEu() {
  const botao = $('#social-eu-salvar');
  if (botao) botao.disabled = true;
  const dados = {
    bio: $('#social-eu-bio')?.value || '',
    publico: !!SOC.form.publico,
    compartilha: !!SOC.form.compartilha,
    avatar: SOC.form.avatar || '',
    capa: SOC.form.capa || '',
  };
  const campo = $('#social-eu-handle-input');
  if (campo && !campo.disabled && campo.value && campo.value.replace('@', '') !== (SOC.eu?.handle || '')) {
    dados.handle = campo.value.replace('@', '').trim();
  }
  try {
    const nome = $('#pe_nome')?.value.trim();
    const nomeAntes = SOC.eu ? (SOC.eu.nome || SOC.eu.handle) : '';
    if (nome && nome !== nomeAntes) {
      const r = await api('/api/perfil/nome', {nome});
      if (r && r.erro) throw new Error(r.erro);
      const display = $('#nome'); if (display && r.nome) display.textContent = r.nome;
      const campoCfg = $('#c_nome'); if (campoCfg && r.nome) campoCfg.value = r.nome;
    }
    SOC.eu = await api('/api/social/eu', dados, 'POST');
    // Sem coluna de fundo na nuvem, o escolhido continua valendo aqui no aparelho.
    if (SOC.eu.capa_sync) { SOC.eu.capa = SOC.eu.capa || ''; socGuardarCapaLocal(''); }
    else { SOC.eu.capa = dados.capa || ''; socGuardarCapaLocal(SOC.eu.capa); }
    socPintarEu('Perfil atualizado.');
    toast('Perfil salvo');
  } catch (e) {
    socPintarEu(e.message || 'Não foi possível salvar.', true);
  } finally {
    if (botao) botao.disabled = false;
  }
}

/* ---------------- pessoas ---------------- */
async function socCarregarPessoas(termo = '') {
  const lista = $('#social-pessoas-lista');
  if (lista) lista.innerHTML = socEsqueleto(3, 'pessoa');
  try {
    const r = termo
      ? await api('/api/social/pessoas?q=' + encodeURIComponent(termo))
      : await api('/api/social/sugestoes');
    const pessoas = (r && r.pessoas) || [];
    const dica = $('#social-busca-dica');
    if (dica) dica.textContent = termo
      ? `${pessoas.length} ${pessoas.length === 1 ? 'perfil público' : 'perfis públicos'} para “${termo}”.`
      : 'Sugestões com base em quem você segue e no que vocês publicaram.';
    if (!lista) return;
    lista.innerHTML = pessoas.length
      ? pessoas.map(socPessoa).join('')
      : socVazio(termo ? 'Ninguém encontrado' : 'Sem sugestões ainda',
        termo ? 'Confira o @ ou tente outro nome. Só aparecem perfis públicos.'
              : 'Assim que mais gente do VYBE publicar, as sugestões aparecem aqui.',
        { icone: 'users' });
  } catch (e) {
    if (lista) lista.innerHTML = socVazio('Não foi possível buscar', e.message, { icone: 'users' });
  }
}

async function socAlternarSeguir(botao) {
  const id = botao.dataset.seguir;
  const seguindo = botao.classList.contains('on');
  botao.disabled = true;
  try {
    const r = seguindo ? await api('/api/social/deixar', {id}) : await api('/api/social/seguir', {id});
    if (r && r.erro) throw new Error(r.erro);
    const agora = !!(r && r.eu_sigo);
    botao.classList.toggle('on', agora);
    botao.setAttribute('aria-pressed', agora ? 'true' : 'false');
    botao.innerHTML = agora ? ic('check') + 'Seguindo' : ic('plus') + 'Seguir';
    toast(agora ? 'Seguindo' : 'Deixou de seguir');
    if (SOC.perfil) SOC.perfil.eu_sigo = agora;
  } catch (e) {
    toast(e.message || 'Não foi possível agora.', 'err');
  } finally {
    botao.disabled = false;
  }
}

/* ---------------- feed ---------------- */
async function socCarregarFeed(aba = SOC.feedAba, mais = false) {
  const lista = $('#social-feed-lista');
  if (!lista || SOC.carregando) return;
  SOC.feedAba = aba;
  $$('[data-feed]').forEach(b => {
    const on = b.dataset.feed === aba;
    b.classList.toggle('is-on', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  if (!mais) { SOC.cursor = ''; lista.innerHTML = socEsqueleto(3, 'post'); }
  SOC.carregando = true;
  try {
    const url = '/api/social/feed?aba=' + encodeURIComponent(aba) + (mais && SOC.cursor ? '&antes=' + encodeURIComponent(SOC.cursor) : '');
    const r = await api(url);
    const posts = (r && r.posts) || [];
    SOC.cursor = (r && r.proximo) || '';
    if (!mais) lista.innerHTML = '';
    if (!posts.length) {
      if (!mais) lista.innerHTML = aba === 'voce'
        ? socVazio('Você ainda não publicou', 'Toque em uma música e use o botão acima para compartilhar o que está ouvindo.',
                   { icone: 'share', acao: 'Ir para Início', dado: 'data-tab="fila"' })
        : socVazio('O feed está quieto', (r && r.aviso) || 'Siga pessoas na aba Pessoas para ver o que elas estão ouvindo.',
                   { icone: 'users', acao: 'Encontrar pessoas', dado: 'data-social="pessoas"' });
      $('#social-feed-mais')?.classList.add('hide');
      return;
    }
    lista.insertAdjacentHTML('beforeend', posts.map(socPost).join(''));
    $('#social-feed-mais')?.classList.toggle('hide', !SOC.cursor);
  } catch (e) {
    if (!mais) lista.innerHTML = socVazio('Não foi possível carregar o feed', e.message, { icone: 'disc' });
  } finally {
    SOC.carregando = false;
  }
}

async function socPublicar() {
  const botao = $('#social-compose-enviar');
  if (botao) botao.disabled = true;
  try {
    const r = await api('/api/social/publicar', {texto: $('#social-compose-texto')?.value || ''});
    if (r && r.erro) throw new Error(r.erro);
    const campo = $('#social-compose-texto'); if (campo) campo.value = '';
    toast('Publicado no seu perfil');
    socCarregarFeed(SOC.feedAba);
    if (SOC.eu) SOC.eu.publicacoes = (SOC.eu.publicacoes || 0) + 1;
    socPintarEu();
  } catch (e) {
    toast(e.message || 'Não foi possível publicar.', 'err');
  } finally {
    socComposePintar();
  }
}

async function socApagar(postId) {
  if (!confirm('Apagar esta publicação?')) return;
  try {
    await api('/api/social/publicacoes/' + encodeURIComponent(postId), undefined, 'DELETE');
    toast('Publicação apagada');
    socCarregarFeed(SOC.feedAba);
    if (currentTab === 'perfil' && SOC.perfil) socAbrirPerfil(SOC.perfil.handle);
  } catch (e) {
    toast(e.message || 'Não foi possível apagar.', 'err');
  }
}

/* ---------------- em alta ---------------- */
async function socCarregarAlta() {
  const lista = $('#social-alta-lista');
  const artistas = $('#social-alta-artistas');
  if (!lista) return;
  lista.innerHTML = socEsqueleto(4, 'linha');
  if (artistas) artistas.innerHTML = socEsqueleto(2, 'linha');
  try {
    SOC.alta = await api('/api/social/em-alta');
    const dica = $('#social-alta-dica');
    if (dica) dica.textContent = `Últimos ${SOC.alta.janela_dias} dias · ${SOC.alta.criterio}`;
    const faixas = SOC.alta.faixas || [];
    lista.innerHTML = faixas.length
      ? faixas.map((f, i) => `<div class="soc-rank">
          <span class="soc-rank-num${i < 3 ? ' alto' : ''}">${i + 1}</span>
          <button type="button" class="soc-rank-abrir" data-socplay="${esc(f.id)}" data-titulo="${esc(f.titulo)}" data-artista="${esc(f.artista)}" aria-label="Tocar ${esc(f.titulo)}">
            <span class="soc-rank-capa">${f.artwork_url ? `<img src="${esc(f.artwork_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc')}</span>
            <span class="soc-rank-txt"><b>${esc(f.titulo)}</b><small>${esc(f.artista || 'Artista desconhecido')}</small></span>
          </button>
          <span class="soc-rank-nums" title="Dias em que a faixa foi ouvida e contas diferentes que ouviram"><b>${f.escutas}</b> ${f.escutas === 1 ? 'dia' : 'dias'}${f.ouvintes > 1 ? ` · ${f.ouvintes} contas` : ''}</span>
        </div>`).join('')
      : socVazio('Ranking ainda em formação', 'Assim que mais contas ouvirem as mesmas músicas, elas aparecem aqui.', { icone: 'fire' });
    if (artistas) artistas.innerHTML = (SOC.alta.artistas || []).length
      ? SOC.alta.artistas.map(a => `<div class="soc-rank">
          <span class="soc-rank-num">${ic('user')}</span>
          <span class="soc-rank-txt"><b>${esc(a.nome)}</b><small>${a.faixas} ${a.faixas === 1 ? 'faixa' : 'faixas'}</small></span>
          <span class="soc-rank-nums"><b>${a.ouvintes}</b> contas</span>
        </div>`).join('')
      : socVazio('Sem artistas em comum ainda', `Precisa de ${SOC.alta.minimo_ouvintes} contas diferentes ouvindo o mesmo artista.`, { icone: 'user' });
  } catch (e) {
    lista.innerHTML = socVazio('Não foi possível carregar', e.message, { icone: 'fire' });
    if (artistas) artistas.innerHTML = '';
  }
}

/* ---------------- perfil (próprio e de terceiros) ---------------- */
const socStat = (valor, rotulo, opcoes = {}) => {
  const conteudo = `<b>${valor}</b><span>${esc(rotulo)}</span>`;
  return opcoes.dado
    ? `<button type="button" class="soc-stat${opcoes.on ? ' is-on' : ''}" ${opcoes.dado} aria-expanded="${opcoes.on ? 'true' : 'false'}">${conteudo}</button>`
    : `<span class="soc-stat">${conteudo}</span>`;
};

/* Abas do perfil: Publicações / Playlists / Atividade. A seção "Atividade" só
   entra quando a pessoa compartilha o que ouve — por isso o estado fica em SOC. */
function socPerfilSecao(nome) {
  const alvos = document.querySelectorAll('#tab-perfil [data-perfil-secao]');
  const abas = document.querySelectorAll('#tab-perfil [data-perfil-sec]');
  const ativa = (nome === 'atividade' && !SOC.atividadeOk) ? 'posts' : nome;
  alvos.forEach(sec => sec.classList.toggle('hide', sec.dataset.perfilSecao !== ativa));
  abas.forEach(b => {
    const on = b.dataset.perfilSec === ativa;
    b.classList.toggle('is-on', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  return ativa;
}

async function socAbrirPerfil(handle) {
  if (!handle) return;
  navigateTab('perfil');
  SOC.seguindoAberto = false;
  const carregando = $('#perfil-carregando');
  if (carregando) { carregando.classList.remove('hide'); carregando.textContent = 'Carregando…'; }
  ['#perfil-lista', '#perfil-playlists', '#perfil-atividade'].forEach(sel => {
    const el = $(sel); if (el) el.innerHTML = socEsqueleto(2, 'post');
  });
  SOC.atividadeOk = false;
  $('#perfil-tab-atividade')?.classList.add('hide');
  socPerfilSecao('posts');
  try {
    const p = await api('/api/social/perfil/' + encodeURIComponent(handle));
    if (p && p.erro) throw new Error(p.erro);
    SOC.perfil = p;
    const rotulo = $('#perfil-voltar-rotulo');
    if (rotulo) rotulo.textContent = p.sou_eu ? 'MEU PERFIL' : 'PERFIL';
    const nome = $('#perfil-nome'); if (nome) nome.textContent = p.nome || p.handle;
    const arroba = $('#perfil-handle'); if (arroba) arroba.textContent = '@' + p.handle;
    const av = $('#perfil-av'); if (av) av.innerHTML = socAvatar(p, 'av-lg');
    const tags = $('#perfil-tags');
    if (tags) tags.innerHTML = socTags(p.tags)
      + (p.compartilha ? '' : `<span class="tg t-outra">${ic('lock')}atividade privada</span>`);
    const bio = $('#perfil-bio'); if (bio) { bio.textContent = p.bio || ''; bio.classList.toggle('hide', !p.bio); }

    const nums = $('#perfil-nums');
    if (nums) nums.innerHTML = [
      socStat(p.seguidores, p.seguidores === 1 ? 'seguidor' : 'seguidores'),
      socStat(p.seguindo, 'seguindo', p.sou_eu ? { dado: 'data-perfil-seguindo="1"' } : {}),
      socStat(p.publicacoes, p.publicacoes === 1 ? 'publicação' : 'publicações',
        { dado: 'data-perfil-ir="posts"' }),
    ].join('');

    socAplicarCapaPerfil(p);

    const acoes = $('#perfil-acoes');
    if (acoes) acoes.innerHTML = p.sou_eu
      ? `<button type="button" class="soc-btn soc-btn-primario" id="perfil-editar">${ic('edit')}Editar perfil</button>`
      : `${socBotaoSeguir(p)}`;

    const posts = p.publicacoes_lista || [];
    const lista = $('#perfil-lista');
    if (lista) lista.innerHTML = posts.length
      ? posts.map(x => socPost(x, { tags: false })).join('')
      : socVazio('Nenhuma publicação', p.sou_eu ? 'Compartilhe o que está ouvindo para começar.'
          : p.compartilha ? 'Ainda não compartilhou nada.' : 'Esta pessoa não compartilha o que está ouvindo.',
          p.sou_eu ? { icone: 'share', acao: 'Publicar agora', dado: 'data-tab="social"' } : { icone: 'disc' });
    const contaPosts = $('#perfil-conta-posts');
    if (contaPosts) contaPosts.textContent = posts.length ? String(posts.length) : '';

    const pls = p.playlists || [];
    const blocoPls = $('#perfil-playlists');
    if (blocoPls) blocoPls.innerHTML = pls.length
      ? pls.map(x => `<button type="button" class="soc-pl-card" data-plsocial="${esc(x.id)}" aria-label="Abrir playlist ${esc(x.nome)}">
          <span class="soc-pl-card-capa">${ic('lib')}</span>
          <span class="soc-pl-card-txt"><b>${esc(x.nome)}</b><small>${x.faixas} ${x.faixas === 1 ? 'música' : 'músicas'}</small></span>
          <span class="soc-pl-card-seta">${ic('chevron')}</span></button>`).join('')
      : socVazio('Nenhuma playlist pública',
          p.sou_eu ? 'Publique uma playlist na aba Playlists do Social.' : 'Quando esta pessoa publicar uma playlist, ela aparece aqui.',
          { icone: 'lib' });
    const contaPls = $('#perfil-conta-pls');
    if (contaPls) contaPls.textContent = pls.length ? String(pls.length) : '';

    /* Atividade musical: só aparece com a permissão de compartilhamento ligada. */
    const secAtiv = $('#perfil-sec-atividade');
    const ativ = $('#perfil-atividade');
    const faixas = posts.filter(x => x.tipo === 'faixa' && x.faixa);
    if (secAtiv && ativ) {
      const mostrar = !!p.compartilha && faixas.length > 0;
      SOC.atividadeOk = mostrar;
      $('#perfil-tab-atividade')?.classList.toggle('hide', !mostrar);
      if (mostrar) {
        ativ.innerHTML = faixas.slice(0, 10).map(x => {
          const f = x.faixa;
          return `<button type="button" class="soc-ativ" data-socplay="${esc(f.id || '')}" data-titulo="${esc(f.titulo || '')}" data-artista="${esc(f.artista || '')}" aria-label="Tocar ${esc(f.titulo || 'faixa')}">
            <span class="soc-ativ-capa">${f.capa ? `<img src="${esc(f.capa)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc')}</span>
            <span class="soc-ativ-txt"><b>${esc(f.titulo || 'Faixa')}</b><small>${esc(f.artista || '')} · ${esc(socQuando(x.criado))}</small></span>
            <span class="soc-ativ-play">${ic('play', 'f')}</span>
          </button>`;
        }).join('');
        const nota = $('#perfil-atividade-nota');
        if (nota) nota.textContent = `${faixas.length} recente${faixas.length === 1 ? '' : 's'}`;
      }
    }
    if (carregando) carregando.classList.add('hide');
  } catch (e) {
    if (carregando) { carregando.classList.remove('hide'); carregando.textContent = 'Perfil indisponível: ' + (e.message || ''); }
    ['#perfil-lista', '#perfil-playlists', '#perfil-atividade'].forEach(sel => {
      const el = $(sel); if (el) el.innerHTML = '';
    });
  }
}

async function socSeguindoLista() {
  const nums = $('#perfil-nums');
  const hero = document.querySelector('#tab-perfil .soc-hero');
  if (!nums || !hero) return;
  const botao = nums.querySelector('[data-perfil-seguindo]');
  const fechar = () => {
    SOC.seguindoAberto = false;
    $('#perfil-seguindo-lista')?.remove();
    botao?.classList.remove('is-on');
    botao?.setAttribute('aria-expanded', 'false');
  };
  if (SOC.seguindoAberto) { fechar(); return; }
  SOC.seguindoAberto = true;
  botao?.classList.add('is-on');
  botao?.setAttribute('aria-expanded', 'true');
  const bloco = document.createElement('section');
  bloco.id = 'perfil-seguindo-lista';
  bloco.className = 'soc-sec';
  bloco.innerHTML = `<div class="soc-sec-head"><h2 class="soc-titulo">Quem você segue</h2></div>
    <div class="soc-lista">${socEsqueleto(2, 'pessoa')}</div>`;
  hero.insertAdjacentElement('afterend', bloco);
  try {
    const r = await api('/api/social/seguindo');
    const pessoas = (r && r.pessoas) || [];
    const lista = bloco.querySelector('.soc-lista');
    lista.innerHTML = pessoas.length
      ? pessoas.map(socPessoa).join('')
      : socVazio('Você ainda não segue ninguém', 'Encontre pessoas na aba Pessoas do Social.', { icone: 'users' });
  } catch (e) {
    bloco.querySelector('.soc-lista').innerHTML = socVazio('Não foi possível carregar', e.message, { icone: 'users' });
  }
}

/* ---------------- playlist compartilhada ---------------- */
async function socAbrirPlaylist(id) {
  if (!id) return;
  navigateTab('plsocial');
  const faixas = $('#plsocial-faixas');
  if (faixas) faixas.innerHTML = socEsqueleto(3, 'linha');
  try {
    const p = await api('/api/social/playlist/' + encodeURIComponent(id));
    if (p && p.erro) throw new Error(p.erro);
    SOC.playlist = p;
    const nome = $('#plsocial-nome'); if (nome) nome.textContent = p.nome;
    const dono = $('#plsocial-dono'); if (dono) dono.textContent = p.dono && p.dono.handle ? 'Playlist de @' + p.dono.handle : 'Playlist compartilhada';
    const meta = $('#plsocial-meta');
    const total = (p.faixas || []).reduce((a, f) => a + (Number(f.duracao) || 0), 0);
    if (meta) meta.innerHTML = `<b>${(p.faixas || []).length}</b> músicas${total ? `<span class="dot"></span>${fmt(total)}` : ''}`;
    const capa = $('#plsocial-cover');
    if (capa) capa.innerHTML = p.capa ? `<img class="playlist-cover-image" src="${esc(p.capa)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc');
    const salvar = $('#plsocial-salvar');
    if (salvar) {
      salvar.classList.toggle('on', !!p.salva_local);
      salvar.setAttribute('aria-pressed', p.salva_local ? 'true' : 'false');
      salvar.title = p.salva_local ? 'Já salva na sua biblioteca' : 'Salvar na biblioteca';
    }
    if (faixas) faixas.innerHTML = (p.faixas || []).length
      ? p.faixas.map((f, i) => `<div class="pl-track">
          <button type="button" class="pl-track-open" data-socplay="${esc(f.id)}" data-titulo="${esc(f.titulo)}" data-artista="${esc(f.artista)}" data-duracao="${Number(f.duracao) || 0}" aria-label="Reproduzir ${esc(f.titulo)}">
            <span class="pl-num">${i + 1}</span>
            <span class="pl-cover">${f.artwork_url ? `<img src="${esc(f.artwork_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc')}</span>
            <span class="pl-txt"><b>${esc(f.titulo)}</b><small>${esc(f.artista || 'Sem artista')}</small></span>
          </button>
          <span class="pl-dur">${f.duracao ? fmt(f.duracao) : ''}</span>
        </div>`).join('')
      : socVazio('Playlist sem músicas', '', { icone: 'lib' });
  } catch (e) {
    if (faixas) faixas.innerHTML = socVazio('Playlist indisponível', e.message, { icone: 'lib' });
  }
}

async function socSalvarPlaylistCompartilhada() {
  const p = SOC.playlist;
  if (!p) return;
  try {
    const r = await api('/api/social/salvar-playlist', {id: p.id});
    if (r && r.erro) throw new Error(r.erro);
    const b = $('#plsocial-salvar');
    if (b) { b.classList.add('on'); b.setAttribute('aria-pressed', 'true'); }
    toast(r.novas ? `Playlist salva (${r.novas} novas faixas)` : 'Playlist já estava salva');
  } catch (e) {
    toast(e.message || 'Não foi possível salvar.', 'err');
  }
}

async function socTocar(id, titulo, artista, duracao) {
  if (!id) return;
  try {
    const r = await api('/api/social/tocar', {id, titulo, artista, duracao: Number(duracao) || 0});
    if (r && r.erro) throw new Error(r.erro);
    toast('Reprodução iniciada');
  } catch (e) {
    toast(e.message || 'Não foi possível tocar.', 'err');
  }
}

/* ---------------- minhas playlists: publicar ---------------- */
async function socCarregarMinhas() {
  const lista = $('#social-minhas-lista');
  if (!lista) return;
  lista.innerHTML = socEsqueleto(3, 'linha');
  try {
    const r = await api('/api/social/minhas-playlists');
    const pls = (r && r.playlists) || [];
    lista.innerHTML = pls.length
      ? pls.map(p => `<div class="soc-minha" data-pl="${esc(p.id)}">
          <span class="soc-minha-capa">${ic('lib')}</span>
          <span class="soc-minha-txt"><b>${esc(p.nome)}</b><small>${p.faixas} ${p.faixas === 1 ? 'música' : 'músicas'} · ${p.publica ? 'visível no seu perfil' : 'só você vê'}</small></span>
          <button type="button" class="soc-seguir ${p.publica ? 'on' : ''}" data-publicar="${esc(p.id)}" data-publica="${p.publica ? '1' : '0'}" aria-pressed="${p.publica ? 'true' : 'false'}">${p.publica ? 'Pública' : 'Privada'}</button>
        </div>`).join('')
      : socVazio('Nenhuma playlist ainda', 'Crie uma playlist na Biblioteca para publicar no Social.',
          { icone: 'lib', acao: 'Ir para Biblioteca', dado: 'data-tab="bib"' });
  } catch (e) {
    lista.innerHTML = socVazio('Não foi possível carregar', e.message, { icone: 'lib' });
  }
}

async function socPublicarPlaylist(botao) {
  const id = botao.dataset.publicar;
  const publicar = botao.dataset.publica !== '1';
  botao.disabled = true;
  try {
    const r = await api('/api/social/publicar-playlist', {playlist_id: id, publica: publicar});
    if (r && r.erro) throw new Error(r.erro);
    botao.dataset.publica = publicar ? '1' : '0';
    botao.classList.toggle('on', publicar);
    botao.setAttribute('aria-pressed', publicar ? 'true' : 'false');
    botao.textContent = publicar ? 'Pública' : 'Privada';
    const nota = botao.closest('.soc-minha')?.querySelector('small');
    if (nota) nota.textContent = nota.textContent.replace(/(visível no seu perfil|só você vê)$/, publicar ? 'visível no seu perfil' : 'só você vê');
    toast(publicar ? 'Playlist publicada no seu perfil' : 'Playlist voltou a ser privada');
  } catch (e) {
    toast(e.message || 'Não foi possível publicar.', 'err');
  } finally {
    botao.disabled = false;
  }
}

/* ---------------- ligações ---------------- */
document.addEventListener('click', async ev => {
  const alvo = ev.target.closest('button, [data-social], [data-feed]');
  if (!alvo) return;
  try {
    if (alvo.dataset.social) { socIrPara(alvo.dataset.social); return; }
    if (alvo.dataset.feed) { socCarregarFeed(alvo.dataset.feed); return; }
    if (alvo.dataset.seguir) { socAlternarSeguir(alvo); return; }
    if (alvo.dataset.perfil !== undefined && alvo.dataset.perfil) { socAbrirPerfil(alvo.dataset.perfil); return; }
    if (alvo.dataset.plsocial) { socAbrirPlaylist(alvo.dataset.plsocial); return; }
    if (alvo.dataset.socplay) {
      await socTocar(alvo.dataset.socplay, alvo.dataset.titulo, alvo.dataset.artista, alvo.dataset.duracao);
      return;
    }
    if (alvo.dataset.apagar) { socApagar(alvo.dataset.apagar); return; }
    if (alvo.dataset.publicar) { socPublicarPlaylist(alvo); return; }
    if (alvo.dataset.peOpcao !== undefined) {
      const grupo = alvo.closest('.pe-opcoes');
      if (grupo) {
        SOC.form[grupo.dataset.grupo] = alvo.dataset.peOpcao === '1';
        socPintarOpcoes();
        socComposePintar();
      }
      return;
    }
    if (alvo.dataset.perfilSeguindo) { socSeguindoLista(); return; }
    if (alvo.dataset.perfilSec) { socPerfilSecao(alvo.dataset.perfilSec); return; }
    if (alvo.dataset.perfilIr === 'posts') {
      socPerfilSecao('posts');
      $('#perfil-lista')?.scrollIntoView({behavior: 'smooth', block: 'start'});
      return;
    }
    if (alvo.id === 'social-compose-enviar') { socPublicar(); return; }
    if (alvo.id === 'social-feed-mais') { socCarregarFeed(SOC.feedAba, true); return; }
    if (alvo.id === 'social-eu-salvar') { socSalvarEu(); return; }
    if (alvo.id === 'social-eu-abrir') { socAbrirPerfil(SOC.eu?.handle); return; }
    if (alvo.id === 'cfg-abrir-perfil') { socAbrirPerfil(SOC.eu?.handle); return; }
    if (alvo.id === 'pe-voltar') { if (SOC.eu?.handle) socAbrirPerfil(SOC.eu.handle); else navigateTab('social'); return; }
    if (alvo.id === 'plsocial-salvar') { socSalvarPlaylistCompartilhada(); return; }
    if (alvo.id === 'plsocial-tocar') { const f = (SOC.playlist?.faixas || [])[0]; if (f) socTocar(f.id, f.titulo, f.artista, f.duracao); return; }
    if (alvo.id === 'perfil-editar') { socIrParaEdicao(); return; }
    if (alvo.dataset.capaTema !== undefined && alvo.closest('#pe-foto-grupo')) {
      SOC.form.capa = alvo.dataset.capaTema ? 'tema:' + alvo.dataset.capaTema : '';
      socPintarFoto();
      return;
    }
    if (alvo.id === 'social-eu-foto-remover') {
      SOC.form.avatar = '';
      socPintarFoto();
      const aviso = $('#social-eu-foto-status');
      if (aviso) aviso.textContent = 'Foto removida. Salve para valer no perfil.';
      return;
    }
  } catch (e) {
    console.warn('[VYBE social]', e);
  }
});

document.addEventListener('change', ev => {
  const alvo = ev.target;
  if (alvo && alvo.id === 'social-eu-foto') {
    socEscolherImagem(alvo, {
      lado: 192, proporcao: 1, qualidade: 0.72,
      aplica: dados => { SOC.form.avatar = dados; },
      rotulo: 'foto',
      aviso: 'Foto pronta. Toque em “Salvar alterações” para publicar no perfil.',
    });
  }
  if (alvo && alvo.id === 'social-eu-capa') {
    socEscolherImagem(alvo, {
      lado: 720, proporcao: 16 / 9, qualidade: 0.7,
      aplica: dados => { SOC.form.capa = dados; },
      rotulo: 'capa',
      aviso: 'Fundo pronto. Toque em “Salvar alterações” para aplicar no perfil.',
    });
  }
});

document.addEventListener('input', ev => {
  if (ev.target.id === 'social-eu-bio') { socBioConta(); return; }
  if (ev.target.id !== 'social-busca') return;
  clearTimeout(socBuscaTimer);
  socBuscaTimer = setTimeout(() => socCarregarPessoas(ev.target.value.trim()), 420);
});
let socBuscaTimer = 0;

document.addEventListener('DOMContentLoaded', () => {
  if ($('#social-feed-lista')) socCarregarEu();
});

document.addEventListener('click', ev => {
  if (ev.target.closest('[data-tab="cfg"], [data-tab="mais"]')) socCarregarEu();
  if (ev.target.closest('[data-tab="perfiledit"]')) socCarregarEu();
});
