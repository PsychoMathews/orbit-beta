// Criar pastas dentro do Orbit: a tela do app "Gerador de Pastas" (MovID), com o mínimo de mudança.
// O que mudou em relação ao original (src/main.ts): em vez do Tauri, fala com o bot do Orbit pelas rotas
// /orbit/pastas/*; o tema segue o do Orbit; saiu o aviso de versão do app. A aba "Logar cartão" mora em logar.js
// (rotas /orbit/logar/*); aqui fica só a troca de abas.
const ponte = window.orbit;
/** Chama o bot numa família de rotas. Regra quebrada (nome inválido, pasta que sumiu) volta como texto, igual ao app. */
async function chamarEm(familia, rota, corpo) {
    const r = await ponte.post(familia + rota, corpo || {});
    if (!r)
        throw "O assistente do Orbit está fora do ar. Abra o Orbit de novo e tente outra vez.";
    if (r.erro)
        throw r.erro;
    return r.valor;
}
function chamar(rota, corpo) {
    return chamarEm("/orbit/pastas/", rota, corpo);
}
let aoProgredir = null;
// O andamento da criação chega pelos eventos do bot, que a ilha repassa para este quadro.
window.addEventListener("message", (e) => {
    const m = e.data || {};
    if (m.pastas === "progresso" && aoProgredir)
        aoProgredir(m);
    if (m.pastas === "mostrar")
        aoMostrar();
});
const apiOrbit = {
    listar: (base, local) => chamar("listar", { base, local }),
    indice: () => chamar("indice"),
    novaPasta: (base, local, nome) => chamar("nova", { base, local, nome }),
    templates: () => chamar("templates"),
    previa: (base, local, nome, template) => chamar("previa", { base, local, nome, template }),
    criar: async (base, local, nome, template, onProgresso) => {
        aoProgredir = onProgresso;
        try {
            return await chamar("criar", { base, local, nome, template });
        }
        finally {
            aoProgredir = null;
        }
    },
    /** Fecha o painel do Orbit (Cancelar, Esc e depois de criar). */
    fechar: async () => { parent.postMessage({ pastas: "fechar" }, "*"); },
    /** Seletor de pastas do sistema, aberto pelo Orbit já no local atual. */
    escolherPasta: async (base, local) => {
        const inicio = await chamar("caminho", { base, local });
        const caminho = await ponte.pickFolder(inicio, "Escolha onde criar o projeto");
        return caminho ? chamar("escolha", { caminho }) : null;
    },
};
// ---------- utilidades ----------
const $ = (id) => document.getElementById(id);
const esc = (s) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const migalha = (local) => local.split("/").join(" › ");
const juntar = (a, b) => (a ? `${a}/${b}` : b);
/** Mesma chave do núcleo: sem acento, maiúsculo, espaço = underscore. */
const chaveChar = (c) => (/\s/.test(c) ? "_" : c.normalize("NFD").replace(/\p{M}/gu, "").toUpperCase());
const chave = (s) => [...s.trim()].map(chaveChar).join("").replace(/_+/g, "_");
function previaNome(bruto) {
    return bruto.normalize("NFC").trim().replace(/[/:]/g, "-").replace(/\s+/g, "_").replace(/_+/g, "_").replace(/^_+|_+$/g, "").toLocaleUpperCase("pt-BR");
}
// ---------- tema: o do Orbit ----------
ponte.onTheme((t) => document.documentElement.setAttribute("data-tema", t === "claro" ? "claro" : "escuro"));
/** Raiz do modo SSD: os discos montados. O local começa pelo nome do disco. */
const VOLUMES = "/Volumes";
function lerRecentes() {
    try {
        const v = JSON.parse(localStorage.getItem("gerador.recentes") ?? "[]");
        // Versão antiga guardava só o local do servidor.
        return v.map((x) => (typeof x === "string" ? { modo: "servidor", base: null, local: x } : x));
    }
    catch {
        return [];
    }
}
const mesmoLugar = (a, b) => a.base === b.base && a.local === b.local;
function salvarRecente(l) {
    const v = [l, ...lerRecentes().filter((x) => !mesmoLugar(x, l))].slice(0, 6);
    try {
        localStorage.setItem("gerador.recentes", JSON.stringify(v));
    }
    catch { }
}
function lerUltimo() {
    try {
        return JSON.parse(localStorage.getItem("gerador.ultimo") ?? "null");
    }
    catch {
        return null;
    }
}
function salvarUltimo() {
    try {
        localStorage.setItem("gerador.ultimo", JSON.stringify({ modo, base, local }));
    }
    catch { }
}
// ---------- estado ----------
let api;
let local = "";
/** Pasta livre fora do servidor (ex.: SSD no evento): os locais ficam relativos a ela. */
let base = null;
let modo = "servidor";
const nomeBase = () => (base ?? "").split("/").filter(Boolean).pop() ?? "";
/** Local para mostrar: no servidor, relativo ao ano; no SSD, a partir do disco; na pasta livre, a partir dela. */
const rotuloLocal = (l) => (modo === "ssd" ? migalha(l) || "Discos" : base ? migalha(juntar(nomeBase(), l)) : migalha(l));
const rotuloLugar = (l) => l.modo === "ssd" ? migalha(l.local) : l.base ? migalha(juntar(l.base.split("/").filter(Boolean).pop() ?? "", l.local)) : migalha(l.local);
let nivel = null;
let indice = [];
let catalogo = { templates: [{ id: "padrao", nome: "Padrão", descricao: "" }], avisos: [] };
let templateId = "padrao";
let previa = null;
let previaPara = "";
let erro = null;
let buscando = false;
let selecao = 0;
let novaSubpasta = false;
let criando = false;
let resultados = [];
const onde = () => $("onde");
const nome = () => $("nome");
// ---------- busca em qualquer nível ----------
/** `MM_AAAA` → AAAAMM; 0 se não for pasta de mês. */
const valorMes = (p) => (/^\d{2}_\d{4}$/.test(p) ? Number(p.slice(3) + p.slice(0, 2)) : 0);
/** Mês de hoje no formato das pastas. Calculado na hora: o app fica aberto por dias. */
function mesAtual() {
    const d = new Date();
    return `${String(d.getMonth() + 1).padStart(2, "0")}_${d.getFullYear()}`;
}
/** Mês a que a pasta pertence: a pasta de mês mais funda no caminho (0 se não há). */
const mesDaPasta = (l) => l.split("/").reduce((m, p) => valorMes(p) || m, 0);
const paiDe = (l) => l.split("/").slice(0, -1).join("/");
/**
 * Busca no índice. Ordem: qualidade do acerto no nome (começa com, contém, só no caminho),
 * depois o mês, do atual para trás; depois pastas antes de projetos e o caminho mais curto.
 * Se o acerto é um grupo do mês anterior (`10_2026/MINUTO IAGENTE`) e o mês atual ainda não
 * tem esse grupo, oferece também `11_2026/MINUTO IAGENTE` como "novo neste mês" (regra 8).
 */
function buscar(q) {
    const k = chave(q).replace(/^_|_$/g, "");
    if (!k) {
        return lerRecentes().map((l) => ({
            tipo: "entrar", local: l.local, lugar: l, nome: l.local.split("/").pop() || rotuloLugar(l), projeto: false, novo: false, marca: null,
            onde: l.modo === "servidor" ? migalha(paiDe(l.local)) || "CLIENTES" : `${l.modo === "ssd" ? "SSD" : "Pasta"} · ${rotuloLugar({ ...l, local: paiDe(l.local) }) || l.base}`,
        }));
    }
    const termos = k.split("_").filter(Boolean);
    const ultimo = termos[termos.length - 1];
    const avaliar = (e, novo = false) => {
        const i = chave(e.nome).indexOf(ultimo);
        return { e, novo, tier: i === 0 ? 0 : i > 0 ? 1 : 2, mes: mesDaPasta(e.local), marca: i >= 0 ? [i, i + ultimo.length] : null };
    };
    const achados = indice.filter((e) => { const c = chave(e.local); return termos.every((t) => c.includes(t)); }).map((e) => avaliar(e));
    const atual = mesAtual();
    const vAtual = valorMes(atual);
    const existe = new Set(indice.map((e) => chave(e.local)));
    for (const a of [...achados]) {
        const pasta = paiDe(a.e.local);
        const mesNome = pasta.split("/").pop() ?? "";
        const vm = valorMes(mesNome);
        if (a.e.projeto || !vm || vm >= vAtual)
            continue;
        // Só o mês mais recente antes de hoje, como nas sugestões da navegação.
        const avo = paiDe(pasta);
        const anterior = Math.max(0, ...indice.filter((e) => paiDe(e.local) === avo).map((e) => valorMes(e.nome)).filter((v) => v < vAtual));
        if (vm !== anterior)
            continue;
        const alvo = [avo, atual, a.e.nome].filter(Boolean).join("/");
        if (existe.has(chave(alvo)))
            continue;
        existe.add(chave(alvo));
        achados.push(avaliar({ local: alvo, nome: a.e.nome, projeto: false }, true));
    }
    achados.sort((a, b) => a.tier - b.tier || b.mes - a.mes || Number(a.e.projeto) - Number(b.e.projeto) || Number(a.novo) - Number(b.novo) ||
        a.e.local.split("/").length - b.e.local.split("/").length || a.e.local.localeCompare(b.e.local));
    const out = achados.slice(0, 7).map(({ e, marca, novo }) => ({
        tipo: "entrar", local: e.local, nome: e.nome, projeto: e.projeto, novo, marca,
        onde: migalha(paiDe(e.local)) || "CLIENTES",
    }));
    const novo = previaNome(q);
    // Oferece criar só se não existe pasta equivalente neste mesmo nível.
    if (novo && !indice.some((e) => paiDe(e.local) === local && chave(e.nome) === chave(novo))) {
        out.push({ tipo: "nova", nome: q, texto: local || base ? `Nova pasta “${novo}” em ${rotuloLocal(local)}` : `Criar cliente “${novo}” em CLIENTES › ${new Date().getFullYear()}` });
    }
    return out;
}
function nomeMarcado(nome, marca) {
    if (!marca)
        return esc(nome);
    const c = [...nome];
    return esc(c.slice(0, marca[0]).join("")) + `<mark>${esc(c.slice(marca[0], marca[1]).join(""))}</mark>` + esc(c.slice(marca[1]).join(""));
}
// ---------- ações ----------
async function irPara(novo, focarNome = true) {
    local = novo;
    buscando = false;
    novaSubpasta = false;
    erro = null;
    // Foco no nome já, antes de esperar o servidor: quem digita rápido não perde letras.
    if (focarNome)
        nome().focus();
    else
        onde().blur();
    nivel = null;
    salvarUltimo();
    render();
    try {
        nivel = await api.listar(base, local);
    }
    catch (e) {
        erro = String(e);
    }
    await atualizarPrevia();
}
async function escolher(r) {
    if (r.tipo === "entrar") {
        if (r.projeto)
            return;
        // Recente: volta para o destino dele. Busca: é sempre no servidor.
        if (r.lugar) {
            modo = r.lugar.modo;
            base = r.lugar.base;
        }
        else {
            modo = "servidor";
            base = null;
        }
        return irPara(r.local);
    }
    try {
        irPara(await api.novaPasta(base, local, r.nome));
    }
    catch (e) {
        erro = String(e);
        render();
    }
}
let pedidoPrevia = 0;
async function atualizarPrevia() {
    const n = nome().value;
    const chaveAtual = `${base}|${local}|${n}|${templateId}`;
    if (!local || !previaNome(n)) {
        previa = null;
        previaPara = "";
        render();
        return;
    }
    const meu = ++pedidoPrevia;
    try {
        const p = await api.previa(base, local, n, templateId);
        if (meu !== pedidoPrevia)
            return;
        previa = p;
        previaPara = chaveAtual;
        erro = null;
    }
    catch (e) {
        if (meu !== pedidoPrevia)
            return;
        previa = null;
        previaPara = "";
        erro = String(e);
    }
    render();
}
function podeCriar() {
    return !criando && !!local && !!previa && !previa.conflito && previaPara === `${base}|${local}|${nome().value}|${templateId}`;
}
async function criar() {
    if (!podeCriar())
        return;
    criando = true;
    mostrar("criando");
    $("criando-onde").textContent = rotuloLocal(local);
    const inicio = performance.now();
    try {
        const r = await api.criar(base, local, nome().value, templateId, (p) => {
            const pct = p.total ? Math.round((p.feitos / p.total) * 100) : 0;
            $("criando-pct").textContent = `${pct} %`;
            $("criando-conta").textContent = `${p.feitos} de ${p.total}`;
            $("criando-barra").style.width = `${pct}%`;
            $("criando-atual").textContent = p.atual ? `Criando ${p.atual.split("/").join(" / ")}` : "Conferindo…";
        });
        salvarRecente({ modo, base, local });
        const s = ((r.ms || performance.now() - inicio) / 1000).toFixed(1).replace(".", ",");
        $("sucesso-conta").textContent = `${r.itens} pastas e arquivos, em ${s} s`;
        $("sucesso-nome").textContent = r.projeto;
        $("sucesso-onde").textContent = base ? migalha(juntar(base.replace(/^\/+/, ""), local)) : `JOBS › CLIENTES › ${new Date().getFullYear()} › ${migalha(local)}`;
        mostrar("sucesso");
        ponte.fileOpen(r.caminho); // no app quem abria o Finder era o núcleo
        setTimeout(async () => {
            await api.fechar();
            nome().value = "";
            previa = null;
            criando = false;
            mostrar("form");
            recarregar();
        }, 2200);
    }
    catch (e) {
        criando = false;
        erro = String(e);
        mostrar("form");
        atualizarPrevia();
    }
}
function mostrar(v) {
    for (const id of ["form", "criando", "sucesso"])
        $(`vista-${id}`).hidden = id !== v;
}
async function recarregar() {
    api.indice().then((i) => { indice = i; if (buscando)
        render(); }).catch(() => { });
    api.templates().then((c) => {
        catalogo = c;
        if (!c.templates.some((t) => t.id === templateId))
            templateId = "padrao";
        render();
    }).catch(() => { });
    try {
        nivel = await api.listar(base, local);
        erro = null;
    }
    catch (e) {
        // Pasta sumiu ou servidor caiu: volta para a lista de clientes antes de desistir.
        if (local) {
            local = "";
            return recarregar();
        }
        nivel = null;
        erro = String(e);
    }
    await atualizarPrevia();
}
// ---------- render ----------
const TAG_NOVA = `<span class="tag nova">nova</span>`;
const TAG_EXISTE = `<span class="tag">já existe</span>`;
const SETA = `<svg aria-hidden="true" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M9 6l6 6-6 6"/></svg>`;
const PASTA = `<svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9A1.5 1.5 0 0 1 19.5 19h-15A1.5 1.5 0 0 1 3 17.5z"/></svg>`;
function htmlErro() {
    if (!erro)
        return "";
    const semPasta = erro.startsWith("Não encontrei a pasta CLIENTES") || erro.startsWith("A pasta escolhida não está mais");
    const botoes = semPasta
        ? `<div class="botoes-alerta"><button type="button" class="botao fantasma pequeno" data-destino="ssd">Usar SSD / disco</button><button type="button" class="botao fantasma pequeno" data-destino="outra">Outra pasta…</button><button type="button" class="botao fantasma pequeno" data-acao="recarregar">Tentar de novo</button></div>`
        : "";
    return `<div class="alerta" role="alert"><p>${esc(erro)}</p>${botoes}</div>`;
}
function htmlBusca() {
    resultados = buscar(onde().value);
    if (!resultados.length) {
        return `<p class="vazio">${onde().value.trim() ? "Nada encontrado." : "Digite parte do nome de um cliente, mês ou pasta."}</p>`;
    }
    const titulo = onde().value.trim() ? `Resultados para “${esc(onde().value.trim())}”` : "Recentes";
    return `<p class="secao">${titulo}</p>` + resultados.map((r, i) => {
        const sel = i === selecao ? " selecionado" : "";
        if (r.tipo === "nova")
            return `<button type="button" class="linha acao${sel}" data-i="${i}"><span class="mais">+</span><span class="texto">${esc(r.texto)}</span></button>`;
        return `<button type="button" class="linha resultado${sel}${r.projeto ? " projeto" : ""}" data-i="${i}" ${r.projeto ? 'aria-disabled="true"' : ""}>
      <span class="texto"><span class="nome">${nomeMarcado(r.nome, r.marca)}</span><span class="onde">${esc(r.onde)}${r.projeto ? " · já é um projeto" : ""}</span></span>
      ${r.novo ? `<span class="tag nova">novo neste mês</span>` : ""}${i === selecao && !r.projeto ? `<kbd>↩ entrar</kbd>` : ""}</button>`;
    }).join("");
}
function htmlMigalha() {
    const partes = local ? local.split("/") : [];
    const ano = new Date().getFullYear();
    return `<nav class="migalha" aria-label="Local">` +
        `<button type="button" class="parte" data-ir="" title="${esc(base ?? "")}">${modo === "ssd" ? "Discos" : base ? esc(nomeBase()) : ano}</button>` +
        partes.map((p, i) => `<span class="sep">›</span><button type="button" class="parte" data-ir="${esc(partes.slice(0, i + 1).join("/"))}">${esc(p)}</button>`).join("") +
        `</nav>`;
}
function htmlNivel() {
    // Sem servidor e sem pasta escolhida: o alerta já diz o que fazer.
    if (!nivel && erro)
        return "";
    if (!nivel)
        return htmlMigalha() + `<p class="vazio">Carregando…</p>`;
    let h = htmlMigalha();
    if (nivel.atalho_mes)
        h += `<button type="button" class="linha atalho" data-entrar="${esc(nivel.atalho_mes)}">${PASTA}<span class="texto">Pasta do mês ${esc(nivel.atalho_mes)}</span>${TAG_NOVA}</button>`;
    // No SSD, a raiz lista os discos: o disco do sistema e os do servidor não entram.
    const itens = nivel.itens;
    for (const it of itens) {
        h += it.tipo === "sugestao"
            ? `<button type="button" class="linha sugestao" data-entrar="${esc(it.nome)}">${PASTA}<span class="texto">${esc(it.nome)}</span><span class="tag nova">novo neste mês</span></button>`
            : `<button type="button" class="linha" data-entrar="${esc(it.nome)}">${PASTA}<span class="texto">${esc(it.nome)}</span>${SETA}</button>`;
    }
    if (!itens.length && !nivel.atalho_mes)
        h += `<p class="vazio">${local ? "Nenhuma subpasta. Dá para criar o projeto aqui." : modo === "ssd" ? "Nenhum disco conectado." : base ? "Nenhuma subpasta." : "Nenhum cliente ainda neste ano."}</p>`;
    // Na lista de discos não se cria pasta.
    if (modo === "ssd" && !local)
        return h;
    h += novaSubpasta
        ? `<div class="linha entrada"><span class="mais">+</span><input id="nova-subpasta" type="text" placeholder="${local || base ? "Nome da nova subpasta" : "Nome do novo cliente"}" autocomplete="off" spellcheck="false" /></div>`
        : `<button type="button" class="linha acao" data-acao="nova-subpasta"><span class="mais">+</span><span class="texto">${local || base ? "Nova subpasta…" : "Novo cliente…"}</span></button>`;
    return h;
}
function htmlPrevia(p) {
    let h = "";
    p.partes.forEach((parte, i) => {
        h += `<button type="button" class="linha arvore" style="--nivel:${i}" data-ir="${esc(p.partes.slice(0, i + 1).map((x) => x.nome).join("/"))}">${PASTA}<span class="texto">${esc(parte.nome)}</span>${parte.existe ? TAG_EXISTE : TAG_NOVA}</button>`;
    });
    const n = p.partes.length;
    if (p.conflito) {
        h += `<div class="linha arvore conflito" style="--nivel:${n}">${PASTA}<span class="texto">${esc(p.conflito)}</span><span class="tag perigo">já existe</span></div>`;
        return h;
    }
    h += `<div class="linha arvore projeto-novo" style="--nivel:${n}">${PASTA}<span class="texto">${esc(p.projeto)}</span>${TAG_NOVA}</div>`;
    h += `<div class="grade" style="--nivel:${n + 1}">` +
        p.grupos.map((g) => `<span>${esc(g.nome)}${g.subpastas ? ` <small>· ${g.subpastas}</small>` : ""}</span>`).join("") +
        p.arquivos.map((a) => `<span class="arquivo">+ ${esc(a.split("/").pop())}</span>`).join("") + `</div>`;
    return h;
}
function render() {
    if (criando)
        return;
    const painel = $("painel");
    const nomeAtual = nome().value;
    let corpo;
    let rotulo = "Pastas";
    let micro = "";
    if (buscando) {
        rotulo = "Ir para";
        corpo = htmlBusca();
        micro = "↑ ↓ para escolher, Enter para entrar, Esc para voltar.";
    }
    else if (local && previaNome(nomeAtual) && previa) {
        corpo = htmlPrevia(previa);
        if (previa.conflito)
            micro = "Já existe uma pasta com esse nome (ou muito parecido) aqui. Nada será criado.";
        else
            micro = `${previa.pastas_novas} pastas e ${previa.arquivos.length} ${previa.arquivos.length === 1 ? "arquivo novo" : "arquivos novos"}. Nada existente é alterado.`;
    }
    else {
        corpo = htmlNivel();
        micro = local ? "Escolha uma subpasta ou digite o nome para criar aqui." : modo === "ssd" ? "Escolha o disco." : base ? "Escolha uma subpasta para criar o projeto." : "Escolha o cliente.";
    }
    if (catalogo.avisos.length)
        micro = catalogo.avisos[0].split("\n")[0];
    painel.innerHTML = htmlErro() + corpo;
    $("rotulo-painel").textContent = rotulo;
    const mp = $("micro-painel");
    mp.textContent = micro;
    mp.classList.toggle("aviso", catalogo.avisos.length > 0 || !!previa?.conflito);
    // campo Onde mostra o local quando não está buscando
    if (!buscando) {
        onde().value = local || base ? rotuloLocal(local) : "";
        onde().placeholder = "Digite para achar";
        onde().title = base ? `${base}/${local}` : local ? migalha(local) : "";
        // Caminho longo: mostra o fim (onde o projeto vai nascer), não o começo.
        requestAnimationFrame(() => { if (!buscando)
            onde().scrollLeft = onde().scrollWidth; });
    }
    for (const b of document.querySelectorAll("#vista-form .destino .opcao"))
        b.setAttribute("aria-checked", String(b.dataset.destino === modo));
    $("subtitulo").textContent = modo === "servidor" ? `Cria as pastas em JOBS › CLIENTES › ${new Date().getFullYear()}`
        : modo === "ssd" ? "Cria as pastas num SSD ou disco conectado" : `Cria as pastas em ${base ?? ""}`;
    const pn = previaNome(nomeAtual);
    $("micro-nome").textContent = pn ? `Ficará ${pn}` : "Vira MAIÚSCULO com _";
    const t = catalogo.templates.find((t) => t.id === templateId);
    $("nome-template").textContent = `Template: ${t?.nome ?? "Padrão"}`;
    $("btn-template").disabled = catalogo.templates.length < 2;
    $("btn-criar").disabled = !podeCriar();
    if (novaSubpasta)
        document.getElementById("nova-subpasta")?.focus();
    painel.querySelector(".selecionado")?.scrollIntoView({ block: "nearest" });
}
function abrirMenuTemplate(abrir) {
    const m = $("menu-template");
    m.hidden = !abrir;
    if (!abrir)
        return;
    m.innerHTML = catalogo.templates.map((t) => `<button type="button" role="option" aria-selected="${t.id === templateId}" data-template="${esc(t.id)}"><strong>${esc(t.nome)}</strong>${t.descricao ? `<span>${esc(t.descricao)}</span>` : ""}</button>`).join("");
}
/** Escolher a pasta no Finder: o popover some enquanto o seletor está aberto e volta já no
 * local escolhido. Fora do servidor (SSD), vira pasta livre. */
async function escolherNoFinder() {
    if (criando)
        return;
    buscando = false;
    try {
        const e = await api.escolherPasta(base, local);
        if (e !== null) {
            if (e.base === null) {
                modo = "servidor";
                base = null;
                await irPara(e.local);
            }
            else if (e.base === VOLUMES || e.base.startsWith(VOLUMES + "/")) {
                // Pasta num disco: vira modo SSD, navegável desde o disco.
                modo = "ssd";
                base = VOLUMES;
                await irPara(juntar(e.base.slice(VOLUMES.length + 1), e.local));
            }
            else {
                modo = "outra";
                base = e.base;
                await irPara(e.local);
            }
        }
    }
    catch (x) {
        erro = String(x);
        render();
    }
    finally {
        parent.postMessage({ pastas: "abrir" }, "*"); // o seletor tirou o mouse do painel: ele volta aberto
    }
}
async function trocarDestino(d) {
    if (criando)
        return;
    if (d === "outra")
        return escolherNoFinder();
    modo = d;
    base = d === "ssd" ? VOLUMES : null;
    // Volta ao último lugar usado nesse destino, se houver.
    const ultimo = lerRecentes().find((l) => l.modo === d);
    await irPara(ultimo ? ultimo.local : "", false);
}
// ---------- abas ----------
/** A aba "Logar cartão" (logar.js). Só no Mac: a logagem depende do diskutil e da leitura sem cache do macOS. */
const logar = /Mac/.test(navigator.userAgent) ? window.Logar : null;
let aba = "criar";
function lerAba() {
    try {
        return logar && localStorage.getItem("gerador.aba") === "logar" ? "logar" : "criar";
    }
    catch {
        return "criar";
    }
}
function trocarAba(a) {
    if (criando || (a === "logar" && !logar))
        return;
    aba = a;
    try {
        localStorage.setItem("gerador.aba", a);
    }
    catch { }
    for (const b of document.querySelectorAll(".abas [data-aba]"))
        b.setAttribute("aria-selected", String(b.dataset.aba === a));
    $("vista-logar").hidden = a !== "logar";
    if (a === "logar") {
        for (const id of ["form", "criando", "sucesso"])
            $(`vista-${id}`).hidden = true;
        logar.abrir();
    }
    else {
        mostrar("form");
        recarregar();
    }
}
// ---------- eventos ----------
function ligar() {
    for (const b of document.querySelectorAll(".abas [data-aba]"))
        b.addEventListener("click", () => trocarAba(b.dataset.aba));
    // Botões de destino no topo e no alerta de servidor ausente.
    document.addEventListener("click", (e) => {
        const b = e.target.closest("[data-destino]");
        if (b)
            trocarDestino(b.dataset.destino);
    });
    $("btn-cancelar").addEventListener("click", () => api.fechar());
    // Escolher a pasta no Finder: o popover some enquanto o seletor está aberto e volta já no local escolhido.
    const btnEscolher = $("btn-escolher");
    btnEscolher.addEventListener("mousedown", (e) => e.preventDefault());
    btnEscolher.addEventListener("click", escolherNoFinder);
    $("btn-criar").addEventListener("click", criar);
    const o = onde();
    o.addEventListener("focus", () => {
        // A janela recuperando o foco redispara este evento: não apaga uma busca em andamento.
        if (buscando)
            return;
        buscando = true;
        selecao = 0;
        o.value = "";
        o.placeholder = local ? migalha(local) : "Digite para achar";
        render();
    });
    o.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== o && buscando) {
        buscando = false;
        render();
    } }, 120));
    o.addEventListener("input", () => { selecao = 0; render(); });
    o.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown") {
            e.preventDefault();
            selecao = Math.min(selecao + 1, resultados.length - 1);
            render();
        }
        else if (e.key === "ArrowUp") {
            e.preventDefault();
            selecao = Math.max(selecao - 1, 0);
            render();
        }
        else if (e.key === "Enter") {
            e.preventDefault();
            const r = resultados[selecao];
            if (r)
                escolher(r);
        }
        else if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            buscando = false;
            nome().focus();
            render();
        }
    });
    let espera;
    nome().addEventListener("input", () => {
        render();
        clearTimeout(espera);
        espera = window.setTimeout(atualizarPrevia, 120);
    });
    nome().addEventListener("keydown", (e) => { if (e.key === "Enter") {
        e.preventDefault();
        if (podeCriar())
            criar();
    } });
    // Cliques no painel: mousedown com preventDefault para o campo de busca não perder o foco antes.
    $("painel").addEventListener("mousedown", (e) => {
        if (e.target.closest("button"))
            e.preventDefault();
    });
    $("painel").addEventListener("click", async (e) => {
        const b = e.target.closest("button");
        if (!b)
            return;
        if (b.dataset.i !== undefined)
            return escolher(resultados[Number(b.dataset.i)]);
        if (b.dataset.ir !== undefined)
            return irPara(b.dataset.ir, false);
        if (b.dataset.entrar !== undefined)
            return irPara(juntar(local, b.dataset.entrar), false);
        if (b.dataset.acao === "nova-subpasta") {
            novaSubpasta = true;
            render();
        }
        if (b.dataset.acao === "recarregar") {
            erro = null;
            render();
            recarregar();
        }
        if (b.dataset.acao === "escolher")
            escolherNoFinder();
    });
    $("painel").addEventListener("keydown", async (e) => {
        const alvo = e.target;
        if (alvo.id !== "nova-subpasta")
            return;
        if (e.key === "Escape") {
            e.stopPropagation();
            novaSubpasta = false;
            render();
        }
        if (e.key === "Enter" && alvo.value.trim()) {
            try {
                await irPara(await api.novaPasta(base, local, alvo.value));
            }
            catch (x) {
                erro = String(x);
                render();
            }
        }
    });
    $("btn-template").addEventListener("click", () => abrirMenuTemplate($("menu-template").hidden === true));
    $("menu-template").addEventListener("click", (e) => {
        const b = e.target.closest("[data-template]");
        if (!b)
            return;
        templateId = b.dataset.template;
        abrirMenuTemplate(false);
        atualizarPrevia();
    });
    window.addEventListener("keydown", (e) => {
        if (e.key !== "Escape")
            return;
        if (!$("menu-template").hidden)
            return abrirMenuTemplate(false);
        if (!criando)
            api.fechar();
    });
    // A ilha do Orbit não recebe teclado sozinha: pede o foco quando se clica num campo de texto.
    const campo = (t) => t && t.matches && t.matches("input[type=text]");
    document.addEventListener("mousedown", (e) => { if (campo(e.target)) ponte.focus(true); }, true);
    document.addEventListener("focusout", (e) => { if (campo(e.target)) ponte.focus(false); }, true);
}
/** Cada vez que a aba aparece no painel: dados novos do servidor (como a cada abertura do popover). */
function aoMostrar() {
    if (!api || criando)
        return;
    if (aba === "logar") {
        logar.abrir();
        return;
    }
    recarregar();
}
async function iniciar() {
    $("ano").textContent = String(new Date().getFullYear());
    api = apiOrbit;
    // "SSD / disco" navega pelos discos em /Volumes: só existe no Mac. No Windows fica "Outra pasta…".
    if (!/Mac/.test(navigator.userAgent))
        document.querySelector('[data-destino="ssd"]').hidden = true;
    // Sem a aba "Logar cartão" (fora do Mac, ou logar.js não carregou) não há o que trocar.
    if (!logar)
        document.querySelector(".abas").hidden = true;
    ligar();
    if (logar)
        logar.iniciar();
    // Abre no último destino usado neste Mac (servidor, SSD ou outra pasta).
    const u = lerUltimo();
    if (u) {
        modo = u.modo;
        base = u.base;
        local = u.local;
    }
    render();
    await recarregar();
    if (lerAba() === "logar")
        trocarAba("logar");
}
iniciar(); // o script vem no fim da página, depois de shared/embed.js (a ponte do Orbit)
