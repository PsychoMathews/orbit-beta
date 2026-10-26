// Música: o toca-discos (Pioneer PLX-1000, Mateusz Kołakowski, CC BY) em holograma, com o vinil.glb no prato e a capa
// do álbum que está tocando como textura do rótulo. Começa de perto no prato e na agulha e afasta até o aparelho inteiro;
// o disco desce, o braço leva a agulha, o prato gira a 33⅓ rpm (parado se a música está pausada), as luzes pulsam com a
// voz, e o nome da música e o artista ficam escritos em luz acima. Dados: { titulo, artista, album, capa (URL/data:), tocando }.
import { THREE, P, TAU, ENERGY, ease, v3, holoUniforms, textMesh, pedestal, enquadrar, distanciaPara } from '../holo.js';
import { modelo, vestir } from '../modelos.js';

const RPM = 33.333 / 60 * TAU;   // rad/s

function texturaCapa(url) {
  return new Promise((ok) => {
    if (!url) return ok(null);
    new THREE.TextureLoader().load(url, (t) => { t.colorSpace = THREE.SRGBColorSpace; ok(t); }, undefined, () => ok(null));
  });
}

export async function criar(M) {
  const U = holoUniforms(0, 1.2), g = new THREE.Group();
  const [tt, vi, capa] = await Promise.all([modelo('toca_discos'), modelo('vinil', { centrar: false }), texturaCapa(M.capa)]);
  const { raiz, nos } = tt, { prato, braco, luzes } = nos;
  g.add(raiz);
  // cores por peça: corpo âmbar, prato mais claro, braço quase branco, luzes no laranja quente
  vestir(raiz, U, ENERGY[2], { arestasA: .32, poeiraPasso: 9, pular: (o) => o === prato || o === braco || o === luzes });
  vestir(prato, U, ENERGY[3], { arestasA: .4, poeiraPasso: 5 });
  vestir(braco, U, ENERGY[4], { arestasA: .6, poeiraPasso: 4 });
  const matLuz = vestir(luzes, U, ENERGY[0], { arestasA: .9, corAresta: ENERGY[0] });
  for (const m of matLuz) m.uniforms.uOpacity = { value: 0 };   // as luzes têm opacidade própria (pulsam com a voz)

  // vinil: a mesma escala do toca-discos (metros), sentado no topo do prato, no eixo do prato
  const vinil = vi.raiz, { disco, rotulo } = vi.nos;
  const caixaPrato = new THREE.Box3();
  prato.updateWorldMatrix(true, true);
  prato.traverse((o) => { if (o.isMesh) { o.geometry.computeBoundingBox(); caixaPrato.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld)); } });
  const topoPrato = prato.worldToLocal(v3(0, caixaPrato.max.y, 0)).y;
  vinil.scale.setScalar(1 / tt.escala);   // o vinil vai dentro do prato, que já está na escala do toca-discos
  const vinilG = new THREE.Group(); vinilG.add(vinil); prato.add(vinilG);
  const kV = tt.escala;   // metros -> cena
  disco.material = new THREE.MeshBasicMaterial({ color: 0x050507, transparent: true, opacity: 0, depthWrite: false }); disco.renderOrder = 1;
  const rV = .151, rR = .05, eV = .002, VL = [];   // sulcos em luz (anéis), com faixas lisas entre as músicas
  for (let k = 0; k < 46; k++) { const r = rR * 1.08 + (rV * .97 - rR * 1.08) * k / 45; if ([9, 18, 27, 36].includes(k)) continue;
    for (let i = 0; i < 120; i++) { const a0 = i / 120 * TAU, a1 = (i + 1) / 120 * TAU; VL.push(Math.cos(a0) * r, eV + .0002, Math.sin(a0) * r, Math.cos(a1) * r, eV + .0002, Math.sin(a1) * r); } }
  const grooveM = new THREE.LineBasicMaterial({ color: 0xff9a2e, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false });
  const sulcos = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(VL, 3)), grooveM); sulcos.renderOrder = 2;
  const borda = new THREE.Mesh(new THREE.TorusGeometry(rV, .0012, 6, 120).rotateX(Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0xffb24d, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }));
  borda.position.y = eV / 2;
  const anel = new THREE.Mesh(new THREE.TorusGeometry(rR * 1.04, .001, 6, 96).rotateX(Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0xffc27a, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }));
  anel.position.y = eV + .0006;
  disco.parent.add(sulcos, borda, anel);   // no nó do vinil (metros), não na raiz (que está na escala da cena)
  // rótulo: material Rotulo_capa com UV plana; a capa entra como textura (clareada: no meio do brilho do holograma)
  const rotM = new THREE.MeshBasicMaterial({ map: capa, color: capa ? new THREE.Color(1.9, 1.9, 1.9) : new THREE.Color(ENERGY[1]), transparent: true, opacity: 0, depthWrite: false });
  rotulo.material = rotM; rotulo.renderOrder = 3;
  vinilG.position.y = topoPrato + .0003;

  // nome da música e artista em luz, acima do aparelho
  const txt = new THREE.Group(); g.add(txt);
  let nome, art;
  const escrever = (m) => {
    for (const o of [nome, art]) if (o) { o.geometry.dispose(); o.material.uniforms.map.value.dispose(); o.material.dispose(); txt.remove(o); }
    nome = textMesh(U, (m.titulo || 'Nada tocando').toUpperCase(), 0, 0, .2, 0, { color: '#ffffff', glow: '#ff7a12', weight: 800, maxW: 2.6 });
    art = textMesh(U, (m.artista || '').toUpperCase() || ' ', 0, 0, .11, 0, { color: '#ffc27a', glow: '#ff5a00', weight: 700, maxW: 2.0 });
    nome.position.set(-nome.width / 2, .2, 0); art.position.set(-art.width / 2, -.06, 0); txt.add(nome, art);
  };
  escrever(M);
  g.add(pedestal(U, 1.55));

  const caixa = new THREE.Box3().setFromObject(raiz), alturaT = caixa.max.y;
  const quadroLonge = caixa.clone().expandByPoint(v3(0, alturaT + 1.0, 0)).expandByPoint(v3(1.4, 0, 1.4)).expandByPoint(v3(-1.4, 0, -1.4));
  let t0 = null, ang = 0, tocando = M.tocando !== false, tEscrita = 6.0;
  const self = { g, U, finished: false, credito: tt.credito, tag: 'HOLO · <b>áudio</b> · ' + (M.album || 'tocando agora'), frame: (t, dt, hh) => {
    if (t0 === null) t0 = t; const tc = t - t0;
    // câmera: de perto no prato e na agulha -> afasta até o aparelho inteiro, girando devagar
    const pull = ease((tc - 3.2) / 3.0), orb = .55 + Math.sin(t * .18) * .25;
    const pb = braco.getWorldPosition(v3(0, 0, 0)), pp = prato.getWorldPosition(v3(0, 0, 0));
    const perto = v3(pb.x + .9, alturaT + .35, pb.z + 1.25), alvoP = v3(pp.x + .35, alturaT * .8, pp.z);
    const dL = distanciaPara(quadroLonge, 1.02), dirL = v3(Math.sin(orb), .55, Math.cos(orb)).normalize();
    const alvoL = quadroLonge.getCenter(v3(0, 0, 0)), longe = alvoL.clone().addScaledVector(dirL, dL);
    P.cam.position.lerpVectors(perto, longe, pull); P.cam.up.set(0, 1, 0); P.cam.lookAt(alvoP.lerp(alvoL, pull));
    const desce = ease((tc - .6) / 1.3); vinilG.position.y = topoPrato + .0003 + (1 - desce) * .9 / kV; vinilG.rotation.x = (1 - desce) * .25;
    braco.rotation.y = -.4 * ease((tc - 2.0) / 1.6);
    const giro = ease((tc - 2.6) / 1.4) * (tocando ? 1 : 0); self.vel = (self.vel || 0) + (giro * RPM - (self.vel || 0)) * Math.min(1, dt * 2);
    ang -= self.vel * dt; prato.rotation.y = ang;   // 33⅓ rpm, sentido horário visto de cima
    const pulso = .45 + .55 * Math.min(1, Math.max(0, (P.energy - .75) * 1.6));
    for (const m of matLuz) m.uniforms.uOpacity.value = hh.vis * (.6 + pulso);
    const fv = hh.vis * ease((tc - .4) / .8); disco.material.opacity = .85 * fv; grooveM.opacity = .28 * fv; borda.material.opacity = .8 * fv; rotM.opacity = fv; anel.material.opacity = .9 * fv;
    txt.position.y = alturaT + .95 + Math.sin(t * 1.1) * .02; txt.lookAt(P.cam.position.x, txt.position.y, P.cam.position.z);
    nome.write.value = ease((tc - tEscrita) / 1.2); art.write.value = ease((tc - tEscrita - .8) / 1.0);
    if (!hh.out) U.uReveal.value = Math.min(1, ease(tc / 2.2));
    if (tc > 11) self.finished = true;
  }, async atualizar(m) {
    // trocou de música com a cena aberta: capa e nome novos, sem refazer o aparelho
    tocando = m.tocando !== false;
    if (m.titulo === M.titulo && m.artista === M.artista) return;
    M = m; escrever(m); tEscrita = (performance.now() / 1000 - t0) + .2;
    const nova = await texturaCapa(m.capa);
    if (rotM.map) rotM.map.dispose();
    rotM.map = nova; rotM.color.set(nova ? new THREE.Color(1.9, 1.9, 1.9) : new THREE.Color(ENERGY[1])); rotM.needsUpdate = true;
    self.tag = 'HOLO · <b>áudio</b> · ' + (m.album || 'tocando agora');
  } };
  return self;
}
