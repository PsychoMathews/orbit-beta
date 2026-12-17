"""Offload: a ponte do Orbit com o app de logagem de cartão da produtora (um app à parte, opcional).

O Orbit não copia cartão por aqui: quem copia, confere e gera os relatórios é o Offload. Esta ponte só conversa
com ele pela porta de automação que o próprio Offload oferece (o "Controle pelo Claude", em Configurações do
Offload): um servidor MCP local, em `127.0.0.1:47821/mcp`, com senha. Cinco comandos, os mesmos que o Offload
publica: `listar_cartoes`, `listar_destinos`, `comecar_job`, `status` e `ejetar_cartao`. Um job começado por aqui
é igual ao feito na tela do Offload e aparece lá.

Sem o Offload instalado, fechado ou com o controle desligado, nada quebra: `estado()` diz o que falta e a aba
mostra isso.

- A senha é do Offload, que a guarda nos dados dele (`mcp-senha.json`). O Orbit lê de lá a cada pedido, não copia
  para lugar nenhum e nunca a escreve em log. `OFFLOAD_SENHA` no `.env` vale no lugar do arquivo.
- `OFFLOAD_URL` troca o endereço (os testes apontam para um Offload de mentira).
- O servidor do Offload não guarda sessão: cada pedido é um POST completo, e a resposta pode vir como JSON ou
  como um fluxo de eventos com um único evento.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

URL_PADRAO = "http://127.0.0.1:47821/mcp"
ARQUIVO_DA_SENHA = "mcp-senha.json"
NOMES_DO_APP = ("Movid Offload", "movid-offload")  # a pasta de dados do app instalado e a do app rodando do código


class Erro(Exception):
    """`codigo`: `ausente` (não instalado), `fechado` (não respondeu), `senha` (recusou a senha) ou `recusou`
    (o Offload respondeu que não dá, com o texto dele)."""

    def __init__(self, codigo: str, texto: str):
        super().__init__(texto)
        self.codigo = codigo


def _url() -> str:
    return os.environ.get("OFFLOAD_URL") or URL_PADRAO


def _pastas_de_dados() -> list[Path]:
    casa = Path.home()
    if sys.platform == "darwin":
        base = casa / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or casa / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or casa / ".config")
    return [base / nome for nome in NOMES_DO_APP]


def _senha() -> str:
    direta = os.environ.get("OFFLOAD_SENHA")
    if direta:
        return direta
    for pasta in _pastas_de_dados():
        try:
            valor = json.loads((pasta / ARQUIVO_DA_SENHA).read_text(encoding="utf-8")).get("senha")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(valor, str) and valor:
            return valor
    return ""


def instalado() -> bool:
    """O Offload já rodou neste computador (a pasta de dados dele existe) ou o app está em Aplicativos."""
    if os.environ.get("OFFLOAD_URL") or os.environ.get("OFFLOAD_SENHA"):
        return True
    if sys.platform == "darwin" and Path("/Applications/Movid Offload.app").exists():
        return True
    return any(p.is_dir() for p in _pastas_de_dados())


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
    senha = _senha()
    if not senha:
        raise Erro("ausente" if not instalado() else "senha",
                   "Offload não encontrado neste computador." if not instalado()
                   else "Abra o Offload uma vez para ele criar a senha do controle.")
    corpo = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": ferramenta, "arguments": argumentos or {}}}
    try:
        r = httpx.post(_url(), json=corpo, timeout=prazo, headers={
            "Authorization": f"Bearer {senha}", "Accept": "application/json, text/event-stream"})
    except httpx.TimeoutException:
        raise Erro("fechado", "O Offload demorou demais para responder.") from None
    except httpx.HTTPError:
        raise Erro("fechado", "Offload fechado ou com o controle desligado.") from None
    if r.status_code == 401:
        raise Erro("senha", "O Offload recusou a senha. Feche e abra o Offload.")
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
    base = {"instalado": instalado(), "ligado": False, "motivo": "", "codigo": "", "jobs": []}
    try:
        r = chamar("status", prazo=6)
    except Erro as e:
        return {**base, "motivo": str(e), "codigo": e.codigo}
    return {**base, "instalado": True, "ligado": True, "jobs": [_job(j) for j in r.get("jobs") or []]}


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
            nota: str = "") -> dict:
    """Começa a cópia, como o botão Iniciar do Offload. Campos vazios não são mandados (o Offload sugere o rolo
    e, sem destinos, usa os que estão escolhidos na tela dele)."""
    pedido = {"origem": origem, "destinos": [d for d in destinos or [] if d], "numero_job": numero.strip(),
              "nome_job": nome.strip(), "rolo": rolo.strip(), "nota": nota.strip()}
    # O Offload espera a tela dele montar o job (cartão grande demora para ser lido): até 2 minutos.
    return chamar("comecar_job", {k: v for k, v in pedido.items() if v}, prazo=150)


def ejetar(origem: str) -> dict:
    return chamar("ejetar_cartao", {"origem": origem}, prazo=40)
