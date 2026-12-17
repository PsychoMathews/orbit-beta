// Equipe: o que o DaVinci de cada pessoa está fazendo agora (projeto, página, render), lido de uma pasta do servidor
// onde cada Orbit grava o próprio status. Quem está sendo visto sabe: o cartão do topo diz se você aparece e como.
Orbit.register({
  id: 'equipe',
  data: null,
  PAGES: { media: ['Media', 'var(--dim)'], cut: ['Cut', 'var(--accent)'], edit: ['Edit', 'var(--accent)'], fusion: ['Fusion', 'var(--speak)'],
    color: ['Color', '#ff8ad1'], fairlight: ['Fairlight', 'var(--ok)'], deliver: ['Deliver', 'var(--warn)'] },
  async refresh() {
    const r = await api.get('/orbit/equipe');
    this.failed = !r;
    if (r) this.data = r;
    this.render();
  },
  mount(view) {
    this.view = view;
    view.addEventListener('click', (e) => { if (e.target.closest('[data-team-config]')) Orbit.openConfig('equipe'); });
    this.render();
  },
  // Só lê o servidor com a aba aberta.
  show() { clearInterval(this.timer); this.refresh(); this.timer = setInterval(() => this.refresh(), 5000); },
  hide() { clearInterval(this.timer); },
  ago(sec) {
    if (sec < 90) return 'agora';
    if (sec < 3600) return `há ${Math.round(sec / 60)} min`;
    if (sec < 86400) return `há ${Math.floor(sec / 3600)} h${Math.floor(sec / 3600) < 6 && Math.round(sec % 3600 / 60) ? ' ' + Math.round(sec % 3600 / 60) + ' min' : ''}`;
    return `há ${Math.floor(sec / 86400)} d`;
  },
  me(d) {
    const ajustar = '<button class="btn" data-team-config style="height:28px;padding:0 12px;font-size:12px;flex:none">Ajustar</button>';
    let cor = 'var(--dim)', titulo, texto;
    if (d.compartilhando) {
      cor = 'var(--accent)';
      titulo = `Você aparece para a equipe como ${d.remoto ? esc(d.maquina) + ' (' + esc(d.id) + ')' : esc(d.id)}${d.nome ? ' · ' + esc(d.nome) : ''}`;
      texto = 'Seu projeto, a página do Resolve e o render estão sendo compartilhados.';
    } else if (!d.id) {
      titulo = 'Você está só olhando';
      texto = 'Seu status não é compartilhado. Para aparecer, defina sua sigla em Configurações › Equipe.';
    } else {
      titulo = 'Compartilhamento desligado';
      texto = 'Você vê a equipe, mas não aparece para ela.';
    }
    const erro = d.erro ? `<div class="faint" style="color:var(--warn);margin-top:4px">${esc(d.erro)}</div>` : '';
    return `<div class="card row" style="margin-bottom:8px"><span style="color:${cor};display:flex">${icon('users', 20)}</span>
      <div style="flex:1;min-width:0"><div class="title" style="font-size:13.5px">${titulo}</div><div class="faint">${texto}</div>${erro}</div>${ajustar}</div>`;
  },
  person(p, agora) {
    const dv = p.davinci || {}, off = !p.online;
    let linha, chip = '', barra = '';
    if (off) linha = `Fora do ar · visto ${this.ago(agora - p.t)}`;
    else if (!dv.aberto) linha = 'DaVinci fechado';
    else if (dv.semScript || !dv.projeto) linha = 'DaVinci aberto';
    else linha = `<b style="color:var(--fg);font-weight:600">${esc(dv.projeto)}</b>${dv.timeline ? ' · ' + esc(dv.timeline) : ''}`;
    if (!off && dv.aberto) {
      const [nome, cor] = this.PAGES[dv.pagina] || ['', 'var(--dim)'];
      if (dv.renderizando) {
        const pct = dv.render ? dv.render.progresso : null;
        chip = `<span class="chip" style="color:var(--warn)">Renderizando${pct != null ? ' ' + pct + '%' : ''}</span>`;
        if (pct != null) barra = `<div class="bar" style="margin-top:6px"><i style="width:${pct}%;background:var(--warn)"></i></div>`;
      } else if (nome) chip = `<span class="chip" style="color:${cor}">${nome}</span>`;
      if (dv.projeto || dv.renderizando) chip += `<span class="faint" style="font-size:11px;white-space:nowrap">${this.ago(agora - p.desde)}</span>`;
    }
    // O vídeo do Monday em que a pessoa disse estar (aba Monday, "estou neste").
    const mj = !off && p.monday && p.monday.job;
    const job = mj ? `<div class="faint row" style="gap:5px;color:var(--dim)"><span style="display:flex;flex:none">${icon('kanban', 12)}</span><span class="ellipsis">${esc(mj.nome)}${mj.cliente ? ' · ' + esc(mj.cliente) : ''}${mj.etapa ? ' · <b style="font-weight:600">' + esc(mj.etapa) + '</b>' : ''}</span></div>` : '';
    // Acesso remoto: a pessoa está em outro computador, ligada à estação da sigla. Fica "COMPUTADOR (SIGLA)".
    const remoto = p.remoto ? `<span class="faint" title="Acesso remoto" style="display:flex;align-items:center;gap:4px;font-size:11px;white-space:nowrap">${icon('link', 12)}${esc(p.maquina || 'remoto')} (${esc(p.id)})</span>` : '';
    const lic = !off && p.licenca === 'unlicensed'
      ? `<span title="DaVinci Resolve sem licença" style="color:var(--bad);display:flex;align-items:center;gap:4px;font-size:11px;white-space:nowrap">${icon('alert', 14)}Sem licença</span>` : '';
    return `<div class="item" style="${off ? 'opacity:.5' : ''}">
      <span class="team-id" style="${p.eu ? 'box-shadow:inset 0 0 0 1.5px var(--accent);color:var(--accent)' : ''}">${esc(p.id)}</span>
      <div style="flex:1;min-width:0">
        <div class="row" style="gap:6px"><span class="ellipsis" style="font-weight:600">${esc(p.nome || p.id)}</span>${p.eu ? '<span class="faint" style="font-size:11px">você</span>' : ''}${remoto}${lic}</div>
        <div class="faint ellipsis">${linha}</div>${job}${barra}
      </div>
      <div class="row" style="gap:8px;flex:none">${chip}</div></div>`;
  },
  render() {
    if (!this.view) return;
    const d = this.data;
    if (!d) { this.view.innerHTML = this.failed ? failNote('a equipe') : '<div class="list"><div class="skel" style="height:56px"></div><div class="skel" style="height:48px;opacity:.6"></div></div>'; return; }
    const pessoas = d.pessoas || [];
    const lista = pessoas.length ? pessoas.map((p) => this.person(p, d.agora)).join('')
      : `<div class="empty">${d.pastaOk ? 'Ninguém publicou o status ainda.' : 'Sem acesso à pasta da equipe.'}</div>`;
    this.view.innerHTML = this.me(d) + `<div class="list">${lista}</div>`;
  },
});
