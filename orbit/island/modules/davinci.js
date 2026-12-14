// DaVinci Resolve: projeto e timeline abertos, fila de render com progresso. Render rodando aparece na pílula.
// Licença do Studio: só aparece quando cai (alerta na pílula e cartão na aba), nunca quando está tudo certo.
Orbit.register({
  id: 'davinci',
  data: null,
  async refresh() {
    const r = await api.get('/orbit/resolve');
    this.failed = !r;
    if (r) { this.data = r; if (r.license) this.lic = r.license; }
    this.render(); renderCompact();
  },
  // O bot manda na hora em que a licença cai ou volta; a leitura periódica cobre quem conectou depois.
  onEvent(ev) { if (ev.type === 'resolve_license') { this.lic = ev; this.render(); renderCompact(); } },
  unlicensed() { return this.lic?.state === 'unlicensed'; },
  licAlerts() { return (Orbit.cfg.friday || {}).resolveLicense !== false; },
  start() {
    // Mais rápido enquanto renderiza; devagar quando não.
    const loop = async () => { await this.refresh(); setTimeout(loop, this.data?.rendering || (Orbit.mode === 'expanded' && Orbit.tab === 'davinci') ? 3000 : 15000); };
    loop();
  },
  active() { return (this.data?.jobs || []).find((j) => /render/i.test(j.status) && !/conclu|complete|fail|cancel/i.test(j.status)); },
  live() {
    // Fica na pílula até reativar: exportar sem licença é o que se quer evitar, então passa na frente do render.
    if (this.unlicensed() && this.licAlerts()) return { priority: 2.8, width: 350,
      left: `<span style="color:var(--bad);display:flex">${icon('alert', 16)}</span>`,
      mid: '<span class="t" style="font-weight:600;color:var(--fg)">Seu DaVinci Resolve está sem licença</span>', right: '' };
    if (!this.data?.rendering) return null;
    const j = this.active();
    const pct = j ? j.progress : 0;
    return { priority: 2, width: 330, left: `<span style="color:#ff6b6b">${icon('film', 16)}</span>`,
      mid: `<span class="t">Render ${j ? esc(j.name) : ''}</span>`, right: `<b style="color:var(--fg)">${pct}%</b>` };
  },
  mount(view) { this.view = view; this.render(); },
  show() { this.loading = true; this.render(); this.refresh().finally(() => { this.loading = false; this.render(); }); },
  licCard() {
    if (!this.unlicensed()) return '';
    const m = /^(\d{4})-(\d\d)-(\d\d) (\d\d:\d\d)/.exec(this.lic.when || '');
    return `<div class="card row" style="margin-bottom:8px;box-shadow:inset 0 0 0 1px var(--bad)">
      <span style="color:var(--bad);display:flex">${icon('alert', 22)}</span>
      <div style="flex:1;min-width:0"><div class="title" style="color:var(--bad)">Seu DaVinci Resolve está sem licença</div>
      <div class="faint">Feche o Resolve, abra de novo e reative a licença antes de exportar.${m ? ` Caiu em ${m[3]}/${m[2]} às ${m[4]}.` : ''}</div></div></div>`;
  },
  PAGES: { media: 'Media', cut: 'Cut', edit: 'Edit', fusion: 'Fusion', color: 'Color', fairlight: 'Fairlight', deliver: 'Deliver' },
  // Quem aparece para a equipe vê isso escrito aqui, onde o status nasce.
  teamNote() {
    const t = this.data && this.data.team;
    if (!t || !t.compartilhando) return '';
    return `<div class="faint row" style="gap:6px;margin-top:10px;justify-content:center">${icon('users', 13)}<span>Seu projeto, página e render aparecem para a equipe como <b>${esc(t.id)}</b>.</span></div>`;
  },
  render() {
    if (!this.view) return;
    this.paint();
    if (this.data) this.view.insertAdjacentHTML('beforeend', this.teamNote());
  },
  paint() {
    const d = this.data, lic = this.licCard();
    // O script do DaVinci leva alguns segundos: esqueleto do layout em vez de tela vazia.
    if (!d) { this.view.innerHTML = lic + (this.failed ? failNote('o DaVinci') : `<div class="card hero row" style="margin-bottom:8px"><span class="mark"><i class="spin" style="width:20px;height:20px"></i></span>
      <div style="flex:1"><div class="title">Conversando com o DaVinci…</div><div class="faint">o Resolve demora alguns segundos para responder</div></div></div>
      <div class="list"><div class="skel" style="height:48px"></div><div class="skel" style="height:48px;opacity:.6"></div></div>`); return; }
    if (d.noscript) { // aberto, mas o script do Resolve não responde: diz onde ligar em vez de fingir que fechou
      this.view.innerHTML = lic + '<div class="empty">DaVinci Resolve aberto, mas sem acesso ao projeto.<br>Ligue em Preferências › Sistema › Geral › <b>External scripting using: Local</b>.</div>'; return;
    }
    if (!d.running) { this.view.innerHTML = lic + '<div class="empty">DaVinci Resolve fechado (ou sem projeto aberto).</div>'; return; }
    const jobs = d.jobs.map((j) => {
      const done = /conclu|complete/i.test(j.status), bad = /fail|falh|cancel/i.test(j.status);
      return `<div class="item"><div style="flex:1;min-width:0">
        <div class="row"><span class="ellipsis" style="flex:1">${esc(j.name)}</span>
        <span class="chip" style="color:${done ? 'var(--ok)' : bad ? 'var(--bad)' : 'var(--warn)'}">${esc(j.status)}</span></div>
        <div class="bar" style="margin-top:6px"><i style="width:${j.progress || 0}%;background:${done ? 'var(--ok)' : bad ? 'var(--bad)' : 'var(--warn)'}"></i></div>
      </div><b style="min-width:42px;text-align:right">${j.progress || 0}%</b></div>`;
    }).join('');
    this.view.innerHTML = `${lic}
      <div class="card hero row" style="margin-bottom:8px">
        <span class="mark">${icon('film', 22)}</span>
        <div style="flex:1;min-width:0"><div class="title ellipsis">${esc(d.project)}${this.loading ? ' <i class="spin" title="Atualizando"></i>' : ''}</div>
        <div class="faint ellipsis">${this.PAGES[d.page] ? 'Página ' + this.PAGES[d.page] + ' · ' : ''}${d.timeline ? 'Timeline: ' + esc(d.timeline) : 'Sem timeline aberta'}</div></div>
        <span class="chip" style="color:${d.rendering ? 'var(--warn)' : d.playing ? 'var(--ok)' : 'var(--dim)'}">${d.rendering ? 'Renderizando' : d.playing ? '▶ Tocando' : d.busy ? 'Ocupado' : 'Aberto'}</span>
      </div>
      <div class="list">${jobs || '<div class="empty" style="padding:16px 0">Fila de render vazia.</div>'}</div>`;
  },
});
