// Configurações dentro do painel: a página de settings/ num quadro. Não é um recurso (não entra na ordem das abas);
// abre pela engrenagem, pelo menu da bandeja e quando a assistente manda abrir uma página das Configurações.
Orbit.register({
  id: 'config',
  page: '',
  mount(view) {
    this.view = view;
    Object.assign(view.style, { padding: '0', overflow: 'hidden' });
    view.innerHTML = `<iframe title="Configurações" src="../settings/index.html?embed=1${window.MAC_UI ? '&mac=1' : ''}#${encodeURIComponent(this.page)}" style="width:100%;height:100%;border:0;background:transparent"></iframe>`;
  },
  goto(page) {
    if (!page) return;
    this.page = page;
    const f = this.view && this.view.querySelector('iframe');
    if (f) f.contentWindow.location.hash = page;
  },
});

// Enquanto as Configurações estão abertas o painel fica fixo: mexer numa opção não pode fechá-lo no meio.
Orbit.openConfig = (page) => {
  if (Orbit.tab !== 'config') Orbit.prevTab = Orbit.tab;
  Orbit.modules.config.page = page || Orbit.modules.config.page;
  Orbit.tab = 'config';
  if (!Orbit.pinned) { Orbit.autoPinned = true; setPinned(true); }
  setMode('expanded'); showTab('config');
  Orbit.modules.config.goto(page);
};
api.onOpenConfig(Orbit.openConfig);
