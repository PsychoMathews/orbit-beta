// "Pensando": o cérebro da Friday em nuvem de pontos (cerebro.glb: ressonância de Terrie Simmons-Ehrhardt, CC BY; regiões
// separadas pela sessão do 3D). Os pontos ficam em vidro; a região ligada à tarefa acende em laranja e pisca como
// atividade. Aparece enquanto ela pensa; quando a resposta tem uma cena (agenda, trajeto...), a cena entra no lugar.
// Dados: { tarefa } (uma das chaves de PENSAR). Design da sessão jarvis-video (cerebro.js da prévia v9).
import { THREE, P, TAU, ease, v3, holoUniforms, pedestal, FONTE } from '../holo.js';
import { modelo } from '../modelos.js';

export const PENSAR = {
  agenda: { nome: 'LOBO FRONTAL · PRÉ-FRONTAL', regioes: ['PFC', 'PFC_dorsolateral', 'Lobo_frontal'] },
  musica: { nome: 'LOBO TEMPORAL', regioes: ['Lobo_temporal'] },
  imagem: { nome: 'LOBO OCCIPITAL', regioes: ['Lobo_occipital'] },
  rota: { nome: 'LOBO PARIETAL', regioes: ['Lobo_parietal'] },
  treino: { nome: 'CEREBELO', regioes: ['Cerebelo'] },
  urgente: { nome: 'AMÍGDALA', regioes: ['Amigdala'] },
  humor: { nome: 'ÍNSULA', regioes: ['Insula'] },
  noticias: { nome: 'TEMPORAL · PRÉ-FRONTAL', regioes: ['Lobo_temporal', 'PFC'] },
};
const CVERT = `uniform float uSize; varying float vFl;
  void main() { vFl = fract(sin(dot(position.xyz * 1191.7, vec3(12.9898, 78.233, 37.719))) * 43758.5453);
    vec4 mv = modelViewMatrix * vec4(position, 1.0); gl_Position = projectionMatrix * mv; gl_PointSize = clamp(uSize * 300.0 / -mv.z, 1.0, 4.0); }`;
const CFRAG = `uniform float uOpacity, uOn, uTime, uReveal; uniform vec3 uOff, uHot; varying float vFl;
  void main() { if (vFl > uReveal) discard; float d = length(gl_PointCoord - 0.5); if (d > 0.5) discard;
    float spark = pow(max(0.0, sin(uTime * (3.0 + vFl * 5.0) + vFl * 40.0)), 12.0);       // neurônios disparando
    vec3 c = mix(uOff, uHot, uOn) * (1.0 + uOn * spark * 1.8);
    gl_FragColor = vec4(c, uOpacity * (0.35 + uOn * (0.6 + 0.8 * spark)) * smoothstep(0.5, 0.1, d)); }`;

// A nuvem do cérebro pronta para pintar: { cer (grupo, centro na altura y), regs: nome -> { uni, c } }. Usada pela
// cena de tela cheia e pelo quadro fixo no canto do palco (pip.js).
export async function nuvem(U, y = 1.35, tamanho = 1) {
  const md = await modelo('cerebro'), { raiz } = md, g = new THREE.Group();
  const cer = new THREE.Group(); cer.position.y = y - md.caixa.getCenter(v3(0, 0, 0)).y; cer.add(raiz); g.add(cer);
  g.updateMatrixWorld(true);
  const regs = {}, ganho = (P.celular ? 1.25 : 1) * tamanho;   // celular: um terço dos pontos, um pouco maiores
  raiz.traverse((o) => {
    if (!o.isPoints) return;
    const nome = o.name, uni = { uOpacity: { value: 0 }, uOn: { value: 0 }, uTime: U.uTime, uReveal: { value: 0 }, uSize: { value: .0095 * ganho },
      uOff: { value: new THREE.Color(nome === 'Base' ? 0x8a919e : 0xc9d0dc) }, uHot: { value: new THREE.Color(0xff8a1e) } };
    o.material = new THREE.ShaderMaterial({ vertexShader: CVERT, fragmentShader: CFRAG, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: uni });
    const c = new THREE.Box3().setFromObject(o).getCenter(v3(0, 0, 0));
    regs[nome] = { uni, c: cer.worldToLocal(c.clone()), ganho };
  });
  return { g, cer, regs, credito: md.credito };
}

export async function criar({ tarefa = 'agenda' } = {}) {
  const alvo = PENSAR[tarefa] || PENSAR.agenda, U = holoUniforms(0, 1);
  const { g, cer, regs } = await nuvem(U);
  for (const [nome, r] of Object.entries(regs)) if (alvo.regioes.includes(nome)) r.uni.uSize.value = .011 * r.ganho;
  g.add(pedestal(U, 1.0));
  const centro = v3(0, 0, 0); let n = 0; for (const r of alvo.regioes) if (regs[r]) { centro.add(regs[r].c); n++; } if (n) centro.divideScalar(n);
  const alvoW = v3(0, 0, 0); let t0 = null, escrita = 0;
  const self = { g, U, finished: false, credito: 'Cérebro: Terrie Simmons-Ehrhardt (CC BY)', tag: `HOLO · <b>pensando</b> · ${tarefa}`, frame: (t, dt, hh) => {
    if (t0 === null) t0 = t; const tc = t - t0, cam = P.cam;
    cer.rotation.y = -1.15 + Math.sin(tc * .35) * .45;                                       // em perfil (3/4), balançando de leve
    const dz = 3.0 * Math.max(1, 1.2 / cam.aspect); cam.position.set(0, 1.75, dz); cam.up.set(0, 1, 0); cam.lookAt(0, 1.35, 0);
    const on = ease((tc - 1.6) / .8);
    for (const [nome, r] of Object.entries(regs)) { const acesa = alvo.regioes.includes(nome); r.uni.uOn.value += ((acesa ? on : 0) - r.uni.uOn.value) * .1;
      r.uni.uOpacity.value = hh.vis * (acesa ? 1 : nome === 'Base' ? .45 : .8); r.uni.uReveal.value = ease(tc / 1.6); }
    alvoW.copy(centro).applyAxisAngle(v3(0, 1, 0), cer.rotation.y).add(cer.position); escrita = ease((tc - 2.2) / .8);
    if (tc > 9) self.finished = true;
  }, labels: (hh) => {   // etiqueta saindo da região que está pensando
    if (escrita <= 0) return; const S = P.S, c2 = P.fx, v = alvoW.clone().project(P.cam);
    const x = S.x + (v.x + 1) / 2 * S.w, y = S.y + (1 - v.y) / 2 * S.h, estreita = S.w < 600, x2 = estreita ? S.x + 30 : Math.min(S.x + S.w - 260, S.x + S.w * .66), y2 = estreita ? S.y + S.h * .1 : S.y + S.h * .2;
    c2.save(); c2.globalAlpha = hh.vis * escrita; c2.strokeStyle = '#ff9a2e'; c2.fillStyle = '#ff9a2e'; c2.lineWidth = 1.2;
    c2.beginPath(); c2.arc(x, y, 4, 0, TAU); c2.fill(); c2.beginPath(); c2.moveTo(x, y); c2.lineTo(x2 - 20, y2); c2.lineTo(x2 + 200 * escrita, y2); c2.stroke();
    c2.font = `800 ${Math.round(Math.min(S.h * .038, S.w * .06))}px ${FONTE()}`; c2.fillStyle = '#ffffff'; c2.textBaseline = 'bottom';
    c2.fillText(alvo.nome.slice(0, Math.ceil(alvo.nome.length * escrita)), x2 - 14, y2 - 6);
    c2.font = `500 ${Math.round(Math.max(10, S.h * .022))}px ${getComputedStyle(document.documentElement).getPropertyValue('--mono')}`; c2.fillStyle = '#c9ced8'; c2.textBaseline = 'top';
    c2.fillText('PENSANDO · ' + tarefa.toUpperCase(), x2 - 14, y2 + 6); c2.restore();
  } };
  return self;
}
