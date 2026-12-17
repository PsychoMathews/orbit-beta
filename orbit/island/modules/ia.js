// Faísca de raios no laranja do Claude (identidade do cartão do Claude e da pílula).
const SPARK = '<svg viewBox="0 0 24 24" width="30" height="30"><g fill="currentColor">' +
  [0, 30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330].map((a, i) => `<rect x="11" y="${i % 2 ? 3.5 : 1.5}" width="2" height="${i % 2 ? 8 : 10}" rx="1" transform="rotate(${a} 12 12)"/>`).join('') + '</g></svg>';
const CLAUDE = '#d97857';
// Uma cor por IA: o que é de cada uma (cartão, barras, fatia do gasto) usa a cor dela.
const IA_COR = { claude: CLAUDE, codex: '#19c39a', api: '#e8b48a', local: '#8fb3ff' };
const IA_NOME = { claude: 'Claude', codex: 'Codex', api: 'API', local: 'Local' };
const ts = (v) => (v == null ? null : typeof v === 'number' ? (v < 1e12 ? v * 1000 : v) : Date.parse(v));
const usd = (v) => '$' + (v || 0).toLocaleString('en-US', { minimumFractionDigits: v >= 1000 ? 0 : 2, maximumFractionDigits: v >= 1000 ? 0 : 2 });
const countdown = (ms) => {
  ms = Math.max(0, ms); const d = Math.floor(ms / 864e5), h = Math.floor(ms % 864e5 / 36e5), m = Math.floor(ms % 36e5 / 6e4);
  return d ? `${d}d ${h}h` : h ? `${h}h ${String(m).padStart(2, '0')}m` : `${m}m`;
};
// Modelos do Claude em tons do laranja; os das outras IAs, na cor da IA.
const modelTint = (ia, m) => ia !== 'claude' && ia !== 'api' ? IA_COR[ia] || '#9a9aa2'
  : /opus|fable/i.test(m) ? CLAUDE : /sonnet/i.test(m) ? '#e8b48a' : /haiku/i.test(m) ? '#8fb3ff' : '#9a9aa2';
const modelName = (m) => String(m || '').replace(/^claude-/, '').replace(/-(\d+)-(\d+).*$/, ' $1.$2').replace(/^\w/, (c) => c.toUpperCase());
const MESES = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'];

// IA: as inteligências desta máquina (plano e limites que cada conta informa), o uso por período e a central
// de skills da casa. Os números vêm do bot (friday/ia.py e friday/skills.py); aqui é só a tela.
Orbit.register({
  id: 'ia',
  quota: null,   // cota do Claude, para a pílula (chega também por evento)
  dados: null,   // /orbit/ia: provedores, uso, cérebro, tarefas
  skills: null,  // /orbit/ia/skills/listar
  tasks: [],
  period: 'week', // today | week | month | year
  secao: 'uso',   // uso | skills
  setor: '',
  start() {
    try { this.period = localStorage.getItem('orbit.ia.period') || 'week'; this.secao = localStorage.getItem('orbit.ia.secao') || 'uso'; } catch {}
    api.get('/orbit/claude').then((q) => { if (q) { this.quota = q; this.tasks = q.tasks || []; } renderCompact(); });
    // Skill que ficou para trás nesta máquina vira aviso (uma vez por mudança), mesmo sem abrir a aba.
    setTimeout(() => this.vigiarSkills(), 25000);
    setInterval(() => this.vigiarSkills(), 30 * 60000);
  },
  onEvent(ev) {
    if (ev.type === 'claude_work') { this.tasks = ev.tasks || []; if (this.visible) this.render(); return; }
    if (ev.type === 'claude') { this.quota = { ...this.quota, ...ev }; renderCompact(); if (this.visible && Date.now() - (this.lido || 0) > 10000) this.poll(); }
  },
  live() {
    const q = this.quota;
    if (this.tasks.length && this.alerts()) { // avisos silenciados: a pílula não mostra o Claude trabalhando
      const t = this.tasks[0], s = Math.round(Date.now() / 1000 - t.start);
      if (s >= 20) return { priority: 0.4, width: 320, left: `<span class="mark" style="color:${CLAUDE};display:flex;animation:spin 3s linear infinite">${SPARK.replace(/30/g, '18')}</span>`,
        mid: `<span class="t">Claude trabalhando · ${esc(t.project)}${this.tasks.length > 1 ? ' +' + (this.tasks.length - 1) : ''}</span>`, right: mmss(s) };
    }
    if (!q || !q.limited) return null;
    return { priority: 0.5, width: 300, left: `<span style="color:${CLAUDE};display:flex">${SPARK.replace(/30/g, '18')}</span>`,
      mid: '<span class="t">Cota do Claude esgotada</span>', right: 'volta ' + hhmm(q.reset) };
  },
  pasta() { return (Orbit.cfg.ia || {}).skills || ''; },
  mount(view) {
    this.view = view;
    view.innerHTML = '<div class="empty">Somando tokens…</div>';
    view.addEventListener('click', (e) => this.clique(e));
  },
  show() {
    this.visible = true; this.poll(); if (this.secao === 'skills') this.lerSkills();
    this.timer = setInterval(() => { this.poll(); if (this.secao === 'skills') this.lerSkills(); }, 30000);
    this.clock = setInterval(() => { if (this.secao === 'uso') this.render(); }, 15000);
  },
  hide() { this.visible = false; clearInterval(this.timer); clearInterval(this.clock); },
  async poll() {
    const [d, r] = await Promise.all([api.get('/orbit/ia'), api.aiUsage()]);
    this.lido = Date.now();
    this.failed = !d;
    if (d) { this.dados = d; this.tasks = d.tasks || d.tarefas || this.tasks; }
    this.ollama = r ? r.ollama : null;
    this.render();
    // A primeira soma lê todos os registros do computador: enquanto roda, pergunta de novo logo.
    if (d && d.uso && d.uso.somando && this.visible) setTimeout(() => { if (this.visible) this.poll(); }, 2500);
  },
  async lerSkills() {
    const r = await api.post('/orbit/ia/skills/listar', { pasta: this.pasta() });
    this.skills = r && r.valor ? r.valor : { ok: false, motivo: (r && r.erro) || 'O Orbit não conseguiu ler as skills.', setores: [], ias: [] };
    if (this.visible) this.render();
    return this.skills;
  },
  atrasadas() { return (this.skills?.setores || []).reduce((n, s) => n + s.skills.filter((k) => k.estado === 'desatualizada').length, 0); },
  async vigiarSkills() {
    if (!Orbit.enabled('ia') || !this.pasta()) return;
    await this.lerSkills();
    const n = this.atrasadas();
    if (n && n !== this.avisadas) Orbit.modules.avisos?.addItem('IA', n === 1 ? '1 skill com versão nova' : `${n} skills com versão nova`, { kind: 'ia' });
    this.avisadas = n;
  },

  async clique(e) {
    const alvo = (sel) => e.target.closest(sel);
    const p = alvo('[data-period]');
    if (p) { this.period = p.dataset.period; try { localStorage.setItem('orbit.ia.period', this.period); } catch {} return this.render(); }
    const s = alvo('[data-secao]');
    if (s) {
      this.secao = s.dataset.secao; try { localStorage.setItem('orbit.ia.secao', this.secao); } catch {}
      this.render();
      if (this.secao === 'skills') this.lerSkills();
      return;
    }
    if (alvo('[data-claude-alerts]')) {
      const on = !this.alerts();
      Orbit.cfg.friday = { ...(Orbit.cfg.friday || {}), claudeDone: on };
      api.configSet({ friday: { claudeDone: on } });
      this.render(); renderCompact();
      return;
    }
    const f = alvo('[data-setor]');
    if (f) { this.setor = f.dataset.setor; return this.render(); }
    if (alvo('[data-sk="pasta"]')) {
      const pasta = await api.pickFolder(this.pasta(), 'Pasta de skills');
      if (!pasta) return;
      Orbit.cfg.ia = { ...(Orbit.cfg.ia || {}), skills: pasta };
      api.configSet({ ia: { skills: pasta } });
      this.skills = null; this.render();
      return this.lerSkills();
    }
    if (alvo('[data-sk="reler"]')) { this.skills = null; this.render(); return this.lerSkills(); }
    const b = alvo('[data-sk="instalar"]'), t = alvo('[data-sk="todas"]');
    if ((b || t) && !this.ocupado) {
      this.ocupado = b ? b.dataset.id : '*'; this.msg = ''; this.render();
      const r = b ? await api.post('/orbit/ia/skills/instalar', { pasta: this.pasta(), setor: b.dataset.setorDe, id: b.dataset.id })
        : await api.post('/orbit/ia/skills/atualizar', { pasta: this.pasta() });
      this.ocupado = '';
      this.msg = !r ? 'O Orbit não conseguiu instalar.' : r.erro || (r.valor && r.valor.erro) || '';
      await this.lerSkills();
      this.avisadas = this.atrasadas();
    }
  },

  // ---------- Uso ----------

  // Soma o período escolhido, de todas as IAs. "Ano" é o ano corrente, mês a mês.
  sum() {
    const dias = this.dados?.uso?.dias || {};
    const out = { input: 0, cached: 0, output: 0, cost: 0, unpriced: 0, messages: 0, models: {}, projects: {}, ias: {}, series: [] };
    const soma = (key) => {
      const ponto = { cost: 0, tokens: 0 };
      for (const [ia, d] of Object.entries(dias[key] || {})) {
        const tok = d.input + d.output + d.cached;
        for (const k of ['input', 'cached', 'output', 'cost', 'unpriced', 'messages']) out[k] += d[k] || 0;
        const i = (out.ias[ia] ||= { tokens: 0, cost: 0, unpriced: 0 }); i.tokens += tok; i.cost += d.cost || 0; i.unpriced += d.unpriced || 0;
        ponto.cost += d.cost || 0; ponto.tokens += tok;
        for (const [name, v] of Object.entries(d.models || {})) { const o = (out.models[ia + '|' + name] ||= { tokens: 0, cost: 0 }); o.tokens += v.tokens; o.cost += v.cost; }
        for (const [name, v] of Object.entries(d.projects || {})) { const o = (out.projects[name] ||= { tokens: 0, cost: 0 }); o.tokens += v.tokens; o.cost += v.cost; }
      }
      return ponto;
    };
    if (this.period === 'year') {
      const ano = String(new Date().getFullYear());
      out.series = MESES.map((_, m) => ({ key: `${ano}-${String(m + 1).padStart(2, '0')}`, cost: 0, tokens: 0 }));
      for (const key of Object.keys(dias)) {
        if (!key.startsWith(ano + '-')) continue;
        const p = soma(key), mes = out.series[+key.slice(5, 7) - 1];
        mes.cost += p.cost; mes.tokens += p.tokens;
      }
    } else {
      const n = { today: 1, week: 7, month: 30 }[this.period] || 7;
      for (let i = n - 1; i >= 0; i--) {
        const key = new Date(Date.now() - i * 864e5).toLocaleDateString('sv-SE');
        out.series.push({ key, ...soma(key) });
      }
    }
    out.tokens = out.input + out.output + out.cached;
    return out;
  },

  card(title, ico, body, accessory = '') {
    return `<div class="card acard"><div class="ahead">${ico}<span>${title}</span><span style="flex:1"></span>${accessory}</div>${body}</div>`;
  },
  meter(frac, tint, pace) {
    return `<div class="ameter"><i style="width:${Math.max(frac > 0 ? 2 : 0, Math.min(100, frac * 100))}%;background:${tint}"></i>${pace > 0.02 && pace < 0.98 ? `<b style="left:${pace * 100}%" title="Ritmo: até aqui seria o uso distribuído igual pela janela"></b>` : ''}</div>`;
  },

  // Um cartão por IA desta máquina: o plano e uma barra para cada limite que a conta informa (nada fixo).
  provCard(p) {
    const cor = IA_COR[p.id] || '#9a9aa2', now = Date.now();
    const linha = (l) => {
      const used = Math.min(100, l.pct || 0) / 100, reset = ts(l.reset);
      const tint = used >= 0.95 ? 'var(--bad)' : used >= 0.8 ? '#ff9f43' : cor;
      const pace = reset && l.horas ? 1 - (reset - now) / (l.horas * 36e5) : null;
      return `<div class="arow" title="${reset ? 'Renova ' + new Date(reset).toLocaleString('pt-BR', { weekday: 'long', hour: '2-digit', minute: '2-digit' }) : 'Janela parada: começa no próximo uso'}">
        <div class="row" style="gap:6px"><span class="alabel">${esc(l.rotulo)}</span>
          <span class="faint" style="font-size:11.5px">${reset ? '↻ ' + countdown(reset - now) : 'parada'}</span><span style="flex:1"></span>
          <span class="apct" style="${used >= 0.8 ? 'color:' + tint : ''}">${Math.round(used * 100)}%</span></div>
        ${this.meter(used, tint, pace)}</div>`;
    };
    let corpo;
    if (p.tipo === 'assinatura' && !p.logado) corpo = '<div class="faint" style="margin-top:6px">Sem login nesta máquina.</div>';
    else if (p.limites.length) corpo = p.limites.map(linha).join('');
    else if (p.tipo === 'local') {
      const ol = this.ollama;
      corpo = `<div class="row" style="margin-top:6px"><span class="ellipsis" style="flex:1;font-size:12.5px">${esc(p.modelo || '')}</span><span class="chip" style="color:${ol ? 'var(--ok)' : 'var(--bad)'}">${ol ? 'ligado' : 'desligado'}</span></div>`
        + (ol || []).map((m) => `<div class="row" style="margin-top:4px;font-size:12px"><span class="ellipsis" style="flex:1">${esc(m.name)}</span><span class="faint">${bytes(m.size_vram || 0)}</span></div>`).join('');
    } else if (p.tipo === 'api') corpo = `<div class="faint" style="margin-top:6px">${esc(modelName(p.modelo))}</div>`;
    else corpo = '<div class="faint" style="margin-top:6px">Sem dado ainda.</div>';
    if (p.id === 'claude' && this.dados.limitado) corpo += `<div class="faint" style="color:var(--bad);margin-top:2px">Esgotada · volta às ${hhmm(this.dados.reset)}</div>`;
    const upd = ts(p.atualizado), min = upd ? Math.round((now - upd) / 6e4) : null;
    const idade = min == null ? '' : min < 2 ? 'agora' : min < 90 ? 'há ' + min + ' min' : min < 1440 ? 'há ' + Math.round(min / 60) + ' h' : new Date(upd).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
    const marca = p.id === 'claude' ? `<span class="amark">${SPARK.replace(/30/g, '15')}</span>` : `<span style="width:9px;height:9px;border-radius:50%;background:${cor};margin:0 3px"></span>`;
    return this.card(esc(p.nome), marca, corpo,
      (idade ? `<span class="faint" style="font-size:11px">${idade}</span>` : '') +
      (p.plano ? `<span class="chip" style="color:${cor}"${p.plano_da_conta ? ` title="${esc(p.plano_da_conta)}"` : ''}>${esc(p.plano)}</span>` : ''));
  },

  spendCard(u) {
    const models = Object.entries(u.models).filter(([, v]) => v.cost > 0).sort((a, b) => b[1].cost - a[1].cost);
    const tot = models.reduce((n, [, v]) => n + v.cost, 0);
    const split = tot ? models.map(([k, v]) => { const [ia, m] = k.split('|'); return `<i style="flex:${v.cost / tot};background:${modelTint(ia, m)}" title="${esc(modelName(m))} ${usd(v.cost)}"></i>`; }).join('') : '<i style="flex:1;background:#ffffff22"></i>';
    const cacheRate = u.input + u.cached ? u.cached / (u.input + u.cached) : 0;
    // Modelo sem preço na tabela (hoje, os do Codex) entra só com os tokens: valor não se inventa.
    const sem = Object.entries(u.ias).filter(([, v]) => v.unpriced > 0).map(([ia, v]) => `${compact(v.unpriced)} do ${IA_NOME[ia] || ia}`).join(', ');
    return this.card('Gasto', `<span style="color:${CLAUDE}">${icon('gauge', 14)}</span>`, `
      <div class="row" style="align-items:baseline;gap:6px;margin-top:2px"><span class="abig">${usd(u.cost)}</span><span class="faint">valor em API</span></div>
      <div class="asplit">${split}</div>
      <div class="faint" style="font-size:12px;margin-top:6px">${compact(u.tokens)} tokens${cacheRate ? ` · ${Math.round(cacheRate * 100)}% do cache` : ''} · ${u.messages} respostas</div>
      ${sem ? `<div class="faint" style="font-size:12px">Sem preço: ${sem}</div>` : ''}`,
      '<span class="faint" style="font-size:11px" title="Quanto custaria pagando a API; o plano não cobra isso">estimado</span>');
  },

  liveCard() {
    const c = this.dados.cerebro || {};
    const tasks = this.tasks.length ? this.tasks.map((t) => `<div class="row" style="gap:8px;margin-top:6px">
        <span class="apulse"></span><span class="ellipsis" style="flex:1"><b>${esc(t.project)}</b></span><span class="faint">${mmss(Date.now() / 1000 - t.start)}</span></div>`).join('')
      : '<div class="faint" style="margin-top:6px">Nenhuma tarefa rodando.</div>';
    const quem = (rotulo, v) => `<div class="row" style="margin-top:4px;font-size:12px"><span class="faint" style="flex:1">${rotulo}</span><span class="ellipsis">${esc(v || '')}</span></div>`;
    return this.card('Agora', `<span style="color:${CLAUDE}">${icon('spark', 14)}</span>`, tasks +
      `<div style="margin-top:8px;padding-top:6px;box-shadow:0 -1px 0 var(--line)">${quem('%nome% conversa com', c.conversa)}${quem('Tarefas pesadas', c.tarefas)}</div>`,
      `<span class="chip" data-claude-alerts title="Pílula mostrando o Claude trabalhando e aviso (ilha, voz e Telegram) quando uma tarefa longa termina" style="cursor:pointer;font-size:11px;color:${this.alerts() ? 'var(--ok)' : 'var(--faint, #8a8f98)'}">${this.alerts() ? 'avisos ligados' : 'avisos silenciados'}</span>`);
  },
  // Avisos de tarefa do Claude Code (pílula "Claude trabalhando" e o aviso de que terminou). Também em Configurações.
  alerts() { return (Orbit.cfg.friday || {}).claudeDone !== false; },

  trendCard(u) {
    const s = u.series, ano = this.period === 'year', max = Math.max(0.01, ...s.map((d) => d.cost));
    const many = s.length > 7, agora = new Date().getMonth();
    const bars = s.map((d, i) => {
      const lbl = ano ? MESES[i] : s.length === 1 ? 'hoje' : many ? (i === 0 || i === s.length - 1 || i === Math.floor(s.length / 2) ? d.key.slice(8) + '/' + d.key.slice(5, 7) : '')
        : new Date(d.key + 'T12:00').toLocaleDateString('pt-BR', { weekday: 'narrow' });
      const quando = ano ? new Date(d.key + '-15T12:00').toLocaleDateString('pt-BR', { month: 'long' }) : new Date(d.key + 'T12:00').toLocaleDateString('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit' });
      return `<div class="abar" title="${quando}: ${usd(d.cost)} · ${compact(d.tokens)} tokens">
        <i style="height:${Math.max(3, 52 * d.cost / max)}px;background:${(ano ? i === agora : i === s.length - 1) ? CLAUDE : '#3a3a42'}"></i><span>${lbl}</span></div>`;
    }).join('');
    return this.card('Tendência', `<span style="color:${CLAUDE}">${icon('up', 14)}</span>`, `<div class="atrend">${bars}</div>`,
      `<span class="faint" style="font-size:11px">pico ${usd(max)}/${ano ? 'mês' : 'dia'}</span>`);
  },

  shareCard(title, ico, entries, name, tint, quantos = 4) {
    const list = Object.entries(entries).sort((a, b) => b[1].cost - a[1].cost || b[1].tokens - a[1].tokens).slice(0, quantos);
    const top = Math.max(0.0001, ...list.map(([, v]) => v.cost || v.tokens / 1e6));
    const rows = list.map(([k, v]) => `<div class="arow" style="margin-top:6px">
      <div class="row" style="gap:6px"><span class="ellipsis" style="flex:1;font-size:12.5px">${esc(name(k))}</span><span class="faint" style="font-size:11.5px">${compact(v.tokens)}</span><b style="font-size:12.5px;min-width:54px;text-align:right">${v.cost ? usd(v.cost) : '—'}</b></div>
      ${this.meter((v.cost || v.tokens / 1e6) / top, tint(k))}</div>`).join('') || '<div class="faint" style="margin-top:6px">Nada no período.</div>';
    return this.card(title, `<span style="color:${CLAUDE}">${icon(ico, 14)}</span>`, rows);
  },

  uso() {
    const d = this.dados;
    if (d.uso.somando && !Object.keys(d.uso.dias).length) return '<div class="empty">Somando tokens…</div>';
    const u = this.sum(), ano = this.period === 'year';
    return `<div class="agrid">
        ${d.provedores.map((p) => this.provCard(p)).join('')}
        ${this.spendCard(u)}${this.trendCard(u)}
        ${this.shareCard('Projetos', 'folder', u.projects, (p) => p, () => CLAUDE, ano ? 8 : 4)}
        ${this.shareCard('Modelos', 'cpu', u.models, (k) => modelName(k.split('|')[1]), (k) => modelTint(...k.split('|')), ano ? 8 : 4)}
        ${this.liveCard()}
      </div>`;
  },

  // ---------- Skills ----------

  skillsView() {
    const s = this.skills, pasta = this.pasta();
    const aviso = (titulo, sub, botoes) => `<div class="card row"><span style="color:var(--dim);display:flex">${icon('folder', 20)}</span>
      <div style="flex:1;min-width:0"><div class="title" style="font-size:13.5px">${titulo}</div><div class="faint ellipsis">${esc(sub)}</div></div>${botoes}</div>`;
    const escolher = `<button class="btn sm${pasta ? '' : ' primary tint'}" data-sk="pasta">${pasta ? 'Trocar pasta' : 'Escolher pasta'}</button>`;
    if (!pasta) return aviso('Pasta de skills não definida', '', escolher);
    if (!s) return '<div class="skel" style="height:56px"></div>';
    if (!s.ok) return aviso(esc(s.motivo), pasta, `<button class="btn sm" data-sk="reler">Tentar de novo</button>${escolher}`);
    const setores = s.setores.filter((x) => !this.setor || x.nome === this.setor);
    if (!s.setores.length) return aviso('Nenhuma skill na pasta', pasta, escolher);
    const estadoCor = { em_dia: 'var(--ok)', desatualizada: 'var(--warn)', ausente: 'var(--faint)' };
    const item = (k) => {
      const chips = s.ias.map((ia) => `<span class="chip" style="font-size:10.5px;color:${estadoCor[k.estados[ia.id]] || 'var(--faint)'}" title="${{ em_dia: 'Em dia', desatualizada: 'Versão antiga', ausente: 'Não instalada' }[k.estados[ia.id]] || ''}">${esc(ia.nome)}</span>`).join('');
      const fazendo = this.ocupado === k.id || (this.ocupado === '*' && k.estado === 'desatualizada');
      const botao = k.estado === 'em_dia' ? '<span class="chip" style="color:var(--ok)">Em dia</span>' : k.estado === 'sem_ia' ? ''
        : `<button class="btn sm primary tint" data-sk="instalar" data-id="${esc(k.id)}" data-setor-de="${esc(k.setor)}"${this.ocupado ? ' disabled' : ''}>${fazendo ? 'Instalando' : k.estado === 'desatualizada' ? 'Atualizar' : 'Instalar'}</button>`;
      return `<div class="item" style="align-items:flex-start"><div style="flex:1;min-width:0">
        <div class="row" style="gap:6px"><b class="ellipsis">${esc(k.nome)}</b>${chips}</div>
        ${k.descricao ? `<div class="faint skdesc" title="${esc(k.descricao)}">${esc(k.descricao)}</div>` : ''}</div>
        <div style="flex:none;padding-top:2px">${botao}</div></div>`;
    };
    const n = this.atrasadas();
    const filtros = s.setores.length > 1 ? [['', 'Todos'], ...s.setores.map((x) => [x.nome, x.nome])]
      .map(([v, l]) => `<button class="ptab${this.setor === v ? ' on' : ''}" data-setor="${esc(v)}">${esc(l)}</button>`).join('') : '';
    return `<div class="row ptabs" style="gap:6px;margin-bottom:8px">${filtros}<span style="flex:1"></span>
        ${n ? `<button class="btn sm primary tint" data-sk="todas"${this.ocupado ? ' disabled' : ''}>Atualizar ${n}</button>` : ''}
        <button class="btn sm" data-sk="pasta" title="${esc(pasta)}">${icon('folder', 14)}</button></div>
      ${this.msg ? `<div class="faint" style="color:var(--warn);margin-bottom:6px">${esc(this.msg)}</div>` : ''}
      ${!s.ias.length ? '<div class="faint" style="margin-bottom:6px">Nenhuma IA com pasta de skills nesta máquina.</div>' : ''}
      ${setores.map((x) => `<div class="faint" style="padding:6px 4px 4px;font-weight:600">${esc(x.nome)}</div><div class="list">${x.skills.map(item).join('')}</div>`).join('')}`;
  },

  render() {
    if (!this.view || !this.visible) return;
    if (this.failed && !this.dados) { this.view.innerHTML = failNote('a aba de IA'); return; }
    if (!this.dados) return;
    const n = this.atrasadas();
    const secoes = [['uso', 'Uso'], ['skills', 'Skills']]
      .map(([k, l]) => `<button class="ptab${this.secao === k ? ' on' : ''}" data-secao="${k}">${l}${k === 'skills' && n ? `<i style="background:var(--warn)"></i>` : ''}</button>`).join('');
    const periods = this.secao !== 'uso' ? '' : [['today', 'Hoje'], ['week', '7 dias'], ['month', '30 dias'], ['year', String(new Date().getFullYear())]]
      .map(([k, l]) => `<button class="ptab${this.period === k ? ' on' : ''}" data-period="${k}">${l}</button>`).join('');
    const top = this.view.scrollTop;
    this.view.innerHTML = `
      <div class="row ptabs" style="gap:6px;margin-bottom:8px">${secoes}<span style="flex:1"></span>${periods}</div>
      ${this.secao === 'uso' ? this.uso() : this.skillsView()}`;
    this.view.scrollTop = top;
  },
});
