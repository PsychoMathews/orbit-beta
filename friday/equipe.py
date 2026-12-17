"""Equipe: o que o DaVinci de cada pessoa está fazendo, compartilhado por uma pasta do servidor.

Cada Orbit grava um arquivo pequeno com o próprio status (`<pasta>/status/<SIGLA>.json`) e lê os dos outros.
Não há servidor novo nem internet: basta todo mundo enxergar a mesma pasta (o NAS onde a equipe já edita).

- Só publica quem preencheu a sigla em Configurações > Equipe e deixou o compartilhamento ligado. A aba DaVinci e
  a aba Equipe mostram, à vista, que o status está sendo compartilhado: nada aqui é escondido de quem é observado.
- O que vai no arquivo: sigla, nome, projeto, timeline, página do Resolve, render em andamento e estado da licença.
  Quem conectou o Monday também publica em qual vídeo disse estar (`monday.py`).
  Nada de teclas, telas, arquivos ou tempo parado.
- Acesso remoto: a sigla é da estação da ilha, e em casa a pessoa está em outro computador. O Orbit percebe
  sozinho (`_detectar_remoto`): se o caminho até o servidor da pasta sai por outra rede que não a dele, é VPN.
  Aí o status vai para um arquivo próprio (`status/<SIGLA>--<COMPUTADOR>.json`), para não brigar com o Orbit da
  estação, e a equipe vê "COMPUTADOR (SIGLA)". Ninguém liga nem desliga isso à mão.
- A gravação é atômica (arquivo temporário + troca de nome), para ninguém ler um arquivo pela metade.
- Quem para de gravar há mais de `VIVO` segundos aparece como fora do ar. Os relógios das máquinas precisam estar
  certos (o normal, com hora automática); uma diferença de até `VIVO` segundos não atrapalha.

Módulo sem dependência do resto do bot (só a biblioteca padrão), para poder ser testado sozinho.
"""
from __future__ import annotations

import json
import logging
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)

# Onde a equipe compartilha. Dá para trocar em Configurações > Equipe (ou pela variável ORBIT_EQUIPE_DIR).
PADRAO = "/Volumes/Public/Geral/Orbit/equipe" if sys.platform == "darwin" else r"\\Servidor\Public\Geral\Orbit\equipe"

INTERVALO = 6      # segundos entre uma leitura do DaVinci e outra
BATIDA = 20        # regrava mesmo sem mudança, para os outros saberem que este Orbit está no ar
VIVO = 75          # sem gravar há mais que isso: fora do ar
ESQUECER = 21 * 86400  # arquivo parado há mais que isso nem aparece (alguém que saiu da equipe)
VERSAO = 1

PAGINAS = {"media": "Media", "cut": "Cut", "edit": "Edit", "fusion": "Fusion", "color": "Color",
           "fairlight": "Fairlight", "deliver": "Deliver"}

REDE_VALE = 60     # segundos que vale a última conferência de "estou em casa, pela VPN?"

_cfg = {"id": "", "nome": "", "pasta": "", "compartilhar": True}
_rede = {"quando": 0.0, "remoto": False}
_gravado = {"texto": "", "quando": 0.0, "arquivo": None}
_estado = {"erro": "", "desde_chave": None, "desde": 0.0}
_cache = {"quando": 0.0, "pessoas": []}
_extra: dict = {}  # o que outros módulos somam ao status (hoje: o vídeo do Monday em que a pessoa está)


def _sigla(bruto) -> str:
    """A sigla vira nome de arquivo: só letras, números, `_` e `-`, em maiúsculas."""
    return re.sub(r"[^A-Za-z0-9_-]", "", str(bruto or "")).upper()[:12]


def maquina() -> str:
    """O nome deste computador, sem o domínio."""
    return socket.gethostname().split(".")[0]


def _servidor() -> str:
    """O computador onde mora a pasta da equipe (nome ou endereço), ou "" quando ela é uma pasta deste computador."""
    p = str(pasta())
    if p.startswith(("\\\\", "//")):                    # Windows: \\servidor\volume\...
        return p.replace("/", "\\").lstrip("\\").split("\\")[0]
    if sys.platform == "darwin" and p.startswith("/Volumes/"):
        volume = "/".join(p.split("/")[:3])
        try:                                            # Mac: //usuario@servidor/volume on /Volumes/volume (smbfs, ...)
            saida = subprocess.run(["mount"], capture_output=True, text=True, timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            return ""
        for linha in saida.splitlines():
            m = re.match(r"//(?:[^@/]*@)?([^/:]+)(?::\d+)?/\S* on (.+?) \(", linha)
            if m and m.group(2) == volume:
                return m.group(1)
    return ""


def _detectar_remoto() -> bool:
    """Este computador chega ao servidor da pasta por VPN? Pergunta ao sistema por qual endereço ele sairia para
    falar com o servidor (nada é enviado): na produtora é um endereço da mesma rede do servidor; em casa, pela VPN,
    é o do túnel ou o da rede de casa. Parte do princípio de que as estações ficam na mesma rede do servidor."""
    forcado = os.environ.get("ORBIT_EQUIPE_REMOTO")     # rede fora do comum: 1 ou 0 decide à mão
    if forcado in ("0", "1"):
        return forcado == "1"
    host = _servidor()
    if not host:
        return False
    try:
        ip = socket.gethostbyname(host)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((ip, 445))
            meu = s.getsockname()[0]
    except OSError:
        return False
    if ip.startswith("127.") or meu == ip:
        return False
    return ip.split(".")[:3] != meu.split(".")[:3]


def remoto() -> bool:
    """A última resposta de `_detectar_remoto`. Quem refaz a conta é `publicar`, que roda fora do laço principal
    (descobrir o endereço do servidor pode demorar alguns segundos sem rede)."""
    return _rede["remoto"]


def _conferir_rede(agora: float) -> None:
    if agora - _rede["quando"] >= REDE_VALE or agora < _rede["quando"]:
        _rede.update(quando=agora, remoto=_detectar_remoto())


def configurar(dados: dict) -> dict:
    """Aplica o que veio das Configurações. Trocar de sigla ou parar de compartilhar tira o arquivo antigo."""
    antes = _arquivo() if compartilhando() else None
    if "id" in dados:
        _cfg["id"] = _sigla(dados["id"])
    if "nome" in dados:
        _cfg["nome"] = str(dados["nome"] or "").strip()[:40]
    if "pasta" in dados:
        _cfg["pasta"] = str(dados["pasta"] or "").strip()
    if "compartilhar" in dados:
        _cfg["compartilhar"] = bool(dados["compartilhar"])
    if "pasta" in dados:
        _rede["quando"] = 0.0  # outra pasta pode ser outro servidor: confere a rede de novo
    agora = _arquivo() if compartilhando() else None
    if antes is not None and antes != agora:
        _apagar(antes)
        _gravado.update(texto="", quando=0.0, arquivo=None)
    _cache["quando"] = 0.0
    return resumo()


def definir_extra(chave: str, valor) -> None:
    """Outro módulo soma um dado ao status publicado (ou tira, com um valor vazio). Hoje: `monday`, com o vídeo em
    que a pessoa diz estar. Vai no mesmo arquivo, à vista como o resto."""
    if valor:
        _extra[chave] = valor
    else:
        _extra.pop(chave, None)


def pasta() -> Path:
    return Path(os.environ.get("ORBIT_EQUIPE_DIR") or _cfg["pasta"] or PADRAO)


def compartilhando() -> bool:
    return bool(_cfg["id"] and _cfg["compartilhar"])


def resumo() -> dict:
    """O bastante para as abas dizerem, à vista, se este Orbit está publicando e como quem."""
    return {"id": _cfg["id"], "nome": _cfg["nome"], "compartilhando": compartilhando(),
            "ligado": bool(_cfg["compartilhar"]), "pasta": str(pasta()), "erro": _estado["erro"],
            "remoto": remoto(), "maquina": maquina()}


def _arquivo(sigla: str | None = None) -> Path:
    """O arquivo de status deste Orbit. No acesso remoto leva também o nome do computador: o Orbit da estação, se
    ficou ligado na ilha, continua dono do arquivo da sigla e os dois não se sobrescrevem."""
    nome = sigla or _cfg["id"]
    if remoto():
        nome += _sufixo_remoto()
    return pasta() / "status" / f"{nome}.json"


def _sufixo_remoto() -> str:
    return "--" + (re.sub(r"[^A-Za-z0-9_-]", "", maquina()).upper()[:24] or "REMOTO")


def _apagar(arquivo: Path) -> None:
    try:
        arquivo.unlink()
    except OSError:
        pass


def _garantir_pasta() -> Path:
    """A pasta `status`, criada se faltar. Só cria os últimos níveis: se o servidor não está montado, não inventa
    uma pasta local com o nome dele."""
    destino = pasta() / "status"
    if destino.is_dir():
        return destino
    faltam = [destino, *destino.parents][:3]  # status, equipe e a pasta do app
    if not faltam[-1].parent.is_dir():
        raise OSError(f"Não encontrei {faltam[-1].parent}. O servidor está conectado?")
    destino.mkdir(parents=True, exist_ok=True)
    return destino


def montar(dv: dict, licenca: str = "", agora: float | None = None) -> dict:
    """O status deste Orbit a partir do que o bot sabe do DaVinci (`orbit.resolve_data`)."""
    agora = time.time() if agora is None else agora
    aberto = bool(dv.get("running")) or bool(dv.get("noscript"))
    ativo = next((j for j in dv.get("jobs") or [] if str(j.get("status", "")).lower() in ("rendering", "renderizando")), None)
    renderizando = bool(dv.get("rendering")) or ativo is not None
    davinci = {"aberto": aberto, "semScript": bool(dv.get("noscript")),
               "projeto": dv.get("project") or "", "timeline": dv.get("timeline") or "",
               "pagina": str(dv.get("page") or "").lower(), "renderizando": renderizando}
    if renderizando and ativo is not None:
        davinci["render"] = {"nome": str(ativo.get("name") or ""), "progresso": int(ativo.get("progress") or 0)}
    # "Desde quando": muda só quando a pessoa troca de projeto, de página ou começa/termina um render.
    chave = (aberto, davinci["projeto"], davinci["pagina"], renderizando)
    if chave != _estado["desde_chave"]:
        _estado.update(desde_chave=chave, desde=agora)
    return {"v": VERSAO, "id": _cfg["id"], "nome": _cfg["nome"], "maquina": maquina(),
            "t": round(agora), "desde": round(_estado["desde"]), "davinci": davinci, "licenca": licenca or "unknown",
            **({"remoto": True} if remoto() else {}), **_extra}


def publicar(dv: dict, licenca: str = "", agora: float | None = None) -> bool:
    """Grava o status se mudou ou se passou o tempo da batida. Devolve se gravou."""
    if not compartilhando():
        return False
    agora = time.time() if agora is None else agora
    _conferir_rede(agora)
    dados = montar(dv, licenca, agora)
    texto = json.dumps({k: v for k, v in dados.items() if k != "t"}, ensure_ascii=False, sort_keys=True)
    arquivo = _arquivo()
    # Mudou de rede com o Orbit aberto (o notebook saiu da produtora, ou voltou): o arquivo que este Orbit vinha
    # gravando sai. De volta à produtora, sai também o arquivo de acesso remoto deste computador, se sobrou.
    velhos = [_gravado["arquivo"]] if _gravado["arquivo"] not in (None, arquivo) else []
    if not remoto():
        velhos.append(arquivo.with_name(f"{_cfg['id']}{_sufixo_remoto()}.json"))
    for velho in velhos:
        _apagar(velho)
    if texto == _gravado["texto"] and arquivo == _gravado["arquivo"] and agora - _gravado["quando"] < BATIDA:
        return False
    try:
        destino = _garantir_pasta()
        temporario = destino / f".{_cfg['id']}.{os.getpid()}.tmp"
        temporario.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        os.replace(temporario, arquivo)
    except OSError as e:
        if not _estado["erro"]:
            log.warning("Equipe: não consegui gravar o status em %s (%s)", arquivo, e)
        _estado["erro"] = str(e)
        return False
    if _estado["erro"]:
        log.info("Equipe: voltei a gravar o status em %s", arquivo)
    _estado["erro"] = ""
    _gravado.update(texto=texto, quando=agora, arquivo=arquivo)
    return True


def ler(agora: float | None = None) -> list[dict]:
    """Todo mundo que publicou na pasta, com quem está trabalhando agora no topo."""
    agora = time.time() if agora is None else agora
    pessoas = []
    try:
        arquivos = sorted((pasta() / "status").glob("*.json"))
    except OSError:
        arquivos = []
    for arquivo in arquivos:
        if arquivo.name.startswith("."):
            continue
        try:
            if arquivo.stat().st_size > 64 * 1024:
                continue
            d = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue  # sendo trocado bem agora, ou lixo: na próxima leitura aparece
        if not isinstance(d, dict) or not isinstance(d.get("davinci"), dict):
            continue
        try:
            t = float(d.get("t") or 0)
        except (TypeError, ValueError):
            continue
        if agora - t > ESQUECER:
            continue
        sigla = _sigla(d.get("id")) or arquivo.stem.split("--")[0]
        nome_maquina, de_fora = str(d.get("maquina") or ""), bool(d.get("remoto"))
        # "Eu" é este Orbit: a mesma sigla no mesmo lugar (a estação, ou este computador de acesso remoto).
        eu = bool(_cfg["id"]) and sigla == _cfg["id"] and de_fora == remoto() \
            and (not de_fora or nome_maquina == maquina())
        pessoas.append({"id": sigla, "nome": str(d.get("nome") or ""), "maquina": nome_maquina, "remoto": de_fora,
                        "t": t, "desde": d.get("desde") or t, "online": abs(agora - t) <= VIVO,
                        "eu": eu,
                        "davinci": d["davinci"], "licenca": str(d.get("licenca") or "unknown"),
                        "monday": d["monday"] if isinstance(d.get("monday"), dict) else None})
    # No ar e com o DaVinci aberto primeiro; depois quem está no ar com ele fechado; por último quem saiu.
    pessoas.sort(key=lambda p: (not p["online"], not p["davinci"].get("aberto"), p["id"], p["remoto"], p["maquina"]))
    return pessoas


def info() -> dict:
    """Tudo o que a aba Equipe mostra. A leitura da pasta vale por 3 s (várias abas e a ilha perguntam juntas)."""
    agora = time.time()
    if agora - _cache["quando"] > 3:
        _cache.update(quando=agora, pessoas=ler(agora))
    existe = (pasta() / "status").is_dir()
    erro = _estado["erro"] or ("" if existe else "A pasta da equipe ainda não existe ou o servidor não está conectado.")
    return {**resumo(), "pastaOk": existe, "erro": erro, "agora": agora, "pessoas": _cache["pessoas"]}


async def run() -> None:
    """Publica o status deste Orbit enquanto o bot estiver ligado."""
    import asyncio

    from . import orbit, resolve_license
    while True:
        try:
            if compartilhando():
                dv = await orbit.resolve_data(playing=False)
                licenca = (resolve_license.info() or {}).get("state") or "unknown"
                await asyncio.to_thread(publicar, dv, licenca)
        except Exception:
            log.debug("Equipe: falha ao publicar o status", exc_info=True)
        await asyncio.sleep(INTERVALO)
