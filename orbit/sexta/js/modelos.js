// Modelos 3D: um carregador único (GLTFLoader + Draco local) e um registro que diz, para cada modelo, a escala, o eixo,
// os pivôs e os nós que se mexem. Cada modelo é baixado e decodificado uma vez; as cenas recebem uma cópia que
// reaproveita a geometria (marcada como cache, para o descarte da cena não apagá-la).
// Modelos em modelos/pc (completos) e modelos/cel (leves), gerados dos originais em Documentos/Modelos 3D (CREDITOS.txt).
import { THREE, P, superficie, mat } from './holo.js';
import { GLTFLoader } from '../vendor/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from '../vendor/addons/loaders/DRACOLoader.js';

// escala: metros do modelo -> unidades da cena (número fixo, para peças que andam juntas, como o vinil no prato),
//         ou { altura | largura: alvo }. eixo: rotação (x, y, z) que deixa o modelo em pé, de frente para +z.
// nos: nome no código -> nome do nó no .glb (falta de um deles é erro: o modelo veio diferente do combinado).
export const REGISTRO = {
  toca_discos: { arquivo: 'toca_discos.glb', escala: 5, nos: { prato: 'Prato', braco: 'Braco', luzes: 'Luzes_azuis' },
    credito: 'Toca-discos: Mateusz Kołakowski (CC BY)' },
  vinil: { arquivo: 'vinil.glb', escala: 5, nos: { disco: 'Vinil_disco', rotulo: 'Rotulo' } },   // mesma escala do toca-discos: LP de 12"
  // deitado no .glb (mostrador para +y, 12 h para -z, coroa em +x): em pé, de frente, gira +90° em x
  relogio: { arquivo: 'relogio.glb', escala: { altura: 2.3 }, eixo: [Math.PI / 2, 0, 0],
    nos: { hora: 'Pivo_Ponteiro_hora', minuto: 'Pivo_Ponteiro_minuto', segundo: 'Pivo_Ponteiro_segundo', data: 'Pivo_Disco_data',
           coroa: 'Pivo_Coroa', mostrador: 'Mostrador', vidro: 'Vidro', caixa: 'Caixa_e_pulseira', logo: 'Logo', fundo: 'Fundo_gravado' },
    credito: 'Relógio: BlackCube (CC BY)' },
  anatomia: { arquivo: 'anatomia.glb', escala: { altura: 2.3 }, nos: { corpo: 'Corpo_base' },
    credito: 'Anatomia: Ruslan Gadzhiev (CC BY)' },
  // nuvem de pontos (POINTS), 17 cm, um nó por região; sem material: a cena pinta
  cerebro: { arquivo: 'cerebro.glb', escala: 13, nos: { frontal: 'Lobo_frontal', cerebelo: 'Cerebelo' }, credito: 'Cérebro: Terrie Simmons-Ehrhardt (CC BY)' },
  // 25 cm, nariz para +z; COLOR_0 = máscara de brilho (R olhos, G lábios, B sobrancelhas)
  rosto: { arquivo: 'rosto.glb', escala: 8, nos: { rosto: 'Rosto' } },
};

const BASE = new URL('../', import.meta.url);
let loader = null;
const cache = new Map();   // nome -> Promise<gltf.scene>

function carregador() {
  if (loader) return loader;
  const draco = new DRACOLoader().setDecoderPath(new URL('vendor/draco/', BASE).href).setDecoderConfig({ type: 'wasm' });
  draco.preload();
  loader = new GLTFLoader().setDRACOLoader(draco);
  return loader;
}

function baixar(nome) {
  if (!cache.has(nome)) {
    const reg = REGISTRO[nome], pasta = P.celular ? 'cel' : 'pc';
    const p = carregador().loadAsync(new URL(`modelos/${pasta}/${reg.arquivo}`, BASE).href).then((gltf) => {
      gltf.scene.traverse((o) => {
        if (o.geometry) { o.geometry.userData.cache = true; if (o.isMesh && !o.geometry.attributes.normal) o.geometry.computeVertexNormals(); }
      });
      return gltf.scene;
    });
    p.catch(() => cache.delete(nome));   // falhou: a próxima tentativa baixa de novo
    cache.set(nome, p);
  }
  return cache.get(nome);
}

// Baixa antes de precisar (o app chama ao abrir), para a cena entrar sem espera.
export function preCarregar(nomes = Object.keys(REGISTRO)) { for (const n of nomes) baixar(n).catch((e) => console.warn('modelo', n, e)); }

// Uma cópia pronta para a cena: { raiz (já em pé, na escala e com a base em y = 0, centrada em x/z), nos, caixa }.
// naBase: false mantém a origem do modelo (o rosto gira em volta da origem dele).
export async function modelo(nome, { centrar = true, naBase = true } = {}) {
  const reg = REGISTRO[nome];
  if (!reg) throw new Error(`modelo desconhecido: ${nome}`);
  const original = await baixar(nome), copia = original.clone(true);
  const eixo = new THREE.Group(); eixo.rotation.set(...(reg.eixo || [0, 0, 0])); eixo.add(copia);
  const raiz = new THREE.Group(); raiz.add(eixo);
  let caixa = new THREE.Box3().setFromObject(raiz);
  const tam = caixa.getSize(new THREE.Vector3());
  const k = typeof reg.escala === 'number' ? reg.escala : reg.escala.altura ? reg.escala.altura / tam.y : reg.escala.largura / Math.max(tam.x, tam.z);
  eixo.scale.setScalar(k);
  caixa = new THREE.Box3().setFromObject(raiz);
  const c = caixa.getCenter(new THREE.Vector3());
  eixo.position.set(centrar ? -c.x : 0, naBase ? -caixa.min.y : 0, centrar ? -c.z : 0);   // base em y = 0
  raiz.updateMatrixWorld(true);
  const nos = {};
  for (const [k2, n] of Object.entries(reg.nos || {})) {
    nos[k2] = copia.getObjectByName(n);
    if (!nos[k2]) throw new Error(`o modelo ${reg.arquivo} não tem o nó ${n}`);
  }
  return { raiz, nos, escala: k, caixa: new THREE.Box3().setFromObject(raiz), credito: reg.credito || '' };
}

// Veste um pedaço do modelo de holograma: superfície em fresnel, arestas em luz e poeira de pontos (altura no mundo,
// para tudo subir junto a partir da base). pular(o) = true deixa o nó (e o que está embaixo dele) para outra cor.
export function vestir(obj, U, cor, { arestasA = .4, corAresta = '#ffd08a', poeiraPasso = 0, corPoeira = '#fff1de', pular = null } = {}) {
  const mats = [];
  const visitar = (o) => {
    if (o !== obj && pular && pular(o)) return;
    if (o.isMesh && !o.userData.holo) {
      o.userData.holo = true;
      o.material = superficie(U, cor); mats.push(o.material);
      if (arestasA) { const l = new THREE.LineSegments(arestas(o.geometry), mat(U, corAresta, arestasA, false, 1, true)); l.userData.holo = true; o.add(l); }
      if (poeiraPasso) { const p = new THREE.Points(poeira(o.geometry, P.celular ? poeiraPasso * 2 : poeiraPasso), mat(U, corPoeira, .35, true, .006, true)); p.userData.holo = true; o.add(p); }
    }
    for (const c of [...o.children]) visitar(c);
  };
  visitar(obj);
  return mats;
}

// Arestas por geometria, calculadas uma vez (são caras em modelos grandes) e guardadas como cache.
const arestasCache = new WeakMap();
export function arestas(geometria, angulo = 30) {
  let e = arestasCache.get(geometria);
  if (!e) { e = new THREE.EdgesGeometry(geometria, angulo); e.userData.cache = true; arestasCache.set(geometria, e); }
  return e;
}
// Poeira de luz: um vértice a cada `passo` (também em cache).
const poeiraCache = new WeakMap();
export function poeira(geometria, passo) {
  const chave = geometria; let m = poeiraCache.get(chave);
  if (!m) m = new Map(), poeiraCache.set(chave, m);
  if (!m.has(passo)) {
    const pa = geometria.attributes.position, d = [];
    for (let i = 0; i < pa.count; i += passo) d.push(pa.getX(i), pa.getY(i), pa.getZ(i));
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(d, 3)); g.userData.cache = true; m.set(passo, g);
  }
  return m.get(passo);
}
