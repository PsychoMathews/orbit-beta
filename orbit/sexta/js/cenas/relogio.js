// "Que horas são?": o relógio (relogio.glb, BlackCube, CC BY) em holograma. Ao abrir, as camadas se separam (disco da
// data, mostrador, hora, minuto, segundo, vidro), os ponteiros giram do 12 até a hora certa com a coroa girando, o
// relógio se fecha e segue a hora real, com o segundo "varrido" (8 passinhos por segundo).
// Pivôs e fórmulas combinados com a sessão do 3D (o .glb deitado: giram em y):
//   hora = -2π((h%12)/12 + m/720 + s/43200) · minuto = -2π(m/60 + s/3600) · segundo = -2π(s/60) · data = +2π(dia-1)/31
// As marcações do mostrador e os números da data eram textura (o holograma usa só a forma): aqui são desenhados em luz.
import { THREE, P, TAU, ENERGY, ease, v3, holoUniforms, segs, textMesh, pedestal, enquadrar } from '../holo.js';
import { modelo, vestir } from '../modelos.js';

const R = .0164;   // raio do mostrador no .glb (metros)

export function angulos(d = new Date()) {
  const h = d.getHours(), m = d.getMinutes(), s = d.getSeconds() + Math.floor(d.getMilliseconds() / 125) / 8;
  return { h: -TAU * ((h % 12) / 12 + m / 720 + s / 43200), m: -TAU * (m / 60 + s / 3600), s: -TAU * (s / 60), data: TAU * (d.getDate() - 1) / 31 };
}

export async function criar() {
  const U = holoUniforms(0, 2.5), g = new THREE.Group();
  const md = await modelo('relogio'), { raiz, nos } = md;
  raiz.position.y = .12; g.add(raiz);
  const fills = [];   // [material, opacidade base]
  const fillMat = (color, op, normal) => { const m = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide, blending: normal ? THREE.NormalBlending : THREE.AdditiveBlending }); fills.push([m, op]); return m; };
  // caixa e pulseira em vidro âmbar; o fundo gravado e o logo junto
  vestir(nos.caixa, U, ENERGY[1], { arestasA: .45 });
  vestir(nos.fundo, U, ENERGY[1], { arestasA: .2 });
  vestir(nos.logo, U, ENERGY[4], { arestasA: .6 });
  vestir(nos.coroa, U, ENERGY[3], { arestasA: .9 });
  nos.vidro.traverse((o) => { if (o.isMesh) o.material = fillMat(0xffb24d, .05); });   // vidro: um véu quase invisível com reflexo
  // mostrador: fundo escuro (esconde o que está atrás) e as marcações em luz por cima
  const face = fillMat(0x0a0806, .8, true); face.depthWrite = true;   // grava profundidade: a pulseira de trás não aparece através do mostrador
  nos.mostrador.traverse((o) => { if (o.isMesh) { o.material = face; o.renderOrder = -1; } });
  const UL = { ...U, uYmin: { value: -1.2 }, uYmax: { value: 1.2 } };   // marcações: o y é o do plano do mostrador
  const ring = (arr, r, n = 120) => { for (let i = 0; i < n; i++) { const a0 = i / n * TAU, a1 = (i + 1) / n * TAU; arr.push(Math.cos(a0) * r, Math.sin(a0) * r, 0, Math.cos(a1) * r, Math.sin(a1) * r, 0); } };
  const plano = (y) => { const p = new THREE.Group(); p.rotation.x = -Math.PI / 2; p.position.y = y; p.scale.setScalar(R); return p; };   // XY (12 h em +y) -> deitado no .glb (12 h em -z)
  const marcas = plano(.0519), ML = [], MI = [];
  ring(ML, 1); ring(ML, .97);
  for (let i = 0; i < 60; i++) { const a = Math.PI / 2 - i / 60 * TAU, l = i % 5 ? .035 : .07; ML.push(Math.cos(a) * .955, Math.sin(a) * .955, 0, Math.cos(a) * (.955 - l), Math.sin(a) * (.955 - l), 0); }
  for (let h = 0; h < 12; h++) { if (h % 3 === 0) continue; const a = Math.PI / 2 - h / 12 * TAU, c = Math.cos(a), s = Math.sin(a), w = .018;
    MI.push(c * .72 - s * w, s * .72 + c * w, 0, c * .86 - s * w, s * .86 + c * w, 0, c * .72 + s * w, s * .72 - c * w, 0, c * .86 + s * w, s * .86 - c * w, 0); }
  const jan = [.5, -.06, .68, -.06, .68, -.06, .68, .06, .68, .06, .5, .06, .5, .06, .5, -.06], JW = [];   // janela da data às 3 h
  for (let i = 0; i < jan.length; i += 4) JW.push(jan[i], jan[i + 1], 0, jan[i + 2], jan[i + 3], 0);
  marcas.add(segs(UL, ML, ENERGY[4], .7), segs(UL, MI, '#ffffff', .95), segs(UL, JW, ENERGY[1], 1));
  for (const [txt, h] of [['12', 0], ['6', 6], ['9', 9]]) { const a = Math.PI / 2 - h / 12 * TAU, m = textMesh(UL, txt, 0, 0, .15, 0, { color: '#ffffff', glow: '', weight: 800 });
    m.position.set(Math.cos(a) * .76 - m.width / 2 + .02, Math.sin(a) * .76, 0); m.write.value = 1; marcas.add(m); }
  const marca = textMesh(UL, P.nome || 'ORBIT', 0, 0, .06, 0, { color: '#ffc27a', glow: '', weight: 700 }); marca.position.set(-marca.width / 2 + .01, .42, 0); marca.write.value = 1; marcas.add(marca);
  nos.mostrador.add(marcas);
  // disco da data: números 1–31; o do dia para na janela das 3 h (+x) quando o disco gira +2π(dia-1)/31
  nos.data.traverse((o) => { if (o.isMesh) o.material = fillMat(0x1a120a, .7, true); });
  const numeros = [], rN = .0095 - nos.data.position.x;
  for (let k = 1; k <= 31; k++) {
    const holder = new THREE.Group(), m = textMesh(UL, String(k), 0, 0, .075 * R, 0, { color: '#ffffff', glow: '', weight: 700 });
    m.rotation.x = -Math.PI / 2; m.position.set(rN - m.width / 2, .0001, 0); m.write.value = 1; holder.add(m);
    holder.rotation.y = -TAU * (k - 1) / 31; nos.data.add(holder); numeros.push({ m, k });
    m.material.uniforms.uOpacity = { value: 0 };
  }
  // ponteiros: preenchimento claro e contorno branco (são chapas finas: de frente, o fresnel some)
  const ponteiro = (no, cor, op) => no.traverse((o) => { if (o.isMesh) { o.material = fillMat(cor, op);
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(o.geometry), new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }));
    fills.push([e.material, .9]); o.add(e); } });
  ponteiro(nos.hora, 0xffd08a, .7); ponteiro(nos.minuto, 0xffd08a, .7); ponteiro(nos.segundo, 0xff7a12, 1);
  g.add(pedestal(U, 1.05));

  // camadas que se separam (em y do .glb = para fora do mostrador), com a posição original de cada uma
  const camadas = [[nos.data, 0], [nos.mostrador, .02], [nos.logo, .02], [nos.hora, .045], [nos.minuto, .06], [nos.segundo, .075], [nos.vidro, .11]]
    .map(([o, gap]) => ({ o, gap: gap * R, y0: o.position.y }));
  // o quadro: o mostrador inteiro com a caixa (sem a pulseira toda), um pouco mais largo quando as camadas abrem
  raiz.updateMatrixWorld(true);
  const quadro = new THREE.Box3().setFromObject(nos.vidro).union(new THREE.Box3().setFromObject(nos.coroa));
  const centro = quadro.getCenter(v3(0, 0, 0));
  let t0 = null;
  const self = { g, U, finished: false, credito: md.credito, tag: 'HOLO · <b>hora</b> · agora', frame: (t, dt, hh) => {
    if (t0 === null) t0 = t; const tc = t - t0;
    const ex = ease((tc - 1.8) / 1.6) * (1 - ease((tc - 6.0) / 1.6));
    for (const c of camadas) c.o.position.y = c.y0 + c.gap * (1 + 9 * ex);
    const az = .95 * ex, q = quadro.clone().expandByScalar(.35 * ex);
    enquadrar(q, v3(Math.sin(az), .08 + .12 * ex, Math.cos(az)), { margem: 1.25, alvo: centro.clone().add(v3(0, 0, .25 * ex)) });
    const A = angulos(), set = ease((tc - 3.2) / 2.2);
    nos.hora.rotation.y = A.h * set; nos.minuto.rotation.y = (A.m - TAU * 3) * set + (set >= 1 ? TAU * 3 : 0); nos.segundo.rotation.y = A.s * set;   // o minuto dá 3 voltas enquanto acerta
    nos.data.rotation.y = A.data;
    if (set > 0 && set < 1) nos.coroa.rotation.x -= dt * 9;
    for (const n of numeros) { const wa = Math.atan2(Math.sin(nos.data.rotation.y - TAU * (n.k - 1) / 31), Math.cos(nos.data.rotation.y - TAU * (n.k - 1) / 31));
      n.m.material.uniforms.uOpacity.value = hh.vis * (Math.abs(wa) < .1 ? 1 : .8 * ex); }
    for (const [m, op] of fills) m.opacity = hh.vis * op * (m === face ? 1 - .75 * ex : 1);   // o mostrador clareia quando abre
    if (!hh.out) U.uReveal.value = Math.min(1, ease(tc / 1.4));
    if (tc > 11) self.finished = true;
  } };
  return self;
}
