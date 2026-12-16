// Pastas: cria a estrutura padrão de um projeto novo no servidor (ou num SSD), com a tela do app Gerador de Pastas.
// A tela mora em pastas/ e abre num quadro; as regras (nomes, template, o que já existe) rodam no bot.
Orbit.register({
  id: 'pastas',
  panel: { width: 620, height: 590 }, // a tela nasceu como um popover alto: o painel cresce só nesta aba
  frame() { return this.view && this.view.querySelector('iframe'); },
  mount(view) {
    this.view = view;
    Object.assign(view.style, { padding: '0', overflow: 'hidden' });
    // O quadro só é criado quando a aba abre pela primeira vez: ler o servidor ao ligar o Orbit não ajuda ninguém.
    view.innerHTML = '<iframe title="Criar pastas" src="../pastas/index.html" style="width:100%;height:100%;border:0;background:transparent"></iframe>';
    const f = this.frame();
    f.addEventListener('load', () => {
      // O mouse dentro do quadro não chega à página da ilha, que acharia que ele saiu e fecharia o painel no meio
      // do preenchimento. O quadro avisa que o mouse continua aqui (e quando sai de vez).
      const d = f.contentWindow.document;
      d.addEventListener('mousemove', () => { if (!Orbit.dodging) setHover(true); });
      d.addEventListener('mouseleave', () => setHover(false));
    });
    window.addEventListener('message', (e) => {
      if (e.source !== f.contentWindow || !e.data) return;
      // Cancelar, Esc e o fim de uma criação fecham o painel (como o popover do app fechava).
      if (e.data.pastas === 'fechar' && Orbit.mode === 'expanded' && Orbit.tab === 'pastas' && !Orbit.pinned) setMode('compact');
      // O seletor de pastas do sistema tira o mouse do painel, que fecha: ao escolher, ele volta.
      if (e.data.pastas === 'abrir') Orbit.open('pastas');
    });
  },
  send(msg) { const f = this.frame(); if (f && f.contentWindow) f.contentWindow.postMessage(msg, '*'); },
  show() { this.send({ pastas: 'mostrar' }); },
  onEvent(ev) {
    if (ev.type === 'pastas_progresso') this.send({ pastas: 'progresso', feitos: ev.feitos, total: ev.total, atual: ev.atual });
    if (ev.type === 'logagem') { // andamento da logagem de cartão: vai para a tela e para a pílula
      this.fila = ev.fila;
      this.send({ logagem: ev.fila });
    }
  },
  // Logando um cartão: a pílula mostra a porcentagem mesmo com o painel fechado.
  live() {
    const t = this.fila && (this.fila.trabalhos || []).find((x) => x.estado && x.estado.tipo === 'Rodando');
    if (!t) return null;
    const pct = Math.max(0, Math.min(100, Math.round(t.estado.andamento ? t.estado.andamento.pct : 0)));
    return { priority: 3, width: 290, left: `<span style="color:var(--accent)">${icon('download', 16)}</span>`,
      mid: `<span class="t">Logando ${esc(t.cartao || 'cartão')}</span>`, right: `<b style="color:var(--fg)">${pct}%</b>` };
  },
});
