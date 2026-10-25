// Núcleo 3D da tela holográfica: renderizador, câmera, materiais de holograma (pontos e arestas que se materializam de baixo
// para cima, com varredura), textos em luz, enquadramento pela caixa do objeto e descarte de memória ao trocar de cena.
// Veio do protótipo (scratchpad/jarvis da sessão de design); aqui em módulo, com three r170 local.
import * as THREE from '../vendor/three.module.min.js';

export { THREE };
export const TAU = Math.PI * 2;
export const ENERGY = ['#ff5a00', '#ff7a12', '#ff9a2e', '#ffb24d', '#ffd08a', '#fff1de']; // energia: do laranja ao quase branco
export const ease = (k) => (k = Math.max(0, Math.min(1, k)), k * k * (3 - 2 * k));
export const back = (k) => { k = Math.max(0, Math.min(1, k)); const s = 1.4; return 1 + (s + 1) * Math.pow(k - 1, 3) + s * Math.pow(k - 1, 2); };
export const v3 = (x, y, z) => new THREE.Vector3(x, y, z);

// Mesmo comportamento de cor do protótipo (r128): cores e texturas sem conversão de espaço de cor.
THREE.ColorManagement.enabled = false;

// Estado compartilhado do palco: preenchido por iniciar() e pelo app (retângulo do palco, energia da voz, camada 2D).
export const P = { renderer: null, scene: null, cam: null, alvo: new THREE.Vector3(), qual: 1, S: { x: 0, y: 0, w: 1, h: 1 }, fx: null, energy: .7, celular: false, ok: false };

export function iniciar(canvas, { celular }) {
  P.celular = celular;
  try {
    P.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'high-performance' });
  } catch (e) {
    console.warn('Tela 3D: sem WebGL', e);
    return false;
  }
  P.renderer.setClearColor(0x000000, 0);
  P.renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
  P.scene = new THREE.Scene();
  P.cam = new THREE.PerspectiveCamera(40, 1, .02, 2e7);
  // guarda para onde a cena mandou a câmera olhar: é em volta desse ponto que o mouse gira (ver girar, em app.js)
  const olhar = P.cam.lookAt.bind(P.cam);
  P.cam.lookAt = (x, y, z) => { if (x.isVector3) P.alvo.copy(x); else P.alvo.set(x, y, z); olhar(P.alvo); };
  P.ok = true;
  return true;
}

export function ajustarTamanho(w, h) {
  if (!P.ok || !w || !h) return;
  // P.qual (0,6–1): escala de pixels automática, ajustada pelo tempo médio de quadro (ver app.js)
  const dpr = Math.min(P.celular ? 1.5 : 2, devicePixelRatio || 1) * P.qual, c = P.renderer.domElement;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
    P.renderer.setPixelRatio(dpr); P.renderer.setSize(w, h, false);
  }
  P.cam.aspect = w / h; P.cam.updateProjectionMatrix();
}

// ---------- Materiais ----------

// Linhas e pontos: y local (como no protótipo) para a materialização de baixo para cima.
const VERT = `uniform float uSize; uniform vec3 uFocus; varying float vY; varying float vD;
  void main() { vec4 wp = modelMatrix * vec4(position, 1.0); vY = position.y; vD = distance(wp.xz, uFocus.xz);
    vec4 mv = viewMatrix * wp; gl_Position = projectionMatrix * mv; gl_PointSize = clamp(uSize * 300.0 / -mv.z, 1.0, 6.0); }`;
const FRAG = `uniform vec3 uColor; uniform float uOpacity, uReveal, uTime, uRange, uYmin, uYmax, uPts; varying float vY; varying float vD;
  void main() { float h = (vY - uYmin) / (uYmax - uYmin); if (h > uReveal + 0.001) discard;
    float edge = 1.0 - smoothstep(0.0, 0.05, uReveal - h);
    float scan = 0.78 + 0.22 * sin(h * 70.0 - uTime * 5.0);
    float band = smoothstep(0.06, 0.0, abs(h - fract(uTime * 0.18)));
    float fade = uRange > 0.0 ? 1.0 - smoothstep(uRange * 0.45, uRange, vD) : 1.0;
    float a = uOpacity * fade * (scan + edge * 1.6 + band * 0.9);
    if (uPts > 0.5) a *= smoothstep(0.5, 0.1, length(gl_PointCoord - 0.5));
    gl_FragColor = vec4(uColor * (1.0 + edge + band * 0.5), a); }`;
// Superfície de um modelo real: borda acesa (fresnel), frente quase transparente. uWorld = 1 usa a altura no mundo
// (peças de um .glb têm cada uma o seu y local; no mundo todas sobem juntas a partir da base).
const FVERT = `uniform float uWorld; varying vec3 vN; varying vec3 vV; varying float vY;
  void main() { vec4 wp = modelMatrix * vec4(position, 1.0); vY = uWorld > 0.5 ? wp.y : position.y;
    vec4 mv = viewMatrix * wp; vN = normalize(normalMatrix * normal); vV = normalize(-mv.xyz); gl_Position = projectionMatrix * mv; }`;
const FFRAG = `uniform vec3 uColor; uniform float uOpacity, uReveal, uTime, uYmin, uYmax; varying vec3 vN; varying vec3 vV; varying float vY;
  void main() { float h = (vY - uYmin) / (uYmax - uYmin); if (h > uReveal + 0.001) discard;
    float rim = pow(1.0 - abs(dot(normalize(vN), normalize(vV))), 2.2);
    float scan = 0.85 + 0.15 * sin(h * 220.0 - uTime * 6.0), band = smoothstep(0.04, 0.0, abs(h - fract(uTime * 0.16)));
    float edge = 1.0 - smoothstep(0.0, 0.04, uReveal - h);
    gl_FragColor = vec4(uColor * (1.0 + edge * 1.5 + band), uOpacity * ((0.05 + rim * 0.9) * scan + edge * 0.8 + band * 0.25)); }`;
// Arestas e poeira de um modelo real: altura no mundo, como a superfície.
const WVERTE = `uniform float uSize; varying float vY; varying float vD;
  void main() { vec4 wp = modelMatrix * vec4(position, 1.0); vY = wp.y; vD = 0.0;
    vec4 mv = viewMatrix * wp; gl_Position = projectionMatrix * mv; gl_PointSize = clamp(uSize * 300.0 / -mv.z, 1.0, 6.0); }`;

export function holoUniforms(ymin, ymax) {
  return { uReveal: { value: 0 }, uTime: { value: 0 }, uOpacity: { value: 0 }, uFocus: { value: new THREE.Vector3() }, uRange: { value: 0 }, uYmin: { value: ymin }, uYmax: { value: ymax } };
}
export function mat(U, color, alpha = 1, pts = false, size = 1, mundo = false) {
  return new THREE.ShaderMaterial({ vertexShader: mundo ? WVERTE : VERT, fragmentShader: FRAG, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    uniforms: { ...U, uColor: { value: new THREE.Color(color).multiplyScalar(alpha) }, uPts: { value: pts ? 1 : 0 }, uSize: { value: size } } });
}
export function superficie(U, color, { mundo = true, extra = {} } = {}) {
  return new THREE.ShaderMaterial({ vertexShader: FVERT, fragmentShader: FFRAG, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    uniforms: { ...U, uWorld: { value: mundo ? 1 : 0 }, uColor: { value: new THREE.Color(color) }, ...extra } });
}
export const geo = (arr) => { const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(arr, 3)); return g; };
export const segs = (U, arr, color, a) => new THREE.LineSegments(geo(arr), mat(U, color, a));
export const cloud = (U, arr, color, a, size) => new THREE.Points(geo(arr), mat(U, color, a, true, size));
export function ringPts(arr, r, y, n) { for (let i = 0; i < n; i++) { const a0 = i / n * TAU, a1 = (i + 1) / n * TAU; arr.push(Math.cos(a0) * r, y, Math.sin(a0) * r, Math.cos(a1) * r, y, Math.sin(a1) * r); } }
export function box(L, x0, y0, z0, x1, y1, z1) { const v = [[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]];
  [[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]].forEach(([a, b]) => L.push(...v[a], ...v[b])); }

// Base luminosa (como os pedestais dos trajes): anéis, marcações e um disco de poeira de luz.
export function pedestal(U, R) {
  const g = new THREE.Group(), L = [], T = [], Pp = [], Up = { ...U, uYmin: { value: -.05 }, uYmax: { value: .05 } };
  ringPts(L, R, 0, 96); ringPts(L, R * .86, 0, 96); ringPts(L, R * 1.12, 0, 128);
  for (let i = 0; i < 72; i++) { const a = i / 72 * TAU, k = i % 6 ? 1.04 : 1.09; T.push(Math.cos(a) * R, 0, Math.sin(a) * R, Math.cos(a) * R * k, 0, Math.sin(a) * R * k); }
  for (let i = 0; i < (P.celular ? 700 : 1400); i++) { const a = Math.random() * TAU, r = R * Math.sqrt(Math.random()) * .95; Pp.push(Math.cos(a) * r, Math.random() * .002, Math.sin(a) * r); }
  g.add(segs(Up, L, ENERGY[1], .9), segs(Up, T, ENERGY[3], .7), cloud(Up, Pp, ENERGY[2], .35, .025));
  return g;
}

// Pontos que vão sendo "escritos" da esquerda para a direita (aW: posição na linha; uWrite: quanto já foi escrito).
const WVERT = `attribute float aW; uniform float uSize; varying float vW, vY;
  void main() { vW = aW; vY = position.y; vec4 mv = modelViewMatrix * vec4(position, 1.0); gl_Position = projectionMatrix * mv; gl_PointSize = clamp(uSize * 300.0 / -mv.z, 1.0, 4.0); }`;
const WFRAG = `uniform vec3 uColor; uniform float uOpacity, uWrite, uTime; varying float vW, vY;
  void main() { if (vW > uWrite) discard; float pen = smoothstep(0.06, 0.0, uWrite - vW) * step(uWrite, 0.999);
    float a = uOpacity * (0.85 + 0.15 * sin(vY * 300.0 - uTime * 6.0) + pen * 1.5) * smoothstep(0.5, 0.15, length(gl_PointCoord - 0.5));
    gl_FragColor = vec4(uColor * (1.0 + pen * 1.5), a); }`;
export function writing(U, pos, wv, color, size = .012) {
  const g2 = new THREE.BufferGeometry(); g2.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g2.setAttribute('aW', new THREE.Float32BufferAttribute(wv, 1));
  const m = new THREE.ShaderMaterial({ vertexShader: WVERT, fragmentShader: WFRAG, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    uniforms: { uOpacity: U.uOpacity, uTime: U.uTime, uWrite: { value: 0 }, uSize: { value: size }, uColor: { value: new THREE.Color(color) } } });
  const p = new THREE.Points(g2, m); p.write = m.uniforms.uWrite; return p;
}

// Texto nítido (canvas) num plano, escrito da esquerda para a direita. mesh.width = largura em unidades da cena.
const TVERT = `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
const TFRAG = `uniform sampler2D map; uniform float uWrite, uOpacity; varying vec2 vUv;
  void main() { if (vUv.x > uWrite) discard; vec4 c = texture2D(map, vUv); float pen = smoothstep(0.05, 0.0, uWrite - vUv.x) * step(uWrite, 0.999);
    gl_FragColor = vec4(c.rgb * (1.0 + pen * 0.8), c.a * uOpacity); }`;
export const FONTE = () => getComputedStyle(document.body).fontFamily;
export function textMesh(U, str, x0, y, hh, z, { color = '#ffffff', glow = '#ff7a12', weight = 700, maxW = 0 } = {}) {
  const px = 120, c = document.createElement('canvas'), x = c.getContext('2d'), font = `${weight} ${px}px ${FONTE()}`;
  x.font = font; const w = Math.max(8, Math.ceil(x.measureText(str).width + px * .5)), h = Math.ceil(px * 1.45); c.width = w; c.height = h;
  x.font = font; x.textBaseline = 'middle'; x.fillStyle = color;
  if (glow) { x.shadowColor = glow; x.shadowBlur = px * .22; x.fillText(str, px * .25, h / 2); x.shadowBlur = 0; }
  x.fillText(str, px * .25, h / 2);
  const tex = new THREE.CanvasTexture(c); tex.anisotropy = 4; tex.minFilter = THREE.LinearMipmapLinearFilter;
  let hgt = hh * 1.45, wid = hgt * w / h; if (maxW && wid > maxW) { hgt *= maxW / wid; wid = maxW; }
  const geo2 = new THREE.PlaneGeometry(wid, hgt).translate(wid / 2 - hgt * .17, 0, 0);
  const m = new THREE.ShaderMaterial({ vertexShader: TVERT, fragmentShader: TFRAG, transparent: true, depthWrite: false, uniforms: { map: { value: tex }, uWrite: { value: 0 }, uOpacity: U.uOpacity } });
  const mesh = new THREE.Mesh(geo2, m); mesh.position.set(x0, y, z); mesh.write = m.uniforms.uWrite; mesh.width = wid; return mesh;
}

// ---------- Enquadramento ----------

// Distância para a esfera que envolve a caixa caber no quadro (vertical e horizontal), com folga.
export function distanciaPara(caixa, margem = 1.12) {
  const esf = caixa.getBoundingSphere(new THREE.Sphere()), cam = P.cam;
  const vf = THREE.MathUtils.degToRad(cam.fov) / 2, hf = Math.atan(Math.tan(vf) * cam.aspect);
  return esf.radius * margem / Math.sin(Math.min(vf, hf));
}
// Posiciona a câmera olhando para o centro da caixa, vindo da direção dir (não precisa ser unitária).
export function enquadrar(caixa, dir, { margem = 1.12, alvo = null } = {}) {
  const c = alvo || caixa.getCenter(new THREE.Vector3()), d = distanciaPara(caixa, margem);
  P.cam.position.copy(c).addScaledVector(dir.clone().normalize(), d); P.cam.up.set(0, 1, 0); P.cam.lookAt(c);
  return { centro: c, dist: d };
}

// ---------- Memória ----------

// Libera geometrias, materiais e texturas de uma cena que saiu. Geometrias marcadas como do cache (userData.cache) ficam:
// elas são dos modelos carregados uma vez só e reaproveitados entre cenas.
export function descartar(obj) {
  const texs = new Set();
  obj.traverse((o) => {
    if (o.geometry && !o.geometry.userData.cache) o.geometry.dispose();
    const ms = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
    for (const m of ms) {
      for (const v of Object.values(m)) if (v && v.isTexture) texs.add(v);
      if (m.uniforms) for (const u of Object.values(m.uniforms)) if (u && u.value && u.value.isTexture) texs.add(u.value);
      m.dispose();
    }
  });
  for (const t of texs) if (!t.userData.cache) t.dispose();
  obj.removeFromParent();
}
