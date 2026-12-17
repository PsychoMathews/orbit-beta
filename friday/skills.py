"""Skills: a central de skills da casa, por setor, e a instalação delas nas IAs desta máquina.

A casa guarda as skills numa pasta compartilhada, uma subpasta por setor:

    <pasta>/<setor>/<skill>/SKILL.md      (uma skill solta em <pasta>/<skill>/ entra no setor "Geral")

A aba IA lista o que existe lá e, de cada skill, diz se esta máquina já tem, se está em dia ou se ficou para trás.
"Instalar" copia a pasta da skill para onde cada IA instalada procura as suas:

    Claude: ~/.claude/skills/<skill>          Codex: ~/.codex/skills/<skill>

Regras:
- A pasta da casa é só lida. Nada é escrito, movido ou apagado nela.
- Nunca se perde o que estava na máquina: a versão antiga de uma skill atualizada vai para
  `memoria/skills_antigas/<ia>/<skill>-<quando>` antes de a nova entrar.
- "Em dia" é comparação de conteúdo (todos os arquivos da skill), não de data.

Módulo sozinho (biblioteca padrão + PyYAML). Os testes apontam tudo para pastas de mentira com
`ORBIT_CLAUDE_DIR`, `ORBIT_CODEX_DIR` e `ORBIT_IA_DIR`.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import time
from pathlib import Path

import yaml

log = logging.getLogger("friday.skills")

LIXO = {".DS_Store", "Thumbs.db", "desktop.ini", "__pycache__", ".git"}
GERAL = "Geral"


class Erro(Exception):
    pass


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


def ias() -> list[dict]:
    """As IAs desta máquina que têm pasta de skills (a pasta de dados delas existe)."""
    lista = [("claude", "Claude", _claude_dir()), ("codex", "Codex", _codex_dir())]
    return [{"id": i, "nome": n, "pasta": str(p / "skills")} for i, n, p in lista if p.is_dir()]


def _arquivos(pasta: Path) -> list[Path]:
    saida = []
    for raiz, dirs, nomes in os.walk(pasta):
        dirs[:] = sorted(d for d in dirs if d not in LIXO)
        saida.extend(Path(raiz) / n for n in sorted(nomes) if n not in LIXO)
    return saida


_digitais: dict[str, tuple[tuple, str]] = {}


def digital(pasta: Path) -> str:
    """A "impressão digital" do conteúdo de uma skill: muda se qualquer arquivo mudar. Guardada em memória
    enquanto nomes, tamanhos e datas forem os mesmos, para não reler a pasta da rede a cada abertura da aba."""
    try:
        arqs = _arquivos(pasta)
        sinal = tuple((str(a.relative_to(pasta)).replace("\\", "/"), a.stat().st_size, a.stat().st_mtime_ns) for a in arqs)
    except OSError:
        return ""
    guardado = _digitais.get(str(pasta))
    if guardado and guardado[0] == sinal:
        return guardado[1]
    h = hashlib.sha256()
    try:
        for a, (rel, _, _) in zip(arqs, sinal):
            h.update(rel.encode("utf-8") + b"\0")
            h.update(a.read_bytes().replace(b"\r\n", b"\n"))  # a mesma skill copiada entre Mac e Windows é a mesma
            h.update(b"\0")
    except OSError:
        return ""
    _digitais[str(pasta)] = (sinal, h.hexdigest())
    return h.hexdigest()


def _ficha(skill: Path) -> dict:
    """Nome e descrição do cabeçalho do SKILL.md (entre as linhas `---`). Sem cabeçalho, vale o nome da pasta."""
    nome, descricao = skill.name, ""
    try:
        texto = (skill / "SKILL.md").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {"nome": nome, "descricao": descricao}
    if texto.startswith("---"):
        fim = texto.find("\n---", 3)
        if fim > 0:
            try:
                cab = yaml.safe_load(texto[3:fim]) or {}
            except yaml.YAMLError:
                cab = {}
            if isinstance(cab, dict):
                nome = str(cab.get("name") or nome).strip()
                descricao = " ".join(str(cab.get("description") or "").split())
    return {"nome": nome, "descricao": descricao}


def _estado(origem: Path, destino: Path) -> str:
    if not destino.is_dir():
        return "ausente"
    return "em_dia" if digital(origem) == digital(destino) else "desatualizada"


def _skills_de(pasta: Path) -> list[tuple[str, Path]]:
    """(setor, pasta da skill) de tudo que existe na pasta da casa, até dois níveis."""
    achadas = []
    try:
        filhos = sorted((p for p in pasta.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))), key=lambda p: p.name.lower())
    except OSError as e:
        raise Erro("Não consegui abrir a pasta de skills.") from e
    for filho in filhos:
        if (filho / "SKILL.md").is_file():
            achadas.append((GERAL, filho))
            continue
        try:
            netos = sorted((p for p in filho.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()), key=lambda p: p.name.lower())
        except OSError:
            continue
        achadas.extend((filho.name, n) for n in netos)
    return achadas


def listar(pasta: str) -> dict:
    """Tudo que a aba mostra: os setores, as skills de cada um e o estado de cada skill em cada IA daqui."""
    pasta = (pasta or os.environ.get("ORBIT_SKILLS_DIR") or "").strip()
    base = {"pasta": pasta, "ok": False, "motivo": "", "ias": [{"id": i["id"], "nome": i["nome"]} for i in ias()], "setores": []}
    if not pasta:
        return {**base, "motivo": "Pasta de skills não definida."}
    raiz = Path(pasta)
    if not raiz.is_dir():
        return {**base, "motivo": "A pasta de skills não está acessível."}
    try:
        achadas = _skills_de(raiz)
    except Erro as e:
        return {**base, "motivo": str(e)}
    destinos = ias()
    setores: dict[str, list] = {}
    for setor, skill in achadas:
        estados = {i["id"]: _estado(skill, Path(i["pasta"]) / skill.name) for i in destinos}
        valores = set(estados.values())
        resumo = "desatualizada" if "desatualizada" in valores else "ausente" if "ausente" in valores else "em_dia"
        setores.setdefault(setor, []).append({"id": skill.name, "setor": setor, **_ficha(skill), "estados": estados,
                                              "estado": resumo if destinos else "sem_ia"})
    return {**base, "ok": True,
            "setores": [{"nome": s, "skills": lista} for s, lista in sorted(setores.items(), key=lambda x: (x[0] == GERAL, x[0].lower()))]}


def _origem(pasta: str, setor: str, skill: str) -> Path:
    """A pasta da skill dentro da pasta da casa. Só aceita nome simples: nada de caminho vindo da tela."""
    for parte in (setor, skill):
        if not parte or parte in (".", "..") or any(c in parte for c in "/\\:"):
            raise Erro("Skill inválida.")
    raiz = Path((pasta or os.environ.get("ORBIT_SKILLS_DIR") or "").strip())
    origem = raiz / skill if setor == GERAL and (raiz / skill / "SKILL.md").is_file() else raiz / setor / skill
    if not (origem / "SKILL.md").is_file():
        raise Erro("Essa skill não está mais na pasta da casa.")
    return origem


def instalar(pasta: str, setor: str, skill: str, so_atualizar: bool = False) -> dict:
    """Copia a skill para todas as IAs desta máquina. Quem já está em dia não é tocado; a versão antiga de quem
    está para trás é guardada antes. `so_atualizar`: não instala onde a skill ainda não existe.
    Devolve o estado novo por IA."""
    origem = _origem(pasta, setor, skill)
    destinos = ias()
    if not destinos:
        raise Erro("Nenhuma IA com pasta de skills nesta máquina.")
    quando = time.strftime("%Y%m%d-%H%M%S")
    feito = {}
    for ia in destinos:
        destino = Path(ia["pasta"]) / skill
        antes = _estado(origem, destino)
        if antes == "em_dia" or (so_atualizar and antes == "ausente"):
            feito[ia["id"]] = antes
            continue
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            novo = destino.parent / f".{skill}.orbit-novo"
            if novo.exists():
                shutil.rmtree(novo)
            shutil.copytree(origem, novo, ignore=shutil.ignore_patterns(*LIXO))
            if destino.exists():
                guarda = _dados() / "skills_antigas" / ia["id"] / f"{skill}-{quando}"
                guarda.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(destino), str(guarda))
            novo.rename(destino)
            feito[ia["id"]] = "em_dia"
            log.info("Skill %s %s em %s", skill, "atualizada" if antes == "desatualizada" else "instalada", ia["nome"])
        except OSError as e:
            log.warning("Não instalei a skill %s em %s: %s", skill, ia["nome"], e)
            feito[ia["id"]] = antes
            feito["erro"] = f"Não consegui instalar em {ia['nome']}."
    return feito


def atualizar_todas(pasta: str) -> dict:
    """Atualiza o que esta máquina já tem e ficou para trás. Não instala skill nova."""
    lista = listar(pasta)
    if not lista["ok"]:
        raise Erro(lista["motivo"])
    feitas, erros = [], []
    for setor in lista["setores"]:
        for s in setor["skills"]:
            if "desatualizada" not in s["estados"].values():
                continue
            r = instalar(pasta, s["setor"], s["id"], so_atualizar=True)
            (erros if r.get("erro") else feitas).append(s["id"])
    return {"atualizadas": feitas, "erros": erros}
