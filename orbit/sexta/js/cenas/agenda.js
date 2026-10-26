// Agenda: cartões de vidro empilhados (estilo aprovado: cartão escuro, faixa laranja, texto branco sem brilho), que
// sobem um a um da base de luz; o item feito fica apagado, com check e riscado. Dados: { dia, data, itens:[{h, t, done}] }.
import { THREE, P, TAU, ENERGY, ease, back, holoUniforms, segs, writing, textMesh, pedestal, enquadrar } from '../holo.js';

const MAX = 5;   // cartões que cabem na pilha; o resto vira "+N"

export async function criar(A) {
  const U = holoUniforms(-.2, 3), g = new THREE.Group(), cards = [], W2 = 1.95, H2 = .38;
  const itens = A.itens.length ? A.itens.slice(0, MAX) : [{ h: '—', t: 'Nada marcado', done: false, vazio: true }];
  if (A.itens.length > MAX) itens[MAX - 1] = { h: '+' + (A.itens.length - MAX + 1), t: 'outros compromissos', done: false };
  const card = (it) => {
    const c = new THREE.Group(), r = .05, L = [];
    L.push(-W2 / 2 + r, -H2 / 2, 0, W2 / 2, -H2 / 2, 0, W2 / 2, -H2 / 2, 0, W2 / 2, H2 / 2 - r, 0, W2 / 2, H2 / 2 - r, 0, W2 / 2 - r, H2 / 2, 0,
           W2 / 2 - r, H2 / 2, 0, -W2 / 2, H2 / 2, 0, -W2 / 2, H2 / 2, 0, -W2 / 2, -H2 / 2 + r, 0, -W2 / 2, -H2 / 2 + r, 0, -W2 / 2 + r, -H2 / 2, 0);
    const edge = segs(U, L, it.done ? ENERGY[0] : ENERGY[1], .9);
    const fill = new THREE.Mesh(new THREE.PlaneGeometry(W2, H2), new THREE.MeshBasicMaterial({ color: 0x120c07, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide }));
    fill.position.z = -.003; fill.renderOrder = -2;   // fundo desenhado antes do texto (senão cobre as letras)
    const bar = new THREE.Mesh(new THREE.PlaneGeometry(.035, H2 - .04), new THREE.MeshBasicMaterial({ color: it.done ? 0x7a4a1a : 0xff7a12, transparent: true, opacity: 0, depthWrite: false }));
    bar.position.set(-W2 / 2 + .05, 0, -.001); bar.renderOrder = -1;
    const bx = -W2 / 2 + .17, s = .13;
    const B = [bx, -s / 2, .002, bx + s, -s / 2, .002, bx + s, -s / 2, .002, bx + s, s / 2, .002, bx + s, s / 2, .002, bx, s / 2, .002, bx, s / 2, .002, bx, -s / 2, .002];
    const caixa = segs(U, B, it.done ? ENERGY[0] : ENERGY[5], 1);
    const hr = textMesh(U, it.h, bx + .24, 0, .1, .002, { color: it.done ? '#9c7a55' : '#ffb24d', glow: '' });
    const tx = textMesh(U, it.t, bx + .66, 0, .1, .002, { color: it.done ? '#b9a48c' : '#ffffff', glow: '', maxW: W2 - 1.0 });
    const ck = [], cw = []; for (let i = 0; i <= 30; i++) { const u = i / 30, px = u < .4 ? bx + .02 + u / .4 * .035 : bx + .055 + (u - .4) / .6 * .08, py = u < .4 ? -.005 - u / .4 * .035 : -.04 + (u - .4) / .6 * .11; ck.push(px, py, .004); cw.push(u); }
    const chk = writing(U, ck, cw, ENERGY[0], .05);
    const strike = new THREE.Mesh(new THREE.PlaneGeometry(1, .014).translate(.5, 0, 0), new THREE.MeshBasicMaterial({ color: 0xc9b49a, transparent: true, opacity: 0, depthWrite: false }));
    strike.position.set(tx.position.x, 0, .005); strike.renderOrder = 4; strike.scale.x = .001; strike.full = tx.width * .97;
    c.add(fill, bar, edge, caixa, hr, tx, chk, strike); g.add(c); return { c, fill, bar, hr, tx, chk, strike, it };
  };
  const head = textMesh(U, `${A.dia} · ${A.data}`, 0, 0, .14, 0, { color: '#ffffff', glow: '', weight: 800, maxW: 2.0 });
  head.position.x = -head.width / 2 + .02;
  const headG = new THREE.Group(); headG.add(head); g.add(headG);
  itens.forEach((it) => cards.push(card(it)));
  const beam = []; for (let i = 0; i < 4; i++) { const a = i / 4 * TAU + .4; beam.push(Math.cos(a) * .9, 0, Math.sin(a) * .9, Math.cos(a) * .2, 2.4, Math.sin(a) * .2); }
  g.add(segs({ ...U, uYmin: { value: -.2 }, uYmax: { value: 3 } }, beam, ENERGY[1], .2));
  g.add(pedestal(U, 1.1));
  const gap = .5, topo = 1.95, n = cards.length;
  // o quadro: da base até o título, na largura dos cartões (a pilha encolhe quando tem poucos itens)
  const quadro = new THREE.Box3(new THREE.Vector3(-W2 / 2 - .1, .1, -.3), new THREE.Vector3(W2 / 2 + .1, 2.75, .3));
  let t0 = null;
  const self = { g, U, finished: false, tag: `HOLO · <b>agenda</b> · ${A.rotulo || ''}`, frame: (tt, dt, hh) => {
    if (t0 === null) t0 = tt; const tc = tt - t0;
    const a = Math.sin(tt * .2) * .2;
    enquadrar(quadro, new THREE.Vector3(Math.sin(a), .12, Math.cos(a)), { margem: 1.0 });
    headG.position.y = 2.6 + Math.sin(tt * 1.1) * .02; head.write.value = ease((tc - .3) / 1.0); headG.rotation.y = a * .6;
    cards.forEach((o, k) => {
      const t1 = 1.2 + k * 1.3, up = back((tc - t1) / 1.0);
      o.c.position.set(0, .2 + (topo - k * gap - (MAX - n) * 0) * up, -k * .05 + Math.sin(tt * 1.3 + k) * .015); o.c.rotation.set(-.08, a * .6, 0);
      const f = ease((tc - t1) / .8) * hh.vis; o.fill.material.opacity = .82 * f; o.bar.material.opacity = f; o.c.visible = tc > t1;
      o.hr.write.value = ease((tc - t1 - .6) / .4); o.tx.write.value = ease((tc - t1 - .8) / .9);
      o.chk.write.value = o.it.done ? ease((tc - t1 - 1.6) / .4) : 0; const sk = o.it.done ? ease((tc - t1 - 1.9) / .5) : 0;
      o.strike.scale.x = Math.max(.001, sk * o.strike.full); o.strike.material.opacity = sk > 0 ? .9 * hh.vis : 0;
    });
    if (!hh.out) U.uReveal.value = Math.min(1, tc / 1.2);
    if (tc > 1.2 + n * 1.3 + 3) self.finished = true;
  } };
  return self;
}

// Eventos da ponte (/orbit/agenda: de agora até o fim de amanhã) -> o que a cena mostra: o que falta hoje; se hoje já
// acabou (ou está vazio), amanhã. Eventos de dia inteiro aparecem como "DIA".
const DIAS = ['DOMINGO', 'SEGUNDA', 'TERÇA', 'QUARTA', 'QUINTA', 'SEXTA', 'SÁBADO'];
const MESES = ['JANEIRO', 'FEVEREIRO', 'MARÇO', 'ABRIL', 'MAIO', 'JUNHO', 'JULHO', 'AGOSTO', 'SETEMBRO', 'OUTUBRO', 'NOVEMBRO', 'DEZEMBRO'];
export function montarAgenda(eventos, agora = new Date()) {
  const dia = (d) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`, amanha = new Date(agora); amanha.setDate(agora.getDate() + 1);
  const quando = (e) => new Date(e.start.length <= 10 ? e.start + 'T00:00:00' : e.start);
  const deHoje = eventos.filter((e) => dia(quando(e)) === dia(agora)), deAmanha = eventos.filter((e) => dia(quando(e)) === dia(amanha));
  const usarAmanha = !deHoje.length && deAmanha.length, lista = usarAmanha ? deAmanha : deHoje, d = usarAmanha ? amanha : agora;
  return {
    dia: (usarAmanha ? 'AMANHÃ, ' : 'HOJE, ') + DIAS[d.getDay()], data: `${d.getDate()} DE ${MESES[d.getMonth()]}`, amanha: !!usarAmanha,
    rotulo: `${lista.length} ${lista.length === 1 ? 'item' : 'itens'}`,
    itens: lista.map((e) => ({ h: e.start.length <= 10 ? 'DIA' : quando(e).toTimeString().slice(0, 5), t: e.title, done: !!e.done })),
  };
}
