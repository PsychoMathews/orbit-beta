// De onde vêm os dados: no PC, pela ponte do Orbit (preload da janela: window.sextaPonte -> 127.0.0.1:8788/orbit/...);
// no celular, pelo app do iPhone (friday/mobile.py: /api/..., com o cookie do pareamento). ?demo=1 usa dados de exemplo.
const ponte = window.sextaPonte;
const demo = new URLSearchParams(location.search).has('demo');
export const modo = ponte ? 'pc' : demo ? 'demo' : 'web';

export class SemPareamento extends Error {}

export async function obter(caminho, query = {}) {
  const qs = Object.keys(query).length ? '?' + new URLSearchParams(query) : '';
  if (modo === 'demo') return DEMO[caminho];
  if (modo === 'pc') {
    const r = await ponte.get(`/orbit/${caminho}${qs}`);
    if (r && r.erroPonte) throw new Error(r.erroPonte);
    return r;
  }
  const r = await fetch(`/api/${caminho}${qs}`, { credentials: 'same-origin', cache: 'no-store' });
  if (r.status === 401) throw new SemPareamento('aparelho não pareado');
  if (!r.ok) throw new Error(`${caminho}: ${r.status}`);
  return r.json();
}

// Mandar algo para a Friday (pergunta, microfone, controle de mídia). corpo: objeto (JSON) ou Blob (áudio do celular).
export async function enviar(caminho, corpo = {}) {
  if (modo === 'demo') return { ok: true, reply: 'Estou no modo de demonstração: ligue a Friday para conversar de verdade.' };
  if (modo === 'pc') return ponte.post(`/orbit/${caminho}`, corpo);
  const blob = corpo instanceof Blob;
  const r = await fetch(`/api/${caminho}`, { method: 'POST', credentials: 'same-origin', body: blob ? corpo : JSON.stringify(corpo),
    headers: { 'Content-Type': blob ? corpo.type || 'application/octet-stream' : 'application/json' } });
  if (r.status === 401) throw new SemPareamento('aparelho não pareado');
  return r.json().catch(() => ({ ok: r.ok }));
}

// Eventos da Friday ao vivo: state, level, heard, reply, sexta (dica de cena)...
export function ouvir(cb) {
  if (modo === 'pc') return ponte.onEvento(cb);
  if (modo === 'demo') return;
  let es, espera = 1000;
  const abrir = () => {
    es = new EventSource('/api/events', { withCredentials: true });
    es.onmessage = (m) => { espera = 1000; try { cb(JSON.parse(m.data)); } catch {} };
    es.onerror = () => { es.close(); cb({ type: 'ponte', ok: false }); setTimeout(abrir, espera = Math.min(espera * 2, 30000)); };
  };
  abrir();
}

// Exemplo para abrir sem a Friday ligada (desenvolvimento e prévia).
const hoje = new Date(), em = (h, m) => { const d = new Date(hoje); d.setHours(h, m, 0, 0); return d.toISOString(); };
const DEMO = {
  agenda: { connected: true, events: [{ id: '1', title: 'Treino', start: em(23, 0), done: false }, { id: '2', title: 'Revisar cortes do GTA 6', start: em(23, 30) },
    { id: '3', title: 'Organizar agenda semanal', start: em(23, 50) }] },
  'sexta/musica': { titulo: 'Let It Happen', artista: 'Tame Impala', album: 'Currents', tocando: true, pos: 80, dur: 467, app: 'Spotify',
    capa: 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><defs><linearGradient id="a" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b2bd9"/><stop offset=".5" stop-color="#e2306c"/><stop offset="1" stop-color="#ffb000"/></linearGradient></defs><rect width="256" height="256" fill="url(#a)"/><circle cx="128" cy="128" r="60" fill="none" stroke="#fff" stroke-width="10"/></svg>') },
  'sexta/treino': { dia: 'Segunda', texto: 'peito e tríceps', descanso: false,
    passos: [{ nome: 'PEITO', grupos: ['Peito'], lado: 0 }, { nome: 'TRÍCEPS', grupos: ['Triceps'], lado: 1 }],
    recuperacao: { Peito: 0, Triceps: 0, Costas: 1, Trapezio: 1, Lombar: 1, Biceps: 1, Quadriceps: 3, Posterior: 3, Gluteos: 3, Ombro_frontal: 6, Ombro_lateral: 6, Ombro_posterior: 6 },
    historico: [{ iso: '2026-10-26', data: '26/10', dia: 'Seg', ha: 0, texto: 'Peito, Tríceps', passos: [{ nome: 'PEITO', grupos: ['Peito'], lado: 0 }, { nome: 'TRÍCEPS', grupos: ['Triceps'], lado: 1 }], exercicios: ['Supino 4x10 70 kg', 'Tríceps corda 3x12 25 kg'] },
      { iso: '2026-10-25', data: '25/10', dia: 'Dom', ha: 1, texto: 'Costas, Bíceps', passos: [{ nome: 'COSTAS', grupos: ['Costas', 'Trapezio', 'Lombar'], lado: 1 }, { nome: 'BÍCEPS', grupos: ['Biceps'], lado: 0 }], exercicios: ['Remada curvada 4x8 50 kg', 'Barra fixa 4x8'] },
      { iso: '2026-10-23', data: '23/10', dia: 'Sex', ha: 3, texto: 'Perna, Glúteo', passos: [{ nome: 'QUADRÍCEPS', grupos: ['Quadriceps'], lado: 0 }, { nome: 'POSTERIOR DE COXA', grupos: ['Posterior'], lado: 1 }, { nome: 'GLÚTEOS', grupos: ['Gluteos'], lado: 1 }], exercicios: ['Agachamento 4x8 80 kg'] }] },
  'sexta/rota': { tipo: 'cidade', origem: 'trabalho', destino: 'casa', comprimento_m: 3400, min_agora: 11, min_livre: 10, atraso_min: 1, medido: 'exemplo',
    rota: [[0, 0], [300, -200], [650, -260], [900, -700], [1200, -900], [1500, -1600], [1650, -2100]], indices: [0, 1, 2, 3, 4, 5, 6], lentos: [{ de: 3, ate: 4 }] },
};
