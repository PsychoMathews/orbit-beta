// Catálogo dos módulos do Orbit e configuração padrão. Usado pela ilha, pelas Configurações e pelo processo principal.
(function (root) {
  const MAC = typeof process !== 'undefined' && process.platform ? process.platform === 'darwin'
    : typeof navigator !== 'undefined' && /Mac/.test(navigator.userAgent);
  const MODULES = [
    { id: 'sexta', name: '%nome%', icon: 'spark', desc: 'Fale ou digite para a IA. Mostra quando ela ouve, pensa e fala.' },
    { id: 'midia', name: 'Música', icon: 'music', desc: 'O que está tocando em qualquer player (Spotify, YouTube, navegador), com controles.' },
    { id: 'som', name: 'Som', icon: 'volUp', desc: MAC ? 'Volume geral, saída de som, microfone e quais programas estão tocando.' : 'Volume geral e por programa (Spotify baixo, chamada alta), com mudo por app.' },
    { id: 'agenda', name: 'Agenda', icon: 'calendar', desc: 'Próximos eventos e o mês inteiro da sua agenda Google.' },
    { id: 'lembretes', name: 'Lembretes', icon: 'bell', desc: 'Lembretes pendentes que você pediu para %a%.' },
    { id: 'timer', name: 'Timer', icon: 'timer', desc: 'Timers e pomodoro. %A% também cria timers por voz.' },
    { id: 'sistema', name: 'Sistema', icon: 'cpu', desc: 'CPU, GPU, memória, temperatura e disco com gráficos.' },
    { id: 'windows', soWindows: true, name: 'Windows', icon: 'bolt', desc: 'Energia (manter acordado, quando dormir, desligar depois do render), faxina de espaço e alertas do sistema.' },
    { id: 'davinci', name: 'DaVinci', icon: 'film', desc: 'Projeto aberto e fila de render do DaVinci Resolve.' },
    { id: 'equipe', name: 'Equipe', icon: 'users', desc: 'O que o DaVinci de cada pessoa da equipe está fazendo agora: projeto, página e render. Cada Orbit publica o seu numa pasta do servidor (sigla em Configurações › Equipe).' },
    { id: 'monday', name: 'Monday', icon: 'kanban', desc: 'Os jobs em aberto do quadro geral do Monday e a etapa de cada vídeo na ilha de edição (editando, colorindo, enviado...), com o DaVinci de quem está em cada um. Cada pessoa conecta o próprio token em Configurações › Monday.' },
    { id: 'pastas', name: 'Pastas', icon: 'folderPlus', desc: 'Cria a estrutura padrão de pastas de um projeto novo no servidor, num SSD ou em outra pasta, com prévia do que vai nascer.' },
    { id: 'offload', opcional: true, name: 'Offload', icon: 'download', desc: 'Logagem de cartão pelo app Offload, que é instalado à parte: cartões conectados, cópia em andamento na pílula, aviso ao terminar e ejetar.' },
    { id: 'ia', name: 'IA', icon: 'gauge', desc: 'As IAs desta máquina, com o plano e os limites de cada uma, o uso por projeto no dia, no mês e no ano, e as skills da casa por setor para instalar.' },
    { id: 'arquivos', name: 'Arquivos', icon: 'folder', desc: 'Downloads em andamento e recentes, e a Prateleira: arraste arquivos para a ilha e solte em outro lugar depois.' },
    { id: 'prints', name: 'Prints', icon: 'camera', desc: 'Os prints que você tira aparecem aqui na hora. Arraste para o Claude, um chat ou uma pasta, ou copie a imagem.' },
    { id: 'clipboard', name: 'Área de transferência', icon: 'clip', desc: 'Histórico do que você copiou. Clique para copiar de novo.' },
    { id: 'notas', name: 'Notas', icon: 'note', desc: 'Bloco de notas rápido, salvo automaticamente.' },
    { id: 'avisos', name: 'Notificações', icon: 'inbox', desc: 'Reuniões que vão começar, novidades do Monday, lembretes e avisos %da%, com a contagem do que você ainda não viu.' },
  ].filter((m) => !(MAC && m.soWindows)); // no Mac ficam de fora os módulos que dependem de APIs do Windows (por enquanto)

  const DEFAULTS = {
    modules: { order: MODULES.map((m) => m.id), enabled: Object.fromEntries(MODULES.map((m) => [m.id, !m.opcional])) }, // `opcional`: plugin que depende de outro app; nasce desligado
    island: {
      expandOnHover: true, hoverDelay: 180, collapseDelay: 450, idleOpacity: 0.9,
      panelWidth: 660, offsetY: 8, liveMusic: true, liveTimer: true, sounds: true, theme: 'escuro', lite: false, compactPanel: false, layout: 'horizontal',
      easy: false, // Modo fácil: mostra os textos de ajuda (explicação de cada opção, dicas). Desligado, a tela fica só com os rótulos
      browser: '', // navegador dos links (id de orbit/navegador.js); vazio = padrão do sistema
      orbMode: 'grad', orbC1: '#2f7bff', orbC2: '#9b5cff', orbC3: '#ff6fb5',
    },
    friday: { speakTyped: false, claudeDone: true, resolveLicense: true, mic: '' },
    team: { id: '', name: '', folder: '', share: true }, // sigla e nome na equipe, pasta compartilhada (vazio = padrão) e se publica o status
    ia: { skills: '' }, // pasta das skills da casa (uma subpasta por setor), lida pela aba IA
    notif: { sound: true, monday: true }, // toque ao chegar notificação; novidades do Monday viram notificação
    clipboard: { max: 30 },
  };

  // Nome da assistente (vem do bot). Textos usam marcadores: %A% "A Luna", %a% "a Luna", %à% "à Luna", %da% "da Luna",
  // %nome% "Luna". Na ilha e nas Configurações um observador troca os marcadores em tudo que aparece na tela.
  const assist = { nome: 'Orbit', artigo: 'a' };
  const MARK = /%(A|a|à|da|nome)%/g;
  function names(s) {
    const o = assist.artigo === 'o', n = assist.nome;
    return s.replace(MARK, (_, k) => ({ A: (o ? 'O ' : 'A ') + n, a: (o ? 'o ' : 'a ') + n, 'à': (o ? 'ao ' : 'à ') + n, da: (o ? 'do ' : 'da ') + n, nome: n })[k]);
  }

  const api = { MODULES, DEFAULTS, names, assist };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else {
    root.ORBIT_CATALOG = api;
    root.MAC_UI = MAC; // textos com atalhos do Mac (⌘) em vez dos do Windows (Ctrl, Win)
    // Guarda o texto original (com marcadores) em cada nó, para refazer quando o nome chegar ou mudar.
    const ATTRS = ['placeholder', 'title', 'aria-label'];
    const raw = new WeakMap();
    const fixText = (t) => {
      const src = raw.get(t) ?? t.data;
      if (!src.includes('%')) return;
      MARK.lastIndex = 0;
      if (!MARK.test(src)) return;
      raw.set(t, src);
      const v = names(src);
      if (t.data !== v) t.data = v;
    };
    const fixEl = (el) => {
      for (const a of ATTRS) {
        const k = 'data-raw-' + a, v = el.getAttribute(k) ?? el.getAttribute(a);
        if (v && v.includes('%')) { el.setAttribute(k, v); el.setAttribute(a, names(v)); }
      }
    };
    const walk = (node) => {
      if (node.nodeType === 3) return fixText(node);
      if (node.nodeType !== 1) return;
      fixEl(node);
      const w = document.createTreeWalker(node, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
      for (let n = w.nextNode(); n; n = w.nextNode()) n.nodeType === 3 ? fixText(n) : fixEl(n);
    };
    const start = () => {
      walk(document.body);
      new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) walk(n); })
        .observe(document.body, { childList: true, subtree: true });
    };
    if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
    root.ORBIT_SET_ASSIST = (a) => {
      if (!a || (a.nome === assist.nome && a.artigo === assist.artigo)) return;
      Object.assign(assist, { nome: a.nome || 'Orbit', artigo: a.artigo === 'o' ? 'o' : 'a' });
      document.title = names(document.title);
      if (document.body) walk(document.body);
    };
  }
})(this);
