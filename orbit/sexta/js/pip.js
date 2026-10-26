// Cérebro fixo no canto do palco (picture in picture): sempre ligado, girando devagar em vidro; quando ela pensa, a
// região do tipo de pensamento acende e pisca (frontal = agenda e planejamento, temporal = música, parietal = rota,
// cerebelo = treino, amígdala = urgente, ínsula = humor). Desenhado no mesmo renderizador do palco, numa vista
// recortada (viewport + scissor) depois da cena principal; a moldura e a etiqueta são HTML (#pip).
import { THREE, P, ease, holoUniforms } from './holo.js';
import { nuvem, PENSAR } from './cenas/cerebro.js';

const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(32, 1, .05, 50);
const U = holoUniforms(0, 1);
let pronto = null, tarefa = null, acesoAte = 0, desde = 0, caixa = { x: 0, y: 0, w: 0, h: 0 };

export async function iniciar() {
  if (pronto || !P.ok) return;
  pronto = await nuvem(U, 0, .8);
  scene.add(pronto.g);
  cam.position.set(0, 0, 5.6); cam.lookAt(0, -.45, 0);   // o cérebro inteiro (~2,2 de largura), um pouco acima da etiqueta
  document.querySelector('#pip').hidden = false;
}

// Ela começou a pensar (ou usou uma ferramenta): acende a região da tarefa até `segundos` depois do último aviso.
export function pensar(qual, segundos = 12) {
  if (!PENSAR[qual]) qual = 'agenda';
  if (qual !== tarefa) desde = performance.now() / 1000;
  tarefa = qual; acesoAte = performance.now() / 1000 + segundos;
  const el = document.querySelector('#pip');
  el.querySelector('b').textContent = PENSAR[qual].nome; el.querySelector('span').textContent = 'pensando · ' + qual;
  el.classList.add('on');
}
export function descansar(depois = 3) { acesoAte = Math.min(acesoAte, performance.now() / 1000 + depois); }

// Onde fica o quadro (em px do palco), lido da moldura HTML, que o CSS posiciona e dimensiona.
export function medir() {
  const el = document.querySelector('#pip'), st = document.querySelector('#stage');
  if (!el || el.hidden) return;
  const a = el.getBoundingClientRect(), b = st.getBoundingClientRect();
  caixa = { x: a.left - b.left, y: a.top - b.top, w: a.width, h: a.height };
}

export function desenhar(t) {
  if (!pronto || !caixa.w) return;
  const ligado = t < acesoAte, el = document.querySelector('#pip');
  if (!ligado && el.classList.contains('on')) { el.classList.remove('on'); el.querySelector('b').textContent = 'em repouso'; el.querySelector('span').textContent = 'pensamento'; }
  pronto.cer.rotation.y = -1.15 + t * .12;
  const alvo = tarefa && PENSAR[tarefa].regioes, on = ligado ? ease((t - desde) / .8) : 0;
  U.uTime.value = t;
  for (const [nome, r] of Object.entries(pronto.regs)) {
    const acesa = !!(alvo && alvo.includes(nome));
    r.uni.uOn.value += ((acesa ? on : 0) - r.uni.uOn.value) * .08;
    r.uni.uOpacity.value = acesa && ligado ? 1 : nome === 'Base' ? .18 : .3;   // em repouso: vidro bem discreto
    r.uni.uReveal.value = 1;
  }
  // vista recortada no canto: o WebGL conta a altura de baixo para cima
  const R = P.renderer, { x, y, w, h } = caixa, base = P.S.h - y - h;
  cam.aspect = w / h; cam.updateProjectionMatrix();
  R.setScissorTest(true); R.setViewport(x, base, w, h); R.setScissor(x, base, w, h);
  R.autoClear = false; R.clearDepth(); R.render(scene, cam); R.autoClear = true;
  R.setScissorTest(false); R.setViewport(0, 0, P.S.w, P.S.h);
}
