// Treino: corpo anatômico (anatomia.glb, Ruslan Gadzhiev, CC BY) em holograma de vidro sem cor. Três modos, nas pílulas:
// - Hoje: o grupo muscular do momento aceso em laranja, pulsando; o corpo gira para o lado certo, a câmera chega perto e
//   uma etiqueta sai do músculo até o nome (o treino da Rotina.md mais o que ele contou que treinou hoje);
// - Recuperação: cada músculo com a cor dos dias desde o último treino (Treinos.md): 0–2 vermelho (machucado), 3–4 amarelo
//   (recuperando), 5+ ou nunca treinado verde (pronto); o corpo gira inteiro devagar e a legenda lista os grupos;
// - Histórico: um dia dos últimos 7, com os grupos daquele dia acesos e os exercícios embaixo do nome.
// Dados (rota /orbit/sexta/treino): { dia, texto, passos:[{nome, grupos:['Peito'...] (Musculo_* sem o prefixo), lado: 0 frente
// | .5 perfil | 1 costas}], descanso, recuperacao:{grupo: dias}, historico:[{iso, data, dia, ha, texto, passos, exercicios}] }.
import { THREE, P, TAU, ease, v3, holoUniforms, pedestal, distanciaPara, FONTE } from '../holo.js';
import { modelo, vestir } from '../modelos.js';

const NOME = { Peito: 'PEITO', Triceps: 'TRÍCEPS', Costas: 'COSTAS', Trapezio: 'TRAPÉZIO', Lombar: 'LOMBAR', Biceps: 'BÍCEPS', Antebraco: 'ANTEBRAÇO',
  Ombro_frontal: 'OMBRO FRONTAL', Ombro_lateral: 'OMBRO LATERAL', Ombro_posterior: 'OMBRO POSTERIOR', Abdomen: 'ABDÔMEN', Quadriceps: 'QUADRÍCEPS',
  Posterior: 'POSTERIOR DE COXA', Gluteos: 'GLÚTEOS', Panturrilha: 'PANTURRILHA' };
const CORES = { machucado: '#ff3b3b', recuperando: '#ffd23b', pronto: '#3bff8a' };
export const estadoDe = (dias) => dias === undefined || dias === null || dias >= 5 ? 'pronto' : dias <= 2 ? 'machucado' : 'recuperando';
const haDias = (d) => d === 0 ? 'hoje' : d === 1 ? 'ontem' : `há ${d} dias`;

export async function criar(T) {
  const U = holoUniforms(0, 2.35), g = new THREE.Group(), corpo = new THREE.Group(); g.add(corpo);
  const md = await modelo('anatomia'), { raiz } = md; corpo.add(raiz);
  const vidro = new THREE.Color(0xd9dee8), brasa = new THREE.Color(0xff7a12), partes = {};
  const COR = Object.fromEntries(Object.entries(CORES).map(([k, v]) => [k, new THREE.Color(v)]));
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
    partes[nome] = { mesh: o, uni, c: c(0), cDir: c(1), cEsq: c(2), acende: 0, cor: new THREE.Color(0xd9dee8), alvo: brasa.clone() };
  });
  g.add(pedestal(U, .9));
  const altura = new THREE.Box3().setFromObject(raiz).max.y;
  const ehBraco = (p) => p.grupos.some((x) => /Antebraco|Biceps|Triceps/.test(x)) && p.grupos.length === 1;
  const recup = T.recuperacao || {}, hist = T.historico || [];
  // legenda do modo recuperação: um item por grupo já treinado (os três lados do ombro viram "OMBRO" quando têm os mesmos dias)
  const legenda = (() => {
    const itens = [], ombros = Object.entries(recup).filter(([k]) => k.startsWith('Ombro_'));
    const juntaOmbro = ombros.length === 3 && ombros.every(([, d]) => d === ombros[0][1]);
    for (const [k, d] of Object.entries(recup)) { if (juntaOmbro && k.startsWith('Ombro_')) continue; itens.push([NOME[k] || k.toUpperCase(), d]); }
    if (juntaOmbro) itens.push(['OMBRO', ombros[0][1]]);
    return itens.sort((a, b) => a[1] - b[1]);
  })();
  const DUR = 4.4;
  let passos = [], subtitulo = '', exercicios = [], modo = 'hoje', diaHist = hist.length ? hist[0].iso : null;
  let alvoW = v3(0, 0, 0), nomeAtual = '', escrita = 0, passoAtual = -1, ladoDe = 0, t0 = null, giroDe = 0;
  const self = { g, U, finished: false, credito: md.credito, tag: '' };
  function definir(novo) {   // troca de modo (pílulas): a animação recomeça do zero com os passos do modo
    modo = novo; t0 = null; passoAtual = -1; escrita = 0; self.finished = false; self.fim = 0; exercicios = [];
    if (modo === 'recuperacao') {
      passos = [{ nome: 'RECUPERAÇÃO', grupos: [], lado: 0 }]; nomeAtual = 'RECUPERAÇÃO';
      subtitulo = legenda.length ? 'DIAS DESDE O ÚLTIMO TREINO DE CADA GRUPO' : 'NENHUM TREINO REGISTRADO: PEÇA PARA ELA REGISTRAR';
      self.tag = 'HOLO · <b>treino</b> · recuperação';
    } else if (modo === 'historico') {
      const h = hist.find((x) => x.iso === diaHist) || hist[0];
      passos = h && h.passos.length ? h.passos : [{ nome: h ? h.texto.toUpperCase() : 'SEM HISTÓRICO', grupos: [], lado: 0 }];
      subtitulo = h ? `${h.dia.toUpperCase()} ${h.data} · ${haDias(h.ha).toUpperCase()}` : 'NADA NOS ÚLTIMOS 7 DIAS';
      exercicios = h ? h.exercicios : []; nomeAtual = passos[0].nome;
      self.tag = `HOLO · <b>treino</b> · ${h ? h.dia.toLowerCase() + ' ' + h.data : 'histórico'}`;
    } else {
      passos = T.passos && T.passos.length ? T.passos : [{ nome: T.descanso ? 'DESCANSO' : 'SEM TREINO', grupos: [], lado: 0 }];
      subtitulo = T.texto ? `TREINO DE HOJE · ${T.dia.toUpperCase()}` : `ESCREVA "Treino: ..." EM ${T.dia.toUpperCase()} NA ROTINA.MD`;
      nomeAtual = passos[0].nome; self.tag = `HOLO · <b>treino</b> · ${(T.texto || T.dia || '').toLowerCase()}`;
    }
  }
  definir('hoje');
  // pílulas de filtro (app.js lê `grupos` a cada clique, por isso é um getter de verdade, não um valor copiado):
  // Hoje e Recuperação ligam/desligam; Histórico abre um menu com os últimos 7 dias
  Object.defineProperty(self, 'grupos', { enumerable: true, get: () => [
    { id: 'hoje', rotulo: 'Hoje', on: modo === 'hoje' },
    { id: 'recuperacao', rotulo: 'Recuperação', on: modo === 'recuperacao' },
    ...(hist.length ? [{ id: 'historico', rotulo: 'Histórico', um: true, itens: hist.map((h) => ['h:' + h.iso, `${h.dia} ${h.data} · ${h.texto}`, modo === 'historico' && diaHist === h.iso]) }] : []),
  ] });
  Object.assign(self, {
    camada(id) {
      if (id === 'hoje' || id === 'recuperacao') { if (modo !== id) definir(id); else if (id === 'recuperacao') definir('hoje'); }
      else if (id.startsWith('h:')) { const iso = id.slice(2); if (modo === 'historico' && diaHist === iso) definir('hoje'); else { diaHist = iso; definir('historico'); } }
    },
    frame: (t, dt, hh) => {
      if (t0 === null) { t0 = t; giroDe = corpo.rotation.y; }
      const tc = t - t0, pulso = .5 + .5 * Math.sin(t * TAU);
      if (modo === 'recuperacao') {   // o corpo inteiro no quadro, girando devagar (as costas também aparecem)
        corpo.rotation.y = giroDe + ease(tc / 1.2) * .2 + Math.max(0, tc - 1) * .3;
        const longe = distanciaPara(new THREE.Box3(v3(-.45, 0, -.2), v3(.45, altura + .1, .2)), 1.05), yL = altura * .52;
        P.cam.position.set(Math.sin(t * .15) * .25, yL + .15, longe); P.cam.up.set(0, 1, 0); P.cam.lookAt(0, yL, 0);
        const liga = ease((tc - .6) / .9);
        for (const [nome, o] of Object.entries(partes)) {
          const estado = nome === 'Corpo_base' ? null : estadoDe(recup[nome]), on = estado ? liga : 0;
          o.acende += (on - o.acende) * .12;
          if (estado) o.alvo.copy(COR[estado]);
          o.mesh.material.uniforms.uColor.value.copy(vidro).lerp(o.alvo, o.acende);
          const forca = estado === 'machucado' ? 1.1 + .7 * pulso : estado === 'recuperando' ? .9 + .25 * pulso : .7;
          o.uni.uOpacity.value = hh.vis * ((nome === 'Corpo_base' ? .3 : .55) * (1 - o.acende) + o.acende * forca);
        }
        escrita = ease((tc - .8) / .8);
        if (!hh.out) U.uReveal.value = Math.min(1, ease(tc / 1.6));
        if (tc > 26) self.finished = true;
        return;
      }
      const k = Math.min(passos.length - 1, Math.max(0, Math.floor((tc - 1.2) / DUR))), p = passos[k], tp = tc - 1.2 - k * DUR;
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
      for (const [nome, o] of Object.entries(partes)) {
        const on = p.grupos.includes(nome) ? ease((tp - 1.0) / .6) : 0; o.acende += (on - o.acende) * .12;
        if (on) o.alvo.copy(brasa);
        o.mesh.material.uniforms.uColor.value.copy(vidro).lerp(o.alvo, o.acende);
        o.uni.uOpacity.value = hh.vis * ((nome === 'Corpo_base' ? .3 : .55) * (1 - o.acende) + o.acende * (1.4 + 1.2 * pulso));
      }
      { // a linha sai do músculo do momento que está mais à direita na tela (o bíceps, não o meio do peito)
        let melhor = null, mx = -1e9;
        for (const nome of p.grupos) { const o = partes[nome]; if (!o) continue;
          for (const q of [o.cDir, o.cEsq]) { const w = q.clone().applyAxisAngle(v3(0, 1, 0), corpo.rotation.y), v = w.clone().project(P.cam); if (v.x > mx) { mx = v.x; melhor = w; } } }
        if (melhor) alvoW.copy(melhor); }
      escrita = n || modo === 'historico' || T.texto === '' || T.descanso ? ease((tp - 1.2) / .8) : 0;
      if (!hh.out) U.uReveal.value = Math.min(1, ease(tc / 1.6));
      if (tc > 1.2 + passos.length * DUR + .8 + (modo === 'historico' ? 6 : 0)) self.finished = true;
    },
    labels: (hh) => {   // etiqueta HUD: linha saindo do músculo até o nome (hoje e histórico) ou a legenda de cores (recuperação)
      if (escrita <= 0) return;
      const S = P.S, c2 = P.fx, estreita = S.w < 600, mono = getComputedStyle(document.documentElement).getPropertyValue('--mono');
      const peq = Math.round(Math.max(10, S.h * .022));
      c2.save(); c2.globalAlpha = hh.vis * escrita;
      if (modo === 'recuperacao') {
        const x = S.x + 44, y0 = S.y + Math.max(84, S.h * .17), lh = Math.round(peq * 1.9);   // abaixo das pílulas
        c2.font = `800 ${Math.round(Math.min(S.h * .045, S.w * .07))}px ${FONTE()}`; c2.fillStyle = '#ffffff'; c2.textBaseline = 'bottom'; c2.fillText(nomeAtual, x, y0);
        c2.font = `500 ${peq}px ${mono}`; c2.fillStyle = '#c9ced8'; c2.textBaseline = 'top'; c2.fillText(subtitulo, x, y0 + 6);
        let y = y0 + 6 + lh * 1.3;
        const bolinha = (cor, yy) => { c2.fillStyle = cor; c2.beginPath(); c2.arc(x + 5, yy + peq * .55, 4, 0, TAU); c2.fill(); };
        for (const [cor, txt] of [[CORES.machucado, '0–2 DIAS · MACHUCADO'], [CORES.recuperando, '3–4 DIAS · RECUPERANDO'], [CORES.pronto, '5+ DIAS · PRONTO PARA TREINAR']]) {
          bolinha(cor, y); c2.fillStyle = '#c9ced8'; c2.font = `600 ${peq}px ${mono}`; c2.fillText(txt, x + 16, y); y += lh * .9; }
        y += lh * .4;
        const max = Math.floor((S.y + S.h * .92 - y) / lh), mostrar = legenda.slice(0, Math.max(0, max)), n = Math.ceil(mostrar.length * escrita);
        for (const [nome, d] of mostrar.slice(0, n)) { bolinha(CORES[estadoDe(d)], y); c2.fillStyle = '#ffffff'; c2.font = `700 ${peq}px ${mono}`; c2.fillText(nome, x + 16, y);
          c2.fillStyle = '#8f96a3'; c2.font = `500 ${peq}px ${mono}`; c2.fillText(haDias(d).toUpperCase(), x + 16 + c2.measureText(nome + '  ').width + 4, y); y += lh; }
        c2.restore(); return;
      }
      const temAlvo = passos[passoAtual]?.grupos.length;
      const v = alvoW.clone().project(P.cam); if (temAlvo && v.z > 1) { c2.restore(); return; }
      const x = S.x + (v.x + 1) / 2 * S.w, y = S.y + (1 - v.y) / 2 * S.h;
      const x2 = estreita || !temAlvo ? S.x + 44 : Math.min(S.x + S.w - 150, x + S.w * .16), y2 = estreita || !temAlvo ? S.y + Math.max(84, S.h * .17) : y - S.h * .08;   // sem alvo: abaixo das pílulas
      c2.strokeStyle = '#ff9a2e'; c2.fillStyle = '#ff9a2e'; c2.lineWidth = 1.2;
      if (temAlvo) { c2.beginPath(); c2.arc(x, y, 4, 0, TAU); c2.fill(); c2.beginPath(); c2.moveTo(x, y); c2.lineTo(x2 - 40, y2); c2.lineTo(x2 + 120 * escrita, y2); c2.stroke(); }
      c2.font = `800 ${Math.round(Math.min(S.h * .045, S.w * .07))}px ${FONTE()}`; c2.fillStyle = '#ffffff'; c2.textBaseline = 'bottom';
      c2.fillText(nomeAtual.slice(0, Math.ceil(nomeAtual.length * escrita)), x2 - 34, y2 - 6);
      c2.font = `500 ${peq}px ${mono}`; c2.fillStyle = '#c9ced8'; c2.textBaseline = 'top'; c2.fillText(subtitulo, x2 - 34, y2 + 6);
      if (exercicios.length) {   // histórico: os exercícios do dia, um por linha, embaixo da data
        c2.fillStyle = '#ff9a2e'; c2.font = `600 ${peq}px ${mono}`;
        exercicios.slice(0, 6).forEach((e, i) => c2.fillText(e.toUpperCase(), x2 - 34, y2 + 6 + Math.round(peq * 1.8) * (i + 1)));
      }
      c2.restore();
    },
  });
  return self;
}
