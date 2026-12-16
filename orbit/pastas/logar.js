// Aba "Logar cartão" dentro do Orbit: escolhe cartão, projeto e pasta do cartão, manda para a fila e acompanha.
// É a tela do app "Gerador de Pastas" (src/logar.ts), com o mínimo de mudança: em vez do Tauri, fala com o bot do
// Orbit pelas rotas /orbit/logar/*; o andamento da fila chega pela ilha, que repassa a este quadro
// `postMessage({ logagem: <estado da fila> })`; o seletor de pastas e o "abrir no Finder" são os do Orbit.
// Fica num bloco fechado porque divide a página com pastas.js (os dois têm `modo`, `previa`, `erro`...).
// Tem de ser carregado antes de pastas.js, que chama `Logar.iniciar()` ao ligar a tela.
window.Logar = (() => {
    const ponte = window.orbit;
    /** Chama o bot (`chamarEm` é o ajudante do início de pastas.js). Erro volta como texto. */
    const chamar = (acao, corpo) => chamarEm("/orbit/logar/", acao, corpo);
    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
    const gb = (b) => `${(b / 1e9).toFixed(2).replace(".", ",")} GB`;
    const curto = (p) => p.replace(/^\/Volumes\//, "").replace(/^\/+/, "").split("/").join(" › ");
    const nomeDe = (p) => p.split("/").filter(Boolean).pop() ?? p;
    const paiDe = (p) => p.split("/").slice(0, -1).join("/");
    // ---------- estado ----------
    let volumes = [];
    let projetos = [];
    /** A busca de projetos já respondeu (mesmo que vazia). */
    let projetosProntos = false;
    let trabalhos = [];
    let salvos = 0;
    const dispensados = new Set();
    /** Tamanho de cada cartão mandado para a fila (para a velocidade em MB/s). */
    const tamanhos = new Map();
    /** Erro de um botão da fila (ejetar, retomar…): aparece na própria fila, que fica no topo. */
    let erroFila = null;
    /** "Descartar" foi clicado uma vez: o segundo clique é que apaga os pedidos salvos. */
    let confirmarDescarte = false;
    let origem = null;
    /** Origem escolhida no Finder (pode estar fora dos discos externos): não é trocada sozinha. */
    let origemManual = false;
    let projeto = lerProjeto();
    let tipo = "Camera";
    let sug = null;
    /** Pasta do cartão escolhida no Finder (substitui a sugerida). */
    let manual = null;
    /** Destinos além do primeiro, um `<select>` cada: "disco:<volume>" ou "projeto:<caminho>" ("" = ainda não escolhido). */
    let extras = [];
    /** O caminho final de cada extra já escolhido (mesma pasta do primeiro destino, em outro lugar). */
    let destinosExtras = [];
    /** Operador marcado. */
    let opSel = "";
    /** O campo "+ Novo" operador está aberto. */
    let novoOp = false;
    /** O cartão foi escolhido à mão: não trocar sozinho pelo próximo cartão ainda não logado. */
    let origemFixa = false;
    let modo = lerModo();
    let previa = null;
    let erro = null;
    /** O segundo destino escolhido não consegue repetir o caminho do primeiro: o Logar fica travado. */
    let erroSegundo = null;
    /** Pedido indo para a fila (trava o botão contra clique duplo). */
    let enviando = false;
    /** Muda a cada alteração do formulário: resposta de uma consulta antiga é jogada fora. */
    let ger = 0;
    /** Como estava o disco do cartão quando o trabalho terminou, e a que horas. */
    const fimDe = new Map();
    /** Trabalhos cujo cartão já foi ejetado por aqui: o botão não volta. */
    const ejetados = new Set();
    /** O que o modo paranoico tem para trabalhar neste computador ({ffmpeg, ffprobe, sips}); null = ainda não perguntou. */
    let ferramentas = null;
    let ligado = false;
    /** Só Equilibrado e Paranoico ficam lembrados; o Rápido nunca. */
    function lerModo() {
        try {
            return localStorage.getItem("gerador.logar.modo") === "paranoico" ? "paranoico" : "equilibrado";
        }
        catch {
            return "equilibrado";
        }
    }
    function lerProjeto() {
        try {
            const p = JSON.parse(localStorage.getItem("gerador.logar.projeto") ?? "null");
            return p && typeof p.caminho === "string" && typeof p.nome === "string" ? p : null;
        }
        catch {
            return null;
        }
    }
    function salvarProjeto() {
        try {
            localStorage.setItem("gerador.logar.projeto", JSON.stringify(projeto));
        }
        catch { }
    }
    // Num evento são várias rodadas no mesmo projeto: tipo, operador e destinos ficam como estavam,
    // e os operadores cadastrados continuam na lista, mesmo fechando o painel ou o Orbit.
    function lerMapa(chave) {
        try {
            return JSON.parse(localStorage.getItem(chave) ?? "{}") ?? {};
        }
        catch {
            return {};
        }
    }
    function gravarMapa(chave, caminho, valor) {
        try {
            const m = lerMapa(chave);
            m[caminho] = valor;
            localStorage.setItem(chave, JSON.stringify(m));
        }
        catch { }
    }
    const cadastrados = () => {
        const v = projeto ? lerMapa("gerador.logar.operadores")[projeto.caminho] : null;
        return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
    };
    function salvarSessao() {
        if (projeto)
            gravarMapa("gerador.logar.sessao", projeto.caminho, { tipo, operador: opSel, extras: extras.filter(Boolean) });
    }
    function aplicarSessao() {
        const x = projeto ? lerMapa("gerador.logar.sessao")[projeto.caminho] : undefined;
        tipo = x?.tipo === "Fotos" ? "Fotos" : "Camera";
        opSel = typeof x?.operador === "string" ? x.operador : "";
        extras = Array.isArray(x?.extras) ? x.extras.filter((e) => typeof e === "string" && e) : [];
        destinosExtras = [];
        novoOp = false;
    }
    /** Nome de pasta do operador: maiúsculo, sem barra nem dois-pontos. */
    const limparOp = (s) => s.normalize("NFC").trim().replace(/[/:]/g, "-").replace(/\s+/g, " ").toUpperCase();
    const mesmoOp = (a, b) => a.replace(/[_\s]+/g, " ").toUpperCase() === b.replace(/[_\s]+/g, " ").toUpperCase();
    const dia = () => $("lg-dia");
    const destino1 = () => manual ?? (sug?.tem_brutos ? sug.final_ : null);
    const destinos = () => [destino1(), ...destinosExtras].filter((d) => !!d);
    const ativo = (t) => t.estado.tipo === "Esperando" || t.estado.tipo === "Rodando";
    const dentroDe = (p, pasta) => p === pasta || p.startsWith(pasta + "/");
    /** O formulário mudou: a prévia antiga não vale mais e o Logar trava até a nova chegar. */
    function invalidar() {
        ger++;
        previa = null;
        renderPrevia();
    }
    /**
     * Rodadas de evento: o cartão já mandado para a fila dá lugar ao próximo conectado que ainda não
     * foi logado. Devolve se trocou.
     */
    function escolherCartao() {
        const antes = origem;
        const usado = (c) => trabalhos.some((t) => t.pedido.origem === c);
        const proximo = volumes.find((v) => v.cartao && !usado(v.caminho))?.caminho;
        if (origem && !origemManual && !origemFixa && usado(origem) && proximo)
            origem = proximo;
        if (!origem) {
            origem = proximo ?? volumes.find((v) => v.cartao)?.caminho ?? null;
            origemManual = false;
            origemFixa = false;
        }
        return origem !== antes;
    }
    /** O estado da fila como o bot manda: `{trabalhos, salvos, pct}` (uma lista pura de trabalhos também serve). */
    function receberFila(estado) {
        if (Array.isArray(estado)) {
            trabalhos = estado;
            return;
        }
        if (!estado || !Array.isArray(estado.trabalhos))
            return;
        trabalhos = estado.trabalhos;
        if (typeof estado.salvos === "number")
            salvos = estado.salvos;
    }
    // ---------- dados ----------
    async function carregarVolumes() {
        volumes = await chamar("listar_volumes");
        if (origem && !origemManual && !volumes.some((v) => dentroDe(origem, v.caminho)))
            origem = null;
        escolherCartao();
    }
    async function sugerir() {
        const g = ger;
        if (!projeto) {
            sug = null;
            renderOnde();
            return atualizarDestino2();
        }
        try {
            const r = await chamar("sugerir", {
                projeto: projeto.caminho, tipo, dia: dia().value || null, operador: opSel || null,
            });
            if (g !== ger)
                return;
            sug = r;
            if (!dia().value)
                dia().value = sug.dia;
            erro = null;
        }
        catch (e) {
            if (g !== ger)
                return;
            sug = null;
            erro = String(e);
        }
        renderOnde();
        await atualizarDestino2();
    }
    async function atualizarDestino2() {
        const g = ger;
        const d1 = destino1();
        erroSegundo = null;
        const achados = [];
        if (d1) {
            for (const e of extras) {
                if (!e)
                    continue;
                const alvo = e.slice(e.indexOf(":") + 1);
                let d = null;
                try {
                    d = await chamar("espelhar", { caminho_final: d1, alvo, alvo_e_projeto: e.startsWith("projeto:") });
                }
                catch (x) {
                    if (g !== ger)
                        return;
                    erroSegundo = String(x);
                }
                if (g !== ger)
                    return;
                // Nunca seguir com menos destinos do que a tela mostra.
                if (!d && !erroSegundo)
                    erroSegundo = `Não dá para repetir este caminho em ${curto(alvo)}. Escolha a pasta pelo projeto ou tire esse destino.`;
                if (d)
                    achados.push(d);
            }
        }
        destinosExtras = achados;
        renderSegundo();
        await atualizarPrevia();
    }
    async function atualizarPrevia() {
        const g = ger;
        if (!origem || destinos().length === 0) {
            previa = null;
            renderPrevia();
            return;
        }
        try {
            const r = await chamar("previa", { origem, destinos: destinos() });
            if (g !== ger)
                return;
            previa = r;
            erro = null;
        }
        catch (e) {
            if (g !== ger)
                return;
            previa = null;
            erro = String(e);
        }
        renderPrevia();
    }
    /** Seletor de pastas do sistema, aberto pelo Orbit nos discos. */
    async function escolherNoFinder(titulo) {
        try {
            return (await ponte.pickFolder("/Volumes", titulo)) || null;
        }
        finally {
            parent.postMessage({ pastas: "abrir" }, "*"); // o seletor tirou o mouse do painel: ele volta aberto
        }
    }
    /** Pergunta ao bot, uma vez, se há ffmpeg para o modo paranoico abrir os clipes. */
    let perguntandoFerramentas = false;
    function conferirFerramentas() {
        if (ferramentas || perguntandoFerramentas)
            return;
        perguntandoFerramentas = true;
        chamar("ferramentas").then((f) => { ferramentas = f; renderModo(); }).catch(() => { })
            .finally(() => { perguntandoFerramentas = false; });
    }
    // ---------- render ----------
    function renderCartoes() {
        const cartoes = volumes.filter((v) => v.cartao);
        const outros = origem && !cartoes.some((v) => v.caminho === origem) ? [{ caminho: origem, nome: nomeDe(origem) }] : [];
        const chips = [...cartoes, ...outros].map((v) => `<button type="button" class="lg-chip" data-origem="${esc(v.caminho)}" aria-pressed="${v.caminho === origem}">${esc(v.nome)}</button>`);
        chips.push(`<button type="button" class="lg-chip" data-acao="origem-finder">Outra pasta…</button>`);
        $("lg-cartoes").innerHTML = (cartoes.length ? "" : `<span class="micro">Nenhum cartão conectado.</span>`) + chips.join("");
    }
    function renderProjetos() {
        const q = $("lg-busca").value.trim().toLowerCase();
        const el = $("lg-projetos");
        if (projeto && !q) {
            el.innerHTML = `<div class="linha"><span class="texto"><strong>${esc(projeto.nome)}</strong><small>${esc(projeto.onde ?? "")}</small></span></div>`;
            return;
        }
        const achados = projetos.filter((p) => !q || `${p.nome} ${p.onde}`.toLowerCase().includes(q)).slice(0, 8);
        el.innerHTML = achados.length
            ? achados.map((p) => `<button type="button" class="linha" data-projeto="${esc(p.caminho)}"><span class="texto">${esc(p.nome)}<small>${esc(p.onde)}</small></span></button>`).join("")
            : `<p class="vazio">${projetos.length ? "Nada encontrado." : projetosProntos
                ? "Nenhum projeto encontrado. Confira se o servidor ou o SSD está conectado, ou escolha a pasta do projeto no ícone ao lado."
                : "Procurando projetos…"}</p>`;
    }
    function renderOnde() {
        for (const b of document.querySelectorAll("#lg-onde [data-tipo]"))
            b.setAttribute("aria-checked", String(b.dataset.tipo === tipo));
        $("lg-dias").innerHTML = (sug?.dias ?? []).map((d) => `<option value="${esc(d)}"></option>`).join("");
        renderOps();
        const final = destino1();
        $("lg-final").textContent = manual
            ? `Pasta escolhida: ${curto(manual)}`
            : !projeto ? "Escolha o projeto."
                : sug && !sug.tem_brutos ? "Esse projeto não tem 02_BRUTOS: escolha outro ou a pasta no Finder."
                    : final ? `Vai para: ${curto(final)}` : "Escolha o operador.";
    }
    /** Fecha o campo "+ Novo" e refaz os operadores. O campo some da tela ainda com o foco, sem avisar: solta o teclado da ilha. */
    function fecharNovoOp() {
        if (novoOp && document.activeElement && document.activeElement.id === "lg-op-novo")
            ponte.focus(false);
        novoOp = false;
        $("lg-ops").innerHTML = "";
        renderOps();
    }
    /** Operadores: quem já tem pasta no dia (ou no anterior) mais os cadastrados neste projeto. */
    function renderOps() {
        const nomes = [];
        for (const n of [...(sug?.operadores ?? []), ...cadastrados(), opSel])
            if (n && !nomes.some((x) => mesmoOp(x, n)))
                nomes.push(n);
        const chips = nomes.map((n) => `<button type="button" class="lg-chip" data-op="${esc(n)}" aria-pressed="${mesmoOp(n, opSel)}">${esc(n)}</button>`);
        chips.push(novoOp
            ? `<input id="lg-op-novo" class="lg-op-novo" type="text" placeholder="Nome do operador" autocomplete="off" spellcheck="false" />` +
                `<button type="button" class="lg-chip" data-acao="ok-op" aria-pressed="true">OK</button>`
            : `<button type="button" class="lg-chip novo" data-acao="novo-op">+ Novo</button>`);
        const el = $("lg-ops");
        // Não refazer enquanto se digita um nome novo: o campo perderia o foco e o texto.
        if (novoOp && el.querySelector("#lg-op-novo"))
            return;
        el.innerHTML = (projeto ? "" : `<span class="micro">Escolha o projeto primeiro.</span>`) + chips.join("");
        if (novoOp) {
            ponte.focus(true); // a ilha não recebe teclado sozinha, e aqui o campo ganha o foco sem clique nele
            $("lg-op-novo").focus();
        }
    }
    function escolherOp(nome) {
        opSel = nome;
        manual = null;
        salvarSessao();
        invalidar();
        fecharNovoOp();
        sugerir();
    }
    /** Cadastra neste projeto (sem repetir) o nome digitado no "+ Novo" e já deixa marcado. Vazio: fecha o campo. */
    function confirmarNovoOp() {
        const campo = document.getElementById("lg-op-novo");
        if (!campo)
            return;
        const nome = limparOp(campo.value);
        if (!nome || nome === "." || nome === "..") {
            fecharNovoOp();
            return;
        }
        const lista = cadastrados();
        if (projeto && !lista.some((x) => mesmoOp(x, nome)))
            gravarMapa("gerador.logar.operadores", projeto.caminho, [...lista, nome]);
        escolherOp(nome);
    }
    /** O disco (da lista de discos conectados) em que um caminho está; sem lista, pelo próprio caminho. */
    const volumeDe = (p) => volumes.find((v) => dentroDe(p, v.caminho))?.caminho ?? p.match(/^\/Volumes\/[^/]+/)?.[0] ?? null;
    function opcoesExtra(atual) {
        const d1 = destino1();
        const v1 = d1 ? volumeDe(d1) : null;
        const livres = (valor) => valor === atual || !extras.includes(valor);
        const discos = volumes.filter((v) => !v.cartao && v.gravavel && v.caminho !== v1 && livres(`disco:${v.caminho}`));
        const servidor = projetos.filter((p) => p.servidor && projeto && p.nome === projeto.nome && p.caminho !== projeto.caminho && livres(`projeto:${p.caminho}`));
        return [`<option value="">Escolha onde…</option>`]
            .concat(discos.map((d) => `<option value="disco:${esc(d.caminho)}"${`disco:${d.caminho}` === atual ? " selected" : ""}>Disco ${esc(d.nome)} (${gb(d.livre)} livres)</option>`))
            .concat(servidor.map((p) => `<option value="projeto:${esc(p.caminho)}"${`projeto:${p.caminho}` === atual ? " selected" : ""}>${esc(p.onde)} › ${esc(p.nome)}</option>`))
            .join("");
    }
    /** Um seletor por destino extra, com × para tirar. */
    function renderSegundo() {
        // Disco que sumiu: o destino deixa de valer junto com a opção (projetos do servidor chegam depois, não mexer).
        const some = (e) => e.startsWith("disco:") && !volumes.some((v) => `disco:${v.caminho}` === e);
        if (extras.some(some)) {
            extras = extras.filter((e) => !some(e));
            destinosExtras = [];
            salvarSessao();
            invalidar();
            atualizarDestino2();
            return;
        }
        // Não refazer um seletor que está aberto: a lista fecharia na cara de quem está escolhendo.
        if (document.activeElement && document.activeElement.matches("#lg-extras select") && $("lg-extras").children.length === extras.length)
            return;
        $("lg-extras").innerHTML = extras.map((e, i) => `<div class="lg-extra"><select class="lg-select" data-extra="${i}" aria-label="Destino ${i + 2}">${opcoesExtra(e)}</select>` +
            `<button type="button" class="lg-tirar" data-tirar="${i}" title="Tirar este destino" aria-label="Tirar este destino">×</button></div>`).join("");
        $("lg-mais").textContent = extras.length ? "+ Adicionar outro destino" : "+ Adicionar destino";
        $("lg-mais").hidden = extras.includes("");
    }
    const NOTAS = {
        rapido: "Destino não relido. Use só para material não crítico.",
        equilibrado: "Copia e relê o destino para conferir. Recomendado para o dia a dia.",
        paranoico: "Leva bem mais tempo, mas é o mais seguro: relê o cartão e abre cada clipe e foto.",
    };
    /** Paranoico num computador sem ffmpeg: a logagem roda, mas sem abrir os clipes. A tela tem de dizer antes. */
    const semFfmpeg = () => modo === "paranoico" && !!ferramentas && !ferramentas.ffmpeg;
    function renderModo() {
        for (const b of document.querySelectorAll("#vista-logar [data-modo]"))
            b.setAttribute("aria-checked", String(b.dataset.modo === modo));
        if (modo === "paranoico")
            conferirFerramentas();
        const nota = $("lg-modo-nota");
        nota.textContent = semFfmpeg()
            ? "Este computador não tem o ffmpeg: o paranoico vai reler o cartão, mas NÃO vai abrir os clipes nem as fotos."
            : NOTAS[modo];
        nota.classList.toggle("alerta", modo === "rapido" || semFfmpeg());
    }
    function renderPrevia() {
        const el = $("lg-previa");
        const e = $("lg-erro");
        const falta = extras.includes("") ? "Escolha onde fica o destino adicionado, ou tire-o no ×." : null;
        const msg = erroSegundo ?? erro ?? falta;
        e.hidden = !msg;
        e.textContent = msg ?? "";
        if (!previa) {
            el.innerHTML = `<p class="vazio">A prévia aparece quando cartão e destino estiverem escolhidos.</p>`;
            renderBotao();
            return;
        }
        const nota = modo === "paranoico" ? " · modo paranoico (bem mais demorado)" : modo === "rapido" ? " · modo rápido (destino não relido)" : "";
        el.innerHTML = `<p><strong>${previa.arquivos} arquivos · ${gb(previa.bytes)}</strong>${nota}</p>` +
            previa.destinos.map((d, i) => `<p>${i + 1}. ${esc(curto(d.caminho))}<br>` +
                (d.cabe ? `${d.livre === null ? "espaço livre desconhecido" : `${gb(d.livre)} livres`}` : `<span class="ruim">Não cabe: faltam ${gb(d.precisa - (d.livre ?? 0))}</span>`) +
                (d.ja_tem_arquivos ? ` · já tem arquivos: a logagem vai conferir e completar` : "") + `</p>`).join("");
        renderBotao();
    }
    function renderBotao() {
        const ocupado = trabalhos.some((t) => ativo(t) && origem !== null && t.pedido.origem === origem);
        $("lg-logar").disabled = enviando || !origem || !previa || !!erroSegundo || extras.includes("") ||
            previa.destinos.length !== destinos().length || previa.destinos.some((d) => !d.cabe) || ocupado;
    }
    const FASES = {
        Copiando: "Copiando e conferindo",
        Verificando: "Copiando e conferindo",
        SegundaLeitura: "Relendo o cartão",
        Midia: "Assistindo os clipes",
    };
    /** No rápido o destino não é relido: a etapa é só cópia. */
    const nomeFase = (t, fase) => t.pedido.modo === "rapido" && (fase === "Copiando" || fase === "Verificando") ? "Copiando" : FASES[fase] ?? (fase || "Preparando");
    /** Quando e em que porcentagem cada trabalho foi visto rodando pela primeira vez (para o tempo restante). */
    const inicioDe = new Map();
    /** Tamanho do cartão, da prévia em memória (0 se não conhecido: a velocidade some). */
    const bytesDe = (t) => tamanhos.get(t.pedido.origem) ?? 0;
    const duracao = (seg) => (seg >= 120 ? `${Math.round(seg / 60)} min` : `${Math.round(seg)} s`);
    function restante(t, pct) {
        if (!inicioDe.has(t.id))
            inicioDe.set(t.id, { quando: Date.now(), pct });
        const ini = inicioDe.get(t.id);
        // A barra chega a 100 % antes do fim (última conferência, miniaturas, relatório).
        if (pct >= 100)
            return "finalizando…";
        const seg = (Date.now() - ini.quando) / 1000;
        const andou = pct - ini.pct;
        if (andou < 2 || seg < 10)
            return "calculando o tempo…";
        const falta = (seg * (100 - pct)) / andou;
        // A velocidade só vale onde a porcentagem acompanha os bytes copiados: no paranoico a barra mistura etapas.
        const mbs = t.pedido.modo === "paranoico" ? 0 : Math.round(((andou / 100) * bytesDe(t)) / 1e6 / seg);
        return `faltam ~${duracao(falta)}${mbs > 0 ? ` · ${mbs} MB/s` : ""}`;
    }
    /** Identidade aproximada do disco montado num caminho: outro cartão com o mesmo nome dá outra marca. */
    function marcaDe(vol) {
        const v = vol && volumes.find((x) => x.caminho === vol);
        return v ? `${v.total}:${v.livre}` : null;
    }
    const itens = (ps) => ps.map((p) => `<li>${esc(p.arquivo)}: ${esc(p.motivo)}</li>`).join("");
    function htmlTrabalho(t) {
        const rapido = t.pedido.modo === "rapido";
        const destinosTxt = t.pedido.destinos.map((d) => `→ ${esc(curto(d))}`).join("<br>");
        const marca = rapido ? " · rápido" : t.pedido.modo === "paranoico" ? " · paranoico" : "";
        const cab = `<div><strong>${esc(t.cartao)}</strong>${marca}<br><span class="lg-dest">${destinosTxt}</span></div>`;
        const s = t.estado;
        if (s.tipo === "Esperando")
            return `${cab}<p class="micro">Na fila…</p>`;
        if (s.tipo === "Rodando") {
            const a = s.andamento;
            const pct = Math.max(0, Math.min(100, Number(a.pct) || 0));
            return `${cab}
      <p class="micro">${esc(nomeFase(t, a.fase))} · ${pct}% · ${Number(a.arquivos_feitos) || 0}/${Number(a.arquivos_total) || 0} arquivos</p>
      <div class="barra"><div class="barra-cheia" style="width:${pct}%"></div></div>
      <p class="micro">${restante(t, pct)}</p>
      <p class="micro lg-atual">${esc(a.atual ?? "")}</p>`;
        }
        if (s.tipo === "Falhou") {
            return `${cab}<p class="lg-texto">${esc(s.erro)}</p>
      <div class="lg-acoes"><button type="button" class="botao primario pequeno" data-repetir="${t.id}">Tentar de novo</button>
      <button type="button" class="botao fantasma pequeno" data-dispensar="${t.id}">Ok</button></div>`;
        }
        const r = s.resultado;
        const graves = r.problemas.filter((p) => p.grave);
        const avisos = r.problemas.filter((p) => !p.grave);
        const vol = volumeDe(t.pedido.origem);
        const fim = fimDe.get(t.id);
        // Só ejeta o cartão que acabou de ser logado: ainda conectado, o mesmo disco de quando terminou
        // (outro cartão com o mesmo nome não serve), não ejetado por aqui e sem outro trabalho pendente nele.
        const podeEjetar = !!vol && !ejetados.has(t.id) && !!fim?.marca && marcaDe(vol) === fim.marca &&
            !trabalhos.some((x) => ativo(x) && dentroDe(x.pedido.origem, vol));
        // Ejetar em destaque só com tudo verificado e sem problema grave.
        const destaque = !rapido && graves.length === 0;
        const titulo = graves.length
            ? `⚠ ${r.arquivos} arquivos · ${gb(r.bytes)} copiados, com ${graves.length} problema(s) grave(s)`
            : `✓ ${r.arquivos} arquivos · ${gb(r.bytes)} ${rapido ? "copiados para" : "conferidos em"} ${r.destinos.length} destino(s)`;
        return `${cab}
    <p>${titulo} · ${duracao(r.segundos)}${fim ? (fim.hora === "antes" ? "" : ` · terminou às ${fim.hora}`) : ""}
      ${r.ja_logados ? `<br><span class="micro">${r.ja_logados} já estavam ${rapido ? "no destino" : "verificados"}</span>` : ""}</p>
    ${rapido ? `<p class="lg-nota">Destino não relido (modo rápido).</p>` : ""}
    ${graves.length ? `<ul class="lg-problemas">${itens(graves)}</ul>` : ""}
    ${avisos.length ? `<ul class="lg-avisos">${itens(avisos)}</ul>` : ""}
    <div class="lg-acoes">
      ${r.miniaturas.map((m, i) => `<button type="button" class="botao fantasma pequeno" data-abrir="${esc(m)}">Miniaturas${r.miniaturas.length > 1 ? ` ${i + 1}` : ""}</button>`).join("")}
      ${r.destinos.length ? `<button type="button" class="botao fantasma pequeno" data-abrir="${esc(r.destinos[0])}">Abrir pasta</button>` : ""}
      ${podeEjetar ? `<button type="button" class="botao ${destaque ? "primario" : "fantasma"} pequeno" data-ejetar="${esc(vol)}" data-trabalho="${t.id}">Ejetar cartão</button>` : ""}
      <button type="button" class="botao fantasma pequeno" data-dispensar="${t.id}">Ok</button>
    </div>`;
    }
    /** HTML que cada caixa da fila está mostrando. */
    const htmlDe = new WeakMap();
    /**
     * Um cartão por caixa, com chave: só troca o HTML da caixa que mudou. O andamento chega várias
     * vezes por segundo; se a fila inteira fosse refeita, um clique em "Ejetar" ou "Ok" se perdia no meio.
     */
    function renderFila() {
        const caixas = [];
        if (erroFila)
            caixas.push({ chave: "erro", classe: "lg-trab falhou", html: `<p class="lg-texto">${esc(erroFila)}</p>
    <div class="lg-acoes"><button type="button" class="botao fantasma pequeno" data-acao="fechar-erro">Ok</button></div>` });
        if (salvos > 0)
            caixas.push({ chave: "salvos", classe: "lg-trab", html: `<p>${salvos === 1 ? "1 cartão ficou" : `${salvos} cartões ficaram`} pela metade quando o Orbit fechou.</p>
    <div class="lg-acoes"><button type="button" class="botao primario pequeno" data-acao="retomar">Retomar</button>
    <button type="button" class="botao fantasma pequeno" data-acao="descartar">${confirmarDescarte ? "Descartar mesmo? Clique de novo" : "Descartar"}</button></div>` });
        // Quem está rodando ou esperando vem primeiro: é o que o operador quer ver.
        for (const t of [...trabalhos.filter(ativo), ...trabalhos.filter((x) => !ativo(x))]) {
            if (dispensados.has(t.id))
                continue;
            const ruim = t.estado.tipo === "Falhou" || (t.estado.tipo === "Pronto" && t.estado.resultado.problemas.some((p) => p.grave));
            caixas.push({ chave: `t${t.id}`, classe: `lg-trab${ruim ? " falhou" : ""}`, html: htmlTrabalho(t) });
        }
        const el = $("lg-fila");
        const velhas = new Map([...el.children].map((c) => [c.dataset.chave, c]));
        caixas.forEach((c, i) => {
            let d = velhas.get(c.chave);
            velhas.delete(c.chave);
            if (!d) {
                d = document.createElement("div");
                d.dataset.chave = c.chave;
            }
            if (d.className !== c.classe)
                d.className = c.classe;
            if (htmlDe.get(d) !== c.html) {
                htmlDe.set(d, c.html);
                d.innerHTML = c.html;
            }
            if (el.children[i] !== d)
                el.insertBefore(d, el.children[i] ?? null);
        });
        for (const d of velhas.values())
            d.remove();
    }
    function renderTudo() {
        renderFila();
        renderCartoes();
        renderProjetos();
        renderOnde();
        renderSegundo();
        renderModo();
        renderPrevia();
    }
    // ---------- eventos ----------
    let espera;
    const depois = (f) => { clearTimeout(espera); espera = window.setTimeout(f, 250); };
    async function escolherProjeto(p) {
        projeto = p;
        salvarProjeto();
        $("lg-busca").value = "";
        dia().value = "";
        manual = null;
        aplicarSessao();
        invalidar();
        $("lg-ops").innerHTML = "";
        renderProjetos();
        await sugerir();
    }
    /** O mesmo pedido de logagem que a tela manda para a fila. */
    const pedir = (origem, destinos, modo, operador) => chamar("logar", { origem, destinos, modo, operador });
    function ligar() {
        $("lg-cartoes").addEventListener("click", async (e) => {
            const b = e.target.closest("button");
            if (!b)
                return;
            if (b.dataset.origem) {
                origem = b.dataset.origem;
                origemManual = false;
                origemFixa = true;
            }
            if (b.dataset.acao === "origem-finder") {
                const c = await escolherNoFinder("Escolha a pasta do cartão").catch(() => null);
                if (c) {
                    origem = c;
                    origemManual = true;
                    origemFixa = true;
                }
            }
            invalidar();
            renderCartoes();
            await atualizarPrevia();
        });
        $("lg-busca").addEventListener("input", renderProjetos);
        $("lg-projetos").addEventListener("click", (e) => {
            const b = e.target.closest("[data-projeto]");
            const p = b && projetos.find((x) => x.caminho === b.dataset.projeto);
            if (p)
                escolherProjeto(p);
        });
        const btnProjeto = $("lg-projeto-finder");
        btnProjeto.addEventListener("mousedown", (e) => e.preventDefault());
        btnProjeto.addEventListener("click", async () => {
            const c = await escolherNoFinder("Escolha a pasta do projeto (a que tem 02_BRUTOS)").catch(() => null);
            if (c)
                escolherProjeto({ caminho: c, nome: nomeDe(c), onde: curto(paiDe(c)), servidor: false });
        });
        for (const b of document.querySelectorAll("#lg-onde [data-tipo]")) {
            b.addEventListener("click", () => { tipo = b.dataset.tipo === "Fotos" ? "Fotos" : "Camera"; dia().value = ""; manual = null; salvarSessao(); invalidar(); sugerir(); });
        }
        dia().addEventListener("input", () => { invalidar(); depois(sugerir); });
        $("lg-ops").addEventListener("click", (e) => {
            const b = e.target.closest("button");
            if (!b)
                return;
            if (b.dataset.op)
                escolherOp(b.dataset.op);
            if (b.dataset.acao === "novo-op") {
                novoOp = true;
                renderOps();
            }
            if (b.dataset.acao === "ok-op")
                confirmarNovoOp();
        });
        // Sair do campo (clicar em outro lugar, Tab) também vale o nome digitado: não depender só do Enter.
        $("lg-ops").addEventListener("focusout", (e) => {
            if (e.target.id !== "lg-op-novo")
                return;
            window.setTimeout(() => { if (novoOp)
                confirmarNovoOp(); }, 150);
        });
        $("lg-ops").addEventListener("keydown", (e) => {
            const campo = e.target;
            if (campo.id !== "lg-op-novo")
                return;
            if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                fecharNovoOp();
                return;
            }
            if (e.key !== "Enter")
                return;
            e.preventDefault();
            confirmarNovoOp();
        });
        $("lg-final-finder").addEventListener("click", async () => {
            const c = await escolherNoFinder("Escolha a pasta final do cartão").catch(() => null);
            if (c) {
                manual = c;
                invalidar();
                renderOnde();
                await atualizarDestino2();
            }
        });
        $("lg-mais").addEventListener("click", () => { extras.push(""); renderSegundo(); renderPrevia(); });
        $("lg-extras").addEventListener("change", (e) => {
            const sel = e.target;
            if (sel.dataset.extra === undefined)
                return;
            extras[Number(sel.dataset.extra)] = sel.value;
            sel.blur();
            salvarSessao();
            invalidar();
            atualizarDestino2();
        });
        $("lg-extras").addEventListener("click", (e) => {
            const b = e.target.closest("[data-tirar]");
            if (!b)
                return;
            extras.splice(Number(b.dataset.tirar), 1);
            salvarSessao();
            invalidar();
            atualizarDestino2();
        });
        for (const b of document.querySelectorAll("#vista-logar [data-modo]")) {
            b.addEventListener("click", () => {
                modo = b.dataset.modo === "rapido" ? "rapido" : b.dataset.modo === "paranoico" ? "paranoico" : "equilibrado";
                if (modo !== "rapido") {
                    try {
                        localStorage.setItem("gerador.logar.modo", modo);
                    }
                    catch { }
                }
                renderModo();
                renderPrevia();
            });
        }
        // Fecha o painel do Orbit. A logagem continua no fundo.
        $("lg-fechar").addEventListener("click", () => parent.postMessage({ pastas: "fechar" }, "*"));
        $("lg-logar").addEventListener("click", async () => {
            if (!origem || !previa || enviando)
                return;
            enviando = true;
            renderBotao();
            try {
                tamanhos.set(origem, previa.bytes);
                // Com pasta escolhida no Finder o operador da tela não vale para o caminho: não vai para o relatório.
                await pedir(origem, destinos(), modo, manual ? null : opSel || null);
                manual = null;
                origemFixa = false;
                invalidar();
                // Aqui o andamento chega pela ilha; se o aviso não vier, a fila ainda aparece.
                await chamar("fila").then(receberFila).catch(() => { });
                renderFila();
                // Próxima rodada: se já há outro cartão conectado ainda não logado, ele entra no lugar.
                await carregarVolumes().catch(() => { });
                renderCartoes();
                // O Rápido vale para um cartão só: o próximo volta ao modo lembrado.
                if (modo === "rapido") {
                    modo = lerModo();
                    renderModo();
                }
                await sugerir();
                // O cartão em andamento aparece no topo: subir para ele ficar à vista.
                $("vista-logar").scrollTop = 0;
            }
            catch (e) {
                erro = String(e);
                renderPrevia();
            }
            finally {
                enviando = false;
                renderBotao();
            }
        });
        $("lg-fila").addEventListener("click", async (e) => {
            const b = e.target.closest("button");
            if (!b || b.disabled)
                return;
            erroFila = null;
            try {
                if (b.dataset.dispensar) {
                    const id = Number(b.dataset.dispensar);
                    dispensados.add(id);
                    // O trabalho terminado sai também da fila do bot (senão voltaria ao reabrir a tela).
                    chamar("tirar", { id }).catch(() => { });
                }
                if (b.dataset.abrir)
                    ponte.fileOpen(b.dataset.abrir); // pasta: abre no Finder; folha de miniaturas: abre a imagem
                if (b.dataset.repetir) {
                    // O mesmo pedido, para a mesma pasta: a logagem confere o que já está lá e completa.
                    const t = trabalhos.find((x) => x.id === Number(b.dataset.repetir));
                    if (t) {
                        b.disabled = true;
                        await pedir(t.pedido.origem, t.pedido.destinos, t.pedido.modo, t.pedido.operador ?? null);
                        dispensados.add(t.id);
                        chamar("tirar", { id: t.id }).catch(() => { });
                        await chamar("fila").then(receberFila).catch(() => { });
                    }
                }
                if (b.dataset.ejetar) {
                    b.disabled = true;
                    await chamar("ejetar", { caminho: b.dataset.ejetar });
                    ejetados.add(Number(b.dataset.trabalho));
                    await carregarVolumes();
                    renderCartoes();
                    await atualizarPrevia();
                }
                if (b.dataset.acao === "retomar") {
                    await chamar("retomar");
                    salvos = 0;
                    await chamar("fila").then(receberFila).catch(() => { });
                }
                if (b.dataset.acao === "descartar") {
                    if (!confirmarDescarte)
                        confirmarDescarte = true;
                    else {
                        await chamar("descartar");
                        salvos = 0;
                        confirmarDescarte = false;
                    }
                }
                else
                    confirmarDescarte = false;
            }
            catch (x) {
                erroFila = String(x);
            }
            renderFila();
        });
        // A ilha do Orbit não recebe teclado sozinha. Os campos de texto já são tratados em pastas.js;
        // a lista de um <select> também precisa da janela com foco para abrir e para as setas funcionarem.
        const lista = (t) => t && t.matches && t.matches("#vista-logar select");
        document.addEventListener("mousedown", (e) => { if (lista(e.target))
            ponte.focus(true); }, true);
        document.addEventListener("focusout", (e) => { if (lista(e.target))
            ponte.focus(false); }, true);
    }
    /** Guarda, para cada trabalho que acabou de terminar, a hora e como estava o disco do cartão. */
    function anotarFins() {
        const novos = trabalhos.filter((t) => t.estado.tipo === "Pronto" && !fimDe.has(t.id));
        if (!novos.length)
            return;
        const hora = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
        for (const t of novos)
            fimDe.set(t.id, { marca: null, hora });
        // A lista de discos pode estar velha: buscar de novo antes de tirar a marca.
        carregarVolumes().then(() => {
            for (const t of novos)
                fimDe.set(t.id, { marca: marcaDe(volumeDe(t.pedido.origem)), hora });
            renderFila();
            renderCartoes();
        }).catch(() => { });
    }
    /** Cada mudança da fila que o bot publica (a ilha repassa a este quadro). */
    function aoMudarFila(estado) {
        receberFila(estado);
        anotarFins();
        renderFila();
        if (!enviando && escolherCartao()) {
            invalidar();
            renderCartoes();
            atualizarPrevia();
        }
        renderBotao();
    }
    // ---------- entrada ----------
    function iniciarLogar() {
        if (ligado)
            return;
        ligado = true;
        aplicarSessao();
        ligar();
        window.addEventListener("message", (e) => {
            const m = e.data || {};
            if (m.logagem)
                aoMudarFila(m.logagem);
        });
    }
    /** Cada vez que a aba aparece (ou o painel abre nela): dados novos. */
    let abrindo = false;
    async function abrirLogar() {
        if (!ligado || abrindo)
            return;
        abrindo = true;
        try {
            try {
                receberFila(await chamar("fila"));
                await carregarVolumes();
            }
            catch (e) {
                erroFila = String(e);
            }
            // Trabalho que já estava pronto quando a tela abriu: sem marca do disco, não oferece Ejetar.
            const hora = "antes";
            for (const x of trabalhos)
                if (x.estado.tipo === "Pronto" && !fimDe.has(x.id))
                    fimDe.set(x.id, { marca: null, hora });
            renderTudo();
            chamar("listar_projetos").then((p) => { projetos = Array.isArray(p) ? p : []; }).catch(() => { })
                .finally(() => { projetosProntos = true; renderProjetos(); renderSegundo(); });
            await sugerir();
        }
        finally {
            abrindo = false;
        }
    }
    return { iniciar: iniciarLogar, abrir: abrirLogar };
})();
