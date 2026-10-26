// Trânsito da cidade agora: São Paulo inteira num tabuleiro (vias principais, rios e bairros da Overture) e por cima
// as ocorrências da TomTom: lentidão em faixas de luz (amarelo -> vermelho pela gravidade), interdições, obras,
// acidentes e alagamentos em pontos pulsando, e etiquetas nas piores lentidões. Começa de cima e inclina devagar.
// Dados (/orbit/sexta/transito): metros locais com a Praça da Sé em 0,0 (z para o sul).
import { THREE, P, TAU, ENERGY, ease, v3, holoUniforms, box } from '../holo.js';
import * as dados from '../dados.js';

const EXAG = 2.5;   // relevo: alturas do terreno exageradas (a cidade tem 48 km e o desnível é de ~900 m); mais que isso, os prédios parecem miniatura

const FVERT = `attribute vec2 aN; attribute float aSide, aDist; uniform float uWidth; varying float vSide, vDist;
  void main() { vec3 p = position + vec3(aN.x, 0.0, aN.y) * aSide * uWidth; vSide = aSide; vDist = aDist; gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0); }`;
const FFRAG = `uniform vec3 uCor; uniform float uOpacity, uTime, uWidth, uVel; varying float vSide, vDist;
  void main() { float core = exp(-vSide * vSide * 5.0), fluxo = fract(vDist / (uWidth * 9.0) - uTime * uVel);
    float traco = .55 + .45 * smoothstep(.0, .15, fluxo) * smoothstep(.6, .35, fluxo);   // traços andando no sentido do trânsito
    gl_FragColor = vec4(uCor * (1.0 + core * .5), uOpacity * min(1.0, .3 + core * 1.3) * traco); }`;
const PVERT = `attribute vec3 aCor; attribute float aFase; uniform float uSize, uTime; varying vec3 vCor; varying float vPulso;
  void main() { vCor = aCor; vPulso = .55 + .45 * sin(uTime * 3.0 + aFase); vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mv; gl_PointSize = clamp(uSize * (0.7 + 0.5 * vPulso), 3.0, 22.0); }`;
const PFRAG = `uniform float uOpacity; varying vec3 vCor; varying float vPulso;
  void main() { float d = length(gl_PointCoord - .5); if (d > .5) discard; float anel = smoothstep(.5, .38, d) * smoothstep(.22, .34, d), miolo = smoothstep(.2, .0, d);
    gl_FragColor = vec4(vCor * (1.2 + miolo), uOpacity * (anel * .9 + miolo) * (.6 + .4 * vPulso)); }`;
const GRAV = ['#ffd08a', '#ffb24d', '#ff7a12', '#ff3b1f', '#ff1f3d'];   // gravidade da lentidão 0..4
const PONTO = { 'via interditada': '#ff2a2a', obras: '#ffd23a', acidente: '#ffffff', alagamento: '#4fb6ff', 'faixa fechada': '#ff8a3a', 'veículo quebrado': '#ffc27a', perigo: '#ffc27a' };

export async function criar(T) {
  if (!T || T.erro) throw new Error(T && T.erro || 'trânsito indisponível');
  const g = new THREE.Group(), U = holoUniforms(0, 1), mats = [];
  const todos = [...(T.vias || []).flatMap(([, l]) => l), ...T.ocorrencias.flatMap((o) => o.linha)];
  let a0 = -24000, a1 = 24000, b0 = -26000, b1 = 26000;   // a cidade (se a base ainda não chegou, só as ocorrências)
  for (const [x, z] of todos) { a0 = Math.min(a0, x); a1 = Math.max(a1, x); b0 = Math.min(b0, z); b1 = Math.max(b1, z); }
  const cx = (a0 + a1) / 2, cz = (b0 + b1) / 2, half = Math.max(a1 - a0, b1 - b0) / 2 * 1.04, side = half * 2;
  const mx0 = cx - half, mx1 = cx + half, mz0 = cz - half, mz1 = cz + half, H = side * .012;
  const lineMat = (color, op) => { const m = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }); mats.push([m, op]); return m; };
  const planos = [];   // geometrias deitadas no chão: com o relevo ligado, cada vértice sobe até o terreno
  const gCidade = new THREE.Group(), gLent = new THREE.Group(), gPontos = new THREE.Group(); g.add(gCidade, gLent, gPontos);
  const linhas = (lista, color, op, y, grupo = gCidade) => { const arr = []; for (const l of lista) for (let i = 1; i < l.length; i++) arr.push(l[i - 1][0], 0, l[i - 1][1], l[i][0], 0, l[i][1]);
    if (!arr.length) return; const gg = new THREE.BufferGeometry(); gg.setAttribute('position', new THREE.Float32BufferAttribute(arr, 3)); planos.push(gg);
    const s = new THREE.LineSegments(gg, lineMat(color, op)); s.position.y = y; grupo.add(s); };
  // tabuleiro escuro, borda acesa e grade leve
  const top = new THREE.Mesh(new THREE.PlaneGeometry(side, side).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0x06070b, transparent: true, opacity: 0, depthWrite: false }));
  top.position.set(cx, -5, cz); top.renderOrder = -10; g.add(top); mats.push([top.material, .94]);   // sempre antes das luzes (inclinado, ele cobria as linhas)
  const E = []; box(E, mx0, -H, mz0, mx1, 0, mz1);
  { const gg = new THREE.BufferGeometry(); gg.setAttribute('position', new THREE.Float32BufferAttribute(E, 3)); g.add(new THREE.LineSegments(gg, lineMat(ENERGY[1], .9))); }
  const GR = []; for (let i = 1; i < 16; i++) { const x = mx0 + side * i / 16, z = mz0 + side * i / 16; GR.push([[x, mz0], [x, mz1]], [[mx0, z], [mx1, z]]); }
  linhas(GR, ENERGY[2], .06, 2);
  // a cidade: rios em azul-gelo, vias secundárias apagadas, as grandes (marginais, rodovias) mais acesas
  linhas(T.agua || [], '#9cc8ea', .4, 4);
  linhas((T.vias || []).filter(([n]) => n < 3).map(([, l]) => l), '#8b93a3', .22, 6);
  linhas((T.vias || []).filter(([n]) => n >= 3).map(([, l]) => l), '#e8dccb', .55, 8);
  // lentidão: faixas de luz por cima de tudo, cor pela gravidade
  const fitas = [];
  for (let gr = 0; gr <= 4; gr++) {
    const pos = [], nrm = [], lado = [], dist = [];
    for (const o of T.ocorrencias) {
      if (o.linha.length < 2 || (o.tipo !== 'lentidão' && o.tipo !== 'via interditada') || Math.min(4, o.gravidade) !== gr || (o.tipo === 'via interditada' && o.km < .3)) continue;
      let s = 0;
      for (let i = 1; i < o.linha.length; i++) { const [ax, az] = o.linha[i - 1], [bx, bz] = o.linha[i], dx = bx - ax, dz = bz - az, l0 = Math.hypot(dx, dz); if (l0 < .5) continue; const l = l0, nx = -dz / l, nz = dx / l;
        for (const [px, pz, sd, sa] of [[ax, az, -1, s], [bx, bz, -1, s + l], [bx, bz, 1, s + l], [ax, az, -1, s], [bx, bz, 1, s + l], [ax, az, 1, s]]) { pos.push(px, 0, pz); nrm.push(nx, nz); lado.push(sd); dist.push(sa); }
        s += l; }
    }
    if (!pos.length) continue;
    const gg = new THREE.BufferGeometry(); gg.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); gg.setAttribute('aN', new THREE.Float32BufferAttribute(nrm, 2)); gg.setAttribute('aSide', new THREE.Float32BufferAttribute(lado, 1)); gg.setAttribute('aDist', new THREE.Float32BufferAttribute(dist, 1));
    const m = new THREE.ShaderMaterial({ vertexShader: FVERT, fragmentShader: FFRAG, transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
      uniforms: { uCor: { value: new THREE.Color(GRAV[gr]) }, uOpacity: { value: 0 }, uTime: U.uTime, uWidth: { value: 20 }, uVel: { value: [1.2, .9, .6, .35, .2][gr] } } });   // parado = traços quase sem andar
    const f = new THREE.Mesh(gg, m); f.position.y = 12; f.renderOrder = 5; gLent.add(f); fitas.push(m); planos.push(gg);
  }
  // pontos: interdições, obras, acidentes, alagamentos (no meio da ocorrência)
  const pp = [], pc = [], pf = [], cor = new THREE.Color();
  for (const o of T.ocorrencias) { const c = PONTO[o.tipo]; if (!c) continue; const p = o.linha[Math.floor(o.linha.length / 2)];
    cor.set(c); pp.push(p[0], 0, p[1]); pc.push(cor.r, cor.g, cor.b); pf.push(Math.random() * TAU); }
  const PU = { uSize: { value: 9 }, uTime: U.uTime, uOpacity: { value: 0 } };
  if (pp.length) { const gg = new THREE.BufferGeometry(); gg.setAttribute('position', new THREE.Float32BufferAttribute(pp, 3)); gg.setAttribute('aCor', new THREE.Float32BufferAttribute(pc, 3)); gg.setAttribute('aFase', new THREE.Float32BufferAttribute(pf, 1));
    const pts = new THREE.Points(gg, new THREE.ShaderMaterial({ vertexShader: PVERT, fragmentShader: PFRAG, uniforms: PU, transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
    pts.position.y = 16; pts.renderOrder = 6; gPontos.add(pts); planos.push(gg); }
  const piores = T.ocorrencias.filter((o) => o.tipo === 'lentidão' && o.linha.length).slice(0, 7);
  for (const gg of planos) gg.userData.y0 = Float32Array.from(gg.attributes.position.array);

  // ---------- Camadas: completo / limpo / só lentidão / interdições e eventos; prédios 3D e relevo ----------
  let zona = null, maquete = null, avisoZona = '', cidade3d = true, massaMesh = null, avisoMassa = '';
  let modo = 'completo', comRelevo = false, rel = null, terreno = null;
  const alturaEm = (x, z) => {   // altura do terreno (já exagerada) num ponto, por interpolação na grade
    if (!rel || !comRelevo) return 0;
    const n = rel.n, fx = (x - rel.x0) / (rel.x1 - rel.x0) * (n - 1), fz = (z - rel.z0) / (rel.z1 - rel.z0) * (n - 1);
    const i = Math.max(0, Math.min(n - 2, Math.floor(fx))), j = Math.max(0, Math.min(n - 2, Math.floor(fz))), u = Math.min(1, Math.max(0, fx - i)), w = Math.min(1, Math.max(0, fz - j));
    const H = (a, b) => (rel.alturas[b * n + a] - rel.min) * EXAG;
    return (H(i, j) * (1 - u) + H(i + 1, j) * u) * (1 - w) + (H(i, j + 1) * (1 - u) + H(i + 1, j + 1) * u) * w;
  };
  const assentar = () => {   // sobe (ou desce) tudo que é plano até o terreno
    for (const gg of planos) { const p = gg.attributes.position.array, o = gg.userData.y0;
      for (let k = 0; k < p.length; k += 3) p[k + 1] = o[k + 1] + alturaEm(o[k], o[k + 2]); gg.attributes.position.needsUpdate = true; }
    refazerLads();   // os prédios de perto se remontam apoiados no terreno novo
    if (maquete) assentarMaquete();
    assentarMassa(); assentarPins();
    top.visible = !comRelevo; if (terreno) terreno.visible = comRelevo;
  };
  async function ligarRelevo() {
    if (!rel) { rel = await dados.obter('sexta/relevo'); if (!rel || rel.erro) { rel = null; comRelevo = false; return; } }
    if (!terreno) {   // malha do terreno em vidro escuro com as curvas da grade acesas
      const n = rel.n, gg = new THREE.PlaneGeometry(rel.x1 - rel.x0, rel.z1 - rel.z0, n - 1, n - 1).rotateX(-Math.PI / 2), p = gg.attributes.position.array;
      for (let k = 0, v = 0; k < p.length; k += 3, v++) { p[k] += (rel.x0 + rel.x1) / 2; p[k + 2] += (rel.z0 + rel.z1) / 2; p[k + 1] = (rel.alturas[v] - rel.min) * EXAG - 4; }
      gg.computeVertexNormals();
      const fundo = new THREE.Mesh(gg, new THREE.MeshBasicMaterial({ color: 0x0a0806, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide })); mats.push([fundo.material, .9]);
      const grade = new THREE.LineSegments(new THREE.WireframeGeometry(gg), lineMat(ENERGY[2], .1));
      fundo.renderOrder = -9; terreno = new THREE.Group(); terreno.add(fundo, grade); g.add(terreno);
    }
    assentar();
  }
  const vista = () => P.vista || { x: P.alvo.x, z: P.alvo.z, d: P.cam.position.distanceTo(P.alvo) };   // o que está na tela (com zoom e arraste)
  // ---------- De perto: ladrilhos de ~2 km com os prédios e as ruas de verdade ----------
  // A tela pede só os ladrilhos da vista, do mais perto ao mais longe; cada um entra assim que chega (montado aos
  // poucos, sem travar) e fica guardado; ao arrastar, só os novos carregam. A maquete some exatamente onde o
  // ladrilho de verdade está (sem círculo).
  const LAD = .02, KX = 111320 * Math.cos(-23.5505 * Math.PI / 180), KY = 110540, POR_QUADRO = 2500, GUARDA = 36;
  const lads = new Map(), fila = [];   // id 'a_b' -> { id, k, estado, d, g, i, usado }; fila: ladrilhos sendo montados
  let pedindo = 0, revisao = 0, aviso3d = '';
  const chaveDe = (x, z) => [Math.floor((-z / KY - 23.5505) / LAD), Math.floor((x / KX - 46.6333) / LAD)];
  const caixaDe = ([a, b]) => [(b * LAD + 46.6333) * KX, -((a + 1) * LAD + 23.5505) * KY, ((b + 1) * LAD + 46.6333) * KX, -(a * LAD + 23.5505) * KY];
  const corP = [new THREE.Color(0x0b0a09), new THREE.Color(0x3a2a1c), new THREE.Color(0x5a3a1e)];
  async function pedir(L) {
    L.estado = 'pedindo'; L.em = performance.now(); pedindo++;
    const r = await dados.obter('sexta/ladrilho', { k: L.id, ...(P.celular ? { leve: '1' } : {}) }).catch(() => null);
    pedindo--; L.em = performance.now();
    if (!r) L.estado = 'erro';
    else if (r.mapa === 'pronto') { L.d = r; L.estado = 'pronto'; }
    else L.estado = r.mapa === 'baixando' ? 'baixando' : 'indisponivel';
  }
  function montarPedaco(L) {   // até POR_QUADRO prédios por quadro; as ruas vão no primeiro pedaço
    if (!L.g) { L.g = new THREE.Group(); L.g.userData.t0 = performance.now() / 1000; L.i = 0; g.add(L.g); ocultarMassa(L.id, true);
      for (const [peq, cor, op] of [[true, '#7c8494', .45], [false, '#e3d8c6', .7]]) {   // ruas de verdade, no chão
        const R = [];
        for (const r of L.d.ruas) { if ((r[0] < 2) !== peq) continue;
          for (let i = 3; i + 1 < r.length; i += 2) R.push(r[i - 2], alturaEm(r[i - 2], r[i - 1]) + 2, r[i - 1], r[i], alturaEm(r[i], r[i + 1]) + 2, r[i + 1]); }
        if (!R.length) continue;
        const gr = new THREE.BufferGeometry(); gr.setAttribute('position', new THREE.Float32BufferAttribute(R, 3));
        const ln = new THREE.LineSegments(gr, new THREE.LineBasicMaterial({ color: cor, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }));
        ln.material.userData.op = op; ln.renderOrder = 2; L.g.add(ln);
      } }
    const pos = [], col = [], topo = [], [c0, c1, cr] = corP, fim = Math.min(L.d.predios.length, L.i + POR_QUADRO);
    for (; L.i < fim; L.i++) {
      const b = L.d.predios[L.i], m = (b.length - 1) / 2; if (m < 3) continue;
      const h0 = alturaEm(b[1], b[2]), h = (b[0] || 9) + h0, pts = [];
      for (let j = 0; j < m; j++) { const x0 = b[1 + 2 * j], z0 = b[2 + 2 * j], x1 = b[1 + 2 * ((j + 1) % m)], z1 = b[2 + 2 * ((j + 1) % m)];
        pos.push(x0, h0, z0, x1, h0, z1, x1, h, z1, x0, h0, z0, x1, h, z1, x0, h, z0); for (const c of [c0, c0, c1, c0, c1, c1]) col.push(c.r, c.g, c.b);
        topo.push(x0, h, z0, x1, h, z1); pts.push(new THREE.Vector2(x0, z0)); }
      for (const t of THREE.ShapeUtils.triangulateShape(pts, [])) for (const v of t) { pos.push(pts[v].x, h, pts[v].y); col.push(cr.r, cr.g, cr.b); }
    }
    if (pos.length) {
      const gp = new THREE.BufferGeometry(); gp.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); gp.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
      const gt = new THREE.BufferGeometry(); gt.setAttribute('position', new THREE.Float32BufferAttribute(topo, 3));
      const mp = new THREE.Mesh(gp, new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0, side: THREE.DoubleSide })); mp.material.userData.op = .95;
      const mt = new THREE.LineSegments(gt, new THREE.LineBasicMaterial({ color: ENERGY[3], transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false })); mt.material.userData.op = .55;
      L.g.add(mp, mt);
    }
    return L.i >= L.d.predios.length;
  }
  function soltarLad(L) {   // desmonta (os dados ficam, para remontar rápido)
    if (!L.g) return;
    g.remove(L.g); L.g.traverse((o) => { o.geometry && o.geometry.dispose(); o.material && o.material.dispose(); }); L.g = null; ocultarMassa(L.id, false);
    const i = fila.indexOf(L); if (i >= 0) fila.splice(i, 1);
  }
  const refazerLads = () => { for (const L of lads.values()) soltarLad(L); };   // relevo mudou: remontam apoiados no terreno novo
  function revisar() {   // quais ladrilhos a vista quer, e o que pedir, montar, mostrar e soltar
    const V = vista(), agora = performance.now(), quer = [];
    if (cidade3d && V.d < 4000) {
      const R = Math.min(6000, Math.max(1800, V.d * 1.8)), [ka, kb] = chaveDe(V.x, V.z), n = Math.ceil(R / 2000) + 1;
      for (let i = -n; i <= n; i++) for (let j = -n; j <= n; j++) { const k = [ka + i, kb + j], [x0, z0, x1, z1] = caixaDe(k);
        const dd = Math.hypot(Math.max(x0 - V.x, 0, V.x - x1), Math.max(z0 - V.z, 0, V.z - z1)); if (dd <= R) quer.push([dd, k]); }
      quer.sort((p, q) => p[0] - q[0]);
    }
    const ids = new Set(quer.map(([, k]) => k.join('_')));
    let baixando = 0;
    for (const [, k] of quer) {
      const id = k.join('_'); let L = lads.get(id);
      if (!L) lads.set(id, L = { id, k, estado: 'novo' });
      L.usado = agora;
      if (L.estado === 'baixando') baixando++;
      const tentar = L.estado === 'novo' || ((L.estado === 'baixando' || L.estado === 'erro') && agora - L.em > 30000);
      if (tentar && pedindo < 3) pedir(L);
      else if (L.estado === 'pronto' && !L.g && !fila.includes(L)) fila.push(L);
      if (L.g && !L.g.visible) { L.g.visible = true; ocultarMassa(id, true); }
    }
    for (const L of lads.values()) if (L.g && L.g.visible && !ids.has(L.id)) { L.g.visible = false; ocultarMassa(L.id, false); const i = fila.indexOf(L); if (i >= 0) fila.splice(i, 1); }
    // guarda os últimos GUARDA ladrilhos; os mais antigos fora da vista são desmontados e esquecidos
    const fora = [...lads.values()].filter((L) => !ids.has(L.id) && L.estado !== 'pedindo').sort((p, q) => p.usado - q.usado);
    while (lads.size > GUARDA && fora.length) { const L = fora.shift(); soltarLad(L); lads.delete(L.id); }
    aviso3d = baixando ? `baixando ${baixando} ${baixando > 1 ? 'pedaços' : 'pedaço'} da cidade (só da primeira vez, alguns minutos)…` : '';
  }
  // ---------- 3D por zona: a maquete das quadras (200 m, altura média dos prédios) ----------
  const NOMES_ZONA = { centro: 'Centro', norte: 'Norte', sul: 'Sul', leste: 'Leste', oeste: 'Oeste' };
  let quadras = [];
  function assentarMaquete() {
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3();
    quadras.forEach(([x, z, h, cob], i) => { const lado = 200 * Math.sqrt(Math.max(.15, cob)) * .92;
      m.compose(p.set(x, alturaEm(x, z), z), q, s.set(lado, Math.max(3, h) * 2, lado)); maquete.setMatrixAt(i, m); });   // altura ×2 para ler na escala da zona
    maquete.instanceMatrix.needsUpdate = true;
  }
  // ---------- Cidade 3D: de longe, os quarteirões da cidade inteira; de perto, os prédios de verdade da área na tela ----------
  const ZONA_XY = { centro: [-23.55, -46.64, 9000], norte: [-23.457, -46.66, 22000], sul: [-23.685, -46.70, 23000], leste: [-23.555, -46.485, 25000], oeste: [-23.58, -46.75, 15000] };
  const xyDe = (la, lo) => [(lo + 46.6333) * 111320 * Math.cos(-23.5505 * Math.PI / 180), -(la + 23.5505) * 110540];
  const ocultos = new Set();   // ladrilhos com os prédios de verdade montados: ali a maquete some
  let massaPorLad = new Map(), massaLad = [];
  function matrizMassa(i, M) {
    const [x, z, h, cob] = massaMesh.userData.q[i];
    if (ocultos.has(massaLad[i])) return M.makeScale(0, 0, 0);
    const lado = massaMesh.userData.C * Math.sqrt(Math.max(.12, cob)) * .9;
    return M.compose(v3(x, alturaEm(x, z), z), new THREE.Quaternion(), v3(lado, Math.max(3, h) * 1.3, lado));
  }
  function ocultarMassa(id, sim) {
    if (sim) ocultos.add(id); else ocultos.delete(id);
    if (!massaMesh) return;
    const M = new THREE.Matrix4(); for (const i of massaPorLad.get(id) || []) massaMesh.setMatrixAt(i, matrizMassa(i, M));
    massaMesh.instanceMatrix.needsUpdate = true;
  }
  async function ligarMassa() {
    if (massaMesh || !cidade3d) return;
    const r = await dados.obter('sexta/massa', P.celular ? { leve: '1' } : {}).catch(() => null);
    if (!r || !cidade3d || massaMesh) return;
    if (r.mapa !== 'pronto') { avisoMassa = r.mapa === 'baixando' ? 'montando a cidade em 3D (uma vez só, alguns minutos)…' : ''; if (r.mapa === 'baixando') setTimeout(ligarMassa, 60000); return; }
    avisoMassa = '';
    const q = r.quarteiroes, C = r.celula || 100;
    // caixa com cor por vértice: topo laranja aceso, laterais escurecendo para baixo
    const caixa = new THREE.BoxGeometry(1, 1, 1).translate(0, .5, 0), pos = caixa.attributes.position, cor = [];
    for (let i = 0; i < pos.count; i++) { const y = pos.getY(i), topo = caixa.attributes.normal.getY(i) > .5;
      const c = topo ? [1, .62, .26] : [.12 + .3 * y, .07 + .17 * y, .04 + .06 * y]; cor.push(...c); }
    caixa.setAttribute('color', new THREE.Float32BufferAttribute(cor, 3));
    const m = new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, opacity: 0 });
    massaMesh = new THREE.InstancedMesh(caixa, m, q.length);
    // brilho pela altura: casas baixas quase apagadas, prédios altos acesos (senão vira um tapete laranja uniforme)
    const ci = new THREE.Color();
    q.forEach(([, , h], i) => { const f = Math.min(1, Math.max(0, (h - 5) / 45)); ci.setScalar(.16 + .84 * Math.pow(f, .8)); massaMesh.setColorAt(i, ci); });
    massaMesh.userData = { q, C, t0: performance.now() / 1000 };
    massaPorLad = new Map(); massaLad = q.map(([x, z], i) => { const id = chaveDe(x, z).join('_'); if (!massaPorLad.has(id)) massaPorLad.set(id, []); massaPorLad.get(id).push(i); return id; });
    const M = new THREE.Matrix4(); q.forEach((_, i) => massaMesh.setMatrixAt(i, matrizMassa(i, M))); massaMesh.renderOrder = 1; massaMesh.frustumCulled = false; g.add(massaMesh); mats.push([m, .95]);
  }
  function assentarMassa() {
    if (!massaMesh) return;
    const M = new THREE.Matrix4(); massaMesh.userData.q.forEach((_, i) => massaMesh.setMatrixAt(i, matrizMassa(i, M)));
    massaMesh.instanceMatrix.needsUpdate = true;
  }
  function desligarMassa() { if (!massaMesh) return; g.remove(massaMesh); const i = mats.findIndex(([m]) => m === massaMesh.material); if (i >= 0) mats.splice(i, 1); massaMesh.geometry.dispose(); massaMesh.material.dispose(); massaMesh = null; }
  ligarMassa();
  // destaque da zona: contorno dos distritos dela (Overture) em azul-gelo e um véu por dentro
  let contornos = null, destaque = null;
  async function destacarZona(n) {
    if (destaque) { g.remove(destaque); destaque.traverse((o) => { o.geometry && o.geometry.dispose(); o.material && o.material.dispose(); }); destaque = null; }
    if (!n) return;
    contornos ||= await dados.obter('sexta/zonas').catch(() => null);
    if (!contornos || !contornos[n] || zona !== n) return;
    const L = [], tri = [];
    for (const [, pts] of contornos[n]) {
      for (let i = 0; i < pts.length; i++) { const a = pts[i], b = pts[(i + 1) % pts.length]; L.push(a[0], alturaEm(a[0], a[1]) + 30, a[1], b[0], alturaEm(b[0], b[1]) + 30, b[1]); }
      for (const t of THREE.ShapeUtils.triangulateShape(pts.map(([x, z]) => new THREE.Vector2(x, z)), [])) for (const v of t) tri.push(pts[v][0], alturaEm(pts[v][0], pts[v][1]) + 20, pts[v][1]);
    }
    const gl = new THREE.BufferGeometry(); gl.setAttribute('position', new THREE.Float32BufferAttribute(L, 3));
    const gf = new THREE.BufferGeometry(); gf.setAttribute('position', new THREE.Float32BufferAttribute(tri, 3));
    destaque = new THREE.Group();
    const borda = new THREE.LineSegments(gl, new THREE.LineBasicMaterial({ color: 0x7fd8ff, transparent: true, opacity: .95, blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false }));
    const veu = new THREE.Mesh(gf, new THREE.MeshBasicMaterial({ color: 0x3aa8ff, transparent: true, opacity: .13, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
    borda.renderOrder = 7; veu.renderOrder = 3; destaque.add(veu, borda); g.add(destaque);
  }
  async function ligarZona(nome, voar = true) {
    zona = nome; avisoZona = `zona ${NOMES_ZONA[nome].toLowerCase()} · montando…`;
    const r = await dados.obter('sexta/zona', { nome, ...(P.celular ? { leve: '1' } : {}) }).catch(() => null);
    if (!r || zona !== nome) return;
    if (voar && P.voar) P.voar(r.centro[0], r.centro[1], r.largura);
    if (maquete) { g.remove(maquete); maquete.geometry.dispose(); maquete.material.dispose(); maquete = null; }
    quadras = r.quadras || [];
    avisoZona = r.mapa === 'baixando' ? `zona ${NOMES_ZONA[nome].toLowerCase()} · baixando ${r.pedacos[0]}/${r.pedacos[1]} pedaços (só da primeira vez)…` : '';
    if (r.mapa === 'baixando') setTimeout(() => zona === nome && ligarZona(nome, false), 60000);   // garantia, caso o aviso de progresso se perca
    if (!quadras.length) return;
    const cx = new THREE.Color(), cor = (h) => cx.setRGB(.35 + Math.min(1, h / 60) * .65, .18 + Math.min(1, h / 60) * .45, .06 + Math.min(1, h / 60) * .2);
    maquete = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1).translate(0, .5, 0), new THREE.MeshBasicMaterial({ transparent: true, opacity: .9 }), quadras.length);
    quadras.forEach(([, , h], i) => maquete.setColorAt(i, cor(h)));
    assentarMaquete(); maquete.userData.t0 = performance.now() / 1000; maquete.scale.y = .02; maquete.renderOrder = 2; g.add(maquete);
  }
  // ---------- Pins: você (celular), casa, trabalho e o que ela marcar ----------
  const PIN = { voce: ['Você', '#4fd1ff'], casa: ['Casa', '#3ddc84'], trabalho: ['Trabalho', '#ffb24d'], marca: ['', '#ff5fa2'], via: ['', '#7fd8ff'] };
  const gPins = new THREE.Group(); g.add(gPins);
  let lugares = null, pins = [], lugaresEm = 0, voarPara = null;
  const mostrarPin = { voce: true, casa: true, trabalho: true }, marcasOff = new Set();   // marcas desligadas (pela pílula)
  function fazerPins() {
    for (const p of pins) { gPins.remove(p.g); p.g.traverse((o) => { o.geometry && o.geometry.dispose(); o.material && o.material.dispose(); }); }
    pins = [];
    if (!lugares) return;
    const lista = [];
    if (lugares.voce) lista.push(['voce', lugares.voce.x, lugares.voce.z, 'Você']);
    for (const k of ['casa', 'trabalho']) if (lugares[k]) lista.push([k, lugares[k][0], lugares[k][1], PIN[k][0]]);
    for (const m of lugares.marcas || []) lista.push(['marca', m.x, m.z, m.nome]);   // visibilidade de cada uma: marcasOff
    for (const [tipo, x, z, nome] of lista) novoPin(tipo, x, z, nome);
    if (viaAtiva && viaAtiva.pin) novoPin('via', viaAtiva.pin[0], viaAtiva.pin[1], viaAtiva.nome);
    assentarPins();
  }
  function novoPin(tipo, x, z, nome) {
    {
      const cor = new THREE.Color(PIN[tipo][1]), mat = (op) => new THREE.MeshBasicMaterial({ color: cor, transparent: true, opacity: op, blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false, side: THREE.DoubleSide });
      const pg = new THREE.Group();
      const feixe = new THREE.Mesh(new THREE.CylinderGeometry(.5, .5, 1, 8, 1, true).translate(0, .5, 0), mat(.8));
      const anel = new THREE.Mesh(new THREE.RingGeometry(.75, 1, 48).rotateX(-Math.PI / 2), mat(.9));
      const onda = new THREE.Mesh(new THREE.RingGeometry(.9, 1, 48).rotateX(-Math.PI / 2), mat(.6));
      const miolo = new THREE.Mesh(new THREE.CircleGeometry(.35, 24).rotateX(-Math.PI / 2), mat(1));
      for (const o of [feixe, anel, onda, miolo]) { o.renderOrder = 9; o.material.userData.op = o.material.opacity; pg.add(o); }
      pg.userData = { tipo, x, z, nome, fase: Math.random() * 3 }; gPins.add(pg); pins.push({ g: pg, tipo, x, z, nome, feixe, anel, onda, miolo });
    }
  }
  const assentarPins = () => { for (const p of pins) p.g.position.set(p.x, alturaEm(p.x, p.z), p.z); };
  async function lerLugares() {
    lugaresEm = performance.now();
    const r = await dados.obter('sexta/lugares').catch(() => null); if (!r) return;
    const antes = JSON.stringify([!!(lugares && lugares.voce), (lugares && lugares.marcas || []).length]);
    // a lista do servidor manda; uma marca que acabou de chegar pelo evento (menos de 1 min) fica mesmo se a busca começou antes dela
    const recentes = ((lugares && lugares.marcas) || []).filter((m) => Date.now() / 1000 - (m.quando || 0) < 60 && !(r.marcas || []).some((k) => k.nome === m.nome));
    lugares = { ...r, marcas: [...(r.marcas || []), ...recentes] };
    fazerPins();
    if (antes !== JSON.stringify([!!lugares.voce, lugares.marcas.length])) document.dispatchEvent(new Event('sexta:filtros'));   // novas pílulas (Você, Marcas)
  }
  lerLugares();
  // ---------- Vias principais: menu com as avenidas e rodovias grandes; a escolhida acende inteira ----------
  let vias = null, avisoVias = '', viaAtiva = null, viaLinhas = null;
  async function lerVias() {
    const r = await dados.obter('sexta/vias').catch(() => null); if (!r) return;
    vias = r.vias || []; avisoVias = r.mapa === 'baixando' ? 'baixando os nomes das vias (uma vez só, alguns minutos)…' : '';
    document.dispatchEvent(new Event('sexta:filtros'));
  }
  lerVias();
  function apagarVia() {
    if (viaLinhas) { g.remove(viaLinhas); viaLinhas.geometry.dispose(); viaLinhas.material.dispose(); viaLinhas = null; }
    viaAtiva = null; fazerPins();
  }
  async function acenderVia(nome) {
    apagarVia(); viaAtiva = { nome };
    const r = await dados.obter('sexta/via', { nome }).catch(() => null);
    if (!r || !r.tracos || !viaAtiva || viaAtiva.nome !== nome) return;
    const L = []; let maior = null, maiorL = 0;
    for (const [, l] of r.tracos) { let c = 0;
      for (let i = 1; i < l.length; i++) { const [ax, az] = l[i - 1], [bx, bz] = l[i]; c += Math.hypot(bx - ax, bz - az); L.push(ax, alturaEm(ax, az) + 6, az, bx, alturaEm(bx, bz) + 6, bz); }
      if (c > maiorL) { maiorL = c; maior = l; } }
    const gl = new THREE.BufferGeometry(); gl.setAttribute('position', new THREE.Float32BufferAttribute(L, 3));
    viaLinhas = new THREE.LineSegments(gl, new THREE.LineBasicMaterial({ color: 0x7fd8ff, transparent: true, opacity: .95, blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false }));
    viaLinhas.renderOrder = 8; g.add(viaLinhas);
    const meio = maior ? maior[Math.floor(maior.length / 2)] : null;
    viaAtiva.pin = meio; fazerPins();
    const v = (vias || []).find((x) => x.nome === nome);
    if (v && P.voar) P.voar((v.caixa[0] + v.caixa[2]) / 2, (v.caixa[1] + v.caixa[3]) / 2, Math.max(2500, Math.max(v.caixa[2] - v.caixa[0], v.caixa[3] - v.caixa[1]) * 1.15));
  }
  const aplicarModo = () => { gLent.visible = modo === 'completo' || modo === 'lentidao'; gPontos.visible = modo === 'completo' || modo === 'eventos'; };
  const cam = P.cam, look = v3(0, 0, 0), up = v3(0, 1, 0);
  let t0 = null;
  const self = { g, U, city: true, chao: alturaEm, finished: false, tag: `HOLO · <b>trânsito</b> · são paulo agora · TOMTOM`,
    // filtros em grupos (uma linha de pílulas; cada grupo abre um menu): vista, 3D, relevo, zonas, lugares, trajeto
    get grupos() {
      const V = [['completo', 'Completo'], ['limpo', 'Limpo'], ['lentidao', 'Só lentidão'], ['eventos', 'Interdições e eventos']];
      const L = [...(lugares && lugares.voce ? [['p:voce', 'Você', mostrarPin.voce]] : []), ...(lugares && lugares.casa ? [['p:casa', 'Casa', mostrarPin.casa]] : []),
        ...(lugares && lugares.trabalho ? [['p:trabalho', 'Trabalho', mostrarPin.trabalho]] : []),
        ...((lugares && lugares.marcas) || []).map((m) => ['m:' + m.nome, m.nome, !marcasOff.has(m.nome.toLowerCase()), 'x:' + m.nome])];   // 4º: o id de remover
      return [
        { id: 'vista', rotulo: 'Vista', um: true, itens: V.map(([k, n]) => [k, n, modo === k]) },
        { id: 'cidade3d', rotulo: 'Cidade 3D', on: cidade3d }, { id: 'relevo', rotulo: 'Relevo', on: comRelevo },
        { id: 'zonas', rotulo: 'Zonas', um: true, itens: Object.entries(NOMES_ZONA).map(([k, n]) => ['z:' + k, n, zona === k]) },
        ...(L.length ? [{ id: 'lugares', rotulo: 'Lugares', itens: L }] : []),
        ...(vias && vias.length ? [{ id: 'vias', rotulo: 'Vias', um: true, itens: vias.map((v) => ['v:' + v.nome, `${v.nome} · ${String(v.km).replace('.', ',')} km`, !!(viaAtiva && viaAtiva.nome === v.nome)]) }] : []),
        { id: 'trajeto', rotulo: 'Trajeto', itens: [['r:casa>trabalho', 'Casa → trabalho', false], ['r:trabalho>casa', 'Trabalho → casa', false]] },
      ];
    },
    marcar(m) {   // ela marcou um lugar: pin e câmera lá (de perto, os ladrilhos sobem os prédios)
      lugares ||= { marcas: [] };
      lugares.marcas = [...(lugares.marcas || []).filter((k) => k.nome.toLowerCase() !== m.nome.toLowerCase()), m];
      marcasOff.delete(m.nome.toLowerCase()); zona = null; destacarZona(null); fazerPins();
      voarPara = m;   // no próximo quadro (logo depois de criada, a câmera ainda é a da cena anterior)
      document.dispatchEvent(new Event('sexta:filtros'));
    },
    zonaAtual: () => zona,
    camada(id) {
      if (['completo', 'limpo', 'lentidao', 'eventos'].includes(id)) { modo = id; aplicarModo(); }
      else if (id.startsWith('v:')) { const n = id.slice(2); if (viaAtiva && viaAtiva.nome === n) apagarVia(); else acenderVia(n); }
      else if (id === 'vias-atualizar') { lerVias(); }
      else if (id.startsWith('m:')) { const n = id.slice(2), k = n.toLowerCase();   // liga/desliga uma marca; ligar leva a câmera lá
        if (marcasOff.has(k)) { marcasOff.delete(k); const p = pins.find((q) => q.tipo === 'marca' && q.nome === n); if (p && P.voar) P.voar(p.x, p.z, 2400); } else marcasOff.add(k); }
      else if (id.startsWith('x:')) { const n = id.slice(2);   // remove: sai do mapa e do histórico (no servidor)
        lugares.marcas = (lugares.marcas || []).filter((m) => m.nome !== n); marcasOff.delete(n.toLowerCase()); fazerPins();
        dados.enviar('sexta/marcas', { remover: n }).catch(() => {}); }
      else if (id === 'marca-removida') { lerLugares(); }
      else if (id.startsWith('p:')) { const k = id.slice(2); mostrarPin[k] = !mostrarPin[k];
        const p = pins.find((q) => (k === 'marcas' ? q.tipo === 'marca' : q.tipo === k)); if (mostrarPin[k] && p && P.voar) P.voar(p.x, p.z, 2400); }   // ligar leva a câmera até lá
      else if (id === 'relevo') { comRelevo = !comRelevo; if (comRelevo) ligarRelevo(); else assentar(); }
      else if (id === 'cidade3d') { cidade3d = !cidade3d; if (cidade3d) ligarMassa(); else { desligarMassa(); refazerLads(); } }
      else if (id.startsWith('z:')) { const n = id.slice(2);
        if (zona === n) { zona = null; destacarZona(null); return; }
        const [la, lo, larg] = ZONA_XY[n], [x, z] = xyDe(la, lo); zona = n; if (P.voar) P.voar(x, z, larg); destacarZona(n); }   // as zonas levam a câmera até lá
      else if (id.startsWith('zona-atualizar:')) { if (zona === id.slice(15)) ligarZona(zona, false); }
      else if (id === '3d-atualizar') { for (const L of lads.values()) if (L.estado === 'baixando') L.estado = 'novo'; }   // chegaram ladrilhos novos
      else if (id === 'massa-atualizar') { if (cidade3d && !massaMesh) ligarMassa(); }
    },
    frame: (t, dt, h) => {
    if (t0 === null) t0 = t; const tc = t - t0, vis = h.vis;
    // de cima (a cidade inteira no quadro) -> inclina na diagonal e gira devagar
    const fovK = 2 * Math.tan(THREE.MathUtils.degToRad(cam.fov / 2)), dTopo = side / fovK / Math.min(1, cam.aspect) * 1.02;
    const tilt = ease((tc - 1.8) / 3.2), az = .2 + Math.max(0, tc - 5) * .02, el = Math.PI / 2 - tilt * .75;
    const d = dTopo * (1 - .18 * tilt);
    cam.position.set(cx + Math.sin(az) * Math.cos(el) * d, Math.sin(el) * d, cz + Math.cos(az) * Math.cos(el) * d);
    up.set(-Math.sin(az), 0, -Math.cos(az)).lerp(v3(0, 1, 0), ease(tilt * 1.4)).normalize(); cam.up.copy(up); look.set(cx, 0, cz); cam.lookAt(look);
    for (const [m, op] of mats) m.opacity = vis * op;
    const larg = Math.max(2, vista().d * .0042 * (P.celular ? 1.4 : 1));
    for (const m of fitas) { m.uniforms.uOpacity.value = vis * ease((tc - .8) / 1.2); m.uniforms.uWidth.value = larg; }
    PU.uOpacity.value = vis * ease((tc - 1.2) / 1.2); PU.uSize.value = P.celular ? 9 : 12;
    for (const L of lads.values()) if (L.g) { const k = ease((t - L.g.userData.t0) / .8); for (const o of L.g.children) o.material.opacity = o.material.userData.op * k * vis; }
    if (fila.length && montarPedaco(fila[0])) fila.shift();   // um pedaço de ladrilho por quadro (sem travar a tela)
    if (maquete) maquete.scale.y = .02 + .98 * ease((t - maquete.userData.t0) / 1.8);
    if (t - revisao > .4) { revisao = t; revisar(); }
    self.intro = tc < 7.8;   // a câmera ainda está descendo e inclinando: voos esperam
    if (voarPara && P.voar && !self.intro) { P.voar(voarPara.x, voarPara.z, 1600); voarPara = null; }
    if (performance.now() - lugaresEm > 60000) lerLugares();   // a posição do celular muda
    { const V = vista(), r = Math.max(14, V.d * .011);
      for (const p of pins) { const on = p.tipo === 'via' ? true : p.tipo === 'marca' ? !marcasOff.has(p.nome.toLowerCase()) : mostrarPin[p.tipo]; p.g.visible = on; if (!on) continue;
        const f = ((t + p.g.userData.fase) % 1.8) / 1.8;
        p.feixe.scale.set(r * .08, r * 7, r * .08); p.anel.scale.setScalar(r); p.miolo.scale.setScalar(r); p.onda.scale.setScalar(r * (1 + f * 2.2));
        for (const o of [p.feixe, p.anel, p.miolo]) o.material.opacity = o.material.userData.op * vis;
        p.onda.material.opacity = .6 * (1 - f) * vis; } }
    if (massaMesh) massaMesh.scale.y = .02 + .98 * ease((t - massaMesh.userData.t0) / 2);
    if (tc > 14) self.finished = true;
  }, labels: (h) => {
    const c2 = P.fx, S = P.S, mono = getComputedStyle(document.documentElement).getPropertyValue('--mono'), usados = [];
    const pr = (x, z, y = 12) => { const v = v3(x, alturaEm(x, z) + y, z).project(cam); return v.z < 1 && Math.abs(v.x) < .96 && Math.abs(v.y) < .96 ? [S.x + (v.x + 1) / 2 * S.w, S.y + (1 - v.y) / 2 * S.h] : null; };
    const livre = (q) => usados.every(([u, w]) => Math.abs(u - q[0]) > 150 || Math.abs(w - q[1]) > 24);
    c2.save(); c2.textBaseline = 'middle'; c2.globalAlpha = h.vis * .5; c2.font = `500 9px ${mono}`; c2.fillStyle = '#c9ced8';
    for (const [nm, x, z] of (T.bairros || []).slice(0, 40)) { const q = pr(x, z); if (q && livre(q)) { usados.push(q); c2.fillText(nm.toUpperCase(), q[0], q[1]); } }
    c2.globalAlpha = h.vis * ease(((performance.now() / 1000) - t0 - 2.5) / 1);
    for (const o of gLent.visible ? piores : []) {   // as piores lentidões: nome da via e o atraso (só com a camada de lentidão)
      const p = o.linha[Math.floor(o.linha.length / 2)], q = pr(p[0], p[1]); if (!q || !livre(q)) continue; usados.push(q);
      c2.fillStyle = GRAV[Math.min(4, o.gravidade)]; c2.fillRect(q[0] - 2, q[1] - 2, 4, 4);
      c2.font = `700 11px ${mono}`; c2.fillStyle = '#ffffff'; c2.fillText((o.de || o.para || 'via').toUpperCase().slice(0, 34), q[0] + 8, q[1] - 6);
      c2.font = `500 10px ${mono}`; c2.fillStyle = '#ffc27a'; c2.fillText(`+${o.atraso_min} MIN · ${o.km.toString().replace('.', ',')} KM`, q[0] + 8, q[1] + 7);
    }
    const alto = Math.max(14, vista().d * .011) * 7, caixas = [];
    for (const p of pins) { if (!p.g.visible) continue; const q = pr(p.x, p.z, alto); if (!q) continue;
      let sobe = 0; while (caixas.some(([u, w]) => Math.abs(u - q[0]) < 120 && Math.abs(w - q[1]) < 20)) { q[1] -= 20; sobe++; }   // pins juntos: as etiquetas empilham
      if (sobe > 2) continue;   // mais que três no mesmo lugar: só os pins (a coluna se soltava do mapa)
      caixas.push([q[0], q[1]]);
      let txt = (p.nome || '').toUpperCase().slice(0, 30);
      if (p.tipo === 'voce' && lugares.voce && lugares.voce.quando) { const min = Math.round((Date.now() / 1000 - lugares.voce.quando) / 60); txt += min < 2 ? ' · AGORA' : min < 60 ? ` · HÁ ${min} MIN` : ` · HÁ ${Math.round(min / 60)} H`; }
      c2.globalAlpha = h.vis; c2.font = `700 11px ${mono}`; const w = c2.measureText(txt).width;
      c2.fillStyle = 'rgba(8,9,13,.78)'; c2.fillRect(q[0] - w / 2 - 7, q[1] - 22, w + 14, 18);
      c2.fillStyle = PIN[p.tipo][1]; c2.fillRect(q[0] - w / 2 - 7, q[1] - 22, 2, 18); c2.fillText(txt, q[0] - w / 2, q[1] - 13); }
    c2.globalAlpha = h.vis * .85; c2.font = `500 10px ${mono}`; c2.fillStyle = '#c9ced8';
    const r = T.resumo || {}, partes = ['lentidão', 'via interditada', 'acidente', 'obras', 'alagamento'].filter((k) => r[k]).map((k) => `${r[k]} ${k.toUpperCase()}`);
    c2.fillText(`SÃO PAULO · ${partes.join(' · ') || 'SEM OCORRÊNCIAS'} · ${T.medido}${T.mapa === 'baixando' ? ' · BAIXANDO O MAPA DA CIDADE…' : ''}${aviso3d ? ' · ' + aviso3d.toUpperCase() : ''}${avisoZona ? ' · ' + avisoZona.toUpperCase() : ''}${avisoMassa ? ' · ' + avisoMassa.toUpperCase() : ''}${avisoVias ? ' · ' + avisoVias.toUpperCase() : ''}`, S.x + 12, S.y + S.h - 14);
    c2.restore();
  } };
  return self;
}
