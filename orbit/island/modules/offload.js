// Offload: a logagem de cartão feita pelo app Offload, que é instalado à parte. Módulo opcional (nasce desligado).
// O Orbit é só a interface: mostra os cartões que o Offload enxerga, começa a cópia, acompanha na pílula, avisa
// quando termina e ejeta. Quem copia e confere é o Offload; o bot fala com ele pela porta de automação
// (friday/offload.py). Sem o Offload aberto a aba diz o que falta e não faz mais nada.
Orbit.register({
  id: 'offload',
  data: null, cartoes: null, destinos: null, form: null, msg: '', vistos: {},
  ESTADOS: { queued: ['Na fila', 'var(--dim)'], running: ['Copiando', 'var(--accent)'], paused: ['Pausado', 'var(--warn)'],
    done: ['Concluído', 'var(--ok)'], error: ['Com erro', 'var(--bad)'], cancelled: ['Cancelado', 'var(--dim)'] },

  start() { this.loop(); },
  // Com cópia rodando ou a aba aberta, olha a cada 4 s; parado, a cada 20 s (o Offload fechado responde na hora).
  loop() {
    clearTimeout(this.timer);
    const rapido = this.visivel || (this.data?.jobs || []).some((j) => j.ativo);
    this.timer = setTimeout(async () => { if (Orbit.enabled('offload')) await this.refresh(); this.loop(); }, rapido ? 4000 : 20000);
  },
  async refresh() {
    const r = await api.get('/orbit/offload');
    this.failed = !r;
    if (r) {
      const ligou = r.ligado && !(this.data && this.data.ligado);
      const terminou = this.avisar(r.jobs || []);
      this.data = r;
      if ((ligou || terminou) && this.visivel) this.carregar(); // o cartão que terminou volta a ter Copiar e Ejetar
    }
    this.pintar();
    if (typeof renderCompact === 'function' && Orbit.cfg) renderCompact();
  },
  // Um job que estava copiando e terminou vira aviso (e faixa na pílula), mesmo com o painel fechado.
  avisar(jobs) {
    const antes = this.vistos, agora = {};
    let terminou = false;
    for (const j of jobs) {
      agora[j.id] = j.ativo;
      if (antes[j.id] !== true || j.ativo) continue;
      terminou = true;
      const quem = j.rolo || j.nome || 'Cartão';
      const texto = j.estado === 'done'
        ? (j.falhas ? `${quem} terminou com ${j.falhas} falha${j.falhas > 1 ? 's' : ''}` : j.avisos.length ? `${quem} copiado, com avisos` : `${quem} copiado e conferido`)
        : j.estado === 'cancelled' ? `${quem}: cópia cancelada` : `${quem}: a cópia parou com erro`;
      Orbit.modules.avisos?.addItem('Logagem', texto, { kind: 'logagem' });
      if (typeof banner === 'function') banner('Logagem', texto, j.estado === 'done' && !j.falhas ? '' : 'error');
    }
    this.vistos = agora;
    return terminou;
  },
  async carregar() {
    const [c, d] = await Promise.all([api.post('/orbit/offload/cartoes', {}), api.post('/orbit/offload/destinos', {})]);
    this.cartoes = c && c.valor ? c.valor : [];
    this.destinos = d && d.valor ? d.valor : [];
    this.pintarCartoes();
  },

  mount(view) {
    this.view = view;
    view.innerHTML = '<div id="of-topo"></div><div id="of-jobs" class="list"></div><div id="of-cartoes" class="list" style="margin-top:8px"></div><div id="of-feitos" class="list" style="margin-top:8px"></div>';
    view.addEventListener('click', (e) => this.clique(e));
    view.addEventListener('input', (e) => { const k = e.target.dataset.campo; if (k && this.form) this.form[k] = e.target.value; });
    this.pintar(); this.pintarCartoes();
  },
  show() { this.visivel = true; this.refresh().then(() => { if (this.data?.ligado) this.carregar(); }); this.loop(); },
  hide() { this.visivel = false; this.loop(); },

  async clique(e) {
    const b = e.target.closest('[data-of]');
    if (!b) return;
    const acao = b.dataset.of, origem = b.dataset.origem || '';
    if (acao === 'copiar') {
      this.form = { origem, numero: '', nome: '', rolo: '', destinos: [] }; this.msg = '';
      this.pintarCartoes();
      this.view.querySelector('[data-campo="numero"]')?.focus();
    } else if (acao === 'cancelar') { this.form = null; this.msg = ''; this.pintarCartoes(); }
    else if (acao === 'destino') {
      const d = this.form.destinos, i = d.indexOf(b.dataset.caminho);
      if (i >= 0) d.splice(i, 1); else d.push(b.dataset.caminho);
      this.pintarCartoes();
    } else if (acao === 'iniciar') {
      if (this.ocupado) return;
      this.ocupado = true; this.msg = ''; this.pintarCartoes();
      const r = await api.post('/orbit/offload/comecar', this.form);
      this.ocupado = false;
      if (r && r.valor) { this.form = null; await this.refresh(); await this.carregar(); }
      else { this.msg = (r && r.erro) || 'O Orbit não conseguiu falar com o Offload.'; this.pintarCartoes(); }
    } else if (acao === 'ejetar') {
      b.disabled = true;
      const r = await api.post('/orbit/offload/ejetar', { origem });
      this.aviso = r && r.valor ? (r.valor.aviso || '') : (r && r.erro) || 'O Orbit não conseguiu falar com o Offload.';
      this.avisoDe = origem;
      await this.carregar();
    } else if (acao === 'baixar') { if (this.data?.baixar) api.openUrl(this.data.baixar); }
    else if (acao === 'abrir') {
      // Pede ao Orbit para abrir o Offload e espera ele responder (leva alguns segundos para subir).
      this.abrindo = true; this.pintar();
      await api.post('/orbit/offload/abrir', {});
      for (let i = 0; i < 15 && !this.data?.aberto; i++) { await new Promise((r) => setTimeout(r, 1500)); await this.refresh(); }
      this.abrindo = false; this.pintar();
      if (this.data?.ligado) await this.carregar();
    }
    else if (acao === 'atualizar') {
      // O botão mostra que está procurando: sem isso, quando nada muda, parece que o clique não fez nada.
      this.procurando = true; this.pintar();
      await Promise.all([this.refresh(), new Promise((r) => setTimeout(r, 700))]);
      this.procurando = false; this.pintar();
      if (this.data?.ligado) await this.carregar();
    }
  },

  falta(s) {
    if (s == null) return '';
    if (s < 60) return 'menos de 1 min';
    return s < 3600 ? `faltam ${Math.round(s / 60)} min` : `faltam ${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min`;
  },
  job(j) {
    const [rotulo, cor] = this.ESTADOS[j.estado] || [j.estado, 'var(--dim)'];
    const nome = [j.rolo, j.nome].filter(Boolean).join(' · ') || j.origem;
    const detalhes = [j.arquivos && `${j.arquivos} arquivos`, j.ativo && j.velocidade ? `${j.velocidade} MB/s` : '', j.ativo ? this.falta(j.restante) : ''].filter(Boolean).join(' · ');
    const problema = j.falhas ? `${j.falhas} falha${j.falhas > 1 ? 's' : ''}` : j.avisos[0] || '';
    return `<div class="item" style="display:block">
      <div class="row" style="gap:8px"><span class="ellipsis" style="flex:1;font-weight:600">${esc(nome)}</span><span class="chip" style="color:${cor}">${rotulo}${j.ativo ? ' ' + j.pct + '%' : ''}</span></div>
      ${j.ativo ? `<div class="bar" style="margin:7px 0 5px"><i style="width:${j.pct}%"></i></div>` : ''}
      <div class="faint ellipsis">${esc(detalhes)}${j.ativo && j.atual ? ' · ' + esc(j.atual) : ''}</div>
      ${problema ? `<div class="faint" style="color:var(--warn)">${esc(problema)}</div>` : ''}</div>`;
  },
  pintar() {
    if (!this.view) return;
    const d = this.data, topo = this.view.querySelector('#of-topo'), jobs = this.view.querySelector('#of-jobs'), feitos = this.view.querySelector('#of-feitos');
    if (!d) { topo.innerHTML = this.failed ? failNote('o Offload') : '<div class="skel" style="height:56px"></div>'; return; }
    if (!d.ligado) {
      // O Offload diz o que falta: não instalado, fechado ou com o interruptor de controle desligado.
      const titulo = { ausente: 'Offload não instalado', sem_versao: 'Offload sem versão para ' + (d.sistema || 'este sistema'),
        fechado: 'Offload fechado', controle: 'Controle desligado no Offload', conexao: 'Conexão do Offload não encontrada' }[d.codigo];
      // Sem versão para este sistema não há o que tentar; não instalado ganha "Baixar" quando a casa disse de onde.
      const botoes = d.codigo === 'sem_versao' ? '' : (d.baixar ? '<button class="btn sm primary tint" data-of="baixar">Baixar</button>' : '') +
        (d.codigo === 'fechado' && d.pode_abrir ? `<button class="btn sm primary tint" data-of="abrir"${this.abrindo ? ' disabled' : ''}>${this.abrindo ? 'Abrindo' : 'Abrir'}</button>` : '') +
        `<button class="btn sm" data-of="atualizar"${this.procurando ? ' disabled' : ''}>${this.procurando ? 'Procurando' : 'Tentar de novo'}</button>`;
      topo.innerHTML = `<div class="card row"><span style="color:var(--dim);display:flex">${icon('download', 20)}</span>
        <div style="flex:1;min-width:0"><div class="title" style="font-size:13.5px">${titulo || 'Offload fora do ar'}</div><div class="faint">${esc(titulo ? (d.versao ? 'Versão ' + d.versao : '') : d.motivo)}</div></div>
        ${botoes}</div>`;
      jobs.innerHTML = feitos.innerHTML = '';
      this.view.querySelector('#of-cartoes').innerHTML = '';
      return;
    }
    topo.innerHTML = '';
    const ativos = d.jobs.filter((j) => j.ativo), prontos = d.jobs.filter((j) => !j.ativo);
    jobs.innerHTML = ativos.map((j) => this.job(j)).join('');
    feitos.innerHTML = prontos.length ? `<div class="faint" style="padding:2px 4px">Hoje</div>` + prontos.map((j) => this.job(j)).join('') : '';
  },
  formulario() {
    const f = this.form, campo = (k, rotulo, extra = '') => `<input class="input" data-campo="${k}" placeholder="${rotulo}" value="${esc(f[k])}" spellcheck="false" style="${extra}">`;
    const destinos = (this.destinos || []).map((x) => {
      const on = f.destinos.includes(x.caminho);
      return `<div class="item click" data-of="destino" data-caminho="${esc(x.caminho)}" style="padding:7px 10px;${on ? 'box-shadow:inset 0 0 0 1.5px var(--accent)' : ''}">
        <span style="display:flex;color:${on ? 'var(--accent)' : 'var(--faint)'}">${icon('check', 14)}</span><span class="ellipsis" style="flex:1">${esc(x.caminho)}</span>
        ${x.livre_gb != null ? `<span class="faint" style="white-space:nowrap">${x.livre_gb} GB livres</span>` : ''}</div>`;
    }).join('');
    return `<div class="card" style="display:flex;flex-direction:column;gap:8px">
      <div class="row">${campo('numero', 'Número do job', 'flex:0 0 150px')}${campo('nome', 'Nome do job')}${campo('rolo', 'Rolo', 'flex:0 0 90px')}</div>
      ${destinos ? `<div class="list">${destinos}</div>` : ''}
      ${this.msg ? `<div class="faint" style="color:var(--warn)">${esc(this.msg)}</div>` : ''}
      <div class="row" style="justify-content:flex-end"><button class="btn sm" data-of="cancelar">Cancelar</button>
        <button class="btn sm primary tint" data-of="iniciar"${this.ocupado ? ' disabled' : ''}>${this.ocupado ? 'Iniciando' : 'Iniciar cópia'}</button></div></div>`;
  },
  pintarCartoes() {
    const el = this.view && this.view.querySelector('#of-cartoes');
    if (!el || !this.data?.ligado) return;
    if (!this.cartoes) { el.innerHTML = '<div class="skel" style="height:44px"></div>'; return; }
    const lista = this.cartoes.filter((c) => c.removivel);
    if (!lista.length) { el.innerHTML = '<div class="empty" style="padding:18px 0">Nenhum cartão conectado.</div>'; return; }
    el.innerHTML = lista.map((c) => {
      const aberto = this.form && this.form.origem === c.origem;
      const nome = c.nome || c.origem, sub = [c.nome ? c.origem : '', c.copiado ? `copiado em ${c.copiado.split('-').reverse().join('/')}` : ''].filter(Boolean).join(' · ');
      const aviso = this.avisoDe === c.origem && this.aviso ? `<div class="faint" style="color:var(--warn)">${esc(this.aviso)}</div>` : '';
      const botoes = c.ocupado ? '<span class="chip" style="color:var(--accent)">Copiando</span>'
        : `<button class="btn sm" data-of="ejetar" data-origem="${esc(c.origem)}">Ejetar</button>${aberto ? '' : `<button class="btn sm primary tint" data-of="copiar" data-origem="${esc(c.origem)}">Copiar</button>`}`;
      return `<div class="item"><span style="display:flex;color:var(--dim)">${icon('camera', 18)}</span>
        <div style="flex:1;min-width:0"><div class="ellipsis" style="font-weight:600">${esc(nome)}</div><div class="faint ellipsis">${esc(sub)}</div>${aviso}</div>
        <div class="row" style="gap:6px;flex:none">${botoes}</div></div>${aberto ? this.formulario() : ''}`;
    }).join('');
  },
  // Copiando: a pílula mostra o rolo e a porcentagem mesmo com o painel fechado.
  live() {
    const j = (this.data?.jobs || []).find((x) => x.estado === 'running') || (this.data?.jobs || []).find((x) => x.ativo);
    if (!j) return null;
    return { priority: 3, width: 300, left: `<span style="color:var(--accent);display:flex">${icon('download', 16)}</span>`,
      mid: `<span class="t">${j.estado === 'paused' ? 'Pausado' : j.estado === 'queued' ? 'Na fila' : 'Copiando'} ${esc(j.rolo || j.nome || 'cartão')}</span>`,
      right: `<b style="color:var(--fg)">${j.pct}%</b>` };
  },
});
