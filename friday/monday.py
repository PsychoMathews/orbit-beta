"""Monday: os jobs da produtora (quadro geral, o macro) e as etapas da ilha de edição (quadro da ilha, o micro).

- **Macro**: o quadro geral de jobs, que toda a produtora usa. O Orbit lê: nome, cliente, status, prazo, quem
  está na pós. Escreve só o Status (pela ligação abaixo) e quem está na pós (ao repassar ou começar um vídeo).
- **Ligação** (`ligar`): a etapa da ilha e o Status do geral andam juntos. O Status tem dois donos, como no fluxo
  da coordenação: a **edição** marca Em andamento, Revisão interna e Link disponível; o **atendimento** marca
  Editar, Ajustar, Em validação, Aprovado e o resto. Mudou a etapa, o Status muda na hora; mudou o Status no
  Monday, o Orbit de quem está no vídeo acerta a etapa (`conciliar`).
- **Micro**: um quadro só da ilha, com uma linha por vídeo em que alguém da ilha pegou e a etapa do trabalho
  (`ETAPAS`). Quem está de fora da ilha não precisa ver.
- **Tarefa**: o modelo vem do Devz OS (o sistema da coordenação): cada pessoa tem um vídeo atual por vez, e os
  gestos são Começar, Pausar e Pronta para revisar (`comecar`, `pausar`, `pronta`). Vídeo sem editor é da fila
  comum, e qualquer um da ilha pode pegar. Aqui não se mede tempo nem ausência.
- Cada pessoa usa o **próprio token** do Monday (Configurações > Monday): o que ela muda sai no nome dela. O token
  fica só neste computador (`monday.json` na pasta de dados, como o login do Google).
- Para a pessoa, ligar o Monday é **um passo só**: conectar a conta. O resto o Orbit acha sozinho:
  - os dois quadros, a conta compartilhada e o endereço da conta são combinados pela pasta da equipe no servidor
    (`<pasta da equipe>/monday.json`): quem configura primeiro grava, os outros só conectam;
  - sem nada combinado, o Orbit procura os quadros pelo nome entre os que a conta enxerga (`_achar`) e, na dúvida,
    oferece a lista para escolher (`quadros`), sem ninguém colar link;
  - o quadro da ilha é privado: quem já está nele inclui sozinho quem da equipe ligou o Monday (`incluir_na_ilha`).
- O vídeo em que a pessoa diz estar ("estou neste") vai junto no status da equipe, ao lado do DaVinci. Com a opção
  ligada, a etapa acompanha a página do Resolve (Edit → Editando, Color → Colorindo...).

As colunas são achadas pelo tipo e pelo título, não por números fixos: nenhum identificador da empresa mora no
código. Só conversa com a API do Monday (`API`), e os testes trocam `_enviar` por um Monday de mentira.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import unicodedata
from pathlib import Path

log = logging.getLogger(__name__)

API = os.environ.get("ORBIT_MONDAY_URL") or "https://api.monday.com/v2"
VERSAO_API = "2026-10"

# As etapas da ilha, na ordem do trabalho. (nome, cor do Monday, cor na tela se o quadro não disser, é o fim?)
ETAPAS = [
    ("Na fila", "american_gray", "#808080", False),
    ("Decupando", "egg_yolk", "#ffcb00", False),
    ("Editando", "bright_blue", "#579bfc", False),
    ("Colorindo", "sofia_pink", "#ff158a", False),
    ("Áudio", "purple", "#a25ddc", False),
    ("Renderizando", "working_orange", "#fdab3d", False),
    ("Revisão interna", "dark_purple", "#784bd1", False),
    ("Enviado", "chili_blue", "#66ccff", False),
    ("Ajustes", "stuck_red", "#e2445c", False),
    ("Aprovado", "done_green", "#00c875", True),
]
NOMES_ETAPAS = [e[0] for e in ETAPAS]
FIM = "Aprovado"
# Página do Resolve → etapa, para quem liga "acompanhar o DaVinci". Media e Fusion não dizem a etapa.
PAGINA_ETAPA = {"cut": "Editando", "edit": "Editando", "color": "Colorindo", "fairlight": "Áudio"}
# Começar um vídeo: parado ou novo vira Editando; o que já tinha saído da ilha (revisão, enviado, aprovado) volta
# como Ajustes; no meio do trabalho, fica onde está.
PARADO, DEVOLVIDO = ("", "Na fila"), ("Revisão interna", "Enviado", "Aprovado")
# ---- A ligação entre a etapa (ilha) e o Status (quadro geral) ----
# O que cada etapa pede ao quadro geral. São os três status que a edição marca; Na fila e Aprovado não pedem nada
# (quem diz que um vídeo vai ser editado, ou que foi aprovado, é o atendimento).
TRABALHANDO = ("Decupando", "Editando", "Colorindo", "Áudio", "Renderizando", "Ajustes")
ETAPA_STATUS = {**{e: "Em andamento" for e in TRABALHANDO}, "Revisão interna": "Revisão interna", "Enviado": "Link disponível"}
# O papel de cada rótulo de Status, pelo nome sem acento. "Editar" e "Ajustar" são coisas diferentes: editar é
# trabalho novo para a ilha, ajustar é um vídeo que já saiu e voltou. O rótulo antigo, com os dois juntos, ainda vale.
PAPEIS = {"em andamento": "andamento", "revisao interna": "revisao", "link disponivel": "link",
          "editar": "editar", "fila": "editar", "ajustar": "ajustar", "ajuste": "ajustar", "ajustes": "ajustar",
          "editar/ajustar": "editar_ajustar", "em validacao": "validacao", "aprovado": "aprovado"}
DA_EDICAO = {"andamento": "Editando", "revisao": "Revisão interna", "link": "Enviado"}  # papel → etapa
SAIU = ("Revisão interna", "Enviado", "Aprovado")  # etapas em que o vídeo já saiu da mão do editor
ESPERA_CONCILIAR = 120  # segundos entre uma conferida e outra das minhas linhas contra o quadro geral
ESTAVEL = 150  # segundos na mesma página antes de mudar a etapa sozinho (ninguém vira "Colorindo" por espiar o Color)

# Colunas do quadro da ilha: (chave, título, tipo no Monday)
COLUNAS_ILHA = [("etapa", "Etapa", "status"), ("editor", "Editor", "people"), ("projeto", "Projeto", "text"),
                ("job", "Job", "link"), ("jobid", "Job ID", "text")]

VALE_JOBS = 45   # segundos que a lista do quadro geral vale sem perguntar de novo
VALE_ILHA = 12
VALE_QUADRO = 600
VALE_LISTA = 300  # a lista de quadros da conta (para escolher nas Configurações)
NOME_ILHA = "Ilha de edição"
# Uma equipe do Monday com um destes nomes (sem acento) é a lista de editores: quem pode receber um vídeo.
EQUIPES_DA_ILHA = ("pos", "pos-producao", "pos producao", "ilha", "ilha de edicao", "edicao", "editores")
ESPERA_INCLUIR = 120  # segundos entre uma conferida e outra de quem falta no quadro da ilha

_trava = threading.RLock()
_cfg = {"token": "", "eu": None, "geral": "", "ilha": "", "auto": False, "atual": None, "editar": False,
        "compartilhada": "", "conta": "", "editores": [], "freela": ""}
COMBINADO = ("geral", "ilha", "compartilhada", "conta", "editores", "freela")  # o que vai para a pasta da equipe (nunca o token)
_cache = {"quadros": {}, "jobs": None, "jobs_t": 0.0, "ilha": None, "ilha_t": 0.0, "usuarios": None, "usuarios_t": 0.0,
          "lista": None, "lista_t": 0.0, "membros": None, "equipes": None, "equipes_t": 0.0}
_estado = {"erro": "", "carregado": False, "pagina": "", "pagina_desde": 0.0, "incluir_t": 0.0, "recusados": set(),
           "procurado": False, "conciliar_t": 0.0, "falhou": set(), "vistos": None, "toquei": set(), "novidades_t": 0.0}
_pasta_equipe = None  # função que devolve a pasta da equipe; quem liga é o bot (aqui não se importa o resto)


class Erro(Exception):
    """Algo que a pessoa precisa saber (sem token, quadro errado, o Monday recusou)."""


# ---------- o que fica guardado ----------
def _arquivo() -> Path:
    env = os.environ.get("ORBIT_MONDAY_FILE")
    if env:
        return Path(env)
    from .paths import DATA_DIR
    return DATA_DIR / "monday.json"


def _carregar() -> None:
    if _estado["carregado"]:
        return
    _estado["carregado"] = True
    try:
        d = json.loads(_arquivo().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(d, dict):
        for k in _cfg:
            if k in d:
                _cfg[k] = d[k]


def _salvar() -> None:
    arquivo = _arquivo()
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        temporario = arquivo.with_suffix(".tmp")
        temporario.write_text(json.dumps(_cfg, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.chmod(temporario, 0o600)  # tem o token: só o dono lê
        except OSError:
            pass
        os.replace(temporario, arquivo)
    except OSError as e:
        log.warning("Monday: não consegui guardar a configuração (%s)", e)


def ligar_pasta_equipe(funcao) -> None:
    """O bot diz onde é a pasta da equipe, para os Orbits combinarem os quadros por ela."""
    global _pasta_equipe
    _pasta_equipe = funcao


def _combinado() -> dict:
    """Os quadros que a equipe combinou (arquivo na pasta da equipe). Vazio se não há pasta ou arquivo."""
    if _pasta_equipe is None:
        return {}
    try:
        d = json.loads((Path(_pasta_equipe()) / "monday.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _combinar() -> None:
    """Grava na pasta da equipe, se ela existe, o que vale para todos (`COMBINADO`): nunca o token."""
    if _pasta_equipe is None or not any(_cfg[k] for k in COMBINADO):
        return
    try:
        pasta = Path(_pasta_equipe())
        if not pasta.is_dir():
            return
        atual = _combinado()
        novo = {k: _cfg[k] or atual.get(k) for k in COMBINADO if _cfg[k] or atual.get(k)}
        if novo != atual:
            temporario = pasta / f".monday.{os.getpid()}.tmp"
            temporario.write_text(json.dumps(novo), encoding="utf-8")
            os.replace(temporario, pasta / "monday.json")
    except OSError:
        log.debug("Monday: não gravei os quadros na pasta da equipe", exc_info=True)


def _quadro(qual: str) -> str:
    """O número do quadro `geral` ou `ilha`: o deste computador ou, se não tiver, o combinado pela equipe."""
    _carregar()
    return str(_cfg[qual] or _combinado().get(qual) or "")


def _conta() -> str:
    """O endereço da conta no Monday (o "nome" em nome.monday.com): o deste computador ou o combinado pela equipe."""
    _carregar()
    conta = str(_cfg["conta"] or _combinado().get("conta") or "").lower()
    return conta if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", conta) else ""


def pagina_do_token() -> str:
    """Onde a pessoa copia o próprio token: o Centro de Desenvolvedores da conta. Sem saber a conta ainda (o
    primeiro Orbit da equipe), a entrada do Monday, e de lá é foto › Desenvolvedores."""
    conta = _conta()
    return f"https://{conta}.monday.com/apps/manage/tokens" if conta else "https://auth.monday.com/login"


def _compartilhadas() -> set:
    """Quem, no Monday, é conta de todo mundo (a "conta da edição"): vídeo só com ela está sem editor."""
    _carregar()
    nomes = [_sem_acento(n) for n in str(_cfg["compartilhada"] or _combinado().get("compartilhada") or "").split(",")]
    nomes = [n for n in nomes if n]
    return {i for i, nome in _usuarios().items() if _sem_acento(nome) in nomes} if nomes else set()


def _numero(texto) -> str:
    """Aceita o número do quadro ou o link dele (…/boards/123456…)."""
    texto = str(texto or "").strip()
    achado = re.search(r"boards/(\d+)", texto) or re.fullmatch(r"(\d+)", texto)
    if texto and not achado:
        raise Erro("Não entendi o quadro: cole o link dele no Monday ou só o número.")
    return achado.group(1) if achado else ""


# ---------- conversa com o Monday ----------
def _enviar(consulta: str, variaveis: dict, token: str) -> dict:
    """Uma chamada à API. Os testes trocam esta função por um Monday de mentira."""
    import httpx
    resposta = httpx.post(API, json={"query": consulta, "variables": variaveis}, timeout=25,
                          headers={"Authorization": token, "API-Version": VERSAO_API, "Content-Type": "application/json"})
    if resposta.status_code == 401:
        raise Erro("O Monday recusou o token. Gere um novo e conecte de novo.")
    if resposta.status_code == 429:
        raise Erro("O Monday pediu para esperar um pouco (muitas chamadas). Tente de novo em um minuto.")
    try:
        return resposta.json()
    except ValueError:
        raise Erro(f"O Monday respondeu algo que não entendi (HTTP {resposta.status_code}).")


def _chamar(consulta: str, variaveis: dict | None = None, token: str | None = None) -> dict:
    _carregar()
    token = token or _cfg["token"]
    if not token:
        raise Erro("Conecte o seu Monday em Configurações › Monday.")
    try:
        corpo = _enviar(consulta, variaveis or {}, token)
    except Erro:
        raise
    except Exception as e:
        raise Erro(f"Sem resposta do Monday ({type(e).__name__}). A internet está funcionando?")
    erros = corpo.get("errors") if isinstance(corpo, dict) else None
    if erros:
        mensagem = "; ".join(str((e or {}).get("message") or e) for e in erros)[:300]
        if "not authenticated" in mensagem.lower():
            raise Erro("O Monday recusou o token. Confira se copiou inteiro, ou gere um novo.")
        raise Erro(f"O Monday recusou: {mensagem}")
    if not isinstance(corpo, dict) or not isinstance(corpo.get("data"), dict):
        raise Erro(str((corpo or {}).get("error_message") or "O Monday respondeu sem dados.")[:300])
    return corpo["data"]


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn").lower().strip()


Q_EU = "query OrbitEu { me { id name account { slug } } }"
Q_QUADROS = """query OrbitQuadros($pagina: Int!) { boards(limit: 100, page: $pagina, state: active, order_by: used_at) {
  id name type board_kind workspace { name } } }"""
Q_EQUIPES = "query OrbitEquipes { teams { id name users { id name } } }"
Q_MEMBROS = "query OrbitMembros($id: ID!) { boards(ids: [$id]) { board_kind owners { id } subscribers { id } } }"
Q_USUARIOS = "query OrbitUsuarios { users(limit: 300) { id name } }"
Q_QUADRO = """query OrbitQuadro($id: ID!) { boards(ids: [$id]) { id name url hierarchy_type
  columns { id title type settings_str } groups { id title } } }"""
_CAMPOS = """id name url updated_at group { id title }
  parent_item { id name parent_item { id name parent_item { id name parent_item { id name } } } }
  column_values(ids: $colunas%s) { id text
    ... on StatusValue { index }
    ... on BatteryValue { battery_value { key count } }
    ... on PeopleValue { persons_and_teams { id kind } }
    ... on TimelineValue { from to }
    ... on DateValue { date }
    ... on LinkValue { url } }"""


def _q_itens(niveis: bool) -> str:
    """A leitura de um quadro. Nos quadros de vários níveis, pede todos os níveis e as colunas calculadas."""
    escopo = ', hierarchy_scope_config: "allItems"' if niveis else ""
    campos = _CAMPOS % (", capabilities: [CALCULATED]" if niveis else "")
    return ("query OrbitItens($id: ID!, $colunas: [String!], $filtro: ItemsQuery) { boards(ids: [$id]) { "
            "items_page(limit: 500, query_params: $filtro%s) { cursor items { %s } } } }" % (escopo, campos))


def _q_mais(niveis: bool) -> str:
    campos = _CAMPOS % (", capabilities: [CALCULATED]" if niveis else "")
    return ("query OrbitMais($cursor: String!, $colunas: [String!]) { next_items_page(limit: 500, cursor: $cursor) "
            "{ cursor items { %s } } }" % campos)


# ---------- os quadros ----------
def _ler_quadro(numero: str, novo: bool = False) -> dict:
    """Nome, colunas e etiquetas de um quadro. Vale por alguns minutos: a estrutura quase nunca muda."""
    guardado = _cache["quadros"].get(numero)
    if guardado and not novo and time.time() - guardado["t"] < VALE_QUADRO:
        return guardado
    quadros = _chamar(Q_QUADRO, {"id": numero}).get("boards") or []
    if not quadros:
        raise Erro(f"Não achei o quadro {numero} no Monday, ou a sua conta não tem acesso a ele.")
    q = quadros[0]
    colunas = []
    for c in q.get("columns") or []:
        try:
            ajustes = json.loads(c.get("settings_str") or "{}")
        except ValueError:
            ajustes = {}
        colunas.append({"id": c["id"], "titulo": c.get("title") or "", "tipo": c.get("type") or "", "ajustes": ajustes})
    quadro = {"t": time.time(), "id": str(q["id"]), "nome": q.get("name") or "", "url": q.get("url") or "",
              "niveis": q.get("hierarchy_type") == "multi_level", "colunas": colunas,
              "grupos": [{"id": g["id"], "titulo": g.get("title") or ""} for g in q.get("groups") or []]}
    _cache["quadros"][numero] = quadro
    return quadro


def quadros(novo: bool = False) -> list[dict]:
    """Os quadros que a conta enxerga, do mais usado para o menos: para escolher da lista, sem colar link.
    `provavel` marca os que têm cara de quadro geral de jobs."""
    if _cache["lista"] is not None and not novo and time.time() - _cache["lista_t"] < VALE_LISTA:
        return _cache["lista"]
    lista = []
    for pagina in (1, 2, 3):  # até 300 quadros: os mais usados vêm primeiro
        lote = _chamar(Q_QUADROS, {"pagina": pagina}).get("boards") or []
        for q in lote:
            if (q.get("type") or "board") != "board":
                continue  # documentos e os quadros escondidos de subelementos
            lista.append({"id": str(q["id"]), "nome": q.get("name") or "", "pasta": (q.get("workspace") or {}).get("name") or "",
                          "privado": q.get("board_kind") in ("private", "share"), "provavel": "job" in _sem_acento(q.get("name") or "")})
        if len(lote) < 100:
            break
    _cache.update(lista=lista, lista_t=time.time())
    return lista


def pessoas() -> list[dict]:
    """Quem está na conta do Monday, por nome (para escolher a conta compartilhada)."""
    return sorted(({"id": i, "nome": n} for i, n in _usuarios().items() if n), key=lambda p: _sem_acento(p["nome"]))


def _achar() -> None:
    """Logo depois de conectar: se ninguém disse ainda quais são os quadros, procura pelo nome entre os que a conta
    enxerga. Só decide sozinho quando há um candidato só; na dúvida, fica para a pessoa escolher da lista."""
    if _quadro("geral") and _quadro("ilha"):
        return
    try:
        lista = quadros(novo=True)
        if not _quadro("ilha"):  # um quadro com o nome e as colunas que o Orbit cria
            for q in lista:
                if _sem_acento(q["nome"]) != _sem_acento(NOME_ILHA):
                    continue
                cols = _colunas_ilha(_ler_quadro(q["id"]))
                if cols["etapa"] and cols["jobid"]:
                    _cfg["ilha"] = q["id"]
                    break
        if not _quadro("geral"):
            candidatos = [q for q in lista if q["provavel"] and q["id"] != _quadro("ilha")]
            if len(candidatos) == 1:
                _cfg["geral"] = candidatos[0]["id"]
    except Erro as e:
        log.info("Monday: não procurei os quadros sozinho (%s)", e)


def _coluna(quadro: dict, tipo: str, *titulos: str) -> dict | None:
    """A coluna desse tipo com um dos títulos (sem ligar para acento e maiúscula); sem título pedido, a primeira."""
    do_tipo = [c for c in quadro["colunas"] if c["tipo"] == tipo]
    for titulo in titulos:
        for c in do_tipo:
            if _sem_acento(c["titulo"]) == _sem_acento(titulo):
                return c
    return do_tipo[0] if do_tipo and not titulos else None


def _etiquetas(coluna: dict | None) -> dict:
    """As etiquetas de uma coluna de status: {índice: {nome, cor, fim}}."""
    if not coluna:
        return {}
    a = coluna["ajustes"]
    cores, fins = a.get("labels_colors") or {}, {str(i) for i in a.get("done_colors") or []}
    return {str(i): {"nome": nome, "cor": (cores.get(str(i)) or {}).get("color") or "#808080", "fim": str(i) in fins}
            for i, nome in (a.get("labels") or {}).items() if nome}


def _colunas_geral(quadro: dict) -> dict:
    return {"status": _coluna(quadro, "status", "Status") or _coluna(quadro, "status"),
            "pos": _coluna(quadro, "people", "Pós", "Pos", "Pós-produção", "Edição", "Editor") or _coluna(quadro, "people"),
            "prazo": _coluna(quadro, "timeline", "Deadline", "Prazo") or _coluna(quadro, "timeline"),
            "proxima": _coluna(quadro, "date", "Próxima versão", "Entrega") or _coluna(quadro, "date"),
            "link": _coluna(quadro, "link", "Link da entrega") or _coluna(quadro, "link")}


def _colunas_ilha(quadro: dict) -> dict:
    return {chave: _coluna(quadro, tipo, titulo) for chave, titulo, tipo in COLUNAS_ILHA}


def _todos(numero: str, colunas: list[str], filtro: dict | None, niveis: bool) -> list[dict]:
    dados = _chamar(_q_itens(niveis), {"id": numero, "colunas": colunas, "filtro": filtro})
    pagina = ((dados.get("boards") or [{}])[0] or {}).get("items_page") or {}
    itens = list(pagina.get("items") or [])
    voltas = 0
    while pagina.get("cursor") and voltas < 10:  # até 5.500 linhas: mais que isso não é uma lista para a ilha
        pagina = _chamar(_q_mais(niveis), {"cursor": pagina["cursor"], "colunas": colunas}).get("next_items_page") or {}
        itens += pagina.get("items") or []
        voltas += 1
    return itens


def _valores(item: dict) -> dict:
    return {v["id"]: v for v in item.get("column_values") or []}


def _pessoas(valor: dict | None) -> list[str]:
    return [str(p["id"]) for p in (valor or {}).get("persons_and_teams") or [] if p.get("kind") == "person"]


def _dia(texto) -> str:
    return str(texto or "")[:10]


def _papel(status) -> str:
    """O papel de um rótulo de Status do quadro geral ("" para os que a ligação não usa: Stand by, Caiu...)."""
    return PAPEIS.get(re.sub(r"\s*/\s*", "/", _sem_acento(status)), "")


def ligar(etapa: str, status: str) -> tuple[str | None, str | None]:
    """A regra da ligação, sem chamar o Monday. Para a linha de um vídeo na ilha (`etapa`) e o Status dele no quadro
    geral, devolve (etapa nova, status novo), com None onde nada muda. Nunca devolve os dois."""
    papel, pede = _papel(status), ETAPA_STATUS.get(etapa)
    if papel in DA_EDICAO:  # status da edição: vale a ilha; se a etapa não pede nada, a ilha acompanha o geral
        if pede:
            return (None, None if _papel(pede) == papel else pede)
        return (DA_EDICAO[papel], None)
    if papel == "editar":  # trabalho novo: o que já tinha saído volta para a fila; o que está na mão segue
        return ("Na fila", None) if etapa in SAIU else (None, pede if etapa in TRABALHANDO else None)
    if papel == "ajustar":
        return (None, None) if etapa == "Ajustes" else ("Ajustes", None)
    if papel == "editar_ajustar":  # rótulo antigo: depois de sair da ilha é ajuste; antes, é edição
        return ("Ajustes", None) if etapa in SAIU else (None, None)
    if papel == "validacao":  # foi para o cliente: a parte da ilha acabou
        return ("Enviado", None) if etapa in TRABALHANDO or etapa == "Revisão interna" else (None, None)
    if papel == "aprovado":
        return (None, None) if etapa == "Aprovado" else ("Aprovado", None)
    return (None, None)


def _usuarios() -> dict:
    """Número → nome de quem está na conta do Monday. Vale por uma hora."""
    if _cache["usuarios"] is None or time.time() - _cache["usuarios_t"] > 3600:
        try:
            _cache["usuarios"] = {str(u["id"]): u.get("name") or "" for u in _chamar(Q_USUARIOS).get("users") or []}
            _cache["usuarios_t"] = time.time()
        except Erro:
            if _cache["usuarios"] is None:
                return {}
    return _cache["usuarios"]


def _equipes() -> list[dict]:
    """As equipes da conta do Monday, com quem está em cada uma. Vale por uma hora."""
    if _cache["equipes"] is None or time.time() - _cache["equipes_t"] > 3600:
        try:
            _cache["equipes"] = [{"id": str(t["id"]), "nome": t.get("name") or "",
                                  "pessoas": [str(u["id"]) for u in t.get("users") or []]} for t in _chamar(Q_EQUIPES).get("teams") or []]
            _cache["equipes_t"] = time.time()
        except Erro:
            if _cache["equipes"] is None:
                return []
    return _cache["equipes"]


def _freelas() -> set:
    """A conta do Monday que representa quem é de fora (freela): não é de ninguém da casa, mas recebe vídeo."""
    _carregar()
    nome = _sem_acento(str(_cfg["freela"] or _combinado().get("freela") or ""))
    return {i for i, n in _usuarios().items() if _sem_acento(n) == nome} if nome else set()


def editores() -> dict:
    """Quem pode receber um vídeo (a lista de "Repassar para"), inclusive quem ainda não pegou nenhum. Pela ordem:
    os escolhidos em Ajustes da equipe; senão, uma equipe do Monday chamada Pós, Ilha, Edição ou Editores; senão, a
    conta inteira. A conta de todo mundo nunca entra; a dos freelas entra sempre, no fim, como "Freela".
    {"fonte", "equipe", "pessoas": [{"id", "nome", "freela"?}]}"""
    _carregar()
    nomes, fora = _usuarios(), _compartilhadas()
    escolhidos = [str(i) for i in (_cfg["editores"] or _combinado().get("editores") or []) if str(i) in nomes]
    fonte, equipe, ids = "escolhidos", "", escolhidos
    if not ids:
        achada = next((t for t in _equipes() if _sem_acento(t["nome"]) in EQUIPES_DA_ILHA and t["pessoas"]), None)
        fonte, equipe, ids = ("equipe", achada["nome"], achada["pessoas"]) if achada else ("conta", "", list(nomes))
    freelas = _freelas() - fora
    gente = sorted(({"id": i, "nome": nomes[i]} for i in dict.fromkeys(ids) if i in nomes and i not in fora | freelas and nomes[i]),
                   key=lambda p: _sem_acento(p["nome"]))
    gente += [{"id": i, "nome": "Freela", "freela": True} for i in sorted(freelas)]
    return {"fonte": fonte, "equipe": equipe, "pessoas": gente}


def jobs(novo: bool = False) -> list[dict]:
    """Os vídeos em aberto do quadro geral: só as linhas de ponta (o que de fato se edita), com o caminho acima."""
    numero = _quadro("geral")
    if not numero:
        raise Erro("Falta dizer qual é o quadro geral de jobs (Configurações › Monday).")
    if _cache["jobs"] is not None and not novo and time.time() - _cache["jobs_t"] < VALE_JOBS:
        return _cache["jobs"]
    quadro = _ler_quadro(numero)
    cols = _colunas_geral(quadro)
    etiquetas = _etiquetas(cols["status"])
    fechados = [int(i) for i, e in etiquetas.items() if e["fim"]]
    filtro = None
    if cols["status"] and fechados:
        filtro = {"rules": [{"column_id": cols["status"]["id"], "compare_value": fechados, "operator": "not_any_of"}]}
    itens = _todos(numero, [c["id"] for c in cols.values() if c], filtro, quadro["niveis"])
    pais = {str(i["parent_item"]["id"]) for i in itens if i.get("parent_item")}
    nomes = _usuarios()
    lista = []
    for item in itens:
        if str(item["id"]) in pais:
            continue  # é uma pasta de outros itens (campanha, dia de gravação), não um vídeo
        v = _valores(item)
        st = v.get(cols["status"]["id"]) if cols["status"] else None
        indice = None
        if st is not None:
            bateria = st.get("battery_value")
            if bateria:
                if len(bateria) != 1 or int(bateria[0].get("count") or 0) != 1:
                    continue  # soma de vários filhos: também é pasta, os filhos é que ficaram fora do filtro
                indice = str(bateria[0]["key"])
            elif st.get("index") is not None:
                indice = str(st["index"])
        if indice is not None and etiquetas.get(indice, {}).get("fim"):
            continue
        caminho, pais_do_item, pai = [], [], item.get("parent_item")
        while pai:
            caminho.insert(0, pai.get("name") or "")
            pais_do_item.insert(0, {"id": str(pai.get("id") or ""), "nome": pai.get("name") or ""})
            pai = pai.get("parent_item")
        gente = _pessoas(v.get(cols["pos"]["id"])) if cols["pos"] else []
        prazo = v.get(cols["prazo"]["id"]) if cols["prazo"] else None
        lista.append({
            "id": str(item["id"]), "nome": item.get("name") or "", "url": item.get("url") or "",
            "cliente": (item.get("group") or {}).get("title") or "", "caminho": caminho, "pais": pais_do_item,
            "status": ({"nome": etiquetas[indice]["nome"], "cor": etiquetas[indice]["cor"]} if indice in etiquetas else None),
            "pos": gente, "posNomes": [nomes.get(p) or "?" for p in gente],
            "prazo": _dia((prazo or {}).get("to")), "inicio": _dia((prazo or {}).get("from")),
            "proxima": _dia((v.get(cols["proxima"]["id"]) or {}).get("date")) if cols["proxima"] else "",
            "atualizado": item.get("updated_at") or "",
        })
    lista.sort(key=lambda j: (_sem_acento(j["cliente"]), [_sem_acento(c) for c in j["caminho"]], _sem_acento(j["nome"])))
    _cache.update(jobs=lista, jobs_t=time.time())
    return lista


def ilha(novo: bool = False) -> list[dict]:
    """As linhas do quadro da ilha: um vídeo, a etapa e quem está nele."""
    numero = _quadro("ilha")
    if not numero:
        return []
    if _cache["ilha"] is not None and not novo and time.time() - _cache["ilha_t"] < VALE_ILHA:
        return _cache["ilha"]
    try:
        quadro = _ler_quadro(numero)
    except Erro as e:
        if "não achei o quadro" in str(e).lower() and not _cfg["ilha"]:  # o da equipe, que é privado
            raise Erro("Você ainda não está no quadro da ilha. O Orbit de quem já está nele te inclui sozinho em "
                       "um ou dois minutos; se demorar, peça para te convidarem no quadro, no Monday.")
        raise
    cols = _colunas_ilha(quadro)
    if not cols["etapa"] or not cols["jobid"]:
        raise Erro("O quadro da ilha não tem as colunas “Etapa” (status) e “Job ID” (texto). Foi criado pelo Orbit?")
    etiquetas = _etiquetas(cols["etapa"])
    nomes = _usuarios()
    lista = []
    for item in _todos(numero, [c["id"] for c in cols.values() if c], None, quadro["niveis"]):
        v = _valores(item)
        indice = (v.get(cols["etapa"]["id"]) or {}).get("index")
        etapa = etiquetas.get(str(indice), {}) if indice is not None else {}
        gente = _pessoas(v.get(cols["editor"]["id"])) if cols["editor"] else []
        lista.append({"id": str(item["id"]), "nome": item.get("name") or "", "url": item.get("url") or "",
                      "job": ((v.get(cols["jobid"]["id"]) or {}).get("text") or "").strip(),
                      "projeto": (v.get(cols["projeto"]["id"]) or {}).get("text") or "" if cols["projeto"] else "",
                      "etapa": etapa.get("nome") or "", "cor": etapa.get("cor") or "#808080",
                      "editores": gente, "editoresNomes": [nomes.get(p) or "?" for p in gente],
                      "atualizado": item.get("updated_at") or ""})
    _cache.update(ilha=lista, ilha_t=time.time())
    return lista


def etapas() -> list[dict]:
    """As etapas com a cor que o quadro da ilha usa (ou a padrão, enquanto o quadro não existe)."""
    cores = {}
    numero = _quadro("ilha")
    if numero and numero in _cache["quadros"]:
        cores = {e["nome"]: e["cor"] for e in _etiquetas(_colunas_ilha(_cache["quadros"][numero])["etapa"]).values()}
    return [{"nome": nome, "cor": cores.get(nome) or cor, "fim": fim} for nome, _, cor, fim in ETAPAS]


# ---------- escrever (o quadro da ilha; no geral, só o Status e só com `editar` ligado) ----------
M_CRIAR_QUADRO = """mutation OrbitCriarQuadro($nome: String!, $tipo: BoardKind!, $pasta: ID, $descricao: String) {
  create_board(board_name: $nome, board_kind: $tipo, workspace_id: $pasta, description: $descricao, empty: true) { id } }"""
M_CRIAR_ETAPA = """mutation OrbitCriarEtapa($quadro: ID!, $titulo: String!, $etiquetas: [CreateStatusLabelInput!]!) {
  create_status_column(board_id: $quadro, title: $titulo, defaults: { labels: $etiquetas }) { id } }"""
M_CRIAR_COLUNA = """mutation OrbitCriarColuna($quadro: ID!, $titulo: String!, $tipo: ColumnType!, $padrao: JSON) {
  create_column(board_id: $quadro, title: $titulo, column_type: $tipo, defaults: $padrao) { id } }"""
M_CRIAR_GRUPO = "mutation OrbitCriarGrupo($quadro: ID!, $nome: String!) { create_group(board_id: $quadro, group_name: $nome) { id } }"
M_CRIAR_ITEM = """mutation OrbitCriarItem($quadro: ID!, $grupo: String, $nome: String!, $valores: JSON) {
  create_item(board_id: $quadro, group_id: $grupo, item_name: $nome, column_values: $valores) { id } }"""
M_MUDAR = """mutation OrbitMudar($quadro: ID!, $item: ID!, $valores: JSON!) {
  change_multiple_column_values(board_id: $quadro, item_id: $item, column_values: $valores) { id } }"""
Q_PASTA = "query OrbitPasta($id: ID!) { boards(ids: [$id]) { workspace_id } }"
M_INCLUIR = """mutation OrbitIncluir($quadro: ID!, $pessoas: [ID!]!) {
  add_users_to_board(board_id: $quadro, user_ids: $pessoas, kind: subscriber) { id } }"""


def criar_ilha(nome: str = NOME_ILHA) -> dict:
    """Cria o quadro da ilha no Monday, fechado, no nome de quem está conectado, com as etapas prontas. Fechado quer
    dizer privado; num plano do Monday sem quadro privado (o Standard), compartilhável, que também só aparece para
    quem foi incluído. Nunca cria um quadro aberto para a conta inteira por conta própria."""
    with _trava:
        if _quadro("ilha"):
            raise Erro("Já existe um quadro da ilha configurado. Para criar outro, apague o número dele primeiro.")
        pasta = None
        if _quadro("geral"):  # no mesmo workspace do quadro geral
            pasta = ((_chamar(Q_PASTA, {"id": _quadro("geral")}).get("boards") or [{}])[0] or {}).get("workspace_id")
        descricao = ("Etapas da ilha de edição, vídeo a vídeo. Quem mexe aqui é o Orbit: cada linha é um vídeo do "
                     "quadro geral de jobs (coluna Job ID). Para a ilha se enxergar, não para cobrança.")
        pedido = {"nome": nome.strip() or NOME_ILHA, "pasta": pasta, "descricao": descricao}
        try:
            numero = str(_chamar(M_CRIAR_QUADRO, {**pedido, "tipo": "private"})["create_board"]["id"])
        except Erro as e:
            if "unauthorized" not in str(e).lower():
                raise
            log.info("Monday: a conta não cria quadro privado (%s); criando compartilhável", e)
            try:
                numero = str(_chamar(M_CRIAR_QUADRO, {**pedido, "tipo": "share"})["create_board"]["id"])
            except Erro as e2:
                raise Erro("O Monday não deixou a sua conta criar um quadro fechado (nem privado, nem compartilhável). "
                           f"Peça a um administrador, ou crie o quadro lá e escolha ele aqui. ({e2})") from e2
        # Etiquetas nos índices 0-4 e 6-10: o 5 é o "vazio" do Monday.
        indices = [0, 1, 2, 3, 4, 6, 7, 8, 9, 10]
        etiquetas = [{"label": n, "color": cor, "index": i, "is_done": fim} for (n, cor, _, fim), i in zip(ETAPAS, indices)]
        try:
            _chamar(M_CRIAR_ETAPA, {"quadro": numero, "titulo": "Etapa", "etiquetas": etiquetas})
        except Erro as e:
            # Jeito antigo da API: as cores saem as do Monday para cada índice, mas os nomes ficam certos.
            log.info("Monday: criando a coluna Etapa pelo jeito antigo (%s)", e)
            padrao = json.dumps({"labels": {str(i): n for n, i in zip(NOMES_ETAPAS, indices)}})
            _chamar(M_CRIAR_COLUNA, {"quadro": numero, "titulo": "Etapa", "tipo": "status", "padrao": padrao})
        for _, titulo, tipo in COLUNAS_ILHA[1:]:
            _chamar(M_CRIAR_COLUNA, {"quadro": numero, "titulo": titulo, "tipo": tipo, "padrao": None})
        _cfg["ilha"] = numero
        _salvar()
        _combinar()
        _cache.update(ilha=None)
        quadro = _ler_quadro(numero, novo=True)
        if not quadro["grupos"]:
            _chamar(M_CRIAR_GRUPO, {"quadro": numero, "nome": "Em andamento"})
            quadro = _ler_quadro(numero, novo=True)
        return {"id": numero, "nome": quadro["nome"], "url": quadro["url"]}


def incluir_na_ilha(ids, agora: float | None = None) -> list[str]:
    """O quadro da ilha é privado. Aqui, quem já está nele inclui quem da equipe ligou o Monday no Orbit (os
    números vêm do status da equipe) e ainda não enxerga o quadro: ninguém precisa convidar um a um no Monday.
    Devolve quem foi incluído agora. Quase sempre não chama o Monday: só quando aparece alguém novo."""
    agora = time.time() if agora is None else agora
    with _trava:
        if not conectado():
            return []
        numero = _quadro("ilha")
        pedidos = {str(i) for i in ids or [] if i} - {str(_cfg["eu"]["id"])}
        if not numero or not pedidos:
            return []
        if _cache["membros"] is not None and pedidos <= _cache["membros"] | _estado["recusados"]:
            return []
        if agora - _estado["incluir_t"] < ESPERA_INCLUIR:
            return []
        _estado["incluir_t"] = agora
        quadro = ((_chamar(Q_MEMBROS, {"id": numero}).get("boards") or [None])[0])
        if not quadro:
            return []  # nem eu enxergo o quadro: não sou eu quem inclui
        membros = {str(u["id"]) for u in (quadro.get("owners") or []) + (quadro.get("subscribers") or [])}
        if quadro.get("board_kind") == "public":
            membros |= pedidos  # quadro aberto: a conta inteira já enxerga
        conhecidos = set(_usuarios())  # só gente desta conta do Monday (o status da equipe é só um arquivo)
        _estado["recusados"] |= {i for i in pedidos if conhecidos and i not in conhecidos}
        _cache["membros"] = membros
        faltam = sorted(pedidos - membros - _estado["recusados"])
        if not faltam:
            return []
        try:
            _chamar(M_INCLUIR, {"quadro": numero, "pessoas": faltam})
        except Erro as e:  # sem permissão para convidar: outro Orbit (o do dono do quadro) faz
            _estado["recusados"] |= set(faltam)
            log.info("Monday: não incluí %s no quadro da ilha (%s)", ", ".join(faltam), e)
            return []
        _cache["membros"] = membros | set(faltam)
        log.info("Monday: incluí no quadro da ilha: %s", ", ".join(faltam))
        return faltam


def _eu() -> str:
    _carregar()
    if not (_cfg["eu"] or {}).get("id"):
        raise Erro("Conecte o seu Monday em Configurações › Monday.")
    return str(_cfg["eu"]["id"])


def definir_etapa(job: str, etapa: str, entrar: bool = True, quem: str | None = None, espelhar: bool = True) -> dict:
    """Põe o vídeo `job` (do quadro geral) na etapa pedida, no quadro da ilha. Cria a linha se ainda não existe.
    `entrar` põe quem está conectado (ou `quem`) como editor da linha, sem tirar quem já estava. Com `espelhar`, o
    Status do quadro geral acompanha (`ETAPA_STATUS`); se o geral recusar, a etapa fica e volta um `aviso`."""
    job = str(job or "").strip()
    if etapa not in NOMES_ETAPAS:
        raise Erro(f"Etapa desconhecida: {etapa}")
    with _trava:
        eu = str(quem or _eu())
        _eu()
        numero = _quadro("ilha")
        if not numero:
            raise Erro("Ainda não há um quadro da ilha. Crie em Configurações › Monday.")
        quadro = _ler_quadro(numero)
        cols = _colunas_ilha(quadro)
        if not cols["etapa"] or not cols["jobid"]:
            raise Erro("O quadro da ilha não tem as colunas “Etapa” e “Job ID”.")
        if etapa not in [e["nome"] for e in _etiquetas(cols["etapa"]).values()]:
            raise Erro(f"O quadro da ilha não tem a etapa “{etapa}”. Crie essa etiqueta na coluna Etapa, no Monday.")
        linha = next((i for i in ilha(novo=True) if i["job"] == job), None)
        valores = {cols["etapa"]["id"]: {"label": etapa}}
        editores = list(linha["editores"]) if linha else []
        if entrar and cols["editor"] and eu not in editores:
            editores.append(eu)
            valores[cols["editor"]["id"]] = {"personsAndTeams": [{"id": int(p), "kind": "person"} for p in editores]}
        if linha:
            if linha["etapa"] == etapa and len(valores) == 1:
                return {**linha, "aviso": _devolver(job, etapa) if espelhar else ""}
            _chamar(M_MUDAR, {"quadro": numero, "item": linha["id"], "valores": json.dumps(valores)})
        else:
            origem = next((j for j in jobs() if j["id"] == job), None)
            if origem is None:
                raise Erro("Não achei esse vídeo entre os jobs em aberto do quadro geral.")
            if cols["projeto"]:
                valores[cols["projeto"]["id"]] = " › ".join([origem["cliente"], *origem["caminho"]])
            if cols["job"] and origem["url"]:
                valores[cols["job"]["id"]] = {"url": origem["url"], "text": "Abrir no quadro geral"}
            valores[cols["jobid"]["id"]] = job
            grupo = quadro["grupos"][0]["id"] if quadro["grupos"] else None
            _chamar(M_CRIAR_ITEM, {"quadro": numero, "grupo": grupo, "nome": origem["nome"][:250],
                                   "valores": json.dumps(valores)})
        _cache.update(ilha=None)
        atual = _cfg.get("atual")
        if atual and atual.get("id") == job:
            _cfg["atual"] = None if etapa == FIM else {**atual, "etapa": etapa}
            _salvar()
        nova = next((i for i in ilha(novo=True) if i["job"] == job), {"job": job, "etapa": etapa})
        return {**nova, "aviso": _devolver(job, etapa) if espelhar else ""}


def _tirar_da_pos(job: str, pessoa: str) -> str:
    """Tira a pessoa da coluna de pós do vídeo, no quadro geral (os outros ficam). Falha vira aviso."""
    try:
        numero = _quadro("geral")
        origem = next((j for j in jobs() if j["id"] == job), None) if numero else None
        coluna = _colunas_geral(_ler_quadro(numero))["pos"] if origem else None
        if not coluna or pessoa not in origem["pos"]:
            return ""
        gente = [p for p in origem["pos"] if p != pessoa]
        _chamar(M_MUDAR, {"quadro": numero, "item": job, "valores": json.dumps(
            {coluna["id"]: {"personsAndTeams": [{"id": int(p), "kind": "person"} for p in gente]}})})
        _cache.update(jobs=None)
        _estado["toquei"].add(str(job))  # mudança minha: não vira notificação para mim
        return ""
    except Erro as e:
        return f"Saiu da ilha, mas não da pós do quadro geral: {e}"


def tirar(job: str, pessoa: str) -> dict:
    """Tira uma pessoa do vídeo, qualquer uma: da linha da ilha (a linha e a etapa ficam, para quem continuar) e da
    pós do quadro geral. Serve também para quem só estava na pós, sem linha na ilha."""
    _estado["toquei"].add(str(job))
    job, pessoa = str(job or "").strip(), str(pessoa or "").strip()
    with _trava:
        eu = _eu()
        numero = _quadro("ilha")
        linha = next((i for i in ilha(novo=True) if i["job"] == job), None) if numero else None
        if pessoa == eu and (_cfg.get("atual") or {}).get("id") == job:
            _cfg["atual"] = None
            _salvar()
        if linha and pessoa in linha["editores"]:
            coluna = _colunas_ilha(_ler_quadro(numero))["editor"]
            resto = [p for p in linha["editores"] if p != pessoa]
            _chamar(M_MUDAR, {"quadro": numero, "item": linha["id"], "valores": json.dumps(
                {coluna["id"]: {"personsAndTeams": [{"id": int(p), "kind": "person"} for p in resto]}})})
            _cache.update(ilha=None)
            linha = next((i for i in ilha(novo=True) if i["job"] == job), None)
        return {**(linha or {"job": job, "editores": []}), "aviso": _tirar_da_pos(job, pessoa)}


def largar(job: str) -> dict:
    """Tira quem está conectado do vídeo."""
    return tirar(job, _eu())


def opcoes_status() -> list[dict]:
    """As etiquetas do Status do quadro geral, na ordem do quadro (o que a célula oferece)."""
    numero = _quadro("geral")
    if not numero or not conectado():
        return []
    try:
        etiquetas = _etiquetas(_colunas_geral(_ler_quadro(numero))["status"])
    except Erro:
        return []
    return [etiquetas[i] for i in sorted(etiquetas, key=lambda x: int(x) if x.isdigit() else 0)]


def definir_status(job: str, rotulo: str) -> dict:
    """Muda o Status de um vídeo no quadro geral (sai no nome de quem está conectado)."""
    job, rotulo = str(job or "").strip(), str(rotulo or "").strip()
    with _trava:
        _eu()
        numero = _quadro("geral")
        if not numero:
            raise Erro("Falta dizer qual é o quadro geral de jobs (Configurações › Monday).")
        coluna = _colunas_geral(_ler_quadro(numero))["status"]
        if not coluna:
            raise Erro("O quadro geral não tem uma coluna de Status.")
        nomes = [e["nome"] for e in _etiquetas(coluna).values()]
        certo = next((n for n in nomes if _sem_acento(n) == _sem_acento(rotulo)), None)
        if certo is None:
            raise Erro(f"O quadro geral não tem o status “{rotulo}”.")
        origem = next((j for j in jobs() if j["id"] == job), None)
        if origem is None:
            raise Erro("Não achei esse vídeo entre os jobs em aberto do quadro geral.")
        if (origem["status"] or {}).get("nome") != certo:
            _chamar(M_MUDAR, {"quadro": numero, "item": job, "valores": json.dumps({coluna["id"]: {"label": certo}})})
            _cache.update(jobs=None)
            _estado["toquei"].add(str(job))  # mudança minha: não vira notificação para mim
        return {"id": job, "status": certo}


def _devolver(job: str, etapa: str) -> str:
    """A ligação ilha → geral: o Status que a etapa pede (`ETAPA_STATUS`). Uma falha aqui não desfaz o que a pessoa
    fez na ilha: volta como aviso. Vídeo que não está entre os abertos do geral não tem o que espelhar."""
    rotulo = ETAPA_STATUS.get(etapa)
    if not rotulo or not _quadro("geral"):
        return ""
    try:
        if next((j for j in jobs() if j["id"] == job), None) is None:
            return ""
        definir_status(job, rotulo)
        return ""
    except Erro as e:
        return f"A etapa mudou, mas o Status do quadro geral não: {e}"


def _por_na_pos(job: str, pessoa: str) -> str:
    """Põe a pessoa na coluna de pós do vídeo, no quadro geral (sem tirar ninguém). Falha vira aviso."""
    try:
        numero = _quadro("geral")
        origem = next((j for j in jobs() if j["id"] == job), None) if numero else None
        coluna = _colunas_geral(_ler_quadro(numero))["pos"] if origem else None
        if not coluna or pessoa in origem["pos"]:
            return ""
        gente = [*origem["pos"], pessoa]
        _chamar(M_MUDAR, {"quadro": numero, "item": job, "valores": json.dumps(
            {coluna["id"]: {"personsAndTeams": [{"id": int(p), "kind": "person"} for p in gente]}})})
        _cache.update(jobs=None)
        _estado["toquei"].add(str(job))  # mudança minha: não vira notificação para mim
        return ""
    except Erro as e:
        return f"Entrou na ilha, mas não na pós do quadro geral: {e}"


def atribuir(job: str, pessoa: str) -> dict:
    """Pôr uma pessoa no vídeo (pode ser quem está conectado), sem tirar ninguém: ela entra como editora na linha da
    ilha (que nasce em Na fila, se não existe) e na pós do quadro geral, e passa a ver o vídeo em "Meus"."""
    _estado["toquei"].add(str(job))
    job, pessoa = str(job or "").strip(), str(pessoa or "").strip()
    with _trava:
        _eu()
        if pessoa not in _usuarios():
            raise Erro("Não achei essa pessoa na conta do Monday.")
        linha = next((i for i in ilha(novo=True) if i["job"] == job), None)
        nova = definir_etapa(job, (linha or {}).get("etapa") or "Na fila", quem=pessoa, espelhar=False)
        return {**nova, "aviso": _por_na_pos(job, pessoa)}


def conciliar(agora: float | None = None) -> list[dict]:
    """A ligação geral → ilha, e o conserto do que foi mudado direto no Monday: confere as linhas da ilha em que
    quem está conectado é editor contra o Status do quadro geral e aplica `ligar`. Cada Orbit cuida só das linhas
    do seu dono, então a mudança sai no nome de quem está no vídeo e dois Orbits não escrevem a mesma coisa.
    Devolve o que mudou: [{"job", "nome", "etapa" ou "status"}]."""
    agora = time.time() if agora is None else agora
    with _trava:
        if not conectado() or not _quadro("ilha") or not _quadro("geral"):
            return []
        if agora - _estado["conciliar_t"] < ESPERA_CONCILIAR:
            return []
        _estado["conciliar_t"] = agora
        eu = str(_cfg["eu"]["id"])
        linhas = ilha(novo=True)
        atual = (_cfg.get("atual") or {}).get("id")
        if atual and any(i["job"] == atual and eu not in i["editores"] for i in linhas):
            _cfg["atual"] = None  # alguém me tirou do vídeo em que eu estava
            _salvar()
        minhas = [i for i in linhas if eu in i["editores"] and i["job"]]
        if not minhas:
            return []
        geral = {j["id"]: j for j in jobs(novo=True)}
        mudou = []
        for linha in minhas:
            origem = geral.get(linha["job"])
            if not origem or not origem["status"]:
                continue
            etapa, status = ligar(linha["etapa"], origem["status"]["nome"])
            chave = (linha["job"], etapa or status)
            if not (etapa or status) or chave in _estado["falhou"]:
                continue
            try:
                if etapa:
                    definir_etapa(linha["job"], etapa, entrar=False, espelhar=False)
                    mudou.append({"job": linha["job"], "nome": linha["nome"], "etapa": etapa})
                else:
                    definir_status(linha["job"], status)
                    mudou.append({"job": linha["job"], "nome": linha["nome"], "status": status})
            except Erro as e:  # sem permissão, rótulo que o quadro não tem: não insiste a cada volta
                _estado["falhou"].add(chave)
                log.info("Monday: não acertei %s (%s)", linha["nome"], e)
        return mudou


# ---------- novidades (viram notificação na ilha) ----------

MAX_NOVIDADES = 4  # mais que isso de uma vez vira um aviso só (ex.: voltei das férias)


def _arquivo_vistos() -> Path:
    a = _arquivo()
    return a.with_name(a.stem + "-vistos.json")


def _ler_vistos(eu: str) -> dict | None:
    try:
        d = json.loads(_arquivo_vistos().read_text(encoding="utf-8"))
        return d["jobs"] if str(d.get("eu")) == eu and isinstance(d.get("jobs"), dict) else None
    except (OSError, ValueError, KeyError):
        return None


def novidades() -> list[dict]:
    """O que mudou nos meus vídeos desde a última conferida, para virar notificação: puseram um vídeo comigo, me
    tiraram de um, o Status de um vídeo meu mudou (o atendimento pediu ajuste, aprovou...) ou ele saiu dos abertos.
    O que eu mesmo mudei pelo Orbit não conta. A primeira conferida só tira o retrato (ninguém recebe a lista inteira),
    e o retrato fica guardado: o que mudou com o Orbit fechado aparece quando ele abre.
    Devolve [{"job", "tipo": entrou|saiu|status|fechou|varios, "texto", "link"}]."""
    with _trava:
        if not conectado() or not _quadro("geral"):
            return []
        eu = _eu()
        if eu in _compartilhadas():
            return []  # a conta de todo mundo não é "de alguém": tudo seria novidade
        lista = jobs()
        da_ilha = {i["job"] for i in (ilha() if _quadro("ilha") else []) if eu in i["editores"] and i["job"]}
        agora = {j["id"]: {"nome": j["nome"], "cliente": j["cliente"], "status": (j["status"] or {}).get("nome") or "", "url": j["url"]}
                 for j in lista if eu in j["pos"] or j["id"] in da_ilha}
        antes = _estado["vistos"] if _estado["vistos"] is not None else _ler_vistos(eu)
        toquei, _estado["toquei"] = _estado["toquei"], set()
        _estado["vistos"] = agora
        if agora != antes:
            try:
                _arquivo_vistos().write_text(json.dumps({"eu": eu, "jobs": agora}, ensure_ascii=False), encoding="utf-8")
            except OSError:
                log.debug("Monday: não gravei o retrato das novidades", exc_info=True)
        if antes is None:
            return []
        abertos = {j["id"] for j in lista}
        nome = lambda j: f"{j['nome']} ({j['cliente']})" if j.get("cliente") else j["nome"]  # noqa: E731
        saida = []
        for id_, j in agora.items():
            velho = antes.get(id_)
            if id_ in toquei:
                continue
            if velho is None:
                saida.append({"job": id_, "tipo": "entrou", "link": j["url"],
                              "texto": f"Você entrou em {nome(j)}." + (f" Status: {j['status']}." if j["status"] else "")})
            elif j["status"] and velho.get("status") != j["status"]:
                saida.append({"job": id_, "tipo": "status", "link": j["url"], "texto": f"{nome(j)} mudou para {j['status']}."})
        for id_, velho in antes.items():
            if id_ in agora or id_ in toquei:
                continue
            if id_ in abertos:
                saida.append({"job": id_, "tipo": "saiu", "link": velho.get("url") or "", "texto": f"Você saiu de {nome(velho)}."})
            else:
                saida.append({"job": id_, "tipo": "fechou", "link": velho.get("url") or "",
                              "texto": f"{nome(velho)} saiu dos vídeos em aberto (aprovado ou encerrado)."})
        if len(saida) > MAX_NOVIDADES:
            nomes = ", ".join(agora.get(n["job"], antes.get(n["job"], {})).get("nome", "?") for n in saida[:3])
            return [{"job": "", "tipo": "varios", "link": "", "texto": f"{len(saida)} novidades nos seus vídeos: {nomes} e mais {len(saida) - 3}."}]
        return saida


def comecar(job: str) -> dict:
    """Começar (ou retomar) um vídeo: ele vira o vídeo atual de quem está conectado, que entra como editor."""
    job = str(job or "").strip()
    with _trava:
        _eu()
        linha = next((i for i in ilha(novo=True) if i["job"] == job), None)
        antes = linha["etapa"] if linha else ""
        nova = definir_etapa(job, "Editando" if antes in PARADO else "Ajustes" if antes in DEVOLVIDO else antes)
        atual = definir_atual(job)
        return {"atual": atual, "aviso": nova.get("aviso") or _por_na_pos(job, str(_cfg["eu"]["id"]))}


def pausar() -> None:
    """Parar o vídeo atual sem mudar a etapa (almoço, outra demanda): ninguém fica "editando" sem estar."""
    definir_atual(None)


def pronta(job: str) -> dict:
    """Pronta para revisar: a etapa vira Revisão interna e o vídeo deixa de ser o atual."""
    job = str(job or "").strip()
    with _trava:
        linha = definir_etapa(job, "Revisão interna")
        if (_cfg.get("atual") or {}).get("id") == job:
            definir_atual(None)
        return {"linha": linha, "aviso": linha.get("aviso") or ""}


def definir_atual(job: str | None) -> dict | None:
    """Diz em qual vídeo a pessoa está agora ("estou neste"). Vai para o status da equipe, ao lado do DaVinci."""
    with _trava:
        _carregar()
        if not job:
            _cfg["atual"] = None
        else:
            job = str(job)
            origem = next((j for j in jobs() if j["id"] == job), None)
            linha = next((i for i in ilha() if i["job"] == job), None)
            if origem is None and linha is None:
                raise Erro("Não achei esse vídeo.")
            _cfg["atual"] = {"id": job, "nome": (origem or linha)["nome"],
                             "cliente": origem["cliente"] if origem else "", "etapa": linha["etapa"] if linha else ""}
        _salvar()
        _estado.update(pagina="", pagina_desde=0.0)
        return _cfg["atual"]


# ---------- ligar, configurar, resumir ----------
def conectar(token: str) -> dict:
    """Confere o token no Monday e guarda. Devolve quem é a pessoa."""
    token = str(token or "").strip()
    if len(token) < 20:
        raise Erro("Isso não parece um token do Monday. Copie o token inteiro.")
    eu = _chamar(Q_EU, token=token).get("me") or {}
    if not eu.get("id"):
        raise Erro("O Monday não disse quem é o dono desse token.")
    with _trava:
        _carregar()
        _cfg.update(token=token, eu={"id": str(eu["id"]), "nome": eu.get("name") or ""},
                    conta=str((eu.get("account") or {}).get("slug") or _cfg["conta"] or ""))
        _limpar_cache()
        _estado["procurado"] = True
        _achar()  # os quadros, se a equipe ainda não combinou
        _salvar()
        _combinar()
    return _cfg["eu"]


def desconectar() -> None:
    with _trava:
        _carregar()
        _cfg.update(token="", eu=None, atual=None)
        _salvar()
        _limpar_cache()


def _limpar_cache() -> None:
    _cache.update(quadros={}, jobs=None, ilha=None, usuarios=None, lista=None, membros=None, equipes=None)
    _estado.update(erro="", incluir_t=0.0, recusados=set(), procurado=False, conciliar_t=0.0, falhou=set())


def configurar(dados: dict) -> dict:
    """Quadros (número ou link; vazio volta ao combinado pela equipe) e a opção de acompanhar o DaVinci."""
    with _trava:
        _carregar()
        for qual in ("geral", "ilha"):
            if qual in dados:
                numero = _numero(dados[qual])
                if numero and _cfg["token"]:
                    _ler_quadro(numero, novo=True)  # confere que existe e que a conta enxerga
                _cfg[qual] = numero
                _cache.update(jobs=None, ilha=None)
        if "auto" in dados:
            _cfg["auto"] = bool(dados["auto"])
            _estado.update(pagina="", pagina_desde=0.0)
        if "editar" in dados:
            _cfg["editar"] = bool(dados["editar"])
        if "compartilhada" in dados:
            _cfg["compartilhada"] = str(dados["compartilhada"] or "").strip()[:120]
            if not _cfg["compartilhada"]:
                _esquecer_combinado("compartilhada")  # "nenhuma" vale para a equipe, não só para este computador
        if "freela" in dados:
            _cfg["freela"] = str(dados["freela"] or "").strip()[:120]
            if not _cfg["freela"]:
                _esquecer_combinado("freela")
        if "editores" in dados:
            conhecidos = _usuarios()
            _cfg["editores"] = [str(i) for i in dict.fromkeys(dados["editores"] or []) if str(i) in conhecidos][:60]
            if not _cfg["editores"]:
                _esquecer_combinado("editores")
        _salvar()
        _combinar()
    return resumo()


def _esquecer_combinado(chave: str) -> None:
    """Tira uma chave do arquivo da equipe (o vazio daqui, sozinho, voltaria a valer o combinado)."""
    if _pasta_equipe is None:
        return
    try:
        atual = _combinado()
        if chave in atual:
            pasta = Path(_pasta_equipe())
            temporario = pasta / f".monday.{os.getpid()}.tmp"
            temporario.write_text(json.dumps({k: v for k, v in atual.items() if k != chave}), encoding="utf-8")
            os.replace(temporario, pasta / "monday.json")
    except OSError:
        log.debug("Monday: não mexi no arquivo da equipe", exc_info=True)


def conectado() -> bool:
    _carregar()
    return bool(_cfg["token"] and _cfg["eu"])


def resumo() -> dict:
    """O que as Configurações mostram: quem está conectado e quais quadros valem. Nunca devolve o token."""
    _carregar()
    def quadro(qual):
        numero = _quadro(qual)
        if not numero:
            return None
        guardado = _cache["quadros"].get(numero) or next((q for q in _cache["lista"] or [] if q["id"] == numero), {})
        return {"id": numero, "nome": guardado.get("nome") or "", "url": guardado.get("url") or "",
                "daEquipe": not _cfg[qual]}
    return {"conectado": conectado(), "eu": _cfg["eu"], "geral": quadro("geral"), "ilha": quadro("ilha"),
            "auto": bool(_cfg["auto"]), "editar": bool(_cfg["editar"]), "atual": _cfg["atual"], "erro": _estado["erro"],
            "compartilhada": str(_cfg["compartilhada"] or _combinado().get("compartilhada") or ""),
            "freela": str(_cfg["freela"] or _combinado().get("freela") or ""),
            "conta": _conta(), "paginaToken": pagina_do_token(),
            "editoresEscolhidos": [str(i) for i in (_cfg["editores"] or _combinado().get("editores") or [])]}


def publico() -> dict:
    """O que vai no status da equipe: quem sou no Monday e em qual vídeo estou. Vazio sem conexão."""
    if not conectado():
        return {}
    atual = _cfg.get("atual")
    return {"id": str(_cfg["eu"]["id"]), "job": dict(atual) if atual else None}


def info(novo: bool = False) -> dict:
    """Tudo o que a aba Monday mostra."""
    dados = {**resumo(), "etapas": etapas(), "jobs": [], "ilhaItens": [], "statusOpcoes": [], "agora": time.time()}
    if not dados["conectado"]:
        return dados
    if not _estado["procurado"] and not (_quadro("geral") and _quadro("ilha") and _conta()):
        # Quem já estava conectado (de uma versão antiga, ou a pasta da equipe estava fora): procura uma vez.
        with _trava:
            _estado["procurado"] = True
            antes = (_cfg["geral"], _cfg["ilha"], _cfg["conta"])
            if not _conta():
                try:
                    _cfg["conta"] = str((((_chamar(Q_EU).get("me") or {}).get("account")) or {}).get("slug") or "")
                except Erro:
                    pass
            _achar()
            if (_cfg["geral"], _cfg["ilha"], _cfg["conta"]) != antes:
                _salvar()
                _combinar()
                dados.update(resumo())
    try:
        if _quadro("geral"):
            dados["jobs"] = jobs(novo)
        dados["ilhaItens"] = ilha(novo)
        _estado["erro"] = ""
    except Erro as e:
        _estado["erro"] = str(e)
    porjob = {i["job"]: i for i in dados["ilhaItens"] if i["job"]}
    eu = str((_cfg["eu"] or {}).get("id") or "")
    de_todos = _compartilhadas()
    for j in dados["jobs"]:
        linha = porjob.get(j["id"])
        j["etapa"] = linha["etapa"] if linha else ""
        j["editores"] = linha["editores"] if linha else []
        j["editoresNomes"] = linha["editoresNomes"] if linha else []
        j["linha"] = linha["url"] if linha else ""
        j["meu"] = eu in j["pos"] or eu in j["editores"]
        # Fila comum: ninguém da ilha pegou e, na pós, não há ninguém (ou só a conta de todo mundo).
        j["livre"] = not j["editores"] and not [p for p in j["pos"] if p not in de_todos]
    quem = editores()
    return {**dados, **resumo(), "etapas": etapas(), "statusOpcoes": opcoes_status(), "deTodos": sorted(de_todos),
            "editores": quem["pessoas"], "editoresFonte": quem["fonte"], "editoresEquipe": quem["equipe"]}


def acompanhar(pagina: str, renderizando: bool, agora: float | None = None) -> str | None:
    """Com "acompanhar o DaVinci" ligado e um vídeo marcado como atual: a etapa que a página do Resolve pede, depois
    de `ESTAVEL` segundos nela. Devolve a etapa a aplicar, ou None. Não chama o Monday (quem chama é `run`)."""
    _carregar()
    atual = _cfg.get("atual")
    if not (_cfg["auto"] and atual and conectado()):
        return None
    agora = time.time() if agora is None else agora
    chave = "render" if renderizando else str(pagina or "").lower()
    if chave != _estado["pagina"]:
        _estado.update(pagina=chave, pagina_desde=agora)
        return None
    pedida = "Renderizando" if renderizando else PAGINA_ETAPA.get(chave)
    if not pedida or pedida == atual.get("etapa"):
        return None
    # Render conta na hora; página nova só depois de um tempo nela. Nunca volta um vídeo já enviado ou aprovado.
    if not renderizando and agora - _estado["pagina_desde"] < ESTAVEL:
        return None
    if atual.get("etapa") in ("Enviado", "Aprovado", "Revisão interna") and not renderizando:
        return None
    if atual.get("etapa") == "Decupando" and pedida == "Editando":
        return None  # decupa-se na mesma página em que se edita: quem diz que a decupagem acabou é a pessoa
    return pedida


async def run() -> None:
    """Enquanto o bot está ligado: acompanha o DaVinci para quem pediu e mantém o status da equipe em dia."""
    import asyncio

    from . import equipe, orbit
    ligar_pasta_equipe(equipe.pasta)
    while True:
        try:
            equipe.definir_extra("monday", publico())
            if conectado() and _quadro("ilha"):  # quem da equipe ligou o Monday e ainda não está no quadro da ilha
                gente = [(p.get("monday") or {}).get("id") for p in (await asyncio.to_thread(equipe.info))["pessoas"] if p["online"] and not p["eu"]]
                if any(gente) and await asyncio.to_thread(incluir_na_ilha, gente):
                    orbit.publish("monday", motivo="equipe")
            if conectado() and time.time() - _estado["conciliar_t"] >= ESPERA_CONCILIAR:
                mudou = await asyncio.to_thread(conciliar)  # o atendimento pediu ajuste, aprovou, mandou editar...
                if mudou:
                    log.info("Monday: acertei pela ligação com o quadro geral: %s", mudou)
                    orbit.publish("monday", motivo="ligacao")
            if conectado() and time.time() - _estado["novidades_t"] >= ESPERA_CONCILIAR:
                _estado["novidades_t"] = time.time()
                from . import gamemode
                for n in await asyncio.to_thread(novidades):  # puseram um vídeo comigo, o status mudou...
                    if gamemode.allows("monday"):
                        orbit.publish("notify", text=n["texto"], kind="monday", link=n["link"])
                    else:
                        gamemode.hold(n["texto"], "monday")
            if conectado() and _cfg["auto"] and _cfg.get("atual"):
                dv = await orbit.resolve_data(playing=False)
                if dv.get("running"):
                    etapa = acompanhar(dv.get("page") or "", bool(dv.get("rendering")))
                    if etapa:
                        linha = await asyncio.to_thread(definir_etapa, _cfg["atual"]["id"], etapa)
                        log.info("Monday: %s → %s (pela página do DaVinci)", _cfg["atual"]["nome"] if _cfg.get("atual") else linha.get("nome"), etapa)
                        orbit.publish("monday", motivo="etapa")
        except Erro as e:
            _estado["erro"] = str(e)
        except Exception:
            log.debug("Monday: falha no acompanhamento", exc_info=True)
        await asyncio.sleep(10)
