// Painel "sobre mim": o corpo (anatomia.glb) em vidro, girando devagar ao lado do painel (que fica por cima do
// palco, à esquerda). Sem músculo aceso: é o "retrato" de quem usa, enquanto a modelagem dele em 3D não existe.
import { THREE, P, ease, v3, holoUniforms, pedestal, distanciaPara } from '../holo.js';
import { modelo, vestir } from '../modelos.js';

export async function criar() {
  const U = holoUniforms(0, 2.35), g = new THREE.Group(), corpo = new THREE.Group(); g.add(corpo);
  const md = await modelo('anatomia'); corpo.add(md.raiz);
  md.raiz.traverse((o) => { if (o.isMesh) vestir(o, U, o.name === 'Corpo_base' ? '#c9d0dc' : '#d9dee8', { arestasA: 0 }); });
  g.add(pedestal(U, .9));
  const altura = md.caixa.max.y, quadro = new THREE.Box3(v3(-.5, 0, -.3), v3(.5, altura + .1, .3));
  let t0 = null;
  const self = { g, U, finished: false, credito: md.credito, tag: 'HOLO · <b>perfil</b>', frame: (t, dt, hh) => {
    if (t0 === null) t0 = t; const tc = t - t0, cam = P.cam;
    corpo.rotation.y = tc * .2;
    // a câmera olha para o corpo (o giro com o mouse fica em volta dele) e o quadro é deslocado para ele aparecer no
    // espaço livre à direita do painel (no PC); no celular o painel cobre quase tudo e ele fica no meio
    const d = distanciaPara(quadro, 1.08), lado = innerWidth >= 900 ? .17 : 0;   // longe do cérebro do canto e da ficha de bioimpedância
    cam.position.set(0, altura * .55, d); cam.up.set(0, 1, 0); cam.lookAt(0, altura * .5, 0);
    if (lado) cam.setViewOffset(P.S.w, P.S.h, -P.S.w * lado, 0, P.S.w, P.S.h);
    if (!hh.out) U.uReveal.value = Math.min(1, ease(tc / 1.6));
  } };
  return self;
}
