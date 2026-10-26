// Trajeto em tabuleiro: uma mesa quadrada e tudo dentro dela, como uma maquete. Câmera: de cima, bem perto de você ->
// sobe -> inclina na diagonal até a mesa inteira caber no quadro; o traço de luz vai até o destino, vermelho onde o
// trânsito está parado. Dados (rota /orbit/sexta/rota, TomTom): metros locais com "você" em 0,0 e z para o sul;
// { tipo, destino, comprimento_m, min_agora, rota:[[x,z]], indices, lentos:[{de, ate}], predios?, ruas?, bairros? }.
// Prédios e ruas (Overture) são opcionais: a base local de SP ainda vai ser montada (no protótipo vinham prontos).
import { THREE, P, TAU, ENERGY, ease, v3, holoUniforms, box } from '../holo.js';

function clipSeg(ax, az, bx, bz, r) {         // recorta um segmento ao retângulo da mesa (Liang–Barsky); null se fica fora
  let t0 = 0, t1 = 1; const dx = bx - ax, dz = bz - az;
  for (const [p, q] of [[-dx, ax - r[0]], [dx, r[2] - ax], [-dz, az - r[1]], [dz, r[3] - az]]) {
    if (p === 0) { if (q < 0) return null; continue; }
    const t = q / p; if (p < 0) { if (t > t1) return null; if (t > t0) t0 = t; } else { if (t < t0) return null; if (t < t1) t1 = t; }
  }
  return [ax + t0 * dx, az + t0 * dz, ax + t1 * dx, az + t1 * dz];
}
const RVERT = `attribute vec2 aN; attribute float aSide, aS, aJam; uniform float uWidth; varying float vS, vSide, vJam;
  void main() { vec3 p = position + vec3(aN.x, 0.0, aN.y) * aSide * uWidth; vS = aS; vSide = aSide; vJam = aJam;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0); }`;
const RFRAG = `uniform float uDraw, uOpacity, uPos; varying float vS, vSide, vJam;
  void main() { if (vS > uDraw) discard; float x = vSide, core = exp(-x * x * 16.0), halo = exp(-x * x * 2.2) * 0.35;
    float head = uDraw < 0.999 ? exp(-pow((uDraw - vS) * 50.0, 2.0)) : 0.0, ahead = vS > uPos ? 0.55 : 1.0;
    vec3 c = mix(mix(vec3(1.0, 0.5, 0.1), vec3(1.0, 0.24, 0.12), vJam), vec3(1.0, 0.96, 0.9), core * 0.85);
    gl_FragColor = vec4(c * (1.0 + head), uOpacity * ((core + halo) * ahead + head * core)); }`;

export async function criar(R) {
  if (!R || !R.rota || R.rota.length < 2) throw new Error(R && R.erro || 'trajeto indisponível');
  const longa = R.tipo === 'estado', g = new THREE.Group(), U = holoUniforms(0, 1);
  const pts = R.rota.map(([x, z]) => new THREE.Vector3(x, 0, z)), predios = R.predios || [];
  let mesa = R.mesa;
  if (!mesa) { let a0 = 1e12, a1 = -1e12, b0 = 1e12, b1 = -1e12; for (const p of pts) { a0 = Math.min(a0, p.x); a1 = Math.max(a1, p.x); b0 = Math.min(b0, p.z); b1 = Math.max(b1, p.z); }
    const cx0 = (a0 + a1) / 2, cz0 = (b0 + b1) / 2, hf = Math.max(1200, Math.max(a1 - a0, b1 - b0) / 2 * 1.3); mesa = [cx0 - hf, cz0 - hf, cx0 + hf, cz0 + hf]; }
  const [mx0, mz0, mx1, mz1] = mesa, side = mx1 - mx0, cx = (mx0 + mx1) / 2, cz = (mz0 + mz1) / 2, H = side * .018;
  const lineMat = (color, opacity) => new THREE.LineBasicMaterial({ color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false });
  const mats = [];   // [material, opacidade base] para o fade de entrada e saída
  const addLines = (arr, color, op, y = .5) => { if (!arr.length) return null; const m = lineMat(color, 0); mats.push([m, op]);
    const gg = new THREE.BufferGeometry(); gg.setAttribute('position', new THREE.Float32BufferAttribute(arr, 3)); const l = new THREE.LineSegments(gg, m); l.position.y = y; g.add(l); return l; };
  const clipLines = (lines, out) => { for (const l of lines) for (let i = 1; i < l.length; i++) { const c = clipSeg(l[i - 1][0], l[i - 1][1], l[i][0], l[i][1], mesa); if (c) out.push(c[0], 0, c[1], c[2], 0, c[3]); } return out; };
  // a mesa: tampo escuro, borda acesa e uma grade leve (sem a base de prédios, a grade fica um pouco mais forte)
  const top = new THREE.Mesh(new THREE.PlaneGeometry(side, side).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0x07080c, transparent: true, opacity: 0, depthWrite: false }));
  top.position.set(cx, -.5, cz); g.add(top); mats.push([top.material, .92]);
  const E = []; box(E, mx0, -H, mz0, mx1, 0, mz1); addLines(E, ENERGY[1], .9, 0);
  const GR = [], n = predios.length ? 12 : 24; for (let i = 1; i < n; i++) { const x = mx0 + side * i / n, z = mz0 + side * i / n; GR.push(x, 0, mz0, x, 0, mz1, mx0, 0, z, mx1, 0, z); }
  addLines(GR, ENERGY[2], predios.length ? .07 : .12, .2);
  if (R.ruas) for (const [lv, color, op] of [[0, '#8b93a3', .22], [1, '#b9c0cc', .38], [2, '#efe3d2', .6], [3, '#ffe2c2', .75]])
    addLines(clipLines(R.ruas.filter((r) => r[0] === lv).map((r) => r[1]), []), color, op, .6);
  addLines(clipLines(R.vias || [], []), '#b9c0cc', .3, .6);
  addLines(clipLines([...(R.agua || []), ...(R.rios || [])], []), '#cfe0ee', .55, .4);
  if (R.estados) addLines(clipLines(R.estados.flatMap((e) => e.aneis.map((a) => [...a, a[0]])), []), '#e6ebf2', .75, .8);
  // prédios em volume: paredes escuras que clareiam para o alto, telhado aceso e o contorno do topo em luz
  const bld = new THREE.Group(), pos = [], col = [], roofL = [], c0 = new THREE.Color(0x07080c), c1 = new THREE.Color(0x1e1813), cr = new THREE.Color(0x2c2219);
  const hash = (k) => { const x = Math.sin(k * 12.9898) * 43758.5453; return x - Math.floor(x); };
  predios.forEach((b, k) => {
    const p = b.p; if (p.some(([x, z]) => x < mx0 || x > mx1 || z < mz0 || z > mz1)) return;
    const h = b.h || 6 + Math.floor(hash(k) * 3) * 3, m = p.length;
    for (let i = 0; i < m; i++) { const [x0, z0] = p[i], [x1, z1] = p[(i + 1) % m];
      pos.push(x0, 0, z0, x1, 0, z1, x1, h, z1, x0, 0, z0, x1, h, z1, x0, h, z0);
      for (const c of [c0, c0, c1, c0, c1, c1]) col.push(c.r, c.g, c.b);
      roofL.push(x0, h, z0, x1, h, z1); }
    const tri = THREE.ShapeUtils.triangulateShape(p.map(([x, z]) => new THREE.Vector2(x, z)), []);
    for (const t of tri) for (const v of t) { pos.push(p[v][0], h, p[v][1]); col.push(cr.r, cr.g, cr.b); }
  });
  if (pos.length) {
    const bg = new THREE.BufferGeometry(); bg.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); bg.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    const bm = new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0, side: THREE.DoubleSide }); mats.push([bm, .96]);
    bld.add(new THREE.Mesh(bg, bm));
    const rg2 = new THREE.BufferGeometry(); rg2.setAttribute('position', new THREE.Float32BufferAttribute(roofL, 3)); const rm = lineMat(ENERGY[3], 0); mats.push([rm, Math.min(.45, 4000 / Math.max(1, predios.length) + .12)]);
    bld.add(new THREE.LineSegments(rg2, rm));
  }
  g.add(bld);
  // traço de luz do trajeto, sempre por cima; aJam = 1 nos trechos lentos (índices originais da TomTom em R.indices)
  const lento = (i) => { const ix = R.indices ? R.indices[i] : i; return (R.lentos || []).some((s) => ix >= s.de && ix <= s.ate) ? 1 : 0; };
  const cum = [0]; for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + pts[i].distanceTo(pts[i - 1]));
  const Lt = cum.at(-1) || 1, rp = [], rn = [], rs = [], rv = [], rj = [];
  for (let i = 1; i < pts.length; i++) { const a = pts[i - 1], b = pts[i], dx = b.x - a.x, dz = b.z - a.z, l = Math.hypot(dx, dz) || 1, nx = -dz / l, nz = dx / l, j = lento(i - 1) && lento(i);
    for (const [p, sd, s] of [[a, -1, cum[i - 1]], [b, -1, cum[i]], [b, 1, cum[i]], [a, -1, cum[i - 1]], [b, 1, cum[i]], [a, 1, cum[i - 1]]]) { rp.push(p.x, 0, p.z); rn.push(nx, nz); rs.push(sd); rv.push(s / Lt); rj.push(j); } }
  const rgeo = new THREE.BufferGeometry(); rgeo.setAttribute('position', new THREE.Float32BufferAttribute(rp, 3)); rgeo.setAttribute('aN', new THREE.Float32BufferAttribute(rn, 2));
  rgeo.setAttribute('aSide', new THREE.Float32BufferAttribute(rs, 1)); rgeo.setAttribute('aS', new THREE.Float32BufferAttribute(rv, 1)); rgeo.setAttribute('aJam', new THREE.Float32BufferAttribute(rj, 1));
  const RU = { uDraw: { value: 0 }, uOpacity: { value: 0 }, uPos: { value: 1 }, uWidth: { value: 10 } };
  const route = new THREE.Mesh(rgeo, new THREE.ShaderMaterial({ vertexShader: RVERT, fragmentShader: RFRAG, uniforms: RU, transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide }));
  route.position.y = 2; route.renderOrder = 5; g.add(route);
  const ring = (color) => { const m = new THREE.Group(), lm = lineMat(color, 0); lm.depthTest = false;
    for (const r of [1, .6]) { const c = []; for (let i = 0; i <= 64; i++) c.push(new THREE.Vector3(Math.cos(i / 64 * TAU) * r, 0, Math.sin(i / 64 * TAU) * r)); m.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(c), lm)); }
    m.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 4, 0)]), lm)); m.lm = lm; m.renderOrder = 6; g.add(m); return m; };
  const you = ring(0xffffff), dest = ring(0xffb24d); you.position.copy(pts[0]).setY(3); dest.position.copy(pts.at(-1)).setY(3);
  const look = v3(0, 0, 0), up = v3(0, 1, 0);
  const corners = [v3(mx0, 0, mz0), v3(mx1, 0, mz0), v3(mx0, 0, mz1), v3(mx1, 0, mz1), v3(mx0, -H, mz1), v3(mx1, -H, mz1)];
  let t0 = null, dist = side * 1.6, phase = 'perto', vooEm = null, sVoo = 0;
  const cam = P.cam, destino = (R.destino || 'casa'), origemNome = (R.origem && R.origem !== 'você') ? R.origem : '';
  // apresentação em voo: a câmera percorre a rota baixinho, da origem ao destino; duração pelo comprimento
  const D = Math.max(10, Math.min(26, Lt / 700)), regioes = R.regioes || [], lentos = (R.lentos || []).filter((l) => l.s0 !== undefined);
  const pAt = (s) => { const d = Math.max(0, Math.min(1, s)) * Lt; let i = 1; while (i < cum.length - 1 && cum[i] < d) i++;
    const a = pts[i - 1], b = pts[i], k = (cum[i] - cum[i - 1]) > 0 ? (d - cum[i - 1]) / (cum[i] - cum[i - 1]) : 0; return a.clone().lerp(b, Math.max(0, Math.min(1, k))); };
  const vooCam = v3(0, 0, 0), vooLook = v3(0, 0, 0);
  const regiaoEm = (s) => { let r = null; for (const q of regioes) if (q[3] <= s + .02) r = q; return r; };
  const lentoEm = (s) => lentos.find((l) => s >= l.s0 && s <= l.s1) || null;
  const self = { g, U, city: true, finished: false, rota: R, miniPos: -1,
    camada(id) { if (id === 'apresentar') { vooEm = performance.now() / 1000 + .3; self.finished = false; } },
    tag: `HOLO · <b>trajeto</b> · ${(R.origem || 'daqui').toLowerCase()} → ${destino.toLowerCase()} · TOMTOM`, frame: (t, dt, h) => {
    if (t0 === null) t0 = t; const tc = t - t0, vis = h.vis, o = pts[0];
    const fovK = 2 * Math.tan(THREE.MathUtils.degToRad(cam.fov / 2)), hA = longa ? 1400 : 520, hB = side / fovK / Math.min(1, cam.aspect) * 1.05;
    const rise = ease((tc - 1.8) / 2.8), tilt = ease((tc - 3.6) / 3.6);
    const hTop = hA * Math.pow(hB / hA, rise), cTop = v3(o.x + (cx - o.x) * rise, 0, o.z + (cz - o.z) * rise);
    const az = .62 + Math.max(0, tc - 7.5) * .035, el = .66, tgt = v3(cx, -H * 2, cz);
    const mqAt = (d) => v3(cx + Math.sin(az) * Math.cos(el) * d, Math.sin(el) * d, cz + Math.cos(az) * Math.cos(el) * d);
    for (let it = 0; it < 3; it++) {                                   // distância em que a mesa inteira cabe no quadro (com folga)
      cam.position.copy(mqAt(dist)); cam.up.set(0, 1, 0); cam.lookAt(tgt); cam.updateMatrixWorld();
      let m = 0; for (const c of corners) { const q = c.clone().project(cam); m = Math.max(m, Math.abs(q.x), Math.abs(q.y)); } dist *= m / .97; }
    cam.position.lerpVectors(v3(cTop.x, hTop, cTop.z), mqAt(dist), tilt); look.lerpVectors(cTop, tgt, tilt);
    up.set(0, 0, -1).lerp(v3(0, 1, 0), ease(tilt * 1.5)).normalize();
    phase = tilt > .05 ? 'mesa' : rise > .05 ? 'sobe' : 'perto';
    // o voo: começa quando a mesa já apareceu (ou quando a pílula "Apresentar" pede), entra e sai em suave
    if (vooEm === null) vooEm = t0 + 9;
    const w = ease((t - vooEm) / 1.5) * (1 - ease((t - (vooEm + D)) / 2));
    if (w > 0) {
      sVoo = Math.max(0, Math.min(1, (t - vooEm) / D));
      const p = pAt(sVoo), adiante = pAt(sVoo + .03), dir = adiante.clone().sub(p); dir.y = 0; if (dir.lengthSq() < 1) dir.set(0, 0, -1); dir.normalize();
      const alt = longa ? 2600 : Math.max(240, side * .05);
      const alvoCam = p.clone().addScaledVector(dir, -alt * 1.3).setY(alt), alvoLook = pAt(sVoo + .05).setY(0);
      if (w < .02 || vooCam.lengthSq() === 0) { vooCam.copy(alvoCam); vooLook.copy(alvoLook); }
      vooCam.lerp(alvoCam, .08); vooLook.lerp(alvoLook, .1);   // suaviza as curvas
      cam.position.lerp(vooCam, w); look.lerp(vooLook, w); up.lerp(v3(0, 1, 0), w).normalize();
      RU.uPos.value = sVoo; self.miniPos = sVoo;
    } else RU.uPos.value = 1;
    phase = w > .5 ? 'voo' : phase;
    cam.up.copy(up); cam.lookAt(look);
    const camD = cam.position.distanceTo(look);
    for (const [m, op] of mats) m.opacity = vis * op;
    bld.scale.y = .02 + .98 * ease(tc / 1.4) * (1 + (longa ? 0 : 1.2) * tilt);
    if (!h.out) RU.uDraw.value = ease((tc - 3.6) / 4.0);
    RU.uOpacity.value = vis; RU.uWidth.value = Math.max(3, camD * .0055);
    const ms = Math.max(18, camD * .011), pul = 1 + .3 * Math.sin(t * 4);
    you.scale.set(ms * pul, ms * 1.5, ms * pul); dest.scale.set(ms * pul, ms * 2.5, ms * pul); you.lm.opacity = vis; dest.lm.opacity = vis * ease(RU.uDraw.value * 1.3 - .3);
    if (!(w > 0)) self.miniPos = RU.uDraw.value;
    if (tc > 15 && t > vooEm + D + 3) self.finished = true;
  }, labels: (h) => {
    const c2 = P.fx, S = P.S, a = h.vis, mono = getComputedStyle(document.documentElement).getPropertyValue('--mono'), used = [];
    const pr = (x, z) => { const v = v3(x, 0, z).project(cam); return v.z < 1 && Math.abs(v.x) < 1 && Math.abs(v.y) < 1 ? [S.x + (v.x + 1) / 2 * S.w, S.y + (1 - v.y) / 2 * S.h] : null; };
    const free = (q) => used.every(([u, w]) => Math.abs(u - q[0]) > 130 || Math.abs(w - q[1]) > 22);
    const tag = (q, txt, color, size, bold, dot = true) => { if (!q || !free(q)) return false; used.push(q); c2.font = `${bold ? 700 : 500} ${size}px ${mono}`; c2.fillStyle = color;
      if (dot) c2.fillRect(q[0] - 1.5, q[1] - 1.5, 3, 3); c2.fillText(txt, q[0] + 8, q[1]); return true; };
    c2.save(); c2.textBaseline = 'middle'; c2.globalAlpha = a;
    tag(pr(pts[0].x, pts[0].z), origemNome ? origemNome.toUpperCase() : 'VOCÊ ESTÁ AQUI', '#ffffff', 11, true);
    if (RU.uDraw.value > .97) tag(pr(pts.at(-1).x, pts.at(-1).z), destino.toUpperCase(), '#ffc27a', 11, true);
    if (phase === 'mesa') { let k = 0; c2.globalAlpha = a * .6;
      const lista = longa ? (R.cidades || []).map(([nm, x, z]) => [nm, x, z, 1]) : [...(R.bairros || [])].sort((u, w) => w[3] - u[3]);
      const ends = [pts[0], pts.at(-1)];
      for (const [nm, x, z] of lista) { if (k >= (longa ? 6 : 4) || x < mx0 || x > mx1 || z < mz0 || z > mz1 || ends.some((e) => Math.hypot(e.x - x, e.z - z) < side * .12)) continue; if (tag(pr(x, z), nm.toUpperCase(), '#c9ced8', 9, false)) k++; }
      if (longa && R.estados) { c2.globalAlpha = a * .35; for (const e of R.estados) if (e.c[0] > mx0 && e.c[0] < mx1 && e.c[1] > mz0 && e.c[1] < mz1) tag(pr(e.c[0], e.c[1]), e.uf, '#e6ebf2', 20, true, false); } }
    const km = (m) => (m / 1000).toFixed(m < 100000 ? 1 : 0).replace('.', ','), dur = (m) => m >= 60 ? `${Math.floor(m / 60)} H ${String(m % 60).padStart(2, '0')}` : `${m} MIN`;
    if (phase === 'voo') {   // apresentação: a região onde a câmera está, o quanto já andou e a lentidão do trecho
      const rg = regiaoEm(sVoo), lt = lentoEm(sVoo), p = pAt(sVoo), q = pr(p.x, p.z);
      if (rg) { const qr = pr(rg[1], rg[2]); if (qr) { c2.globalAlpha = a * .9; c2.font = `700 14px ${mono}`; c2.fillStyle = '#ffffff'; c2.fillText(rg[0].toUpperCase(), qr[0] + 10, qr[1]); } }
      if (q && lt) { c2.globalAlpha = a; c2.font = `700 11px ${mono}`; c2.fillStyle = '#ff3b1f'; c2.fillText(`LENTIDÃO · +${lt.atraso_min} MIN · ${String(lt.km).replace('.', ',')} KM`, q[0] + 12, q[1] - 16); }
      c2.globalAlpha = a * .9; c2.font = `500 10px ${mono}`; c2.fillStyle = '#c9ced8';
      const partes = [rg ? `PASSANDO POR ${rg[0].toUpperCase()}` : `A CAMINHO DE ${destino.toUpperCase()}`, `${km(sVoo * Lt)} DE ${km(Lt)} KM`, `${dur(R.min_agora)} NO TOTAL`];
      if (R.atraso_min > 0) partes.push(`+${R.atraso_min} MIN DE TRÂNSITO`);
      c2.fillText(partes.join(' · '), S.x + 12, S.y + S.h - 14);
    } else {
      c2.globalAlpha = a * .85; c2.font = `500 10px ${mono}`; c2.fillStyle = '#c9ced8';
      const res = [`TRAJETO ${origemNome ? 'DE ' + origemNome.toUpperCase() + ' ' : ''}ATÉ ${destino.toUpperCase()}`, `${km(Lt)} KM`, dur(R.min_agora)];
      if (R.atraso_min > 0) res.push(`+${R.atraso_min} MIN DE TRÂNSITO`); if (lentos.length) res.push(`${lentos.length} TRECHO${lentos.length > 1 ? 'S' : ''} LENTO${lentos.length > 1 ? 'S' : ''}`);
      c2.fillText(phase === 'perto' ? (origemNome ? origemNome.toUpperCase() : 'VOCÊ ESTÁ AQUI') : res.join(' · '), S.x + 12, S.y + S.h - 14);
    }
    c2.restore();
  } };
  return self;
}
