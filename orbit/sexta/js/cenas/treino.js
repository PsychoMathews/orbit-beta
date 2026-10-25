// Treino do dia: corpo anatômico (anatomia.glb, Ruslan Gadzhiev, CC BY) em holograma de vidro sem cor e o grupo
// muscular do momento aceso em laranja, pulsando. O corpo gira para o lado certo (frente, perfil ou costas), a câmera
// chega perto da região e uma etiqueta sai do músculo até o nome. Dados (rota /orbit/sexta/treino, da Rotina.md):
// { dia, texto, passos:[{nome, grupos:['Peito'...] (Musculo_* sem o prefixo), lado: 0 frente | .5 perfil | 1 costas}], descanso }.
import { THREE, P, TAU, ease, v3, holoUniforms, pedestal, distanciaPara, FONTE } from '../holo.js';
import { modelo, vestir } from '../modelos.js';

export async function criar(T) {
  const U = holoUniforms(0, 2.35), g = new THREE.Group(), corpo = new THREE.Group(); g.add(corpo);
  const md = await modelo('anatomia'), { raiz } = md; corpo.add(raiz);
  const vidro = new THREE.Color(0xd9dee8), brasa = new THREE.Color(0xff7a12), partes = {};
  raiz.updateMatrixWorld(true);
  raiz.traverse((o) => {
    if (!o.isMesh || !/^(Musculo_|Corpo_base)/.test(o.name)) return;
    const nome = o.name.replace('Musculo_', '');
    const uni = { uReveal: U.uReveal, uTime: U.uTime, uYmin: U.uYmin, uYmax: U.uYmax, uOpacity: { value: 0 } };
    vestir(o, uni, '#d9dee8', { arestasA: 0 });
    // centro da peça e de cada lado (bíceps, ombros: a etiqueta sai do músculo do lado que aparece), no espaço do corpo
    const pa = o.geometry.attributes.position, w = new THREE.Vector3(), soma = [v3(0, 0, 0), v3(0, 0, 0), v3(0, 0, 0)], n = [0, 0, 0];
    for (let i = 0; i < pa.count; i += 3) { w.fromBufferAttribute(pa, i).applyMatrix4(o.matrixWorld); const k = w.x > 0 ? 1 : 2; soma[0].add(w); n[0]++; soma[k].add(w); n[k]++; }
    const c = (k) => n[k] ? soma[k].clone().divideScalar(n[k]) : soma[0].clone().divideScalar(Math.max(1, n[0]));
    partes[nome] = { mesh: o, uni, c: c(0), cDir: c(1), cEsq: c(2), acende: 0 };
  });
  g.add(pedestal(U, .9));
  const passos = T.passos && T.passos.length ? T.passos : [{ nome: T.descanso ? 'DESCANSO' : 'SEM TREINO', grupos: [], lado: 0 }];
  const subtitulo = T.texto ? `TREINO DE HOJE · ${T.dia.toUpperCase()}` : `ESCREVA "Treino: ..." EM ${T.dia.toUpperCase()} NA ROTINA.MD`;
  const altura = new THREE.Box3().setFromObject(raiz).max.y;
  const ehBraco = (p) => p.grupos.some((x) => /Antebraco|Biceps|Triceps/.test(x)) && p.grupos.length === 1;
  let alvoW = v3(0, 0, 0), nomeAtual = passos[0].nome, escrita = 0, passoAtual = -1, ladoDe = 0;
  const DUR = 4.4;
  let t0 = null;
  const self = { g, U, finished: false, credito: md.credito, tag: `HOLO · <b>treino</b> · ${(T.texto || T.dia || '').toLowerCase()}`, frame: (t, dt, hh) => {
    if (t0 === null) t0 = t; const tc = t - t0, k = Math.min(passos.length - 1, Math.max(0, Math.floor((tc - 1.2) / DUR))), p = passos[k], tp = tc - 1.2 - k * DUR;
    if (k !== passoAtual) { passoAtual = k; ladoDe = corpo.rotation.y; nomeAtual = p.nome; }
    const lado = (p.lado || 0) * Math.PI, giro = ease(tp / 1.3);
    corpo.rotation.y = ladoDe + (lado + Math.round((ladoDe - lado) / TAU) * TAU - ladoDe) * giro;
    const alvo = v3(0, 0, 0); let n = 0;
    for (const nome of p.grupos) if (partes[nome]) { alvo.add(ehBraco(p) ? partes[nome].cDir : partes[nome].c); n++; }
    if (n) alvo.divideScalar(n); else alvo.set(0, altura * .55, 0);
    const perto = n ? ease((tp - .6) / 1.4) * (1 - ease((tp - DUR + .5) / .5) * (k < passos.length - 1 ? 1 : 0)) : 0;
    // de longe: o corpo inteiro no quadro; de perto: a região do grupo (no braço, bem mais perto)
    const longe = distanciaPara(new THREE.Box3(v3(-.45, 0, -.2), v3(.45, altura + .1, .2)), 1.05), dz = longe - (longe - (ehBraco(p) ? .9 : 1.6)) * perto;
    const yL = altura * .52 + (alvo.y - altura * .52) * perto, xL = ehBraco(p) ? alvo.x * perto : 0;
    P.cam.position.set(xL + Math.sin(t * .15) * .25, yL + .15, dz); P.cam.up.set(0, 1, 0); P.cam.lookAt(xL, yL, 0);
    const pulso = .5 + .5 * Math.sin(t * TAU);
    for (const [nome, o] of Object.entries(partes)) {
      const on = p.grupos.includes(nome) ? ease((tp - 1.0) / .6) : 0; o.acende += (on - o.acende) * .12;
      o.mesh.material.uniforms.uColor.value.copy(vidro).lerp(brasa, o.acende);
      o.uni.uOpacity.value = hh.vis * ((nome === 'Corpo_base' ? .3 : .55) * (1 - o.acende) + o.acende * (1.4 + 1.2 * pulso));
    }
    { // a linha sai do músculo do momento que está mais à direita na tela (o bíceps, não o meio do peito)
      let melhor = null, mx = -1e9;
      for (const nome of p.grupos) { const o = partes[nome]; if (!o) continue;
        for (const q of [o.cDir, o.cEsq]) { const w = q.clone().applyAxisAngle(v3(0, 1, 0), corpo.rotation.y), v = w.clone().project(P.cam); if (v.x > mx) { mx = v.x; melhor = w; } } }
      if (melhor) alvoW.copy(melhor); }
    escrita = n || T.texto === '' || T.descanso ? ease((tp - 1.2) / .8) : 0;
    if (!hh.out) U.uReveal.value = Math.min(1, ease(tc / 1.6));
    if (tc > 1.2 + passos.length * DUR + .8) self.finished = true;
  }, labels: (hh) => {   // etiqueta HUD: linha saindo do músculo do dia até o nome
    if (escrita <= 0) return;
    const S = P.S, c2 = P.fx, temAlvo = passos[passoAtual]?.grupos.length;
    const v = alvoW.clone().project(P.cam); if (temAlvo && v.z > 1) return;
    const x = S.x + (v.x + 1) / 2 * S.w, y = S.y + (1 - v.y) / 2 * S.h, estreita = S.w < 600;
    const x2 = estreita || !temAlvo ? S.x + 44 : Math.min(S.x + S.w - 150, x + S.w * .16), y2 = estreita || !temAlvo ? S.y + S.h * .1 : y - S.h * .08;
    const mono = getComputedStyle(document.documentElement).getPropertyValue('--mono');
    c2.save(); c2.globalAlpha = hh.vis * escrita; c2.strokeStyle = '#ff9a2e'; c2.fillStyle = '#ff9a2e'; c2.lineWidth = 1.2;
    if (temAlvo) { c2.beginPath(); c2.arc(x, y, 4, 0, TAU); c2.fill(); c2.beginPath(); c2.moveTo(x, y); c2.lineTo(x2 - 40, y2); c2.lineTo(x2 + 120 * escrita, y2); c2.stroke(); }
    c2.font = `800 ${Math.round(Math.min(S.h * .045, S.w * .07))}px ${FONTE()}`; c2.fillStyle = '#ffffff'; c2.textBaseline = 'bottom';
    c2.fillText(nomeAtual.slice(0, Math.ceil(nomeAtual.length * escrita)), x2 - 34, y2 - 6);
    c2.font = `500 ${Math.round(Math.max(10, S.h * .022))}px ${mono}`; c2.fillStyle = '#c9ced8'; c2.textBaseline = 'top'; c2.fillText(subtitulo, x2 - 34, y2 + 6);
    c2.restore();
  } };
  return self;
}
