// Monday: um board no jeito do Monday, com os vídeos em aberto do quadro geral de jobs (o macro) e a etapa de cada um
// na ilha de edição (o micro, um quadro só da ilha). Como no Monday, a tarefa principal fica em cima e a setinha abre
// os subitens dela. As células são editáveis (Etapa, Status e Editor). O ▶, no fim do nome, começa um vídeo (um vídeo
// atual por pessoa: Começar / Pausar / Pronta para revisar). Ao lado aparece o DaVinci de quem está no vídeo, vindo do
// status da equipe. As regras moram no bot (friday/monday.py).
Orbit.register({
  id: 'monday',
  panel: { width: 860, height: 620 },
  data: null, tab: 'meus', q: '', pop: null, busy: null, note: '', closed: new Set(), tree: new Map(), drawn: 0,
  PAGES: { media: 'Media', cut: 'Cut', edit: 'Edit', fusion: 'Fusion', color: 'Color', fairlight: 'Fairlight', deliver: 'Deliver' },
  CORES: ['#579bfc', '#a25ddc', '#00c875', '#fdab3d', '#e2445c', '#66ccff', '#ff158a', '#9cd326', '#ffcb00', '#784bd1'],
  async refresh(fresh) {
    const r = await api.get('/orbit/monday' + (fresh ? '?novo=1' : ''));
    this.failed = !r;
    if (r) this.data = r;
    this.render();
  },
  mount(view) {
    this.view = view;
    view.addEventListener('click', (e) => this.click(e));
    view.addEventListener('input', (e) => { if (e.target.id === 'm-q') { this.q = e.target.value; this.pop = null; this.render(); } });
    view.addEventListener('keydown', (e) => { if (e.key === 'Escape' && this.pop) { this.pop = null; this.render(); e.stopPropagation(); } });
    // Rolar a lista fecha o seletor (menos a rolagem que o próprio redesenho devolve ao lugar).
    view.addEventListener('scroll', (e) => { if (this.pop && Date.now() - this.drawn > 250 && e.target.classList && e.target.classList.contains('mrows')) { this.pop = null; this.render(); } }, true);
    this.render();
  },
  // Só pergunta ao Monday com a aba aberta (o bot ainda segura a resposta por alguns segundos).
  show() { clearInterval(this.timer); this.refresh(); this.timer = setInterval(() => { if (!this.busy && !this.pop) this.refresh(); }, 20000); },
  hide() { clearInterval(this.timer); this.pop = null; },
  onEvent(ev) { if (ev.type === 'monday' && this.view && this.view.classList.contains('on') && !this.busy && !this.pop) this.refresh(); },
  async act(acao, body, job, fica) {
    this.busy = job || acao; this.note = ''; if (!fica) this.pop = null; this.render();
    const r = await api.post('/orbit/monday/' + acao, body);
    this.busy = null;
    if (!r) this.note = 'O assistente não respondeu.';
    else if (r.erro) this.note = r.erro;
    else if (r.valor && r.valor.aviso) this.note = r.valor.aviso;
    await this.refresh();
  },
  click(e) {
    const t = (sel) => e.target.closest(sel);
    const d = this.data;
    let el;
    if (t('[data-config]')) return Orbit.openConfig('monday');
    if ((el = t('[data-tab]'))) { this.tab = el.dataset.tab; this.pop = null; return this.render(); }
    if (t('[data-fresh]')) return this.refresh(true);
    if ((el = t('[data-open]'))) return api.openUrl(el.dataset.open);
    if ((el = t('[data-grp]'))) { this.closed.has(el.dataset.grp) ? this.closed.delete(el.dataset.grp) : this.closed.add(el.dataset.grp); this.pop = null; return this.render(); }
    if ((el = t('[data-tree]'))) { this.tree.set(el.dataset.tree, el.dataset.now !== '1'); this.pop = null; return this.render(); }
    if ((el = t('[data-go]'))) return d.atual && d.atual.id === el.dataset.go ? this.act('pausar', {}, el.dataset.go) : this.act('comecar', { job: el.dataset.go }, el.dataset.go);
    if (t('[data-pause]')) return this.act('pausar', {}, d.atual && d.atual.id);
    if ((el = t('[data-ready]'))) return this.act('pronta', { job: el.dataset.ready }, el.dataset.ready);
    if ((el = t('[data-set]'))) return this.act('etapa', { job: this.pop.job, etapa: el.dataset.set }, this.pop.job);
    if ((el = t('[data-st]'))) return this.act('status', { job: this.pop.job, status: el.dataset.st }, this.pop.job);
    if ((el = t('[data-who]'))) return this.busy ? null : this.act(el.dataset.on === '1' ? 'tirar' : 'atribuir', { job: this.pop.job, pessoa: el.dataset.who }, this.pop.job, true);
    if ((el = t('[data-pop]'))) {
      const same = this.pop && this.pop.job === el.dataset.job && this.pop.kind === el.dataset.pop;
      this.pop = same ? null : { job: el.dataset.job, kind: el.dataset.pop, at: el.dataset.at || '' };
      return this.render();
    }
    if (this.pop && !t('.mpop')) { this.pop = null; this.render(); }
  },
  ago(sec) {
    if (sec < 90) return 'agora';
    if (sec < 3600) return `há ${Math.round(sec / 60)} min`;
    if (sec < 86400) return `há ${Math.floor(sec / 3600)} h`;
    return `há ${Math.floor(sec / 86400)} d`;
  },
  day(iso) { return iso ? iso.slice(8, 10) + '/' + iso.slice(5, 7) : ''; },
  cor(nome) { return ((this.data.etapas || []).find((x) => x.nome === nome) || {}).cor || '#808080'; },
  corGrupo(nome) { let h = 0; for (const ch of nome) h = (h * 31 + ch.charCodeAt(0)) >>> 0; return this.CORES[h % this.CORES.length]; },
  norm(s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); },
  // As linhas da visão escolhida. Na "Ilha" entram também os vídeos que a ilha pegou e já saíram dos jobs em aberto.
  rows() {
    const d = this.data;
    let lista;
    if (this.tab === 'ilha') {
      const porId = new Map(d.jobs.map((j) => [j.id, j]));
      lista = d.ilhaItens.filter((i) => i.etapa !== 'Aprovado').map((i) => porId.get(i.job) || {
        id: i.job, nome: i.nome, url: i.url, linha: i.url, cliente: (i.projeto || '').split(' › ')[0], caminho: (i.projeto || '').split(' › ').slice(1),
        status: null, prazo: '', pos: [], posNomes: [], etapa: i.etapa, editores: i.editores, editoresNomes: i.editoresNomes, fora: true });
    } else {
      // O vídeo com o seletor aberto fica na lista até fechar, mesmo que deixe de ser "meu" ou "sem editor" no meio.
      const aberto = this.pop && this.pop.job;
      lista = d.jobs.filter((j) => this.tab === 'todos' || j.id === aberto || (this.tab === 'fila' ? j.livre : j.meu));
    }
    const q = this.norm(this.q).trim();
    if (q) lista = lista.filter((j) => this.norm([j.nome, j.cliente, ...j.caminho, ...j.posNomes, ...(j.editoresNomes || []), j.etapa, j.status && j.status.nome].join(' ')).includes(q));
    return lista;
  },
  // Agrupa como o Monday: por cliente. Na visão da ilha, por pessoa: o que cada um está fazendo (um vídeo com dois
  // editores aparece nos dois), com o vídeo de agora em cima e o resto na ordem do trabalho.
  groups(lista) {
    const d = this.data, mapa = new Map();
    const por = (chave, j) => { if (!mapa.has(chave)) mapa.set(chave, []); mapa.get(chave).push(j); };
    if (this.tab !== 'ilha') {
      for (const j of lista) por(j.cliente || 'Sem cliente', j);
      return [...mapa].map(([nome, itens]) => ({ nome, itens, cor: this.corGrupo(nome) }));
    }
    const ordem = d.etapas.map((x) => x.nome), nomes = new Map();
    for (const j of lista) {
      if (!j.editores.length) por('', j);
      j.editores.forEach((id, i) => { por(id, j); nomes.set(id, (j.editoresNomes || [])[i] || '?'); });
    }
    const grupos = [...mapa].map(([id, itens]) => {
      const g = d.gente[id], agora = g && g.job, eu = d.eu && d.eu.id === id;
      itens.sort((a, b) => (b.id === agora) - (a.id === agora) || ordem.indexOf(a.etapa) - ordem.indexOf(b.etapa));
      const nome = !id ? 'Sem editor' : (g ? g.sigla + ' · ' : '') + nomes.get(id).split(' ')[0] + (eu ? ' (você)' : '');
      const atual = agora && itens.find((j) => j.id === agora);
      const nota = !id ? '' : atual ? 'agora: ' + atual.nome : g && g.online ? 'sem vídeo em andamento' : g ? 'Orbit fechado' : '';
      return { nome, itens, nota, cor: id ? this.corGrupo(id) : '#808080', ordem: !id ? 2 : eu ? 0 : 1 };
    });
    return grupos.sort((a, b) => a.ordem - b.ordem || a.nome.localeCompare(b.nome));
  },
  // Quem está no vídeo: a sigla da equipe quando o Orbit da pessoa publicou o Monday dela; senão, o primeiro nome.
  who(j) {
    const d = this.data;
    if (j.editores.length) return j.editores.map((id, i) => {
      const g = d.gente[id];
      return `<span class="team-id sm${(g && g.eu) || (d.eu && d.eu.id === id) ? ' me' : ''}">${esc(g ? g.sigla : ((j.editoresNomes || [])[i] || '?').split(' ')[0])}</span>`;
    }).join('');
    return j.posNomes.length ? `<span class="mpos ellipsis">${esc(j.posNomes.map((n) => n.split(' ')[0]).join(', '))}</span>` : '<span class="mplus">+</span>';
  },
  // O DaVinci de quem disse estar neste vídeo. (Não pode se chamar `live`: esse nome é o gancho que a ilha fechada
  // chama em todo módulo para saber o que mostrar.)
  aoVivo(j) {
    const d = this.data, out = [];
    for (const id of j.editores) {
      const g = d.gente[id];
      if (!g || !g.online || g.job !== j.id || !g.davinci || !g.davinci.aberto) continue;
      const dv = g.davinci;
      const que = dv.renderizando ? 'renderizando' + (dv.render ? ' ' + dv.render.progresso + '%' : '') : (this.PAGES[dv.pagina] || 'DaVinci');
      out.push(`${esc(g.sigla)} no ${que} · ${this.ago(d.agora - g.desde)}`);
    }
    return out.length ? `<span class="mlive">${icon('film', 12)}${out.join(' · ')}</span>` : '';
  },
  // Os vídeos de um grupo viram árvore: a tarefa principal em cima, os subitens embaixo (em quantos níveis houver).
  nest(itens) {
    const raiz = [], nos = new Map();
    for (const j of itens) {
      let nivel = raiz, chave = '';
      for (const p of j.pais || []) {
        chave += '/' + p.id;
        let no = nos.get(chave);
        if (!no) { no = { no: chave, nome: p.nome, filhos: [], folhas: [] }; nos.set(chave, no); nivel.push(no); }
        no.folhas.push(j);
        nivel = no.filhos;
      }
      nivel.push(j);
    }
    return raiz;
  },
  // Fechada, como no Monday. Abre sozinha na busca e onde está o vídeo em que alguém trabalha agora.
  isOpen(no) {
    if (this.tree.has(no.no)) return this.tree.get(no.no);
    const d = this.data, agora = new Set(Object.values(d.gente).map((g) => g.job));
    if (d.atual) agora.add(d.atual.id);
    return !!this.q.trim() || no.folhas.some((j) => agora.has(j.id));
  },
  // A linha da tarefa principal: a setinha, quantos subitens e o resumo deles (quem, etapas, status e o prazo mais perto).
  parent(no, cor, nivel, aberto) {
    const d = this.data, hoje = new Date(d.agora * 1000).toISOString().slice(0, 10), n = no.folhas.length;
    const barra = (pega, oQue) => {
      const m = new Map();
      for (const j of no.folhas) { const x = pega(j); if (x) m.set(x.nome, { ...x, n: ((m.get(x.nome) || {}).n || 0) + 1 }); }
      if (!m.size) return '<span class="mcell fill none ro"></span>';
      const partes = [...m.values()];
      return `<span class="mcell mbat" title="${esc(oQue + ': ' + partes.map((x) => x.n + ' ' + x.nome).join(' · '))}">${partes.map((x) => `<i style="flex:${x.n};background:${x.cor}"></i>`).join('')}</span>`;
    };
    const quem = new Map();
    for (const j of no.folhas) j.editores.forEach((id, i) => quem.set(id, (d.gente[id] || {}).sigla || ((j.editoresNomes || [])[i] || '?').split(' ')[0]));
    const pos = new Set(no.folhas.flatMap((j) => (j.editores.length ? [] : j.posNomes.map((x) => x.split(' ')[0]))));
    const chips = [...quem].slice(0, 3).map(([id, x]) => `<span class="team-id sm${d.eu && d.eu.id === id ? ' me' : ''}">${esc(x)}</span>`).join('') + (quem.size > 3 ? `<span class="mpos">+${quem.size - 3}</span>` : '')
      + (!quem.size && pos.size ? `<span class="mpos ellipsis">${esc([...pos].join(', '))}</span>` : '');
    const prazo = no.folhas.map((j) => j.prazo).filter(Boolean).sort()[0] || '';
    const mexe = `data-tree="${esc(no.no)}" data-now="${aberto ? 1 : 0}" title="${aberto ? 'Fechar os subitens' : `Abrir ${n === 1 ? 'o subitem' : 'os ' + n + ' subitens'}`}"`;
    return `<div class="mrow mpai${aberto ? '' : ' shut'}" style="--g:${cor}">
      <button class="mcell go mtree" ${mexe}>${icon('down', 12)}</button>
      <button class="mcell name" ${mexe} style="padding-left:${6 + nivel * 16}px"><b class="ellipsis">${esc(no.nome)}</b><i class="mcount">${n}</i></button>
      <span class="mcell who" style="cursor:default">${chips}</span>
      ${barra((j) => j.etapa && { nome: j.etapa, cor: this.cor(j.etapa) }, 'Etapa na ilha')}${barra((j) => j.status, 'Status no quadro geral')}
      <span class="mcell date${prazo && prazo < hoje ? ' late' : ''}" title="O prazo mais próximo dos subitens">${prazo ? this.day(prazo) : ''}</span></div>`;
  },
  row(j, cor, nivel = 0) {
    const d = this.data, hoje = new Date(d.agora * 1000).toISOString().slice(0, 10);
    const cur = d.atual && d.atual.id === j.id, id = esc(j.id);
    const go = this.busy === j.id ? '<span class="spin" style="width:14px;height:14px"></span>'
      : `<button class="mgo${cur ? ' on' : ''}" data-go="${id}" title="${cur ? 'Você está nesta tarefa. Clique para pausar' : 'Começar tarefa'}">${icon(cur ? 'pause' : 'play', 12)}</button>`;
    const sel = (kind) => (this.pop && this.pop.job === j.id && this.pop.kind === kind && !this.pop.at ? ' sel' : '');
    const etapa = j.etapa
      ? `<button class="mcell fill${sel('etapa')}" data-pop="etapa" data-job="${id}" style="--c:${this.cor(j.etapa)}" title="Etapa na ilha: clique para trocar">${esc(j.etapa)}</button>`
      : `<button class="mcell fill none${sel('etapa')}" data-pop="etapa" data-job="${id}" title="Pôr este vídeo no quadro da ilha"></button>`;
    const status = j.status
      ? `<button class="mcell fill${sel('status')}" data-pop="status" data-job="${id}" style="--c:${j.status.cor}" title="Status no quadro geral: clique para trocar">${esc(j.status.nome)}</button>`
      : `<span class="mcell fill none ro" title="${j.fora ? 'Este vídeo já saiu dos jobs em aberto do quadro geral' : 'Sem status no quadro geral'}">${j.fora ? 'fechado' : ''}</span>`;
    const tarde = j.prazo && j.prazo < hoje;
    // Dentro da árvore o caminho já está à vista; fora dela (vídeo que só existe no quadro da ilha) vai escrito.
    const sub = this.aoVivo(j) || (!nivel && j.caminho.length ? `<span class="msub ellipsis">${esc(j.caminho.join(' › '))}</span>` : '');
    return `<div class="mrow${cur ? ' cur' : ''}${nivel ? ' msubrow' : ''}" style="--g:${cor}">
      <span class="mcell go"></span>
      <span class="mcell name" style="padding-left:${6 + nivel * 16}px"><span class="mname ellipsis" data-open="${esc(j.url)}" title="Abrir no Monday">${esc(j.nome)}</span>${sub}${go}</span>
      <button class="mcell who${sel('editor')}" data-pop="editor" data-job="${id}" title="Quem está neste vídeo">${this.who(j)}</button>
      ${etapa}${status}
      <span class="mcell date${tarde ? ' late' : ''}" title="Deadline no quadro geral">${j.prazo ? this.day(j.prazo) : ''}</span></div>`;
  },
  branch(itens, cor, nivel) {
    return itens.map((x) => {
      if (!x.filhos) return this.row(x, cor, nivel);
      const aberto = this.isOpen(x);
      return this.parent(x, cor, nivel, aberto) + (aberto ? this.branch(x.filhos, cor, nivel + 1) : '');
    }).join('');
  },
  board(lista) {
    return this.groups(lista).map((g) => {
      const fechado = this.closed.has(this.tab + '/' + g.nome);
      return `<button class="mgrp${fechado ? ' shut' : ''}" data-grp="${esc(this.tab + '/' + g.nome)}" style="--g:${g.cor}">${icon('down', 12)}<b class="ellipsis">${esc(g.nome)}</b><i>${g.itens.length}</i>${g.nota ? `<em class="ellipsis">${esc(g.nota)}</em>` : ''}</button>
        ${fechado ? '' : this.branch(this.nest(g.itens), g.cor, 0)}`;
    }).join('');
  },
  // O que abre ao clicar numa célula (como o seletor do Monday).
  popover() {
    const d = this.data, p = this.pop;
    const j = d.jobs.find((x) => x.id === p.job) || this.rows().find((x) => x.id === p.job)
      || (d.atual && d.atual.id === p.job ? { id: p.job, etapa: d.atual.etapa, editores: [], editoresNomes: [], pos: [], posNomes: [] } : null);
    if (!j) return '';
    const opt = (attr, x, cur) => `<button class="mopt${cur ? ' cur' : ''}" ${attr}="${esc(x.nome)}" style="--c:${x.cor}">${esc(x.nome)}</button>`;
    let corpo;
    if (p.kind === 'etapa') {
      corpo = d.ilha ? `<div class="mopts">${d.etapas.map((x) => opt('data-set', x, x.nome === j.etapa)).join('')}</div>`
        : `<div class="faint">Ainda não há um quadro da ilha.</div><button class="btn" data-config style="margin-top:8px">Criar em Configurações</button>`;
    } else if (p.kind === 'status') {
      corpo = `<div class="mopts">${d.statusOpcoes.map((x) => opt('data-st', x, j.status && x.nome === j.status.nome)).join('')}</div>`;
    } else {
      // Quem cuida do vídeo: todos os editores (a lista vem do bot) e quem mais já estiver nele. Clicar põe ou tira,
      // quantos quiser; o seletor fica aberto para mexer em mais de um.
      const eu = d.eu && d.eu.id, cur = d.atual && d.atual.id === j.id;
      const dentro = new Set([...j.editores, ...j.pos.filter((id) => !(d.deTodos || []).includes(id))]);
      const gente = new Map((d.editores || []).map((p) => [p.id, p.nome]));
      j.editores.forEach((id, i) => { if (!gente.has(id)) gente.set(id, (j.editoresNomes || [])[i] || '?'); });
      j.pos.forEach((id, i) => { if (dentro.has(id) && !gente.has(id)) gente.set(id, j.posNomes[i] || '?'); });
      const rotulo = (id, nome) => (id === eu ? 'Você' : d.gente[id] ? d.gente[id].sigla + ' · ' + nome.split(' ')[0] : nome.split(' ').slice(0, 2).join(' '));
      const ordem = [...gente].sort((x, y) => (y[0] === eu) - (x[0] === eu));
      const chips = ordem.map(([id, nome]) => `<button class="mchip${dentro.has(id) ? ' on' : ''}" data-who="${esc(id)}" data-on="${dentro.has(id) ? 1 : 0}" title="${dentro.has(id) ? 'Tirar deste vídeo' : 'Pôr neste vídeo'}">${dentro.has(id) ? icon('check', 11) : ''}${esc(rotulo(id, nome))}</button>`).join('');
      corpo = !d.ilha ? `<div class="faint" style="max-width:230px">Falta o quadro da ilha para escolher quem edita.</div><button class="btn" data-config style="margin-top:8px">Criar em Configurações</button>`
        : `<button class="btn sm${cur ? '' : ' primary'}" data-go="${esc(j.id)}">${icon(cur ? 'pause' : 'play', 11)}${cur ? 'Pausar' : 'Começar tarefa'}</button>
          <div class="faint" style="font-size:11px;margin:10px 0 5px">Quem edita · clique para pôr ou tirar</div>
          <div class="mwho${this.busy ? ' wait' : ''}">${chips}</div>`;
    }
    return `<div class="mpop" style="visibility:hidden">${corpo}</div>`;
  },
  // Põe o seletor debaixo da célula clicada (ou em cima, se não couber).
  place() {
    const pop = this.view.querySelector('.mpop'), wrap = this.view.querySelector('.mwrap');
    if (!pop || !wrap) return;
    const p = this.pop;
    const alvo = [...this.view.querySelectorAll(`[data-pop="${p.kind}"]`)].find((el) => el.dataset.job === p.job && (el.dataset.at || '') === p.at);
    if (!alvo) { this.pop = null; pop.remove(); return; }
    const a = alvo.getBoundingClientRect(), w = wrap.getBoundingClientRect();
    const x = Math.max(4, Math.min(a.left - w.left + a.width / 2 - pop.offsetWidth / 2, w.width - pop.offsetWidth - 4));
    let y = a.bottom - w.top + 5;
    if (y + pop.offsetHeight > w.height - 4) y = Math.max(4, a.top - w.top - pop.offsetHeight - 5);
    pop.style.left = x + 'px'; pop.style.top = y + 'px'; pop.style.visibility = '';
  },
  // O vídeo atual, com os gestos de tarefa.
  agora() {
    const d = this.data, a = d.atual;
    if (!d.ilha) return `<div class="magora off"><span class="faint">Falta o quadro da ilha para marcar etapas e começar vídeos.</span><span style="flex:1"></span><button class="btn sm" data-config>Criar em Configurações</button></div>`;
    if (!a) return `<div class="magora off"><span class="faint">Nenhum vídeo em andamento. Aperte ▶ num vídeo para começar${d.auto ? ' (a etapa segue o DaVinci)' : ''}.</span></div>`;
    const sel = this.pop && this.pop.at === 'agora' ? ' sel' : '';
    return `<div class="magora"><span class="mdot"></span>
      <div style="flex:1;min-width:0" class="ellipsis"><b>${esc(a.nome)}</b>${a.cliente ? ` <span class="faint">${esc(a.cliente)}</span>` : ''}${d.auto ? ' <span class="faint">· seguindo o DaVinci</span>' : ''}</div>
      ${a.etapa ? `<button class="mcell fill pill${sel}" data-pop="etapa" data-at="agora" data-job="${esc(a.id)}" style="--c:${this.cor(a.etapa)}" title="Trocar a etapa">${esc(a.etapa)}</button>` : ''}
      <button class="btn sm" data-pause title="Parar sem mudar a etapa">${icon('pause', 11)}Pausar</button>
      <button class="btn sm primary" data-ready="${esc(a.id)}" title="A etapa vira Revisão interna">${icon('check', 12)}Pronta para revisar</button></div>`;
  },
  render() {
    if (!this.view) return;
    const d = this.data;
    if (!d) { this.view.innerHTML = this.failed ? failNote('o Monday') : '<div class="list"><div class="skel" style="height:34px"></div><div class="skel" style="height:52px;opacity:.7"></div><div class="skel" style="height:52px;opacity:.5"></div></div>'; return; }
    if (!d.conectado) {
      this.view.innerHTML = `<div class="empty" style="padding:44px 30px"><div style="color:var(--dim);margin-bottom:10px">${icon('kanban', 30)}</div>
        <div class="title" style="color:var(--fg);margin-bottom:6px">Conecte o seu Monday</div>
        Os jobs da produtora e as etapas da ilha aparecem aqui.<br>É um passo só: você conecta a sua conta e o Orbit acha os quadros da equipe.<br><br>
        <button class="btn primary tint" data-config>Conectar</button></div>`;
      return;
    }
    if (!d.geral) {
      this.view.innerHTML = `<div class="empty" style="padding:44px 30px">Falta dizer qual é o quadro geral de jobs.<br><br><button class="btn" data-config>Abrir Configurações</button></div>`;
      return;
    }
    const conta = { meus: d.jobs.filter((j) => j.meu).length, ilha: d.ilhaItens.filter((i) => i.etapa !== 'Aprovado').length, fila: d.jobs.filter((j) => j.livre).length, todos: d.jobs.length };
    const abas = [['meus', 'Meus', 'Vídeos em aberto com você'], ['ilha', 'Ilha', 'O que cada um da ilha está fazendo'], ['fila', 'Sem editor', 'Fila comum: ninguém pegou ainda'], ['todos', 'Todos', 'Todos os vídeos em aberto do quadro geral']];
    const lista = this.rows(), erro = this.note || d.erro;
    const vazio = this.q ? 'Nada com esse nome.' : { meus: 'Nenhum vídeo em aberto com você.<br>Em “Sem editor” ou “Todos” dá para começar um.', ilha: 'Ninguém pegou um vídeo ainda.<br>Aperte ▶ num vídeo para começar.', fila: 'Nenhum vídeo em aberto sem editor.', todos: 'Nenhum job em aberto no quadro geral.' }[this.tab];
    const antes = this.view.querySelector('.mrows'), rolagem = antes ? antes.scrollTop : 0;
    const busca = document.activeElement && document.activeElement.id === 'm-q' ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
    this.view.innerHTML = `<div class="mwrap">
      <div class="row" style="gap:8px;flex:none">
        <div class="mseg">${abas.map(([id, nome, dica]) => `<button data-tab="${id}" class="${this.tab === id ? 'on' : ''}" title="${dica}">${nome}<i>${conta[id]}</i></button>`).join('')}</div>
        <input id="m-q" class="input mq" placeholder="Buscar" value="${esc(this.q)}" spellcheck="false">
        <span class="faint ellipsis" style="font-size:11px;flex:none;max-width:90px" title="Conectado ao Monday como ${esc(d.eu.nome)}">${esc(d.eu.nome.split(' ')[0])}</span>
        <button class="btn round" data-fresh title="Atualizar agora" style="width:28px;height:28px;flex:none">${icon('refresh', 14)}</button>
        <button class="btn round" data-open="${esc((this.tab === 'ilha' && d.ilha && d.ilha.url) || d.geral.url)}" title="Abrir o quadro no Monday" style="width:28px;height:28px;flex:none">${icon('link', 14)}</button></div>
      ${this.agora()}
      ${erro ? `<div class="card faint" style="color:var(--warn);padding:8px 12px;flex:none">${esc(erro)}</div>` : ''}
      <div class="mhead"><span></span><span>Vídeo</span><span>Editor</span><span>Etapa</span><span>Status</span><span>Prazo</span></div>
      <div class="mrows">${lista.length ? this.board(lista) : `<div class="empty">${vazio}</div>`}</div>
      ${this.pop ? this.popover() : ''}</div>`;
    const rows = this.view.querySelector('.mrows');
    this.drawn = Date.now();
    if (rows) rows.scrollTop = rolagem;
    if (busca) { const q = this.view.querySelector('#m-q'); q.focus(); q.setSelectionRange(busca[0], busca[1]); }
    if (this.pop) this.place();
  },
});
