// Easter egg "Friday, como você é?": o rosto dela em holograma (rosto.glb: cabeça de riceart, CC BY; máscara de brilho
// da sessão do 3D em COLOR_0: R olhos, G lábios, B sobrancelhas). Miolo quase preto, silhueta acesa em laranja, olhos,
// sobrancelhas e lábios em branco quente. Forma-se de cima para baixo, os olhos acendem por último, os lábios pulsam
// com o volume da voz e no fim desfaz em pontos. Design da sessão jarvis-video (rosto.js da prévia v9).
import { THREE, P, TAU, ENERGY, ease, holoUniforms, segs } from '../holo.js';
import { modelo } from '../modelos.js';

const K = 8;   // escala do protótipo: o shader conta com o rosto de ~2 unidades (queixo em -1, topo em +1)
const RVERT = `attribute vec3 aM; uniform float uK; varying vec3 vN, vV, vM; varying float vY;
  void main() { vM = aM; vY = position.y * uK; vec4 mv = modelViewMatrix * vec4(position, 1.0); vN = normalize(normalMatrix * normal); vV = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }`;
const RFRAG = `uniform float uOpacity, uForm, uOlhos, uLabios, uTime, uDesfaz; varying vec3 vN, vV, vM; varying float vY;
  void main() { float h = (vY + 1.0) / 2.0;                                                      // 0 = queixo, 1 = topo
    if (h < 1.0 - uForm) discard;                                                                 // forma de cima para baixo
    float pesc = smoothstep(-0.80, -0.56, vY); if (pesc < 0.01) discard;                          // pescoço some abaixo do queixo
    vec3 n = normalize(vN); float rim = pow(1.0 - max(dot(n, normalize(vV)), 0.0), 4.5);
    float relevo = pow(clamp(dot(n, normalize(vec3(0.0, 0.6, 0.8))), 0.0, 1.0), 2.0);
    float scan = 0.82 + 0.18 * sin(vY * 120.0 - uTime * 4.0), borda = smoothstep(0.04, 0.0, abs(h - (1.0 - uForm))) * step(uForm, 0.999);
    vec3 laranja = vec3(1.0, 0.45, 0.08), branco = vec3(1.0, 0.93, 0.82);
    float mascara = vM.r * uOlhos + vM.g * (0.65 + uLabios) + vM.b * 0.85;
    vec3 c = laranja * rim * 1.4 + vec3(0.06, 0.03, 0.02) * relevo + branco * mascara * (0.5 + 0.9 * relevo) + laranja * borda * 1.2;
    float a = (0.025 + rim * 1.1 + mascara * 1.2 + borda) * scan * pesc * uOpacity * (1.0 - uDesfaz);
    gl_FragColor = vec4(c, a); }`;

export async function criar() {
  const U = holoUniforms(0, 1), g = new THREE.Group(), cab = new THREE.Group(); cab.position.y = 1.45; g.add(cab);
  const md = await modelo('rosto', { centrar: false, naBase: false }), { raiz, nos } = md;
  cab.add(raiz);
  const malha = nos.rosto.isMesh ? nos.rosto : nos.rosto.getObjectByProperty('isMesh', true), geo = malha.geometry;
  if (!geo.attributes.aM) geo.setAttribute('aM', geo.attributes.color || new THREE.BufferAttribute(new Float32Array(geo.attributes.position.count * 3), 3));
  const RU = { uOpacity: { value: 0 }, uForm: { value: 0 }, uOlhos: { value: 0 }, uLabios: { value: 0 }, uTime: U.uTime, uDesfaz: { value: 0 }, uK: { value: K } };
  malha.material = new THREE.ShaderMaterial({ vertexShader: RVERT, fragmentShader: RFRAG, uniforms: RU, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.FrontSide });
  // ao se desfazer, a superfície vira pontos que se espalham (em metros do modelo, dentro da mesma escala)
  const P0 = geo.attributes.position, pd = [], vel = [], k = 1 / K;
  for (let i = 0; i < P0.count; i += 3) if (P0.getY(i) * K > -.6) { pd.push(P0.getX(i), P0.getY(i), P0.getZ(i)); vel.push((Math.random() - .5) * .6 * k, Math.random() * .5 * k, (Math.random() - .5) * .6 * k); }
  const pdA = new Float32Array(pd), pdG = new THREE.BufferGeometry(); pdG.setAttribute('position', new THREE.BufferAttribute(pdA, 3));
  const pM = new THREE.PointsMaterial({ color: 0xffb24d, size: .018, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false });
  malha.parent.add(new THREE.Points(pdG, pM));
  // moldura de HUD: arcos em volta da cabeça e marcações
  const L = [], arco = (r, a0, a1) => { for (let i = 0; i < 40; i++) { const u0 = a0 + (a1 - a0) * i / 40, u1 = a0 + (a1 - a0) * (i + 1) / 40; L.push(Math.cos(u0) * r, Math.sin(u0) * r, 0, Math.cos(u1) * r, Math.sin(u1) * r, 0); } };
  arco(1.35, .25, 1.3); arco(1.35, 1.85, 2.9); arco(1.35, 3.4, 4.4); arco(1.35, 5.0, 6.0); arco(1.48, -.4, .4); arco(1.48, 2.75, 3.55);
  for (let i = 0; i < 24; i++) { const a = i / 24 * TAU, r0 = i % 6 ? 1.52 : 1.58; L.push(Math.cos(a) * 1.5, Math.sin(a) * 1.5, 0, Math.cos(a) * r0, Math.sin(a) * r0, 0); }
  const UM = { ...U, uReveal: { value: 1 }, uYmin: { value: -1 }, uYmax: { value: 1 }, uOpacity: { value: 0 } }, moldura = segs(UM, L, ENERGY[1], .55);
  moldura.position.set(0, 1.45, -.4); g.add(moldura);
  let t0 = null;
  const self = { g, U, finished: false, credito: 'Rosto: riceart (CC BY)', tag: 'HOLO · <b>sexta-feira</b> · quem sou eu', frame: (t, dt, hh) => {
    if (t0 === null) t0 = t; const tc = t - t0, cam = P.cam;
    cam.position.set(0, 1.5, 3.6 * Math.max(1, 1.15 / cam.aspect)); cam.up.set(0, 1, 0); cam.lookAt(0, 1.45, 0);
    RU.uForm.value = ease((tc - .3) / 2.2); RU.uOlhos.value = ease((tc - 2.6) / .7);
    RU.uLabios.value = Math.max(0, P.energy - .8) * 1.4;                                          // lábios no volume da voz
    const fim = ease((tc - 8.6) / 1.4); RU.uDesfaz.value = fim; RU.uOpacity.value = hh.vis;
    cab.rotation.y = Math.sin(tc * .6) * .14; cab.rotation.x = Math.sin(tc * .45) * .03;
    pM.opacity = hh.vis * (fim > 0 && fim < 1 ? .9 * Math.sin(fim * Math.PI) + .2 : 0);
    for (let i = 0; i < pdA.length; i++) pdA[i] = pd[i] + vel[i] * fim * 1.6; pdG.attributes.position.needsUpdate = true;
    UM.uOpacity.value = hh.vis * ease((tc - 1) / 1) * (1 - fim); moldura.rotation.z = tc * .05;
    if (tc > 10.2) self.finished = true;
  } };
  return self;
}
