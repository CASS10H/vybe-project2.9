/* Lógica do painel VYBE (separada do HTML na 1.9.0). */
/* Áreas seguras: no APK o MainActivity reserva as barras no container do WebView, então
   --inset-* fica em 0 e nenhuma tela soma espaço. Fora do APK (navegador com
   viewport-fit=cover) a única fonte é env(safe-area-inset-*), aplicada só aqui — o CSS
   nunca usa env() direto. */
const ponteNativa = () => !!(window.VybeApp || window.TikMusicAuth || window.VybePlayer);
const ajustarInsets = () => {
  const raiz = document.documentElement.style;
  const lados = {'--inset-t': 'top', '--inset-b': 'bottom', '--inset-l': 'left', '--inset-r': 'right'};
  for (const [variavel, lado] of Object.entries(lados)) {
    if (ponteNativa()) raiz.removeProperty(variavel);   // o container nativo já descontou
    else raiz.setProperty(variavel, `env(safe-area-inset-${lado}, 0px)`);
  }
};
ajustarInsets();
// Ponte que aparece depois do primeiro parse (WebView recriado) não deixa resíduo.
document.addEventListener('DOMContentLoaded', ajustarInsets);
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = s => s ? Math.floor(s/60) + ':' + String(Math.floor(s%60)).padStart(2,'0') : '';
const ic = (n, c='') => `<svg class="ic ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const thumb = id => 'https://i.ytimg.com/vi/' + encodeURIComponent(id) + '/mqdefault.jpg';
const cover = (id, c='') => `<div class="cv ${c}">${ic('disc','ph')}<img src="${thumb(id)}" alt="" loading="lazy" referrerpolicy="no-referrer"></div>`;
let plTracksAtual = [], OVTOKEN = '', logado = false, results = [], descobertas = [], recommendations = [], lib = [], filtro = 'historico', seqAtual = null, S = null, favs = new Set(), prevCon = null, sigL = '', plKey = null, sbBoundToken = '', activePlaylistId = null, activePlaylistName = '', activePlaylistModes = {shuffle:false,repeat_playlist:false,repeat_track:false}, lastImportSync = 0, searchFilter = 'all', plAddMode = false, plAddVids = new Set();
const SIL = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=';
const auEl = $('#au');
// No Android o áudio toca no player nativo (Media3/ExoPlayer), não no WebView:
// é o que permite notificação com capa, tela de bloqueio, fone/Bluetooth e Android Auto.
// Este adaptador expõe a mesma interface do <audio> para o resto do painel seguir igual.
const PLAYER_NATIVO = !!(window.VybePlayer && window.VybePlayer.disponivel && window.VybePlayer.disponivel());
function criarPlayerNativo(){
  const st = {src:'', pos:0, dur:0, pausado:true, fim:false, vol:1, titulo:'', artista:'', duracao:0, mime:''};
  const chamar = (fn, ...args) => { try { const p = window.VybePlayer; if (p && typeof p[fn] === 'function') p[fn](...args); } catch (e) { console.warn('[VYBE] player nativo:', e); } };
  const api_nativa = {
    get src(){ return st.src; },
    set src(v){
      st.src = String(v || ''); st.pos = 0; st.fim = false; st.pausado = false;
      // O "seq" vai junto para o Kotlin saber se esta faixa já está carregada e não recarregar.
      const proprio = /^\/audio\/([0-9A-Za-z_-]{1,64})$/.exec(st.src);
      const id = proprio ? proprio[1] : st.src.split('/').pop();
      const seq = proprio && typeof seqAtual === 'number' ? seqAtual : -1;
      // O "mime" vem do /api/estado: sem ele o Kotlin sondava o /audio/ antes de tocar,
      // e essa sonda resolvia a faixa de novo (1 a 3 s de atraso em cada música).
      chamar('tocar', id, st.titulo, st.artista, Number(st.duracao) || 0, seq, st.mime || '');
    },
    get currentTime(){ return st.pos / 1000; },
    set currentTime(t){ st.pos = Math.round((Number(t) || 0) * 1000); chamar('buscar', st.pos); },
    get duration(){ return st.dur / 1000; },
    get paused(){ return st.pausado; },
    get ended(){ return st.fim; },
    get volume(){ return st.vol; },
    set volume(v){ st.vol = Number(v) || 0; chamar('volume', st.vol); },
    play(){ st.pausado = false; chamar('retomar'); return Promise.resolve(); },
    pause(){ st.pausado = true; chamar('pausar'); },
    addEventListener(){}, removeEventListener(){},
    definirMetadados(a){ st.titulo = (a && a.titulo) || ''; st.artista = (a && a.artista) || ''; st.duracao = (a && a.duracao) || 0; st.mime = (a && a.mime) || ''; },
  };
  // O fim da faixa é tratado no Kotlin (que chama /api/terminou), por isso não disparamos onended.
  window.tmPlayerEstado = (o) => {
    if (!o || typeof o !== 'object') return;
    if (o.erro) {
      console.warn('[VYBE] player nativo:', o.erro, o.detalhe);
      try { toast('Não foi possível tocar: ' + (o.detalhe || o.erro), 'err'); } catch (e) {}
      return;
    }
    if (typeof o.pos === 'number' && o.pos >= 0) st.pos = o.pos;
    if (typeof o.dur === 'number' && o.dur > 0) st.dur = o.dur;
    if (typeof o.pausado === 'boolean') st.pausado = o.pausado;
    if (o.fim) st.fim = true;
    try { progresso(); } catch (e) {}
  };
  window.tmPlayerComando = (cmd) => {
    try {
      if (cmd === 'pausa' || cmd === 'play') { api('/api/pausa', {}); return true; }
      if (cmd === 'proximo') { api('/api/pular', {}); return true; }
      if (cmd === 'anterior') { api('/api/anterior', {}); return true; }
    } catch (e) {}
    return false;
  };
  setInterval(() => {
    chamar('vivo');
    try { progresso(); } catch (e) {}
  }, 1000);
  return api_nativa;
}
const au = PLAYER_NATIVO ? criarPlayerNativo() : auEl;
document.addEventListener('error', e => { if (e.target.tagName === 'IMG') e.target.classList.add('bad'); }, true);

function toast(msg, t='ok') {
  const d = document.createElement('div'); d.className = 'ts ' + (t === 'ok' ? '' : t);
  d.innerHTML = ic(t === 'ok' ? 'check' : 'x') + '<span>' + esc(msg) + '</span>';
  $('#toasts').appendChild(d); setTimeout(() => d.remove(), 3400);
}
const empty = (i, t, s) => `<div class="empty"><div class="o">${ic(i)}</div><b>${t}</b>${s ? `<span>${s}</span>` : ''}</div>`;
const skel = n => '<div class="sk"><i class="a"></i><i class="b"></i></div>'.repeat(n);

function mostrarLogin() {
  logado = false; au.pause();
  $('#recuperar')?.classList.add('hide');
  $('#login').classList.remove('hide'); $('#app').classList.add('hide');
  // Quem saiu (ou pediu a recuperação) volta para "Entrar", não para o cadastro.
  aplicarModoAuth('entrar');
}
async function api(p, b, method, opts) {
  const silencioso = !!(opts && opts.silencioso);
  const verb = method || (b === undefined ? 'GET' : 'POST');
  const headers = verb === 'GET' ? {} : {'Content-Type':'application/json'};
  const token = window.TikMusicAuth ? TikMusicAuth.obterAccessToken() : '';
  if (token) {
    headers.Authorization = 'Bearer ' + token;
    if (token !== sbBoundToken && p !== '/api/auth/supabase') {
      const bound = await fetch('/api/auth/supabase', {method:'POST', headers:{Authorization:'Bearer ' + token}});
      if (bound.ok) sbBoundToken = token;
      else if (bound.status === 401) { if (!silencioso) mostrarLogin(); throw new Error('Sessão Supabase expirada. Entre novamente.'); }
      else console.warn('[Supabase] offline; mantendo sessão local.');
    }
  }
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20000);
  const o = verb === 'GET' ? {headers, signal:controller.signal} : {method:verb, headers, body:b === undefined ? undefined : JSON.stringify(b), signal:controller.signal};
  try {
    const r = await fetch(p, o);
    if (r.status === 401) { if (!silencioso) mostrarLogin(); throw new Error('Sessão expirada. Entre novamente.'); }
    let data;
    try { data = await r.json(); } catch { throw new Error('O servidor retornou uma resposta inválida.'); }
    if (!r.ok && !data.erro) data.erro = `Falha na solicitação (${r.status}).`;
    return data;
  } catch (err) {
    if (err.name === 'AbortError') throw new Error('A solicitação demorou demais. Verifique a conexão e tente novamente.');
    if (err instanceof TypeError) throw new Error('Sem conexão com o VYBE. Confira a rede e tente novamente.');
    throw err;
  } finally { clearTimeout(timeout); }
}
// A sincronização com a nuvem é opcional: falhar nela não pode derrubar a sessão local.
const sincronizar = () => api('/api/supabase/sync', {}, undefined, {silencioso: true})
  .catch(e => ({ok: false, erro: String((e && e.message) || e)}));
const favBtn = (id, nq) => `<button class="ib fav${favs.has(id) ? ' on' : ''}" data-favid="${esc(id)}"${nq ? ' data-nq="1" disabled' : ''} aria-label="Favoritar">${ic('heart')}</button>`;
const avEl = (u, n) => `<span class="av" data-l="${esc((n || '?').trim().charAt(0))}">${u ? `<img src="${esc(u)}" alt="" referrerpolicy="no-referrer">` : ''}</span>`;
const whoName = f => f.por === 'autoplay' ? 'Automática' : f.por === 'painel' ? 'Administrador' : (f.por || '');
const whoFull = f => f.por === 'painel' ? 'Adicionada pelo administrador' : f.por === 'autoplay' ? 'Automática' : 'pedido por ' + (f.por || '—');
const whoChip = f => f.por ? `<span class="chip who">${avEl(f.avatar, whoName(f))}${esc(whoName(f))}</span>` : '';
const eqb = '<span class="eq"><i></i><i></i><i></i></span>';
const dlInfo = {};   // vid -> {token, fase: 'baixando'|'salvando'|'ok', pct, msg}
const dlBtn = id => {
  const i = dlInfo[id] || {}, ocupado = i.fase === 'baixando' || i.fase === 'salvando';
  const rot = i.fase === 'ok' ? 'Salvo' : ocupado ? esc(i.msg || '…') : 'Baixar';
  return `<button type="button" class="chip dl${i.fase === 'ok' ? ' ok' : ''}" data-dl="${esc(id)}" style="--p:${ocupado ? i.pct || 0 : 0}%" aria-label="Baixar música no celular">${ic(i.fase === 'ok' ? 'check' : 'download')}<span>${rot}</span></button>`;
};
const chips = f => `${f.duracao ? `<span class="chip">${ic('clock')}${fmt(f.duracao)}</span>` : ''}${dlBtn(f.id)}<span class="chip st-q">${ic('check')}na fila</span><span class="chip st-n">${eqb} tocando</span>`;

const cardBusca = (f, i) => `<article class="mc mc-busca" data-vid="${esc(f.id)}" data-duracao="${esc(f.duracao||0)}">${cover(f.id,'w')}
  <div class="mc-b"><b class="mc-t" title="${esc(f.titulo)}">${esc(f.titulo)}</b><span class="mc-a" title="${esc(f.artista||'')}">${esc(f.artista||'')}</span><div class="mc-m">${chips(f)}</div></div>
  <div class="mc-x">${favBtn(f.id, true)}<button class="ib add" data-add="${i}" aria-label="Adicionar à fila">${ic('plus')}</button></div></article>`;
// No modo "adicionar à playlist" a linha inteira adiciona: nada de tocar sem querer.
const cardLibPlaylist = (f, i) => {
  const dentro = plAddVids.has(String(f.id));
  return `<article class="mc pl-add-card${dentro ? ' naplaylist' : ''}" data-vid="${esc(f.id)}" role="button" tabindex="0" aria-label="${dentro ? esc(f.titulo) + ' já está na playlist' : 'Adicionar ' + esc(f.titulo) + ' à playlist'}">
  ${cover(f.id, 's')}
  <div class="mc-b"><b class="mc-t" title="${esc(f.titulo)}">${esc(f.titulo)}</b><span class="mc-a" title="${esc(f.artista||'')}">${esc(f.artista||'')}</span><div class="mc-m">${f.duracao ? `<span class="chip">${ic('clock')}${fmt(f.duracao)}</span>` : ''}${dentro ? `<span class="chip ok">${ic('check')}na playlist</span>` : ''}</div></div>
  <div class="mc-x"><button class="ib add${dentro ? ' done' : ''}" data-pladd="${i}" aria-label="${dentro ? 'Já está na playlist' : 'Adicionar à playlist'}" title="${dentro ? 'Já está na playlist' : 'Adicionar à playlist'}"${dentro ? ' disabled' : ''}>${ic(dentro ? 'check' : 'list-plus')}</button></div></article>`;
};
const cardLib = (f, i) => plAddMode ? cardLibPlaylist(f, i) : `<article class="mc" data-vid="${esc(f.id)}">${cover(f.id, filtro === 'todas' ? '' : 's')}
  <div class="mc-b"><b class="mc-t" title="${esc(f.titulo)}">${esc(f.titulo)}</b><span class="mc-a" title="${esc(f.artista||'')}">${esc(f.artista||'')}</span><div class="mc-m">${chips(f)}<span class="chip">${ic('disc')}${f.tocadas}x</span></div></div>
  <div class="mc-x">${favBtn(f.id)}<button class="ib" data-radio="${i}" aria-label="Tocar rádio de ${esc(f.artista || f.titulo)}" title="Rádio deste artista">${ic('disc')}</button><button class="ib add" data-lib="${i}" aria-label="Adicionar à fila" title="Adicionar à fila">${ic('plus')}</button>${activePlaylistId ? `<button class="ib" data-pladd="${i}" aria-label="Adicionar à playlist" title="Adicionar à playlist">${ic('list-plus')}</button>` : ''}</div></article>`;

function marcar() {
  if (!S) return;
  const fila = new Set(S.fila.map(f => f.id)), now = S.atual && S.atual.id;
  $$('[data-vid]').forEach(c => {
    const id = c.dataset.vid, q = fila.has(id);
    c.classList.toggle('inq', q); c.classList.toggle('now', id === now);
    const fb = c.querySelector('[data-nq]');
    if (fb) fb.disabled = !(q || id === now || favs.has(id));
  });
}
async function loadFavs() {
  try { favs = new Set((await api('/api/biblioteca?filtro=favoritas')).map(f => f.id)); } catch {}
  $$('[data-favid]').forEach(b => b.classList.toggle('on', favs.has(b.dataset.favid)));
}

// Aleatório e repetir valem para a fila inteira (o servidor guarda em /api/modos).
function pintarModosPlayer(s) {
  const sh = $('#vfp-shuffle'), rp = $('#vfp-repeat');
  if (sh) { sh.classList.toggle('on', !!s.shuffle); sh.setAttribute('aria-pressed', String(!!s.shuffle)); }
  if (!rp) return;
  const modo = s.repeat_track ? 'one' : s.repeat_playlist ? 'all' : 'off';
  rp.dataset.modo = modo;
  rp.classList.toggle('on', modo !== 'off');
  rp.setAttribute('aria-pressed', String(modo !== 'off'));
  rp.innerHTML = ic(modo === 'one' ? 'repeat-one' : 'repeat');
  rp.setAttribute('aria-label', modo === 'one' ? 'Repetindo esta música' : modo === 'all' ? 'Repetindo a fila' : 'Repetir desativado');
}

function renderPlayer(s) {
  const a = s.atual, pl = $('#player');
  pl.classList.toggle('idle', !a);
  pl.classList.toggle('playing', !!a && s.tocando && !s.pausado);
  const emReproducao = !!a && s.tocando && !s.pausado;
  $('#vybe-fullplayer')?.classList.toggle('tocando', !!a && s.tocando && !s.pausado);
  const estadoPlayer = !a ? 'AGUARDANDO MÚSICA' : emReproducao ? 'TOCANDO AGORA' : s.pausado ? 'PAUSADO' : 'PRONTO PARA TOCAR';
  const rotuloPlayer = $('#vfp-state-label');
  if (rotuloPlayer) rotuloPlayer.textContent = estadoPlayer;
  const k = a ? a.id : '';
  if (k !== plKey) {
    plKey = k;
    $('#pcv').innerHTML = a ? cover(a.id, 'pcv') : `<div class="cv pcv">${ic('disc','ph')}</div>`;
    $('#plbg').style.backgroundImage = a ? `url(${thumb(a.id)})` : '';
  }
  $('#pstx').textContent = !a ? 'Nada tocando' : !s.tocando ? 'Carregando…' : s.pausado ? 'Pausado' : 'Tocando agora';
  $('#atual').innerHTML = a
    ? `<b title="${esc(a.titulo)}" aria-label="${esc(a.titulo)}">${esc(a.titulo)}</b>${a.artista ? `<span class="mut" title="${esc(a.artista)}">${esc(a.artista)}</span>` : ''}<div class="mc-m"><span class="chip who">${avEl(a.avatar, whoName(a))}${esc(whoFull(a))}</span></div>`
    : '<b>Nada tocando</b><span class="mut">Adicione músicas pela busca ou biblioteca.</span>';
  $('#bpause').innerHTML = ic(a && s.tocando && !s.pausado ? 'pause' : 'play', 'f');
  // Mantém mini-player e player expandido sincronizados com a música atual.
  const title = a ? a.titulo : 'Nada tocando', artist = a ? (a.artista || 'Artista desconhecido') : 'Escolha uma música';
  $('#vmp-title').textContent = title; $('#vmp-artist').textContent = artist; $('#vfp-title').textContent = title; $('#vfp-artist').textContent = artist;
  const favButton = $('#vfp-fav'); const isFav = !!(a && favs.has(a.id)); favButton.textContent = isFav ? '♥' : '♡'; favButton.classList.toggle('on', isFav); favButton.setAttribute('aria-pressed', String(isFav)); favButton.disabled = !a;
  const miniCover = $('#vmp-cover'), fullCover = $('#vfp-cover');
  if (k !== (renderPlayer.capaKey || '')) { renderPlayer.capaKey = k; pintaFundoCapa(a).catch(() => {}); }
  if (k !== (renderPlayer.miniKey || '')) { renderPlayer.miniKey = k; miniCover.innerHTML = a ? cover(a.id,'') : `<div class="cv">${ic('disc','ph')}</div>`; fullCover.innerHTML = a ? cover(a.id,'') : `<div class="cv">${ic('disc','ph')}</div>`; buscarLetrasFaixa(a); }
  const playing = !!a && s.tocando && !s.pausado; const playIcon = playing ? 'pause' : 'play';
  $('#vmp-play').innerHTML = ic(playIcon,'f'); $('#vfp-play').innerHTML = ic(playIcon,'f');
  $('#vybe-mini-player').style.display = a ? 'flex' : 'none';
  document.body.classList.toggle('tem-player', !!a);
  $('#bdl').dataset.dl = a ? a.id : ''; $('#bdl').disabled = !a; dlPintar(a ? a.id : '');
  if (!a) { $('#pbar').style.width = '0'; $('#vmp-bar').style.width = '0'; $('#tcur').textContent = '0:00'; $('#tdur').textContent = '--:--'; }
  pintarModosPlayer(s);
  // A área Social mostra a faixa atual no card de publicação (js/social.js).
  if (typeof socComposePintar === 'function') socComposePintar();
}
/* ---------- fundo do player: cores da capa da música ---------- */
const coresCapa = new Map();
let camadaFundo = 'a';
const hslCss = (h, s, l) => `hsl(${Math.round(h)} ${Math.round(s)}% ${Math.round(l)}%)`;
function rgbParaHsl(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
  let h = 0;
  if (d) {
    if (max === r) h = ((g - b) / d) % 6;
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h = h * 60; if (h < 0) h += 360;
  }
  const l = (max + min) / 2;
  return [h, d ? d / (1 - Math.abs(2 * l - 1)) : 0, l];
}
// Escurece e limita a saturação para o texto branco continuar legível.
function paletaDeTom(h, s) {
  const sat = Math.max(0, s * 100);
  const acento = hslCss(h, Math.min(82, Math.max(58, sat * 1.28)), 55);
  return {
    c1: hslCss(h, Math.min(64, Math.max(30, sat * 1.18)), 34),
    c2: hslCss(h, Math.min(48, Math.max(20, sat * 0.92)), 12),
    accent: acento,
    glow: `hsla(${Math.round(h)} ${Math.min(82, Math.max(58, sat * 1.28))}% 55% / .30)`,
  };
}
function paletaDoId(id) {
  const txt = String(id || ''); let h = 0;
  for (let i = 0; i < txt.length; i++) h = (h * 31 + txt.charCodeAt(i)) % 360;
  return paletaDeTom(h, 0.34);
}
function corDaImagem(url) {
  return new Promise(resolve => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.referrerPolicy = 'no-referrer';
    img.onload = () => {
      try {
        const n = 26, cv = document.createElement('canvas');
        cv.width = cv.height = n;
        const g = cv.getContext('2d', {willReadFrequently: true});
        g.drawImage(img, 0, 0, n, n);
        const px = g.getImageData(0, 0, n, n).data, faixas = new Map();
        for (let i = 0; i < px.length; i += 4) {
          if (px[i + 3] < 200) continue;
          const [h, s, l] = rgbParaHsl(px[i], px[i + 1], px[i + 2]);
          if (l < 0.1 || l > 0.92 || s < 0.18) continue;   // ignora branco, preto e cinza
          const k = Math.floor(h / 30) % 12, e = faixas.get(k) || {n: 0, h: 0, s: 0};
          e.n++; e.h += h; e.s += s; faixas.set(k, e);
        }
        let melhor = null;
        for (const e of faixas.values()) {
          const peso = e.n * (0.35 + e.s / e.n);
          if (!melhor || peso > melhor.peso) melhor = {peso, h: e.h / e.n, s: e.s / e.n};
        }
        resolve(melhor ? paletaDeTom(melhor.h, melhor.s) : null);
      } catch { resolve(null); }
    };
    img.onerror = () => resolve(null);
    img.src = url;
  });
}
// Duas camadas se alternam para a troca de cor acontecer em fade.
function aplicaPaleta({c1, c2, accent, glow}, imagem='') {
  const alvo = camadaFundo === 'a' ? $('#vfp-bg-b') : $('#vfp-bg-a');
  const atual = camadaFundo === 'a' ? $('#vfp-bg-a') : $('#vfp-bg-b');
  if (!alvo || !atual) return;
  alvo.style.setProperty('--c1', c1);
  alvo.style.setProperty('--c2', c2);
  alvo.style.setProperty('--cover-image', imagem ? `url(\"${imagem}\")` : 'none');
  const corAcento = accent || c1, brilho = glow || 'rgba(255,255,255,.18)';
  const player = $('#vybe-fullplayer');
  if (player) {
    player.style.setProperty('--track-accent', corAcento);
    player.style.setProperty('--track-glow', brilho);
  }
  const mini = $('#vybe-mini-player');
  if (mini) {
    mini.style.setProperty('--track-accent', corAcento);
    mini.style.setProperty('--track-glow', brilho);
  }
  alvo.classList.add('on');
  atual.classList.remove('on');
  camadaFundo = camadaFundo === 'a' ? 'b' : 'a';
}
async function pintaFundoCapa(a) {
  const chave = a ? `${a.id || a.vid || ''}|${thumb(a.id || a.vid || '')}` : '';
  if (pintaFundoCapa.chave === chave) return;
  pintaFundoCapa.chave = chave;
  if (!a) return aplicaPaleta({c1: '#242832', c2: '#101216', accent: '#a78bfa', glow: 'rgba(167,139,250,.28)'}, '');
  let paleta = coresCapa.get(chave);
  if (!paleta) {
    const imagemCapa = thumb(a.id || a.vid || '');
    paleta = (await corDaImagem(imagemCapa)) || paletaDoId(a.id || a.vid || a.titulo);
    paleta.imagem = imagemCapa;
    if (coresCapa.size > 80) coresCapa.clear();
    coresCapa.set(chave, paleta);
  }
  if (pintaFundoCapa.chave === chave) aplicaPaleta(paleta, paleta.imagem || thumb(a.id || a.vid || ''));
}

function progresso() {
  const a = S && S.atual; if (!a || !au.src.includes('/audio/')) return;
  const d = isFinite(au.duration) && au.duration > 0 ? au.duration : a.duracao, c = au.currentTime || 0;
  $('#tcur').textContent = fmt(c) || '0:00'; $('#tdur').textContent = fmt(d) || '--:--';
  $('#pbar').style.width = d ? Math.min(100, c / d * 100) + '%' : '0';
  $('#vfp-current').textContent = $('#tcur').textContent; $('#vfp-duration').textContent = $('#tdur').textContent; $('#vfp-bar').style.width = $('#pbar').style.width; $('#vmp-bar').style.width = $('#pbar').style.width; $('#vfp-seek').setAttribute('aria-valuenow', String(d ? Math.round(c / d * 100) : 0));
  const agora = Date.now();   // avisa o servidor a posição (para o overlay), no máx. a cada 2s
  if (agora - (progresso.t || 0) > 2000 && !au.paused) {
    progresso.t = agora;
    api('/api/posicao', {seq: seqAtual, pos: c, dur: isFinite(au.duration) ? au.duration : 0}).catch(() => {});
  }
}
au.addEventListener('timeupdate', progresso);
au.addEventListener('loadedmetadata', progresso);
au.onended = () => api('/api/terminou', {seq: seqAtual}).catch(() => {});

async function iniciar() {
  if (window.TikMusicAuth) {
    const token = TikMusicAuth.obterAccessToken();
    if (token) {
      const boot = await fetch('/api/auth/supabase', {method:'POST', headers:{Authorization:'Bearer ' + token}});
      if (boot.ok) sbBoundToken = token;
      else if (boot.status === 401) { TikMusicAuth.sair(); return mostrarLogin(); }
      else console.warn('[Supabase] indisponível; tentando abrir dados locais.');
    }
  }
  const r = await fetch('/api/eu');
  if (!r.ok) return mostrarLogin();
  const eu = await r.json();
  logado = true;
  $('#login').classList.add('hide'); $('#app').classList.remove('hide');
  currentTab = 'fila'; try { history.replaceState({vybeTab:'fila'}, '', location.pathname); } catch {}
  navigateTab('fila', {history:false, scroll:false});
  $('#nome').textContent = eu.nome;
  $('#c_nome').value = eu.nome;
  $('#c_tiktok').value = eu.tiktok || '';
  $('#c_dur').value = eu.cfg.max_duracao;
  $('#c_pp').value = eu.cfg.max_por_pessoa;
  $('#c_votos').value = eu.cfg.votos_pular;
  $('#c_bloq').value = eu.cfg.bloqueadas.join(', ');
  $('#c_mods').value = eu.cfg.mods.join(', ');
  const o = location.origin;
  $('#c_ovl').innerHTML = [['Overlay de músicas (lista transparente)', o + '/overlay/' + eu.overlay + '/musicas'], ['Overlay unificado', o + '/overlay/' + eu.overlay + '/unificado'], ['Música (agora tocando)', o + '/overlay/' + eu.overlay], ['Fila', o + '/overlay/' + eu.overlay + '/fila'], ['Histórico', o + '/overlay/' + eu.overlay + '/historico'], ['Chat', o + '/chat?t=' + eu.overlay + '&modo=chat'], ['Presentes', o + '/chat?t=' + eu.overlay + '&modo=presentes']]
    .map(([n, u]) => `<div class="ovl"><div><small>${n}</small><code>${esc(u)}</code></div><button class="ib" data-copy="${esc(u)}" aria-label="Copiar link ${n}">${ic('copy')}</button></div>`).join('');
  OVTOKEN = eu.overlay; ovPreencher(eu.ov || {}); $('#ovpv').removeAttribute('src');
  omDemo = false; $('#bomdemo').lastChild.textContent = 'Testar com músicas fictícias';
  omPreencher(eu.ovm || {}); $('#ompv').removeAttribute('src');
  $('#om_url').textContent = o + '/overlay/' + eu.overlay + '/musicas'; $('#bomcopy').dataset.copy = o + '/overlay/' + eu.overlay + '/musicas';
  seqAtual = null;
  loadFavs(); await loadRecoPrefs(); loadRecommendations(true); loadDescobertas(); loadHomeShelves(); loadDownloads(); refresh(); carregarConvites(); carregarAtualizacoes(false);
  ligarTagsAdmin(); carregarTagsAdmin();
  verificarAtualizacaoObrigatoria();
  if (window.TikMusicAuth) sincronizar().then(x => { if (x.ok) { loadFavs(); loadLib(); loadPlaylists(); } else if (x.erro) console.warn('[Supabase]', x.erro); }).catch(e => console.warn('[Supabase sync]', e));
}

/* O campo de identificação aceita os dois: com "@" é e-mail, sem é o nome de usuário. */
const ehEmail = valor => valor.includes('@');

async function entrar(rota, b) {
  b.classList.add('busy');
  $('#l_err').textContent = '';
  try {
    const cadastro = rota === '/api/registrar';
    const ident = $('#l_nome').value.trim();
    const email = $('#l_email').value.trim();
    const senha = $('#l_senha').value;
    const convite = $('#l_conv').value.trim();
    marcarCampoAuth('#l_nome', !ident);
    marcarCampoAuth('#l_email', cadastro && !email);
    marcarCampoAuth('#l_senha', !senha);
    if (!ident || !senha || (cadastro && !email)) {
      throw new Error(cadastro ? 'Preencha nome, e-mail e senha.' : 'Preencha seu nome de usuário ou e-mail e a senha.');
    }
    if (cadastro && $('#l_senha2').value !== senha) {
      marcarCampoAuth('#l_senha2', true);
      throw new Error('As senhas não conferem.');
    }
    limparErrosAuth();
    if (window.TikMusicAuth) {
      const raw = cadastro
        ? TikMusicAuth.registrar(ident, email, senha, convite)
        : TikMusicAuth.entrar(ident, senha);
      const online = JSON.parse(raw);
      if (!online.ok) throw new Error(online.erro || 'Não foi possível autenticar na Supabase.');
      // Vincula o SQLite ao UUID real do Auth. A senha não é duplicada no banco local.
      const token = TikMusicAuth.obterAccessToken();
      // No login por e-mail o nome local vem do perfil (metadata); o @ digitado vai sempre.
      const corpo = cadastro || !ehEmail(ident) ? {nome: ident, senha} : {senha};
      const local = await fetch('/api/auth/supabase', {method:'POST', headers:{'Content-Type':'application/json', Authorization:'Bearer ' + token}, body:JSON.stringify(corpo)});
      const localData = await local.json();
      if (!local.ok) throw new Error(localData.erro || 'Não foi possível preparar o perfil local do bot.');
    } else {
      const body = cadastro ? {nome: ident, email, senha, convite} : {nome: ident, senha};
      const r = await fetch(rota, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
      const d = await r.json();
      if (!r.ok) throw new Error(d.erro || 'Não foi possível entrar.');
    }
    $('#l_err').textContent = ''; $('#l_senha').value = ''; $('#l_senha2').value = '';
    iniciar();
  } catch (e) {
    const msg = e.message || 'Não foi possível conectar ao servidor.';
    $('#l_err').textContent = msg;
    if (/convite/i.test(msg)) marcarCampoAuth('#l_conv', true);
  } finally { b.classList.remove('busy'); }
}

/* ----- estado visual dos campos de acesso (sem mudar as regras de login) ----- */
function marcarCampoAuth(sel, invalido) {
  const el = $(sel);
  if (!el) return;
  el.closest('.ip')?.classList.toggle('invalido', !!invalido);
  el.setAttribute('aria-invalid', invalido ? 'true' : 'false');
}
function limparErrosAuth() {
  ['#l_nome', '#l_email', '#l_senha', '#l_senha2', '#l_conv'].forEach(sel => marcarCampoAuth(sel, false));
}
function aplicarModoAuth(modo) {
  const card = document.querySelector('#login .card');
  if (!card) return;
  // Trocar de aba não deve perder o que já foi digitado: o e-mail serve de identificador.
  const email = $('#l_email').value.trim();
  if (modo === 'entrar' && email && !$('#l_nome').value.trim()) $('#l_nome').value = email;
  card.dataset.authmode = modo;
  $$('#login .auth-mode').forEach(b => {
    const on = b.dataset.authmodeBtn === modo;
    b.classList.toggle('is-on', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  const dica = $('#l_hint');
  if (dica) dica.textContent = modo === 'criar'
    ? 'Crie sua conta com nome, e-mail, senha e o código de convite.'
    : 'Entre com seu nome de usuário ou e-mail.';
  $('#l_senha2').value = '';
  limparErrosAuth();
  $('#l_err').textContent = '';
}
$$('#login .auth-mode').forEach(b => b.addEventListener('click', () => aplicarModoAuth(b.dataset.authmodeBtn)));
$$('#login .eye').forEach(b => b.addEventListener('click', () => {
  const campo = document.getElementById(b.dataset.olho);
  if (!campo) return;
  const mostrar = campo.type === 'password';
  campo.type = mostrar ? 'text' : 'password';
  b.setAttribute('aria-pressed', mostrar ? 'true' : 'false');
  b.setAttribute('aria-label', mostrar ? 'Ocultar senha' : 'Mostrar senha');
}));
['#l_nome', '#l_email', '#l_senha', '#l_senha2', '#l_conv'].forEach(sel => {
  const el = $(sel);
  if (!el) return;
  el.addEventListener('input', () => {
    marcarCampoAuth(sel, false);
    el.closest('.ip')?.classList.toggle('preenchido', !!el.value.trim());
  });
});

/* ----- recuperação de senha (Supabase) ----- */
let recEmail = '';
function abrirRecuperacao() {
  const ident = $('#l_nome').value.trim();
  recEmail = $('#l_email').value.trim() || (ehEmail(ident) ? ident : '');
  $('#rec_email').value = recEmail;
  $('#rec_passo1').classList.remove('hide');
  $('#rec_passo2').classList.add('hide');
  $('#rec_err').textContent = ''; $('#rec_err2').textContent = '';
  $('#recuperar').classList.remove('hide');
  $('#login').classList.add('hide'); $('#app').classList.add('hide');
  setTimeout(() => $('#rec_email').focus(), 60);
}
function fecharRecuperacao() {
  $('#recuperar').classList.add('hide');
  if (recEmail) {
    if (document.querySelector('#login .card').dataset.authmode === 'criar') $('#l_email').value = recEmail;
    else $('#l_nome').value = recEmail;
  }
  mostrarLogin();
}
/* O Android chama esta função quando o app é aberto pelo link do e-mail de recuperação
   (App Link da página do VYBE). O link já vem com a sessão, então vai direto para o passo 2. */
window.vybeRecuperacao = function (link) {
  const alvo = String(link || '').trim();
  if (!alvo) return;
  $('#rec_email').value = '';
  $('#rec_passo1').classList.add('hide');
  $('#rec_passo2').classList.remove('hide');
  $('#rec_link').value = alvo;
  $('#rec_err').textContent = ''; $('#rec_err2').textContent = '';
  $('#recuperar').classList.remove('hide');
  $('#login').classList.add('hide'); $('#app').classList.add('hide');
  setTimeout(() => $('#rec_senha').focus(), 80);
};
/* O backend responde {"erro": "..."} e a ponte nativa {"ok":false,...}: os dois são falha. */
function contaFalhou(r) { return !r || r.ok === false || !!r.erro; }
async function chamarConta(nativo, rota, corpo) {
  if (window.TikMusicAuth && typeof nativo === 'function') {
    try { return JSON.parse(nativo()); }
    catch { return { ok: false, erro: 'Não foi possível falar com a conta VYBE.' }; }
  }
  try {
    const r = await fetch(rota, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(corpo)});
    return await r.json();
  } catch { return { ok: false, erro: 'Sem conexão com a conta VYBE.' }; }
}
async function pedirRecuperacao() {
  const erro = $('#rec_err'); erro.textContent = '';
  const email = $('#rec_email').value.trim();
  if (!email) { erro.textContent = 'Informe o e-mail da conta.'; return; }
  const b = $('#rec_enviar'); b.classList.add('busy'); b.disabled = true;
  try {
    const r = await chamarConta(
      () => TikMusicAuth.recuperarSenha(email),
      '/api/conta/recuperar', {email});
    if (contaFalhou(r)) throw new Error((r && r.erro) || 'Não foi possível enviar o e-mail.');
    recEmail = email;
    $('#rec_passo1').classList.add('hide'); $('#rec_passo2').classList.remove('hide');
    setTimeout(() => $('#rec_link').focus(), 60);
    toast('Se este e-mail tiver conta, o link já está na caixa de entrada.', 'ok');
  } catch (e) { erro.textContent = e.message || 'Não foi possível enviar o e-mail.'; }
  finally { b.classList.remove('busy'); b.disabled = false; }
}
async function confirmarNovaSenha() {
  const erro = $('#rec_err2'); erro.textContent = '';
  const link = $('#rec_link').value.trim();
  const s1 = $('#rec_senha').value, s2 = $('#rec_senha2').value;
  if (!link) { erro.textContent = 'Cole o link inteiro do e-mail ou o código de 6 dígitos.'; return; }
  if (s1.length < 8) { erro.textContent = 'A senha precisa ter pelo menos 8 caracteres.'; return; }
  if (s1 !== s2) { erro.textContent = 'As duas senhas não são iguais.'; return; }
  const b = $('#rec_redefinir'); b.classList.add('busy'); b.disabled = true;
  try {
    const r = await chamarConta(
      () => TikMusicAuth.redefinirSenha(link, s1),
      '/api/conta/redefinir', {link, senha: s1});
    if (contaFalhou(r)) throw new Error((r && r.erro) || 'Não foi possível redefinir a senha.');
    $('#rec_link').value = ''; $('#rec_senha').value = ''; $('#rec_senha2').value = '';
    fecharRecuperacao();
    toast('Senha alterada. Entre com a nova senha.', 'ok');
    setTimeout(() => $('#l_senha').focus(), 80);
  } catch (e) { erro.textContent = e.message || 'Não foi possível redefinir a senha.'; }
  finally { b.classList.remove('busy'); b.disabled = false; }
}
// ---- Diagnóstico (1.9.0): versão, servidor, cofre, espaço e últimos erros ----
let diagAtual = null;

function diagTexto(d) {
  const v = d.versao || {}, srv = d.servidor || {}, cf = d.cofre || {}, esp = d.espaco || {},
        bib = d.biblioteca || {}, banco = d.banco || {};
  const linhas = [
    `Versão: ${v.versao || '?'} (code ${v.code || 0}, ${v.plataforma || '?'})`,
    `Servidor: ${srv.host || '?'}:${srv.porta || '?'}`,
    `Cofre: ${cf.disponivel ? 'disponível' : 'indisponível'} (${cf.marca || '?'})`,
    `Espaço: downloads ${esp.downloads_mb || 0} MB · músicas ${esp.musicas_mb || 0} MB · banco ${esp.banco_mb || 0} MB`,
    `Biblioteca: ${bib.faixas || 0} faixas · ${bib.playlists || 0} playlists · ${bib.favoritas || 0} favoritas`,
    `Migração do banco: ${banco.migracao ?? '?'}`,
  ];
  const erros = d.erros || [];
  linhas.push('', erros.length ? 'Últimos erros:' : 'Nenhum erro registrado.');
  erros.forEach(e => linhas.push(`  ${e.quando} ${e.onde} — ${e.erro}`));
  const log = (d.log || []).slice(0, 8);
  if (log.length) { linhas.push('', 'Últimas mensagens:'); log.forEach(l => linhas.push('  ' + l)); }
  return linhas.join('\n');
}

async function carregarDiagnostico() {
  const pre = $('#diag_pre');
  pre.textContent = 'Carregando…';
  try {
    const d = await api('/api/diagnostico');
    if (contaFalhou(d)) throw new Error((d && d.erro) || 'Não foi possível ler o diagnóstico.');
    diagAtual = d;
    pre.textContent = diagTexto(d);
  } catch (e) {
    pre.textContent = e.message || 'Não foi possível ler o diagnóstico.';
  }
}

function abrirDiagnostico() {
  $('#diag').classList.remove('hide');
  carregarDiagnostico();
}

function fecharDiagnostico() { $('#diag').classList.add('hide'); }

async function exportarDiagnostico() {
  try {
    const r = await fetch('/api/diagnostico/log');
    if (!r.ok) throw new Error('Não foi possível exportar o log.');
    const texto = await r.text();
    if (window.TikMusicFiles) { TikMusicFiles.exportarTexto('vybe-diagnostico.txt', 'text/plain', texto); return; }
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([texto], {type: 'text/plain;charset=utf-8'}));
    a.download = 'vybe-diagnostico.txt';
    document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
  } catch (e) { toast(e.message || 'Não foi possível exportar o log.', 'warn'); }
}

// O diagnóstico saiu do menu: cinco toques na versão instalada abrem a tela.
let toquesVersao = 0, timerVersao = 0;
$('#up_resumo').addEventListener('click', () => {
  toquesVersao += 1;
  clearTimeout(timerVersao);
  timerVersao = setTimeout(() => { toquesVersao = 0; }, 3000);
  if (toquesVersao >= 5) { toquesVersao = 0; abrirDiagnostico(); }
});
$('#diag_fechar').addEventListener('click', fecharDiagnostico);
$('#diag_atualizar').addEventListener('click', carregarDiagnostico);
$('#diag_exp').addEventListener('click', exportarDiagnostico);

$('#rec_abrir').addEventListener('click', abrirRecuperacao);
$('#rec_fechar').addEventListener('click', fecharRecuperacao);
$('#rec_voltar').addEventListener('click', fecharRecuperacao);
$('#rec_enviar').addEventListener('click', pedirRecuperacao);
$('#rec_redefinir').addEventListener('click', confirmarNovaSenha);
$('#rec_link').addEventListener('keydown', e => { if (e.key === 'Enter') $('#rec_senha').focus(); });
$('#rec_senha2').addEventListener('keydown', e => { if (e.key === 'Enter') confirmarNovaSenha(); });

let proximaEnviada = '';
function sincronizarAudio(s) {
  // A próxima faixa vai para o player nativo pré-carregar (pular deixa de esperar o stream).
  // Só reenvia quando muda: é uma chamada por refresh, mas sem tráfego inútil.
  if (PLAYER_NATIVO && window.VybePlayer.proxima) {
    const prox = s.proximo ? JSON.stringify(s.proximo) : 'null';
    if (prox !== proximaEnviada) {
      proximaEnviada = prox;
      try { window.VybePlayer.proxima(prox); } catch (e) { console.warn('[VYBE] próxima:', e); }
    }
  }
  if (s.atual && s.tocando) {
    if (seqAtual !== s.seq) {
      seqAtual = s.seq;
      // Com a tela apagada quem carrega a faixa é o serviço nativo (vigia). Se ele já está
      // com este "seq", recarregar aqui reiniciaria a música do zero ao voltar para o app.
      const jaNoPlayer = PLAYER_NATIVO && window.VybePlayer.seqCarregado
        && Number(window.VybePlayer.seqCarregado()) === s.seq;
      if (PLAYER_NATIVO && au.definirMetadados) au.definirMetadados(s.atual);
      // A troca de faixa acabou de gerar novos sinais para o perfil automático;
      // atualiza a seleção sem esperar o cache visual de 45 segundos.
      loadRecommendations(true);
      if(autoDownload && !dlInfo[s.atual.id]) setTimeout(()=>baixarAutomatico(s.atual),250);
      // Retomada (1.9.1): o servidor guarda o segundo em que o app foi fechado.
      const posInicial = Number(s.pos_seq) === Number(s.seq) ? Number(s.pos || 0) : 0;
      if (!jaNoPlayer) {
        au.src = '/audio/' + s.atual.id;
        if (posInicial > 3) {
          au.addEventListener('loadedmetadata', () => { try { au.currentTime = posInicial; } catch {} },
                              {once: true});
        }
        au.play().then(() => $('#liberar').classList.add('hide'))
                 .catch(() => { if (!PLAYER_NATIVO) $('#liberar').classList.remove('hide'); });
      }
      if (posInicial > 3 && PLAYER_NATIVO && window.VybePlayer && window.VybePlayer.buscar) {
        setTimeout(() => { try { window.VybePlayer.buscar(posInicial * 1000); } catch {} }, 600);
      }
    }
    au.volume = Math.min(1, s.volume / 100);
    if (Math.abs(Number(s.velocidade || 1) - velAplicada) > 0.01) aplicarVelocidade(s.velocidade);
    if (s.pausado && !au.paused) au.pause();
    else if (!s.pausado && au.paused && au.src && !au.ended) au.play().catch(() => {});
  } else if (!au.paused) {
    au.pause();
  }
}

// Tocar agora: o servidor troca a faixa no ciclo dele (o /api/tocar só enfileira no topo).
// Sem esperar a troca aqui, o som só começava no refresh periódico de 3 s — era o atraso
// que o pessoal relatava entre tocar numa música e ela começar.
async function tocarAgora(id) {
  const r = await api('/api/tocar', {id});
  if (!r.ok) throw new Error(r.erro || r.msg || 'Não foi possível reproduzir.');
  const seqAntes = S && S.seq;
  for (let i = 0; i < 16; i++) {
    try { await refresh(); } catch (e) { console.warn('[VYBE] estado:', e); }
    if (S && S.seq !== seqAntes && S.atual && String(S.atual.id) === String(id)) break;
    await new Promise(res => setTimeout(res, 250));
  }
  return r;
}

async function refresh() {
  if (!logado) return;
  let s;
  try { s = await api('/api/estado'); } catch { return; }
  S = s;
  renderHomeInteligente();
  sincronizarAudio(s);
  if (!$(PSHEET).classList.contains('hide')) pintarPlayerSheet(s);
  const c = $('#con');
  c.className = !s.tiktok ? '' : s.conectado ? 'on' : 'wait';
  c.textContent = !s.tiktok ? 'Defina seu @ em Config' : (s.conectado ? 'Live conectada' : 'Aguardando live');
  if (prevCon !== null && prevCon !== s.conectado && s.tiktok) toast(s.conectado ? 'Live conectada' : 'Live desconectada', s.conectado ? 'ok' : 'warn');
  prevCon = s.conectado;
  renderPlayer(s);
  if ($('#tab-pl') && !$('#tab-pl').classList.contains('hide')) plPintarModos();
  const v = $('#vol');
  if (document.activeElement !== v) { v.value = s.volume; v.style.setProperty('--v', s.volume / 1.3 + '%'); $('#volv').textContent = s.volume + '%'; }
  $('#auto').checked = s.autoplay;
  renderFilaTray();
  marcar();
  const i = s.imp;
  if (!i.rodando && i.total && i.feitas >= i.total && lastImportSync !== i.total) { lastImportSync = i.total; if (window.TikMusicAuth) sincronizar().then(x => { if (x.ok) loadPlaylists(); }).catch(() => {}); }
  $('#impst').textContent = i.total ? `${i.rodando ? 'Importando' : 'Concluído'}: ${i.feitas}/${i.total} (${i.falhas} falhas)` : '';
  $('#impb').classList.toggle('hide', !i.total);
  $('#impb i').style.width = i.total ? Math.round((i.feitas + i.falhas) / i.total * 100) + '%' : '0';
}

async function loadPlaylists() {
  try {
    const rows = await api('/api/playlists');
    const statPlaylists = $('#library-stat-playlists');
    if (statPlaylists) statPlaylists.textContent = String(Array.isArray(rows) ? rows.length : 0);
    const palettes = ['mint','violet','blue','amber','rose','teal'];
    $('#pl_list').innerHTML = rows.length ? rows.map((p,i) => `<article class="playlist-row ${activePlaylistId === p.id ? 'selected' : ''}">
      <button class="playlist-row-open" data-plsel="${esc(p.id)}" type="button" aria-label="Abrir playlist ${esc(p.nome)}">
        <span class="playlist-cover ${palettes[i % palettes.length]} ${p.cover_url ? 'has-image' : ''}">${p.cover_url ? `<img class="playlist-cover-image" src="${esc(p.cover_url)}" alt="" loading="lazy">` : '<svg class="ic"><use href="#i-disc"/></svg>'}</span>
        <span class="playlist-meta"><b class="playlist-name" title="${esc(p.nome)}">${esc(p.nome)}</b><small>${Number(p.track_count||0)} ${Number(p.track_count||0)===1?'música':'músicas'}</small></span>
      </button>
      <button class="playlist-menu-toggle" type="button" data-plmenu="${esc(p.id)}" aria-label="Opções de ${esc(p.nome)}" aria-expanded="false">⋮</button>
      <div class="playlist-menu hide" data-plmenu-panel="${esc(p.id)}"><button type="button" data-plmenu-add="${esc(p.id)}">+ Adicionar músicas</button><button type="button" data-plcover="${esc(p.id)}">Alterar capa</button><button type="button" data-plrename="${esc(p.id)}">Renomear</button><button type="button" data-pldel="${esc(p.id)}">Excluir playlist</button></div>
    </article>`).join('') : empty('list','Nenhuma playlist','Crie sua primeira playlist para começar sua coleção.');
    if (activePlaylistId && rows.some(p => p.id === activePlaylistId) && !$('#tab-pl').classList.contains('hide')) await loadPlaylistTracks(activePlaylistId);
  } catch (e) { console.warn('[VYBE playlists]',e); }
}
async function openPlaylistAddMode(id) {
  if (id) activePlaylistId = id;
  if (!activePlaylistId) { toast('Abra uma playlist primeiro.', 'warn'); return; }
  if (currentTab !== 'bib') navigateTab('bib');
  const playlists = await api('/api/playlists');
  const selected = playlists.find(p => p.id === activePlaylistId) || {};
  plAddMode = true;
  try {
    const dentro = await api('/api/playlists/' + encodeURIComponent(activePlaylistId) + '/tracks');
    plTracksAtual = Array.isArray(dentro) ? dentro : [];
  } catch { plTracksAtual = []; }
  plAddVids = new Set(plTracksAtual.map(t => String(t.vid || t.id || '')).filter(Boolean));
  filtro = 'todas';
  $('#library-playlists-card').style.display = 'none';
  $('#library-tracks-card').style.display = 'block';
  $('#playlist-add-mode-head').classList.remove('hide');
  $('#library-tracks-title').classList.add('hide');
  $('#playlist-add-mode-title').textContent = selected.nome ? 'Adicionar à ' + selected.nome : 'Escolher músicas';
  $('#qlib').value = '';
  $('#qlib').placeholder = 'Buscar música ou artista na coleção';
  await loadLib();
  $('#playlist-add-mode-head').scrollIntoView({behavior:'smooth',block:'start'});
}

async function adicionarNaPlaylist(faixa, botao) {
  if (!faixa || !activePlaylistId) throw new Error('Escolha uma playlist antes de adicionar músicas.');
  const r = await api('/api/playlists/' + encodeURIComponent(activePlaylistId) + '/tracks', {id: faixa.id});
  if (!r.ok) throw new Error(r.erro || 'Não foi possível adicionar');
  const vid = String(faixa.id);
  plAddVids.add(vid);
  $$('article[data-vid]').forEach(c => { if (c.dataset.vid === vid) c.classList.add('naplaylist'); });
  if (botao) { botao.classList.add('done'); botao.innerHTML = ic('check'); botao.disabled = true; }
  toast(r.ja_existe ? 'Essa música já está na playlist.' : '“' + (faixa.titulo || 'Música') + '” adicionada à playlist');
  return r;
}

function resetPlaylistAddMode() {
  if (!plAddMode) return;
  plAddMode = false; plAddVids = new Set();
  $('#playlist-add-mode-head')?.classList.add('hide');
  $('#library-tracks-title')?.classList.remove('hide');
  const q = $('#qlib');
  if (q) { q.value = ''; q.placeholder = 'Filtrar por nome'; }
  $('#library-tracks-card').style.display = 'none';
  $('#library-playlists-card').style.display = 'block';
}

async function closePlaylistAddMode() {
  resetPlaylistAddMode();
  if (activePlaylistId) { await loadPlaylistTracks(activePlaylistId); navigateTab('pl'); }
  else await loadPlaylists();
}

const PL_PALETAS = ['mint','violet','blue','amber','rose','teal'];
function plTocandoEsta() {
  return !!(S && S.atual && plTracksAtual.some(t => String(t.vid) === String(S.atual.id)));
}
function plPintarModos() {
  const sh = $('#bpl_shuffle'), rp = $('#bpl_repeat'), play = $('#bpl_play');
  if (sh) sh.setAttribute('aria-pressed', String(!!activePlaylistModes.shuffle));
  const modo = activePlaylistModes.repeat_track ? 'one' : activePlaylistModes.repeat_playlist ? 'all' : 'off';
  if (rp) {
    rp.setAttribute('aria-pressed', String(modo !== 'off'));
    rp.dataset.modo = modo;
    rp.innerHTML = ic(modo === 'one' ? 'repeat-one' : 'repeat');
    rp.setAttribute('aria-label', modo === 'one' ? 'Repetindo esta música' : modo === 'all' ? 'Repetindo a playlist' : 'Repetir desativado');
  }
  if (play) {
    const ativo = plTocandoEsta() && S.tocando && !S.pausado;
    play.classList.toggle('is-playing', ativo);
    play.innerHTML = ic(ativo ? 'pause' : 'play', ativo ? '' : 'f');
    play.setAttribute('aria-label', ativo ? 'Pausar playlist' : 'Reproduzir playlist');
  }
}
function plLinha(t, i) {
  const vid = String(t.vid || '');
  const capa = t.artwork_url
    ? `<img src="${esc(t.artwork_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : vid ? `<img src="${thumb(vid)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc');
  return `<div class="pl-track" data-vid="${esc(vid)}">
    <button type="button" class="pl-track-open" data-plplay="${i}" aria-label="Reproduzir ${esc(t.titulo || '')}">
      <span class="pl-num">${i + 1}</span>
      <span class="pl-cover">${capa}</span>
      <span class="pl-txt"><b>${esc(t.titulo || 'Áudio')}</b><small>${esc(t.artista || 'Sem artista')}</small></span>
    </button>
    <span class="pl-dur">${t.duracao ? fmt(t.duracao) : ''}</span>
    ${vid ? `<button type="button" class="pl-row-btn" data-pltedit="${i}" aria-label="Editar ${esc(t.titulo || '')}" title="Editar título e artista">${ic('edit')}</button>` : ''}
    ${t.id ? `<button type="button" class="pl-row-btn" data-pltdel="${esc(t.id)}" aria-label="Remover ${esc(t.titulo || '')} da playlist" title="Remover da playlist">${ic('minus')}</button>` : '<span class="pl-row-btn" aria-hidden="true"></span>'}
  </div>`;
}
async function openPlaylist(id) {
  if (!id) return;
  activePlaylistId = id;
  await loadPlaylistTracks(id);
  navigateTab('pl');
}
async function loadPlaylistTracks(id) {
  if (!id) return;
  activePlaylistId = id;
  try {
    const playlists = await api('/api/playlists');
    const indice = Math.max(0, playlists.findIndex(p => p.id === id));
    const selected = playlists.find(p => p.id === id) || {};
    activePlaylistName = selected.nome || 'Playlist';
    activePlaylistModes = {shuffle: !!selected.shuffle, repeat_playlist: !!selected.repeat_playlist, repeat_track: !!selected.repeat_track};
    const tracks = await api('/api/playlists/' + encodeURIComponent(id) + '/tracks');
    plTracksAtual = Array.isArray(tracks) ? tracks : [];
    const capa = $('#pl-hero-cover');
    if (capa) {
      capa.className = 'pl-hero-cover ' + (selected.cover_url ? 'has-image' : PL_PALETAS[indice % PL_PALETAS.length]);
      capa.innerHTML = selected.cover_url
        ? `<img class="playlist-cover-image" src="${esc(selected.cover_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
        : ic('disc');
    }
    const nome = $('#pl-hero-name');
    if (nome) nome.textContent = activePlaylistName;
    const total = plTracksAtual.reduce((a, t) => a + (Number(t.duracao) || 0), 0);
    const meta = $('#pl-hero-meta');
    if (meta) meta.innerHTML = `<b>${plTracksAtual.length}</b> ${plTracksAtual.length === 1 ? 'música' : 'músicas'}`
      + (total ? `<span class="dot"></span>${fmt(total)}` : '');
    const lista = $('#pl_tracks');
    if (lista) lista.innerHTML = plTracksAtual.length ? plTracksAtual.map(plLinha).join('')
      : `<div class="pl-empty"><span class="empty-disc">♫</span><b>Playlist vazia</b><p>Adicione músicas da sua biblioteca para começar.</p><button type="button" class="pl-add-link" data-pladd-open="${esc(id)}">Adicionar músicas</button></div>`;
    [['#bpl_add_musicas', 'pladdOpen'], ['#bpl_menu_add', 'pladdOpen'], ['#bpl_menu_cover', 'plcover'], ['#bpl_menu_rename', 'plrename'], ['#bpl_menu_del', 'pldel']]
      .forEach(([sel, chave]) => { const b = $(sel); if (b) b.dataset[chave] = id; });
    plPintarModos();
    marcar();
  } catch (e) { console.warn('[VYBE playlist]', e); }
}

// ---------- catálogo: álbuns, playlists, artistas e gêneros ----------
const CAT_TIPO = {albums:'album', playlists:'playlist', artists:'artist', genres:'genre'};
const CAT_ROTULO = {album:'ÁLBUM', playlist:'PLAYLIST', artist:'ARTISTA', genre:'GÊNERO'};
const CAT_TITULO = {
  all:'Buscar músicas', songs:'Buscar músicas', artists:'Buscar artistas',
  albums:'Buscar álbuns', playlists:'Buscar playlists', genres:'Buscar gêneros',
};
const CAT_DICA = {
  all:'Música, artista ou link do YouTube', songs:'Nome da música ou link do YouTube',
  artists:'Nome do artista', albums:'Álbum ou artista', playlists:'Nome da playlist',
  genres:'Gênero (ex.: rock, funk, jazz)',
};

async function buscar() {
  const q = $('#q').value.trim(), tipo = CAT_TIPO[searchFilter];
  if (!q && tipo !== 'genre') return;
  $('#search-hint')?.classList.add('hide');
  $('#search-filter-note').classList.add('hide');
  $('#res').classList.remove('hide');
  if (!tipo) return buscarMusicas(q);
  $('#res').innerHTML = skel(3);
  try {
    const itens = await api('/api/catalogo/buscar', {tipo, q});
    $('#res').innerHTML = itens.length
      ? `<div class="cat-grid">${itens.map(cardCatalogo).join('')}</div>`
      : empty('search', 'Nada encontrado', `Nenhum resultado de ${CAT_ROTULO[tipo].toLowerCase()} para “${esc(q)}”.`);
    marcar();
  } catch (e) {
    $('#res').innerHTML = empty('search', 'Catálogo indisponível', esc(e.message || 'Tente de novo em instantes.'));
  }
}

async function buscarMusicas(q) {
  $('#res').innerHTML = skel(3);
  try {
    results = await api('/api/buscar', {q});
    if (!results.length) { $('#res').innerHTML = empty('search', 'Nada encontrado', 'Tente outro nome ou cole o link do YouTube.'); return; }
    // Sem rede o backend responde com a biblioteca; o aviso evita confundir com catálogo.
    const soLocal = results.every(r => r.origem === 'biblioteca');
    $('#res').innerHTML = (soLocal ? '<p class="gd" role="status">Sem internet: mostrando o que já está na sua coleção.</p>' : '')
      + results.map(cardBusca).join('');
    marcar();
  } catch { $('#res').innerHTML = ''; }
}

function cardCatalogo(g) {
  const capa = g.capa ? `<img src="${esc(g.capa)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc');
  const detalhe = [g.sub, g.faixas ? `${g.faixas} faixas` : '', g.info].filter(Boolean).join(' · ');
  return `<button type="button" class="cat-card" data-cat="${esc(g.tipo)}:${esc(g.id)}">
    <span class="cat-cover">${capa}<em class="cat-badge">${CAT_ROTULO[g.tipo] || ''}</em></span>
    <b>${esc(g.titulo)}</b><small>${esc(detalhe)}</small></button>`;
}

let catAtual = null, catDestino = null;

async function abrirCatalogo(tipo, id) {
  catAtual = {tipo, id};
  $('#cat-sheet').classList.remove('hide');
  document.body.style.overflow = 'hidden';
  try { history.pushState({vybeCatalogo: true}, '', '#catalogo'); } catch {}
  $('#cat-kicker').textContent = CAT_ROTULO[tipo] || 'CATÁLOGO';
  $('#cat-title').textContent = 'Carregando…';
  $('#cat-sub').textContent = ''; $('#cat-info').textContent = '';
  $('#cat-cv').innerHTML = ''; $('#cat-tracks').innerHTML = skel(4);
  try {
    const d = await api('/api/catalogo/detalhe', {tipo, id});
    if (!catAtual) return;
    const g = d.grupo;
    $('#cat-title').textContent = g.titulo;
    $('#cat-sub').textContent = g.sub || '';
    $('#cat-info').textContent = [g.info, g.faixas ? `${g.faixas} faixas` : '',
      `${d.faixas.length} para tocar`].filter(Boolean).join(' · ');
    $('#cat-cv').innerHTML = g.capa ? `<img src="${esc(g.capa)}" alt="" referrerpolicy="no-referrer">` : ic('disc');
    $('#cat-tracks').innerHTML = d.faixas.length ? d.faixas.map(linhaCatalogo).join('')
      : empty('list', 'Sem faixas', 'Este item não tem músicas listadas.');
  } catch (e) {
    $('#cat-title').textContent = 'Não foi possível abrir';
    $('#cat-sub').textContent = e.message || 'Catálogo indisponível.';
    $('#cat-tracks').innerHTML = '';
  }
}

function fecharCatalogo(voltar = true) {
  if ($('#cat-sheet').classList.contains('hide')) return;
  $('#cat-sheet').classList.add('hide');
  document.body.style.overflow = '';
  catAtual = null;
  if (voltar && history.state && history.state.vybeCatalogo) history.back();
}

function linhaCatalogo(f, i) {
  const dados = `${encodeURIComponent(f.titulo)}|${encodeURIComponent(f.artista || '')}|${f.duracao || 0}`;
  const capa = f.capa ? `<img src="${esc(f.capa)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc');
  return `<div class="cat-track"><span class="cat-num">${i + 1}</span>
    <span class="cv cat-mini">${capa}</span>
    <span class="cat-txt"><b>${esc(f.titulo)}</b><small>${esc(f.artista || '')}</small></span>
    <span class="cat-dur">${f.duracao ? fmt(f.duracao) : ''}</span>
    <button type="button" class="cat-add" data-cattocar="${dados}" aria-label="Tocar ${esc(f.titulo)}">${ic('play','f')}</button>
  </div>`;
}

async function catalogoFila(modo) {
  if (!catAtual) return;
  const botoes = [$('#cat-play'), $('#cat-addall')], originais = botoes.map(b => b.innerHTML);
  botoes.forEach(b => { b.disabled = true; });
  (modo === 'tocar' ? botoes[0] : botoes[1]).innerHTML = 'Resolvendo as faixas…';
  try {
    const r = await api(modo === 'tocar' ? '/api/catalogo/tocar' : '/api/catalogo/enfileirar',
      {...catAtual, limite: 20});
    toast(modo === 'tocar' ? `${r.count} música(s) na fila` : `${r.adicionadas} de ${r.total} adicionada(s)`);
    if (modo === 'tocar') { catDestino = 'fila'; fecharCatalogo(); }
    refresh();
  } catch (e) {
    toast(e.message || 'Não foi possível carregar as faixas.', 'err');
  } finally {
    botoes.forEach((b, i) => { b.disabled = false; b.innerHTML = originais[i]; });
  }
}

// ---------- bandeja da fila (abre por cima do player) ----------
const FTRAY = '#ftray';


let filaOffline = new Set();

const ftrayLinha = (f, i) => `<div class="tray-row" data-ftidx="${i}" role="button" tabindex="0" aria-label="Tocar ${esc(f.titulo)} em seguida">
  <span class="tray-num">${i + 1}</span>${cover(f.id, 's')}
  <span class="tray-txt"><b>${esc(f.titulo)}${filaOffline.has(f.id) ? '<span class="tray-off">offline</span>' : ''}</b><small>${esc(f.artista || '')}</small></span>
  ${f.duracao ? `<span class="tray-dur">${fmt(f.duracao)}</span>` : ''}
  <button type="button" class="tray-x" data-ftrm="${i}" aria-label="Remover ${esc(f.titulo)} da fila">${ic('x')}</button>
</div>`;

let ftraySig = '';

function renderFilaTray(forcar = false) {
  if ($(FTRAY).classList.contains('hide')) { ftraySig = ''; return; }
  if (arrastoFila) return;
  const fila = (S && S.fila) || [];
  const falhas = (S && S.nao_tocadas) || [];
  filaOffline = new Set(((S && S.fila_baixada) || []).filter(x => x.baixada).map(x => x.id));
  const assinatura = JSON.stringify([fila, falhas, [...filaOffline]]);
  if (!forcar && assinatura === ftraySig) return;
  ftraySig = assinatura;
  pintarFalhas(falhas);
  $('#ftray-sub').textContent = fila.length
    ? `${fila.length} ${fila.length === 1 ? 'música' : 'músicas'} na fila`
    : 'Nada na fila';
  $('#ftray-shuffle').disabled = !fila.length;
  $('#ftray-list').innerHTML = fila.length ? fila.map(ftrayLinha).join('')
    : empty('list', 'Fila vazia', 'Busque uma música ou abra um álbum para começar.');
}

// Faixas que não tocaram (1.9.2): ficam à vista em vez de sumirem da fila.
function pintarFalhas(falhas) {
  const caixa = $('#ftray-falhas');
  if (!caixa) return;
  caixa.classList.toggle('hide', !falhas.length);
  if (!falhas.length) return;
  const motivo = falhas.every(f => f.motivo === falhas[0].motivo) ? falhas[0].motivo : 'erro';
  $('#ftray-falhas-txt').innerHTML = falhas.length === 1
    ? `<b>${esc(falhas[0].titulo)}</b> não tocou (${esc(motivo)})`
    : `<b>${falhas.length} músicas</b> não tocaram (${esc(motivo)})`;
}

async function retentarFalhas(id = '') {
  const r = await api('/api/fila/retentar', id ? {id} : {});
  if (!r || r.ok === false) { toast((r && r.erro) || 'Não foi possível tentar de novo'); return; }
  toast(r.voltaram ? `${r.voltaram} de volta na fila` : 'Essas músicas já estão na fila');
  await refresh();
}

async function descartarFalhas() {
  const r = await api('/api/fila/descartar', {});
  if (!r || r.ok === false) { toast((r && r.erro) || 'Não foi possível descartar'); return; }
  toast(r.descartadas ? `${r.descartadas} descartada${r.descartadas > 1 ? 's' : ''}` : 'Nada para descartar');
  await refresh();
}

function abrirFilaTray() {
  $(FTRAY).classList.remove('hide');
  renderFilaTray(true);
  if (!(history.state && history.state.vybeFila)) { try { history.pushState({vybeFila: true}, '', '#fila'); } catch {} }
}

function fecharFilaTray(voltar = true) {
  if ($(FTRAY).classList.contains('hide')) return;
  $(FTRAY).classList.add('hide');
  if (voltar && history.state && history.state.vybeFila) history.back();
}

// ---------- ajustes do player: soneca, velocidade e equalizador (1.9.1) ----------
const PSHEET = '#psheet';
let eqAtual = (() => { try { return localStorage.getItem('vybe_eq') || 'Desligado'; } catch { return 'Desligado'; } })();
let velAplicada = 0;

function fmtRestante(seg) {
  seg = Math.max(0, Math.round(seg));
  return `${Math.floor(seg / 60)}:${String(seg % 60).padStart(2, '0')}`;
}

function aplicarVelocidade(v) {
  v = Math.max(0.5, Math.min(2, Number(v) || 1));
  try { au.playbackRate = v; } catch {}
  if (PLAYER_NATIVO && velAplicada !== v && window.VybePlayer && window.VybePlayer.velocidade) {
    try { window.VybePlayer.velocidade(v); } catch {}
  }
  velAplicada = v;
}

function equalizadoresNativos() {
  try {
    if (!window.VybePlayer || !window.VybePlayer.equalizadores) return [];
    const lista = JSON.parse(window.VybePlayer.equalizadores() || '[]');
    return Array.isArray(lista) ? lista.filter(x => typeof x === 'string') : [];
  } catch { return []; }
}

function montarEqualizador() {
  const lista = equalizadoresNativos();
  const sec = $('#ps-eq-sec');
  if (!lista.length) { sec.classList.add('hide'); return; }
  sec.classList.remove('hide');
  $('#ps-eq').innerHTML = ['Desligado', ...lista]
    .map(n => `<button type="button" data-eq="${esc(n)}" class="${n === eqAtual ? 'on' : ''}">${esc(n)}</button>`)
    .join('');
  // A sessão de áudio muda quando o ExoPlayer é recriado: reaplica o preset escolhido.
  if (eqAtual !== 'Desligado') { try { window.VybePlayer?.equalizador?.(eqAtual); } catch {} }
}

function aplicarEqualizador(nome) {
  eqAtual = nome;
  try { localStorage.setItem('vybe_eq', nome); } catch {}
  try { window.VybePlayer?.equalizador?.(nome); } catch {}
  montarEqualizador();
  toast(nome === 'Desligado' ? 'Equalizador desligado' : `Equalizador: ${nome}`, 'ok');
}

function pintarPlayerSheet(s) {
  const son = (s && s.soneca) || {};
  const agora = Date.now() / 1000;
  $$('#ps-soneca button').forEach(b => {
    const v = Number(b.dataset.soneca);
    const ativo = v < 0 ? !!son.fim
      : v > 0 ? (son.ate > 0 && Math.abs((son.ate - agora) - v * 60) < 65)
      : (!son.fim && !(son.ate > 0));
    b.classList.toggle('on', ativo);
  });
  const info = $('#ps-soneca-info');
  if (son.fim) info.textContent = 'Pausa quando a faixa atual terminar.';
  else if (son.ate > 0) info.textContent = `Pausa em ${fmtRestante(son.ate - agora)}.`;
  else info.textContent = 'Desligada';
  const vel = Number((s && s.velocidade) || 1);
  $$('#ps-vel button').forEach(b => b.classList.toggle('on', Math.abs(Number(b.dataset.vel) - vel) < 0.01));
}

function abrirPlayerSheet() {
  $(PSHEET).classList.remove('hide');
  pintarPlayerSheet(S || {});
  montarEqualizador();
}

function fecharPlayerSheet() { $(PSHEET).classList.add('hide'); }

$('#vfp-more').addEventListener('click', abrirPlayerSheet);
$('#psheet-close').addEventListener('click', fecharPlayerSheet);
$('#psheet-back').addEventListener('click', fecharPlayerSheet);

$('#ps-soneca').addEventListener('click', async e => {
  const b = e.target.closest('[data-soneca]');
  if (!b) return;
  const minutos = Number(b.dataset.soneca);
  try {
    const r = await api('/api/soneca', {min: minutos});
    if (!r.ok) throw new Error(r.erro || 'Não foi possível programar a soneca.');
    S = {...(S || {}), soneca: {ate: r.ate, fim: r.fim}};
    pintarPlayerSheet(S);
    toast(minutos === 0 ? 'Soneca desligada'
      : minutos < 0 ? 'Pausa no fim da faixa' : `Soneca em ${minutos} min`, 'ok');
  } catch (err) { toast(err.message || 'Não foi possível programar a soneca.', 'warn'); }
});

$('#ps-vel').addEventListener('click', async e => {
  const b = e.target.closest('[data-vel]');
  if (!b) return;
  try {
    const r = await api('/api/velocidade', {v: Number(b.dataset.vel)});
    if (!r.ok) throw new Error(r.erro || 'Não foi possível mudar a velocidade.');
    aplicarVelocidade(r.velocidade);
    S = {...(S || {}), velocidade: r.velocidade};
    pintarPlayerSheet(S);
    toast(`Velocidade ${String(r.velocidade).replace('.', ',')}×`, 'ok');
  } catch (err) { toast(err.message || 'Não foi possível mudar a velocidade.', 'warn'); }
});

$('#ps-eq').addEventListener('click', e => {
  const b = e.target.closest('[data-eq]');
  if (b) aplicarEqualizador(b.dataset.eq);
});

// ---------- arrastar para reordenar a fila (1.9.1) ----------
let arrastoFila = null;
let arrastouAgora = false;

// Linha vizinha que está sob o dedo/cursor (a arrastada não entra na lista).
function linhaSobPonto(linhas, y) {
  return linhas.find(l => {
    const r = l.getBoundingClientRect();
    return y > r.top && y < r.bottom;
  }) || null;
}

$('#ftray-list').addEventListener('pointerdown', e => {
  if (e.button !== undefined && e.button !== 0) return;
  const linha = e.target.closest('.tray-row');
  if (!linha || e.target.closest('.tray-x')) return;
  arrastoFila = {linha, y: e.clientY, movido: false, id: e.pointerId};
  try { linha.setPointerCapture(e.pointerId); } catch {}
});

$('#ftray-list').addEventListener('pointermove', e => {
  if (!arrastoFila || e.pointerId !== arrastoFila.id) return;
  const dy = e.clientY - arrastoFila.y;
  if (!arrastoFila.movido && Math.abs(dy) < 8) return;
  if (!arrastoFila.movido) {
    arrastoFila.movido = true;
    arrastoFila.linha.classList.add('arrastando');
    $('#ftray-list').classList.add('reordenando');
  }
  arrastoFila.linha.style.transform = `translateY(${dy}px)`;
  const vizinhas = [...$('#ftray-list').querySelectorAll('.tray-row')]
    .filter(l => l !== arrastoFila.linha);
  const alvo = linhaSobPonto(vizinhas, e.clientY);
  if (alvo) {
    const depois = arrastoFila.linha.getBoundingClientRect().top > alvo.getBoundingClientRect().top;
    alvo.parentNode.insertBefore(arrastoFila.linha, depois ? alvo.nextSibling : alvo);
    arrastoFila.y = e.clientY;
    arrastoFila.linha.style.transform = '';
  }
});

function soltarArrastoFila() {
  if (!arrastoFila) return;
  const {linha, movido, id} = arrastoFila;
  arrastoFila = null;
  linha.style.transform = '';
  linha.classList.remove('arrastando');
  $('#ftray-list').classList.remove('reordenando');
  try { linha.releasePointerCapture(id); } catch {}
  if (!movido) return;
  arrastouAgora = true;
  setTimeout(() => { arrastouAgora = false; }, 400);
  const de = Number(linha.dataset.ftidx);
  const para = [...$('#ftray-list').querySelectorAll('.tray-row')].indexOf(linha);
  if (de === para || para < 0) return;
  api('/api/fila/mover', {de, para}).then(r => {
    if (!r.ok) throw new Error(r.erro || 'Não foi possível mover.');
    ftraySig = '';
    toast('Fila reordenada', 'ok');
    refresh();
  }).catch(err => {
    toast(err.message || 'Não foi possível mover.', 'warn');
    renderFilaTray(true);
  });
}

$('#ftray-list').addEventListener('pointerup', soltarArrastoFila);
$('#ftray-list').addEventListener('pointercancel', soltarArrastoFila);

const LIB_TITULOS = {todas: 'Músicas da coleção', historico: 'Recentes', favoritas: 'Favoritas',
  mais_tocadas: 'Mais tocadas', esquecidas: 'Esquecidas', nunca_tocadas: 'Nunca tocadas', baixadas: 'Baixadas'};

async function loadLibraryStats() {
  const total = $('#library-total-tracks');
  const favoritas = $('#library-stat-favorites');
  const reproducoes = $('#library-stat-plays');
  if (!total && !favoritas && !reproducoes) return;
  try {
    const stats = await api('/api/stats');
    if (!stats || stats.ok === false) throw new Error('Resumo indisponível');
    if (total) total.textContent = Number(stats.biblioteca || 0).toLocaleString('pt-BR');
    if (favoritas) favoritas.textContent = Number(stats.favoritas || 0).toLocaleString('pt-BR');
    if (reproducoes) reproducoes.textContent = Number(stats.tocadas || 0).toLocaleString('pt-BR');
  } catch {
    if (total) total.textContent = '—';
    if (favoritas) favoritas.textContent = '—';
    if (reproducoes) reproducoes.textContent = '—';
  }
}

async function loadLib() {
  const titulo = $('#library-tracks-title');
  if (titulo) titulo.textContent = LIB_TITULOS[filtro] || 'Músicas da coleção';
  if (!lib.length) $('#lib').innerHTML = skel(4);
  try { lib = await api('/api/biblioteca?filtro=' + filtro + '&q=' + encodeURIComponent($('#qlib').value)); } catch { return; }
  const L = $('#lib');
  L.className = filtro === 'todas' ? 'grid' : filtro === 'favoritas' ? 'lst fv' : 'lst';
  L.innerHTML = lib.length ? lib.map(cardLib).join('')
    : empty(filtro === 'favoritas' ? 'heart' : 'lib', 'Nada aqui ainda', filtro === 'favoritas' ? 'Toque no coração de uma música para guardá-la.' : 'As músicas aparecem aqui conforme forem tocadas.');
  marcar();
}

async function loadCache() {
  let k; try { k = await api('/api/cofre'); } catch { k = null; }
  if (k && k.ok) {
    $('#cofre-status').textContent = k.disponivel
      ? `Proteção dos áudios: ${k.protegidos} download(s) cifrado(s) com a chave deste aparelho` +
        (k.sem_protecao ? `, ${k.sem_protecao} em claro (serão protegidos na próxima abertura).` : '.')
      : 'Proteção dos áudios indisponível neste aparelho; os downloads ficam como antes.';
  } else {
    $('#cofre-status').textContent = '';
  }
  let c; try { c = await api('/api/cache'); } catch { return; }
  $('#cache_info').textContent = c.arquivos ? `Cache antigo: ${c.arquivos} arquivo(s), ${(c.bytes / 1048576).toFixed(1)} MB.` : 'Nenhum arquivo de música guardado no celular.';
  $('#bcache').disabled = !c.arquivos;
}

const OVN = ['max','escala','vel','espaco','margem','auto_ocultar'], OVB = ['capas','avatares','pedido','tempo'], OVS = ['cor1','cor2','posicao','estilo'];
function ovLer() {
  const c = {}; OVN.forEach(k => c[k] = +$('#o_' + k).value); OVB.forEach(k => c[k] = $('#o_' + k).checked); OVS.forEach(k => c[k] = $('#o_' + k).value); return c;
}
function ovSaidas() { ['max','escala','vel','espaco','margem'].forEach(k => $('#o_' + k + '_v').textContent = $('#o_' + k).value); }
function ovPreencher(c) {
  OVN.forEach(k => c[k] !== undefined && ($('#o_' + k).value = c[k])); OVB.forEach(k => c[k] !== undefined && ($('#o_' + k).checked = c[k]));
  OVS.forEach(k => c[k] !== undefined && ($('#o_' + k).value = c[k])); ovSaidas();
}
function ovPrever() { ovSaidas(); const w = $('#ovpv').contentWindow; if (w) w.postMessage({tipo: 'ovcfg', cfg: ovLer()}, '*'); }
$('#ovpv').addEventListener('load', ovPrever);
$('#tab-ov').addEventListener('input', ovPrever);

/* ----- overlay de músicas (lista transparente) ----- */
const OMP = {capa:72, espaco:14, tam_titulo:22, tam_info:15, raio:10, fonte:'sistema', sombra:true, cor_titulo:'#ffffff', cor_artista:'#cfd2dc', cor_pedido:'#25f4ee', cor_tempo:'#ffd166',
  posicao:'se', pos_x:3, pos_y:5, margem:32, m_capas:true, m_artistas:true, m_pedido:true, m_tempo:true, m_inicio:true, m_barra:true, m_eq:true, max:5, anim:true, vel:100, t_entrada:500, t_saida:350};
const OMN = ['capa','espaco','tam_titulo','tam_info','raio','pos_x','pos_y','margem','max','vel','t_entrada','t_saida'],
  OMB = ['sombra','m_capas','m_artistas','m_pedido','m_tempo','m_inicio','m_barra','m_eq','anim'],
  OMS = ['fonte','posicao','cor_titulo','cor_artista','cor_pedido','cor_tempo'];
let omDemo = false;
function omLer() {
  const c = {}; OMN.forEach(k => c[k] = +$('#om_' + k).value); OMB.forEach(k => c[k] = $('#om_' + k).checked); OMS.forEach(k => c[k] = $('#om_' + k).value); return c;
}
function omSaidas() {
  OMN.forEach(k => { const o = $('#om_' + k + '_v'); if (o) o.textContent = $('#om_' + k).value; });
  $('#om_pers').classList.toggle('hide', $('#om_posicao').value !== 'pers');
}
function omPreencher(c) {
  c = {...OMP, ...c};
  OMN.forEach(k => $('#om_' + k).value = c[k]); OMB.forEach(k => $('#om_' + k).checked = !!c[k]); OMS.forEach(k => $('#om_' + k).value = c[k]); omSaidas();
}
function omPrever() {
  omSaidas();
  const w = $('#ompv').contentWindow; if (!w) return;
  const semMusica = !(typeof S !== 'undefined' && S && S.atual && S.atual.id);
  w.postMessage({tipo: 'ovm', cfg: omLer(), demo: omDemo || semMusica}, '*');
}
function omEscala() {
  const caixa = $('#ompvbox'), quadro = $('#ompv');
  if (!caixa || !quadro) return;
  const [rw, rh] = ($('#om_res').value || '1920x1080').split('x').map(Number);
  const largura = caixa.clientWidth || 0;
  if (!largura) return;
  const k = largura / rw;
  caixa.style.height = Math.round(rh * k) + 'px';
  Object.assign(quadro.style, {width: rw + 'px', height: rh + 'px', transform: 'scale(' + k + ')'});
}
$('#ompv').addEventListener('load', () => { omEscala(); omPrever(); });
$('#om_card').addEventListener('input', omPrever);
$('#om_card').addEventListener('change', omPrever);
$('#om_res').addEventListener('change', omEscala);
if (window.ResizeObserver) new ResizeObserver(omEscala).observe($('#ompvbox'));
addEventListener('message', e => { if (e.data && e.data.tipo === 'ovm-pronto') omPrever(); });

async function copiar(t, mensagem = 'Link copiado') {
  try { await navigator.clipboard.writeText(t); }
  catch { const a = document.createElement('textarea'); a.value = t; document.body.appendChild(a); a.select(); document.execCommand('copy'); a.remove(); }
  toast(mensagem);
}

// ---------- Convites de acesso (conta administradora) ----------
// Os códigos moram na tabela `convites` do Supabase: quem gera é este aplicativo,
// autenticado como admin, e cada um vale um único cadastro.
function ponteConvites() {
  return (window.TikMusicAuth && typeof TikMusicAuth.listarConvites === 'function') ? window.TikMusicAuth : null;
}

function conviteData(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleDateString('pt-BR') + ' ' + d.toLocaleTimeString('pt-BR', {hour:'2-digit', minute:'2-digit'});
}

const REMOTO_RECEBER = 'vybe_receber_remoto';
let remotoTimer = 0;

async function enviarRemoto(comando, volume) {
  try {
    const corpo = volume === undefined ? {comando} : {comando, volume};
    await api('/api/remoto', corpo);
    const nomes = {play:'Tocar', pause:'Pausar', anterior:'Anterior', pular:'Pular', volume:'Volume'};
    toast((nomes[comando] || comando) + ' enviado para o outro aparelho');
  } catch (e) {
    toast(e.message || 'Não foi possível enviar o comando.', 'err');
  }
}


async function consultarRemoto() {
  if (document.hidden) return;
  try {
    const r = await api('/api/remoto', null, 'GET', {silencioso:true});
    if (r && r.comando) {
      $('#remoto-status').textContent = 'Último comando recebido: ' + r.comando;
      refresh();
    }
  } catch { /* sem rede: tenta de novo no próximo ciclo */ }
}


function ligarRecebimentoRemoto(ligado) {
  clearInterval(remotoTimer);
  remotoTimer = 0;
  localStorage.setItem(REMOTO_RECEBER, ligado ? '1' : '0');
  const caixa = $('#remoto-receber');
  if (caixa) caixa.checked = ligado;
  $('#remoto-status').textContent = ligado
    ? 'Ligado: este aparelho consulta comandos a cada 5 segundos.'
    : 'Desligado. Nada é consultado enquanto a opção estiver desmarcada.';
  if (ligado) {
    consultarRemoto();
    remotoTimer = setInterval(consultarRemoto, 5000);
  }
}


function restaurarRecebimentoRemoto() {
  const ligado = localStorage.getItem(REMOTO_RECEBER) === '1';
  if (ligado) ligarRecebimentoRemoto(true);
}


let conexaoTimer = 0;

function mostrarConexao(online, texto) {
  const aviso = $('#conexao-aviso');
  if (!aviso) return;
  if (online) { aviso.classList.add('hide'); aviso.textContent = ''; return; }
  aviso.textContent = texto || 'Sem conexão: você continua ouvindo o que já está no aparelho.';
  aviso.classList.remove('hide');
}

async function atualizarOffline() {
  const resumo = $('#offline-resumo'), detalhe = $('#offline-detalhe');
  if (!resumo) return;
  let r;
  try { r = await api('/api/offline/status', null, 'GET', {silencioso:true}); }
  catch { r = {ok:false, erro:'Não foi possível verificar as pendências.'}; }
  if (!r || !r.ok) { resumo.textContent = (r && r.erro) || 'Falha ao verificar as pendências.'; return; }
  const p = r.pendentes || {};
  const partes = [];
  if (p.favoritos) partes.push(p.favoritos + ' favorito(s)');
  if (p.playlists) partes.push(p.playlists + ' playlist(s) apagada(s)');
  if (p.faixas_playlist) partes.push(p.faixas_playlist + ' faixa(s) removida(s) de playlist');
  resumo.textContent = r.total_pendente
    ? 'Pendente de enviar: ' + partes.join(', ') + '.'
    : 'Tudo sincronizado.';
  detalhe.textContent = (r.conta ? 'Conta conectada.' : 'Sem conta conectada: nada é enviado para a nuvem.') +
    ' ' + r.baixadas + ' música(s) no aparelho.' + (r.modo_offline ? ' Modo offline ligado.' : '');
  const botao = $('#offline-sincronizar');
  if (botao) botao.disabled = !r.conta;
}

async function sincronizarAgora() {
  const botao = $('#offline-sincronizar');
  if (botao) botao.classList.add('busy');
  try {
    const r = await api('/api/supabase/sync', {});
    if (!r || !r.ok) throw new Error((r && r.erro) || 'Não foi possível sincronizar.');
    toast('Coleção sincronizada');
    mostrarConexao(true);
  } catch (e) {
    toast(e.message || 'Sem conexão: as mudanças ficam guardadas para depois.', 'warn');
  } finally {
    if (botao) botao.classList.remove('busy');
    atualizarOffline();
  }
}

function vigiarConexao() {
  window.addEventListener('offline', () => mostrarConexao(false));
  window.addEventListener('online', () => {
    mostrarConexao(true);
    atualizarOffline();
    clearTimeout(conexaoTimer);
    conexaoTimer = setTimeout(() => { sincronizarAgora(); }, 1500);
  });
  mostrarConexao(navigator.onLine !== false);
}

function atualizarBlocoAdmin() {
  const bloco = $('#sis-admin'), card = $('#convites-card');
  if (bloco && card) bloco.style.display = card.style.display === 'none' ? 'none' : '';
}


// ---------------- tags de perfil (administração) ----------------
let tagsCatalogo = [];
let tagsEditando = '';
let tagApagarArmada = '', tagApagarTimer = 0;

function pillTag(t) {
  const cor = t && t.cor ? ' style="--tg-cor:' + esc(t.cor) + '"' : '';
  return '<span class="tg ' + esc((t && t.classe) || '') + '"' + cor + '>' +
    ic((t && t.simbolo) || 'tag') + esc((t && t.rotulo) || '') + '</span>';
}

function mostrarBlocoTags(admin) {
  const bloco = $('#sis-tags');
  if (bloco) bloco.style.display = admin ? '' : 'none';
}

async function carregarTagsAdmin() {
  if (!$('#tags-card')) return;
  let r;
  try { r = await api('/api/admin/tags', undefined, 'GET', {silencioso:true}); }
  catch { r = {ok:false, erro:'Não foi possível consultar as tags.'}; }
  if (!r || !r.ok) { mostrarBlocoTags(false); return; }
  mostrarBlocoTags(true);
  tagsCatalogo = Array.isArray(r.catalogo) ? r.catalogo : [];
  renderTagsAdmin();
}

function renderTagsAdmin() {
  const lista = $('#tags-lista');
  if (!lista) return;
  if (!tagsCatalogo.length) {
    lista.innerHTML = '<p class="gd">Nenhuma tag no catálogo. Crie a primeira em “Nova tag”.</p>';
    return;
  }
  lista.innerHTML = tagsCatalogo.map(t => {
    const quantos = Number(t.usuarios || 0);
    const resumo = [t.codigo, quantos + (quantos === 1 ? ' pessoa' : ' pessoas')]
      .concat(t.concedivel === false ? ['não concedível'] : []).join(' · ');
    return '<div class="tag-item">' + pillTag(t) +
      '<div class="tag-item-info"><small class="gd">' + esc(resumo) + '</small>' +
      (t.descricao ? '<small class="gd">' + esc(t.descricao) + '</small>' : '') + '</div>' +
      '<button class="ib" data-tag-edit="' + esc(t.codigo) + '" aria-label="Editar ' + esc(t.rotulo) + '">' + ic('edit') + '</button>' +
      '<button class="ib" data-tag-del="' + esc(t.codigo) + '" aria-label="Apagar ' + esc(t.rotulo) + '">' + ic('trash') + '</button>' +
      '</div>';
  }).join('');
}

function abrirFormTag(codigo) {
  const form = $('#tags-form');
  if (!form) return;
  const tag = codigo ? tagsCatalogo.find(t => t.codigo === codigo) : null;
  tagsEditando = tag ? tag.codigo : '';
  $('#tags-form-titulo').textContent = tag ? 'Editar ' + tag.rotulo : 'Nova tag';
  $('#tag-codigo').value = tag ? tag.codigo : '';
  $('#tag-codigo').disabled = !!tag;
  $('#tag-rotulo').value = tag ? tag.rotulo : '';
  $('#tag-desc').value = tag ? (tag.descricao || '') : '';
  $('#tag-ordem').value = String(tag ? tag.ordem : (tagsCatalogo.length ? Math.max(...tagsCatalogo.map(t => Number(t.ordem || 0))) + 1 : 1));
  $('#tag-concedivel').checked = tag ? tag.concedivel !== false : true;
  $('#tag-msg').textContent = '';
  form.hidden = false;
  $('#tag-rotulo').focus();
}

function fecharFormTag() {
  const form = $('#tags-form');
  if (form) form.hidden = true;
  tagsEditando = '';
}

async function salvarTagUI() {
  const codigo = tagsEditando || ($('#tag-codigo').value || '').trim().toLowerCase();
  if (!codigo) { $('#tag-msg').textContent = 'Informe o código da tag.'; return; }
  const dados = {
    rotulo: ($('#tag-rotulo').value || '').trim(),
    descricao: ($('#tag-desc').value || '').trim(),
    ordem: Number($('#tag-ordem').value || 0),
    concedivel: !!$('#tag-concedivel').checked,
  };
  const botao = $('#tag-salvar');
  botao.classList.add('busy');
  try {
    const r = await api('/api/admin/tags/' + encodeURIComponent(codigo), dados, 'PUT');
    if (!r || !r.ok) throw new Error((r && r.erro) || 'Não foi possível salvar a tag.');
    toast('Tag ' + (r.tag && r.tag.rotulo ? r.tag.rotulo : codigo) + ' salva');
    fecharFormTag();
    await carregarTagsAdmin();
  } catch (e) {
    $('#tag-msg').textContent = e.message;
  } finally { botao.classList.remove('busy'); }
}

async function apagarTagUI(codigo, botao) {
  if (tagApagarArmada !== codigo) {
    tagApagarArmada = codigo;
    clearTimeout(tagApagarTimer);
    tagApagarTimer = setTimeout(() => { tagApagarArmada = ''; if (botao) botao.classList.remove('perigo'); }, 4000);
    if (botao) botao.classList.add('perigo');
    $('#tag-msg').textContent = 'Toque de novo para apagar a tag ' + codigo + '.';
    return;
  }
  tagApagarArmada = '';
  clearTimeout(tagApagarTimer);
  try {
    const r = await api('/api/admin/tags/' + encodeURIComponent(codigo), undefined, 'DELETE');
    if (!r || !r.ok) throw new Error((r && r.erro) || 'Não foi possível apagar a tag.');
    $('#tag-msg').textContent = '';
    toast('Tag ' + codigo + ' apagada');
    if (tagsEditando === codigo) fecharFormTag();
    await carregarTagsAdmin();
  } catch (e) {
    $('#tag-msg').textContent = e.message;
    if (botao) botao.classList.remove('perigo');
  }
}

function renderPessoasTags(pessoas) {
  const alvo = $('#tags-pessoas');
  if (!alvo) return;
  if (!pessoas.length) { alvo.innerHTML = '<p class="gd">Ninguém encontrado com esse @.</p>'; return; }
  const concediveis = tagsCatalogo.filter(t => t.concedivel !== false);
  alvo.innerHTML = pessoas.map(p => {
    const tem = new Set((p.tags || []).map(t => t.codigo));
    const botoes = concediveis.length
      ? concediveis.map(t => {
          const ativo = tem.has(t.codigo);
          return '<button class="tag-toggle' + (ativo ? ' on' : '') + '" data-tag-toggle="' + esc(t.codigo) +
            '" data-handle="' + esc(p.handle) + '" aria-pressed="' + (ativo ? 'true' : 'false') + '">' +
            ic(t.simbolo || 'tag') + esc(t.rotulo) + '</button>';
        }).join('')
      : '<span class="gd">Nenhuma tag concedível no catálogo.</span>';
    return '<div class="tag-pessoa"><div class="tag-pessoa-id"><b>@' + esc(p.handle) + '</b>' +
      '<small class="gd">' + esc(p.nome || '') + '</small></div>' +
      '<div class="tag-pessoa-tags">' + botoes + '</div></div>';
  }).join('');
}

async function buscarPessoasTags() {
  const alvo = $('#tags-pessoas');
  const termo = (($('#tags-busca') && $('#tags-busca').value) || '').trim();
  if (!alvo) return;
  alvo.innerHTML = '<p class="gd">Buscando…</p>';
  let r;
  try { r = await api('/api/admin/tags/usuarios?busca=' + encodeURIComponent(termo), undefined, 'GET', {silencioso:true}); }
  catch (e) { alvo.innerHTML = ''; $('#tag-msg').textContent = e.message; return; }
  if (!r || !r.ok) {
    alvo.innerHTML = '';
    $('#tag-msg').textContent = (r && r.erro) || 'Não foi possível buscar as pessoas.';
    return;
  }
  renderPessoasTags(Array.isArray(r.pessoas) ? r.pessoas : []);
}

async function alternarTag(handle, codigo, ativo) {
  try {
    const r = ativo
      ? await api('/api/admin/tags', {handle, tag: codigo}, 'POST')
      : await api('/api/admin/tags/' + encodeURIComponent(codigo) + '/' + encodeURIComponent(handle), undefined, 'DELETE');
    if (!r || !r.ok) throw new Error((r && r.erro) || 'Não foi possível alterar a tag.');
    toast((ativo ? 'Tag concedida a @' : 'Tag retirada de @') + handle);
    await carregarTagsAdmin();
    await buscarPessoasTags();
  } catch (e) {
    $('#tag-msg').textContent = e.message;
  }
}

let tagsLigadas = false;
function ligarTagsAdmin() {
  if (tagsLigadas) return;
  tagsLigadas = true;
  const lista = $('#tags-lista');
  if (lista) {
    lista.addEventListener('click', ev => {
      const editar = ev.target.closest('[data-tag-edit]');
      if (editar) { abrirFormTag(editar.dataset.tagEdit); return; }
      const apagar = ev.target.closest('[data-tag-del]');
      if (apagar) apagarTagUI(apagar.dataset.tagDel, apagar);
    });
  }
  const pessoas = $('#tags-pessoas');
  if (pessoas) {
    pessoas.addEventListener('click', ev => {
      const botao = ev.target.closest('[data-tag-toggle]');
      if (!botao) return;
      const ativo = botao.getAttribute('aria-pressed') !== 'true';
      botao.setAttribute('aria-pressed', ativo ? 'true' : 'false');
      alternarTag(botao.dataset.handle, botao.dataset.tagToggle, ativo);
    });
  }
  const nova = $('#tags-nova');
  if (nova) nova.addEventListener('click', () => abrirFormTag(''));
  const atualizar = $('#tags-atualizar');
  if (atualizar) atualizar.addEventListener('click', () => carregarTagsAdmin());
  const cancelar = $('#tag-cancelar');
  if (cancelar) cancelar.addEventListener('click', fecharFormTag);
  const salvar = $('#tag-salvar');
  if (salvar) salvar.addEventListener('click', salvarTagUI);
  const buscar = $('#tags-buscar');
  if (buscar) buscar.addEventListener('click', buscarPessoasTags);
  const campo = $('#tags-busca');
  if (campo) campo.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); buscarPessoasTags(); } });
}

async function carregarConvites() {
  const card = $('#convites-card');
  const ponte = ponteConvites();
  let admin = false;
  try { admin = !!(ponte && TikMusicAuth.souAdmin()); } catch { admin = false; }
  if (!admin) { card.style.display = 'none'; atualizarBlocoAdmin(); return; }
  card.style.display = '';
  atualizarBlocoAdmin();
  let r;
  try { r = JSON.parse(TikMusicAuth.listarConvites()); }
  catch { r = {ok:false, erro:'Não foi possível consultar os convites.'}; }
  if (!r.ok) { $('#conv-lista').innerHTML = ''; $('#conv-msg').textContent = r.erro || 'Falha ao carregar convites.'; return; }
  const lista = Array.isArray(r.convites) ? r.convites : [];
  const usados = lista.filter(c => !!c.usado_em).length;
  marcarLimparUsados(usados);
  $('#conv-msg').textContent = lista.length ? '' : 'Nenhum convite ainda. Gere o primeiro para liberar o acesso de alguém.';
  $('#conv-lista').innerHTML = lista.map(c => {
    const usado = !!c.usado_em;
    const expira = c.expira_em ? conviteData(c.expira_em) : '';
    const expirado = !usado && c.expira_em && new Date(c.expira_em) < new Date();
    const estado = usado ? 'usado em ' + conviteData(c.usado_em) : expirado ? 'expirado' : (expira ? 'livre até ' + expira : 'livre');
    return '<div class="conv-item' + (usado ? ' usado' : '') + '"><span class="conv-code">' + esc(c.codigo) + '</span>' +
      '<span class="conv-est">' + esc(estado) + '</span>' +
      (usado || expirado ? '' : '<button class="ib" data-conv-copy="' + esc(c.codigo) + '" aria-label="Copiar convite">' + ic('copy') + '</button>') +
      '<button class="ib" data-conv-del="' + esc(c.codigo) + '" aria-label="Apagar convite">' + ic('trash') + '</button>' +
      '</div>';
  }).join('');
}

let convLimparArmado = false, convLimparTimer = 0;
function marcarLimparUsados(quantidade) {
  const b = $('#bconv-limpar');
  if (!b) return;
  convLimparArmado = false;
  clearTimeout(convLimparTimer);
  b.dataset.qtd = String(quantidade || 0);
  b.disabled = !quantidade;
  b.innerHTML = ic('trash') + 'Apagar usados' + (quantidade ? ' (' + quantidade + ')' : '');
}

async function gerarConvitesUI(quantidade) {
  const ponte = ponteConvites();
  if (!ponte) { toast('Convites disponíveis apenas no aplicativo Android.', 'warn'); return; }
  const dias = Number($('#conv-validade').value || 0);
  const botoes = ['#bconv-gerar', '#bconv-5'].map(s => $(s));
  botoes.forEach(b => b.classList.add('busy'));
  try {
    const r = JSON.parse(TikMusicAuth.gerarConvites(quantidade, dias));
    if (!r.ok) throw new Error(r.erro || 'Não foi possível gerar o convite.');
    const lista = Array.isArray(r.convites) ? r.convites : [];
    if (lista.length === 1) {
      await copiar(lista[0].codigo, 'Convite ' + lista[0].codigo + ' copiado');
    } else {
      toast(lista.length + ' convites gerados');
      if (lista.length) await copiar(lista.map(c => c.codigo).join('\n'), lista.length + ' convites copiados');
    }
    await carregarConvites();
  } catch (e) {
    $('#conv-msg').textContent = e.message || 'Falha ao gerar convite.';
  } finally {
    botoes.forEach(b => b.classList.remove('busy'));
  }
}

$('#bconv-gerar').addEventListener('click', () => gerarConvitesUI(1));
$('#bconv-5').addEventListener('click', () => gerarConvitesUI(5));
$('#bconv-atualizar').addEventListener('click', () => carregarConvites());

// Player expandido: controles acionam os mesmos endpoints da reprodução principal.
const vfp = $('#vybe-fullplayer');
function abrirPlayer(){vfp.classList.remove('hide');document.body.style.overflow='hidden';}
function fecharPlayer(){vfp.classList.add('hide');document.body.style.overflow='';}
$('#vybe-mini-player').addEventListener('click',e=>{if(!e.target.closest('button')) abrirPlayer();});
$('#vybe-mini-player').addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' ')abrirPlayer();});
$('#vfp-close').addEventListener('click',fecharPlayer);
$('#vmp-play').addEventListener('click',e=>{e.stopPropagation();api('/api/pausa',{});});
$('#vfp-play').addEventListener('click',()=>api('/api/pausa',{}));
$('#pl_rename_form').addEventListener('submit', e => { e.preventDefault(); salvarRenomearPlaylist().catch(err => toast(err.message || 'Não foi possível renomear.', 'err')); });
$('#pl_rename_cancel').addEventListener('click', () => { $('#pl_rename_form').classList.add('hide'); $('#pl_rename_nome').value = ''; });
$('#track_edit_form').addEventListener('submit', e => { e.preventDefault(); salvarEdicaoFaixa().catch(err => toast(err.message || 'Não foi possível salvar.', 'err')); });
$('#track_edit_cancel').addEventListener('click', () => { $('#track_edit_form').classList.add('hide'); faixaEmEdicao = null; });
$('#dados-baixar').addEventListener('click', () => baixarMeusDados());
$('#dados-excluir').addEventListener('click', () => pedirExclusaoConta());
$('#dados-confirmar').addEventListener('click', () => confirmarExclusaoConta());
$('#dados-cancelar').addEventListener('click', () => { $('#dados-exclusao').classList.add('hide'); $('#dados-codigo').value = ''; $('#dados-status').textContent = ''; });
$('#remoto-play').addEventListener('click', () => enviarRemoto('play'));
$('#remoto-pause').addEventListener('click', () => enviarRemoto('pause'));
$('#remoto-anterior').addEventListener('click', () => enviarRemoto('anterior'));
$('#remoto-pular').addEventListener('click', () => enviarRemoto('pular'));
$('#remoto-receber').addEventListener('change', e => ligarRecebimentoRemoto(e.target.checked));
restaurarRecebimentoRemoto();
vigiarConexao();
$('#offline-sincronizar').addEventListener('click', () => sincronizarAgora());
$('#offline-recarregar').addEventListener('click', () => atualizarOffline());
$('#pl_spotify_form').addEventListener('submit', e => { e.preventDefault(); importarPlaylistSpotify(); });
$('#pl_spotify_cancel').addEventListener('click', () => { $('#pl_spotify_form').classList.add('hide'); $('#pl_spotify_link').value = ''; });
$('#vfp-prev').addEventListener('click',()=>api('/api/anterior',{}));
$('#vfp-next').addEventListener('click',()=>api('/api/pular',{}));
$('#vfp-shuffle').addEventListener('click', async () => {
  const on = !(S && S.shuffle);
  try { await api('/api/modos', {shuffle: on}); } catch (e) { toast('Não foi possível mudar o aleatório', 'warn'); return; }
  toast(on ? 'Aleatório ativado' : 'Aleatório desativado');
  await sincronizar().catch(() => {});
});
$('#vfp-repeat').addEventListener('click', async () => {
  const modo = S && S.repeat_track ? 'off' : S && S.repeat_playlist ? 'one' : 'all';
  try { await api('/api/modos', {repeat_track: modo === 'one', repeat_playlist: modo === 'all'}); }
  catch (e) { toast('Não foi possível mudar a repetição', 'warn'); return; }
  toast(modo === 'off' ? 'Repetição desativada' : modo === 'all' ? 'Repetindo a fila' : 'Repetindo esta música');
  await sincronizar().catch(() => {});
});
$('#vfp-queue').addEventListener('click',()=>abrirFilaTray());
// Busca direta na faixa: usa a duração real do áudio quando disponível.
const seekTrack = $('#vfp-seek');
function seekFromClientX(clientX){const duration = Number.isFinite(au.duration) && au.duration > 0 ? au.duration : 0;if(!duration)return;const r=seekTrack.getBoundingClientRect();const ratio=Math.max(0,Math.min(1,(clientX-r.left)/r.width));au.currentTime=ratio*duration;progresso();}
seekTrack.addEventListener('click',e=>seekFromClientX(e.clientX));
seekTrack.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const d=Number.isFinite(au.duration)?au.duration:0;if(!d)return;const step=Math.max(5,d/100);if(e.key==='Home')au.currentTime=0;else if(e.key==='End')au.currentTime=d;else au.currentTime=Math.max(0,Math.min(d,au.currentTime+(e.key==='ArrowRight'?step:-step)));progresso();});

$('#vmp-queue').addEventListener('click',e=>{e.stopPropagation();abrirFilaTray();});
$('#vfp-download').addEventListener('click',()=>{const b=$('#bdl');if(!b.disabled) baixarManual(b,b.dataset.dl);});
$('#vfp-fav').addEventListener('click',async()=>{if(!S?.atual?.id)return;const id=S.atual.id;const on=!favs.has(id);on?favs.add(id):favs.delete(id);$$('[data-favid]').forEach(x=>x.dataset.favid===id&&x.classList.toggle('on',on));await api('/api/fav',{id});$('#vfp-fav').textContent=on?'♥':'♡';toast(on?'Adicionada às favoritas':'Removida das favoritas');});
$('#vybe-fullplayer').addEventListener('click',e=>{if(e.target===vfp)fecharPlayer();});

// Letras sincronizadas: consulta LRCLIB quando há correspondência disponível.
// A API é externa; sem rede ou correspondência, a interface informa claramente o estado.
let letrasFaixaKey = '', letrasLinhas = [], letrasRequest = 0;
function renderEstadoLetras(msg) { const el = $('#vfp-lyrics-content'); if (el) el.innerHTML = `<p class="vfp-lyrics-state">${esc(msg)}</p>`; }
function parseLetrasSincronizadas(texto) {
  return String(texto || '').split(/\r?\n/).map(l => {
    const m = l.match(/^\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\](.*)$/);
    if (!m) return null;
    const frac = m[3] ? Number('0.' + m[3]) : 0;
    return {t:Number(m[1])*60+Number(m[2])+frac,text:m[4].trim()};
  }).filter(x => x && x.text);
}
async function buscarLetrasFaixa(faixa, force=false) {
  const key = faixa ? `${faixa.id}|${faixa.titulo}|${faixa.artista}` : '';
  if (!key) { letrasFaixaKey=''; letrasLinhas=[]; renderEstadoLetras('Toque uma música para procurar a letra.'); return; }
  if (!force && key === letrasFaixaKey) return;
  letrasFaixaKey=key; letrasLinhas=[]; const req=++letrasRequest;
  renderEstadoLetras('Procurando letras sincronizadas…');
  try {
    const q=new URLSearchParams({track_name:faixa.titulo||'',artist_name:faixa.artista||'',duration:String(Math.round(Number(faixa.duracao)||0))});
    const resp=await fetch('https://lrclib.net/api/get?'+q.toString(),{headers:{Accept:'application/json'}});
    if (!resp.ok) throw new Error('not-found');
    const data=await resp.json(); if(req!==letrasRequest || key!==letrasFaixaKey) return;
    letrasLinhas=parseLetrasSincronizadas(data.syncedLyrics);
    if (!letrasLinhas.length && data.plainLyrics) letrasLinhas=String(data.plainLyrics).split(/\r?\n/).filter(Boolean).map((text,i)=>({t:i*5,text}));
    if (!letrasLinhas.length) { renderEstadoLetras('Não encontramos letras para esta música.'); return; }
    $('#vfp-lyrics-content').innerHTML=letrasLinhas.map((l,i)=>`<div class="vfp-lyric-line" data-lyric-index="${i}">${esc(l.text)}</div>`).join('');
    atualizarLinhaLetra();
  } catch { if(req===letrasRequest) renderEstadoLetras('Não foi possível carregar as letras. Verifique a conexão e tente novamente.'); }
}
function atualizarLinhaLetra() {
  if (!letrasLinhas.length) return;
  const t=Number(au.currentTime)||0; let idx=0;
  for(let i=0;i<letrasLinhas.length;i++){if(letrasLinhas[i].t<=t)idx=i;else break;}
  const el=$(`#vfp-lyrics-content [data-lyric-index="${idx}"]`); if(!el)return;
  $$('#vfp-lyrics-content .vfp-lyric-line.active').forEach(x=>x.classList.remove('active'));
  el.classList.add('active');
  if($('#vybe-fullplayer').classList.contains('lyrics-open')) el.scrollIntoView({block:'nearest',behavior:'smooth'});
}
$('#vfp-lyrics-toggle').addEventListener('click',()=>{
  const on=!vfp.classList.contains('lyrics-open'); vfp.classList.toggle('lyrics-open',on); $('#vfp-lyrics').classList.toggle('hide',!on);
  $('#vfp-lyrics-toggle').setAttribute('aria-pressed',String(on)); if(on) atualizarLinhaLetra();
});
$('#vfp-lyrics-retry').addEventListener('click',()=>buscarLetrasFaixa(S?.atual,true));
au.addEventListener('timeupdate',atualizarLinhaLetra);

// Gestos no palco da capa: deslizar horizontal troca faixa; deslizar para baixo minimiza.
let gestoPlayer=null;
$('#vfp-cover').addEventListener('pointerdown',e=>{if(e.pointerType==='mouse' && e.button!==0)return;gestoPlayer={x:e.clientX,y:e.clientY,id:e.pointerId};try{e.currentTarget.setPointerCapture(e.pointerId);}catch{}});
$('#vfp-cover').addEventListener('pointerup',e=>{
  if(!gestoPlayer || gestoPlayer.id!==e.pointerId)return;
  const dx=e.clientX-gestoPlayer.x,dy=e.clientY-gestoPlayer.y;gestoPlayer=null;
  if(Math.max(Math.abs(dx),Math.abs(dy))<58)return;
  if(Math.abs(dx)>Math.abs(dy)){if(dx<0)api('/api/pular',{});else api('/api/anterior',{});}
  else if(dy>0)fecharPlayer();
});
$('#vfp-cover').addEventListener('pointercancel',()=>gestoPlayer=null);

// Navegação centralizada: uma única regra para abas, histórico e retorno do Android.
let currentTab = 'fila';
const TAB_IDS = ['fila','search','social','perfil','perfiledit','plsocial','mais','chat','bib','pl','imp','ov','downloads','cfg','sis','arq'];
const PRIMARY_TAB = tab => ['chat','ov','imp','cfg','arq'].includes(tab) ? 'mais'
  : tab === 'pl' ? 'bib' : ['perfil','perfiledit','plsocial'].includes(tab) ? 'social' : tab;
function navigateTab(tab, {history=true, scroll=true} = {}) {
  if (!TAB_IDS.includes(tab)) tab = 'fila';
  if (!liveMode && (tab === 'chat' || tab === 'ov')) tab = 'fila';
  // Sair da aba (ou voltar para ela) encerra o modo de adicionar; senão a biblioteca
  // continuaria em "escolhendo músicas" sem o cabeçalho do modo à vista.
  resetPlaylistAddMode();
  currentTab = tab;
  $$('.tabs [data-tab]').forEach(x => {
    const ativo = x.dataset.tab === PRIMARY_TAB(tab);
    x.classList.toggle('on', ativo);
    if (ativo) x.setAttribute('aria-current', 'page'); else x.removeAttribute('aria-current');
  });
  TAB_IDS.forEach(t => $('#tab-' + t)?.classList.toggle('hide', t !== tab));
  if (history) {
    try { window.history.pushState({vybeTab:tab}, '', '#'+tab); } catch {}
  }
  if (tab === 'chat' && !$('#fchat').getAttribute('src')) $('#fchat').src = '/chat?embed=1';
  if (tab !== 'pl') { fecharMenuPlaylist(); $('#pl_rename_form')?.classList.add('hide'); $('#pl_spotify_form')?.classList.add('hide'); }
  if (tab === 'pl') {
    if (activePlaylistId) loadPlaylistTracks(activePlaylistId);
    else { navigateTab('bib', {history:false, scroll:false}); return; }
  }
  if (tab === 'bib') {
    $('#library-tracks-card').style.display='none'; $('#library-playlists-card').style.display='block';
    $$('.library-seg button, .smart-chips button').forEach(x=>{
      const ativo = x.dataset.libraryView === 'playlists';
      x.classList.toggle('on', ativo);
      if (x.matches('.library-seg button[role="tab"]')) x.setAttribute('aria-selected', String(ativo));
    });
    loadLibraryStats(); loadLib(); loadPlaylists();
  }
  if (tab === 'downloads') { loadDownloads(); loadEspaco(); atualizarModoOfflineUI(); verificarSpotDL(); }
  if (tab === 'fila') { loadHomeShelves(); loadRecommendations(); loadDescobertas(); }
  if (tab === 'ov') {
    if (!$('#ompv').getAttribute('src')) $('#ompv').src = '/overlay/' + OVTOKEN + '/musicas?preview=1';
    requestAnimationFrame(omEscala); setTimeout(omEscala, 60);
    if (!$('#ovpv').getAttribute('src')) $('#ovpv').src = '/overlay/' + OVTOKEN + '/unificado?preview=1&fundo=1';
  }
  if (tab === 'social' && typeof socAbrirSocial === 'function') socAbrirSocial();
  if (tab === 'cfg') { loadCache(); carregarConvites(); }
  if (tab === 'arq') { loadCache(); loadEspaco(); loadBackups(); loadEscuta(); loadStatsResumo(); }
  if (tab === 'sis') { carregarConvites(); carregarAtualizacoes(false); atualizarOffline(); }
  if (scroll) scrollTo({top:0, behavior:'smooth'});
}
window.addEventListener('popstate', e => {
  if (!$('#ftray').classList.contains('hide')) { fecharFilaTray(false); return; }
  if (!$('#cat-sheet').classList.contains('hide')) {
    fecharCatalogo(false);
    if (catDestino) { const destino = catDestino; catDestino = null; navigateTab(destino); }
    return;
  }
  const tab = e.state?.vybeTab || location.hash.slice(1) || 'fila';
  navigateTab(tab, {history:false});
});
function abrirRenomearPlaylist() {
  const form = $('#pl_rename_form'), input = $('#pl_rename_nome');
  if (!form || !input) return;
  input.value = activePlaylistName;
  fecharMenuPlaylist();
  form.classList.remove('hide');
  input.focus();
  input.select && input.select();
}
async function salvarRenomearPlaylist() {
  const input = $('#pl_rename_nome'), nome = (input && input.value || '').trim();
  if (!activePlaylistId) return;
  if (!nome) { toast('Digite um nome para a playlist.', 'warn'); input && input.focus(); return; }
  const r = await api('/api/playlists/' + encodeURIComponent(activePlaylistId), {nome}, 'PUT');
  if (!r.ok) throw new Error(r.erro || 'Não foi possível renomear a playlist.');
  activePlaylistName = nome;
  $('#pl_rename_form')?.classList.add('hide');
  await sincronizar();
  await loadPlaylistTracks(activePlaylistId);
  await loadPlaylists();
  toast('Playlist renomeada');
}
function fecharMenuPlaylist() { $('#pl_menu')?.classList.add('hide'); $('#bpl_menu_toggle')?.setAttribute('aria-expanded','false'); }
function closeNestedView() {
  fecharMenuPlaylist();
  if (!$('#vybe-fullplayer').classList.contains('hide')) { fecharPlayer(); return true; }
  if (!$('#playlist-add-mode-head').classList.contains('hide')) { closePlaylistAddMode(); return true; }
  if (currentTab === 'pl') { navigateTab('bib'); return true; }
  if (currentTab !== 'fila') { navigateTab('fila'); return true; }
  return false;
}
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' || e.key === 'BrowserBack') { if (closeNestedView()) e.preventDefault(); return; }
  const alvo = document.activeElement;
  if ((e.key === 'Enter' || e.key === ' ') && alvo && alvo.matches?.('article.pl-add-card')) { e.preventDefault(); alvo.click(); }
});
document.addEventListener('click', async e => {
  const card=e.target.closest('article[data-vid]');
  if (!card || e.target.closest('button') || !logado) return;
  const id=card.dataset.vid;
  if (!id) return;
  // Escolhendo músicas para uma playlist, a linha adiciona — tocar ali era o que
  // fazia a faixa começar sozinha no meio da escolha.
  if (plAddMode) {
    const f = lib.find(x => String(x.id) === String(id)) ||
      {id, titulo: (card.querySelector('.mc-t') || {}).textContent || ''};
    try { await adicionarNaPlaylist(f, card.querySelector('[data-pladd]')); }
    catch (err) { toast(err.message || 'Não foi possível adicionar.', 'err'); }
    return;
  }
  tocarAgora(id).then(()=>toast('Reprodução iniciada')).catch(e=>toast(e.message||'Falha ao iniciar reprodução.','err'));
});

document.addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.id === 'bentrar') return entrar('/api/entrar', b);
  if (b.id === 'bcriar') return entrar('/api/registrar', b);
  if (!logado) return;
  const d = b.dataset;
  if (d.homeplay !== undefined) {
    const id = String(d.homeplay || '');
    if (!id) return;
    b.disabled = true;
    try { await tocarAgora(id); toast('Reprodução iniciada'); }
    catch (err) { toast(err.message || 'Não foi possível reproduzir.', 'err'); }
    finally { b.disabled = false; }
    return;
  }
  if (d.homeMode !== undefined) { await salvarRecoPrefs({modo:d.homeMode}); return; }
  if (b.id === 'home-smart-more') {
    if (recommendations.length) $('#recommendations')?.scrollIntoView({behavior:'smooth',block:'start'});
    else { navigateTab('search'); $('#q')?.focus(); }
    return;
  }
  if (b.id === 'home-reco-queue') { await enfileirarSelecaoPersonalizada(b); return; }
  if (d.dl !== undefined) { baixarManual(b, d.dl); return; }
  if (b.id === 'bpl_download_all') { await baixarPlaylistInteira(b); return; }
  if (b.id === 'bcache') {
    b.disabled = true;
    try { const r = await api('/api/cache/limpar', {}); toast(r.apagados ? `Cache limpo: ${r.apagados} arquivo(s), ${(r.bytes / 1048576).toFixed(1)} MB liberados.` : 'Não havia cache para limpar.'); } catch { toast('Não foi possível limpar o cache.', 'err'); }
    b.disabled = false; loadCache(); return;
  }
  if (b.id === 'bexp_lib') { exportarCSV(({historico: 'Ja tocadas', todas: 'Biblioteca', favoritas: 'Favoritas'})[filtro] || 'Biblioteca', lib); return; }
  if (b.id === 'bpl_menu_export') { exportarCSV((activePlaylistName || 'Playlist').slice(0, 60), plTracksAtual); fecharMenuPlaylist(); return; }
  if (b.id === 'bpl_menu_export_m3u') { exportarM3U((activePlaylistName || 'Playlist').slice(0, 60), plTracksAtual); fecharMenuPlaylist(); return; }
  if (b.id === 'bpl_menu_dup') { await removerDuplicadosPlaylist(); return; }
  if (b.id === 'bpl_menu_export_links') { exportarLinksSpotify((activePlaylistName || 'Playlist').slice(0, 60), plTracksAtual); fecharMenuPlaylist(); return; }
  if (b.id === 'bpl_menu_spotify') { abrirImportSpotify(); return; }
  if (b.id === 'bimp_spotify') { await importarSpotifyEmNovaPlaylist(); return; }
  if (b.id === 'pl_add_web') { await buscarNaWebParaPlaylist(); return; }
  if (b.dataset.searchFilter !== undefined) {
    searchFilter = b.dataset.searchFilter;
    $$('.search-filter').forEach(x => x.classList.toggle('on', x === b));
    $('#q').placeholder = CAT_DICA[searchFilter] || CAT_DICA.all;
    $('#search-title').textContent = CAT_TITULO[searchFilter] || 'Buscar';
    $('#search-filter-note').classList.add('hide');
    if ($('#q').value.trim() || searchFilter === 'genres') buscar();
    else { $('#res').innerHTML = ''; results = []; }
    return;
  }
  if (b.dataset.plcreateOpen !== undefined) {
    const form = $('#pl-create-form');
    const opening = form.classList.contains('hide');
    form.classList.toggle('hide', !opening);
    if (!opening) {
      const mixes = $('#mixes-card'); if (mixes) mixes.style.display = 'none';
      const toggle = $('[data-mixes-toggle]');
      if (toggle) { toggle.setAttribute('aria-expanded', 'false'); toggle.querySelector('.mixes-disclosure-state').textContent = 'Mostrar'; }
    } else {
      form.scrollIntoView({behavior:'smooth',block:'center'});
      $('#pl_name').focus();
    }
    return;
  }
  if (b.id === 'library-search-open') {
    filtro = 'todas';
    activePlaylistId = null;
    plTracksAtual = [];
    $('#library-playlists-card').style.display = 'none';
    $('#library-tracks-card').style.display = 'block';
    $('#playlist-add-mode-head').classList.add('hide');
    $('#library-tracks-title').classList.remove('hide');
    $$('.library-seg button, .smart-chips button').forEach(x => {
      x.classList.remove('on');
      if (x.matches('.library-seg button[role="tab"]')) x.setAttribute('aria-selected', 'false');
    });
    $('#qlib').value = '';
    await loadLib();
    $('#qlib').focus();
    return;
  }
  if (b.dataset.pladdOpen !== undefined) { await openPlaylistAddMode(b.dataset.pladdOpen); return; }
  if (b.dataset.pladdBack !== undefined) { await closePlaylistAddMode(); return; }
  if (b.dataset.plmenuAdd !== undefined) { await openPlaylistAddMode(b.dataset.plmenuAdd); return; }
  if (b.dataset.mixesToggle !== undefined) { const panel=$('#mixes-card'); const opening=panel.style.display==='none'||!panel.style.display; panel.style.display=opening?'block':'none'; b.setAttribute('aria-expanded',String(opening)); const state=b.querySelector('.mixes-disclosure-state'); if(state) state.textContent=opening?'Ocultar':'Mostrar'; return; }
  if (b.dataset.plmenu !== undefined) { const panel=$(`[data-plmenu-panel="${b.dataset.plmenu}"]`); const opening=panel.classList.contains('hide'); $$('.playlist-menu').forEach(x=>x.classList.add('hide')); $$('.playlist-menu-toggle').forEach(x=>x.setAttribute('aria-expanded','false')); if(opening){panel.classList.remove('hide');b.setAttribute('aria-expanded','true');} return; }
  if (b.id === 'bpl_menu_toggle') { const panel = $('#pl_menu'); if (!panel) return; const abrir = panel.classList.contains('hide'); panel.classList.toggle('hide', !abrir); b.setAttribute('aria-expanded', String(abrir)); return; }
  if (b.dataset.plclose !== undefined) { activePlaylistId=null; plTracksAtual=[]; $('#pl_menu')?.classList.add('hide'); $('#bpl_menu_toggle')?.setAttribute('aria-expanded','false'); $('#playlist-add-mode-head').classList.add('hide'); $('#library-tracks-title').classList.remove('hide'); $('#library-tracks-card').style.display='none'; $('#library-playlists-card').style.display='block'; navigateTab('bib'); await loadPlaylists(); return; }
  if (b.dataset.f !== undefined) { filtro=b.dataset.f; $('#library-playlists-card').style.display='none'; $('#library-tracks-card').style.display='block'; $$('.library-seg button, .smart-chips button').forEach(x=>{const ativo=x===b;x.classList.toggle('on',ativo);if(x.matches('.library-seg button[role="tab"]'))x.setAttribute('aria-selected',String(ativo));}); await loadLib(); return; }
  if (b.dataset.libraryView !== undefined) { filtro='historico'; activePlaylistId=null; plTracksAtual=[]; $$('.library-seg button, .smart-chips button').forEach(x=>{const ativo=x===b;x.classList.toggle('on',ativo);if(x.matches('.library-seg button[role="tab"]'))x.setAttribute('aria-selected',String(ativo));}); navigateTab('bib'); return; }
  try {
    if (d.recomais !== undefined) {
      const f = recommendations[Number(d.recomais)];
      if (!f) throw new Error('Recomendação indisponível.');
      await recoFeedback(f.id, 'mais_como_isto', f.artista);
      recoUltimaAtualizacao = 0; await loadRecommendations(true);
      toast('O VYBE vai priorizar músicas parecidas.');
    }
    else if (d.reconao !== undefined) {
      const f = recommendations[Number(d.reconao)];
      if (!f) throw new Error('Recomendação indisponível.');
      await recoFeedback(f.id, 'nao_gostei', f.artista);
      recommendations = recommendations.filter(x => x.id !== f.id);
      renderRecommendations(); recoUltimaAtualizacao = 0; await loadRecommendations(true);
      toast('Anotado. Essa música perde prioridade.');
    }
    else if (d.desconao !== undefined) {
      const f = descobertas[Number(d.desconao)];
      if (!f) throw new Error('Descoberta indisponível.');
      await recoFeedback(f.id, 'nao_gostei', f.artista);
      descobertas = descobertas.filter(x => x.id !== f.id); renderDescobertas();
      toast('Descoberta dispensada.');
    }
    else if (d.recadd !== undefined) {
      const f = recommendations[Number(d.recadd)];
      if (!f) throw new Error('Recomendação indisponível.');
      const r = await api('/api/add', {id:f.id,titulo:f.titulo,artista:f.artista,duracao:f.duracao});
      if (!r.ok) throw new Error(r.erro || r.msg || 'Não foi possível adicionar à fila.');
      b.classList.add('done'); b.innerHTML = ic('check'); toast(r.msg || 'Adicionada à fila');
    }
    else if (d.descadd !== undefined) {
      const f = descobertas[Number(d.descadd)];
      if (!f) throw new Error('Descoberta indisponível.');
      const r = await api('/api/add', {id:f.id,titulo:f.titulo,artista:f.artista,duracao:f.duracao});
      if (!r.ok) throw new Error(r.erro || r.msg || 'Não foi possível adicionar à fila.');
      toast(r.msg || 'Descoberta adicionada à fila'); loadDescobertas(true);
    }
    else if (d.recoban !== undefined) {
      await recoFeedback('', 'desbanir_artista', d.recoban);
      await loadRecoPrefs(); recoUltimaAtualizacao = 0; await loadRecommendations(true);
      toast('Artista liberado para novas sugestões.');
    }
    else if (d.recocoldadd !== undefined) { await adicionarSemente(d.recocoldadd); }
    else if (d.recocoldsem !== undefined) {
      await salvarRecoPrefs({sementes:(recoPrefs.sementes || []).filter(x => x !== d.recocoldsem)});
    }
    else if (d.mix !== undefined) { await createStyleMix(d.mix); }
    else if (d.plcover !== undefined) { const picker=$('#playlist-cover-picker'); picker.dataset.playlist=d.plcover; picker.value=''; picker.click(); }
    else if (b.id === 'bpl_create') { const nome=$('#pl_name').value.trim(); if(!nome) throw new Error('Digite o nome da playlist.'); const r=await api('/api/playlists',{nome}); if(!r.ok) throw new Error(r.erro||'Falha ao criar playlist'); $('#pl_name').value=''; $('#pl-create-form').classList.add('hide'); $('#mixes-card').style.display='none'; $('[data-mixes-toggle]')?.setAttribute('aria-expanded','false'); const mixState=$('.mixes-disclosure-state'); if(mixState) mixState.textContent='Mostrar'; await sincronizar().catch(()=>{}); await loadPlaylists(); toast('Playlist criada'); }
    else if (d.add !== undefined || d.lib !== undefined) {
      const r = d.add !== undefined ? await api('/api/add', results[+d.add]) : await api('/api/usar', {id: lib[+d.lib].id});
      toast(r.msg || (r.ok ? 'Adicionada à fila' : 'Não foi possível adicionar'), r.ok ? 'ok' : 'warn');
      if (r.ok) { b.classList.add('done'); b.innerHTML = ic('check'); }
    }
    else if (d.radio !== undefined) { await iniciarRadio(+d.radio); }
    else if (d.favid !== undefined) {
      const id = d.favid, on = !favs.has(id);
      on ? favs.add(id) : favs.delete(id);
      $$('[data-favid]').forEach(x => x.dataset.favid === id && x.classList.toggle('on', on));
      await api('/api/fav', {id});
      toast(on ? 'Adicionada às favoritas' : 'Removida das favoritas');
      if (window.TikMusicAuth) sincronizar().catch(() => {});
      if (filtro === 'favoritas' && !$('#tab-bib').classList.contains('hide')) loadLib();
    }
    else if (d.dlplay !== undefined) { await tocarAgora(d.dlplay); document.querySelector('[data-tab="fila"]')?.click(); toast('Download enviado para reprodução'); }
    else if (d.dldel !== undefined) { const r=await api('/api/downloads/'+encodeURIComponent(d.dldel),undefined,'DELETE'); if(!r.ok) throw new Error(r.erro||'Falha ao apagar'); await loadDownloads(); await loadEspaco(); toast('Download removido'); }
    else if (d.convCopy !== undefined) { await copiar(d.convCopy, 'Convite copiado'); }
    else if (d.convDel !== undefined) { const r = JSON.parse(TikMusicAuth.apagarConvite(d.convDel)); if (!r.ok) throw new Error(r.erro || 'Falha ao apagar o convite'); toast('Convite apagado'); await carregarConvites(); }
    else if (b.id === 'bconv-limpar') {
      const qtd = Number(b.dataset.qtd || 0);
      if (!qtd) { toast('Nenhum convite usado para apagar'); }
      else if (!convLimparArmado) {
        convLimparArmado = true;
        b.innerHTML = ic('trash') + 'Apagar ' + qtd + (qtd > 1 ? ' usados?' : ' usado?');
        convLimparTimer = setTimeout(() => marcarLimparUsados(qtd), 6000);
      } else {
        convLimparArmado = false;
        clearTimeout(convLimparTimer);
        const r = JSON.parse(TikMusicAuth.apagarConvitesUsados());
        if (!r.ok) throw new Error(r.erro || 'Falha ao apagar os convites');
        const feitos = Number(r.apagados || 0);
        if (!feitos) throw new Error('O Supabase não apagou nenhum convite. Rode o supabase/convites.sql atualizado no SQL Editor (a política de exclusão bloqueia convites já usados).');
        toast(feitos > 1 ? feitos + ' convites usados apagados' : '1 convite usado apagado');
        await carregarConvites();
      }
    }
    else if (d.plsel !== undefined) { await openPlaylist(d.plsel); }
    else if (d.plplay !== undefined) { const t=plTracksAtual[+d.plplay]; if(!t || !t.vid) throw new Error('Faixa sem identificador reproduzível.'); await tocarAgora(t.vid); toast('Reprodução iniciada'); }
    else if (b.id === 'bpl_play') {
      if (!activePlaylistId) throw new Error('Abra uma playlist primeiro.');
      if (plTocandoEsta()) { await api('/api/pausa', {}); toast(S && S.pausado ? 'Continuando a playlist' : 'Pausado'); }
      else {
        const r = await api('/api/playlists/' + encodeURIComponent(activePlaylistId) + '/play', {...activePlaylistModes});
        if (!r.ok) throw new Error(r.erro || 'Não foi possível reproduzir a playlist.');
        toast('Playlist na fila: ' + r.count + ' músicas');
      }
      plPintarModos();
    }
    else if (b.id === 'bpl_shuffle') {
      activePlaylistModes = {...activePlaylistModes, shuffle: !activePlaylistModes.shuffle};
      await api('/api/playlist-modes', {playlist_id: activePlaylistId, ...activePlaylistModes});
      plPintarModos();
      toast(activePlaylistModes.shuffle ? 'Aleatório ativado' : 'Aleatório desativado');
    }
    else if (b.id === 'bpl_repeat') {
      const modo = activePlaylistModes.repeat_track ? 'off' : activePlaylistModes.repeat_playlist ? 'one' : 'all';
      activePlaylistModes = {...activePlaylistModes, repeat_playlist: modo === 'all', repeat_track: modo === 'one'};
      await api('/api/playlist-modes', {playlist_id: activePlaylistId, ...activePlaylistModes});
      plPintarModos();
      toast(modo === 'off' ? 'Repetição desativada' : modo === 'all' ? 'Repetindo a playlist' : 'Repetindo esta música');
    }
    else if (d.plrename !== undefined) {
      if (d.plrename !== activePlaylistId) await openPlaylist(d.plrename);
      abrirRenomearPlaylist();
    }
    else if (d.pldel !== undefined) { const alvo = d.pldel; const x=await api('/api/playlists/'+encodeURIComponent(alvo),undefined,'DELETE'); if(!x.ok) throw new Error(x.erro||'Falha ao excluir'); $('#pl_menu')?.classList.add('hide'); if(activePlaylistId===alvo){activePlaylistId=null; activePlaylistName=''; plTracksAtual=[]; navigateTab('bib');} await sincronizar().catch(()=>{}); await loadPlaylists(); toast('Playlist excluída'); }
    else if (d.webadd !== undefined) { await adicionarWebNaPlaylist(b, +d.webadd); }
    else if (d.pladd !== undefined) { await adicionarNaPlaylist(lib[+d.pladd], b); await sincronizar().catch(()=>{}); }
    else if (d.pltdel !== undefined) { const r=await api('/api/playlists/'+encodeURIComponent(activePlaylistId)+'/tracks/'+encodeURIComponent(d.pltdel),undefined,'DELETE'); if(!r.ok) throw new Error(r.erro||'Não foi possível remover'); await sincronizar().catch(()=>{}); await loadPlaylistTracks(activePlaylistId); toast('Música removida da playlist'); }
    else if (d.pltedit !== undefined) { abrirEditarFaixa(+d.pltedit); }
    else if (d.copy !== undefined) return copiar(d.copy);
    else if (d.tab) {
      navigateTab(d.tab);
    } else if (d.f) {
      filtro = d.f; lib = [];
      $('#library-tracks-card').style.display='block'; $('#library-playlists-card').style.display='none';
      $$('.library-seg button, .smart-chips button').forEach(x => x.classList.toggle('on',x===b));
      loadLib();
    }
    else if (b.id === 'bq') buscar();
    else if (b.id === 'bpause') await api('/api/pausa', {});
    else if (b.id === 'bprev') { const r=await api('/api/anterior',{}); if(!r.ok) toast(r.msg||'Não há música anterior.','warn'); }
    else if (b.id === 'bskip') await api('/api/pular', {});
    else if (b.id === 'blimpar') { await api('/api/limpar', {}); toast('Fila limpa'); }
    else if (b.id === 'bsair') { await fetch('/api/sair', {method:'POST'}); if (window.TikMusicAuth) TikMusicAuth.sair(); sbBoundToken = ''; mostrarLogin(); return; }
    else if (b.id === 'bliberar') {
      au.src = SIL; await au.play().catch(() => {}); seqAtual = null; $('#liberar').classList.add('hide');
    }
    else if (b.id === 'bimp') {
      lastImportSync = 0;
      const r = await api('/api/importar', {texto: $('#txt').value, playlist_nome: $('#pl_import_name').value.trim()});
      $('#impst').textContent = r.msg || '';
      toast(r.msg || 'Importação iniciada', r.ok ? 'ok' : 'warn');
    }
    else if (b.id === 'bomdemo') {
      omDemo = !omDemo; b.lastChild.textContent = omDemo ? 'Parar teste' : 'Testar com músicas fictícias'; omPrever();
    }
    else if (b.id === 'bomreset') { omPreencher(OMP); omPrever(); toast('Padrão restaurado (clique em Salvar para aplicar)'); }
    else if (b.id === 'bom') {
      const r = await api('/api/overlay-musicas-config', omLer());
      if (r.cfg) omPreencher(r.cfg);
      $('#om_st').textContent = r.erro || r.msg; omPrever();
      toast(r.erro || r.msg || 'Salvo', r.erro ? 'err' : 'ok');
    }
    else if (b.id === 'bov') {
      const r = await api('/api/overlay-config', ovLer());
      if (r.cfg) ovPreencher(r.cfg);
      $('#o_st').textContent = r.erro || r.msg;
      toast(r.erro || r.msg || 'Salvo', r.erro ? 'err' : 'ok');
    }
    else if (b.id === 'bnome') {
      const r = await api('/api/perfil/nome', {nome: $('#c_nome').value});
      if (r.erro) { $('#nome_st').textContent = r.erro; toast(r.erro, 'err'); }
      else {
        $('#c_nome').value = r.nome;
        $('#nome').textContent = r.nome;
        $('#nome_st').textContent = 'Salvo';
        toast('Nome atualizado');
      }
    }
    else if (b.id === 'bcfg') {
      const r = await api('/api/config', {
        tiktok: $('#c_tiktok').value, max_duracao: +$('#c_dur').value, max_por_pessoa: +$('#c_pp').value,
        votos_pular: +$('#c_votos').value, bloqueadas: $('#c_bloq').value, mods: $('#c_mods').value});
      $('#c_st').textContent = r.erro || r.msg;
      toast(r.erro || r.msg || 'Salvo', r.erro ? 'err' : 'ok');
      if (window.TikMusicAuth) sincronizar().catch(() => {});
    }
    refresh();
  } catch (err) { toast(err?.message || 'Não foi possível concluir esta ação. Tente novamente.', 'err'); }
});

$('#q').addEventListener('keydown', e => { if (e.key === 'Enter') buscar(); });

$('#ftray-close').addEventListener('click', () => fecharFilaTray());
$('#ftray-back').addEventListener('click', () => fecharFilaTray());
$('#ftray-shuffle').addEventListener('click', async () => {
  try {
    await api('/api/fila/embaralhar', {});
    toast('Fila embaralhada');
    refresh();
  } catch { toast('Não foi possível embaralhar.', 'err'); }
});

document.addEventListener('click', async e => {
  const remover = e.target.closest('[data-ftrm]');
  if (remover) {
    e.stopPropagation();
    remover.disabled = true;
    try { await api('/api/remover', {i: +remover.dataset.ftrm}); toast('Removida da fila'); refresh(); }
    catch { toast('Não foi possível remover.', 'err'); remover.disabled = false; }
    return;
  }
  const linha = e.target.closest('[data-ftidx]');
  if (!linha) return;
  if (arrastouAgora) return;
  try {
    const r = await api('/api/fila/proxima', {i: +linha.dataset.ftidx});
    if (!r.ok) throw new Error(r.erro || 'Não foi possível priorizar');
    toast('Vai tocar a seguir');
    refresh();
  } catch (err) { toast(err.message || 'Não foi possível priorizar.', 'err'); }
});

$('#cat-close').addEventListener('click', () => fecharCatalogo());
$('#cat-play').addEventListener('click', () => catalogoFila('tocar'));
$('#cat-addall').addEventListener('click', () => catalogoFila('enfileirar'));
$('#cat-sheet').addEventListener('click', e => { if (e.target === $('#cat-sheet')) fecharCatalogo(); });

document.addEventListener('click', async e => {
  const card = e.target.closest('[data-cat]');
  if (card) { const [tipo, id] = card.dataset.cat.split(':'); abrirCatalogo(tipo, id); return; }
  const tocar = e.target.closest('[data-cattocar]');
  if (!tocar || !logado) return;
  const [titulo, artista, duracao] = tocar.dataset.cattocar.split('|').map(decodeURIComponent);
  tocar.disabled = true;
  try {
    const r = await api('/api/catalogo/faixa', {titulo, artista, duracao: Number(duracao) || 0});
    toast(r.msg || 'Adicionada à fila', r.ok === false ? 'warn' : '');
  } catch (err) {
    toast(err.message || 'Não foi possível tocar esta faixa.', 'err');
  } finally { tocar.disabled = false; }
});
// Enter envia o formulário do modo visível (entrar ou criar conta).
['#l_senha', '#l_senha2'].forEach(sel => $(sel).addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  const criar = document.querySelector('#login .card').dataset.authmode === 'criar';
  (criar ? $('#bcriar') : $('#bentrar')).click();
}));

$('#qlib').addEventListener('input', () => logado && loadLib());
$('#vol').addEventListener('input', e => { e.target.style.setProperty('--v', e.target.value / 1.3 + '%'); $('#volv').textContent = e.target.value + '%'; });
$('#vol').addEventListener('change', e => api('/api/volume', {v: +e.target.value}).catch(() => {}));
$('#auto').addEventListener('change', e => api('/api/autoplay', {on: e.target.checked}).catch(() => {}));
$('#rec-refresh')?.addEventListener('click',()=>loadRecommendations(true));
$('#desc-refresh')?.addEventListener('click',()=>loadDescobertas(true));
$('#reco-salvar')?.addEventListener('click',()=>salvarRecoPrefs({modo:$('#reco_modo').value,diversidade:$('#reco_diversidade').value,incluir_descobertas:$('#reco_descobertas').checked}));
$('#reco-recomecar')?.addEventListener('click',async()=>{if(!confirm('Recomeçar o aprendizado do seu gosto? Sua biblioteca, favoritos e playlists serão mantidos.'))return;await salvarRecoPrefs({recomecar:true});toast('Aprendizado reiniciado');});
$('#reco-cold-add')?.addEventListener('click',()=>adicionarSemente(($('#reco-cold-q')?.value||'').trim()));
$('#reco-cold-q')?.addEventListener('input',e=>buscarSementes(e.target.value));
$('#reco-cold-q')?.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();adicionarSemente((e.target.value||'').trim());}});
$('#playlist-cover-picker')?.addEventListener('change',async e=>{const file=e.target.files?.[0],id=e.target.dataset.playlist;if(!file||!id)return;if(!file.type.startsWith('image/')){toast('Escolha um arquivo de imagem.','warn');return;}try{const image=new Image();const source=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file);});image.src=source;await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=reject;});const canvas=document.createElement('canvas');const max=420;const scale=Math.min(1,max/Math.max(image.width,image.height));canvas.width=Math.round(image.width*scale);canvas.height=Math.round(image.height*scale);canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);const data=canvas.toDataURL('image/jpeg',0.72);if(data.length>210000){toast('A imagem ainda ficou grande; escolha uma imagem menor.','warn');return;}await updatePlaylistCover(id,data);}catch(err){toast(err.message||'Falha ao processar capa.','err');}});
$('#downloads-refresh')?.addEventListener('click',loadDownloads);
$('#downloads-verificar')?.addEventListener('click',verificarDownloads);
$('#downloads-limpar-lixo')?.addEventListener('click',limparRestosDownloads);
$('#ftray-retentar')?.addEventListener('click',()=>retentarFalhas());
$('#ftray-descartar')?.addEventListener('click',descartarFalhas);$('#downloads-more')?.addEventListener('click',()=>{dlMostrados+=DL_PAGINA;dlRender();});$('#downloads-delete-all')?.addEventListener('click',apagarTodosDownloads);
$('#open-downloads')?.addEventListener('click',()=>document.querySelector('[data-tab="downloads"]')?.click());
$('.top-gear')?.addEventListener('click',()=>navigateTab('cfg'));
$('#auto-download')?.addEventListener('change',e=>{autoDownload=e.target.checked;localStorage.setItem('tm_auto_download',autoDownload?'1':'0');toast(autoDownload?'Download automático ativado':'Download automático desativado');if(autoDownload&&S?.atual)setTimeout(()=>baixarAutomatico(S.atual),150);});
$('#spotdl-auto')?.addEventListener('change',e=>{spotdlAuto=e.target.checked;localStorage.setItem('tm_spotdl_auto',spotdlAuto?'1':'0');toast(spotdlAuto?'Downloads vão preferir o serviço SpotDL quando configurado':'Downloads usam o Spotify + YouTube do próprio app');});
$('#live-mode')?.addEventListener('change',e=>{liveMode=e.target.checked;localStorage.setItem('tm_live_mode',liveMode?'1':'0');applyLiveMode();toast(liveMode?'Ferramentas de live ativadas':'Ferramentas de live ocultadas');});
$('#palette-select')?.addEventListener('change', e => {
  setPalette(e.target.value);
  renderAppearancePreview();
});
$('#ap_cor_personalizada')?.addEventListener('input', e => setCustomAccent(e.target.value));
$('#ap_cor_personalizada')?.addEventListener('change', e => {
  setCustomAccent(e.target.value);
  toast('Cor personalizada aplicada');
});

/* ---------- atualizações ---------- */
const VERSAO_LOCAL = (() => { try { return window.VybeApp ? JSON.parse(VybeApp.versao()) : null; } catch (e) { return null; } })();
let upDados = null, upTimer = null, upBaixando = false;

function fmtBytes(n) {
  const v = Number(n) || 0;
  if (v >= 1048576) return (v / 1048576).toFixed(1).replace('.', ',') + ' MB';
  if (v >= 1024) return Math.round(v / 1024) + ' KB';
  return v + ' B';
}

async function carregarAtualizacoes(avisar) {
  const botao = $('#up_verificar');
  const rotulo = botao ? botao.innerHTML : '';
  if (avisar && botao) { botao.disabled = true; botao.textContent = 'Verificando…'; }
  try {
    const d = await api('/api/atualizacao' + (avisar ? '?forcar=1' : ''), undefined, 'GET', {silencioso: true});
    upDados = d;
    renderAtualizacoes();
    if (d.ok && d.nova && localStorage.getItem('vybe_aviso_versao') !== d.nova.versao) {
      localStorage.setItem('vybe_aviso_versao', d.nova.versao);
      toast('Nova versão ' + d.nova.versao + ' disponível em Configurações › Atualizações');
    }
    if (avisar) {
      if (!d.ok) toast(d.erro || 'Servidor de atualizações indisponível.', 'warn');
      else if (d.nova) toast('Nova versão ' + d.nova.versao + ' disponível.', 'ok');
      else toast('Você já está na versão mais nova.');
    }
  } catch (e) {
    if (avisar) toast(e.message || 'Não foi possível verificar atualizações.', 'err');
  } finally {
    if (avisar && botao) { botao.disabled = false; botao.innerHTML = rotulo; }
  }
}

function renderAtualizacoes() {
  if (!$('#up_resumo')) return;
  const doServidor = upDados && upDados.atual;
  // O WebView sempre sabe a versão real; o backend só a conhece depois de ler versao.json.
  const atual = (doServidor && doServidor.code) ? doServidor : (VERSAO_LOCAL || doServidor);
  const codeAtual = Number((atual && atual.code) || 0);
  $('#up_resumo').textContent = (atual && atual.versao && atual.versao !== 'desconhecida')
    ? 'Versão instalada: ' + atual.versao + (codeAtual ? ' (' + codeAtual + ')' : '')
    : 'Versão instalada: não identificada';
  const nova = upDados && upDados.nova;
  $('#up_nova').classList.toggle('hide', !nova);
  if (nova) {
    $('#up_nova_titulo').textContent = 'Nova versão ' + nova.versao + (nova.bytes ? ' · ' + fmtBytes(nova.bytes) : '');
    $('#up_notas').innerHTML = (nova.notas || []).map(n => '<li>' + esc(n) + '</li>').join('');
  }
  const versoes = (upDados && upDados.versoes) || [];
  $('#up_lista').innerHTML = versoes.length ? versoes.map(v =>
    '<div class="row" style="justify-content:space-between;align-items:center;gap:10px;padding:7px 0;border-bottom:1px solid var(--ln)">' +
      '<span>' + esc(v.versao) + (v.code <= codeAtual ? ' <small>(instalada ou anterior)</small>' : ' <small>· ' + fmtBytes(v.bytes) + '</small>') + '</span>' +
      '<span style="display:flex;gap:6px"><button data-up-baixar="' + esc(v.versao) + '">Baixar</button>' +
      '<button data-up-abrir="' + esc(v.url) + '" aria-label="Abrir link do APK">' + ic('download') + '</button></span>' +
    '</div>').join('') : 'Nenhuma versão listada.';
}

async function baixarAtualizacao(versao) {
  if (upBaixando) return;
  upBaixando = true;
  try {
    const r = await api('/api/atualizacao/baixar', versao ? {versao} : {});
    if (r.erro) throw new Error(r.erro);
    $('#up_barra_wrap').classList.remove('hide');
    $('#up_cancelar').classList.remove('hide');
    $('#up_barra').style.width = '0%';
    $('#up_barra_txt').textContent = 'Iniciando download…';
    acompanharDownload();
  } catch (e) {
    upBaixando = false;
    toast(e.message || 'Não foi possível baixar a atualização.', 'err');
  }
}

function acompanharDownload() {
  clearInterval(upTimer);
  upTimer = setInterval(async () => {
    let p;
    try { p = await api('/api/atualizacao/progresso', undefined, 'GET', {silencioso: true}); } catch (e) { return; }
    const pct = p.total ? Math.min(100, Math.round(p.baixado * 100 / p.total)) : 0;
    $('#up_barra').style.width = pct + '%';
    if (p.estado === 'baixando') $('#up_barra_txt').textContent = pct + '% de ' + fmtBytes(p.total);
    if (p.estado === 'pronto') {
      clearInterval(upTimer); upTimer = null; upBaixando = false;
      $('#up_barra').style.width = '100%';
      $('#up_barra_txt').textContent = 'Baixado. Abrindo o instalador do Android…';
      $('#up_cancelar').classList.add('hide');
      instalarApk(p.caminho, p.versao);
    } else if (p.estado === 'erro' || p.estado === 'parado') {
      clearInterval(upTimer); upTimer = null; upBaixando = false;
      $('#up_cancelar').classList.add('hide');
      if (p.erro) toast(p.erro, 'err');
    }
  }, 900);
}

function instalarApk(caminho, versao) {
  if (window.VybeApp && caminho) { VybeApp.instalar(caminho); return; }
  // Sem a ponte nativa (PC ou navegador): oferece o link direto do APK.
  const alvo = ((upDados && upDados.versoes) || []).find(v => v.versao === versao);
  if (alvo) { if (window.VybeApp) VybeApp.abrirLink(alvo.url); else window.open(alvo.url, '_blank'); return; }
  toast('APK salvo em ' + caminho);
}

$('#up_baixar')?.addEventListener('click', () => baixarAtualizacao(upDados?.nova?.versao));
$('#up_verificar')?.addEventListener('click', () => carregarAtualizacoes(true));
$('#up_cancelar')?.addEventListener('click', () => api('/api/atualizacao/cancelar', {}).catch(() => {}));
$('#up_lista')?.addEventListener('click', e => {
  const baixar = e.target.closest('[data-up-baixar]');
  if (baixar) { baixarAtualizacao(baixar.dataset.upBaixar); return; }
  const abrir = e.target.closest('[data-up-abrir]');
  if (abrir) {
    const url = abrir.dataset.upAbrir;
    if (window.VybeApp) VybeApp.abrirLink(url); else window.open(url, '_blank');
  }
});

/* ---- atualização obrigatória -------------------------------------------------
   O manifesto pode publicar um `code` mínimo aceito. Abaixo dele o app fica
   coberto por #update-obrigatoria até instalar a versão nova — sem botão de
   fechar. Se o manifesto não responder (offline, erro), nada bloqueia. */
const UO_MSG_PADRAO = 'Esta versão do VYBE não é mais compatível com o servidor. Atualize para continuar usando.';
const UO_CICLO_MS = 6 * 60 * 60 * 1000;   // revalida a cada 6 h com o app aberto
const UO_VOLTA_MS = 10 * 60 * 1000;       // ao voltar para o app, no máximo a cada 10 min
let uoDados = null, uoVisivel = false, uoVerificando = false, uoFocoAnterior = null;
let uoTimer = null, uoCaminho = '', uoUltimaChecagem = 0;

function uoInerte(ativo) {
  // O conteúdo de fundo sai da árvore de acessibilidade e do foco.
  for (const sel of ['#app', '#login', '#recuperar', '#diag']) {
    const el = $(sel);
    if (!el) continue;
    if (ativo) { el.setAttribute('inert', ''); el.setAttribute('aria-hidden', 'true'); }
    else { el.removeAttribute('inert'); el.removeAttribute('aria-hidden'); }
  }
}

function uoVersaoTexto(d) {
  const atual = (d && d.atual) || {}, nova = (d && d.nova) || {};
  const partes = [];
  if (atual.versao && atual.versao !== 'desconhecida') {
    partes.push('Versão instalada ' + atual.versao + (atual.code ? ' (' + atual.code + ')' : ''));
  }
  if (nova.versao) partes.push('versão necessária ' + nova.versao + (nova.code ? ' (' + nova.code + ')' : ''));
  return partes.join(' · ');
}

function mostrarAtualizacaoObrigatoria(d) {
  const caixa = $('#update-obrigatoria');
  if (!caixa || !d) return;
  const trocou = !uoDados || !uoDados.nova || !d.nova || uoDados.nova.versao !== d.nova.versao;
  uoDados = d;
  $('#uo-msg').textContent = (d.mensagem || '').trim() || UO_MSG_PADRAO;
  $('#uo-versoes').textContent = uoVersaoTexto(d);
  const notas = (d.nova && d.nova.notas) || [];
  const lista = $('#uo-notas');
  lista.innerHTML = '';
  for (const nota of notas) { const li = document.createElement('li'); li.textContent = nota; lista.appendChild(li); }
  $('#uo-notas-box').classList.toggle('hide', !notas.length);
  // Sem a ponte nativa (PC/navegador) não há instalador: sobra o link do APK.
  const semPonte = !window.VybeApp;
  $('#uo-baixar').classList.toggle('hide', semPonte);
  $('#uo-link').classList.toggle('hide', !semPonte);
  if (trocou) {
    $('#uo-barra-wrap').classList.add('hide');
    $('#uo-erro').classList.add('hide');
    $('#uo-tentar').classList.add('hide');
    $('#uo-instalar').classList.add('hide');
    $('#uo-cancelar').classList.remove('hide');
  }
  if (!uoVisivel) {
    uoFocoAnterior = document.activeElement;
    caixa.classList.remove('hide');
    caixa.removeAttribute('hidden');
    document.documentElement.classList.add('uo-travado');
    uoInerte(true);
    uoVisivel = true;
  }
  const alvo = semPonte ? $('#uo-link') : (uoCaminho ? $('#uo-instalar') : $('#uo-baixar'));
  setTimeout(() => { try { alvo.focus({preventScroll: true}); } catch (e) { alvo.focus(); } }, 40);
}

function esconderAtualizacaoObrigatoria() {
  const caixa = $('#update-obrigatoria');
  if (!caixa || !uoVisivel) return;
  clearInterval(uoTimer); uoTimer = null;
  caixa.classList.add('hide');
  caixa.setAttribute('hidden', '');
  document.documentElement.classList.remove('uo-travado');
  uoInerte(false);
  uoVisivel = false; uoDados = null; uoCaminho = '';
  const anterior = uoFocoAnterior; uoFocoAnterior = null;
  if (anterior && document.contains(anterior)) { try { anterior.focus({preventScroll: true}); } catch (e) {} }
}

async function verificarAtualizacaoObrigatoria() {
  if (uoVerificando) return;
  uoVerificando = true;
  const ctrl = new AbortController();
  const prazo = setTimeout(() => ctrl.abort(), 15000);
  try {
    const token = window.TikMusicAuth ? TikMusicAuth.obterAccessToken() : '';
    const r = await fetch('/api/atualizacao?forcar=1',
      {headers: token ? {Authorization: 'Bearer ' + token} : {}, signal: ctrl.signal});
    if (!r.ok) return;                       // sem sessão ou servidor fora: não bloqueia
    const d = await r.json();
    uoUltimaChecagem = Date.now();
    if (d && d.ok && d.obrigatoria) mostrarAtualizacaoObrigatoria(d);
    else if (uoVisivel) esconderAtualizacaoObrigatoria();
  } catch (e) {
    // offline, timeout ou manifesto inválido: o app segue abrindo normalmente
  } finally {
    clearTimeout(prazo);
    uoVerificando = false;
  }
}

function uoErro(msg) {
  $('#uo-erro').textContent = msg;
  $('#uo-erro').classList.remove('hide');
  $('#uo-barra-wrap').classList.add('hide');
  $('#uo-cancelar').classList.add('hide');
  $('#uo-baixar').classList.remove('hide');
  $('#uo-tentar').classList.remove('hide');
  $('#uo-tentar').focus();
}

async function uoBaixar() {
  if (!uoDados) return;
  const versao = uoDados.nova && uoDados.nova.versao;
  $('#uo-baixar').classList.add('hide');
  $('#uo-tentar').classList.add('hide');
  $('#uo-erro').classList.add('hide');
  $('#uo-barra-wrap').classList.remove('hide');
  $('#uo-cancelar').classList.remove('hide');
  $('#uo-barra').style.width = '0%';
  $('#uo-barra-txt').textContent = 'Iniciando download…';
  try {
    const r = await api('/api/atualizacao/baixar', versao ? {versao} : {}, 'POST', {silencioso: true});
    if (r && r.erro) throw new Error(r.erro);
    uoAcompanhar();
  } catch (e) {
    uoErro(e.message || 'Não foi possível baixar a atualização.');
  }
}

function uoAcompanhar() {
  clearInterval(uoTimer);
  uoTimer = setInterval(async () => {
    let p;
    try { p = await api('/api/atualizacao/progresso', undefined, 'GET', {silencioso: true}); } catch (e) { return; }
    const pct = p.total ? Math.min(100, Math.round(p.baixado * 100 / p.total)) : 0;
    $('#uo-barra').style.width = pct + '%';
    if (p.estado === 'baixando') $('#uo-barra-txt').textContent = pct + '% de ' + fmtBytes(p.total);
    if (p.estado === 'pronto') {
      clearInterval(uoTimer); uoTimer = null;
      uoCaminho = p.caminho || '';
      $('#uo-barra').style.width = '100%';
      $('#uo-barra-txt').textContent = 'Baixado. Toque em instalar para continuar.';
      $('#uo-cancelar').classList.add('hide');
      $('#uo-instalar').classList.remove('hide');
      $('#uo-instalar').focus();
    } else if (p.estado === 'erro' || p.estado === 'parado') {
      clearInterval(uoTimer); uoTimer = null;
      uoErro(p.erro || 'O download parou. Tente de novo.');
    }
  }, 900);
}

function uoInstalar() {
  if (window.VybeApp && uoCaminho) { window.VybeApp.instalar(uoCaminho); return; }
  uoAbrirLink();
}

function uoAbrirLink() {
  const url = uoDados && uoDados.nova && uoDados.nova.url;
  if (!url) return;
  if (window.VybeApp && window.VybeApp.abrirLink) window.VybeApp.abrirLink(url);
  else window.open(url, '_blank');
}

function uoCancelar() {
  api('/api/atualizacao/cancelar', {}, 'POST', {silencioso: true}).catch(() => {});
  clearInterval(uoTimer); uoTimer = null;
  $('#uo-cancelar').classList.add('hide');
  $('#uo-barra-txt').textContent = 'Download cancelado.';
  $('#uo-baixar').classList.remove('hide');
  $('#uo-baixar').focus();
}

$('#uo-baixar')?.addEventListener('click', uoBaixar);
$('#uo-tentar')?.addEventListener('click', uoBaixar);
$('#uo-instalar')?.addEventListener('click', uoInstalar);
$('#uo-link')?.addEventListener('click', uoAbrirLink);
$('#uo-cancelar')?.addEventListener('click', uoCancelar);

// Esc e o foco não escapam do diálogo enquanto ele estiver aberto.
document.addEventListener('keydown', e => {
  if (!uoVisivel) return;
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); return; }
  if (e.key !== 'Tab') return;
  const focaveis = [...document.querySelectorAll(
    '#update-obrigatoria button, #update-obrigatoria summary')]
    .filter(el => el.getClientRects().length && !el.disabled && !el.closest('.hide'));
  if (!focaveis.length) return;
  const primeiro = focaveis[0], ultimo = focaveis[focaveis.length - 1];
  if (e.shiftKey && document.activeElement === primeiro) { e.preventDefault(); ultimo.focus(); }
  else if (!e.shiftKey && document.activeElement === ultimo) { e.preventDefault(); primeiro.focus(); }
}, true);

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible' || !logado || uoVisivel) return;
  if (Date.now() - uoUltimaChecagem < UO_VOLTA_MS) return;
  verificarAtualizacaoObrigatoria();
});
setInterval(() => { if (logado && !uoVisivel) verificarAtualizacaoObrigatoria(); }, UO_CICLO_MS);

function m3uParaTexto(t) {
  const out = []; let titulo = '';
  for (const l0 of t.split(/\r?\n/)) {
    const l = l0.trim(); if (!l) continue;
    if (l.startsWith('#EXTINF')) { titulo = l.includes(',') ? l.slice(l.indexOf(',') + 1).trim() : ''; continue; }
    if (l.startsWith('#')) continue;
    const nome = decodeURIComponent((l.split(/[\\/]/).pop() || '').replace(/\.[A-Za-z0-9]{2,4}$/, '')).replace(/[_]+/g, ' ').trim();
    const q = titulo || nome; if (q) out.push(q); titulo = '';
  }
  return out.join('\n');
}
async function lerArq(f) {
  if (!f) return;
  try {
    if (f.size > 2 * 1024 * 1024) throw new Error('Arquivo grande demais (máx. 2 MB).');
    let t = await f.text();
    if (/\.m3u8?$/i.test(f.name)) t = m3uParaTexto(t);
    if (!t.trim()) throw new Error('O arquivo está vazio ou não tem músicas legíveis.');
    $('#txt').value = t; $('#dzn').textContent = f.name;
    toast('Arquivo carregado: ' + f.name);
  } catch (e) { toast(e.message || 'Não consegui ler o arquivo.', 'err'); }
}
/* ----- exportar listas (CSV compatível com a própria importação) ----- */
const csvCel = v => { v = String(v == null ? '' : v); if (/^[=+\-@]/.test(v)) v = "'" + v; return '"' + v.replace(/"/g, '""') + '"'; };
/* ----- playlist: Spotify (importar por link), links de exportação e busca na internet ----- */
let webResults = [];
const cardWeb = (f, i) => `<article class="mc">${cover(f.id,'s')}<div class="mc-b"><b class="mc-t" title="${esc(f.titulo)}">${esc(f.titulo)}</b><span class="mc-a" title="${esc(f.artista||'')}">${esc(f.artista||'')}</span></div><div class="mc-x"><button class="ib" data-webadd="${i}" aria-label="Adicionar à playlist">${ic('list-plus')}</button></div></article>`;

async function buscarNaWebParaPlaylist() {
  const q = $('#qlib').value.trim();
  if (q.length < 2) { toast('Digite o nome da música ou artista.', 'warn'); return; }
  if (!activePlaylistId) { toast('Abra uma playlist primeiro.', 'warn'); return; }
  const L = $('#lib'); L.className = 'lst'; L.innerHTML = skel(3);
  try { webResults = await api('/api/buscar', {q}) || []; } catch { webResults = []; }
  L.innerHTML = webResults.length ? webResults.map(cardWeb).join('')
    : empty('search', 'Nada encontrado', 'Tente outro nome ou cole o link do YouTube na busca.');
}

async function adicionarWebNaPlaylist(botao, indice) {
  const f = webResults[indice];
  if (!f || !activePlaylistId) return;
  botao.disabled = true;
  try {
    const r = await api('/api/playlists/' + encodeURIComponent(activePlaylistId) + '/tracks/externo',
      {id: f.id, titulo: f.titulo, artista: f.artista, duracao: f.duracao});
    if (!r.ok) throw new Error(r.erro || 'Não foi possível adicionar');
    botao.innerHTML = ic('check');
    toast(r.ja_existe ? 'Essa música já está na playlist.' : '“' + f.titulo + '” adicionada à playlist');
  } catch (err) { botao.disabled = false; toast(err.message || 'Não foi possível adicionar.', 'err'); }
}

function abrirImportSpotify() {
  if (!activePlaylistId) { toast('Abra uma playlist primeiro.', 'warn'); return; }
  fecharMenuPlaylist();
  $('#pl_spotify_link').value = '';
  $('#pl_spotify_status').textContent = 'Cole o link de uma playlist pública. O VYBE procura cada música e adiciona à playlist.';
  $('#pl_spotify_form').classList.remove('hide');
  $('#pl_spotify_link').focus();
}

async function adicionarFaixasDoSpotify(playlistId, faixas, status) {
  let ok = 0, repetidas = 0;
  const falhas = [];
  for (let i = 0; i < faixas.length; i++) {
    const f = faixas[i];
    if (status) status.textContent = `Buscando ${i + 1} de ${faixas.length}: ${f.titulo}`;
    let achado = null;
    try { const r = await api('/api/buscar', {q: `${f.titulo} ${f.artista || ''}`.trim()}); achado = r && r[0]; } catch {}
    if (!achado) { falhas.push(f.titulo); continue; }
    try {
      const add = await api('/api/playlists/' + encodeURIComponent(playlistId) + '/tracks/externo',
        {id: achado.id, titulo: achado.titulo || f.titulo, artista: achado.artista || f.artista || '', duracao: achado.duracao || 0});
      if (add.ja_existe) repetidas++; else if (add.ok) ok++; else falhas.push(f.titulo);
    } catch { falhas.push(f.titulo); }
  }
  return {ok, repetidas, falhas};
}

function resumoImportacao(r) {
  return `${r.ok} adicionada(s)` + (r.repetidas ? `, ${r.repetidas} já estavam` : '')
    + (r.falhas.length ? `, ${r.falhas.length} não encontrada(s): ${r.falhas.slice(0, 3).join('; ')}${r.falhas.length > 3 ? '…' : ''}` : '') + '.';
}

async function lerPlaylistSpotify(link) {
  const dados = await api('/api/spotify/playlist', {url: link});
  if (!dados.ok) throw new Error(dados.erro || 'Não foi possível ler a playlist.');
  const faixas = dados.faixas || [];
  if (!faixas.length) throw new Error('Essa playlist não tem músicas.');
  return {nome: String(dados.nome || '').trim(), faixas};
}

async function importarPlaylistSpotify() {
  const link = $('#pl_spotify_link').value.trim();
  const status = $('#pl_spotify_status');
  const botao = $('#pl_spotify_form button[type="submit"]');
  if (!link) { toast('Cole o link da playlist do Spotify.', 'warn'); return; }
  if (!activePlaylistId) { toast('Abra uma playlist primeiro.', 'warn'); return; }
  botao.disabled = true;
  try {
    status.textContent = 'Lendo a playlist no Spotify…';
    const {faixas} = await lerPlaylistSpotify(link);
    const r = await adicionarFaixasDoSpotify(activePlaylistId, faixas, status);
    status.textContent = resumoImportacao(r);
    toast(`${r.ok} música(s) adicionada(s)` + (r.falhas.length ? ` · ${r.falhas.length} falha(s)` : ''), r.falhas.length ? 'warn' : 'ok');
    await loadPlaylistTracks(activePlaylistId);
    if (!r.falhas.length) { $('#pl_spotify_form').classList.add('hide'); }
  } catch (err) {
    status.textContent = err.message || 'Não foi possível importar.';
    toast(err.message || 'Não foi possível importar.', 'err');
  } finally { botao.disabled = false; }
}

async function importarSpotifyEmNovaPlaylist() {
  const link = $('#imp_spotify_link').value.trim();
  const status = $('#imp_spotify_st');
  const botao = $('#bimp_spotify');
  if (!link) { toast('Cole o link da playlist do Spotify.', 'warn'); return; }
  botao.disabled = true;
  try {
    status.textContent = 'Lendo a playlist no Spotify…';
    const lida = await lerPlaylistSpotify(link);
    const nome = ($('#imp_spotify_nome').value.trim() || lida.nome || 'Playlist do Spotify').slice(0, 80);
    const criada = await api('/api/playlists', {nome});
    if (!criada.ok || !criada.id) throw new Error(criada.erro || 'Não foi possível criar a playlist.');
    const r = await adicionarFaixasDoSpotify(criada.id, lida.faixas, status);
    status.textContent = `${nome}: ` + resumoImportacao(r);
    toast(`${r.ok} música(s) em "${nome}"` + (r.falhas.length ? ` · ${r.falhas.length} falha(s)` : ''), r.falhas.length ? 'warn' : 'ok');
    $('#imp_spotify_link').value = '';
    $('#imp_spotify_nome').value = '';
    await sincronizar().catch(() => {});
    await loadPlaylists();
    await openPlaylist(criada.id);
  } catch (err) {
    status.textContent = err.message || 'Não foi possível importar.';
    toast(err.message || 'Não foi possível importar.', 'err');
  } finally { botao.disabled = false; }
}

function exportarM3U(nome, itens) {
  if (!itens || !itens.length) { toast('Não há músicas para exportar.', 'warn'); return; }
  const limpo = t => String(t || '').replace(/\s+/g, ' ').trim();
  const linhas = ['#EXTM3U'];
  itens.forEach(f => {
    const dur = Math.max(0, Math.round(Number(f.duracao) || 0));
    const rotulo = [limpo(f.artista), limpo(f.titulo)].filter(Boolean).join(' - ') || 'Faixa';
    const alvo = limpo(f.source_url) || (f.vid ? 'vybe:' + f.vid : '');
    linhas.push(`#EXTINF:${dur},${rotulo}`);
    if (alvo) linhas.push(alvo);
  });
  const texto = linhas.join('\n') + '\n';
  const arq = nome.replace(/[\\/:*?"<>|]+/g, ' ').trim() + '.m3u8';
  if (window.TikMusicFiles) { TikMusicFiles.exportarTexto(arq, 'audio/x-mpegurl', texto); return; }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([texto], {type: 'audio/x-mpegurl'})); a.download = arq; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

async function removerDuplicadosPlaylist() {
  if (!activePlaylistId) { toast('Abra uma playlist primeiro.', 'warn'); return; }
  fecharMenuPlaylist();
  try {
    const r = await api('/api/playlists/' + encodeURIComponent(activePlaylistId) + '/duplicados/remover', {});
    if (!r.ok) throw new Error(r.erro || 'Não foi possível verificar os duplicados.');
    if (!r.removidos) { toast('Nenhum duplicado nesta playlist.'); return; }
    await sincronizar().catch(() => {});
    await loadPlaylistTracks(activePlaylistId);
    toast(`${r.removidos} duplicado(s) removido(s); ${r.restantes} música(s) na playlist.`);
  } catch (e) { toast(e.message || 'Não foi possível remover os duplicados.', 'err'); }
}

let faixaEmEdicao = null;
function abrirEditarFaixa(indice) {
  const t = plTracksAtual[indice], form = $('#track_edit_form');
  if (!t || !form || !t.vid) { toast('Essa faixa não pode ser editada.', 'warn'); return; }
  faixaEmEdicao = {vid: t.vid, indice};
  $('#track_edit_titulo').value = t.titulo || '';
  $('#track_edit_artista').value = t.artista || '';
  form.classList.remove('hide');
  $('#track_edit_titulo').focus();
}
async function salvarEdicaoFaixa() {
  if (!faixaEmEdicao) return;
  const titulo = ($('#track_edit_titulo').value || '').trim();
  const artista = ($('#track_edit_artista').value || '').trim();
  if (!titulo) { toast('Digite o título da música.', 'warn'); $('#track_edit_titulo').focus(); return; }
  const r = await api('/api/faixas/' + encodeURIComponent(faixaEmEdicao.vid), {titulo, artista}, 'PATCH');
  if (!r.ok) throw new Error(r.erro || 'Não foi possível salvar.');
  $('#track_edit_form')?.classList.add('hide');
  faixaEmEdicao = null;
  await loadPlaylistTracks(activePlaylistId);
  if (typeof loadLib === 'function') loadLib().catch(() => {});
  toast('Música atualizada');
}

function exportarLinksSpotify(nome, itens) {
  if (!itens || !itens.length) { toast('Não há músicas para exportar.', 'warn'); return; }
  const limpo = t => String(t || '').replace(/\s+/g, ' ').trim();
  const linhas = itens.map(f => {
    const alvo = encodeURIComponent(limpo(`${f.titulo} ${f.artista || ''}`));
    return `${limpo(f.titulo)} - ${limpo(f.artista)}\thttps://open.spotify.com/search/${alvo}`;
  });
  const texto = `${nome}\n${itens.length} música(s)\n\n` + linhas.join('\n') + '\n';
  const arq = nome.replace(/[\\/:*?"<>|]+/g, ' ').trim() + ' - Spotify.txt';
  if (window.TikMusicFiles) { TikMusicFiles.exportarTexto(arq, 'text/plain', texto); return; }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([texto], {type: 'text/plain'})); a.download = arq; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

function exportarCSV(nome, itens) {
  if (!itens || !itens.length) { toast('Não há músicas para exportar.', 'warn'); return; }
  const csv = 'Track Name,Artist Name(s),Duration (ms)\n' + itens.map(f => [csvCel(f.titulo), csvCel(f.artista), (+f.duracao || 0) * 1000].join(',')).join('\n') + '\n';
  const arq = nome.replace(/[\\/:*?"<>|]+/g, ' ').trim() + '.csv';
  if (window.TikMusicFiles) { TikMusicFiles.exportarTexto(arq, 'text/csv', csv); return; }
  const a = document.createElement('a');   // navegador comum (fora do app Android)
  a.href = URL.createObjectURL(new Blob([csv], {type: 'text/csv'})); a.download = arq; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
/* ----- download MANUAL: só começa quando o usuário clica; o streaming não é afetado ----- */
const sleep = ms => new Promise(r => setTimeout(r, ms));
let savedDownloads = [], autoDownload = localStorage.getItem('tm_auto_download') === '1', spotdlAuto = localStorage.getItem('tm_spotdl_auto') === '1', autoDlCooldown = {}, liveMode = localStorage.getItem('tm_live_mode') === '1';
const PALETTES = {
  spotify:{ac:'#1ed760',ac2:'#1ed760',ok:'#1ed760',onac:'#04150a',acglow:'rgba(30,215,96,.28)'},
  lime:{ac:'#b8f34a',ac2:'#b8f34a',ok:'#b8f34a',onac:'#101a03',acglow:'rgba(184,243,74,.26)'},
  purple:{ac:'#b58cff',ac2:'#b58cff',ok:'#b58cff',onac:'#150a24',acglow:'rgba(181,140,255,.28)'},
  blue:{ac:'#4da6ff',ac2:'#4da6ff',ok:'#4da6ff',onac:'#03121f',acglow:'rgba(77,166,255,.28)'},
  orange:{ac:'#ff8a3d',ac2:'#ff8a3d',ok:'#ff8a3d',onac:'#1c0d02',acglow:'rgba(255,138,61,.28)'},
  pink:{ac:'#ff6bcb',ac2:'#ff6bcb',ok:'#ff6bcb',onac:'#1d0616',acglow:'rgba(255,107,203,.28)'},
  rosa:{ac:'#ff2e93',ac2:'#ff5cae',ok:'#ff2e93',onac:'#101010',acglow:'rgba(255,46,147,.3)'},
  violeta:{ac:'#9d6bff',ac2:'#7c4dff',ok:'#9d6bff',onac:'#0f0724',acglow:'rgba(157,107,255,.28)'},
  turquesa:{ac:'#2fd4c6',ac2:'#22b8ab',ok:'#2fd4c6',onac:'#031715',acglow:'rgba(47,212,198,.26)'},
  menta:{ac:'#6ee7b7',ac2:'#34d399',ok:'#6ee7b7',onac:'#04231a',acglow:'rgba(110,231,183,.26)'},
  red:{ac:'#ff5c5c',ac2:'#ff5c5c',ok:'#ff5c5c',onac:'#101010',acglow:'rgba(255,92,92,.28)'},
  cyan:{ac:'#35d6e8',ac2:'#35d6e8',ok:'#35d6e8',onac:'#03171a',acglow:'rgba(53,214,232,.26)'},
  gold:{ac:'#ffd166',ac2:'#ffd166',ok:'#ffd166',onac:'#1d1403',acglow:'rgba(255,209,102,.26)'},
  coral:{ac:'#ff2e4d',ac2:'#ff5c78',ok:'#3ddc97',onac:'#101010',acglow:'rgba(255,46,77,.32)'},
};
function hexToRgb(hex) {
  const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(String(hex || ''));
  return m ? {r:parseInt(m[1],16),g:parseInt(m[2],16),b:parseInt(m[3],16)} : null;
}
function luminanciaCor({r,g,b}) {
  const linear = v => { v /= 255; return v <= .04045 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); };
  return .2126 * linear(r) + .7152 * linear(g) + .0722 * linear(b);
}
function contrasteCor(a, b) {
  const hi = Math.max(a, b), lo = Math.min(a, b);
  return (hi + .05) / (lo + .05);
}
function aplicarCorPersonalizada(hex) {
  const rgb = hexToRgb(hex);
  if (!rgb) return false;
  const l = luminanciaCor(rgb);
  const branco = contrasteCor(1, l), escuro = contrasteCor(0, l);
  const onac = branco >= escuro ? '#ffffff' : '#101510';
  const glow = `rgba(${rgb.r},${rgb.g},${rgb.b},.24)`;
  const raiz = document.documentElement;
  raiz.style.setProperty('--ac', hex);
  raiz.style.setProperty('--ac2', hex);
  raiz.style.setProperty('--ok', hex);
  raiz.style.setProperty('--onac', onac);
  raiz.style.setProperty('--acglow', glow);
  raiz.style.removeProperty('--acgrad');
  return true;
}
function setCustomAccent(hex) {
  if (!aplicarCorPersonalizada(hex)) return;
  localStorage.setItem('vybe_cor_personalizada', hex.toLowerCase());
  localStorage.setItem('tm_palette', 'custom');
  const select = $('#palette-select'); if (select) select.value = 'custom';
  const color = $('#ap_cor_personalizada'); if (color) color.value = hex;
  renderAppearancePreview();
}
function setPalette(name) {
  if (name === 'custom') {
    const custom = localStorage.getItem('vybe_cor_personalizada') || '#1ed760';
    aplicarCorPersonalizada(custom);
    localStorage.setItem('tm_palette', 'custom');
  } else {
    const p = PALETTES[name] || PALETTES.spotify;
    Object.entries(p).forEach(([k,v]) => document.documentElement.style.setProperty('--' + k, v));
    localStorage.setItem('tm_palette', PALETTES[name] ? name : 'spotify');
  }
  if ($('#palette-select')) $('#palette-select').value = PALETTES[name] || name === 'custom' ? name : 'spotify';
  const picker = $('#ap_cor_personalizada');
  if (picker) picker.value = localStorage.getItem('vybe_cor_personalizada') || '#1ed760';
}
/* ---------- aparência modular: cada eixo pode ser combinado com os demais ---------- */
const APARENCIA = {
  tema: ['escuro', 'roxo', 'oled', 'meia-noite', 'floresta', 'vinho', 'grafite',
         'rosa', 'magenta', 'oceano', 'indigo', 'esmeralda', 'cafe',
         'claro', 'areia', 'lavanda', 'rosa-claro', 'menta'],
  fonte: ['sistema', 'arredondada', 'serifada', 'mono', 'condensada'],
  icones: ['padrao', 'fina', 'grossa'],
  anim: ['completa', 'reduzida', 'desligada'],
  player: ['capa', 'compacto', 'vinil', 'minimal'],
  superficie: ['padrao', 'plana', 'elevada'],
  cantos: ['medio', 'suave', 'arredondado'],
  densidade: ['confortavel', 'compacta', 'espacosa'],
  texto: ['padrao', 'compacto', 'amplo'],
  capas: ['arredondada', 'quadrada', 'circular'],
  botoes: ['padrao', 'contorno', 'solido'],
  barra: ['padrao', 'iconica', 'compacta', 'elevada'],
};
const NAV_NOMES = {fila: 'Início', search: 'Buscar', bib: 'Biblioteca', downloads: 'Downloads', social: 'Social', mais: 'Mais'};
const PALETTE_NOMES = {
  spotify:'Verde VYBE', coral:'Coral', lime:'Lima', menta:'Menta', purple:'Roxo', violeta:'Violeta',
  blue:'Azul', cyan:'Ciano', turquesa:'Turquesa', orange:'Laranja', gold:'Dourado', pink:'Rosa',
  rosa:'Rosa vivo', red:'Vermelho', custom:'Minha cor'
};
const AP_PRESETS = {
  vybe:{nome:'VYBE clássico',palette:'spotify',config:{tema:'escuro',fonte:'sistema',icones:'padrao',anim:'completa',player:'capa',superficie:'padrao',cantos:'medio',densidade:'confortavel',texto:'padrao',capas:'arredondada',botoes:'padrao',barra:'padrao'}},
  oceano:{nome:'Oceano',palette:'cyan',config:{tema:'meia-noite',fonte:'sistema',icones:'fina',anim:'reduzida',player:'capa',superficie:'elevada',cantos:'arredondado',densidade:'confortavel',texto:'padrao',capas:'arredondada',botoes:'contorno',barra:'padrao'}},
  floresta:{nome:'Floresta',palette:'menta',config:{tema:'floresta',fonte:'arredondada',icones:'padrao',anim:'completa',player:'vinil',superficie:'padrao',cantos:'arredondado',densidade:'confortavel',texto:'padrao',capas:'arredondada',botoes:'padrao',barra:'elevada'}},
  lavanda:{nome:'Lavanda',palette:'violeta',config:{tema:'lavanda',fonte:'arredondada',icones:'fina',anim:'reduzida',player:'compacto',superficie:'plana',cantos:'arredondado',densidade:'espacosa',texto:'amplo',capas:'arredondada',botoes:'contorno',barra:'padrao'}},
  areia:{nome:'Areia',palette:'gold',config:{tema:'areia',fonte:'serifada',icones:'fina',anim:'reduzida',player:'minimal',superficie:'plana',cantos:'suave',densidade:'confortavel',texto:'padrao',capas:'quadrada',botoes:'contorno',barra:'compacta'}},
  oled:{nome:'OLED',palette:'lime',config:{tema:'oled',fonte:'sistema',icones:'grossa',anim:'desligada',player:'compacto',superficie:'plana',cantos:'suave',densidade:'compacta',texto:'compacto',capas:'quadrada',botoes:'solido',barra:'iconica'}},
  vinho:{nome:'Vinho',palette:'pink',config:{tema:'vinho',fonte:'serifada',icones:'padrao',anim:'completa',player:'vinil',superficie:'elevada',cantos:'arredondado',densidade:'espacosa',texto:'amplo',capas:'circular',botoes:'padrao',barra:'elevada'}},
  cafe:{nome:'Café',palette:'gold',config:{tema:'cafe',fonte:'condensada',icones:'fina',anim:'reduzida',player:'capa',superficie:'padrao',cantos:'suave',densidade:'confortavel',texto:'padrao',capas:'quadrada',botoes:'contorno',barra:'compacta'}}
};
function apValor(chave) {
  const salvo = localStorage.getItem('vybe_' + chave) || '';
  return APARENCIA[chave].includes(salvo) ? salvo : APARENCIA[chave][0];
}
const TEMAS_CLAROS = new Set(['claro', 'areia', 'lavanda', 'rosa-claro', 'menta']);
function aparenciaAtual() {
  const atual = {};
  Object.keys(APARENCIA).forEach(k => atual[k] = apValor(k));
  atual.palette = localStorage.getItem('tm_palette') || 'spotify';
  atual.customColor = localStorage.getItem('vybe_cor_personalizada') || '#1ed760';
  atual.nav = navOrdem();
  return atual;
}
function renderAppearancePreview() {
  const preview = $('#ap-preview');
  if (!preview) return;
  const atual = aparenciaAtual();
  const temaEl = $('#ap_tema');
  const temaNome = temaEl?.selectedOptions?.[0]?.textContent || atual.tema;
  const corNome = PALETTE_NOMES[atual.palette] || PALETTE_NOMES.spotify;
  const subtitle = $('#ap-preview-subtitle');
  if (subtitle) subtitle.textContent = `${temaNome} · ${corNome} · ${atual.densidade === 'compacta' ? 'compacto' : atual.densidade === 'espacosa' ? 'espaçoso' : 'confortável'}`;
  const title = $('#ap-preview-title');
  if (title) title.textContent = atual.player === 'minimal' ? 'Visual minimalista' : atual.player === 'vinil' ? 'Estilo vinil' : atual.player === 'compacto' ? 'Player compacto' : 'Seu espaço musical';
  Object.entries(AP_PRESETS).forEach(([id,preset]) => {
    const btn = document.querySelector(`[data-ap-preset="${id}"]`);
    if (!btn) return;
    const ativo = preset.palette === atual.palette && Object.entries(preset.config).every(([k,v]) => atual[k] === v);
    btn.classList.toggle('is-active', ativo);
    btn.setAttribute('aria-pressed', ativo ? 'true' : 'false');
  });
}
function aplicarAparencia() {
  const raiz = document.documentElement, vfp = $('#vybe-fullplayer');
  const tema = apValor('tema');
  raiz.dataset.tema = tema;
  raiz.dataset.claro = TEMAS_CLAROS.has(tema) ? '1' : '0';
  raiz.dataset.fonte = apValor('fonte');
  raiz.dataset.icones = apValor('icones');
  raiz.dataset.anim = apValor('anim');
  raiz.dataset.superficie = apValor('superficie');
  raiz.dataset.cantos = apValor('cantos');
  raiz.dataset.densidade = apValor('densidade');
  raiz.dataset.texto = apValor('texto');
  raiz.dataset.capas = apValor('capas');
  raiz.dataset.botoes = apValor('botoes');
  raiz.dataset.barra = apValor('barra');
  raiz.style.colorScheme = TEMAS_CLAROS.has(tema) ? 'light' : 'dark';
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) { const bg = getComputedStyle(raiz).getPropertyValue('--bg').trim(); if (bg) metaTheme.content = bg; }
  if (vfp) {
    [...vfp.classList].filter(c => c.startsWith('estilo-')).forEach(c => vfp.classList.remove(c));
    vfp.classList.add('estilo-' + apValor('player'));
  }
  Object.keys(APARENCIA).forEach(chave => { const el = $('#ap_' + chave); if (el) el.value = apValor(chave); });
  const picker = $('#ap_cor_personalizada'); if (picker) picker.value = localStorage.getItem('vybe_cor_personalizada') || '#1ed760';
  const palette = $('#palette-select'); if (palette) palette.value = localStorage.getItem('tm_palette') || 'spotify';
  renderAppearancePreview();
}
function salvarAparencia(chave, valor) {
  if (!APARENCIA[chave] || !APARENCIA[chave].includes(valor)) return;
  localStorage.setItem('vybe_' + chave, valor);
  aplicarAparencia();
  const status = $('#ap_st'); if (status) status.textContent = 'Preferência aplicada automaticamente.';
}
function aplicarPresetAparencia(id, avisar = true) {
  const preset = AP_PRESETS[id]; if (!preset) return;
  Object.entries(preset.config).forEach(([k,v]) => localStorage.setItem('vybe_' + k, v));
  localStorage.setItem('tm_palette', preset.palette);
  setPalette(preset.palette);
  aplicarAparencia();
  const status = $('#ap_st'); if (status) status.textContent = `${preset.nome} aplicado. Você pode alterar qualquer opção depois.`;
  if (avisar) toast(`${preset.nome} aplicado`);
}
function combosAparenciaSalvas() {
  try {
    const raw = JSON.parse(localStorage.getItem('vybe_appearance_combos') || '{}');
    return raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
  } catch { return {}; }
}
function renderCombosAparencia() {
  const select = $('#ap_combo_select'); if (!select) return;
  const anterior = select.value;
  const combos = combosAparenciaSalvas();
  select.replaceChildren();
  const nomes = Object.keys(combos).slice(0,8);
  const placeholder = document.createElement('option');
  placeholder.value = ''; placeholder.textContent = nomes.length ? 'Escolha um estilo salvo' : 'Nenhuma combinação salva';
  select.appendChild(placeholder);
  nomes.forEach(nome => { const opt = document.createElement('option'); opt.value = nome; opt.textContent = nome; select.appendChild(opt); });
  if (nomes.includes(anterior)) select.value = anterior;
}
function salvarComboAparencia() {
  const campo = $('#ap_combo_nome');
  const nome = (campo?.value || '').trim().replace(/\s+/g, ' ').slice(0,24);
  if (!nome) { toast('Digite um nome para a combinação.', 'warn'); campo?.focus(); return; }
  if (['__proto__', 'prototype', 'constructor'].includes(nome.toLowerCase())) { toast('Escolha outro nome para a combinação.', 'warn'); return; }
  const combos = combosAparenciaSalvas();
  if (!Object.prototype.hasOwnProperty.call(combos, nome) && Object.keys(combos).length >= 8) {
    toast('Você já salvou 8 estilos. Exclua um para adicionar outro.', 'warn'); return;
  }
  combos[nome] = aparenciaAtual();
  try {
    localStorage.setItem('vybe_appearance_combos', JSON.stringify(combos));
    renderCombosAparencia();
    const select = $('#ap_combo_select'); if (select) select.value = nome;
    if (campo) campo.value = '';
    toast(`Estilo “${nome}” salvo neste aparelho`);
  } catch { toast('Não foi possível salvar a combinação neste aparelho.', 'warn'); }
}
function aplicarComboAparencia() {
  const nome = $('#ap_combo_select')?.value;
  const combo = nome ? combosAparenciaSalvas()[nome] : null;
  if (!combo) { toast('Escolha uma combinação salva.', 'warn'); return; }
  Object.keys(APARENCIA).forEach(k => {
    const valor = combo[k];
    if (APARENCIA[k].includes(valor)) localStorage.setItem('vybe_' + k, valor);
  });
  if (Array.isArray(combo.nav) && combo.nav.length === Object.keys(NAV_NOMES).length && Object.keys(NAV_NOMES).every(k => combo.nav.includes(k))) {
    localStorage.setItem('vybe_nav', JSON.stringify(combo.nav));
  }
  const palette = (PALETTES[combo.palette] || combo.palette === 'custom') ? combo.palette : 'spotify';
  if (combo.customColor && /^#[0-9a-f]{6}$/i.test(combo.customColor)) localStorage.setItem('vybe_cor_personalizada', combo.customColor);
  setPalette(palette);
  aplicarAparencia(); aplicarNav();
  toast(`Estilo “${nome}” aplicado`);
}
function excluirComboAparencia() {
  const select = $('#ap_combo_select'), nome = select?.value;
  if (!nome) { toast('Escolha um estilo para excluir.', 'warn'); return; }
  const combos = combosAparenciaSalvas(); delete combos[nome];
  localStorage.setItem('vybe_appearance_combos', JSON.stringify(combos));
  renderCombosAparencia();
  toast(`Estilo “${nome}” excluído`);
}
function navOrdem() {
  const nomes = Object.keys(NAV_NOMES);
  try {
    const salvo = JSON.parse(localStorage.getItem('vybe_nav') || 'null');
    if (Array.isArray(salvo) && salvo.length === nomes.length && nomes.every(k => salvo.includes(k))) return salvo;
  } catch {}
  return nomes;
}
function aplicarNav() {
  const ordem = navOrdem(), barra = $('.tabs');
  if (barra) ordem.forEach(k => { const b = barra.querySelector('[data-tab="' + k + '"]'); if (b) barra.appendChild(b); });
  const caixa = $('#ap_nav');
  if (!caixa) return;
  caixa.innerHTML = ordem.map((k, i) => '<div class="ap-nav-row"><b>' + NAV_NOMES[k] + '</b><span>'
    + '<button type="button" data-nav-subir="' + k + '"' + (i === 0 ? ' disabled' : '') + ' aria-label="Mover ' + NAV_NOMES[k] + ' para cima">▲</button>'
    + '<button type="button" data-nav-descer="' + k + '"' + (i === ordem.length - 1 ? ' disabled' : '') + ' aria-label="Mover ' + NAV_NOMES[k] + ' para baixo">▼</button>'
    + '</span></div>').join('');
}
function moverNav(chave, passo) {
  const ordem = navOrdem(), i = ordem.indexOf(chave), j = i + passo;
  if (i < 0 || j < 0 || j >= ordem.length) return;
  [ordem[i], ordem[j]] = [ordem[j], ordem[i]];
  localStorage.setItem('vybe_nav', JSON.stringify(ordem));
  aplicarNav();
}
function restaurarAparencia() {
  Object.keys(APARENCIA).forEach(k => localStorage.removeItem('vybe_' + k));
  localStorage.removeItem('vybe_nav');
  localStorage.removeItem('vybe_cor_personalizada');
  setPalette('spotify');
  aplicarAparencia(); aplicarNav();
  const st = $('#ap_st'); if (st) st.textContent = 'Padrão restaurado';
  toast('Aparência restaurada');
}
Object.keys(APARENCIA).forEach(chave => $('#ap_' + chave)?.addEventListener('change', e => salvarAparencia(chave, e.target.value)));
$$('[data-ap-preset]').forEach(btn => btn.addEventListener('click', () => aplicarPresetAparencia(btn.dataset.apPreset)));
$('#ap_combo_save')?.addEventListener('click', salvarComboAparencia);
$('#ap_combo_apply')?.addEventListener('click', aplicarComboAparencia);
$('#ap_combo_delete')?.addEventListener('click', excluirComboAparencia);
$('#ap_combo_nome')?.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); salvarComboAparencia(); } });
$('#ap_reset')?.addEventListener('click', restaurarAparencia);
$('#ap_nav')?.addEventListener('click', e => {
  const subir = e.target.closest('[data-nav-subir]'), descer = e.target.closest('[data-nav-descer]');
  if (subir) moverNav(subir.dataset.navSubir, -1);
  else if (descer) moverNav(descer.dataset.navDescer, 1);
});
function applyLiveMode(){const on=liveMode;$$('[data-live]').forEach(x=>x.classList.toggle('live-hidden',!on));['live-settings','live-requests','live-moderation'].forEach(id=>$('#'+id)?.classList.toggle('live-hidden',!on));if(!on&&(['chat','ov'].includes(document.querySelector('.tabs button.on')?.dataset.tab))){document.querySelector('[data-tab="fila"]')?.click();}$('#live-mode').checked=on;}
const MIXES={
 anime:{nome:'Mix Anime',desc:'Playlist por estilo: trilhas, openings e músicas de anime',terms:['anime','opening','ending','chainsaw man','naruto','one piece','bleach','jujutsu','demon slayer','attack on titan','shingeki','akira','enygma','ado','yoasobi','lisa','aimer','kana boon','eve','kenshi yonezu','hitorie','king gnu']},
 rock:{nome:'Mix Rock',desc:'Playlist por estilo: rock',terms:['rock','metal','punk','alternative','linkin park','nirvana','metallica','acdc','guns n roses','queen','foo fighters','green day','system of a down','slipknot','evanescence']},
 rap:{nome:'Mix Rap',desc:'Playlist por estilo: rap, hip-hop e trap',terms:['rap','hip hop','hip-hop','trap','eminem','drake','kendrick','tupac','50 cent','racionais','7 minutoz','hungria','sid','baco','matuê','matue','teto','l7']},
 pop:{nome:'Mix Pop',desc:'Playlist por estilo: pop',terms:['pop','pop music','taylor swift','dua lipa','ariana','billie eilish','lady gaga','the weeknd','bruno mars','justin bieber','shawn mendes','katy perry']},
 relax:{nome:'Mix Relax',desc:'Playlist por estilo: lo-fi, chill e acústico',terms:['lofi','lo-fi','chill','relax','acoustic','acústico','ambient','piano','sleep','calm','study','jazz','bossa','instrumental']},
 gaming:{nome:'Mix Gaming',desc:'Playlist por estilo: trilhas de games e eletrônica',terms:['game','gaming','ost','soundtrack','trilha sonora','electronic','eletrônica','synthwave','remix','minecraft','undertale','zelda','sonic','final fantasy','genshin','cyberpunk']}
};
function mixMatches(style,track){const terms=MIXES[style]?.terms||[];const text=((track.titulo||'')+' '+(track.artista||'')).toLowerCase();return terms.some(term=>text.includes(term));}
async function createStyleMix(style){
 const template=MIXES[style];if(!template)return;
 const allTracks=await api('/api/biblioteca?filtro=todas');
 const candidates=(Array.isArray(allTracks)?allTracks:lib).filter(t=>mixMatches(style,t));
 if(!candidates.length){toast('Não encontrei músicas desse estilo na sua biblioteca. Adicione músicas relacionadas e tente novamente.','warn');return;}
 const title=template.nome+' ('+new Date().toLocaleDateString('pt-BR')+')';
 const created=await api('/api/playlists',{nome:title,descricao:template.desc});if(!created.ok||!created.id)throw new Error(created.erro||'Falha ao criar mix.');
 let added=0;for(const track of candidates.slice(0,50)){const r=await api('/api/playlists/'+encodeURIComponent(created.id)+'/tracks',{id:track.id});if(r.ok)added++;}
 if(!added){await api('/api/playlists/'+encodeURIComponent(created.id),undefined,'DELETE').catch(()=>{});throw new Error('Não foi possível adicionar faixas ao mix.');}
 await sincronizar().catch(()=>{});await loadPlaylists();$('#pl-create-form')?.classList.add('hide');$('#mixes-card').style.display='none';$('[data-mixes-toggle]')?.setAttribute('aria-expanded','false');const mixState=$('.mixes-disclosure-state');if(mixState)mixState.textContent='Mostrar';toast(`Mix criado com ${added} música(s)!`);
}
async function updatePlaylistCover(id,dataUrl){const r=await api('/api/playlists/'+encodeURIComponent(id),{cover_url:dataUrl},'PUT');if(!r.ok)throw new Error(r.erro||'Não foi possível salvar a capa.');await sincronizar().catch(()=>{});await loadPlaylists();toast('Capa atualizada');}
let homeRecentes = [], homePlaylists = [];
const DL_PAGINA = 12;
let dlMostrados = DL_PAGINA, dlConfirmarEm = 0;

function dlTamanho(b) {
  const n = Number(b) || 0;
  if (!n) return '';
  return n >= 1048576 ? (n / 1048576).toFixed(1).replace('.', ',') + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';
}

function dlLinha(f) {
  const tam = dlTamanho(f.bytes);
  const licenca = f.provedor
    ? ` · <a class="dl-lic" href="${esc(f.fonte_url || f.licenca_url || '#')}" target="_blank" rel="noopener">${esc(f.licenca_nome || 'licença')}</a>`
    : '';
  return `<article class="mc download-row" data-vid="${esc(f.id)}">${cover(f.id, 's')}
    <div class="mc-b"><b class="mc-t" title="${esc(f.titulo)}">${esc(f.titulo)}</b><span class="mc-a">${esc(f.artista || 'Artista desconhecido')}${tam ? ' · ' + tam : ''}${licenca}</span></div>
    <div class="mc-x"><button class="ib" data-dlplay="${esc(f.id)}" aria-label="Reproduzir download">${ic('play', 'f')}</button><button class="ib" data-dldel="${esc(f.id)}" aria-label="Excluir download">${ic('trash')}</button></div></article>`;
}

function dlRender() {
  const lista = savedDownloads.slice(0, dlMostrados);
  const total = savedDownloads.reduce((s, f) => s + (Number(f.bytes) || 0), 0);
  $('#downloads-list').innerHTML = lista.length
    ? lista.map(dlLinha).join('')
    : empty('download', 'Nenhum download', 'Baixe músicas pela busca ou pela fila para ouvir offline.');
  const restam = savedDownloads.length - lista.length;
  $('#downloads-more-wrap').classList.toggle('hide', restam <= 0);
  $('#downloads-more').textContent = `Mostrar mais (${lista.length} de ${savedDownloads.length})`;
  $('#downloads-summary').textContent = savedDownloads.length
    ? `${savedDownloads.length} ${savedDownloads.length === 1 ? 'música' : 'músicas'}${total ? ' · ' + dlTamanho(total) : ''}`
    : 'Nenhuma música salva';
  $('#downloads-delete-all').disabled = !savedDownloads.length;
}


const PALETAS_PLAYLIST = ['mint', 'violet', 'blue', 'amber', 'rose', 'teal'];

function cartaoPrateleira(f) {
  return `<article class="mc" data-vid="${esc(f.id)}">${cover(f.id, 'w')}
    <div class="mc-b"><b class="mc-t" title="${esc(f.titulo)}">${esc(f.titulo)}</b><span class="mc-a">${esc(f.artista || 'Artista desconhecido')}</span></div>
    <div class="mc-x"><button class="ib add" data-dl="${esc(f.id)}" aria-label="Baixar">${ic('download')}</button></div></article>`;
}

function cartaoPlaylist(p, i) {
  const capa = p.cover_url
    ? `<img class="playlist-cover-image" src="${esc(p.cover_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : ic('disc');
  return `<article class="mc" data-plsel="${esc(p.id)}"><div class="cv w"><div class="playlist-cover ${PALETAS_PLAYLIST[i % PALETAS_PLAYLIST.length]}" style="width:100%;height:100%;border-radius:0">${capa}</div></div>
    <div class="mc-b"><b class="mc-t">${esc(p.nome)}</b><span class="mc-a">Playlist · ${Number(p.track_count || 0)} ${Number(p.track_count || 0) === 1 ? 'música' : 'músicas'}</span></div></article>`;
}

function renderHomeDate() {
  const data = $('#home-date');
  if (data) data.textContent = new Intl.DateTimeFormat('pt-BR', {
    weekday: 'short', day: 'numeric', month: 'short'
  }).format(new Date()).replace('.', '');
}

function renderHomeInteligente() {
  const titulo = $('#home-smart-title');
  if (!titulo) return;
  const recomendada = recommendations[0] || null;
  const retomada = homeRecentes[0] || null;
  const faixa = recomendada || retomada;
  const kicker = $('#home-smart-kicker');
  const descricao = $('#home-smart-desc');
  const motivo = $('#home-smart-reason');
  const arte = $('#home-smart-art');
  const hero = $('#tab-fila .home-hero');
  const ouvir = $('#home-smart-play');
  const mais = $('#home-smart-more');
  const autoEstado = $('#home-auto-state');
  if (autoEstado) {
    const modoEfetivo = recommendations[0]?.modo;
    const nomesModo = {familiar:'priorizando o que você já gosta', equilibrado:'equilibrando familiaridade e novidades', explorar:'ampliando suas descobertas'};
    autoEstado.textContent = S?.autoplay
      ? (recoPrefs.modo === 'automatico' && modoEfetivo
          ? `Automático · ${nomesModo[modoEfetivo] || 'aprendendo seus hábitos'} · fila se renova` 
          : 'Rádio inteligente ativa · fila se renova automaticamente')
      : 'Rádio automática pausada · ative a reprodução automática';
  }

  if (faixa) {
    if (kicker) kicker.innerHTML = `<i></i> ${recomendada ? 'SELEÇÃO INTELIGENTE · FEITA PARA VOCÊ' : 'CONTINUE DE ONDE PAROU'}`;
    titulo.textContent = faixa.titulo || 'Sua próxima música';
    if (descricao) descricao.textContent = faixa.artista || 'Artista desconhecido';
    if (motivo) motivo.textContent = recomendada
      ? (faixa.motivo || 'Selecionada com base no que você costuma ouvir.')
      : 'Sua última faixa ouvida. Continue de onde parou.';
    if (hero) hero.classList.add('has-featured-cover');
    if (arte) {
      arte.classList.add('has-cover');
      arte.innerHTML = cover(faixa.id, 'home-smart-cover');
    }
    if (ouvir) {
      ouvir.disabled = !faixa.id;
      ouvir.dataset.homeplay = String(faixa.id || '');
      ouvir.innerHTML = `${ic('play','f')}<span>${recomendada ? 'Ouvir seleção' : 'Continuar ouvindo'}</span>`;
    }
    if (mais) mais.textContent = 'Ver sugestões';
  } else {
    if (kicker) kicker.innerHTML = '<i></i> VYBE · APRENDIZADO AUTOMÁTICO';
    titulo.textContent = 'Sua próxima descoberta começa aqui';
    if (descricao) descricao.textContent = 'Ouça algumas músicas e o VYBE vai aprender seu gosto.';
    if (motivo) motivo.textContent = 'Cada reprodução, favorito e música concluída ajuda a personalizar a próxima seleção.';
    if (hero) hero.classList.remove('has-featured-cover');
    if (arte) {
      arte.classList.remove('has-cover');
      arte.innerHTML = '<span class="home-hero-orbit home-hero-orbit-a"></span><span class="home-hero-orbit home-hero-orbit-b"></span><span class="home-hero-disc"><svg class="ic"><use href="#i-disc"/></svg></span><span class="home-hero-bars"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></span>';
    }
    if (ouvir) {
      ouvir.disabled = true;
      ouvir.removeAttribute('data-homeplay');
      ouvir.innerHTML = `${ic('play','f')}<span>Ouvir seleção</span>`;
    }
    if (mais) mais.textContent = 'Explorar músicas';
  }

  $$('[data-home-mode]').forEach(b => {
    const ativo = b.dataset.homeMode === (recoPrefs.modo || 'automatico');
    b.classList.toggle('on', ativo);
    b.setAttribute('aria-pressed', String(ativo));
  });
  const queue = $('#home-reco-queue');
  if (queue) queue.disabled = !recommendations.length;
}

function renderRecommendationCard(f, i) {
  return `<article class="mc reco-item" data-vid="${esc(f.id)}" title="${esc(f.motivo || '')}">
    ${cover(f.id,'w')}
    <div class="mc-b"><b class="mc-t" title="${esc(f.titulo)}">${esc(f.titulo)}</b><span class="mc-a">${esc(f.artista || '')}</span>
      ${f.motivo ? `<span class="mc-why">${ic('sparkles')}<span>${esc(f.motivo)}</span></span>` : ''}
      <div class="mc-m">${f.duracao ? `<span class="chip">${ic('clock')}${fmt(f.duracao)}</span>` : ''}</div>
    </div>
    <div class="mc-x"><button class="ib add" data-recadd="${i}" aria-label="Adicionar à fila">${ic('plus')}</button><button class="ib" data-recomais="${i}" aria-label="Mais como esta" title="Mais como esta">${ic('heart')}</button><button class="ib" data-reconao="${i}" aria-label="Não recomendar esta música" title="Não recomendar">${ic('minus')}</button></div>
  </article>`;
}

function descobertaCard(f, i) {
  return `<article class="mc reco-item" data-vid="${esc(f.id)}" title="${esc(f.motivo || '')}">
    ${cover(f.id,'w')}
    <div class="mc-b"><b class="mc-t" title="${esc(f.titulo)}">${esc(f.titulo)}</b><span class="mc-a">${esc(f.artista || '')}</span>
      ${f.motivo ? `<span class="mc-why">${ic('sparkles')}<span>${esc(f.motivo)}</span></span>` : ''}
      <div class="mc-m">${f.duracao ? `<span class="chip">${ic('clock')}${fmt(f.duracao)}</span>` : ''}</div>
    </div>
    <div class="mc-x"><button class="ib add" data-descadd="${i}" aria-label="Adicionar descoberta à fila">${ic('plus')}</button><button class="ib" data-desconao="${i}" aria-label="Dispensar descoberta" title="Não mostrar">${ic('minus')}</button></div>
  </article>`;
}

function renderRecommendations() {
  const box = $('#recommendations');
  if (box) {
    box.classList.toggle('vazio', !recommendations.length);
    box.innerHTML = recommendations.length
      ? recommendations.map(renderRecommendationCard).join('')
      : empty('disc', 'Aprendendo seu gosto', 'Ouça músicas, favorite faixas ou crie playlists para personalizar sua seleção.');
  }
  renderColdStart();
  renderHomeInteligente();
}

let recoCarregando = false, recoUltimaAtualizacao = 0, descUltimaAtualizacao = 0;
async function loadRecommendations(forcar = false) {
  if (recoCarregando) return;
  if (!forcar && Date.now() - recoUltimaAtualizacao < 45000 && recommendations.length) {
    renderRecommendations();
    return;
  }
  recoCarregando = true;
  const box = $('#recommendations');
  try {
    if (box && !recommendations.length) box.innerHTML = '<div class="empty"><b>Aprendendo com seu histórico…</b></div>';
    const resposta = await api('/api/recomendacoes?superficie=inicio&limite=12');
    recommendations = Array.isArray(resposta) ? resposta : [];
    recoUltimaAtualizacao = Date.now();
    renderRecommendations();
  } catch (e) {
    if (box) box.innerHTML = empty('disc', 'Recomendações indisponíveis', 'O VYBE tentará atualizar novamente quando a conexão voltar.');
    recommendations = [];
    renderHomeInteligente();
  } finally {
    recoCarregando = false;
  }
}

function renderDescobertas() {
  const box = $('#descobertas');
  if (!box) return;
  box.classList.toggle('vazio', !descobertas.length);
  box.innerHTML = descobertas.length
    ? descobertas.map(descobertaCard).join('')
    : empty('sparkles', 'Novas descobertas aparecem aqui', 'O VYBE procura artistas e músicas relacionados ao que você gosta.');
}

async function loadDescobertas(forcar = false) {
  const box = $('#descobertas');
  if (recoPrefs && recoPrefs.incluir_descobertas === false) {
    descobertas = [];
    renderDescobertas();
    descUltimaAtualizacao = Date.now();
    return;
  }
  if (!forcar && Date.now() - descUltimaAtualizacao < 300000 && descobertas.length) {
    renderDescobertas();
    return;
  }
  try {
    if (box && !descobertas.length) box.innerHTML = '<div class="empty"><b>Procurando músicas fora da biblioteca…</b></div>';
    const resposta = await api('/api/descobertas?limite=8' + (forcar ? '&forcar=1' : ''));
    descobertas = Array.isArray(resposta) ? resposta : [];
    descUltimaAtualizacao = Date.now();
    renderDescobertas();
  } catch {
    descobertas = [];
    if (box) box.innerHTML = empty('sparkles', 'Descobertas indisponíveis', 'Tente novamente quando o catálogo estiver acessível.');
  }
}

let recoPrefs = {modo:'automatico', diversidade:'media', incluir_descobertas:true, banidos:[], sementes:[]};
let recoColdBusca = 0;

function renderColdStart() {
  const sec = $('#reco-cold');
  if (!sec) return;
  const apenasPopulares = recommendations.length > 0 && recommendations.every(f => f.cold_start === true);
  sec.classList.toggle('hide', (recommendations.length > 0 && !apenasPopulares) || (recoPrefs.sementes || []).length >= 3);
  const box = $('#reco-cold-chips');
  if (box) box.innerHTML = (recoPrefs.sementes || []).map(n => `<button type="button" class="reco-chip" data-recocoldsem="${esc(n)}" title="Remover">${ic('check')}<span>${esc(n)}</span></button>`).join('');
}

function renderBanidos() {
  const box = $('#reco-banidos');
  if (!box) return;
  const lista = recoPrefs.banidos || [];
  box.innerHTML = lista.length
    ? lista.map(n => `<button type="button" class="reco-chip" data-recoban="${esc(n)}" title="Liberar artista">${ic('minus')}<span>${esc(n)}</span></button>`).join('')
    : '<span class="mut g">Nenhum artista ocultado.</span>';
}

async function loadRecoPrefs() {
  try { recoPrefs = await api('/api/recomendacoes/preferencias'); }
  catch { return; }
  const modo = $('#reco_modo'); if (modo) modo.value = recoPrefs.modo || 'automatico';
  const diversidade = $('#reco_diversidade'); if (diversidade) diversidade.value = recoPrefs.diversidade || 'media';
  const descobertasOn = $('#reco_descobertas'); if (descobertasOn) descobertasOn.checked = !!recoPrefs.incluir_descobertas;
  renderBanidos(); renderColdStart(); renderHomeInteligente();
}

async function salvarRecoPrefs(patch) {
  try {
    recoPrefs = await api('/api/recomendacoes/preferencias', patch, 'PUT');
    const status = $('#reco_st'); if (status) status.textContent = 'Preferências salvas.';
    renderBanidos(); renderColdStart();
    recoUltimaAtualizacao = 0; descUltimaAtualizacao = 0;
    await loadRecommendations(true);
    await loadDescobertas(true);
    renderHomeInteligente();
    toast('Personalização atualizada');
  } catch (e) {
    toast(e.message || 'Não foi possível salvar as preferências.', 'warn');
  }
}

async function recoFeedback(vid, acao, artista) {
  return api('/api/recomendacoes/feedback', {vid:vid || '', acao, artista:artista || ''});
}

async function buscarSementes(termo) {
  const box = $('#reco-cold-sug');
  if (!box) return;
  const texto = (termo || '').trim();
  if (texto.length < 2) { box.innerHTML = ''; return; }
  const marca = ++recoColdBusca;
  try {
    const achados = await api('/api/catalogo/buscar', {tipo:'artist', q:texto});
    if (marca !== recoColdBusca) return;
    box.innerHTML = (achados || []).slice(0, 5).map(a => `<button type="button" class="reco-chip" data-recocoldadd="${esc(a.titulo)}">${ic('plus')}<span>${esc(a.titulo)}</span></button>`).join('');
  } catch { if (marca === recoColdBusca) box.innerHTML = ''; }
}

async function adicionarSemente(nome) {
  const atual = (recoPrefs.sementes || []).slice();
  if (!nome || atual.length >= 3 || atual.includes(nome)) return;
  atual.push(nome);
  await salvarRecoPrefs({sementes:atual});
  const box = $('#reco-cold-sug'); if (box) box.innerHTML = '';
  const campo = $('#reco-cold-q'); if (campo) campo.value = '';
}

async function enfileirarSelecaoPersonalizada(botao) {
  if (!recommendations.length) { toast('Ainda não há músicas suficientes para montar a seleção.', 'warn'); return; }
  if (botao) botao.disabled = true;
  let adicionadas = 0;
  try {
    for (const faixa of recommendations.slice(0, 10)) {
      const r = await api('/api/add', {id:faixa.id, titulo:faixa.titulo, artista:faixa.artista, duracao:faixa.duracao});
      if (r && r.ok) adicionadas++;
    }
    toast(adicionadas ? `${adicionadas} músicas personalizadas adicionadas à fila.` : 'As músicas sugeridas já estão na fila.');
    await refresh();
  } catch (e) {
    toast(e.message || 'Não foi possível montar a seleção.', 'err');
  } finally {
    if (botao) botao.disabled = false;
  }
}

async function loadHomeShelves() {
  const h = new Date().getHours();
  const titulo = $('#home-greet');
  if (titulo) titulo.textContent = h < 12 ? 'Bom dia' : h < 18 ? 'Boa tarde' : 'Boa noite';
  renderHomeDate();
  try { homeRecentes = await api('/api/biblioteca?filtro=historico&q='); }
  catch { homeRecentes = []; }
  try { homePlaylists = await api('/api/playlists'); }
  catch { homePlaylists = []; }
  const recentes = Array.isArray(homeRecentes) ? homeRecentes : [];
  const playlists = Array.isArray(homePlaylists) ? homePlaylists : [];
  const shelfRecentes = $('#shelf-recentes'), shelfPlaylists = $('#shelf-playlists');
  if (shelfRecentes) {
    shelfRecentes.innerHTML = recentes.length ? recentes.slice(0, 10).map(cartaoPrateleira).join('')
      : empty('clock', 'Nada por aqui ainda', 'As músicas que você tocar aparecem nesta prateleira.');
    shelfRecentes.classList.toggle('vazio', !recentes.length);
  }
  if (shelfPlaylists) {
    shelfPlaylists.innerHTML = playlists.length ? playlists.slice(0, 10).map(cartaoPlaylist).join('')
      : empty('list', 'Sem playlists', 'Crie uma playlist na sua biblioteca.');
    shelfPlaylists.classList.toggle('vazio', !playlists.length);
  }
  const atalhos = [
    ...playlists.slice(0, 3).map((p, i) => `<button type="button" class="home-tile" data-plsel="${esc(p.id)}"><span class="cv s">${p.cover_url ? `<img src="${esc(p.cover_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ic('disc')}</span><span class="ht-t">${esc(p.nome)}</span><span class="ht-play">${ic('play','f')}</span></button>`),
    ...recentes.slice(0, 3).map(f => `<article class="home-tile" data-vid="${esc(f.id)}"><span class="cv s"><img src="${thumb(f.id)}" alt="" loading="lazy" referrerpolicy="no-referrer"></span><span class="ht-t">${esc(f.titulo)}</span><span class="ht-play">${ic('play','f')}</span></article>`)
  ];
  const shortcuts = $('#home-shortcuts');
  if (shortcuts) {
    shortcuts.innerHTML = atalhos.length ? atalhos.slice(0, 6).join('') : '';
    shortcuts.classList.toggle('hide', !atalhos.length);
  }
  renderHomeInteligente();
}

// Verificação da pasta de downloads (1.9.2): mostra o que sobrou de transferência
// interrompida e só apaga isso — download íntegro nunca é tocado.
async function verificarDownloads() {
  const btn = $('#downloads-verificar'), caixa = $('#downloads-check');
  const txt = $('#downloads-check-txt'), limpar = $('#downloads-limpar-lixo');
  btn.disabled = true;
  try {
    const r = await api('/api/downloads/integridade');
    if (!r || r.ok === false) throw new Error((r && r.erro) || 'Não foi possível verificar');
    const p = r.problemas || {};
    caixa.classList.remove('hide');
    if (!r.total) {
      txt.textContent = `Tudo certo: ${r.integros} ${r.integros === 1 ? 'arquivo íntegro' : 'arquivos íntegros'}.`;
      limpar.classList.add('hide');
      return;
    }
    const partes = [];
    if (p.sem_audio?.length) partes.push(`${p.sem_audio.length} sem áudio`);
    if (p.sem_metadado?.length) partes.push(`${p.sem_metadado.length} sem dados`);
    if (p.parcial?.length) partes.push(`${p.parcial.length} interrompido${p.parcial.length > 1 ? 's' : ''}`);
    if (p.uid_orfao?.length) partes.push(`${p.uid_orfao.length} sem dono`);
    txt.textContent = `${r.total} resto${r.total > 1 ? 's' : ''} de download: ${partes.join(', ')}.`;
    limpar.classList.remove('hide');
  } catch (e) {
    caixa.classList.remove('hide');
    txt.textContent = e.message || 'Não foi possível verificar';
    limpar.classList.add('hide');
  } finally {
    btn.disabled = false;
  }
}

/* ----- 2.0: espaço usado, backup da coleção e tempo de escuta ----- */
async function loadEspaco() {
  const total = $('#espaco-total'), barras = $('#espaco-barras');
  const artistas = $('#espaco-artistas'), maiores = $('#espaco-maiores');
  if (!total) return;
  try {
    const r = await api('/api/downloads/espaco');
    if (!r || r.ok === false) throw new Error((r && r.erro) || 'Não foi possível calcular o espaço usado');
    total.textContent = r.faixas
      ? `${fmtBytes(r.total_bytes)} em ${r.faixas} ${r.faixas === 1 ? 'música baixada' : 'músicas baixadas'}.`
      : 'Nenhuma música baixada ainda.';
    const maior = Math.max(1, ...(r.por_provedor || []).map(x => x.bytes));
    barras.innerHTML = (r.por_provedor || []).map(x => `
      <div class="espaco-linha">
        <span class="espaco-nome">${esc(x.rotulo)}</span>
        <span class="espaco-barra"><i style="width:${Math.max(2, Math.round(x.bytes / maior * 100))}%"></i></span>
        <span class="espaco-valor">${fmtBytes(x.bytes)}</span>
      </div>`).join('');
    const top = (r.por_artista || []).slice(0, 3);
    artistas.textContent = top.length
      ? 'Mais espaço: ' + top.map(a => `${a.artista} (${fmtBytes(a.bytes)})`).join(' · ') : '';
    const resumo = $('#downloads-cache-summary');
    if (resumo) resumo.textContent = r.faixas
      ? `Downloads privados do app: ${r.faixas} arquivo(s), ${fmtBytes(r.total_bytes)}.`
      : 'Downloads privados do app: nenhum arquivo guardado.';
    maiores.innerHTML = (r.maiores || []).slice(0, 5).map(m => `
      <div class="espaco-arquivo">
        <span class="espaco-nome">${esc(m.titulo)}<small class="gd">${esc(m.artista)} · ${fmtBytes(m.bytes)}</small></span>
        <button type="button" class="link-btn danger" data-dldel="${esc(m.id)}">Apagar</button>
      </div>`).join('');
  } catch (e) {
    total.textContent = e.message || 'Não foi possível calcular o espaço usado.';
    const resumo = $('#downloads-cache-summary');
    if (resumo) resumo.textContent = 'Downloads privados do app: não foi possível conferir agora.';
    barras.innerHTML = '';
  }
}

async function loadBackups() {
  const lista = $('#backup-lista');
  if (!lista) return;
  try {
    const r = await api('/api/backups');
    const itens = (r && r.itens) || [];
    lista.innerHTML = itens.map(b => `
      <div class="backup-item">
        <span class="espaco-nome">${esc(b.nome)}<small class="gd">${fmtBytes(b.bytes)}</small></span>
        <button type="button" class="link-btn" data-backup-restaurar="${esc(b.nome)}">Restaurar</button>
      </div>`).join('');
  } catch { lista.innerHTML = ''; }
}

async function criarBackup() {
  const btn = $('#backup-criar'), status = $('#backup-status');
  btn.disabled = true;
  try {
    const r = await api('/api/backup', {});
    if (!r || r.ok === false) throw new Error((r && r.erro) || 'Não foi possível criar o backup');
    const s = r.resumo || {};
    status.textContent = `Backup ${r.nome} criado: ${s.playlists || 0} playlist(s), ${s.faixas || 0} faixa(s) em playlists, `
      + `${s.favoritas || 0} favorita(s), ${s.historico || 0} do histórico.`;
    toast('Backup criado');
    await loadBackups();
  } catch (e) {
    status.textContent = e.message || 'Não foi possível criar o backup';
  } finally {
    btn.disabled = false;
  }
}

async function restaurarBackup(dados, rotulo) {
  const status = $('#backup-status');
  const r = await api('/api/backup/restaurar', dados);
  if (!r || r.ok === false) throw new Error((r && r.erro) || 'Não foi possível restaurar');
  status.textContent = `Restaurado${rotulo ? ' de ' + rotulo : ''}: ${r.playlists} playlist(s) nova(s), `
    + `${r.faixas} faixa(s) em playlists, ${r.favoritas} favorita(s), ${r.historico} do histórico.`;
  toast('Backup restaurado');
  await loadBackups();
}

$('#backup-criar')?.addEventListener('click', criarBackup);
$('#backup-escolher')?.addEventListener('click', () => $('#backup-arquivo').click());
$('#backup-arquivo')?.addEventListener('change', async (ev) => {
  const arq = ev.target.files && ev.target.files[0];
  if (!arq) return;
  try {
    if (arq.size > 20 * 1048576) throw new Error('Arquivo grande demais para um backup.');
    const dados = JSON.parse(await arq.text());
    await restaurarBackup({ dados }, arq.name);
  } catch (e) {
    $('#backup-status').textContent = e.message || 'Arquivo de backup inválido.';
  } finally {
    ev.target.value = '';
  }
});
$('#backup-lista')?.addEventListener('click', async (ev) => {
  const b = ev.target.closest('[data-backup-restaurar]');
  if (!b) return;
  b.disabled = true;
  try {
    await restaurarBackup({ arquivo: b.dataset.backupRestaurar }, b.dataset.backupRestaurar);
  } catch (e) {
    $('#backup-status').textContent = e.message || 'Não foi possível restaurar';
  } finally {
    b.disabled = false;
  }
});

async function iniciarRadio(indice) {
  const f = lib[indice];
  if (!f) { toast('Escolha uma música para começar a rádio.', 'warn'); return; }
  try {
    const artista = (f.artista || '').trim();
    const consulta = '/api/radio?limite=12&vid=' + encodeURIComponent(f.id)
      + (artista ? '&artista=' + encodeURIComponent(artista) : '');
    const r = await api(consulta);
    if (!r.ok || !(r.faixas || []).length) throw new Error(r.erro || 'Não encontrei músicas para essa rádio.');
    let entraram = 0;
    for (const faixa of r.faixas) {
      const add = await api('/api/add', {id: faixa.id, titulo: faixa.titulo, artista: faixa.artista, duracao: faixa.duracao});
      if (add.ok) entraram += 1;
    }
    toast(entraram ? `Rádio de ${r.artista}: ${entraram} música(s) na fila.` : 'Essas músicas já estão na fila.');
  } catch (e) { toast(e.message || 'Não foi possível montar a rádio.', 'err'); }
}

async function loadStatsResumo() {
  const total = $('#stats-resumo'), tops = $('#stats-tops');
  if (!total || !tops) return;
  const tempo = seg => seg >= 3600 ? (seg / 3600).toFixed(1).replace('.', ',') + ' h' : Math.round(seg / 60) + ' min';
  try {
    const r = await api('/api/stats/resumo?dias=30');
    if (!r || r.ok === false) throw new Error('Não foi possível somar os últimos 30 dias.');
    total.textContent = r.total_segundos
      ? `${tempo(r.total_segundos)} em ${r.total_faixas} ${r.total_faixas === 1 ? 'faixa' : 'faixas'} nos últimos 30 dias.`
      : 'Nada registrado nos últimos 30 dias.';
    const artistas = (r.artistas || []).map(a => `<li><span>${esc(a.artista)}</span><small>${tempo(a.segundos)}</small></li>`).join('');
    const faixas = (r.faixas || []).map(f => `<li><span>${esc(f.titulo)}</span><small>${f.vezes}x</small></li>`).join('');
    tops.innerHTML = (artistas || faixas)
      ? `${artistas ? `<div class="stats-top"><h3>Artistas</h3><ol>${artistas}</ol></div>` : ''}`
        + `${faixas ? `<div class="stats-top"><h3>Músicas</h3><ol>${faixas}</ol></div>` : ''}`
      : '';
  } catch (e) {
    total.textContent = e.message || 'Não foi possível somar os últimos 30 dias.';
    tops.innerHTML = '';
  }
}

function baixarTexto(nome, tipo, texto) {
  if (window.TikMusicFiles) { TikMusicFiles.exportarTexto(nome, tipo, texto); return; }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([texto], {type: tipo})); a.download = nome; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

async function baixarMeusDados() {
  const status = $('#dados-status');
  try {
    const dados = await api('/api/conta/dados');
    if (!dados || dados.ok === false) throw new Error(dados.erro || 'Não foi possível juntar seus dados.');
    baixarTexto('vybe-meus-dados.json', 'application/json', JSON.stringify(dados, null, 2));
    if (status) status.textContent = 'Arquivo com seus dados gerado.';
  } catch (e) { if (status) status.textContent = e.message || 'Não foi possível gerar o arquivo.'; }
}

async function pedirExclusaoConta() {
  const caixa = $('#dados-exclusao'), aviso = $('#dados-exclusao-aviso'), status = $('#dados-status');
  try {
    const r = await api('/api/conta/exclusao/pedir', {});
    if (!r.ok) throw new Error(r.erro || 'Não foi possível começar a exclusão.');
    caixa.classList.remove('hide');
    aviso.textContent = `Código ${r.codigo}: digite abaixo para confirmar. A exclusão apaga playlists, favoritas, histórico e downloads desta conta.`;
    $('#dados-codigo').value = '';
    $('#dados-codigo').focus();
    if (status) status.textContent = '';
  } catch (e) { if (status) status.textContent = e.message || 'Não foi possível começar a exclusão.'; }
}

async function confirmarExclusaoConta() {
  const status = $('#dados-status'), codigo = ($('#dados-codigo').value || '').trim();
  if (!/^\d{6}$/.test(codigo)) { if (status) status.textContent = 'Digite os 6 dígitos do código.'; return; }
  try {
    const r = await api('/api/conta/exclusao', {codigo}, 'DELETE');
    if (!r.ok) throw new Error(r.erro || 'Não foi possível excluir a conta.');
    $('#dados-exclusao').classList.add('hide');
    if (status) status.textContent = r.aviso || 'Conta apagada.';
    toast(r.aviso || 'Conta apagada');
    setTimeout(() => location.reload(), 1500);
  } catch (e) { if (status) status.textContent = e.message || 'Não foi possível excluir a conta.'; }
}

async function loadEscuta() {
  const total = $('#escuta-total'), barras = $('#escuta-barras');
  if (!total) return;
  try {
    const r = await api('/api/stats/semana');
    if (!r || r.ok === false) throw new Error('Não foi possível calcular o tempo de escuta');
    const horas = r.total_segundos / 3600;
    total.textContent = r.total_segundos
      ? `${horas >= 1 ? horas.toFixed(1).replace('.', ',') + ' h' : Math.round(r.total_segundos / 60) + ' min'}`
        + ` em ${r.total_faixas} ${r.total_faixas === 1 ? 'faixa' : 'faixas'} nos últimos 7 dias.`
      : 'Nada registrado nos últimos 7 dias. Ouça uma faixa até o fim para começar o histórico.';
    const maior = Math.max(1, ...r.dias.map(d => d.segundos));
    barras.innerHTML = r.dias.map(d => `
      <div class="escuta-dia" title="${d.segundos ? Math.round(d.segundos / 60) + ' min' : 'sem escuta'}">
        <span class="escuta-coluna"><i style="height:${d.segundos ? Math.max(4, Math.round(d.segundos / maior * 100)) : 0}%"></i></span>
        <small>${esc(d.rotulo)}</small>
      </div>`).join('');
  } catch (e) {
    total.textContent = e.message || 'Não foi possível calcular o tempo de escuta.';
    barras.innerHTML = '';
  }
}

async function limparRestosDownloads() {
  const btn = $('#downloads-limpar-lixo');
  btn.disabled = true;
  try {
    const r = await api('/api/downloads/limpar', {});
    if (!r || r.ok === false) throw new Error((r && r.erro) || 'Não foi possível limpar');
    toast(r.removidos ? `${r.removidos} resto${r.removidos > 1 ? 's' : ''} removido${r.removidos > 1 ? 's' : ''} (${fmtBytes(r.bytes)})` : 'Nada para limpar');
    await verificarDownloads();
    await loadDownloads();
  } catch (e) {
    toast(e.message || 'Não foi possível limpar');
  } finally {
    btn.disabled = false;
  }
}

async function loadDownloads() {
  try {
    savedDownloads = await api('/api/downloads');
    savedDownloads.forEach(f => { dlInfo[f.id] = {fase: 'ok', pct: 100, msg: 'Salvo', token: ''}; });
    dlMostrados = Math.max(DL_PAGINA, dlMostrados);
    dlRender();
  } catch { $('#downloads-summary').textContent = 'Não foi possível consultar os downloads.'; }
}

async function apagarTodosDownloads() {
  const b = $('#downloads-delete-all');
  if (Date.now() - dlConfirmarEm > 8000) {
    dlConfirmarEm = Date.now(); b.textContent = 'Confirmar?';
    toast('Toque de novo para apagar todos os downloads.', 'warn');
    setTimeout(() => { if (Date.now() - dlConfirmarEm >= 7900) b.textContent = 'Apagar todos'; }, 8000);
    return;
  }
  dlConfirmarEm = 0; b.disabled = true; b.textContent = 'Apagando…';
  try {
    const r = await api('/api/downloads', undefined, 'DELETE');
    if (!r.ok) throw new Error(r.erro || 'Falha ao apagar os downloads.');
    savedDownloads = []; dlMostrados = DL_PAGINA; dlRender();
    toast(`Downloads apagados${r.apagados ? ' (' + r.apagados + ')' : ''}`);
  } catch (e) { toast(e.message || 'Não foi possível apagar os downloads.', 'err'); }
  finally { b.textContent = 'Apagar todos'; b.disabled = !savedDownloads.length; }
}
async function verificarSpotDL(){
  const state=$('#spotdl-service-state'); if(!state)return;
  try { const r=await api('/api/spotdl/status'); state.textContent=r.configurado?'SpotDL conectado (metadados e download)':'SpotDL não configurado'; state.style.color=r.configurado?'var(--ac)':'#e0b35b'; }
  catch { state.textContent='Status do SpotDL indisponível'; state.style.color='#e0b35b'; }
  const commons=$('#commons-service-state');
  if(commons){try{const r=await api('/api/commons/status');commons.textContent=r.configurado?'Catálogo Wikimedia Commons disponível':'Catálogo indisponível';commons.style.color=r.configurado?'var(--ac)':'#e0b35b';}catch{commons.textContent='Status do catálogo indisponível';commons.style.color='#e0b35b';}}
}
async function identificarSpotDL(){
  const input=$('#spotdl-track-url'), button=$('#spotdl-identify-btn'), output=$('#spotdl-identify-results');
  const url=(input?.value||'').trim();
  // Sem validação de origem: o serviço aceita link do Spotify, de outra plataforma ou busca em texto.
  if(!url){toast('Cole um link ou informe o nome da música.','warn');input?.focus();return;}
  button.disabled=true; button.textContent='Identificando…'; output.innerHTML='<p class="gd">Consultando o serviço auxiliar…</p>';
  try {
    const r=await api('/api/spotdl/metadata',{url});
    if(!r.ok)throw new Error(r.erro||'Não foi possível identificar a faixa.');
    const songs=Array.isArray(r.musicas)?r.musicas:[];
    if(!songs.length){output.innerHTML='<div class="empty"><b>Nenhuma faixa encontrada</b><span>Confira o link e tente novamente.</span></div>';return;}
    window.__vybeSpotifyMatches=songs;
    output.innerHTML=songs.map((song,i)=>`<div class="download-row" style="margin-top:10px"><div class="mc-b"><b class="mc-t">${esc(song.titulo||'Título desconhecido')}</b><span class="mc-a">${esc(song.artista||'Artista desconhecido')}</span><span class="chip">${esc(song.album||'Álbum não informado')} · ${fmt(Number(song.duracao)||0)}</span><span class="row" style="margin-top:8px;gap:8px"><button type="button" data-spotdl-download="${i}">Baixar áudio</button><button type="button" class="secondary" data-commons-search="${i}">Procurar áudio livre</button></span></div></div>`).join('');
    output.querySelectorAll('[data-spotdl-download]').forEach(btn=>btn.addEventListener('click',()=>baixarSpotDL(window.__vybeSpotifyMatches[Number(btn.dataset.spotdlDownload)],btn)));
    output.querySelectorAll('[data-commons-search]').forEach(btn=>btn.addEventListener('click',()=>buscarCommons(window.__vybeSpotifyMatches[Number(btn.dataset.commonsSearch)],btn)));
  } catch(err) { output.innerHTML=`<div class="downloads-summary">${esc(err.message||'Falha na identificação.')}</div>`; }
  finally { button.disabled=false; button.textContent='Identificar música'; }
}
$('#spotdl-identify-btn')?.addEventListener('click',identificarSpotDL);
$('#spotdl-track-url')?.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();identificarSpotDL();}});

const commonsEscolhas = new Map();
async function buscarCommons(song, button){
  if(!song)return;
  const output=$('#spotdl-identify-results'), original=button.textContent;
  button.disabled=true;button.textContent='Pesquisando no Commons…';
  try{
    const r=await api('/api/commons/buscar',{titulo:song.titulo||'',artista:song.artista||''});
    if(!r.ok)throw new Error(r.erro||'Falha na busca de áudio livre.');
    const tracks=Array.isArray(r.resultados)?r.resultados:[];
    tracks.forEach(t=>commonsEscolhas.set(String(t.id),{...t,spotify:song}));
    const box=document.createElement('div');box.className='downloads-summary';box.style.marginTop='10px';
    box.innerHTML='<b>Arquivos encontrados no Wikimedia Commons</b><p class="gd">Os resultados podem ser gravações diferentes da faixa do Spotify. Confira o arquivo, o autor e a licença na página original.</p>'+(
      tracks.length?tracks.map(t=>`<div class="download-row" style="margin-top:8px"><div class="mc-b"><b class="mc-t">${esc(t.titulo||'Sem título')}</b><span class="mc-a">${esc(t.artista||'Autoria não informada')}</span><span class="chip">${esc(t.licenca_nome||'Licença não identificada')} · ${t.duracao?fmt(Number(t.duracao)||0):'Duração não informada'}</span><small>${esc(t.mime||'Áudio')} · ${t.bytes?Math.round(Number(t.bytes)/1024/1024*10)/10+' MB':'Tamanho não informado'}</small><small><a href="${esc(t.fonte_url||'')}" target="_blank" rel="noopener">Conferir arquivo, autor e licença no Commons</a> · <a href="${esc(t.licenca_url||'')}" target="_blank" rel="noopener">Texto da licença</a></small><button type="button" data-commons-download="${esc(t.id)}" style="margin-top:8px">Conferi a licença — baixar</button></div></div>`).join(''):'<p>Nenhum áudio com licença e autoria compatíveis foi encontrado. Isso não significa que a gravação esteja disponível para download.</p>');
    output.appendChild(box);
    box.querySelectorAll('[data-commons-download]').forEach(b=>b.addEventListener('click',()=>baixarCommons(commonsEscolhas.get(String(b.dataset.commonsDownload)),b)));
  }catch(err){toast(err.message||'Não foi possível pesquisar no Commons.','err');}
  finally{button.disabled=false;button.textContent=original;}
}
// ID estável para o arquivo salvo no app (o Android aceita [A-Za-z0-9_-]{6,20}).
function idSpotdl(song){
  const base=String(song?.spotify_id||song?.spotify_url||song?.titulo||'');
  let h=0;for(let i=0;i<base.length;i++)h=(h*31+base.charCodeAt(i))|0;
  return 'sd_'+Math.abs(h).toString(36).padStart(6,'0').slice(0,16);
}
async function baixarSpotDL(song,button){
  if(!song)return;
  if(!window.TikMusicFiles){toast('Downloads no armazenamento interno só funcionam no app VYBE (Android).','warn');return;}
  const id=idSpotdl(song), original=button?button.textContent:'';
  if(dlInfo[id]?.fase==='baixando'||dlInfo[id]?.fase==='salvando'){toast('Essa faixa já está sendo baixada.','warn');return;}
  if(button){button.disabled=true;button.textContent='Baixando…';}
  try{
    await baixarManual({closest:()=>null},id,
      {titulo:song.titulo||'',artista:song.artista||'',duracao:song.duracao||0,spotify_url:song.spotify_url||''},
      'manual');
  }finally{if(button){button.disabled=false;button.textContent=original;}}
}
async function baixarCommons(track,button){
  if(!track||!track.download_permitido)return;
  if(!window.TikMusicFiles||typeof window.TikMusicFiles.salvarDownloadLicenciado!=='function'){
    toast('Atualize o aplicativo VYBE para salvar downloads com os dados da licença.','warn');return;
  }
  const id='wc_'+String(track.id);
  if(!/^[A-Za-z0-9_-]{6,20}$/.test(id)){toast('ID de arquivo inválido.','err');return;}
  if(dlInfo[id]?.fase==='baixando'||dlInfo[id]?.fase==='salvando')return;
  dlInfo[id]={fase:'baixando',pct:0,msg:'Na fila…',token:''};button.disabled=true;button.textContent='Preparando…';
  const falhar=msg=>{delete dlInfo[id];toast(msg,'err');};
  try{
    const r=await api('/api/download/commons/iniciar',{page_id:String(track.id),confirmou_licenca:true});
    if(!r.ok)throw new Error(r.erro||'Não foi possível iniciar o download licenciado.');
    dlInfo[id].token=r.token;
    for(;;){
      await sleep(700);
      const st=await api('/api/download/status/'+r.token);
      if(!st.ok)throw new Error(st.erro||'Download não encontrado.');
      if(st.estado==='na_fila'||st.estado==='baixando'){
        Object.assign(dlInfo[id],{fase:'baixando',pct:st.progresso||0,msg:st.msg||'Na fila…'});dlPintar(id);button.textContent=(st.progresso||0)+'%';continue;
      }
      if(st.estado==='cancelado'){delete dlInfo[id];toast('Download cancelado.','warn');return;}
      if(st.estado==='erro')throw new Error(st.msg||'Falha no provedor licenciado.');
      if(st.estado==='pronto'){
        Object.assign(dlInfo[id],{fase:'salvando',pct:100,msg:'Salvando no VYBE…'});dlPintar(id);
        window.TikMusicFiles.salvarDownloadLicenciado(r.token,st.nome_arquivo||st.nome+'.mp3',id,
          track.titulo||'',track.artista||'',track.licenca_url||'',track.fonte_url||'','Wikimedia Commons',track.licenca_nome||'');
        return;
      }
    }
  }catch(err){falhar(err.message||'Falha ao baixar áudio licenciado.');}
  finally{button.disabled=false;button.textContent='Conferi a licença — baixar';}
}


async function atualizarModoOfflineUI(){
  const salvo = localStorage.getItem('vybe_offline_mode') === '1';
  try {
    const state = await api('/api/estado');
    if (!!state.offline_mode !== salvo) await api('/api/offline-mode', {enabled:salvo});
    $('#offline-mode').checked = salvo;
  } catch { $('#offline-mode').checked = salvo; }
}
$('#offline-mode')?.addEventListener('change', async e => {
  const enabled = !!e.target.checked;
  try { const r = await api('/api/offline-mode', {enabled}); if (!r.ok) throw new Error(r.erro || 'Falha ao alterar modo offline'); localStorage.setItem('vybe_offline_mode', enabled ? '1' : '0'); toast(enabled ? 'Modo offline ativado: somente downloads salvos.' : 'Modo online ativado.'); }
  catch (err) { e.target.checked = !enabled; toast(err.message || 'Não foi possível alterar o modo offline.', 'err'); }
});

function dlPintar(id) {
  const i = dlInfo[id] || {}, ocupado = i.fase === 'baixando' || i.fase === 'salvando';
  $$('[data-dl]').forEach(b => {
    if (b.dataset.dl !== id) return;
    if (b.classList.contains('chip')) {
      b.classList.toggle('ok', i.fase === 'ok'); b.style.setProperty('--p', (ocupado ? i.pct || 0 : 0) + '%');
      b.innerHTML = ic(i.fase === 'ok' ? 'check' : 'download') + '<span>' + (i.fase === 'ok' ? 'Salvo' : ocupado ? esc(i.msg || '…') : 'Baixar') + '</span>';
    } else { b.style.setProperty('--p', (ocupado ? i.pct || 0 : 0) + '%'); b.title = ocupado ? (i.msg || '') : 'Baixar música atual'; }
  });
}
window.tmArquivoEvento = (id, pct, fim, ok, msg) => {   // chamado pelo Android (salvar/exportar)
  if (id === 'export') { toast(msg, ok ? 'ok' : 'err'); return; }
  const vid = Object.keys(dlInfo).find(k => dlInfo[k].token === id); if (!vid) { if (fim) toast(msg, ok ? 'ok' : 'err'); return; }
  const i = dlInfo[vid];
  if (fim) {
    if (ok) { i.fase = 'ok'; i.pct = 100; loadDownloads(); } else delete dlInfo[vid];
    toast(msg, ok ? 'ok' : 'err');
  } else { i.fase = 'salvando'; i.pct = pct; i.msg = msg; }
  dlPintar(vid);
};
async function baixarManual(b, id, trackInfo = null, origem = 'manual') {
  if (!id) return;
  const atual = dlInfo[id];
  if (atual && atual.fase === 'baixando') {   // novo clique durante o download = cancelar
    api('/api/download/cancelar/' + atual.token, {}).catch(() => {}); atual.cancelar = true; return;
  }
  if (atual && atual.fase === 'salvando') return;
  if (!window.TikMusicFiles) { toast('Downloads no armazenamento interno só funcionam no app VYBE (Android).', 'warn'); return; }
  const card = b && typeof b.closest === 'function' ? b.closest('[data-vid]') : null;
  const ehAtual = S && S.atual && S.atual.id === id;
  const titulo = String(trackInfo?.titulo || (ehAtual ? S.atual.titulo : card && card.querySelector('.mc-t') ? card.querySelector('.mc-t').textContent : '') || '');
  const artista = String(trackInfo?.artista || (ehAtual ? S.atual.artista : card && card.querySelector('.mc-a') ? card.querySelector('.mc-a').textContent : '') || '');
  dlInfo[id] = {fase: 'baixando', pct: 0, msg: 'Preparando…', token: ''}; dlPintar(id);
  const falhar = m => { delete dlInfo[id]; dlPintar(id); toast(m, 'err'); };
  // spotify_url/motor levam o pedido ao SpotDL; sem eles o download segue pelo yt-dlp.
  const spotifyUrl = String(trackInfo?.spotify_url || '');
  const motor = String(trackInfo?.motor || (spotdlAuto ? 'spotdl' : ''));
  let r;
  try { r = await api('/api/download/iniciar', {id, titulo, artista, origem, spotify_url: spotifyUrl, motor, duracao: (trackInfo?.duracao || (ehAtual ? S.atual.duracao : (card && card.dataset.duracao) || 0))}); } catch { return falhar('Não foi possível iniciar o download.'); }
  if (!r.ok) return falhar(r.erro || 'Não foi possível iniciar o download.');
  if (r.ja_salvo) { dlInfo[id] = {fase:'ok', pct:100, msg:'Salvo', token:''}; await loadDownloads(); dlPintar(id); toast('Essa música já está salva no VYBE.', 'ok'); return; }
  dlInfo[id].token = r.token;
  for (;;) {
    await sleep(700);
    let st; try { st = await api('/api/download/status/' + r.token); } catch { return falhar('Conexão com o app perdida durante o download.'); }
    if (!dlInfo[id]) return;
    if (!st.ok) {
      if (dlInfo[id] && dlInfo[id].cancelar) { delete dlInfo[id]; dlPintar(id); toast('Download cancelado.', 'warn'); return; }
      return falhar(st.erro || 'Download não encontrado.');
    }
    if (st.estado === 'na_fila' || st.estado === 'baixando') { Object.assign(dlInfo[id], {fase: 'baixando', pct: st.progresso || 0, msg: st.msg || 'Na fila…', origem: st.origem}); dlPintar(id); continue; }
    if (st.estado === 'cancelado') { delete dlInfo[id]; dlPintar(id); toast('Download cancelado.', 'warn'); return; }
    if (st.estado === 'erro') return falhar(st.msg || 'Falha no download.');
    if (st.estado === 'pronto') {
      Object.assign(dlInfo[id], {fase: 'salvando', pct: 100, msg: 'Salvando no app…'}); dlPintar(id);
      toast('Download pronto. Salvando no VYBE…');
      TikMusicFiles.salvarDownload(r.token, st.nome_arquivo || (st.nome + '.m4a'), id, titulo, artista);
      return;
    }
  }
}
async function baixarPlaylistInteira(button){
  const tracks = Array.isArray(plTracksAtual) ? [...plTracksAtual] : [];
  if (!tracks.length) { toast('Esta playlist não tem músicas para baixar.', 'warn'); return; }
  if (!window.TikMusicFiles) { toast('Use o aplicativo VYBE no Android para salvar músicas offline.', 'warn'); return; }
  const rotuloOriginal = button.innerHTML;
  button.disabled = true;
  let concluidas = 0, falhas = 0;
  try {
    for (let i = 0; i < tracks.length; i++) {
      const t = tracks[i], id = String(t.vid || t.id || '');
      if (!id) { falhas++; continue; }
      await loadDownloads();
      if (savedDownloads.some(x => String(x.id) === id)) { concluidas++; continue; }
      button.textContent = `Baixando ${i + 1}/${tracks.length}…`;
      await baixarManual(null, id, {titulo:t.titulo, artista:t.artista, duracao:t.duracao});
      // Espera o callback nativo confirmar a gravação antes de iniciar o próximo arquivo.
      let terminou = false;
      for (let tent = 0; tent < 225; tent++) {
        await sleep(400);
        const st = dlInfo[id];
        if (st?.fase === 'ok') { terminou = true; concluidas++; break; }
        if (!st) { terminou = true; falhas++; break; }
      }
      if (!terminou) { falhas++; toast(`Tempo esgotado ao baixar ${t.titulo || id}.`, 'warn'); }
    }
    await loadDownloads();
    toast(`Playlist offline: ${concluidas} salvas${falhas ? `, ${falhas} falharam` : ''}.`, falhas ? 'warn' : 'ok');
  } finally {
    button.disabled = false;
    button.innerHTML = rotuloOriginal;
  }
}

async function baixarAutomatico(track){
  if(!autoDownload||!track||!track.id||dlInfo[track.id])return;
  const id=String(track.id), agora=Date.now();
  if(autoDlCooldown[id] && agora-autoDlCooldown[id]<10*60*1000)return;
  // A lista é recarregada antes da decisão para não duplicar ao trocar de faixa rapidamente.
  try { await loadDownloads(); } catch {}
  if(savedDownloads.some(f=>String(f.id)===id)){dlInfo[id]={fase:'ok',pct:100,msg:'Salvo',token:''};return;}
  autoDlCooldown[id]=Date.now();
  // Preferência "SpotDL automático": o mesmo fluxo passa motor='spotdl' e o backend
  // busca a faixa por artista/título (ou usa o link do Spotify, quando existir).
  await baixarManual({closest:()=>null},id,spotdlAuto?{...track,motor:'spotdl'}:track,'automatico');
}
$('#arq').addEventListener('change', e => lerArq(e.target.files[0]));
const dz = $('#dz');
['dragenter','dragover'].forEach(n => dz.addEventListener(n, e => { e.preventDefault(); dz.classList.add('over'); }));
['dragleave','drop'].forEach(n => dz.addEventListener(n, e => { e.preventDefault(); dz.classList.remove('over'); }));
dz.addEventListener('drop', e => lerArq(e.dataTransfer.files[0]));

setPalette(localStorage.getItem('tm_palette') || 'spotify');aplicarAparencia();aplicarNav();renderCombosAparencia();applyLiveMode();$('#auto-download').checked=autoDownload;const spotdlAutoBox=$('#spotdl-auto');if(spotdlAutoBox)spotdlAutoBox.checked=spotdlAuto;
iniciar();
setInterval(refresh, 3000);
let syncBusy = false;
setInterval(async () => { if (!logado || !window.TikMusicAuth || syncBusy) return; syncBusy = true; try { const x=await sincronizar(); if(x.ok) loadPlaylists(); } catch {} finally { syncBusy = false; } }, 60000);
