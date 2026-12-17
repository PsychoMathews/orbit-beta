"""IA: quais inteligências esta máquina tem, o plano e os limites de cada uma, e quanto se usou.

É o motor da aba IA da ilha. Três perguntas, uma função cada:

- `provedores()`: o que está instalado e logado aqui (Claude, Codex, a API paga por uso, o modelo local), com o
  plano e os limites que a própria conta informa. Nada de "5 h e semana" fixo: cada conta diz quais limites tem.
- `uso()`: tokens e valor por dia, por IA, por modelo e por projeto. Sai dos registros que o Claude Code e o Codex
  já gravam no computador, mais as chamadas pagas que o próprio Orbit fez (`registrar_api`).
- `cerebro()`: quem responde à assistente nesta máquina.

O histórico fica guardado em `memoria/` e não diminui quando os registros antigos somem: é o que permite ver o ano.

Módulo sozinho de propósito (só a biblioteca padrão): os testes apontam as pastas para lugares de mentira com
`ORBIT_CLAUDE_DIR`, `ORBIT_CODEX_DIR` e `ORBIT_IA_DIR`.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger("friday.ia")

VERSAO = 1
VARRER_A_CADA = 30  # segundos entre duas somas; a soma só lê o que foi acrescentado aos registros

# Valor em API, em US$ por milhão de tokens (entrada, saída). Cache: escrita 1,25x e leitura 0,1x da entrada.
# Modelo que não está aqui entra só com os tokens, sem valor: preço não se inventa.
PRECOS = [(re.compile(r"haiku"), 1.0, 5.0), (re.compile(r"sonnet"), 3.0, 15.0), (re.compile(r"opus|fable"), 5.0, 25.0)]


def _claude_dir() -> Path:
    return Path(os.environ.get("ORBIT_CLAUDE_DIR") or Path.home() / ".claude")


def _codex_dir() -> Path:
    return Path(os.environ.get("ORBIT_CODEX_DIR") or Path.home() / ".codex")


def _dados() -> Path:
    env = os.environ.get("ORBIT_IA_DIR")
    if env:
        return Path(env)
    from .paths import MEMORIA
    return MEMORIA


def preco(modelo: str) -> tuple[float, float] | None:
    m = (modelo or "").lower()
    return next(((ent, sai) for padrao, ent, sai in PRECOS if padrao.search(m)), None)


def custo(modelo: str, entrada: int, escrita_cache: int, leitura_cache: int, saida: int) -> float | None:
    p = preco(modelo)
    if p is None:
        return None
    return (entrada * p[0] + escrita_cache * p[0] * 1.25 + leitura_cache * p[0] * 0.1 + saida * p[1]) / 1e6


def _dia(quando) -> str:
    """O dia local (AAAA-MM-DD) de um horário ISO ou em segundos."""
    try:
        if isinstance(quando, (int, float)):
            return datetime.fromtimestamp(quando).strftime("%Y-%m-%d")
        return datetime.fromisoformat(str(quando).replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d")
    except (ValueError, OSError, OverflowError):
        return ""


# ---------- soma dos registros ----------

def _vazio() -> dict:
    return {"input": 0, "cached": 0, "output": 0, "cost": 0.0, "unpriced": 0, "messages": 0, "models": {}, "projects": {}}


def _somar(dias: dict, dia: str, modelo: str, projeto: str, entrada: int, cache: int, saida: int, valor: float | None) -> None:
    if not dia:
        return
    d = dias.setdefault(dia, _vazio())
    tokens = entrada + cache + saida
    d["input"] += entrada
    d["cached"] += cache
    d["output"] += saida
    d["messages"] += 1
    if valor is None:
        d["unpriced"] += tokens
    else:
        d["cost"] += valor
    for grupo, nome in (("models", modelo or "?"), ("projects", projeto or "?")):
        g = d[grupo].setdefault(nome, {"tokens": 0, "cost": 0.0})
        g["tokens"] += tokens
        g["cost"] += valor or 0.0


def _juntar(destino: dict, origem: dict) -> None:
    for chave in ("input", "cached", "output", "cost", "unpriced", "messages"):
        destino[chave] += origem.get(chave) or 0
    for grupo in ("models", "projects"):
        for nome, v in (origem.get(grupo) or {}).items():
            g = destino[grupo].setdefault(nome, {"tokens": 0, "cost": 0.0})
            g["tokens"] += v.get("tokens") or 0
            g["cost"] += v.get("cost") or 0.0


def _linhas_novas(arquivo: Path, reg: dict, tamanho: int):
    """As linhas completas acrescentadas desde a última leitura. Arquivo que encolheu é relido do começo."""
    if tamanho < reg.get("pos", 0):
        reg.clear()
    pos = reg.get("pos", 0)
    if tamanho == pos:
        return
    with arquivo.open("rb") as f:
        f.seek(pos)
        for linha in f:
            if not linha.endswith(b"\n"):
                break  # linha ainda sendo escrita: fica para a próxima
            pos += len(linha)
            yield linha
    reg["pos"] = pos


def _ler_claude(arquivo: Path, reg: dict, tamanho: int) -> None:
    """Registro de uma conversa do Claude Code: cada resposta traz `message.usage`. A mesma resposta aparece em
    várias linhas (uma por bloco), por isso conta uma vez por `message.id`."""
    dias, vistos = reg.setdefault("dias", {}), reg.setdefault("ids", [])
    ja = set(vistos)
    for linha in _linhas_novas(arquivo, reg, tamanho):
        if b'"usage"' not in linha:
            continue
        try:
            j = json.loads(linha)
        except ValueError:
            continue
        m = j.get("message") if isinstance(j, dict) else None
        if not isinstance(m, dict) or not isinstance(m.get("usage"), dict) or not m.get("id") or m["id"] in ja:
            continue
        modelo = str(m.get("model") or "?")
        if modelo.startswith("<"):  # "<synthetic>": aviso do próprio Claude Code, não é resposta do modelo
            continue
        ja.add(m["id"])
        vistos.append(m["id"])
        u = m["usage"]
        ent, esc, lei, sai = (int(u.get(k) or 0) for k in
                              ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
        projeto = Path(str(j.get("cwd") or "?")).name or "?"
        _somar(dias, _dia(j.get("timestamp") or arquivo.stat().st_mtime), modelo, projeto, ent + esc, lei, sai,
               custo(modelo, ent, esc, lei, sai))
    del vistos[:-400]  # as repetições vêm em linhas vizinhas; guardar as últimas basta


def _ler_codex(arquivo: Path, reg: dict, tamanho: int, limites: dict) -> None:
    """Registro de uma sessão do Codex: `token_count` traz o total acumulado; a diferença para o anterior é o
    gasto daquela resposta. O mesmo evento traz os limites e o plano da conta."""
    dias = reg.setdefault("dias", {})
    for linha in _linhas_novas(arquivo, reg, tamanho):
        if b'"token_count"' not in linha and b'"session_meta"' not in linha and b'"turn_context"' not in linha:
            continue
        try:
            j = json.loads(linha)
        except ValueError:
            continue
        p = j.get("payload") if isinstance(j, dict) else None
        if not isinstance(p, dict):
            continue
        tipo = j.get("type")
        if tipo == "session_meta":
            reg["projeto"] = Path(str(p.get("cwd") or "?")).name or "?"
        elif tipo == "turn_context":
            reg["modelo"] = str(p.get("model") or reg.get("modelo") or "?")
        elif tipo == "event_msg" and p.get("type") == "token_count":
            rl = p.get("rate_limits")
            if isinstance(rl, dict) and str(j.get("timestamp") or "") >= str(limites.get("quando") or ""):
                limites.update(quando=str(j.get("timestamp") or ""), dados=rl)
            total = (p.get("info") or {}).get("total_token_usage")
            if not isinstance(total, dict):
                continue
            agora = {k: int(total.get(k) or 0) for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
            antes = reg.get("total") or {}
            delta = {k: agora[k] - int(antes.get(k) or 0) for k in agora}
            if any(v < 0 for v in delta.values()):  # o total recomeçou (conversa compactada): vale o que veio
                delta = agora
            reg["total"] = agora
            if not any(delta.values()):
                continue
            cache = min(delta["cached_input_tokens"], delta["input_tokens"])
            modelo = reg.get("modelo") or "?"
            _somar(dias, _dia(j.get("timestamp") or arquivo.stat().st_mtime), modelo, reg.get("projeto") or "?",
                   delta["input_tokens"] - cache, cache, delta["output_tokens"],
                   custo(modelo, delta["input_tokens"] - cache, 0, cache, delta["output_tokens"]))


def _ler_api(arquivo: Path, reg: dict, tamanho: int) -> None:
    """As chamadas pagas por uso que o próprio Orbit fez (uma linha por resposta, gravada por `registrar_api`)."""
    dias = reg.setdefault("dias", {})
    for linha in _linhas_novas(arquivo, reg, tamanho):
        try:
            j = json.loads(linha)
        except ValueError:
            continue
        ent, esc, lei, sai = (int(j.get(k) or 0) for k in ("ent", "esc", "lei", "sai"))
        modelo = str(j.get("m") or "?")
        _somar(dias, _dia(j.get("t") or 0), modelo, "Orbit", ent + esc, lei, sai, custo(modelo, ent, esc, lei, sai))


_trava = threading.Lock()
_estado = {"quando": 0.0, "rodando": False, "cache": None}


def _arquivo_do_cache() -> Path:
    return _dados() / "ia_uso.json"


def _arquivo_do_historico() -> Path:
    return _dados() / "ia_historico.json"


def _arquivo_da_api() -> Path:
    return _dados() / "ia_api.jsonl"


def _carregar(arquivo: Path, padrao: dict) -> dict:
    try:
        d = json.loads(arquivo.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("versao") == VERSAO else padrao
    except (OSError, ValueError):
        return padrao


def _gravar(arquivo: Path, dados: dict) -> None:
    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(arquivo)
    except OSError:
        log.warning("Não consegui gravar %s", arquivo.name)


def varrer() -> dict:
    """Lê o que foi acrescentado aos registros e devolve `{dias: {dia: {ia: totais}}, codex: limites}`.

    Guarda, por arquivo, até onde já leu e o que somou. Arquivo que some do disco continua contando (o Claude Code
    apaga conversas antigas), e o histórico por dia nunca diminui."""
    with _trava:
        cache = _estado["cache"] or _carregar(_arquivo_do_cache(), {"versao": VERSAO, "arquivos": {}, "codex": {}})
        arquivos, limites = cache.setdefault("arquivos", {}), cache.setdefault("codex", {})
        # "**": as conversas dos ajudantes (subagentes) ficam em subpastas e também gastam.
        fontes = [("claude", _claude_dir() / "projects", "**/*.jsonl"), ("codex", _codex_dir() / "sessions", "**/*.jsonl")]
        mudou = False
        for ia, pasta, padrao in fontes:
            try:
                lista = list(pasta.glob(padrao)) if pasta.is_dir() else []
            except OSError:
                lista = []
            for arq in lista:
                try:
                    tamanho = arq.stat().st_size
                except OSError:
                    continue
                reg = arquivos.setdefault(str(arq), {"ia": ia})
                if tamanho == reg.get("pos", 0):
                    continue
                try:
                    if ia == "claude":
                        _ler_claude(arq, reg, tamanho)
                    else:
                        _ler_codex(arq, reg, tamanho, limites)
                    reg["ia"] = ia
                    mudou = True
                except OSError:
                    log.debug("Registro ilegível: %s", arq.name)
        api = _arquivo_da_api()
        try:
            tamanho = api.stat().st_size
        except OSError:
            tamanho = 0
        if tamanho:
            reg = arquivos.setdefault(str(api), {"ia": "api"})
            if tamanho != reg.get("pos", 0):
                _ler_api(api, reg, tamanho)
                reg["ia"] = "api"
                mudou = True

        dias: dict = {}
        for reg in arquivos.values():
            for dia, v in (reg.get("dias") or {}).items():
                _juntar(dias.setdefault(dia, {}).setdefault(reg.get("ia") or "claude", _vazio()), v)
        # O histórico guarda, de cada dia e IA, o maior total já visto: nunca diminui.
        hist = _carregar(_arquivo_do_historico(), {"versao": VERSAO, "dias": {}})
        tokens = lambda v: (v.get("input") or 0) + (v.get("cached") or 0) + (v.get("output") or 0)
        gravar_hist = False
        for dia, por_ia in dias.items():
            for ia, v in por_ia.items():
                antigo = hist["dias"].setdefault(dia, {}).get(ia)
                if antigo is None or tokens(v) > tokens(antigo):
                    hist["dias"][dia][ia] = v
                    gravar_hist = True
        if mudou or _estado["cache"] is None:
            _gravar(_arquivo_do_cache(), cache)
        if gravar_hist:
            _gravar(_arquivo_do_historico(), hist)
        _estado.update(cache=cache, quando=time.time())
        return {"dias": hist["dias"], "codex": limites}


def uso() -> dict:
    """O que a aba mostra. A primeira soma lê todos os registros e pode levar um tempo: roda em segundo plano e,
    enquanto isso, `somando` vem ligado com o que já está guardado."""
    velho = time.time() - _estado["quando"] > VARRER_A_CADA
    if velho and not _estado["rodando"]:
        _estado["rodando"] = True

        def roda():
            try:
                varrer()
            except Exception:
                log.exception("Erro somando o uso de IA")
            finally:
                _estado["rodando"] = False

        if _estado["cache"] is None:
            threading.Thread(target=roda, daemon=True).start()
        else:
            roda()  # depois da primeira vez só lê o que foi acrescentado: é rápido
    hist = _carregar(_arquivo_do_historico(), {"versao": VERSAO, "dias": {}})
    return {"dias": hist["dias"], "somando": _estado["cache"] is None}


def registrar_api(modelo: str, entrada: int, escrita_cache: int, leitura_cache: int, saida: int) -> None:
    """Uma resposta paga por uso (a chave de API da pessoa), para entrar no gasto. Nunca derruba quem chamou."""
    try:
        arq = _arquivo_da_api()
        arq.parent.mkdir(parents=True, exist_ok=True)
        with arq.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "m": modelo, "ent": int(entrada or 0), "esc": int(escrita_cache or 0),
                                "lei": int(leitura_cache or 0), "sai": int(saida or 0)}) + "\n")
    except Exception:
        log.debug("Não registrei o uso da API", exc_info=True)


# ---------- quais IAs esta máquina tem ----------

GRUPOS = {"weekly": ("Semana", 168), "session": ("Sessão (5 h)", 5), "five_hour": ("Sessão (5 h)", 5),
          "daily": ("Dia", 24), "monthly": ("Mês", 720)}


def _janela(minutos) -> tuple[str, float | None]:
    try:
        h = float(minutos) / 60
    except (TypeError, ValueError):
        return "Limite", None
    if h == 5:
        return "Sessão (5 h)", 5
    if h == 168:
        return "Semana", 168
    return (f"{h:g} h" if h < 48 else f"{h / 24:g} dias"), h


def _limites_do_claude(d: dict) -> list[dict]:
    """Uma linha por limite que a conta informa. Sem a lista (Claude Code antigo), valem as duas janelas clássicas,
    e só as que vieram preenchidas."""
    linhas = []
    for w in d.get("limits") or []:
        rotulo, horas = GRUPOS.get(w.get("group") or "", ((w.get("kind") or "Limite").replace("_", " ").capitalize(), None))
        if w.get("model"):
            rotulo += f" · {w['model']}"
        linhas.append({"rotulo": rotulo, "pct": w.get("used_pct") or 0, "reset": w.get("resets_at"), "horas": horas})
    if linhas:
        return linhas
    for chave, (rotulo, horas) in (("five_hour", GRUPOS["five_hour"]), ("seven_day", GRUPOS["weekly"])):
        w = d.get(chave)
        if isinstance(w, dict) and w.get("used_pct") is not None:
            linhas.append({"rotulo": rotulo, "pct": w["used_pct"], "reset": w.get("resets_at"), "horas": horas})
    return linhas


def _claude(limites: dict | None) -> dict:
    exe = shutil.which("claude") or next((str(p) for p in (Path.home() / ".local/bin/claude.exe", Path.home() / ".local/bin/claude") if p.exists()), "")
    d = limites or {}
    return {"id": "claude", "nome": "Claude", "tipo": "assinatura", "instalado": bool(exe),
            "logado": bool(d.get("plan") or d.get("limits") or d.get("five_hour") or d.get("seven_day")),
            "plano": (d.get("plan") or "").replace("_", " ").title(), "plano_da_conta": d.get("plan_label") or "",
            "limites": _limites_do_claude(d), "atualizado": d.get("updated")}


def _codex(limites: dict) -> dict:
    pasta = _codex_dir()
    dados, agora = limites.get("dados") or {}, time.time()
    linhas = []
    for chave in ("primary", "secondary"):
        w = dados.get(chave)
        if not isinstance(w, dict) or w.get("used_percent") is None:
            continue
        rotulo, horas = _janela(w.get("window_minutes"))
        reset = w.get("resets_at")
        virou = bool(reset and reset <= agora)  # a janela já reiniciou depois do último uso
        linhas.append({"rotulo": rotulo, "pct": 0 if virou else w["used_percent"], "reset": None if virou else reset, "horas": horas})
    try:
        atualizado = datetime.fromisoformat(str(limites.get("quando")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        atualizado = None
    return {"id": "codex", "nome": "Codex", "tipo": "assinatura", "instalado": bool(shutil.which("codex")),
            "logado": (pasta / "auth.json").is_file(), "plano": str(dados.get("plan_type") or "").replace("_", " ").title(),
            "plano_da_conta": "", "limites": linhas, "atualizado": atualizado}


def provedores(limites_do_claude: dict | None = None) -> list[dict]:
    """As IAs desta máquina, na ordem em que a aba mostra. Só entra o que está instalado ou configurado."""
    from . import config
    cache = _estado["cache"] or _carregar(_arquivo_do_cache(), {"codex": {}})
    lista = [_claude(limites_do_claude), _codex(cache.get("codex") or {})]
    if config.ANTHROPIC_API_KEY:
        lista.append({"id": "api", "nome": "Claude (API)", "tipo": "api", "instalado": True, "logado": True,
                      "plano": "Paga por uso", "plano_da_conta": "", "limites": [], "atualizado": None,
                      "modelo": config.CLOUD_MODEL})
    if config.LOCAL_ON:
        lista.append({"id": "local", "nome": "Ollama", "tipo": "local", "instalado": True, "logado": True,
                      "plano": "Local", "plano_da_conta": "", "limites": [], "atualizado": None,
                      "modelo": config.OLLAMA_MODEL})
    return [p for p in lista if p["instalado"] or p["logado"]]


def cerebro() -> dict:
    """Quem responde à assistente nesta máquina: a conversa e as tarefas pesadas."""
    from . import config
    nuvem = "Claude (plano)" if config.CLOUD_BACKEND == "plano" else "Claude (API)" if config.ANTHROPIC_API_KEY else ""
    local = f"Ollama · {config.OLLAMA_MODEL}" if config.LOCAL_ON else ""
    return {"conversa": nuvem or local or "Nenhum", "comandos": local or nuvem or "Nenhum", "tarefas": "Claude (plano)",
            "modo": config.CLOUD_BACKEND if nuvem else "local"}
