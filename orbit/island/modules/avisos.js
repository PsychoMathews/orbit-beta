// Notificações: reuniões que vão começar, novidades do Monday, lembretes, renders, timers e avisos da assistente.
// O que ainda não foi visto conta na bolinha vermelha da aba e da pílula; abrir a aba marca tudo como visto. Dá para
// tirar uma notificação ou limpar a caixa inteira. (O id continua `avisos`: é o que está salvo nas preferências.)
Orbit.register({
  id: 'avisos',
  items: [],
  TITULOS: { meeting: 'Reunião', agenda: 'Agenda', monday: 'Monday', timer: 'Timer', claude: 'Claude', claude_done: 'Claude', recording: 'Gravação', logagem: 'Logagem', error: 'Atenção' },
  start() {
    try { this.items = JSON.parse(localStorage.getItem('orbit.avisos') || '[]'); } catch {}
    // O que veio de antes das notificações terem "visto" entra como visto: ninguém abre o Orbit com 50 pendências.
    for (const x of this.items) { if (x.read === undefined) x.read = true; if (!x.id) x.id = String(x.t) + Math.random().toString(36).slice(2, 6); }
    this.badge();
  },
  save() { try { localStorage.setItem('orbit.avisos', JSON.stringify(this.items)); } catch {} },
  unread() { return this.items.filter((x) => !x.read).length; },
  seeing() { return Orbit.mode === 'expanded' && Orbit.tab === 'avisos'; },
  addItem(title, text, extra = {}) {
    // O mesmo aviso de novo (ex.: "sem microfone" a cada minuto) não empilha: sobe para o topo com a contagem.
    const igual = this.items.findIndex((x) => x.title === title && x.text === text && Date.now() - x.t < 6 * 3600e3);
    const vezes = igual >= 0 ? (this.items.splice(igual, 1)[0].n || 1) + 1 : 1;
    this.items.unshift({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), title, text, t: Date.now(), read: this.seeing(), ...extra, ...(vezes > 1 ? { n: vezes } : {}) });
    this.items = this.items.slice(0, 80);
    this.save(); this.badge(); this.render();
  },
  onFriday(ev) {
    if (ev.type === 'notify' && ev.kind !== 'mute') {
      if (ev.kind === 'monday' && Orbit.cfg.notif && Orbit.cfg.notif.monday === false) return;
      this.addItem(this.TITULOS[ev.kind] || 'Aviso', ev.text, { kind: ev.kind || '', link: ev.link || '' });
    }
    if (ev.type === 'show') this.addItem(ev.title || '%nome%', ev.text, { kind: 'show' });
  },
  // A bolinha com o número, na aba (nos dois layouts). A da pílula fechada vem de `live`.
  badge() {
    const n = this.unread(), tab = document.querySelector('#tabs .tab[data-id="avisos"]');
    if (tab) {
      let b = tab.querySelector('.nbadge');
      if (n && !b) { b = document.createElement('i'); b.className = 'nbadge'; tab.appendChild(b); }
      if (b) { if (n) b.textContent = n > 99 ? '99+' : n; else b.remove(); }
    }
    if (typeof renderCompact === 'function' && Orbit.cfg) renderCompact();
  },
  live() {
    const n = this.unread();
    return n ? { right: `<span class="nbadge" title="Notificações não vistas">${n > 99 ? '99+' : n}</span><span>${hhmm(Date.now())}</span>`, width: 214, priority: -5 } : null;
  },
  mount(view) {
    this.view = view;
    view.addEventListener('click', (e) => {
      let el;
      if ((el = e.target.closest('[data-del]'))) { this.items = this.items.filter((x) => x.id !== el.dataset.del); this.save(); this.badge(); return this.render(); }
      if (e.target.closest('[data-clear]')) { this.items = []; this.fresh = new Set(); this.save(); this.badge(); return this.render(); }
      if ((el = e.target.closest('[data-link]'))) return api.openUrl(el.dataset.link);
    });
    this.render();
  },
  // Abriu a aba: tudo vira visto, mas o que era novo continua destacado enquanto ela estiver aberta.
  show() {
    this.fresh = new Set([...(this.fresh || []), ...this.items.filter((x) => !x.read).map((x) => x.id)]);
    for (const x of this.items) x.read = true;
    this.save(); this.badge(); this.render();
  },
  hide() { this.fresh = new Set(); this.render(); },
  render() {
    if (!this.view) return;
    const novo = this.fresh || (this.fresh = new Set());
    if (this.seeing()) for (const x of this.items) if (!x.read) { x.read = true; novo.add(x.id); }
    const linha = (x) => `
      <div class="item nitem${novo.has(x.id) ? ' new' : ''}" style="align-items:flex-start"><span class="when">${dayLabel(x.t) === 'Hoje' ? hhmm(x.t) : dayLabel(x.t)}</span>
      <div style="flex:1;min-width:0"><div class="faint">${esc(x.title)}${x.n > 1 ? ` · ${x.n} vezes` : ''}</div><div style="white-space:pre-wrap;user-select:text">${esc(x.text)}</div>
        ${x.link ? `<button class="btn sm" data-link="${esc(x.link)}" style="margin-top:6px">${x.kind === 'meeting' ? 'Entrar na reunião' : 'Abrir'}</button>` : ''}</div>
      <button class="ndel" data-del="${esc(x.id)}" title="Tirar esta notificação">${icon('x', 12)}</button></div>`;
    this.view.innerHTML = this.items.length
      ? `<div class="row" style="flex:none;margin-bottom:6px"><span class="faint" style="flex:1">${this.items.length === 1 ? '1 notificação' : this.items.length + ' notificações'}</span><button class="btn sm" data-clear>Limpar tudo</button></div>
         <div class="list">${this.items.map(linha).join('')}</div>`
      : '<div class="empty">Nenhuma notificação.<br>Reuniões, novidades do Monday e lembretes aparecem aqui.</div>';
  },
});
