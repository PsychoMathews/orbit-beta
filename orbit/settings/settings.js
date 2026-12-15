// Configurações do Orbit: recursos (liga/desliga e ordem), comportamento da ilha e da assistente.
const icon = window.ORBIT_ICON;
const { MODULES } = window.ORBIT_CATALOG;
let cfg;

const PRESETS = {
  tudo: MODULES.map((m) => m.id),
  edicao: ['sexta', 'midia', 'som', 'davinci', 'windows', 'sistema', 'timer', 'agenda', 'ia', 'arquivos'].filter((id) => MODULES.some((m) => m.id === id)),
  minimo: ['sexta', 'midia', 'som', 'timer'].filter((id) => MODULES.some((m) => m.id === id)),
};

if (new URLSearchParams(location.search).has('mac')) document.documentElement.classList.add('mac');
// Aberta dentro do painel da ilha: a ilha não recebe teclado por padrão, então pede o foco ao clicar num campo de texto.
const EMBED = new URLSearchParams(location.search).has('embed');
if (EMBED) {
  document.documentElement.classList.add('embed');
  const typed = (t) => t && t.matches && t.matches('input:not([type=checkbox]):not([type=range]):not([type=color]), textarea, select');
  document.addEventListener('mousedown', (e) => { if (typed(e.target)) window.orbit.focus(true); }, true);
  document.addEventListener('focusout', (e) => { if (typed(e.target)) window.orbit.focus(false); }, true);
  window.addEventListener('hashchange', () => go(decodeURIComponent(location.hash.slice(1))));
}
document.querySelectorAll('[data-ico]').forEach((s) => { s.outerHTML = icon(s.dataset.ico, 18); });

function go(page) {
  if (!document.getElementById(page)) return;
  document.querySelectorAll('nav button').forEach((b) => b.classList.toggle('on', b.dataset.page === page));
  document.querySelectorAll('.page').forEach((p) => p.classList.toggle('on', p.id === page));
}
document.querySelectorAll('nav button').forEach((b) => { b.onclick = () => go(b.dataset.page); });
window.orbit.onGoto(go);
window.orbit.onTheme((t) => { document.documentElement.dataset.theme = t; });
if (location.hash) go(location.hash.slice(1));

function save(next) { window.orbit.configSet(next); }

function renderFeatures() {
  const box = document.getElementById('features');
  box.innerHTML = '';
  cfg.modules.order.forEach((id, i) => {
    const m = MODULES.find((x) => x.id === id);
    const on = !!cfg.modules.enabled[id];
    const row = document.createElement('div');
    row.className = 'feature' + (on ? '' : ' off');
    row.innerHTML = `
      <div class="move"><button data-d="-1" title="Subir">${icon('up', 16)}</button><button data-d="1" title="Descer">${icon('down', 16)}</button></div>
      <div class="fi">${icon(m.icon, 20)}</div>
      <div class="txt"><b>${m.name}</b><span>${m.desc}</span></div>
      <label class="switch"><input type="checkbox" ${on ? 'checked' : ''}><i></i></label>`;
    row.dataset.id = id;
    row.querySelector('input').onchange = (e) => save({ modules: { enabled: { [id]: e.target.checked } } });
    row.querySelectorAll('[data-d]').forEach((b) => {
      b.onclick = () => {
        const order = [...cfg.modules.order], j = i + +b.dataset.d;
        if (j < 0 || j >= order.length) return;
        [order[i], order[j]] = [order[j], order[i]];
        save({ modules: { order } });
      };
    });
    row.addEventListener('pointerdown', (e) => startDrag(e, row, box));
    box.appendChild(row);
  });
}

// Clicar, segurar e arrastar um recurso para cima ou para baixo (as setas continuam valendo).
function startDrag(e, row, box) {
  if (e.button !== 0 || e.target.closest('button, label, input')) return;
  const startY = e.clientY;
  let dragging = false;
  const move = (ev) => {
    if (!dragging) {
      if (Math.abs(ev.clientY - startY) < 6) return; // só um clique, não arraste
      dragging = true;
      row.classList.add('dragging');
      row.setPointerCapture(ev.pointerId);
    }
    // Troca de lugar com o vizinho cujo meio o ponteiro passou.
    const others = [...box.children].filter((r) => r !== row);
    const after = others.find((r) => ev.clientY < r.getBoundingClientRect().top + r.offsetHeight / 2);
    if (after) { if (row.nextSibling !== after) box.insertBefore(row, after); }
    else if (box.lastChild !== row) box.appendChild(row);
  };
  const up = () => {
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', up);
    if (!dragging) return;
    row.classList.remove('dragging');
    const order = [...box.children].map((r) => r.dataset.id);
    if (order.join() !== cfg.modules.order.join()) save({ modules: { order } });
  };
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', up);
}

document.querySelectorAll('[data-preset]').forEach((b) => {
  b.onclick = () => {
    const on = PRESETS[b.dataset.preset];
    save({ modules: { enabled: Object.fromEntries(MODULES.map((m) => [m.id, on.includes(m.id)])) } });
  };
});

function toggle(section, key, title, desc) {
  return { section, key, title, desc, kind: 'toggle' };
}
function range(section, key, title, desc, min, max, step, fmt) {
  return { section, key, title, desc, kind: 'range', min, max, step, fmt };
}

function choice(section, key, title, desc, options) {
  return { section, key, title, desc, kind: 'choice', options };
}

const ISLAND = [
  { section: 'island', kind: 'colors', title: 'Cores %da%', desc: 'Anel e ondas da pílula. Gradiente usa as 3 cores; sólida, só a primeira.' },
  choice('island', 'theme', 'Tema do Orbit', 'Ilha e Configurações.', [['escuro', 'Escuro'], ['claro', 'Claro'], ['sistema', /Mac/.test(navigator.userAgent) ? 'Igual ao macOS' : 'Igual ao Windows']]),
  toggle('island', 'expandOnHover', 'Abrir ao passar o mouse', 'Desligado: abre só com clique.'),
  range('island', 'hoverDelay', 'Atraso para abrir', 'Quanto tempo o mouse fica em cima antes de abrir.', 0, 800, 20, (v) => v + ' ms'),
  range('island', 'collapseDelay', 'Atraso para fechar', 'Depois que o mouse sai.', 100, 2000, 50, (v) => v + ' ms'),
  range('island', 'idleOpacity', 'Opacidade parada', 'Quão visível a pílula fica quando nada está acontecendo.', 0.15, 1, 0.05, (v) => Math.round(v * 100) + '%'),
  choice('island', 'layout', 'Layout do painel', 'Abas em cima, ou um menu lateral com os recursos em lista.', [['horizontal', 'Abas em cima'], ['vertical', 'Menu lateral']]),
  range('island', 'panelWidth', 'Largura do painel', 'Tamanho da ilha aberta.', 520, 860, 10, (v) => v + ' px'),
  range('island', 'offsetY', 'Distância do topo', '', 0, 40, 1, (v) => v + ' px'),
  toggle('island', 'liveMusic', 'Música na pílula', 'Mostra a música tocando com a capa.'),
  toggle('island', 'liveTimer', 'Timer na pílula', 'Mostra a contagem do timer mais próximo.'),
  toggle('island', 'sounds', 'Sons', 'Toque curto em avisos e alarme no fim do timer.'),
  toggle('island', 'lite', 'Modo leve', 'Para PCs mais fracos: sem animações, sem batida da música e atualizações mais espaçadas. Tudo continua funcionando.'),
  toggle('island', 'compactPanel', 'Painel compacto', 'Ilha aberta mais baixa e abas só com ícone.'),
];
const ASSIST_OPTS = [
  { section: 'friday', key: 'mic', kind: 'mic', title: 'Microfone', desc: 'Por onde %a% te ouve: no botão de falar, no atalho e quando você chama pelo nome.' },
  toggle('friday', 'speakTyped', 'Responder em voz o que eu digitar', 'Perguntas digitadas na ilha também são respondidas pelas caixas de som.'),
  toggle('friday', 'claudeDone', 'Avisos de tarefas do Claude Code', 'Mostra na pílula quando o Claude Code está trabalhando e avisa (ilha, voz e Telegram) quando uma tarefa longa termina. Desligado, fica só na aba Uso de IA.'),
  toggle('friday', 'resolveLicense', 'Aviso de licença do DaVinci Resolve', 'Quando a licença do Resolve Studio cai, a pílula mostra um alerta até você reativar e eu aviso na hora (ilha, voz e Telegram). Com a licença ativa não aparece nada.'),
  toggle('friday', 'wakeWord', 'Atender quando eu chamar pelo nome', 'Fale o nome dela e o pedido, sem apertar nada. O microfone fica aberto o tempo todo (fechado no mudo); só o que começa com o nome é usado.'),
];

function text(section, key, title, desc, extra) {
  return { section, key, title, desc, kind: 'text', ...extra };
}
const TEAM_OPTS = [
  text('team', 'id', 'Sua sigla', 'Como você aparece para a equipe, por exemplo SFO. Sem sigla o seu Orbit não publica nada.', { placeholder: 'SFO', max: 12, upper: true, width: 110 }),
  text('team', 'name', 'Seu nome', 'Aparece ao lado da sigla.', { placeholder: 'Nome', max: 40, width: 200 }),
  toggle('team', 'share', 'Compartilhar meu status do DaVinci', 'A equipe vê seu projeto aberto, a página do Resolve (Edit, Color, Fairlight…), se está renderizando e se a licença caiu. Desligado, você continua vendo os outros, mas não aparece.'),
  text('team', 'folder', 'Pasta da equipe', 'A pasta no servidor que todos os Orbits usam. Em branco vale a padrão.', { placeholder: 'Padrão', max: 300, width: 260 }),
  { section: 'team', kind: 'teamStatus' },
];

// ---------- Monday ----------
// Tudo aqui conversa direto com o bot (o token não passa pelas opções do Orbit nem volta para a tela).
const mondayUi = { note: '', busy: false, typing: false };
async function mondayDo(acao, body) {
  mondayUi.busy = true; mondayUi.note = '';
  const r = await window.orbit.post('/orbit/monday/' + acao, body).catch(() => null);
  mondayUi.busy = false;
  mondayUi.note = !r ? 'O assistente está fora do ar.' : (r.erro || '');
  renderMonday();
  return r && !r.erro;
}
async function renderMonday() {
  const box = document.getElementById('monday-opts');
  if (!box || mondayUi.typing) return;
  const s = await window.orbit.get('/orbit/monday').catch(() => null);
  const h = (v) => String(v == null ? '' : v).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  if (!s) { box.innerHTML = '<div class="opt"><div><b>Monday</b><span>O assistente está fora do ar.</span></div></div>'; return; }
  const quadro = (q, vazio) => !q ? vazio : `${q.nome ? h(q.nome) + ' · ' : ''}quadro ${h(q.id)}${q.daEquipe ? ' (combinado pela equipe)' : ''}`;
  const conta = s.conectado
    ? `<div class="opt"><div><b>Conta</b><span>Conectado como ${h(s.eu.nome)}.</span></div><span class="pill ok">Conectado</span><button class="btn" id="mo-off">Desconectar</button></div>`
    : `<div class="opt" style="flex-wrap:wrap"><div style="flex:1 1 100%"><b>Conta</b><span>No Monday, clique na sua foto › Desenvolvedores (Developers) › Meus tokens de acesso (My access tokens), copie o token e cole aqui.</span></div>
        <input type="password" class="field" id="mo-token" placeholder="Token do Monday" autocomplete="off" spellcheck="false" style="flex:1;min-width:200px"><button class="btn" id="mo-on">Conectar</button></div>`;
  const campos = !s.conectado ? '' : `
    <div class="opt"><div><b>Quadro geral de jobs</b><span>${quadro(s.geral, 'Cole o link do quadro (ou o número).')}</span></div>
      <input type="text" class="field" id="mo-geral" placeholder="Link ou número" value="${s.geral && !s.geral.daEquipe ? h(s.geral.id) : ''}" style="width:170px" autocomplete="off" spellcheck="false"></div>
    <div class="opt"><div><b>Quadro da ilha</b><span>${quadro(s.ilha, 'Ainda não existe. O Orbit cria para você, privado e já com as etapas, ou cole o link de um que já exista.')}</span></div>
      ${s.ilha ? '' : '<button class="btn" id="mo-criar">Criar agora</button>'}
      <input type="text" class="field" id="mo-ilha" placeholder="Link ou número" value="${s.ilha && !s.ilha.daEquipe ? h(s.ilha.id) : ''}" style="width:170px" autocomplete="off" spellcheck="false"></div>
    <div class="opt"><div><b>Acompanhar o DaVinci</b><span>No vídeo que você começou (▶), a etapa segue a página do Resolve: Edit vira Editando, Color vira Colorindo, Fairlight vira Áudio e o render vira Renderizando. Só troca depois de uns minutos na página e nunca mexe num vídeo já enviado.</span></div>
      <label class="switch"><input type="checkbox" id="mo-auto" ${s.auto ? 'checked' : ''}><i></i></label></div>
    <div class="opt"><div><b>Editar o quadro geral</b><span>Desligado, o quadro geral é só leitura. Ligado, a célula de Status vira editável e a ilha avisa o quadro: começar um vídeo põe “Em andamento” e “Pronta para revisar” põe “Revisão interna”. Sai no seu nome, para toda a produtora.</span></div>
      <label class="switch"><input type="checkbox" id="mo-editar" ${s.editar ? 'checked' : ''}><i></i></label></div>
    <div class="opt"><div><b>Conta compartilhada</b><span>O nome, no Monday, da conta que é de todo mundo (se houver). Vídeo só com ela na pós conta como “sem editor”. Vale para a equipe toda.</span></div>
      <input type="text" class="field" id="mo-comp" placeholder="Nome da conta" value="${h(s.compartilhada || '')}" style="width:170px" autocomplete="off" spellcheck="false"></div>
    <div class="opt"><div><b>Etapas da ilha</b><span>${s.etapas.map((e) => `<i style="font-style:normal;white-space:nowrap"><i style="display:inline-block;width:7px;height:7px;border-radius:50%;background:${h(e.cor)};margin-right:5px"></i>${h(e.nome)}</i>`).join(' &nbsp; ')}</span></div></div>`;
  const aviso = mondayUi.note || s.erro;
  box.innerHTML = conta + campos + (aviso ? `<div class="opt"><div><b>Atenção</b><span style="color:var(--warn, #ffb020)">${h(aviso)}</span></div></div>` : '')
    + (mondayUi.busy ? '<div class="opt"><div><span>Falando com o Monday…</span></div></div>' : '');
  const $ = (id) => document.getElementById(id);
  for (const i of box.querySelectorAll('input.field')) {
    i.onfocus = () => { mondayUi.typing = true; };
    i.onblur = () => { mondayUi.typing = false; };
    i.onkeydown = (e) => { if (e.key === 'Enter') i.blur(); };
  }
  if ($('mo-on')) {
    const entrar = async () => { const t = $('mo-token').value.trim(); if (!t) return; $('mo-token').value = ''; mondayUi.typing = false; await mondayDo('conectar', { token: t }); };
    $('mo-on').onclick = entrar;
    $('mo-token').onkeydown = (e) => { if (e.key === 'Enter') entrar(); };
  }
  if ($('mo-off')) $('mo-off').onclick = () => mondayDo('desconectar');
  if ($('mo-geral')) $('mo-geral').onchange = () => { mondayUi.typing = false; mondayDo('config', { geral: $('mo-geral').value }); };
  if ($('mo-ilha')) $('mo-ilha').onchange = () => { mondayUi.typing = false; mondayDo('config', { ilha: $('mo-ilha').value }); };
  if ($('mo-auto')) $('mo-auto').onchange = () => mondayDo('config', { auto: $('mo-auto').checked });
  if ($('mo-editar')) $('mo-editar').onchange = () => mondayDo('config', { editar: $('mo-editar').checked });
  if ($('mo-comp')) $('mo-comp').onchange = () => { mondayUi.typing = false; mondayDo('config', { compartilhada: $('mo-comp').value }); };
  if ($('mo-criar')) $('mo-criar').onclick = () => { $('mo-criar').disabled = true; $('mo-criar').textContent = 'Criando…'; mondayDo('criar-ilha', {}); };
}

function renderOpts(boxId, opts) {
  const box = document.getElementById(boxId);
  box.innerHTML = '';
  for (const o of opts) {
    const v = (cfg[o.section] || {})[o.key];
    const row = document.createElement('div');
    row.className = 'opt';
    if (o.kind === 'colors') {
      const c = cfg.island, presets = { 'Padrão': ['#2f7bff', '#9b5cff', '#ff6fb5'], Ciano: ['#00e5ff', '#2f7bff', '#7cf7ff'], Brasa: ['#ff6a00', '#ff2d55', '#ff9a3c'], Verde: ['#2bff9a', '#00b3ff', '#c6ff6b'] };
      const on = (m) => (c.orbMode === m ? 'background:var(--accent);color:#000' : '');
      row.innerHTML = `<div><b>${o.title}</b><span>${o.desc}</span></div><div style="display:flex;flex-direction:column;gap:8px;align-items:flex-end">
        <div class="presets" style="margin:0"><button data-m="grad" style="${on('grad')}">Gradiente</button><button data-m="solid" style="${on('solid')}">Sólida</button></div>
        <div style="display:flex;gap:6px;align-items:center">${Object.entries(presets).map(([n, p]) => `<button data-p="${p}" title="${n}" style="width:22px;height:22px;border-radius:50%;border:2px solid #fff3;background:linear-gradient(135deg,${p})"></button>`).join('')}
        ${['orbC1', 'orbC2', 'orbC3'].map((k) => `<input type="color" data-k="${k}" value="${c[k]}" style="width:28px;height:24px;border:0;background:none;padding:0">`).join('')}</div></div>`;
      row.querySelectorAll('[data-m]').forEach((b) => { b.onclick = () => save({ island: { orbMode: b.dataset.m } }); });
      row.querySelectorAll('[data-p]').forEach((b) => { const [a, d, e] = b.dataset.p.split(','); b.onclick = () => save({ island: { orbC1: a, orbC2: d, orbC3: e } }); });
      row.querySelectorAll('[data-k]').forEach((i) => { let t = null; i.oninput = () => { clearTimeout(t); t = setTimeout(() => save({ island: { [i.dataset.k]: i.value } }), 80); }; });
    } else if (o.kind === 'choice') {
      row.innerHTML = `<div><b>${o.title}</b><span>${o.desc}</span></div><div class="presets" style="margin:0">${o.options.map(([v, l]) =>
        `<button data-v="${v}" style="${v === cfg[o.section][o.key] ? 'background:var(--accent);color:#000' : ''}">${l}</button>`).join('')}</div>`;
      row.querySelectorAll('[data-v]').forEach((b) => { b.onclick = () => save({ [o.section]: { [o.key]: b.dataset.v } }); });
    } else if (o.kind === 'mic') {
      // A lista vem do bot (o que está ligado agora). Escolher "padrão" segue o microfone do sistema.
      const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
      row.innerHTML = `<div><b>${o.title}</b><span data-mic-note>${o.desc}</span></div><select class="pick" disabled><option>Carregando…</option></select>`;
      const sel = row.querySelector('select'), note = row.querySelector('[data-mic-note]');
      const fill = async () => {
        const r = await window.orbit.get('/orbit/mics').catch(() => null);
        const chosen = cfg.friday.mic || '';
        if (!r) { sel.innerHTML = `<option>${esc(chosen || 'Padrão do sistema')}</option>`; note.textContent = 'Lista de microfones indisponível: o assistente está fora do ar.'; return; }
        const gone = chosen && !r.devices.some((n) => n.toLowerCase().includes(chosen.toLowerCase()));
        sel.innerHTML = `<option value="">Padrão do sistema${r.default ? ' (' + esc(r.default) + ')' : ''}</option>`
          + r.devices.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join('')
          + (gone ? `<option value="${esc(chosen)}">${esc(chosen)} (desligado)</option>` : '');
        sel.value = gone ? chosen : (r.devices.find((n) => chosen && n.toLowerCase().includes(chosen.toLowerCase())) || '');
        sel.disabled = false;
        note.textContent = gone ? `"${chosen}" não está ligado agora; enquanto isso uso o padrão do sistema.` : o.desc;
        note.style.color = gone ? 'var(--warn, #ffb020)' : '';
      };
      sel.onchange = () => save({ friday: { mic: sel.value } });
      sel.onmousedown = () => { if (Date.now() - (sel.at || 0) > 3000) { sel.at = Date.now(); fill(); } }; // ligou um microfone agora: aparece ao abrir a lista
      sel.at = Date.now();
      fill();
    } else if (o.kind === 'text') {
      row.innerHTML = `<div><b>${o.title}</b><span>${o.desc}</span></div><input type="text" class="field" spellcheck="false" autocomplete="off" maxlength="${o.max}" placeholder="${o.placeholder || ''}" style="width:${o.width}px${o.upper ? ';text-transform:uppercase;letter-spacing:.06em' : ''}">`;
      const input = row.querySelector('input');
      input.value = v || '';
      // Grava ao sair do campo ou no Enter: salvar a cada tecla redesenharia a página e tiraria o cursor.
      input.onchange = () => save({ [o.section]: { [o.key]: o.upper ? input.value.trim().toUpperCase() : input.value.trim() } });
      input.onkeydown = (e) => { if (e.key === 'Enter') input.blur(); };
    } else if (o.kind === 'teamStatus') {
      // O que o bot está fazendo de fato com essas opções: publica como quem, em qual pasta, ou por que não.
      row.innerHTML = '<div><b>Situação</b><span data-team-note>Conferindo…</span></div>';
      const note = row.querySelector('[data-team-note]');
      const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
      setTimeout(async () => { // dá tempo de a opção recém-salva chegar ao bot
        const r = await window.orbit.get('/orbit/equipe').catch(() => null);
        if (!note.isConnected) return;
        if (!r) { note.textContent = 'O assistente está fora do ar.'; return; }
        const onde = `<br>Pasta: ${esc(r.pasta)}`;
        if (r.erro) { note.innerHTML = esc(r.erro) + onde; note.style.color = 'var(--warn, #ffb020)'; }
        else if (r.compartilhando) note.innerHTML = `Publicando o seu status como ${esc(r.id)}. ${r.pessoas.filter((p) => p.online).length} no ar agora.` + onde;
        else note.innerHTML = (r.id ? 'Compartilhamento desligado: você não aparece para a equipe.' : 'Sem sigla: você não aparece para a equipe.') + onde;
      }, 700);
    } else if (o.kind === 'toggle') {
      row.innerHTML = `<div><b>${o.title}</b><span>${o.desc}</span></div><label class="switch"><input type="checkbox" ${v ? 'checked' : ''}><i></i></label>`;
      row.querySelector('input').onchange = (e) => save({ [o.section]: { [o.key]: e.target.checked } });
    } else {
      row.innerHTML = `<div><b>${o.title}</b><span>${o.desc}</span></div><input type="range" min="${o.min}" max="${o.max}" step="${o.step}" value="${v}"><output>${o.fmt(v)}</output>`;
      const input = row.querySelector('input'), out = row.querySelector('output');
      // Aplica enquanto arrasta (com um pequeno intervalo), para ver a ilha mudando na hora.
      let t = null;
      input.oninput = () => {
        out.textContent = o.fmt(+input.value);
        clearTimeout(t);
        t = setTimeout(() => save({ [o.section]: { [o.key]: +input.value } }), 120);
      };
    }
    box.appendChild(row);
  }
}

function render() {
  const c = cfg.island, rs = document.documentElement.style;
  rs.setProperty('--orb1', c.orbC1);
  rs.setProperty('--accent', c.orbC1); // chaves, abas e destaques na cor da assistente
  rs.setProperty('--orb-ring', c.orbMode === 'solid' ? c.orbC1 : `conic-gradient(${c.orbC1}, ${c.orbC2}, ${c.orbC3}, ${c.orbC1})`);
  renderFeatures(); renderOpts('island-opts', ISLAND); renderOpts('friday-opts', ASSIST_OPTS); renderOpts('team-opts', TEAM_OPTS); renderMonday(); renderPerms(); }

document.getElementById('reset').onclick = () => window.orbit.configReset();
window.orbit.onConfig((c) => { cfg = c; if (!document.activeElement || !['range', 'color', 'text', 'password'].includes(document.activeElement.type)) render(); });
window.orbit.configGet().then(({ config }) => { cfg = config; render(); });
window.orbit.status().then((st) => { if (st && st.assistente) window.ORBIT_SET_ASSIST(st.assistente); });

// ---------- Permissões ----------
// Cada acesso: para que serve e quais recursos (abas) usam. "Sem uso" = todos os recursos dele estão desligados.
const PERMS = [
  { name: 'Microfone', icon: 'mic', what: 'Ouvir você quando aperta Ctrl+Alt+F ou o botão da ilha. Só grava depois do bipe; o áudio vira texto no seu PC (Whisper local).', uses: ['sexta'], always: true },
  { name: 'Caixas de som', icon: 'volUp', what: 'A voz %da%, os alarmes dos timers e os sons da ilha.', uses: ['sexta', 'timer'], always: true },
  { name: 'Mixer de som do Windows', icon: 'headset', what: 'Volume e saída de cada programa, nível da música para a batida da pílula e o mudo dos microfones.', uses: ['som', 'midia'] },
  { name: 'Mídia do Windows', icon: 'music', what: 'Saber o que toca (título, capa, tempo) e controlar o player.', uses: ['midia'] },
  { name: 'Google Agenda e Gmail', icon: 'calendar', what: 'Ler a agenda e os e-mails; criar evento ou responder e-mail só com a sua confirmação.', uses: ['agenda'], key: 'google', always: true },
  { name: 'Área de transferência', icon: 'clip', what: 'Guardar o histórico do que você copia (fica só neste PC).', uses: ['clipboard'] },
  { name: 'Pasta Downloads', icon: 'folder', what: 'Mostrar downloads em andamento e recentes; a faxina só manda para a Lixeira o que você escolher.', uses: ['arquivos', 'windows'] },
  { name: 'Registros do Claude Code', icon: 'gauge', what: 'Somar tokens, ver quando o Claude está trabalhando e ler a cota da sua conta (sem gastar cota).', uses: ['ia'], key: 'claude' },
  { name: 'DaVinci Resolve', icon: 'film', what: 'Ler projeto, timeline e fila de render pelo script oficial do Resolve.', uses: ['davinci'] },
  { name: 'Energia e sistema', icon: 'cpu', what: 'CPU, GPU, memória e disco; manter acordado, plano de energia e desligar agendado.', uses: ['sistema', 'windows'] },
  { name: 'Internet', icon: 'link', what: 'Letra da música (lrclib.net, só quando você abre), teste de velocidade (Cloudflare, só quando você clica), clima, pesquisa e notícias.', uses: ['midia', 'sistema', 'sexta'] },
  { name: 'Telegram e Alexa', icon: 'send', what: 'Falar com %a% fora do PC e receber avisos e botões de confirmação.', uses: ['sexta'], always: true },
];

async function renderAccounts() {
  const box = document.getElementById('accounts');
  const s = await window.orbit.get('/orbit/spotify').catch(() => null);
  if (!s) { box.innerHTML = '<div class="opt"><div><b>Spotify</b><span>%A% está fora do ar.</span></div></div>'; return; }
  const setup = !s.client_id ? `<div class="opt" style="flex-direction:column;align-items:stretch;gap:8px">
      <div><b>Primeira vez: criar o app do Spotify (2 min)</b><span>1. Entre em developer.spotify.com/dashboard e clique em “Create app”.<br>
      2. Em “Redirect URIs” coloque exatamente: <code style="user-select:all">${s.redirect}</code><br>
      3. Marque “Web API”, salve, e copie o <b>Client ID</b> aqui embaixo. Quem for usar a sua instalação precisa estar em “User Management” do app (até 25 pessoas).</span></div>
      <div style="display:flex;gap:8px"><input id="sp-cid" placeholder="Client ID" style="flex:1;height:34px;border-radius:10px;border:0;padding:0 12px;background:var(--card2);color:inherit;font:inherit">
      <button class="btn" id="sp-save">Salvar</button><button class="btn" id="sp-dash">Abrir o painel</button></div></div>` : '';
  box.innerHTML = setup + `<div class="opt"><div class="fi" style="margin-right:12px;color:#1ed760">${icon('music', 18)}</div>
    <div style="flex:1"><b>Spotify</b><span>${s.connected ? 'Conectado' + (s.user ? ' como ' + s.user : '') + '. A aba Música mostra a fila e %a% põe músicas na fila por voz.' : 'Conecte para ver a fila na aba Música e pedir “coloca tal música na fila”. O login é no site do Spotify; a senha nunca passa pelo Orbit.'}</span></div>
    ${s.connected ? '<span class="pill ok">Conectado</span><button class="btn" id="sp-off" style="margin-left:8px">Desconectar</button>' : `<button class="btn" id="sp-on" ${s.client_id ? '' : 'disabled'}>Conectar</button>`}</div>`;
  const $ = (id) => document.getElementById(id);
  if ($('sp-dash')) $('sp-dash').onclick = () => window.orbit.openUrl('https://developer.spotify.com/dashboard');
  if ($('sp-save')) $('sp-save').onclick = async () => { const v = $('sp-cid').value.trim(); if (v) { await window.orbit.post('/orbit/spotify/client', { client_id: v }); renderAccounts(); } };
  if ($('sp-on')) $('sp-on').onclick = async () => { const r = await window.orbit.post('/orbit/spotify/connect'); if (r && r.url) window.orbit.openUrl(r.url); else alert(r && r.msg || 'Não deu.'); };
  if ($('sp-off')) $('sp-off').onclick = async () => { await window.orbit.post('/orbit/spotify/disconnect'); renderAccounts(); };
}
window.orbit.onEvent && window.orbit.onEvent((ev) => { if (ev.type === 'spotify') renderAccounts(); });

async function renderPerms() {
  renderAccounts();
  const box = document.getElementById('perms');
  const st = await window.orbit.permissions().catch(() => null);
  const name = (id) => (MODULES.find((m) => m.id === id) || {}).name || id;
  box.innerHTML = PERMS.map((p) => {
    const used = p.uses.filter((id) => cfg.modules.enabled[id]);
    let state = used.length || p.always ? '<span class="pill ok">Em uso</span>' : '<span class="pill warn" title="Nenhum recurso que usa isto está ligado">Sem uso</span>';
    if (p.key === 'google' && st) state = st.agenda?.connected ? '<span class="pill ok">Conectado</span>' : '<span class="pill">Não conectado</span>';
    if (p.key === 'claude' && st?.claude?.live) state = '<span class="pill ok">Lendo a cota</span>';
    return `<div class="opt"><div class="fi" style="margin-right:12px">${icon(p.icon, 18)}</div>
      <div style="flex:1"><b>${p.name}</b><span>${p.what}</span><span class="uses">Usado por: ${p.uses.map((id) => `<i class="${cfg.modules.enabled[id] ? '' : 'offu'}">${name(id)}</i>`).join('')}</span></div>${state}</div>`;
  }).join('');
}

document.getElementById('export').onclick = async (e) => {
  const f = await window.orbit.configExport();
  if (f) { e.target.textContent = 'Exportado ✓'; setTimeout(() => { e.target.textContent = 'Exportar'; }, 2500); }
};
document.getElementById('import').onclick = async (e) => {
  const r = await window.orbit.configImport();
  if (!r) return;
  e.target.textContent = r.ok ? 'Importado ✓' : 'Erro';
  if (r.error) alert(r.error);
  setTimeout(() => { e.target.textContent = 'Importar'; }, 2500);
};
