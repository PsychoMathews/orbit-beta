// Camada 2D (canvas por cima do 3D): o orbe de energia da Friday, as partículas que formam palavras, o chão blueprint e
// a onda da voz. Também é a tela inteira quando não há WebGL (o orbe e os cartões continuam funcionando).
import { P, TAU, ENERGY, FONTE } from './holo.js';

// Orbe de energia (inspirado no "Mystic Orb", de Tycho Magnetic Anomaly; recriado em código, em laranja): dezenas de laços de luz
// enrolados numa esfera, girando e ondulando; quando ela fala, os laços pulsam e se soltam um pouco da superfície.
// Desempenho: o brilho largo é desenhado numa camada de 1/3 da resolução e ampliado (o borrado da ampliação faz o brilho, sem
// shadowBlur); os traços finos ficam numa camada própria do tamanho do orbe. Assim o orbe roda a 60 fps em tela 2×.
const ORBE = (() => {
  const curves = [], NC = 34, NP = 240;
  const cores = ['#ff5a00', '#ff7a12', '#ff9a2e', '#ffc27a', '#ff3b1f', '#fff1de'];
  for (let i = 0; i < NC; i++) curves.push({ n: 3 + (i % 5), psi: i * 1.71, th0: i * .37, tilt: [0, .55, -.55][i % 3], dir: i % 2 ? 1 : -1, cor: i % cores.length, sp: .45 + (i % 7) * .08 });
  const fina = document.createElement('canvas'), brilho = document.createElement('canvas');
  return { curves, NP, cores, fina, brilho, gf: fina.getContext('2d'), gb: brilho.getContext('2d') };
})();
function desenharOrbe(g, { cx, cy, R, t, energy: e, alpha: A }) {
  const O = ORBE, { curves, cores } = O, NP = P.celular ? 140 : O.NP, ex = Math.max(0, e - .7);
  const ry = t * .18, rx = .32 + Math.sin(t * .21) * .08, cY = Math.cos(ry), sY = Math.sin(ry), cX = Math.cos(rx), sX = Math.sin(rx);
  // halo: brilho difuso em volta da esfera
  g.save(); g.globalCompositeOperation = 'lighter';
  const halo = g.createRadialGradient(cx, cy, R * .55, cx, cy, R * 1.6);
  halo.addColorStop(0, `rgba(255,90,0,${.10 * A})`); halo.addColorStop(.55, `rgba(255,60,0,${(.10 + .08 * ex) * A})`); halo.addColorStop(1, 'rgba(255,40,0,0)');
  g.fillStyle = halo; g.beginPath(); g.arc(cx, cy, R * 1.6, 0, TAU); g.fill();
  // laços em coordenadas do orbe (raio 1), agrupados por cor e profundidade; os mesmos caminhos servem às duas camadas
  const paths = cores.map(() => [new Path2D(), new Path2D(), new Path2D()]);
  for (const c of curves) {
    const ct = Math.cos(c.tilt), st = Math.sin(c.tilt); let px0 = 0, py0 = 0, pb = -1;
    for (let k = 0; k <= NP; k++) {
      const u = k / NP, th = TAU * u + c.th0 + t * .12 * c.dir, y0 = .97 * Math.sin(c.n * TAU * u + c.psi + t * c.sp);
      const rr = Math.sqrt(1 - y0 * y0), wob = 1 + (.012 + .05 * ex) * Math.sin(u * 40 + t * 6 + c.psi);
      let x = rr * Math.cos(th) * wob, y = y0 * wob, z = rr * Math.sin(th) * wob;
      let y2 = y * ct - z * st, z2 = y * st + z * ct; y = y2; z = z2;                        // família de laços inclinada
      const x3 = x * cY + z * sY, z3 = -x * sY + z * cY; x = x3; z = z3;                     // giro da esfera
      y2 = y * cX - z * sX; z2 = y * sX + z * cX; y = y2; z = z2;
      const b = z > .25 ? 2 : z > -.35 ? 1 : 0, p = paths[c.cor][b];                         // frente, meio, fundo
      if (k && b === pb) p.lineTo(x, y); else { p.moveTo(k ? px0 : x, k ? py0 : y); p.lineTo(x, y); }
      px0 = x; py0 = y; pb = b;
    }
  }
  const depthA = [.22, .55, 1], M = 1.25;                                   // M: margem da camada em volta do orbe (em raios)
  const desenha = (cv, k, larga) => {                                      // k = pixels por px de tela
    const lado = Math.ceil(2 * M * R * k); if (cv.width !== lado) { cv.width = lado; cv.height = lado; }
    const c2 = cv === O.fina ? O.gf : O.gb; c2.setTransform(1, 0, 0, 1, 0, 0); c2.clearRect(0, 0, lado, lado);
    c2.setTransform(R * k, 0, 0, R * k, lado / 2, lado / 2); c2.globalCompositeOperation = 'lighter'; c2.lineCap = 'round';
    for (let ci = 0; ci < cores.length; ci++) for (let b = 0; b < 3; b++) {
      c2.strokeStyle = cores[ci]; c2.globalAlpha = depthA[b] * (larga ? .1 + .06 * ex : .9);
      c2.lineWidth = larga ? .03 + .012 * ex : Math.max(.8, R * .0045) / R; c2.stroke(paths[ci][b]);
    }
    c2.globalAlpha = larga ? .35 : .5 + .2 * ex; c2.strokeStyle = '#ff3b1f'; c2.lineWidth = larga ? .05 : .012;   // anel quente na borda
    c2.beginPath(); c2.arc(0, 0, 1.01, 0, TAU); c2.stroke();
  };
  desenha(O.brilho, .32, true); desenha(O.fina, 1, false);   // camada fina em 1×: acima disso o navegador perde os 60 fps
  const L = 2 * M * R; g.imageSmoothingEnabled = true;
  g.globalAlpha = A; g.drawImage(O.brilho, cx - L / 2, cy - L / 2, L, L);                   // brilho ampliado = borrado
  g.globalAlpha = A; g.drawImage(O.fina, cx - L / 2, cy - L / 2, L, L);
  g.restore();
}

export const C = { modo: 'orb', orbVis: 1, W: 1, H: 1, V: { x: 0, y: 0, w: 1, h: 1 }, orb: { x: 0, y: 0, R: 1 } };
const parts = [];

export function medir(canvas, palco, voz) {
  const dpr = Math.min(1.5, devicePixelRatio || 1);   // canvas 2D grande acima de 1,5x derruba o fps em tela 2x
  C.W = innerWidth; C.H = innerHeight; canvas.width = C.W * dpr; canvas.height = C.H * dpr;
  P.fx = canvas.getContext('2d'); P.fx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const s = palco.getBoundingClientRect(), v = voz.getBoundingClientRect();
  P.S = { x: s.left, y: s.top, w: s.width, h: s.height }; C.V = { x: v.left, y: v.top, w: v.width, h: v.height };
  C.orb = { x: P.S.x + P.S.w / 2, y: P.S.y + P.S.h * .46, R: Math.min(P.S.w, P.S.h) * .3 };
  if (!parts.length && P.S.w > 50) semear();   // só depois de o palco ter tamanho (senão nascem num anel no canto)
}
function semear() {
  const N = P.celular ? 1200 : 2400;
  for (let i = 0; i < N; i++) { const a = Math.random() * TAU;
    parts.push({ x: C.orb.x + Math.cos(a) * C.orb.R, y: C.orb.y + Math.sin(a) * C.orb.R, vx: 0, vy: 0, a, tx: null, ty: null, on: false,
      c: ENERGY[Math.min(5, Math.floor(Math.random() ** 1.8 * 6))], s: .7 + Math.random() ** 2 * 2.2, seed: Math.random() * 100 }); }
}

// Palavra em partículas no palco (só na conversa: nunca por cima de holograma). layout: center | left | stack.
function pontosDaPalavra(word, layout) {
  const S = P.S, off = document.createElement('canvas'), o = off.getContext('2d', { willReadFrequently: true }); off.width = C.W; off.height = C.H;
  const lines = layout === 'stack' && word.includes(' ') ? word.split(' ') : [word], longest = Math.max(...lines.map((l) => l.length));
  const fs = Math.min(S.w * (layout === 'left' ? .62 : .84) / (longest * .7), S.h * (lines.length > 1 ? .16 : .24));
  o.font = `800 ${fs}px ${FONTE()}`; o.fillStyle = '#fff'; o.textBaseline = 'middle'; o.textAlign = layout === 'left' ? 'left' : 'center';
  const x = layout === 'left' ? S.x + Math.max(12, S.w * .06) : S.x + S.w / 2, y0 = S.y + S.h * (layout === 'left' ? .3 : .46) - (lines.length - 1) * fs * .55;
  lines.forEach((l, i) => o.fillText(l, x, y0 + i * fs * 1.1));
  const d = o.getImageData(0, 0, C.W, C.H).data, pts = [], step = Math.max(2, Math.round(fs / 30));
  for (let y = 0; y < C.H; y += step) for (let xx = 0; xx < C.W; xx += step) if (d[(y * C.W + xx) * 4 + 3] > 128) pts.push([xx, y]);
  return pts.sort(() => Math.random() - .5);
}
export function formarPalavra(word, layout = 'center') {
  C.modo = 'word'; const pts = pontosDaPalavra(word, layout); if (!pts.length) return;
  parts.forEach((p, i) => { const q = pts[i % pts.length]; p.on = i < pts.length * 1.1; p.tx = q[0] + (Math.random() - .5) * 1.2; p.ty = q[1]; p.vx += (Math.random() - .5) * 6; p.vy += (Math.random() - .5) * 6; });
}
export function soltar(temHolo) { C.modo = temHolo ? 'holo' : 'orb'; parts.forEach((p) => { p.on = false; p.tx = null; p.vx += (Math.random() - .5) * 8; p.vy += (Math.random() - .5) * 8; }); }

function chao(g, t) {
  const S = P.S, fy = S.y + S.h * .8, vx = S.x + S.w / 2, depth = S.h * .2, wd = S.w;
  g.save(); g.beginPath(); g.rect(S.x, S.y, S.w, S.h); g.clip(); g.globalCompositeOperation = 'lighter'; g.strokeStyle = ENERGY[2]; g.lineWidth = 1;
  for (let i = -12; i <= 12; i++) { g.globalAlpha = .06; g.beginPath(); g.moveTo(vx + i * wd * .012, fy); g.lineTo(vx + i * wd * .11, fy + depth); g.stroke(); }
  for (let j = 0; j < 9; j++) { const k = ((j + (t * .15) % 1) / 9) ** 2, y = fy + depth * k; g.globalAlpha = .03 + .07 * k;
    g.beginPath(); g.moveTo(vx - wd * .15 - wd * 1.2 * k, y); g.lineTo(vx + wd * .15 + wd * 1.2 * k, y); g.stroke(); }
  g.restore();
}
function onda(g, t, nome) {
  const V = C.V, e = P.energy, mid = V.y + V.h * .58, amp = V.h * .07 + V.h * .2 * Math.max(0, e - .7);
  g.save(); g.globalCompositeOperation = 'lighter';
  g.globalAlpha = .1; g.strokeStyle = '#fff'; g.lineWidth = 1; g.beginPath(); g.moveTo(V.x, V.y + 12); g.lineTo(V.x + V.w, V.y + 12); g.stroke();
  for (let s = 0; s < (P.celular ? 8 : 14); s++) {
    const ph = s * .9, sp = .8 + s * .11, k = s === 0 ? 1 : .35 + (s % 4) * .2; g.beginPath();
    for (let x = 0; x <= V.w; x += 5) { const u = x / V.w, en = Math.sin(Math.PI * u) ** .6;
      const y = mid + en * amp * k * (Math.sin(u * 9 + t * sp + ph) + .6 * Math.sin(u * 23 - t * sp * 1.3 + ph * 2) + .3 * Math.sin(u * 51 + t * 3 + s)); x ? g.lineTo(V.x + x, y) : g.moveTo(V.x + x, y); }
    g.strokeStyle = s === 0 ? '#fff' : ENERGY[s % 5];   // sem shadowBlur: por quadro ele custa caro
    g.globalAlpha = s === 0 ? .8 : .16 + .1 * (s % 3); g.lineWidth = s === 0 ? 1.6 : 1; g.stroke();
  }
  g.globalAlpha = .5; g.fillStyle = '#c9ced8'; g.font = '10px ' + getComputedStyle(document.documentElement).getPropertyValue('--mono');
  g.fillText(`VOZ  [ ${nome} ]`, V.x, V.y + 6); g.textAlign = 'right'; g.fillText(String(Math.round(e * 60)).padStart(3, '0') + ' dB', V.x + V.w, V.y + 6);
  g.restore();
}

// Um quadro da camada 2D. holoAtivo: tem holograma no palco (o orbe se oculta para passar a informação).
export function desenhar(t, holoAtivo, nome) {
  const g = P.fx; if (!g) return;
  if (C.modo !== 'word') C.modo = holoAtivo ? 'holo' : 'orb';
  C.orbVis += ((C.modo === 'orb' ? 1 : 0) - C.orbVis) * (C.modo === 'orb' ? .045 : .12);
  chao(g, t);
  const o = C.orb;
  if (C.orbVis > .02) desenharOrbe(g, { cx: o.x, cy: o.y, R: o.R * (.55 + .45 * C.orbVis), t, energy: P.energy, alpha: .95 * C.orbVis });
  g.save(); g.globalCompositeOperation = 'lighter';
  for (const p of parts) {
    if (p.tx != null && p.on) { p.vx += (p.tx - p.x) * .05; p.vy += (p.ty - p.y) * .05; p.vx *= .8; p.vy *= .8; }
    else { p.a += (.003 + P.energy * .004) * (p.seed % 2 > 1 ? 1 : -1);
      const r = o.R * (1 + .1 * Math.sin(t + p.seed)) + Math.sin(p.a * 3 + t) * o.R * .06;
      p.vx += (o.x + Math.cos(p.a) * r - p.x) * .018; p.vy += (o.y + Math.sin(p.a) * r - p.y) * .018; p.vx *= .9; p.vy *= .9; }
    p.x += p.vx + Math.sin(t * 3 + p.seed) * .2; p.y += p.vy + Math.cos(t * 2.6 + p.seed) * .2;
    const flick = .65 + .35 * Math.sin(t * 6 + p.seed * 7);
    const a = C.modo === 'word' ? (p.on ? flick : .03) : (C.modo === 'holo' ? .04 : .1 + .45 * (1 - C.orbVis)) * flick;
    g.fillStyle = p.c; g.globalAlpha = a * .25; g.fillRect(p.x - p.s, p.y - p.s, p.s * 3, p.s * 3); g.globalAlpha = a; g.fillRect(p.x, p.y, p.s, p.s);
  }
  g.restore();
  onda(g, t, nome);
}
