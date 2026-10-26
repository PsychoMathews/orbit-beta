// Notícias: cards de vidro em holograma (no estilo da agenda) com a foto da manchete, o título, um resumo, a fonte e
// a hora. Entram um a um vindo do fundo, girando até ficarem de frente; clicar num card abre a matéria.
// Dados (/orbit/sexta/noticias): { tema, itens:[{titulo, resumo, fonte, quando, link, imagem (data:)}] }.
import { THREE, P, ENERGY, ease, back, v3, holoUniforms, segs, pedestal, enquadrar, FONTE } from '../holo.js';

const VERT = `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
const FRAG = `uniform sampler2D map; uniform float uWrite, uOpacity, uFade; varying vec2 vUv;
  void main() { if (vUv.x > uWrite) discard; vec4 c = texture2D(map, vUv); float pen = smoothstep(0.04, 0.0, uWrite - vUv.x) * step(uWrite, 0.999);
    gl_FragColor = vec4(c.rgb + vec3(1.0, 0.55, 0.15) * pen, c.a * uOpacity * uFade); }`;

function carregarImagem(src) {
  return new Promise((ok) => { if (!src) return ok(null); const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });
}
// Quebra o texto em até `max` linhas que cabem em `larg` px (a última termina em "…" se sobrar).
function linhas(g, texto, larg, max) {
  const out = []; let atual = '';
  for (const p of texto.split(/\s+/)) {
    const teste = atual ? atual + ' ' + p : p;
    if (g.measureText(teste).width <= larg) { atual = teste; continue; }
    if (atual) out.push(atual); atual = p;
    if (out.length === max) break;
  }
  if (out.length < max && atual) out.push(atual);
  if (out.length === max && out.join(' ').length < texto.length) { let u = out[max - 1]; while (u && g.measureText(u + '…').width > larg) u = u.slice(0, -1); out[max - 1] = u.replace(/[\s,.;:]+$/, '') + '…'; }
  return out;
}
// O card inteiro desenhado num canvas (imagem à esquerda, texto à direita): uma textura nítida por card.
function desenharCard(n, img) {
  const W = 1024, H = 330, c = document.createElement('canvas'), g = c.getContext('2d'); c.width = W; c.height = H;
  g.fillStyle = 'rgba(18,12,7,0.92)'; g.fillRect(0, 0, W, H);
  const iw = 440, ih = H - 40;
  if (img) { const k = Math.max(iw / img.width, ih / img.height), sw = iw / k, sh = ih / k;
    g.save(); g.beginPath(); g.roundRect(20, 20, iw, ih, 14); g.clip(); g.drawImage(img, (img.width - sw) / 2, (img.height - sh) / 2, sw, sh, 20, 20, iw, ih); g.restore(); }
  else { g.fillStyle = 'rgba(255,122,18,0.18)'; g.beginPath(); g.roundRect(20, 20, iw, ih, 14); g.fill(); }
  const x = 20 + iw + 28, larg = W - x - 26, f = FONTE();
  g.fillStyle = '#ffb24d'; g.font = `600 22px ${f}`; g.fillText((n.porque ? `★ ${n.porque.toUpperCase()}  ·  ` : '') + `${(n.fonte || '').toUpperCase()}${n.quando ? '  ·  ' + n.quando : ''}`.slice(0, n.porque ? 70 : 48), x, 52);   // "Para você": o motivo vem na frente
  g.fillStyle = '#ffffff'; g.font = `700 34px ${f}`;
  const tl = linhas(g, n.titulo || '', larg, 3); tl.forEach((l, i) => g.fillText(l, x, 100 + i * 40));
  g.fillStyle = '#e6e8ec'; g.font = `400 23px ${f}`;   // a matéria em regular, quase branca
  linhas(g, n.resumo || '', larg, 3).forEach((l, i) => g.fillText(l, x, 108 + tl.length * 40 + i * 30));
  g.fillStyle = '#ff7a12'; g.fillRect(0, 0, 6, H);   // faixa laranja, como nos cartões da agenda
  const t = new THREE.CanvasTexture(c); t.anisotropy = 8; return t;   // sem conversão de cor, como os textos da agenda
}

export async function criar(N) {
  const U = holoUniforms(-.2, 3.4), g = new THREE.Group(), itens = (N.itens || []).slice(0, P.celular ? 4 : 6);
  if (!itens.length) throw new Error(N.erro || 'nenhuma notícia encontrada');
  const imgs = await Promise.all(itens.map((n) => carregarImagem(n.imagem)));
  const cols = P.celular || innerWidth < 900 ? 1 : 2, W2 = 2.1, H2 = W2 * 330 / 1024, gx = W2 + .16, gy = H2 + .14;
  const linhasN = Math.ceil(itens.length / cols), topo = .45 + linhasN * gy;
  const cards = itens.map((n, k) => {
    const c = new THREE.Group(), col = k % cols, lin = Math.floor(k / cols);
    const uni = { map: { value: desenharCard(n, imgs[k]) }, uWrite: { value: 0 }, uOpacity: U.uOpacity, uFade: { value: 1 } };
    const face = new THREE.Mesh(new THREE.PlaneGeometry(W2, H2), new THREE.ShaderMaterial({ vertexShader: VERT, fragmentShader: FRAG, uniforms: uni, transparent: true, depthWrite: false, side: THREE.DoubleSide }));
    const r = .05, L = [-W2 / 2 + r, -H2 / 2, 0, W2 / 2, -H2 / 2, 0, W2 / 2, -H2 / 2, 0, W2 / 2, H2 / 2 - r, 0, W2 / 2, H2 / 2 - r, 0, W2 / 2 - r, H2 / 2, 0,
      W2 / 2 - r, H2 / 2, 0, -W2 / 2, H2 / 2, 0, -W2 / 2, H2 / 2, 0, -W2 / 2, -H2 / 2 + r, 0, -W2 / 2, -H2 / 2 + r, 0, -W2 / 2 + r, -H2 / 2, 0];
    const borda = segs({ ...U, uYmin: { value: -10 }, uYmax: { value: 10 }, uReveal: { value: 1 } }, L, ENERGY[1], .9);
    face.userData.k = k; c.add(face, borda); g.add(c); borda.material.uniforms.uOpacity = { value: 0 };
    const alvo = v3((col - (cols - 1) / 2) * gx, topo - lin * gy - gy / 2, 0);
    return { c, face, uni, alvo, k, borda, n };
  });
  g.add(pedestal(U, 1.3));
  const quadro = new THREE.Box3(v3(-cols * gx / 2 - .05, .1, -.3), v3(cols * gx / 2 + .05, topo + .15, .3));
  let t0 = null, foco = null;   // foco: o card aberto para leitura (os outros somem)
  const ray = new THREE.Raycaster();
  const self = { g, U, finished: false, tag: `HOLO · <b>notícias</b> · ${N.tema || 'principais de hoje'}`, frame: (t, dt, hh) => {
    if (t0 === null) t0 = t; const tc = t - t0, a = Math.sin(t * .18) * .12;
    enquadrar(quadro, v3(Math.sin(a), .1, Math.cos(a)), { margem: 1.02 });
    for (const o of cards) {   // cada card vem do fundo, girando, e para de frente; depois o conteúdo é "escrito"
      const t1 = .5 + o.k * .45, k = back((tc - t1) / 1.1);
      o.c.visible = tc > t1 && o.uni.uFade.value > .01;
      const aberto = foco === o.k, apagar = foco !== null && !aberto;
      o.uni.uFade.value += ((apagar ? 0 : 1) - o.uni.uFade.value) * .12;
      o.borda.material.uniforms.uOpacity.value = hh.vis * o.uni.uFade.value;
      if (aberto) {   // o card escolhido vai para a esquerda do palco, maior, de frente (o leitor abre à direita)
        const lado = innerWidth >= 900 ? -.62 : 0, alvo = v3(quadro.min.x + (quadro.max.x - quadro.min.x) * (.5 + lado * .5), (quadro.min.y + quadro.max.y) / 2 + (innerWidth >= 900 ? 0 : (quadro.max.y - quadro.min.y) * .3), .6);
        o.c.position.lerp(alvo, .12); o.c.rotation.y += (0 - o.c.rotation.y) * .12; o.c.rotation.x += (0 - o.c.rotation.x) * .12;
        const s = o.c.scale.x + ((innerWidth >= 900 ? 1.15 : 1.25) - o.c.scale.x) * .12; o.c.scale.setScalar(s);
      } else {
        const alvo = v3(o.alvo.x * (.4 + .6 * k), o.alvo.y + (1 - k) * -.6, -(1 - k) * 4 + Math.sin(t * 1.2 + o.k) * .02);
        if (o.c.scale.x > 1.001) { o.c.position.lerp(alvo, .12); o.c.scale.setScalar(1 + (o.c.scale.x - 1) * .88); } else o.c.position.copy(alvo);
        o.c.rotation.set(-.06 * (1 - k), (1 - k) * (o.alvo.x >= 0 ? -1.2 : 1.2) + a * .5, 0);
      }
      o.uni.uWrite.value = ease((tc - t1 - .5) / .9);
    }
    if (!hh.out) U.uReveal.value = Math.min(1, tc / 1.2);
    if (tc > .5 + cards.length * .45 + 3) self.finished = true;
  }, clicar(ndc) {   // clique sem arrastar num card: abre a leitura dele (a tela cuida do leitor)
    ray.setFromCamera(ndc, P.cam);
    const hit = ray.intersectObjects(cards.filter((o) => o.uni.uFade.value > .5).map((o) => o.face))[0];
    if (!hit) return null;
    foco = hit.object.userData.k; return { ler: cards[foco].n };
  }, voltar() { foco = null; }, aberto: () => foco !== null };
  return self;
}

// Do que ele falou para o tema da busca: "notícias de tecnologia e IA" -> "tecnologia e IA"; "principais de hoje" -> "".
export function temaDaFala(texto) {
  if (/\b(pra|para) mim\b|\bmeus? interesses?\b|\bpersonalizad|\bminhas not[ií]cias/i.test(texto)) return 'para você';
  const m = texto.match(/not[ií]cias?\s+(?:sobre|de|do|da|dos|das|em)\s+(.+)/i);
  if (!m) return '';
  const t = m[1].replace(/[?.!]+$/, '').replace(/\b(hoje|do dia|de hoje|agora|por favor)\b/gi, '').trim();
  return /^(hoje|o dia)?$/i.test(t) ? '' : t;
}
