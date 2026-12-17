// Offload: a logagem de cartão feita pelo app Offload, que é instalado à parte. Módulo opcional (nasce desligado).
// O Orbit é só a interface, em cinco passos: Origem, Projeto, Destino, Cópia e Conferência. Quem copia e confere é
// o Offload; o bot fala com ele pela porta de automação (friday/offload.py). Sem o Offload aberto a aba diz o que
// falta e não faz mais nada.
Orbit.register({
  id: 'offload',
  data: null, cartoes: null, destinos: null, outros: [], vistos: {},
  // `passo` 1 a 5; `form` é a logagem que está sendo montada; `jobId` é a cópia que a aba está acompanhando.
  passo: 1, form: null, jobId: '', msg: '', ultimo: null, voltas: 0, aberto: '',
  PASSOS: ['Origem', 'Projeto', 'Destino', 'Cópia', 'Conferência'],
  ESTADOS: { queued: ['Na fila', 'var(--dim)'], running: ['Copiando', 'var(--accent)'], paused: ['Pausado', 'var(--warn)'],
    done: ['Concluído', 'var(--ok)'], error: ['Com erro', 'var(--bad)'], cancelled: ['Cancelado', 'var(--dim)'] },

  start() { this.loop(); },
  // Com cópia rodando ou a aba aberta, olha a cada 4 s; parado, a cada 20 s (o Offload fechado responde na hora).
  loop() {
    clearTimeout(this.timer);
    const rapido = this.visivel || (this.data?.jobs || []).some((j) => j.ativo);
    this.timer = setTimeout(async () => {
      if (Orbit.enabled('offload')) {
        await this.refresh();
        // Na escolha do cartão, a lista se atualiza sozinha: quem espeta um cartão vê ele aparecer.
        if (this.visivel && this.passo === 1 && this.data?.ligado && ++this.voltas % 2 === 0) await this.carregar();
      }
      this.loop();
    }, rapido ? 4000 : 20000);
  },
  async refresh() {
    const r = await api.get('/orbit/offload');
    this.failed = !r;
    if (r) {
      const ligou = r.ligado && !(this.data && this.data.ligado);
      const terminou = this.avisar(r.jobs || []);
      this.data = r;
      if ((ligou || terminou) && this.visivel) this.carregar(); // o cartão que terminou volta a poder ser escolhido e ejetado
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
      const texto = `${j.rolo || j.nome || 'Cartão'}: ${this.desfecho(j)[0].toLowerCase()}`;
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
    this.pintar();
  },

  mount(view) {
    this.view = view;
    view.innerHTML = '<div id="of-topo"></div><div id="of-passos"></div><div id="of-corpo"></div>';
    view.addEventListener('click', (e) => this.clique(e));
    view.addEventListener('input', (e) => { const k = e.target.dataset.campo; if (k && this.form) this.form[k] = e.target.value; });
    view.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.dataset.campo && this.passo === 2) this.ir(3); });
    // A ilha não recebe teclado por padrão (para não roubar o foco do que a pessoa está fazendo): pede o teclado
    // quando ela clica num campo e devolve quando sai dos campos. Sem isso não dá para digitar nada.
    view.addEventListener('mousedown', (e) => { if (e.target.matches('input')) this.teclado(true); });
    view.addEventListener('focusout', (e) => { if (e.target.matches('input') && !e.relatedTarget?.matches?.('input')) this.teclado(false); });
    this.pintar();
  },
  show() {
    this.visivel = true;
    this.refresh().then(() => {
      if (!this.data?.ligado) return;
      // Abriu a aba com uma cópia rodando e nada sendo montado: mostra a cópia.
      const ativo = this.data.jobs.find((j) => j.ativo);
      if (!ativo) this.solto = false;
      if (ativo && !this.form && !this.jobId && !this.solto) this.seguir(ativo.id);
      this.carregar();
    });
    this.loop();
  },
  hide() { this.visivel = false; this.teclado(false); this.loop(); },
  teclado(on) { api.focus(on); },

  vazio() { return { origem: '', arquivos: [], pai: '', rotulo: '', cartao: false, numero: '', nome: '', rolo: '', destinos: [], ...(this.ultimo || {}) }; },
  ir(passo) {
    if (passo === 4 && !this.form.destinos.length) { this.msg = 'Escolha o destino.'; this.pintar(); return; }
    this.passo = passo; this.msg = '';
    this.teclado(passo === 2); // o passo Projeto já abre pronto para digitar; nos outros o teclado volta para o que estava em uso
    this.pintar();
    if (passo === 2) this.view.querySelector(`[data-campo="${this.form.numero ? (this.form.nome ? 'rolo' : 'nome') : 'numero'}"]`)?.focus();
  },
  seguir(id) { this.jobId = id; this.form = null; this.msg = this.aviso = ''; this.teclado(false); this.pintar(); },
  novo() { this.jobId = ''; this.form = null; this.passo = 1; this.aberto = ''; this.msg = this.aviso = ''; this.teclado(false); this.pintar(); this.carregar(); },
  nomeDe(caminho) { return caminho.split(/[\\/]/).filter(Boolean).pop() || caminho; },
  paiDe(caminho) { return caminho.replace(/[\\/]+[^\\/]*[\\/]*$/, '') || caminho; },
  // `origem` é um disco inteiro (cartao = true), uma pasta ou um arquivo; vários arquivos soltos vão em `arquivos`.
  origemEscolhida(origem, rotulo, cartao, arquivos = []) {
    this.form = { ...(this.form || this.vazio()), origem, rotulo, cartao, arquivos, pai: arquivos.length ? this.paiDe(arquivos[0]) : '' };
    this.aberto = '';
    this.ir(2);
  },
  // Um arquivo só vai como origem (a pasta no destino leva o nome dele); vários vão juntos, como um lote.
  arquivosEscolhidos(lista) {
    if (lista.length === 1) this.origemEscolhida(lista[0], this.nomeDe(lista[0]), false);
    else if (lista.length) this.origemEscolhida('', `${lista.length} arquivos`, false, lista);
  },

  async clique(e) {
    const b = e.target.closest('[data-of]');
    if (!b || b.disabled) return;
    const acao = b.dataset.of, origem = b.dataset.origem || '';
    if (acao === 'cartao') { this.aberto = this.aberto === origem ? '' : origem; this.pintar(); } // abre a escolha: tudo, pasta ou arquivos
    else if (acao === 'tudo') this.origemEscolhida(origem, b.dataset.rotulo || origem, true);
    else if (acao === 'pasta') {
      const p = await api.pickFolder(origem, 'Pasta para copiar');
      if (p) this.origemEscolhida(p, this.nomeDe(p), false);
    } else if (acao === 'arquivos') this.arquivosEscolhidos(await api.pickFiles(origem, 'Arquivos para copiar') || []);
    else if (acao === 'passo') this.ir(Number(b.dataset.n));
    else if (acao === 'voltar') this.ir(this.passo - 1);
    else if (acao === 'seguinte') this.ir(this.passo + 1);
    else if (acao === 'destino') {
      const d = this.form.destinos, i = d.indexOf(b.dataset.caminho);
      if (i >= 0) d.splice(i, 1); else d.push(b.dataset.caminho);
      this.msg = ''; this.pintar();
    } else if (acao === 'outro-destino') {
      const p = await api.pickFolder('', 'Pasta de destino');
      if (!p) return;
      if (!this.outros.includes(p)) this.outros.push(p);
      if (!this.form.destinos.includes(p)) this.form.destinos.push(p);
      this.msg = ''; this.pintar();
    } else if (acao === 'iniciar') {
      if (this.ocupado) return;
      this.ocupado = true; this.msg = ''; this.pintar();
      // Vários arquivos soltos são copiados juntos numa pasta: com o nome do job ou, sem ele, o da pasta de onde vieram.
      const f = this.form, r = await api.post('/orbit/offload/comecar', { ...f, lote: f.nome.trim() ? '' : this.nomeDe(f.pai) });
      this.ocupado = false;
      if (r && r.valor) {
        // O próximo cartão do mesmo job já vem com o projeto e o destino preenchidos; o rolo é sempre novo.
        this.ultimo = { numero: f.numero, nome: f.nome, destinos: [...f.destinos] };
        this.inicio = Date.now(); this.solto = false;
        this.seguir(r.valor.job);
        await this.refresh(); this.carregar();
      } else { this.msg = (r && r.erro) || 'O Orbit não conseguiu falar com o Offload.'; this.pintar(); }
    } else if (acao === 'seguir') this.seguir(b.dataset.job);
    else if (acao === 'novo') { this.solto = true; this.novo(); }
    else if (acao === 'ejetar') {
      b.disabled = true;
      const r = await api.post('/orbit/offload/ejetar', { origem });
      this.aviso = r && r.valor ? (r.valor.aviso || '') : (r && r.erro) || 'O Orbit não conseguiu falar com o Offload.';
      this.avisoDe = origem;
      await this.carregar();
    } else if (acao === 'relatorio') api.fileOpen(b.dataset.arquivo);
    else if (acao === 'mostrar') api.fileShow(b.dataset.arquivo);
    else if (acao === 'baixar') { if (this.data?.baixar) api.openUrl(this.data.baixar); }
    else if (acao === 'abrir') {
      // Pede ao Orbit para abrir o Offload e espera ele responder (leva alguns segundos para subir).
      this.abrindo = true; this.pintar();
      await api.post('/orbit/offload/abrir', {});
      for (let i = 0; i < 15 && !this.data?.aberto; i++) { await new Promise((r) => setTimeout(r, 1500)); await this.refresh(); }
      this.abrindo = false; this.pintar();
      if (this.data?.ligado) await this.carregar();
    } else if (acao === 'atualizar') {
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
  nomeDoJob(j) { return [j.rolo, j.nome].filter(Boolean).join(' · ') || j.origem; },
  // Como a cópia terminou: [texto, cor, ícone].
  desfecho(j) {
    if (j.estado === 'cancelled') return ['Cópia cancelada', 'var(--dim)', 'x'];
    if (j.estado !== 'done') return ['A cópia parou com erro', 'var(--bad)', 'alert'];
    if (j.falhas) return [`Terminou com ${j.falhas} falha${j.falhas > 1 ? 's' : ''}`, 'var(--bad)', 'alert'];
    return j.avisos.length ? ['Copiado, com avisos', 'var(--warn)', 'alert'] : ['Copiado e conferido', 'var(--ok)', 'check'];
  },
  // Só troca o conteúdo quando ele muda: a aba se atualiza a cada 4 s e não pode tirar o cursor de quem digita.
  por(sel, html, chave = html) {
    const el = this.view.querySelector(sel);
    if (el._chave === chave) return;
    el._chave = chave; el.innerHTML = html;
  },
  // Um caminho comprido não cabe na linha: o nome da pasta em destaque e o caminho inteiro embaixo, apagado.
  pasta(caminho) {
    const nome = this.nomeDe(caminho);
    return `<div style="flex:1;min-width:0"><div class="ellipsis" style="font-weight:600">${esc(nome)}</div>${nome !== caminho ? `<div class="faint ellipsis">${esc(caminho)}</div>` : ''}</div>`;
  },
  rodape(esquerda, direita) { return `<div class="row" style="margin-top:10px">${esquerda}<span style="flex:1"></span>${direita}</div>`; },
  erro() { return this.msg ? `<div class="faint" style="color:var(--warn);padding:8px 4px 0">${esc(this.msg)}</div>` : ''; },

  pintar() {
    if (!this.view) return;
    const d = this.data;
    if (!d || !d.ligado) {
      this.por('#of-passos', ''); this.por('#of-corpo', '');
      this.por('#of-topo', d ? this.fora(d) : this.failed ? failNote('o Offload') : '<div class="skel" style="height:56px"></div>');
      return;
    }
    this.por('#of-topo', '');
    let j = this.jobId ? d.jobs.find((x) => x.id === this.jobId) : null;
    // A cópia acompanhada saiu da lista do Offload (virou o dia): volta ao começo. Logo depois de iniciar, espera ela aparecer.
    if (this.jobId && !j && Date.now() - (this.inicio || 0) > 15000) { this.jobId = ''; this.passo = 1; }
    if (j) this.passo = j.ativo ? 4 : 5;
    else if (this.jobId) this.passo = 4;
    else if (!this.form) this.passo = 1;
    this.por('#of-passos', this.trilha());
    const [html, chave] = this.jobId ? (j ? (j.ativo ? this.copiando(j) : this.conferencia(j)) : ['<div class="skel" style="height:96px"></div>'])
      : [this.p1, this.p2, this.p3, this.p4][this.passo - 1].call(this);
    this.por('#of-corpo', html, chave);
  },
  // O Offload diz o que falta: não instalado, fechado ou com o interruptor de controle desligado.
  fora(d) {
    const titulo = { ausente: 'Offload não instalado', sem_versao: 'Offload sem versão para ' + (d.sistema || 'este sistema'),
      fechado: 'Offload fechado', controle: 'Controle desligado no Offload', conexao: 'Conexão do Offload não encontrada' }[d.codigo];
    // Sem versão para este sistema não há o que tentar; não instalado ganha "Baixar" quando a casa disse de onde.
    const botoes = d.codigo === 'sem_versao' ? '' : (d.baixar ? '<button class="btn sm primary tint" data-of="baixar">Baixar</button>' : '') +
      (d.codigo === 'fechado' && d.pode_abrir ? `<button class="btn sm primary tint" data-of="abrir"${this.abrindo ? ' disabled' : ''}>${this.abrindo ? 'Abrindo' : 'Abrir'}</button>` : '') +
      `<button class="btn sm" data-of="atualizar"${this.procurando ? ' disabled' : ''}>${this.procurando ? 'Procurando' : 'Tentar de novo'}</button>`;
    return `<div class="card row"><span style="color:var(--dim);display:flex">${icon('download', 20)}</span>
      <div style="flex:1;min-width:0"><div class="title" style="font-size:13.5px">${titulo || 'Offload fora do ar'}</div><div class="faint">${esc(titulo ? (d.versao ? 'Versão ' + d.versao : '') : d.motivo)}</div></div>
      ${botoes}</div>`;
  },
  // Os cinco passos, com o atual em destaque. Antes de a cópia começar, os já feitos são botões: dá para voltar.
  trilha() {
    const livre = !this.jobId;
    return '<div class="steps">' + this.PASSOS.map((nome, i) => {
      const n = i + 1, feito = n < this.passo, volta = feito && livre;
      return `<${volta ? 'button' : 'div'} class="step${n === this.passo ? ' on' : feito ? ' done' : ''}"${volta ? ` data-of="passo" data-n="${n}"` : ''}>` +
        `<i>${feito ? icon('check', 13) : n}</i><span class="ellipsis">${nome}</span></${volta ? 'button' : 'div'}>`;
    }).join('') + '</div>';
  },
  secao(nome) { return `<div class="seclbl">${nome}</div>`; },
  linhaDoJob(j) {
    const [rotulo, cor] = j.ativo ? this.ESTADOS[j.estado] || [j.estado, 'var(--dim)'] : this.desfecho(j);
    return `<div class="item click" data-of="seguir" data-job="${esc(j.id)}"><span style="display:flex;color:${cor}">${icon(j.ativo ? 'download' : this.desfecho(j)[2], 16)}</span>
      <div style="flex:1;min-width:0"><div class="ellipsis" style="font-weight:600">${esc(this.nomeDoJob(j))}</div>
        ${j.ativo ? `<div class="bar" style="margin-top:6px"><i style="width:${j.pct}%"></i></div>` : `<div class="faint ellipsis">${esc(rotulo)}${j.arquivos ? ' · ' + esc(j.arquivos) + ' arquivos' : ''}</div>`}</div>
      ${j.ativo ? `<span class="chip">${j.pct}%</span>` : ''}<span style="display:flex;color:var(--faint)">${icon('right', 14)}</span></div>`;
  },

  // 1. Origem: de onde copiar. Cada disco abre a escolha entre tudo, uma pasta ou alguns arquivos dele.
  p1() {
    if (!this.cartoes) return ['<div class="skel" style="height:44px"></div>'];
    const d = this.data, ativos = d.jobs.filter((j) => j.ativo), prontos = d.jobs.filter((j) => !j.ativo);
    const cartoes = this.cartoes.filter((c) => c.removivel).map((c) => {
      const nome = c.nome || c.origem, sub = [c.nome ? c.origem : '', c.copiado ? `copiado em ${c.copiado.split('-').reverse().join('/')}` : ''].filter(Boolean).join(' · ');
      const aviso = this.avisoDe === c.origem && this.aviso ? `<div class="faint" style="color:var(--warn)">${esc(this.aviso)}</div>` : '';
      const aberto = !c.ocupado && this.aberto === c.origem, dados = ` data-origem="${esc(c.origem)}" data-rotulo="${esc(nome)}"`;
      return `<div class="item${c.ocupado ? '' : ' click'}${aberto ? ' sel' : ''}"${c.ocupado ? '' : ` data-of="cartao"${dados}`}>
        <span style="display:flex;color:var(--dim)">${icon('camera', 18)}</span>
        <div style="flex:1;min-width:0"><div class="ellipsis" style="font-weight:600">${esc(nome)}</div><div class="faint ellipsis">${esc(sub)}</div>${aviso}</div>
        ${c.ocupado ? '<span class="chip">Copiando</span>' : `<button class="btn sm" data-of="ejetar" data-origem="${esc(c.origem)}">Ejetar</button><span style="display:flex;color:var(--faint)">${icon(aberto ? 'down' : 'right', 14)}</span>`}</div>
        ${aberto ? `<div class="row" style="gap:6px;padding:2px 0 6px 40px"><button class="btn sm primary tint" data-of="tudo"${dados}>Tudo</button>
          <button class="btn sm" data-of="pasta"${dados}>Escolher pasta</button><button class="btn sm" data-of="arquivos"${dados}>Escolher arquivos</button></div>` : ''}`;
    }).join('');
    return [`<div class="seclbl first">Copiar de</div><div class="list">${cartoes || '<div class="empty" style="padding:14px 0">Nenhum cartão ou disco conectado.</div>'}
      <div class="item click" data-of="pasta"><span style="display:flex;color:var(--dim)">${icon('folder', 18)}</span><span style="flex:1;font-weight:600">Outra pasta</span><span style="display:flex;color:var(--faint)">${icon('right', 14)}</span></div>
      <div class="item click" data-of="arquivos"><span style="display:flex;color:var(--dim)">${icon('attach', 18)}</span><span style="flex:1;font-weight:600">Outros arquivos</span><span style="display:flex;color:var(--faint)">${icon('right', 14)}</span></div></div>
      ${ativos.length ? this.secao('Copiando agora') + `<div class="list">${ativos.map((j) => this.linhaDoJob(j)).join('')}</div>` : ''}
      ${prontos.length ? this.secao('Hoje') + `<div class="list">${prontos.map((j) => this.linhaDoJob(j)).join('')}</div>` : ''}`];
  },
  // 2. Projeto: de que job é o cartão.
  p2() {
    const f = this.form, campo = (k, rotulo, estilo, dica = '') => `<label style="${estilo};min-width:0"><div class="flabel">${rotulo}</div>
      <input class="input" data-campo="${k}" value="${esc(f[k])}" placeholder="${dica}" spellcheck="false" style="width:100%"></label>`;
    return [`<div class="card row" style="align-items:flex-end;padding:14px">${campo('numero', 'Número do job', 'flex:0 0 130px')}${campo('nome', 'Nome do job', 'flex:1')}${campo('rolo', 'Rolo', 'flex:0 0 110px', 'Automático')}</div>
      ${this.rodape('<button class="btn" data-of="voltar">Voltar</button>', '<button class="btn primary tint" data-of="seguinte">Continuar</button>')}`, 'p2|' + f.origem];
  },
  // 3. Destino: para onde copiar (um ou mais).
  p3() {
    const f = this.form, lista = [...(this.destinos || [])];
    for (const p of this.outros) if (!lista.some((x) => x.caminho === p)) lista.push({ caminho: p });
    const itens = lista.map((x) => {
      const on = f.destinos.includes(x.caminho);
      return `<div class="item click${on ? ' sel' : ''}" data-of="destino" data-caminho="${esc(x.caminho)}">
        <span class="tick${on ? ' on' : ''}">${icon('check', 11)}</span>${this.pasta(x.caminho)}
        ${x.livre_gb != null ? `<span class="faint" style="white-space:nowrap">${x.livre_gb} GB livres</span>` : ''}</div>`;
    }).join('');
    return [`<div class="seclbl first">Copiar para</div><div class="list">${itens}
      <div class="item click" data-of="outro-destino"><span style="display:flex;color:var(--dim)">${icon('folderPlus', 18)}</span><span style="flex:1;font-weight:600">${itens ? 'Outra pasta' : 'Escolher pasta'}</span><span style="display:flex;color:var(--faint)">${icon('right', 14)}</span></div></div>
      ${this.erro()}${this.rodape('<button class="btn" data-of="voltar">Voltar</button>', `<button class="btn primary tint" data-of="seguinte"${f.destinos.length ? '' : ' disabled'}>Continuar</button>`)}`];
  },
  // 4. Cópia: confere o que foi escolhido e começa.
  p4() {
    const f = this.form, linha = (rotulo, valor) => `<span>${rotulo}</span><div class="ellipsis">${valor}</div>`;
    const lugar = (caminho, nome) => `<b>${esc(nome || caminho.split(/[\\/]/).filter(Boolean).pop() || caminho)}</b> <span class="faint">${esc(caminho)}</span>`;
    return [`<div class="card kv">
        ${f.arquivos.length ? linha('Origem', lugar(f.pai, f.rotulo)) + f.arquivos.slice(0, 4).map((a) => linha('', esc(this.nomeDe(a)))).join('') +
          (f.arquivos.length > 4 ? linha('', `<span class="faint">e mais ${f.arquivos.length - 4}</span>`) : '') : linha('Origem', lugar(f.origem, f.rotulo))}
        ${linha('Projeto', `<b>${esc([f.numero, f.nome].filter((x) => x.trim()).join(' ')) || '<span class="faint">Sem nome</span>'}</b>`)}
        ${linha('Rolo', f.rolo.trim() ? `<b>${esc(f.rolo)}</b>` : '<span class="faint">Automático</span>')}
        ${f.destinos.map((p, i) => linha(i ? '' : 'Destino', lugar(p))).join('')}</div>
      ${this.erro()}${this.rodape(`<button class="btn" data-of="voltar"${this.ocupado ? ' disabled' : ''}>Voltar</button>`,
        `<button class="btn primary tint" data-of="iniciar"${this.ocupado ? ' disabled' : ''}>${this.ocupado ? '<i class="spin"></i> Preparando' : 'Iniciar cópia'}</button>`)}`];
  },
  // 4, com a cópia rodando.
  copiando(j) {
    const [rotulo] = this.ESTADOS[j.estado] || [j.estado];
    const detalhes = [rotulo, j.arquivos && `${j.arquivos} arquivos`, j.velocidade ? `${j.velocidade} MB/s` : '', this.falta(j.restante)].filter(Boolean).join(' · ');
    return [`<div class="card hero" style="padding:16px">
        <div class="row"><span class="mark">${icon('download', 22)}</span>
          <div style="flex:1;min-width:0"><div class="title ellipsis">${esc(this.nomeDoJob(j))}</div><div class="faint ellipsis">${esc(detalhes)}</div></div>
          <div class="big">${j.pct}%</div></div>
        <div class="bar" style="margin:14px 0 8px;height:8px;border-radius:4px"><i style="width:${j.pct}%"></i></div>
        <div class="faint ellipsis">${esc(j.atual) || '&nbsp;'}</div></div>
      ${this.rodape('', '<button class="btn" data-of="novo">Outra cópia</button>')}`];
  },
  // 5. Conferência: como terminou, o relatório e a saída do cartão.
  conferencia(j) {
    const [texto, cor, ic] = this.desfecho(j);
    const conectado = (this.cartoes || []).some((c) => c.origem === j.origem && c.removivel && !c.ocupado);
    const avisos = [...j.avisos, this.aviso && this.avisoDe === j.origem ? this.aviso : ''].filter(Boolean)
      .map((a) => `<div class="faint" style="color:var(--warn);margin-top:8px">${esc(a)}</div>`).join('');
    return [`<div class="card hero" style="padding:16px;--tint:${cor}">
        <div class="row"><span class="mark">${icon(ic, 24)}</span>
          <div style="flex:1;min-width:0"><div class="title">${texto}</div>
            <div class="faint ellipsis">${esc([this.nomeDoJob(j), j.arquivos && `${j.arquivos} arquivos`].filter(Boolean).join(' · '))}</div></div></div>${avisos}</div>
      ${this.rodape((j.pdf ? `<button class="btn" data-of="relatorio" data-arquivo="${esc(j.pdf)}">Relatório</button><button class="btn" data-of="mostrar" data-arquivo="${esc(j.pdf)}">Abrir pasta</button>` : '') +
        (conectado ? `<button class="btn" data-of="ejetar" data-origem="${esc(j.origem)}">Ejetar</button>` : ''),
        '<button class="btn primary tint" data-of="novo">Nova cópia</button>')}`];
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
