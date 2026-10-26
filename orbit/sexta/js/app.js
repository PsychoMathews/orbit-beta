// Tela 3D do Orbit: a mesa holográfica da assistente. Amarra o palco 3D (holo.js), os modelos (modelos.js), a camada 2D
// (orbe, partículas, onda), as cenas (cenas/*.js) e os dados reais (dados.js: ponte do Orbit no PC, app do celular).
// Cada cena: criar(dados) -> { g, U, frame(t, dt, h), labels?(h), atualizar?(dados), finished, tag, credito }.
// Um palco só: a Friday é o orbe e decide o que mostrar pelo assunto (evento "sexta" quando ela usa agenda, trânsito
// ou música; palavras do pedido para hora e treino). A barra lateral complementa: o cartão do assunto fica aceso e
// clicar num cartão abre o holograma dele. Teclas 1–5 (0 = orbe) e C (mostra os botões de cena) ficam para teste.
import { THREE, P, iniciar, ajustarTamanho, descartar } from './holo.js';
import { preCarregar } from './modelos.js';
import { C, medir, desenhar, soltar } from './camada2d.js';
import * as dados from './dados.js';
import { montarAgenda } from './cenas/agenda.js';
import { temaDaFala } from './cenas/noticias.js';
import * as pip from './pip.js';

const $ = (s) => document.querySelector(s);
const celular = matchMedia('(pointer: coarse)').matches || Math.min(innerWidth, innerHeight) < 600;
const CENAS = {
  agenda: () => import('./cenas/agenda.js'), musica: () => import('./cenas/musica.js'), relogio: () => import('./cenas/relogio.js'),
  rota: () => import('./cenas/rota.js'), treino: () => import('./cenas/treino.js'),
  cerebro: () => import('./cenas/cerebro.js'), rosto: () => import('./cenas/rosto.js'), eu: () => import('./cenas/eu.js'),
  noticias: () => import('./cenas/noticias.js'), transito: () => import('./cenas/transito.js'),
};
const VOLTA_AO_ORBE = 180;   // segundos sem você mexer na tela (e com a cena já terminada) até ela recolher e o orbe voltar
let mexeuEm = performance.now() / 1000;   // última interação: arrastar, zoom, clique, rolar, tecla
for (const ev of ['pointerdown', 'wheel', 'keydown', 'touchstart']) addEventListener(ev, () => { mexeuEm = performance.now() / 1000; }, { capture: true, passive: true });
addEventListener('pointermove', (e) => { if (e.buttons) mexeuEm = performance.now() / 1000; }, { capture: true, passive: true });
addEventListener('scroll', () => { mexeuEm = performance.now() / 1000; }, { capture: true, passive: true });
let nomeAssistente = 'ORBIT', alvoEnergia = .7;   // o nome vem do bot (assistente.json), no "hello"

// ---------- Palco ----------
let tem3d = iniciar($('#gl'), { celular });
if (!tem3d) semTresD('Este aparelho não abriu o 3D (WebGL). Os dados continuam aqui embaixo.');
$('#gl').addEventListener('webglcontextlost', (e) => { e.preventDefault(); P.ok = false; semTresD('O 3D parou (placa de vídeo ocupada). Tentando voltar…'); });
$('#gl').addEventListener('webglcontextrestored', () => { P.ok = true; document.body.classList.remove('sem3d'); aviso(''); });
function semTresD(msg) { document.body.classList.add('sem3d'); aviso(msg); }
function aviso(html) { const a = $('#aviso'); a.innerHTML = html; a.hidden = !html; }
$('#voltar').hidden = dados.modo !== 'web';   // no celular, a tela abre de dentro do app do Orbit
function online(estado) {   // "SEXTA-FEIRA ● online": a Friday está ligada e mandando os eventos?
  const el = $('#segOnline'); el.classList.toggle('on', estado === true); el.classList.toggle('off', estado === false);
  el.querySelector('span').textContent = estado === true ? 'online' : estado === false ? 'offline · tentando de novo' : dados.modo === 'demo' ? 'demonstração' : 'conectando…';
}
online(null);

function medirTudo() { medir($('#fx'), $('#stage'), $('#voice')); ajustarTamanho(P.S.w, P.S.h); pip.medir(); desenharMini(); }
addEventListener('resize', medirTudo);
new ResizeObserver(medirTudo).observe($('#stage'));

// ---------- Cenas ----------
let atual = null, pedido = 0, cenaPedida = 'orbe', ultimaRota = {};

async function dadosDa(nome, extra) {
  if (nome === 'agenda') { const r = await dados.obter('agenda'); if (r.connected === false) throw new Error('Google Agenda não conectada nas Configurações do Orbit'); return montarAgenda(r.events || []); }
  if (nome === 'musica') return dados.obter('sexta/musica');   // Spotify (capa grande) ou o player do Windows
  if (nome === 'rota') { const q = {}; for (const k of ['destino', 'origem', 'via', 'alternativa']) if (extra && extra[k]) q[k] = extra[k]; if (celular) q.leve = '1';
    ultimaRota = q; return dados.obter('sexta/rota', q); }
  if (nome === 'treino') return dados.obter('sexta/treino');
  if (nome === 'eu') return dados.obter('sexta/eu');
  if (nome === 'transito') return dados.obter('sexta/transito', celular ? { leve: '1' } : {});
  if (nome === 'noticias') return dados.obter('sexta/noticias', { tema: (extra && extra.tema) || '' });
  return extra || { agora: new Date() };
}

export async function mostrar(nome, extra = null) {
  ultimos.push([new Date().toTimeString().slice(0, 8), 'mostrar', nome]);
  cenaPedida = nome;
  document.querySelectorAll('#dock button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.cena === nome)));
  if (nome !== 'eu') { $('#eu').hidden = true; $('#bio').hidden = true; }
  $('#leitor').hidden = true; if (nome !== 'noticias') $('#mercado').hidden = true;   // as pílulas de filtro ficam enquanto a cena nova carrega (trocam quando ela entra)   // o painel fecha quando ela (ou você) troca de assunto
  if (nome === 'orbe' || !CENAS[nome]) { if (atual) atual.out = true; acender(null); $('#filtros').hidden = true; return; }
  const meu = ++pedido;
  $('#holoTag').innerHTML = `HOLO · <b>${nome}</b> · carregando…`; $('#holoTag').style.opacity = .9;
  try {
    const d = await dadosDa(nome, extra);
    if (meu !== pedido) return;
    preencher(nome, d); acender(nome); aviso('');
    if (!P.ok) return;   // sem 3D: só o cartão
    if (atual && !atual.out && atual.nome === nome && atual.atualizar && !extra) { await atual.atualizar(d); return; }
    const h = await (await CENAS[nome]()).criar(d);
    if (meu !== pedido) { descartar(h.g); return; }
    // remontagem da mesma cena (mapa que terminou de baixar, agenda que mudou): a câmera fica onde você deixou e a
    // animação de entrada é pulada (antes, a cada 45 s o zoom voltava enquanto você olhava os prédios)
    const remonta = !!(extra && extra.refazer && atual && atual.nome === nome && !atual.out);
    Object.assign(h, { vis: remonta ? atual.vis : 0, reveal: remonta ? 1 : 0, out: false, nome, prev: atual, fim: 0 });
    if (remonta) { try { h.frame(performance.now() / 1000 - 30, 0, h); } catch {} if (h.U.uReveal) h.U.uReveal.value = 1; }
    if (remonta) { const velho = atual; h.prev = velho.prev; descartar(velho.g); atual = null; }
    else if (atual) atual.out = true;
    P.scene.add(h.g); atual = h; if (!remonta) zerarGiro();
    $('#credito').textContent = h.credito || '';
    mostrarFiltros(nome, d, extra);
    if (marcaPendente && h.marcar) { h.marcar(marcaPendente); marcaPendente = null; }
    if (cameraPendente && nome === 'transito') { const f = cameraPendente; cameraPendente = null; setTimeout(f, 400); }   // depois do primeiro quadro
    if (nome === 'noticias') { preBuscar(d); faixaMercado(); } else $('#mercado').hidden = true;
  } catch (e) {
    if (meu !== pedido) return;
    console.error('cena', nome, e);
    $('#holoTag').style.opacity = 0;
    if (e instanceof dados.SemPareamento) aviso('Este aparelho ainda não está pareado. Abra o <b>app da Friday</b> neste celular e pareie com o código das Configurações do Orbit.');
    else aviso(`Não consegui abrir <b>${nome}</b>: ${String(e.message || e).replace(/[<>]/g, '')}`);
  }
}

function desenharHolo(t, dt) {
  // troca de cena em sequência: a que sai some primeiro (rápido) e só depois a nova se materializa, sem misturar
  const esperando = !!(atual && !atual.out && atual.prev);
  for (let h = atual; h; h = h.prev) {
    const alvo = h.out || (esperando && h === atual) ? 0 : C.modo === 'word' ? (h.city ? .3 : .12) : 1;   // palavra no palco: o holograma recua
    h.vis += (alvo - h.vis) * (h.out ? .16 : .05);
    if (!h.out && !(esperando && h === atual)) h.reveal = Math.min(1, h.reveal + dt * (h.city ? .3 : .45));
    h.U.uOpacity.value = h.vis; if (h.out) h.U.uReveal.value = h.reveal * h.vis; h.U.uTime.value = t;
  }
  // as que já sumiram saem da cena e liberam a memória (geometria, materiais, texturas da capa e dos textos)
  for (let h = atual; h; h = h.prev) while (h.prev && h.prev.out && h.prev.vis < .02) { const velho = h.prev; h.prev = velho.prev; descartar(velho.g); }
  while (atual && atual.out && atual.vis < .02) { const velho = atual; atual = velho.prev; descartar(velho.g); }
  if (atual && !atual.out) {
    if (atual.finished && !atual.fim) atual.fim = t;
    if (atual.fim && t - Math.max(atual.fim, mexeuEm) > VOLTA_AO_ORBE && !(atual.aberto && atual.aberto()) && $('#eu').hidden) mostrar('orbe');
  }
  $('#holoTag').style.opacity = atual && !atual.out ? .9 : 0;
  if (atual && !atual.out) $('#holoTag').innerHTML = atual.tag || '';
  $('#credito').style.opacity = atual && !atual.out ? .7 : 0;
  if (!atual) { P.renderer.clear(); return; }
  if (esperando && atual.prev) {
    const R = P.renderer, saindo = []; for (let h = atual.prev; h; h = h.prev) saindo.unshift(h);
    R.autoClear = false; R.clear(); atual.g.visible = false;
    for (const h of saindo) { for (const o of saindo) o.g.visible = o === h; R.clearDepth(); if (h.cam) R.render(P.scene, h.cam); }
    for (const o of saindo) o.g.visible = true; atual.g.visible = true; R.autoClear = true;
    $('#holoTag').style.opacity = 0; return;
  }
  const cam = P.cam, longe = !!atual.city;   // cidade: metros, câmera a quilômetros; o resto: alguns metros
  if (cam.near !== (longe ? 1 : .01)) { cam.near = longe ? 1 : .01; cam.far = longe ? 2e6 : 400; cam.updateProjectionMatrix(); }
  try {
    if (cam.view && cam.view.enabled) cam.clearViewOffset();   // só a cena que pede (o perfil) desloca o quadro
    atual.frame(t, dt, atual);
    if (voarDepois && !atual.intro) { const v = voarDepois; voarDepois = null; P.voar(...v); }
    aplicarGiro();
    (atual.cam ||= new THREE.PerspectiveCamera()).copy(cam);   // a câmera desta cena, guardada para quando ela estiver saindo
    // Troca de cena: a que sai some com a câmera dela (com a da nova, o mapa de 40 km visto a 3 m vira um borrão
    // laranja gigante). Cada cena num passe, da mais antiga para a atual.
    const pilha = []; for (let h = atual; h; h = h.prev) pilha.unshift(h);
    if (pilha.length === 1) P.renderer.render(P.scene, cam);
    else {
      const R = P.renderer; R.autoClear = false; R.clear();
      for (const h of pilha) { for (const o of pilha) o.g.visible = o === h; R.clearDepth(); R.render(P.scene, h === atual ? cam : h.cam || cam); }
      for (const o of pilha) o.g.visible = true; R.autoClear = true;
    }
    if (atual.labels) atual.labels(atual);
  } catch (e) { console.error('quadro da cena', atual.nome, e); atual.out = true; }
}

// ---------- Palco interativo (como no Blender) ----------
// Arrastar gira em volta do que a cena está olhando; roda do mouse ou pinça dá zoom; dois cliques voltam ao normal.
// A cena continua animando e enquadrando; o giro do usuário é somado por cima, depois de cada quadro dela.
const giro = { yaw: 0, pitch: 0, zoom: 1, y: 0, p: 0, z: 1, px: 0, pz: 0, ax: 0, az: 0, ah: 0 }, toques = new Map();
function zerarGiro() { giro.yaw = giro.pitch = 0; giro.zoom = 1; giro.px = giro.pz = 0; }
const palco = $('#stage');
palco.style.touchAction = 'none';
const doPainel = (e) => e.target.closest && e.target.closest('#aviso, #eu, #leitor, #filtros');   // painel e avisos rolam e clicam normalmente
palco.addEventListener('contextmenu', (e) => e.preventDefault());
palco.addEventListener('pointerdown', (e) => { if (doPainel(e)) return; toques.set(e.pointerId, { x: e.clientX, y: e.clientY, mover: e.button === 2 || e.shiftKey }); palco.setPointerCapture(e.pointerId); palco.style.cursor = 'grabbing'; });
palco.addEventListener('pointermove', (e) => {
  const t = toques.get(e.pointerId); if (!t) return;
  if (toques.size === 1 && t.mover) {   // mover o mapa (botão direito ou Shift): desloca o ponto de giro no chão
    const cam = P.cam, d = cam.position.distanceTo(P.alvo) * giro.z, k = d * 2 * Math.tan(THREE.MathUtils.degToRad(cam.fov / 2)) / Math.max(1, P.S.h);
    const dir = new THREE.Vector3(); cam.getWorldDirection(dir); dir.y = 0; if (dir.lengthSq() < 1e-6) dir.copy(cam.up).setY(0); dir.normalize();
    const lado = new THREE.Vector3(-dir.z, 0, dir.x);
    giro.px -= (lado.x * (e.clientX - t.x) - dir.x * (e.clientY - t.y)) * k; giro.pz -= (lado.z * (e.clientX - t.x) - dir.z * (e.clientY - t.y)) * k;
  } else if (toques.size === 1) { giro.yaw -= (e.clientX - t.x) * .008; giro.pitch -= (e.clientY - t.y) * .006; }
  else if (toques.size === 2) { const [a, b] = [...toques.values()], antes = Math.hypot(a.x - b.x, a.y - b.y);
    t.x = e.clientX; t.y = e.clientY; const [c, d] = [...toques.values()]; giro.zoom *= antes / Math.max(1, Math.hypot(c.x - d.x, c.y - d.y)); }
  t.x = e.clientX; t.y = e.clientY;
  giro.pitch = Math.max(-1.2, Math.min(1.2, giro.pitch)); giro.zoom = Math.max(atual && atual.city ? .002 : .3, Math.min(3, giro.zoom));   // no mapa, o zoom pode ser bem fechado (antes este limite desfazia o zoom ao arrastar)
});
const soltarToque = (e) => { toques.delete(e.pointerId); if (!toques.size) palco.style.cursor = ''; };
palco.addEventListener('pointerdown', (e) => { palco.clique = doPainel(e) ? null : { x: e.clientX, y: e.clientY }; });
palco.addEventListener('pointerup', (e) => {   // clique sem arrastar: a cena pode reagir (ex.: abrir a notícia)
  const c = palco.clique; palco.clique = null;
  if (!c || Math.hypot(e.clientX - c.x, e.clientY - c.y) > 6 || !atual || atual.out || !atual.clicar) return;
  const r = palco.getBoundingClientRect(), link = atual.clicar(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1));
  if (link && link.ler) abrirLeitor(link.ler);
  else if (typeof link === 'string' && /^https?:\/\//.test(link)) window.open(link, '_blank', 'noopener');
});
palco.addEventListener('pointerup', soltarToque); palco.addEventListener('pointercancel', soltarToque);
palco.addEventListener('wheel', (e) => {
  if (doPainel(e)) return; e.preventDefault();
  const antes = giro.zoom, mapa = atual && !atual.out && atual.city;
  // no mapa dá para chegar a ~150 m do chão (prédio por prédio no caminho), seja qual for o tamanho do tabuleiro
  const base = mapa ? P.cam.position.distanceTo(P.alvo) / Math.max(.001, giro.z) : 1;
  giro.zoom = Math.max(mapa ? Math.max(.002, 150 / base) : .3, Math.min(3, giro.zoom * Math.exp(e.deltaY * .0012)));
  if (!mapa) return;
  // no mapa, o zoom vai para onde o mouse aponta: o ponto do chão sob o cursor fica parado e o resto se aproxima dele
  const r = palco.getBoundingClientRect(), ray = new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), P.cam);
  const chao = new THREE.Vector3();
  if (!ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -giro.ah), chao)) return;
  const k = 1 - giro.zoom / antes, alvo = P.alvo;   // P.alvo já inclui o deslocamento atual
  giro.px += (chao.x - alvo.x) * k; giro.pz += (chao.z - alvo.z) * k;
}, { passive: false });
palco.addEventListener('dblclick', (e) => { if (!doPainel(e)) zerarGiro(); });
let voarDepois = null;   // voo pedido durante a entrada da cena: aplicado quando ela assenta
P.voar = (x, z, largura) => {
  if (atual && !atual.out && atual.intro) { voarDepois = [x, z, largura]; return; }
  if (atual && atual.chao) giro.ah = atual.chao(x, z);   // o alvo já nasce na altura do chão (sem passar por baixo do relevo)
  const cam = P.cam, alvoCena = new THREE.Vector3(P.alvo.x - giro.ax, 0, P.alvo.z - giro.az);
  const base = cam.position.distanceTo(P.alvo) / Math.max(.001, giro.z), quer = largura / (2 * Math.tan(THREE.MathUtils.degToRad(cam.fov / 2))) * 1.05;
  giro.px = x - alvoCena.x; giro.pz = z - alvoCena.z; giro.zoom = Math.max(.002, Math.min(3, quer / base));
};
function aplicarGiro() {
  giro.y += (giro.yaw - giro.y) * .2; giro.p += (giro.pitch - giro.p) * .2; giro.z += (giro.zoom - giro.z) * .2;
  giro.ax += (giro.px - giro.ax) * .2; giro.az += (giro.pz - giro.az) * .2;
  // mapa com relevo: o alvo acompanha a altura do chão (senão, de perto, a câmera entrava debaixo do terreno)
  const chao = atual && !atual.out && atual.chao ? atual.chao(P.alvo.x + giro.ax, P.alvo.z + giro.az) : 0;
  giro.ah += (chao - giro.ah) * .1;
  // a vista de verdade (depois do zoom e do arraste), para a cena saber o que está na tela (o mapa sobe os prédios de perto)
  P.vista = { x: P.alvo.x + giro.ax, z: P.alvo.z + giro.az, d: P.cam.position.distanceTo(P.alvo) * giro.z };
  if (Math.abs(giro.ah) < 1e-3 && Math.abs(giro.y) < 1e-4 && Math.abs(giro.p) < 1e-4 && Math.abs(giro.z - 1) < 1e-4 && Math.abs(giro.ax) < 1e-3 && Math.abs(giro.az) < 1e-3) return;
  const cam = P.cam, alvo = P.alvo.clone(), off = cam.position.clone().sub(alvo), cima = new THREE.Vector3(0, 1, 0);
  alvo.x += giro.ax; alvo.z += giro.az; alvo.y += giro.ah;
  // o "para cima" da câmera gira junto (com a vista de cima do mapa, o norte é o "para cima"; sem girar junto,
  // em certo ângulo ele se invertia e o mapa espelhava)
  const up = cam.up.clone();
  off.applyAxisAngle(cima, giro.y); up.applyAxisAngle(cima, giro.y);
  const lado = off.clone().cross(cima); const elev = Math.asin(Math.max(-1, Math.min(1, off.y / off.length())));
  const p = Math.max(-1.45 - elev, Math.min(1.45 - elev, giro.p));   // não passa do topo nem de baixo
  if (lado.lengthSq() > 1e-9) { lado.normalize(); off.applyAxisAngle(lado, -p); up.applyAxisAngle(lado, -p); }
  cam.position.copy(alvo).addScaledVector(off, giro.z); cam.up.copy(up.normalize()); cam.lookAt(alvo);
}

// ---------- Cartões (dados também sem 3D) ----------
function acender(nome) {
  document.querySelectorAll('.card').forEach((c) => c.classList.toggle('on', c.id === 'c-' + nome));
  const c = nome && $('#c-' + nome); if (c && $('#side').scrollWidth > $('#side').clientWidth) $('#side').scrollTo({ left: c.offsetLeft - 2, behavior: 'smooth' });
}
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
let rotaCartao = null;
function preencher(nome, d) {
  if (nome === 'agenda') {
    $('#aTitulo').textContent = `Agenda · ${d.dia.toLowerCase()}`; $('#aConta').textContent = d.rotulo;
    $('#aItens').innerHTML = d.itens.length ? d.itens.map((it) => `<div class="it${it.done ? ' done' : ''}"><b>${esc(it.h)}</b><div class="box"></div><span>${esc(it.t)}</span></div>`).join('')
      : '<div class="it"><span>Nada marcado.</span></div>';
  } else if (nome === 'musica') {
    musica = { ...d, em: performance.now() }; $('#c-musica').classList.toggle('tocando', !!(d.tocando && d.titulo));
    const app = nomeDoApp(d.app);
    $('#c-musica').style.setProperty('--marca', MARCA.find(([re]) => re.test(d.app || ''))?.[1] || '#c9ced8');
    $('#mApp').textContent = app || 'Tocando agora'; $('#mPausa').textContent = d.titulo && !d.tocando ? ' · pausado' : '';
    $('#mTrack').textContent = d.titulo || 'Nada tocando'; $('#mSub').textContent = [d.artista, d.album].filter(Boolean).join(' — ');
    $('#mArt').style.backgroundImage = d.capa ? `url("${d.capa.replace(/"/g, '%22')}")` : '';
    $('#mDur').textContent = d.dur ? mmss(d.dur) : ''; $('#mPlay').innerHTML = d.tocando ? ICONE.pause : ICONE.play;
    const can = d.can || {};
    for (const [a, ok] of [['previous', can.previous !== false], ['next', can.next !== false], ['seek_back', !!can.seek], ['seek_forward', !!can.seek]])
      document.querySelector(`#c-musica [data-midia="${a}"]`).disabled = !ok;
    barraMusica();
    $('#mNote').textContent = 'toca-discos: Mateusz Kołakowski (CC BY)';
  } else if (nome === 'rota') {
    const R = rotaCartao = d, km = (m) => (m / 1000).toFixed(m < 100000 ? 1 : 0).replace('.', ','), hm = (m) => m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}` : `${m} min`;
    $('#rTitle').textContent = `${R.origem || 'daqui'} → ${R.destino || 'casa'}${R.nome && R.nome !== 'rota' ? ' · pela ' + R.nome : ' · TomTom'}`; $('#rKm').textContent = km(R.comprimento_m) + ' KM';
    $('#rMin').textContent = hm(R.min_agora); $('#rSub').textContent = R.atraso_min > 1 ? `${R.atraso_min} min a mais pelo trânsito` : 'trânsito livre';
    $('#rDelay').textContent = '+' + R.atraso_min + ' min'; $('#rDelay').classList.toggle('hot', R.atraso_min > 1); $('#rFree').textContent = hm(R.min_livre);
    $('#rEta').textContent = new Date(Date.now() + R.min_agora * 60000).toTimeString().slice(0, 5);
    $('#rNote').textContent = `trânsito medido às ${(R.medido || '').split(' ').pop()} · de carro` + ({ baixando: ' · baixando o mapa 3D da região (alguns minutos, só da primeira vez)…', indisponivel: ' · mapa 3D indisponível (falta o duckdb)' }[R.mapa] || '');
    desenharMini();
    clearTimeout(preencher.mapa);   // mapa baixando: confere de novo daqui a pouco (caso o aviso de pronto se perca)
    if (R.mapa === 'baixando') preencher.mapa = setTimeout(() => { if (cenaPedida === 'rota') mostrar('rota', { ...ultimaRota, refazer: true }); }, 45000);
  } else if (nome === 'transito') {
    const r = d.resumo || {}; $('#tHora').textContent = d.medido || '';
    $('#tResumo').textContent = ['lentidão', 'via interditada', 'acidente', 'obras', 'alagamento'].filter((k) => r[k]).map((k) => `${r[k]} ${k}`).join(' · ') || 'sem ocorrências agora';
    $('#tLista').innerHTML = (d.ocorrencias || []).filter((o) => o.tipo === 'lentidão').slice(0, 5)
      .map((o) => `<a><span>${esc(o.de || 'via')}${o.para ? ' → ' + esc(o.para) : ''}<small>+${o.atraso_min} min · ${String(o.km).replace('.', ',')} km</small></span></a>`).join('');
  } else if (nome === 'noticias') {
    $('#nTitulo').textContent = d.tema ? `Notícias · ${d.tema}` : 'Notícias · principais de hoje'; $('#nHora').textContent = d.medido || '';
    $('#nLista').textContent = d.itens && d.itens.length ? `${d.itens.length} manchetes no palco · clique num card para ler` : 'nada encontrado';
  } else if (nome === 'eu') {
    painelEu(d);
  } else if (nome === 'treino') {
    $('#tDia').textContent = (d.dia || '').toUpperCase();
    $('#tTexto').textContent = d.texto || 'Sem treino na Rotina.md';
    $('#tPassos').textContent = d.passos && d.passos.length ? d.passos.map((p) => p.nome.toLowerCase()).join(' · ') : d.texto ? 'grupo não reconhecido' : `escreva "- Treino: peito e tríceps" em ${d.dia} na Rotina.md`;
    $('#tRecup').innerHTML = resumoRecuperacao(d.recuperacao);
  }
}
function desenharMini() {
  const c = $('#mini'), R = rotaCartao; if (!R || !R.rota) return;
  const r = c.getBoundingClientRect(); if (!r.width) return;
  const dpr = Math.min(2, devicePixelRatio || 1); if (c.width !== Math.round(r.width * dpr)) { c.width = r.width * dpr; c.height = r.height * dpr; }
  const m = c.getContext('2d'), pts = R.rota; m.setTransform(dpr, 0, 0, dpr, 0, 0); m.clearRect(0, 0, r.width, r.height);
  let x0 = 1e9, x1 = -1e9, z0 = 1e9, z1 = -1e9; for (const [x, z] of pts) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); z0 = Math.min(z0, z); z1 = Math.max(z1, z); }
  const k = Math.min((r.width - 16) / (x1 - x0 || 1), (r.height - 16) / (z1 - z0 || 1)), ox = (r.width - (x1 - x0) * k) / 2, oz = (r.height - (z1 - z0) * k) / 2;
  const P2 = ([x, z]) => [ox + (x - x0) * k, oz + (z - z0) * k];
  m.lineWidth = 2; m.strokeStyle = '#ff9a2e'; m.globalAlpha = .9; m.beginPath(); pts.forEach((q, i) => { const [a, b] = P2(q); i ? m.lineTo(a, b) : m.moveTo(a, b); }); m.stroke();
  m.strokeStyle = '#ff3b1f'; m.lineWidth = 3; (R.lentos || []).forEach((s) => { m.beginPath(); let on = false;
    (R.indices || []).forEach((ix, i) => { if (ix >= s.de && ix <= s.ate) { const [a, b] = P2(pts[i]); on ? m.lineTo(a, b) : m.moveTo(a, b); on = true; } }); m.stroke(); });
  const pos = atual && atual.nome === 'rota' ? atual.miniPos : -1;
  if (pos >= 0) { const [a, b] = P2(pts[Math.min(pts.length - 1, Math.floor(pos * (pts.length - 1)))]); m.fillStyle = '#fff'; m.shadowColor = '#ff7a12'; m.shadowBlur = 10; m.beginPath(); m.arc(a, b, 3.5, 0, Math.PI * 2); m.fill(); }
}
const DIAS = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado'];
function relogioTopo() {
  const d = new Date(), hh = d.toTimeString().slice(0, 8);
  $('#segHora').textContent = `${DIAS[d.getDay()]} · ${hh}`; $('#hHora').textContent = hh;
  $('#hData').textContent = d.toLocaleDateString('pt-BR', { weekday: 'long', day: 'numeric', month: 'long' });
}
setInterval(relogioTopo, 1000); relogioTopo();
// No PC os cartões ficam todos à vista: preenche ao abrir e de tempos em tempos (o trajeto, só quando a cena dele não está aberta).
async function atualizarCartoes() {
  for (const nome of ['agenda', 'musica', 'treino', 'rota']) {
    if (document.hidden || nome === cenaPedida) continue;
    try { preencher(nome, await dadosDa(nome)); } catch (e) { if (e instanceof dados.SemPareamento) return; }
  }
}
setTimeout(atualizarCartoes, 800); setInterval(atualizarCartoes, 5 * 60000);
// Agenda sincronizada: confere a cada minuto e logo depois de cada resposta (ela pode ter marcado ou desmarcado algo).
// Mudou: atualiza o cartão e, se a cena da agenda está aberta, refaz o holograma com os itens novos.
let agendaVista = '';
async function sincronizarAgenda() {
  if (document.hidden) return;
  try {
    const d = await dadosDa('agenda'), chave = JSON.stringify(d);
    if (chave === agendaVista) return;
    const primeira = !agendaVista; agendaVista = chave; preencher('agenda', d);
    if (!primeira && cenaPedida === 'agenda' && atual && atual.nome === 'agenda' && !atual.out) mostrar('agenda', { refazer: true });
  } catch {}
}
setInterval(sincronizarAgenda, 60000); setTimeout(sincronizarAgenda, 1000);
// música aberta: acompanha a troca de faixa e o play/pause (a cena troca a capa sem refazer o aparelho)
setInterval(async () => {
  if (document.hidden || (cenaPedida !== 'musica' && innerWidth < 900)) return;   // PC: o cartão fica sempre à vista
  try { const d = await dadosDa('musica'); preencher('musica', d); if (atual && atual.nome === 'musica' && !atual.out && atual.atualizar) await atual.atualizar(d); } catch {}
}, 3000);

// ---------- Friday ao vivo ----------
const ESTADOS = { idle: 'pronta', listening: 'ouvindo', thinking: 'pensando', speaking: 'falando' };
// pedidos sem ferramenta (hora, treino) e reserva para quando o cérebro responde de memória
const PALAVRAS = [[/\bsobre mim\b|\bo que voc[eê] sabe (de|sobre) mim|\bmeu (perfil|painel)\b/i, 'eu'], [/\bcomo voc[eê] [eé](?![a-zà-ú])|\bseu rosto\b|\bsua cara\b/i, 'rosto'], [/\bque horas\b|\bhora certa\b|\bhoras s[aã]o\b/i, 'relogio'], [/\btreino\b|\bacademia\b|\bmalhar\b|\bmuscula/i, 'treino'],
  [/\bagenda\b|\bcompromisso|\breuni[aã]o\b|\bo que (eu )?tenho\b/i, 'agenda'], [/\btrajeto\b|\bquanto tempo .* (at[eé]|pra|para)(?![a-zà-ú])|\btr[aâ]nsito .*\b(at[eé]|pra|para)\b/i, 'rota'], [/\btr[aâ]nsito\b|\bengarrafamento\b|\blentid[aã]o\b/i, 'transito'],
  [/\bm[uú]sica\b|\btocando\b|\bspotify\b/i, 'musica']];
// enquanto ela pensa: o cérebro, com a região da tarefa acesa (pela pergunta)
const TAREFAS = [[/not[ií]cia|manchete/i, 'noticias'], [/agenda|compromisso|reuni|amanh[aã]|hoje/i, 'agenda'], [/m[uú]sica|tocando|spotify/i, 'musica'], [/tr[aâ]nsito|rota|trajeto|chegar|caminho/i, 'rota'],
  [/treino|academia|m[uú]scul/i, 'treino'], [/urgente|r[aá]pido|socorro/i, 'urgente'], [/foto|imagem|v[ií]deo|print/i, 'imagem'], [/triste|feliz|cansad|ansios|humor/i, 'humor']];
let dicaEm = 0, legendaTimer = 0, oQueEleDisse = '', cenaDoPedido = null;
function legenda(texto, quem) {
  const cap = $('#caption'); clearInterval(legendaTimer);
  if (quem === 'eu') { cap.innerHTML = `<span class="eu">${esc(texto)}</span>`; return; }
  const ws = texto.split(/\s+/).filter(Boolean); cap.innerHTML = ws.map((w) => `<span class="w">${esc(w)}</span>`).join(' ');
  const spans = [...cap.querySelectorAll('.w')]; let i = 0;
  legendaTimer = setInterval(() => { if (i >= spans.length) return clearInterval(legendaTimer); spans[i++].classList.add('said'); }, 300);   // sem as marcas de tempo da voz: ~3 palavras/s
}
const ultimos = [];   // últimos eventos e trocas de cena (depuração: window.sexta.ultimos)
let marcaPendente = null, cameraPendente = null;
// a cena pede para redesenhar as pílulas (chegou a posição do celular, ela marcou um lugar)
document.addEventListener('sexta:filtros', () => { if (atual && !atual.out && atual.nome === 'transito') mostrarFiltros('transito'); });
function evento(ev) {
  if (!ev || !ev.type) return;
  if (ev.type !== 'level') { ultimos.push([new Date().toTimeString().slice(0, 8), ev.type, ev.cena || ev.state || (ev.text || '').slice(0, 60)]); ultimos.splice(0, ultimos.length - 30); }
  if (ev.type === 'hello') { if (ev.assistente && ev.assistente.nome) { nomeAssistente = P.nome = ev.assistente.nome.toUpperCase(); $('#marca').textContent = nomeAssistente; document.title = ev.assistente.nome; }
    if (ev.assistente && ev.assistente.usuario) $('#euCartao').textContent = ev.assistente.usuario; $('#state').textContent = ESTADOS[ev.state] || 'pronta';
    online(true); }
  else if (ev.type === 'state') { $('#state').textContent = ESTADOS[ev.state] || ev.state; alvoEnergia = ev.state === 'speaking' ? 1.4 : ev.state === 'thinking' ? 1.0 : .7;
    if (ev.state === 'thinking') pip.pensar((TAREFAS.find(([re]) => re.test(oQueEleDisse)) || [0, 'agenda'])[1]);   // o cérebro do canto acende
    if (ev.state === 'idle') pip.descansar(4); }
  else if (ev.type === 'level') alvoEnergia = .8 + Math.min(1.6, (ev.value || 0) * 1.8);
  else if (ev.type === 'heard') { legenda(ev.text || '', 'eu'); oQueEleDisse = ev.text || ''; const c = PALAVRAS.find(([re]) => re.test(oQueEleDisse)); cenaDoPedido = c ? c[1] : null;
    if (/\bnot[ií]cias?\b|\bmanchetes?\b/i.test(oQueEleDisse)) { cenaDoPedido = null; mostrar('noticias', { tema: temaDaFala(oQueEleDisse) }); } }
  else if (ev.type === 'reply') {   // a resposta chegou: a cena do assunto (se a ferramenta já não trouxe), senão o cérebro recolhe
    legenda(ev.text || ''); setTimeout(sincronizarAgenda, 4000);   // a agenda do Google leva uns segundos para refletir
    if (Date.now() - dicaEm > 30000 && cenaDoPedido) mostrar(cenaDoPedido);
    else if (cenaPedida === 'cerebro') setTimeout(() => { if (cenaPedida === 'cerebro') mostrar('orbe'); }, 2500);
    cenaDoPedido = null; }
  else if (ev.type === 'sexta' && ev.mapa) {   // o mapa 3D da região terminou de baixar: remonta o trajeto se ele está na tela
    if (cenaPedida === 'rota' && ev.cena === 'rota') mostrar('rota', { ...ultimaRota, refazer: true });
    if (cenaPedida === 'transito' && ev.cena === 'transito' && !ev.zona && !ev.predios) mostrar('transito', { refazer: true });
    if (ev.zona && atual && atual.camada && atual.zonaAtual && atual.zonaAtual() === ev.zona) atual.camada('zona-atualizar:' + ev.zona);
    if (ev.predios && atual && atual.camada) atual.camada('3d-atualizar');
    if (ev.massa && atual && atual.camada) atual.camada('massa-atualizar');
    if (ev.vias && atual && atual.camada) atual.camada('vias-atualizar'); }
  else if (ev.type === 'sexta' && ev.camera) {   // ela comanda a câmera: visão geral, zona, lugar, zoom
    dicaEm = Date.now(); const c = ev.camera;
    const aplicar = () => { if (!atual || atual.out) return;
      if (c.acao === 'geral') zerarGiro();
      else if (c.acao === 'aproximar' || c.acao === 'afastar') { mexeuEm = performance.now() / 1000; giro.zoom = Math.max(.002, Math.min(3, giro.zoom * (c.acao === 'aproximar' ? .45 : 2.2))); }
      else if (c.acao === 'zona' && atual.camada) { atual.camada('z:' + c.zona); mostrarFiltros('transito'); }
      else if (c.acao === 'lugar' && P.voar) P.voar(c.x, c.z, 1800); };
    if (atual && !atual.out && (atual.nome === 'transito' || (atual.nome === 'rota' && c.acao !== 'zona'))) aplicar();
    else { cameraPendente = aplicar; mostrar('transito'); } }
  else if (ev.type === 'sexta' && ev.marca_removida) { if (atual && !atual.out && atual.nome === 'transito' && atual.camada) { atual.camada('marca-removida'); mostrarFiltros('transito'); } }
  else if (ev.type === 'sexta' && ev.marca) {   // "marca a Avenida Paulista": pin no mapa da cidade e a câmera vai até lá
    dicaEm = Date.now();
    if (atual && !atual.out && atual.nome === 'transito' && atual.marcar) atual.marcar(ev.marca);
    else { marcaPendente = ev.marca; mostrar('transito'); } }
  else if (ev.type === 'sexta' && CENAS[ev.cena]) { dicaEm = Date.now(); pip.pensar(ev.cena); mostrar(ev.cena, ev.cena === 'rota' && ev.destino ? { destino: ev.destino, origem: ev.origem || '', via: ev.via || '' } : null); }
  else if (ev.type === 'ponte') online(ev.ok ? true : false);
  else if (ev.type === 'confirm' && ev.id) {   // ação que pede o seu OK (apagar, limpar, desligar...): o mesmo botão da ilha
    const c = $('#confirmar'); c.dataset.id = ev.id; $('#confirmarTexto').textContent = ev.summary || 'Confirmar a ação?'; c.hidden = false; }
}
dados.ouvir(evento);

// ---------- Painel "sobre mim" (só leitura: quem muda os dados é ela, conversando) ----------
const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
const reais = (v) => 'R$ ' + v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
// "Nome: Fulano" vira uma ficha com rótulo e valor; frase solta vira uma ficha de texto (ocupa duas colunas)
function fichas(itens) {
  return itens.length ? `<div class="fichas">${itens.map((t) => { const m = t.match(/^([^:]{2,22}):\s*(.+)$/);
    return m ? `<div class="ficha"><small>${esc(m[1])}</small>${esc(m[2])}</div>` : `<div class="ficha texto">${esc(t)}</div>`; }).join('')}</div>` : '';
}
function saudeHtml(s, peca) {
  if (!s || (!s.medidas.length && !s.exames.length && !s.sono.length)) return `<div class="vazio">nada anotado ainda (conte peso, altura ou o resultado do exame e ${peca.replace('peça para ', '')} guarda)</div>`;
  const medidas = s.medidas.map((m) => { const v = m.valor.match(/^(.*?)\s*\(([^)]*)\)$/);
    return `<div class="ficha"><small>${esc(m.nome)}</small><strong>${esc(v ? v[1] : m.valor)}</strong>${v ? `<span class="vazio">${esc(v[2])}</span>` : ''}</div>`; });
  const exames = s.exames.slice().reverse().map((e) => `<div class="ficha"><small>${esc(e.nome)}</small><strong>${esc(e.valor)}</strong><span class="vazio">${esc(e.data)}${e.ref ? ' · ref. ' + esc(e.ref) : ''}</span></div>`);
  return `<div class="fichas">${medidas.join('')}${exames.join('')}</div>` + (s.sono.length ? `<ul style="margin-top:8px">${s.sono.map((t) => `<li><span>${esc(t)}</span></li>`).join('')}</ul>` : '');
}
// Ficha de bioimpedância (no palco, ao lado do corpo): as medidas que ela anotou no Saúde.md; o que falta fica "—"
const BIO = [['Altura', /altura/i], ['Peso', /^peso/i], ['IMC', /imc/i], ['Gordura', /gordura(?! visceral)|% ?de gordura/i], ['Massa muscular', /massa muscular|músculo/i],
  ['Gordura visceral', /visceral/i], ['Água corporal', /água|agua/i], ['Massa óssea', /óssea|ossea/i], ['Metabolismo basal', /metabolismo|tmb/i], ['Idade metabólica', /idade metab/i]];
function fichaBio(s) {
  const med = (s && s.medidas) || [], valor = (re) => { const m = med.find((x) => re.test(x.nome)); return m ? m.valor.replace(/\s*\([^)]*\)$/, '') : ''; };
  const num = (t) => parseFloat(String(t).replace(',', '.'));
  const vals = BIO.map(([nome, re]) => [nome, valor(re)]);
  const alt = num(vals[0][1]), peso = num(vals[1][1]);
  if (!vals[2][1] && alt > 0 && peso > 0) { const m = alt > 3 ? alt / 100 : alt; vals[2][1] = (peso / (m * m)).toFixed(1).replace('.', ','); }   // IMC calculado
  const datas = med.map((x) => (x.valor.match(/\(([^)]*)\)$/) || [])[1]).filter(Boolean);
  $('#bioData').textContent = datas.length ? 'atualizado ' + datas[datas.length - 1] : 'aguardando a bioimpedância';
  $('#bioFichas').innerHTML = vals.map(([n, v]) => `<div class="ficha"><small>${n}</small><b${v ? '' : ' class="vazio"'}>${v ? esc(v) : '—'}</b></div>`).join('');
  $('#bio').hidden = false;
}
// ---------- Recuperação e força (Treinos.md, via workout_log) ----------
const ESTADO_RECUP = (dias) => dias === undefined || dias === null || dias >= 5 ? 'pronto' : dias <= 2 ? 'machucado' : 'recuperando';
const haDias = (d) => d === 0 ? 'hoje' : d === 1 ? 'ontem' : `há ${d} dias`;
// "● peito hoje · ● costas ontem · ● ombro há 6 dias": uma bolinha com a cor da recuperação por grupo já treinado
function resumoRecuperacao(rec) {
  const itens = Object.entries(rec || {}).filter(([k]) => !k.startsWith('Ombro_') || k === 'Ombro_frontal')
    .map(([k, d]) => [k === 'Ombro_frontal' ? 'ombro' : k.replace('_', ' ').toLowerCase(), d]).sort((a, b) => a[1] - b[1]).slice(0, 8);
  return itens.map(([n, d]) => `<span class="recup ${ESTADO_RECUP(d)}"><i></i>${esc(n)} ${haDias(d)}</span>`).join(' · ');
}
// fichas "Força": uma por exercício com a última carga, a frase da tendência e um mini gráfico de linha (desenhado depois, no canvas)
function forcaHtml(lista) {
  if (!lista || !lista.length) return '';
  const kg = (v) => String(v).replace('.', ',') + ' kg';
  return `<div class="fichas">${lista.slice(0, 8).map((f, i) => `<div class="ficha forca ${esc(f.tendencia)}"><small>${esc(f.nome)}</small><strong>${kg(f.para)}${f.tendencia === 'sobe' ? ' ↑' : f.tendencia === 'cai' ? ' ↓' : ''}</strong>`
    + `<canvas data-forca="${i}" width="220" height="44"></canvas><span class="vazio">${esc(f.frase)}</span></div>`).join('')}</div>`;
}
function desenharForca(lista) {
  for (const c of document.querySelectorAll('#eu canvas[data-forca]')) {
    const f = lista[+c.dataset.forca]; if (!f) continue;
    const r = c.getBoundingClientRect(), dpr = devicePixelRatio || 1; c.width = Math.max(1, Math.round(r.width * dpr)); c.height = Math.round(44 * dpr);
    const ctx = c.getContext('2d'); ctx.scale(dpr, dpr); const w = r.width, h = 44, pts = f.pontos, pad = 6;
    const vs = pts.map((p) => p[1]), lo = Math.min(...vs), hi = Math.max(...vs), esc_ = hi - lo || 1;
    const X = (i) => pts.length > 1 ? pad + i / (pts.length - 1) * (w - pad * 2) : w / 2, Y = (v) => h - pad - (v - lo) / esc_ * (h - pad * 2 - 8) - 4;
    ctx.strokeStyle = 'rgba(255,154,46,.25)'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(pad, h - 1); ctx.lineTo(w - pad, h - 1); ctx.stroke();
    if (pts.length > 1) { const gr = ctx.createLinearGradient(0, 0, 0, h); gr.addColorStop(0, 'rgba(255,122,18,.28)'); gr.addColorStop(1, 'rgba(255,122,18,0)');
      ctx.beginPath(); ctx.moveTo(X(0), h - 1); pts.forEach((p, i) => ctx.lineTo(X(i), Y(p[1]))); ctx.lineTo(X(pts.length - 1), h - 1); ctx.closePath(); ctx.fillStyle = gr; ctx.fill();
      ctx.strokeStyle = '#ff9a2e'; ctx.lineWidth = 1.6; ctx.lineJoin = 'round'; ctx.beginPath(); pts.forEach((p, i) => i ? ctx.lineTo(X(i), Y(p[1])) : ctx.moveTo(X(i), Y(p[1]))); ctx.stroke(); }
    ctx.fillStyle = '#ff9a2e'; pts.forEach((p, i) => { ctx.beginPath(); ctx.arc(X(i), Y(p[1]), i === pts.length - 1 ? 3 : 2, 0, Math.PI * 2); ctx.fill(); });
    ctx.fillStyle = '#8f96a3'; ctx.font = `500 8.5px ${getComputedStyle(document.documentElement).getPropertyValue('--mono')}`; ctx.textBaseline = 'alphabetic';
    ctx.textAlign = 'left'; ctx.fillText(pts[0][0], pad, h - 3); if (pts.length > 1) { ctx.textAlign = 'right'; ctx.fillText(pts[pts.length - 1][0], w - pad, h - 3); }
  }
}
function treinoHtml(t, peca) {
  const hoje = t.texto ? `<div class="grande">${esc(t.texto)}</div>` : `<div class="vazio">sem treino hoje na Rotina.md (${peca})</div>`;
  const rec = resumoRecuperacao(t.recuperacao), hist = (t.historico || []).map((h) => `<li><b>${esc(h.dia + ' ' + h.data)}</b><span>${esc(h.texto)}${h.exercicios.length ? ' — ' + esc(h.exercicios.join('; ')) : ''}</span></li>`);
  return hoje + (rec ? `<div class="recups">${rec}</div>` : '') + (hist.length ? `<ul style="margin-top:8px">${hist.join('')}</ul>` : '');
}
function painelEu(d) {
  const lista = (itens, vazio) => itens && itens.length ? `<ul>${itens.join('')}</ul>` : `<div class="vazio">${vazio}</div>`;
  const li = (t, b = '') => `<li>${b ? `<b>${esc(b)}</b>` : ''}<span>${esc(t)}</span></li>`;
  const peca = `peça para ${esc(d.assistente || 'ela')} anotar`;
  const quando = (iso) => { const x = new Date(iso); return isNaN(x) ? '' : x.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' }) + ' ' + x.toTimeString().slice(0, 5); };
  const g = d.gastos || {}, mes = g.mes ? MESES[+g.mes.slice(5) - 1] : '';
  const agendaItens = [...document.querySelectorAll('#aItens .it')].map((it) => li(it.querySelector('span').textContent, it.querySelector('b')?.textContent || ''));
  const bloco = (titulo, conteudo, extra = '', largo = false) => `<div class="bloco${largo ? ' largo' : ''}"><h3>${titulo}${extra ? `<i>${extra}</i>` : ''}</h3>${conteudo}</div>`;
  $('#euTitulo').textContent = d.nome; $('#euCartao').textContent = d.nome;
  $('#euSub').textContent = `só leitura · quem muda é ${d.assistente || 'ela'}, conversando`;
  $('#euGrade').innerHTML = [
    bloco('Agenda', lista(agendaItens, 'nada marcado'), $('#aTitulo').textContent.replace('Agenda · ', '')),
    bloco('Rotina de hoje', lista(d.rotina.map((t) => li(t)), 'nada na Rotina.md para hoje'), d.dia),
    bloco('Lembretes', lista(d.lembretes.map((r) => li(r.texto, quando(r.quando))), 'nenhum lembrete')),
    bloco('Treino', treinoHtml(d.treino, peca), d.dia),
    bloco('Força', forcaHtml(d.forca) || `<div class="vazio">nenhuma carga registrada (conte o treino com os exercícios e ${peca.replace('peça para ', '')} anota)</div>`, d.forca && d.forca.length ? `${d.forca.length} exercícios` : '', true),
    bloco('Gastos do mês', g.qtd ? `<div class="grande">${reais(g.total)}</div>${lista(g.categorias.map(([c, v]) => li(reais(v), c)), '')}` : `<div class="vazio">nenhum gasto anotado em ${mes} (${peca})</div>`, g.qtd ? `${g.qtd} gastos` : mes),
    bloco('Metas', lista(d.metas.map((t) => li(t)), `nenhuma meta ainda (${peca} no Eu.md)`)),
    bloco('Saúde e sono', saudeHtml(d.saude, peca), '', true),
    bloco('Projetos', lista(d.projetos.map((p) => `<li><span><b style="display:inline;color:var(--fg);font:600 13px var(--ui)">${esc(p.nome)}</b> — ${esc(p.resumo)}</span></li>`), 'nenhum projeto no cofre'), `${d.projetos.length}`),
    bloco(`O que ${esc(d.assistente || 'ela')} sabe de você`, fichas([...d.quem, ...d.observacoes]) || '<div class="vazio">ainda nada</div>', '', true),
  ].join('');
  $('#eu').hidden = false;
  desenharForca(d.forca || []);
  fichaBio(d.saude);
}
$('#euFechar').addEventListener('click', (e) => { e.stopPropagation(); mostrar('orbe'); });

// ---------- Filtros da cena (chips no topo do palco) ----------
const CATEGORIAS = [['para você', 'Para você'], ['', 'Principais'], ['tecnologia inteligência artificial', 'Tecnologia e IA'], ['política Brasil', 'Política'], ['economia', 'Economia'], ['entretenimento', 'Entretenimento']];
let grupoAberto = null;   // o grupo de filtros do mapa com o menu aberto
function mostrarFiltros(nome, d, extra) {
  const nav = $('#filtros'); let html = '';
  const comGrupos = !!(atual && atual.grupos && atual.nome === nome);   // cenas com pílulas próprias (mapa, treino)
  if (!comGrupos) grupoAberto = null;
  if (nome === 'noticias') {
    const tema = (extra && extra.tema) || '';
    html = CATEGORIAS.map(([t, r]) => `<button type="button" data-tema="${esc(t)}" class="${t === tema ? 'on' : ''}">${r}</button>`).join('');
    if (tema && !CATEGORIAS.some(([t]) => t === tema)) html = `<button type="button" class="on" data-tema="${esc(tema)}">${esc(tema)}</button>` + html;
  } else if (nome === 'rota') {   // no trajeto, as pílulas continuam: voltar ao mapa da cidade ou trocar o sentido
    const o = ((extra && extra.origem) || '').toLowerCase(), de = ((extra && extra.destino) || '').toLowerCase();
    html = `<button type="button" data-cena="transito">‹ Mapa da cidade</button><button type="button" data-camada="apresentar">▶ Apresentar</button><span class="sep"></span>`
      + `<button type="button" data-rota="casa>trabalho" class="${o === 'casa' && de === 'trabalho' ? 'on' : ''}">Casa → trabalho</button>`
      + `<button type="button" data-rota="trabalho>casa" class="${o === 'trabalho' && de === 'casa' ? 'on' : ''}">Trabalho → casa</button>`;
    // as rotas que a TomTom devolveu (principal e alternativas, como no Waze): cada uma pelo nome das vias principais
    const alts = (d && d.alternativas) || [];
    if (alts.length > 1) html += '<span class="sep"></span>' + alts.map((a) => `<button type="button" data-alt="${a.i}" class="${a.i === d.alternativa ? 'on' : ''}" title="${esc(a.nome)} · ${String(a.km).replace('.', ',')} km">${esc(a.curto)} · ${a.min_agora} min</button>`).join('');
  } else if (comGrupos) {
    // uma linha: pílulas simples ligam/desligam; as de grupo abrem um menu (a escolhida vira o rótulo da pílula)
    html = atual.grupos.map((gr) => {
      if (!gr.itens) return `<button type="button" data-camada="${gr.id}" class="${gr.on ? 'on' : ''}">${gr.rotulo}</button>`;
      const ligados = gr.itens.filter(([, , on]) => on), rot = gr.um && ligados.length ? ligados[0][1] : gr.rotulo + (ligados.length ? ` · ${ligados.length}` : '');
      return `<span class="grupo${grupoAberto === gr.id ? ' aberto' : ''}" data-grupo="${gr.id}"><button type="button" class="${ligados.length ? 'on' : ''}" data-abre="${gr.id}">${esc(rot)} <i>▾</i></button>`
        + `<span class="menu">${gr.itens.map(([id, r, on, rem]) => `<span class="item"><button type="button" data-camada="${esc(id)}" class="${on ? 'on' : ''}">${esc(r)}</button>${rem ? `<button type="button" data-camada="${esc(rem)}" class="tirar" title="Tirar do mapa e do histórico">×</button>` : ''}</span>`).join('')}</span></span>`;
    }).join('');
  }
  nav.innerHTML = html; nav.hidden = !html;
}
const refazerFiltros = () => { if (atual && !atual.out && atual.grupos) mostrarFiltros(atual.nome); };
document.addEventListener('pointerdown', (e) => { if (grupoAberto && !e.target.closest('#filtros')) { grupoAberto = null; refazerFiltros(); } });   // clicar fora fecha o menu
$('#filtros').addEventListener('click', (e) => {
  const b = e.target.closest('button'); if (!b) return; e.stopPropagation();
  if (b.dataset.tema !== undefined) mostrar('noticias', { tema: b.dataset.tema });
  else if (b.dataset.abre) { grupoAberto = grupoAberto === b.dataset.abre ? null : b.dataset.abre; refazerFiltros(); }
  else if (b.dataset.camada && b.dataset.camada.startsWith('r:')) { const [o, d] = b.dataset.camada.slice(2).split('>'); mostrar('rota', { origem: o, destino: d }); }
  else if (b.dataset.camada && atual && atual.camada) { atual.camada(b.dataset.camada);
    const gr = b.closest('.grupo'); if (gr && (atual.grupos || []).find((x) => x.id === gr.dataset.grupo && x.um)) grupoAberto = null;   // escolha única: o menu fecha
    refazerFiltros(); }
  else if (b.dataset.rota) { const [o, d] = b.dataset.rota.split('>'); mostrar('rota', { origem: o, destino: d }); }
  else if (b.dataset.alt !== undefined) { const { via, ...q } = ultimaRota; mostrar('rota', { ...q, alternativa: b.dataset.alt }); }   // outra rota da TomTom (sem a via pedida antes)
  else if (b.dataset.cena) mostrar(b.dataset.cena);
});

// ---------- Leitor de notícia (lê dentro do app; "Abrir no site" leva ao original) ----------
let leitura = 0;
const materias = new Map();   // link -> Promise da matéria (buscadas em segundo plano assim que os cards aparecem)
const buscarMateria = (link) => { if (!materias.has(link)) materias.set(link, dados.obter('sexta/materia', { url: link }).catch(() => ({}))); return materias.get(link); };
function preBuscar(d) { (d.itens || []).slice(0, 6).forEach((n, i) => setTimeout(() => buscarMateria(n.link), 400 + i * 350)); }
let lendo = null;
async function abrirLeitor(n) {
  const meu = ++leitura, corpo = $('#leitorCorpo'); lendo = n;
  document.querySelectorAll('#leitor .gosto button').forEach((b) => b.classList.remove('on'));
  $('#leitorSite').href = n.link; $('#leitor').hidden = false;
  const topo = `${n.imagem ? `<img src="${n.imagem}" alt="">` : ''}<small>${esc(n.fonte)}${n.quando ? ' · ' + esc(n.quando) : ''}</small><h2>${esc(n.titulo)}</h2>`;
  corpo.innerHTML = topo + `<p>${esc(n.resumo)}</p>` + '<div class="esqueleto"></div>'.repeat(3) + '<div class="esqueleto" style="width:70%"></div>';
  try {
    const m = await buscarMateria(n.link); if (meu !== leitura) return;
    const ps = (m.paragrafos || []).filter(Boolean);
    corpo.innerHTML = (m.imagem ? `<img src="${m.imagem}" alt="">` : n.imagem ? `<img src="${n.imagem}" alt="">` : '') + `<small>${esc(n.fonte)}${n.quando ? ' · ' + esc(n.quando) : ''}</small><h2>${esc(n.titulo)}</h2>`
      + (ps.length ? ps.map((p) => `<p>${esc(p)}</p>`).join('') : `<p>${esc(n.resumo)}</p><div class="vazio">Este site monta a matéria só no navegador: para ler inteira, abra no site.</div>`);
    if (m.link) $('#leitorSite').href = m.link;
    corpo.parentElement.scrollTop = 0;
  } catch { if (meu === leitura) corpo.insertAdjacentHTML('beforeend', '<div class="vazio">Não consegui carregar a matéria; abra no site.</div>'); }
}
function fecharLeitor() { leitura++; $('#leitor').hidden = true; if (atual && atual.voltar) atual.voltar(); }
$('#leitorVoltar').addEventListener('click', (e) => { e.stopPropagation(); fecharLeitor(); });
// 👍/👎: ela ajusta o peso do tema e da fonte (o "Para você" aprende), e a notícia não volta
document.querySelector('#leitor .gosto').addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-gostou]'); if (!b || !lendo) return; e.stopPropagation();
  document.querySelectorAll('#leitor .gosto button').forEach((x) => x.classList.toggle('on', x === b));
  const gostou = b.dataset.gostou === '1';
  await dados.enviar('sexta/gosto', { link: lendo.link, tema: lendo.tema || '', fonte: lendo.fonte || '', gostou }).catch(() => {});
  legenda(gostou ? `Anotado: vou trazer mais de "${lendo.tema || lendo.fonte}".` : `Anotado: vou trazer menos disso.`);
});
async function faixaMercado() {
  const m = await dados.obter('sexta/mercado').catch(() => null); if (!m || !m.itens || cenaPedida !== 'noticias') return;
  const fmt = (x) => x.moeda + (x.moeda ? ' ' : '') + x.valor.toLocaleString('pt-BR', { maximumFractionDigits: x.valor > 1000 ? 0 : 2 });
  $('#mercado').innerHTML = m.itens.map((x) => `<span><b>${esc(x.nome)}</b> ${fmt(x)}<i class="${x.var >= 0 ? 'sobe' : 'desce'}">${x.var >= 0 ? '▲' : '▼'} ${Math.abs(x.var).toFixed(1).replace('.', ',')}%</i></span>`).join('');
  $('#mercado').hidden = !m.itens.length;
}

// ---------- Player (como o do Orbit) ----------
const MARCA = [[/spotify/i, '#1ed760'], [/youtube|chrome|edge|opera|firefox|brave/i, '#ff3040'], [/vlc/i, '#ff8800']];
const ICONE = { play: $('#mPlay').innerHTML, pause: '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M8 5h3v14H8zM13 5h3v14h-3z"/></svg>' };
const nomeDoApp = (a = '') => /spotify/i.test(a) ? 'Spotify' : /opera/i.test(a) ? 'Opera GX' : /chrome/i.test(a) ? 'Chrome' : /edge/i.test(a) ? 'Edge' : /firefox/i.test(a) ? 'Firefox' : a.replace(/\.exe$/i, '').split(/[\\/.!]/).pop();
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
let musica = null;
function barraMusica() {   // a barra anda sozinha entre uma leitura e outra
  if (!musica || !musica.dur) { $('#mProg').style.width = '0'; $('#mPos').textContent = ''; return; }
  const pos = Math.min(musica.dur, (musica.pos || 0) + (musica.tocando ? (performance.now() - musica.em) / 1000 : 0));
  $('#mProg').style.width = (pos / musica.dur * 100) + '%'; $('#mPos').textContent = mmss(pos);
}
setInterval(barraMusica, 250);
$('#mBarra').addEventListener('click', (e) => {
  e.stopPropagation(); if (!musica || !musica.dur || !(musica.can || {}).seek || !musica.id) return;
  const r = $('#mBarra').getBoundingClientRect(), pos = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * musica.dur;
  musica = { ...musica, pos, em: performance.now() }; barraMusica();
  dados.enviar('media/seek_to', { id: musica.id, position: pos }).catch(() => {});
});

// ---------- Falar com ela ----------
// PC (janela do Orbit ou navegador no próprio PC): o mesmo microfone do Ctrl+Alt+F e a pergunta vai para o bot;
// a resposta, a voz no PC e a onda (níveis da voz dele e dela) chegam pelos eventos.
// Celular: grava aqui, manda o áudio, e a resposta volta com a voz dela em MP3, tocada aqui (a onda segue o som).
const noPC = dados.modo === 'pc' || ['127.0.0.1', 'localhost'].includes(location.hostname);
let gravando = null, somDela = null, ctxAudio = null;
const audioCtx = () => (ctxAudio ||= new (window.AudioContext || window.webkitAudioContext)());
function medidor(no, ctx) { const an = ctx.createAnalyser(), buf = new Uint8Array(512); an.fftSize = 512; no.connect(an);
  return () => { an.getByteTimeDomainData(buf); let s = 0; for (const v of buf) s += ((v - 128) / 128) ** 2; return Math.sqrt(s / buf.length); }; }
function responder(r) {
  if (!r || r.ok === false) { legenda(r && r.erro || 'Não consegui falar com ela agora.'); evento({ type: 'state', state: 'idle' }); return; }
  if (!r.reply) return;   // PC: a resposta vem pelos eventos
  evento({ type: 'state', state: 'speaking' }); evento({ type: 'reply', text: r.reply });
  if (!r.audio) return setTimeout(() => evento({ type: 'state', state: 'idle' }), r.reply.split(' ').length * 330);
  const el = new Audio('data:audio/mpeg;base64,' + r.audio), ctx = audioCtx(), src = ctx.createMediaElementSource(el), mede = medidor(src, ctx);
  src.connect(ctx.destination); somDela = mede;
  el.onended = () => { somDela = null; evento({ type: 'state', state: 'idle' }); };
  el.play().catch(() => { somDela = null; });
}
async function perguntar(texto) {
  texto = texto.trim(); if (!texto) return;
  evento({ type: 'heard', text: texto });
  try {
    if (noPC) { const r = await dados.enviar('ask', { text: texto, speak: true }); if (r && r.erroPonte) responder({ ok: false, erro: 'A Friday não respondeu (ela está ligada?).' }); return; }
    evento({ type: 'state', state: 'thinking' });
    responder(await dados.enviar('ask', { text: texto, voice: true }));
  } catch (e) { responder({ ok: false, erro: e instanceof dados.SemPareamento ? 'Pareie este aparelho no app da Friday primeiro.' : 'Não consegui falar com ela agora.' }); }
}
async function falar() {
  if (noPC) { const r = await dados.enviar('trigger').catch(() => null); if (!r || r.ok === false) legenda(r && r.erro === 'modo jogo' ? 'Modo jogo ligado: ela não escuta pelo PC agora.' : 'O microfone do PC não respondeu.'); return; }
  if (gravando) return gravando.stop();
  if (!window.MediaRecorder) return legenda('Este navegador não grava áudio.');
  let stream; try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { return legenda('Sem acesso ao microfone.'); }
  const tipo = ['audio/mp4', 'audio/webm'].find((t) => MediaRecorder.isTypeSupported(t)) || '', rec = new MediaRecorder(stream, tipo ? { mimeType: tipo } : undefined), partes = [];
  const ctx = audioCtx(); gravando = rec; gravando.mede = medidor(ctx.createMediaStreamSource(stream), ctx);
  $('#falaMic').classList.add('on'); evento({ type: 'state', state: 'listening' });
  const limite = setTimeout(() => rec.state === 'recording' && rec.stop(), 30000);
  rec.ondataavailable = (e) => e.data.size && partes.push(e.data);
  rec.onstop = async () => {
    clearTimeout(limite); stream.getTracks().forEach((t) => t.stop()); gravando = null; $('#falaMic').classList.remove('on');
    const blob = new Blob(partes, { type: rec.mimeType || tipo }); if (blob.size < 2000) return evento({ type: 'state', state: 'idle' });
    evento({ type: 'state', state: 'thinking' }); legenda('…', 'eu');
    try {
      const r = await dados.enviar('voice', blob);
      if (r && r.heard) { oQueEleDisse = r.heard; legenda(r.heard, 'eu'); const c = PALAVRAS.find(([re]) => re.test(r.heard)); cenaDoPedido = c ? c[1] : null; }
      responder(r);
    } catch { responder({ ok: false, erro: 'Não consegui mandar o áudio.' }); }
  };
  rec.start();
}
// a onda acompanha a voz dele (gravando no celular) e a dela (resposta tocando aqui)
setInterval(() => { const m = gravando ? gravando.mede : somDela; if (m) alvoEnergia = .8 + Math.min(1.6, m() * 9); }, 50);
$('#fala').addEventListener('submit', (e) => { e.preventDefault(); const i = $('#falaTexto'); perguntar(i.value); i.value = ''; i.blur(); });
$('#falaMic').addEventListener('click', falar);
document.querySelector('#c-musica .ctl').addEventListener('click', async (e) => {
  const b = e.target.closest('[data-midia]'); if (!b || b.disabled) return; e.stopPropagation();
  if (b.dataset.midia === 'play_pause' && musica) { musica = { ...musica, pos: musica.pos + (musica.tocando ? (performance.now() - musica.em) / 1000 : 0), em: performance.now(), tocando: !musica.tocando };
    $('#mPlay').innerHTML = musica.tocando ? ICONE.pause : ICONE.play; $('#mPausa').textContent = musica.tocando ? '' : ' · pausado'; }   // já mostra; o player confirma depois
  await dados.enviar('media/' + b.dataset.midia, musica && musica.id ? { id: musica.id } : {}).catch(() => {});
  setTimeout(async () => { try { const d = await dadosDa('musica'); preencher('musica', d); if (atual && atual.nome === 'musica' && atual.atualizar) atual.atualizar(d); } catch {} }, 700);
});

$('#confirmar').addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-ok]'); if (!b) return;
  const c = $('#confirmar'), id = c.dataset.id; c.hidden = true;
  const r = await dados.enviar('confirm', { id, ok: b.dataset.ok === '1' }).catch(() => null);
  if (r && r.msg) legenda(r.msg);
});

// ---------- Controles ----------
// cartões da barra lateral: clicar abre o holograma do assunto (clicar no aceso de novo recolhe para o orbe)
// trajeto para qualquer lugar: "de" vazio = no celular o GPS, no PC o padrão (casa de manhã, trabalho depois)
$('#rForm').addEventListener('submit', async (e) => {
  e.preventDefault(); const para = $('#rPara').value.trim(); if (!para) return;
  let de = $('#rDe').value.trim();
  if (!de && celular && navigator.geolocation) de = await new Promise((ok) => navigator.geolocation.getCurrentPosition(
    (p) => ok(`${p.coords.latitude.toFixed(6)},${p.coords.longitude.toFixed(6)}`), () => ok(''), { timeout: 8000, maximumAge: 60000 }));
  mostrar('rota', { destino: para, origem: de });
});
$('#side').addEventListener('click', (e) => { if (e.target.closest('form')) return; const c = e.target.closest('.card'); if (!c) return; const nome = c.id.slice(2);
  mostrar(cenaPedida === nome ? 'orbe' : nome); });
document.querySelectorAll('.card').forEach((c) => { c.tabIndex = 0; c.addEventListener('keydown', (e) => { if (e.key === 'Enter') c.click(); }); });
$('#dock').addEventListener('click', (e) => { const b = e.target.closest('button[data-cena]'); if (b) mostrar(b.dataset.cena); });
addEventListener('keydown', (e) => {
  if (e.target.closest && e.target.closest('input, textarea') || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = { 1: 'agenda', 2: 'musica', 3: 'relogio', 4: 'rota', 5: 'treino', 6: 'cerebro', 7: 'rosto', 8: 'eu', 9: 'noticias', 0: 'orbe' }[e.key];
  if (e.key === ' ') { e.preventDefault(); falar(); }
  else if (e.key === 'Enter') { e.preventDefault(); $('#falaTexto').focus(); }
  else if (k) mostrar(k);
  else if (e.key === 'c' || e.key === 'C') $('#dock').hidden = !$('#dock').hidden;
  else if (e.key === 'Escape' && !$('#leitor').hidden) fecharLeitor();
  else if (e.key === 'Escape' && !$('#eu').hidden) mostrar('orbe');
  else if (e.key === 't' || e.key === 'T') mostrar('transito');
  else if (e.key === 'f' || e.key === 'F') document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {});
});

// ---------- Laço ----------
let last = 0, t = 0, media = 1 / 60, ajustado = 0;
function quadro(now) {
  const dt = Math.min(.05, (now - (last || now)) / 1000); last = now; t += dt * (.9 + P.energy * .3);
  // qualidade automática do 3D: quadro médio lento (< ~52 fps) baixa a escala de pixels; folga (> ~58 fps) sobe de volta
  media = media * .95 + dt * .05;
  if (now - ajustado > 2000 && P.ok) {
    const antes = P.qual;
    if (media > 1 / 52 && P.qual > .6) P.qual = Math.max(.6, P.qual - .15); else if (media < 1 / 58 && P.qual < 1) P.qual = Math.min(1, P.qual + .1);
    if (P.qual !== antes) { ajustado = now; ajustarTamanho(P.S.w, P.S.h); }
  }
  alvoEnergia += (.7 - alvoEnergia) * dt * .8;   // sem eventos de nível, a energia volta ao repouso
  P.energy += (alvoEnergia - P.energy) * .08;
  if (P.fx) { P.fx.globalCompositeOperation = 'source-over'; P.fx.clearRect(0, 0, C.W, C.H); }
  if (P.ok) { desenharHolo(now / 1000, dt); pip.desenhar(now / 1000); }
  else if (atual) { descartar(atual.g); atual = null; }
  if (C.modo === 'word' && atual && !atual.out) soltar(true);
  desenhar(t, !!(atual && !atual.out), nomeAssistente);
  if (atual && atual.nome === 'rota' && !atual.out) desenharMini();
  requestAnimationFrame(quadro);
}
medirTudo();
if (tem3d) { preCarregar(); pip.iniciar().then(() => pip.medir()).catch((e) => console.warn('cérebro do canto', e)); }
requestAnimationFrame(quadro);
const inicial = (location.hash.match(/cena=(\w+)/) || [])[1];
if (inicial) mostrar(inicial); else if (dados.modo === 'demo') mostrar('agenda');
window.sexta = { mostrar, evento, THREE, P, ultimos, get atual() { return atual; }, abrirLeitor, giro };   // depuração (DevTools)
