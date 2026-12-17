"""Offload: a ponte do Orbit com o app de logagem de cartão da produtora (um app à parte, opcional).

O Orbit não copia cartão por aqui: quem copia, confere e gera os relatórios é o Offload. Esta ponte só conversa
com ele pelo contrato que o próprio Offload publica (README dele, seção "Para o Orbit", a partir da versão 1.2.2):

- `GET http://127.0.0.1:47821/status`, sem senha: `{app: "movid-offload", versao, api, controle}`. Diz que o
  Offload está aberto e se o interruptor "Deixar o Claude Code e o Orbit controlarem o Offload" está ligado.
- `conexao.json`, nos dados do Offload, só enquanto o interruptor está ligado: `{url, senha, versao, api}`.
- `POST /mcp` com `Authorization: Bearer <senha>`: os comandos `listar_cartoes`, `listar_destinos`, `comecar_job`,
  `status` e `ejetar_cartao`. Interruptor desligado = 403; senha trocada = 401 (é só ler o arquivo de novo).

Um job começado por aqui é igual ao feito na tela do Offload e aparece lá. Sem o Offload instalado, fechado ou com
o interruptor desligado, nada quebra: `estado()` diz o que falta e a aba mostra isso.

- A senha é do Offload. O Orbit lê o arquivo a cada pedido, não copia para lugar nenhum e nunca a escreve em log.
  Ela só é mandada para este computador (`127.0.0.1` ou `localhost`), venha o endereço de onde vier.
- Offload antigo (até 1.2.1) não tem `/status` nem `conexao.json`: vale a senha de `mcp-senha.json`.
- `OFFLOAD_URL` e `OFFLOAD_SENHA` no `.env` trocam o endereço e a senha (os testes apontam para um Offload de
  mentira).
- O servidor do Offload não guarda sessão: cada pedido é um POST completo, e a resposta pode vir como JSON ou
  como um fluxo de eventos com um único evento.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

URL_PADRAO = "http://127.0.0.1:47821/mcp"
ARQUIVO_DA_CONEXAO = "conexao.json"   # Offload 1.2.2 em diante
ARQUIVO_DA_SENHA = "mcp-senha.json"   # Offload até 1.2.1
NOMES_DO_APP = ("Movid Offload", "movid-offload")  # a pasta de dados do app instalado e a do app rodando do código
APP = "movid-offload"                 # o que o /status tem que dizer, para não confundir com outro programa na porta
API_CONHECIDA = 1                     # a versão dos comandos que esta ponte conhece
# Sistemas para os quais o Offload publica instalador (1.2.2: só Mac). Rever quando ele sair para outro sistema:
# até lá, dizer "não instalado" nos demais seria mandar a pessoa atrás de um instalador que não existe.
SISTEMAS_COM_INSTALADOR = ("darwin",)
SISTEMAS = {"darwin": "Mac", "win32": "Windows"}


class Erro(Exception):
    """`codigo`: `ausente` (não instalado), `sem_versao` (não existe para este sistema), `conexao` (aberto, mas sem o arquivo de conexão), `fechado` (não respondeu), `controle` (interruptor desligado),
    `senha` (recusou a senha) ou `recusou` (o Offload respondeu que não dá, com o texto dele)."""

    def __init__(self, codigo: str, texto: str):
        super().__init__(texto)
        self.codigo = codigo


def _pastas_de_dados() -> list[Path]:
    casa = Path.home()
    if sys.platform == "darwin":
        base = casa / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or casa / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or casa / ".config")
    return [base / nome for nome in NOMES_DO_APP]


def _json_de(nome: str) -> dict:
    for pasta in _pastas_de_dados():
        try:
            d = json.loads((pasta / nome).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            return d
    return {}


def _neste_computador(url: str) -> bool:
    try:
        return urlsplit(url).scheme == "http" and urlsplit(url).hostname in ("127.0.0.1", "localhost")
    except ValueError:
        return False


def _conexao() -> tuple[str, str]:
    """(endereço do /mcp, senha), relidos a cada pedido: o arquivo some quando o interruptor desliga e muda
    quando a senha é trocada."""
    conexao = _json_de(ARQUIVO_DA_CONEXAO)
    url = os.environ.get("OFFLOAD_URL") or str(conexao.get("url") or "")
    if not _neste_computador(url):
        url = URL_PADRAO
    senha = os.environ.get("OFFLOAD_SENHA") or conexao.get("senha") or _json_de(ARQUIVO_DA_SENHA).get("senha")
    return url, senha if isinstance(senha, str) else ""


def _url() -> str:
    return _conexao()[0]


def status_do_app() -> dict | None:
    """O `/status` do Offload aberto: `{versao, api, controle}`. `{}` se quem respondeu é um Offload antigo, sem
    `/status`; None se ninguém respondeu ou se quem está na porta não é o Offload."""
    try:
        r = httpx.get(_url().rsplit("/", 1)[0] + "/status", timeout=3)
    except httpx.HTTPError:
        return None
    if r.status_code == 404:
        return {}
    try:
        d = r.json() if r.status_code == 200 else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or d.get("app") != APP:
        return None
    return {"versao": str(d.get("versao") or ""), "api": d.get("api") if isinstance(d.get("api"), int) else 0,
            "controle": bool(d.get("controle"))}


def programa() -> Path | None:
    """Onde o Offload está instalado neste computador, para o Orbit poder abri-lo (None se não achou)."""
    if sys.platform == "darwin":
        p = Path("/Applications/Movid Offload.app")
    elif sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        p = Path(local) / "Programs" / "movid-offload" / "movid-offload.exe"
    else:
        return None
    return p if p.exists() else None


def abrir() -> bool:
    """Abre o Offload instalado. Ele sobe sozinho; a aba percebe quando ele responder."""
    p = programa()
    if p is None:
        raise Erro("ausente", "Offload não encontrado neste computador.")
    if sys.platform == "win32":
        os.startfile(str(p))  # pelo próprio Windows: o Offload não fica preso ao processo do Orbit
    else:
        subprocess.Popen(["open", str(p)])
    return True


def instalado() -> bool:
    """O Offload já rodou neste computador (a pasta de dados dele existe) ou o app está instalado."""
    if os.environ.get("OFFLOAD_URL") or os.environ.get("OFFLOAD_SENHA"):
        return True
    if programa():
        return True
    return any(p.is_dir() for p in _pastas_de_dados())


def pagina_do_instalador() -> str:
    """Onde se baixa o Offload, quando a casa disse (`OFFLOAD_BAIXAR` no `.env`). Só https: o Orbit abre a página
    no navegador e quem baixa e instala é a pessoa."""
    url = (os.environ.get("OFFLOAD_BAIXAR") or "").strip()
    return url if url.startswith("https://") else ""


def _resposta(r: httpx.Response) -> dict:
    """A mensagem JSON-RPC da resposta, venha como JSON ou como fluxo de eventos (`data: {...}`)."""
    if "text/event-stream" in r.headers.get("content-type", ""):
        for linha in r.text.splitlines():
            if linha.startswith("data:"):
                try:
                    msg = json.loads(linha[5:].strip())
                except ValueError:
                    continue
                if isinstance(msg, dict) and ("result" in msg or "error" in msg):
                    return msg
        raise Erro("recusou", "O Offload respondeu de um jeito que o Orbit não entendeu.")
    try:
        msg = r.json()
    except ValueError:
        raise Erro("recusou", "O Offload respondeu de um jeito que o Orbit não entendeu.") from None
    return msg if isinstance(msg, dict) else {}


def chamar(ferramenta: str, argumentos: dict | None = None, prazo: float = 15):
    """Chama um comando do Offload e devolve o que ele respondeu (já como dict). Levanta `Erro`."""
    url, senha = _conexao()
    if not senha:
        if not instalado():
            raise Erro("ausente", "Offload não encontrado neste computador.")
        raise Erro("controle", "Controle desligado no Offload.")
    corpo = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": ferramenta, "arguments": argumentos or {}}}
    try:
        r = httpx.post(url, json=corpo, timeout=prazo, headers={
            "Authorization": f"Bearer {senha}", "Accept": "application/json, text/event-stream"})
    except httpx.TimeoutException:
        raise Erro("fechado", "O Offload demorou demais para responder.") from None
    except httpx.HTTPError:
        raise Erro("fechado", "Offload fechado.") from None
    if r.status_code == 403:
        raise Erro("controle", "Controle desligado no Offload.")
    if r.status_code == 401:
        raise Erro("senha", "O Offload recusou a senha.")
    if r.status_code != 200:
        raise Erro("recusou", f"O Offload respondeu com o erro {r.status_code}.")
    msg = _resposta(r)
    if "error" in msg:
        raise Erro("recusou", str((msg["error"] or {}).get("message") or "O Offload recusou o pedido."))
    resultado = msg.get("result") or {}
    texto = "".join(c.get("text", "") for c in resultado.get("content") or [] if c.get("type") == "text")
    if resultado.get("isError"):
        raise Erro("recusou", texto or "O Offload recusou o pedido.")
    try:
        return json.loads(texto) if texto else {}
    except ValueError:
        return {"texto": texto}


# ---------- o que a aba usa ----------

EM_ANDAMENTO = ("queued", "running", "paused")


def _job(j: dict) -> dict:
    """Um job do `status` do Offload, com a porcentagem já calculada."""
    feitos, _, total = str(j.get("arquivos") or "").partition("/")
    bytes_feitos, bytes_total = j.get("bytes_feitos") or 0, j.get("bytes_total") or 0
    if bytes_total:
        pct = round(100 * bytes_feitos / bytes_total)
    elif total.isdigit() and int(total):
        pct = round(100 * int(feitos or 0) / int(total)) if feitos.isdigit() else 0
    else:
        pct = 0
    estado = str(j.get("estado") or "")
    return {"id": str(j.get("job") or ""), "nome": str(j.get("nome") or ""), "rolo": str(j.get("rolo") or ""),
            "origem": str(j.get("origem") or ""), "estado": estado, "ativo": estado in EM_ANDAMENTO,
            "arquivos": str(j.get("arquivos") or ""), "pct": 100 if estado == "done" else max(0, min(100, pct)),
            "velocidade": j.get("velocidade_mb_s") or 0, "restante": j.get("restante_s"),
            "atual": str(j.get("arquivo_atual") or ""), "falhas": int(j.get("falhas") or 0),
            "avisos": [str(a) for a in j.get("avisos") or []], "pdf": str(j.get("relatorio_pdf") or "")}


def estado() -> dict:
    """Tudo que a aba precisa de uma vez: se o Offload está aí e os jobs (ativos e os concluídos de hoje)."""
    base = {"instalado": instalado(), "aberto": False, "ligado": False, "motivo": "", "codigo": "", "versao": "",
            "mais_novo": False, "jobs": [], "sistema": SISTEMAS.get(sys.platform, "Linux"), "baixar": "", "pode_abrir": False}
    app = status_do_app()
    if app is None:
        if not base["instalado"] and sys.platform not in SISTEMAS_COM_INSTALADOR:
            return {**base, "motivo": "O Offload ainda não tem instalador para este sistema.", "codigo": "sem_versao"}
        if not base["instalado"]:
            return {**base, "motivo": "Offload não encontrado neste computador.", "codigo": "ausente",
                    "baixar": pagina_do_instalador()}
        return {**base, "motivo": "Offload fechado.", "codigo": "fechado", "pode_abrir": programa() is not None}
    # `mais_novo`: o Offload já tem comandos que esta ponte ainda não conhece (o que existe segue funcionando).
    base.update(instalado=True, aberto=True, versao=app.get("versao", ""), mais_novo=app.get("api", 0) > API_CONHECIDA)
    if app and not app["controle"]:
        return {**base, "motivo": "Controle desligado no Offload.", "codigo": "controle"}
    if app and not _conexao()[1]:
        # Aberto e com o controle ligado, mas o arquivo de conexão não está onde o Orbit procura (outro usuário
        # do sistema, ou o Offload rodando isolado): dizer isso, e não "não instalado".
        return {**base, "motivo": "O Orbit não achou o arquivo de conexão do Offload.", "codigo": "conexao"}
    try:
        r = chamar("status", prazo=6)
    except Erro as e:
        return {**base, "motivo": str(e), "codigo": e.codigo}
    return {**base, "ligado": True, "jobs": [_job(j) for j in r.get("jobs") or []]}


def cartoes() -> list[dict]:
    return [{"origem": str(c.get("origem") or ""), "nome": str(c.get("rotulo") or c.get("descricao") or ""),
             "removivel": bool(c.get("removivel")), "copiado": str(c.get("copiado_antes") or ""),
             "ocupado": bool(c.get("em_job_ativo"))}
            for c in chamar("listar_cartoes").get("cartoes") or []]


def destinos() -> list[dict]:
    r, vistos, saida = chamar("listar_destinos"), set(), []
    for grupo, favorito in (("favoritos", True), ("recentes", False)):
        for d in r.get(grupo) or []:
            caminho = str(d.get("caminho") or "")
            if caminho and caminho not in vistos:
                vistos.add(caminho)
                saida.append({"caminho": caminho, "favorito": favorito, "livre_gb": d.get("livre_gb")})
    return saida


def comecar(origem: str, destinos: list[str] | None = None, numero: str = "", nome: str = "", rolo: str = "",
            nota: str = "", arquivos: list[str] | None = None, lote: str = "") -> dict:
    """Começa a cópia, como o botão Iniciar do Offload. Campos vazios não são mandados (o Offload sugere o rolo
    e, sem destinos, usa os que estão escolhidos na tela dele).

    `origem` é um cartão ou disco inteiro, uma pasta ou um arquivo. Para vários arquivos ou pastas soltos, eles
    vão em `arquivos` (sem `origem`) e são copiados juntos numa pasta com o nome `lote`."""
    arquivos = [a for a in arquivos or [] if a]
    pedido = {"origem": "" if arquivos else origem, "arquivos": arquivos, "nome_lote": lote.strip() if arquivos else "",
              "destinos": [d for d in destinos or [] if d], "numero_job": numero.strip(),
              "nome_job": nome.strip(), "rolo": rolo.strip(), "nota": nota.strip()}
    # O Offload espera a tela dele montar o job (cartão grande demora para ser lido): até 2 minutos.
    return chamar("comecar_job", {k: v for k, v in pedido.items() if v}, prazo=150)


def ejetar(origem: str) -> dict:
    return chamar("ejetar_cartao", {"origem": origem}, prazo=40)
