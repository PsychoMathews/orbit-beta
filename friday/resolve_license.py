"""Licença do DaVinci Resolve Studio: percebe quando ela cai e avisa (pílula do Orbit, voz e Telegram).

Não fala com o Resolve: lê o log dele e a pasta de licença. Dois sinais:

1. Linhas do componente ``LeManager`` no log. O último evento manda:
   ``Using lic type`` / ``Activated`` = licenciado; qualquer ``ERROR`` ou ``Deactivated`` = sem licença.
2. Arquivo ``.lic`` na pasta de licença. Se sumiu, está sem licença.

O detector veio do "Monitor de licença do Resolve" (a bolinha da barra de menus), sem mudar a regra.
Só avisa na queda: licença ativa não aparece em lugar nenhum.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

log = logging.getLogger("friday.resolve_license")

LICENSED = "licensed"
UNLICENSED = "unlicensed"
UNKNOWN = "unknown"

LOG_NAME = "davinci_resolve.log"
POLL = 5        # s entre uma olhada e outra
NOTIFY = True   # avisar quando cai; a ilha desliga por Configurações (POST /orbit/prefs)

_LINE = re.compile(
    r"\|\s*LeManager\s*\|\s*(?P<level>\w+)\s*\|\s*(?P<when>[\d-]+ [\d:,]+)\s*\|\s*(?P<msg>.*)$"
)


@dataclass(frozen=True)
class Event:
    good: bool
    when: str
    message: str


@dataclass(frozen=True)
class Status:
    state: str
    reason: str
    when: Optional[str] = None


def classify(line: str) -> Optional[Event]:
    """Devolve o evento de licença de uma linha de log, ou None se não for um."""
    m = _LINE.search(line.rstrip("\r\n"))
    if not m:
        return None
    msg = m["msg"].strip()
    low = msg.lower()
    when = m["when"].split(",")[0]
    if m["level"].upper() == "ERROR" or "deactivated" in low:
        return Event(False, when, msg)
    if "using lic type" in low or "activated" in low:
        return Event(True, when, msg)
    return None  # linhas informativas (R_V:..., códigos soltos)


def last_event(lines: Iterable[str]) -> Optional[Event]:
    found = None
    for line in lines:
        ev = classify(line)
        if ev:
            found = ev
    return found


def has_license_file(license_dir: Path) -> Optional[bool]:
    """True/False se a pasta existe; None se não dá para saber."""
    try:
        return any(name.lower().endswith(".lic") for name in os.listdir(license_dir))
    except OSError:
        return None


def decide(event: Optional[Event], lic_file: Optional[bool]) -> Status:
    if event and not event.good:
        return Status(UNLICENSED, f"Erro de licença no log: {event.message}", event.when)
    if lic_file is False:
        return Status(UNLICENSED, "Arquivo de licença não encontrado", event.when if event else None)
    if event:
        return Status(LICENSED, "Licença ativa", event.when)
    if lic_file:
        return Status(LICENSED, "Licença ativa (arquivo presente)")
    return Status(UNKNOWN, "Sem informação de licença")


def default_paths() -> tuple[Path, Path]:
    """(pasta de logs, pasta de licença) do Resolve nesta máquina.

    RESOLVE_LOG_DIR e RESOLVE_LICENSE_DIR no .env trocam os caminhos (instalação fora do padrão).
    """
    if sys.platform == "darwin":
        logs = Path.home() / "Library/Application Support/Blackmagic Design/DaVinci Resolve/logs"
        lic = Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/.license")
    elif sys.platform == "win32":  # caminhos ainda não conferidos numa máquina Windows
        logs = Path(os.environ.get("APPDATA", "")) / "Blackmagic Design/DaVinci Resolve/Support/logs"
        lic = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Blackmagic Design/DaVinci Resolve/.license"
    else:
        raise RuntimeError(f"Plataforma não suportada: {sys.platform}")
    return Path(os.getenv("RESOLVE_LOG_DIR") or logs), Path(os.getenv("RESOLVE_LICENSE_DIR") or lic)


class LicenseMonitor:
    """Acompanha o log de forma incremental; ``poll()`` devolve o estado atual."""

    def __init__(self, log_dir: Path, license_dir: Path):
        self.log_dir = Path(log_dir)
        self.license_dir = Path(license_dir)
        self._event: Optional[Event] = None
        self._file_id: Optional[tuple[int, int]] = None
        self._offset = 0

    def poll(self) -> Status:
        self._read_log()
        return decide(self._event, has_license_file(self.license_dir))

    def _read_log(self) -> None:
        current = self.log_dir / LOG_NAME
        try:
            st = current.stat()
        except OSError:
            return
        file_id = (st.st_dev, st.st_ino)
        if file_id != self._file_id or st.st_size < self._offset:
            # primeiro uso ou o log girou: relê do zero
            self._file_id = file_id
            self._offset = 0
            self._event = self._event_from_rotated()
        if st.st_size == self._offset:
            return
        with open(current, "rb") as fh:
            fh.seek(self._offset)
            chunk = fh.read()
        end = chunk.rfind(b"\n") + 1  # só linhas completas
        if end == 0:
            return
        self._offset += end
        ev = last_event(chunk[:end].decode("utf-8", "replace").splitlines())
        if ev:
            self._event = ev

    def _event_from_rotated(self) -> Optional[Event]:
        """Último evento nos logs antigos (.1 é o mais recente)."""

        def order(p: Path) -> int:
            suffix = p.name.rsplit(".", 1)[-1]
            return int(suffix) if suffix.isdigit() else 10**6

        for path in sorted(self.log_dir.glob(LOG_NAME + ".*"), key=order):
            try:
                text = path.read_bytes().decode("utf-8", "replace")
            except OSError:
                continue
            ev = last_event(text.splitlines())
            if ev:
                return ev
        return None


# --- ligação com o Orbit -------------------------------------------------------------------------------------------

_monitor: Optional[LicenseMonitor] = None
_status: Optional[Status] = None


def check() -> Optional[Status]:
    """Olha o log e a pasta de licença agora. None = plataforma sem Resolve."""
    global _monitor, _status
    if _monitor is None:
        try:
            _monitor = LicenseMonitor(*default_paths())
        except RuntimeError:
            return None
    _status = _monitor.poll()
    return _status


def info() -> dict:
    """Último estado visto, para a aba DaVinci e a pílula: {"state", "reason", "when"}."""
    s = _status
    return {"state": s.state, "reason": s.reason, "when": s.when} if s else {"state": UNKNOWN, "reason": "", "when": None}


async def run(notify) -> None:
    from . import orbit
    last = None
    while True:
        try:
            st = await asyncio.to_thread(check)
            if st is None:
                return
            if st.state != last:
                orbit.publish("resolve_license", **info())
                # Só a queda vista acontecendo vira aviso com voz; se já estava caída ao abrir, fica o alerta da pílula.
                if st.state == UNLICENSED and last is not None and NOTIFY:
                    log.warning("Licença do DaVinci Resolve caiu: %s", st.reason)
                    await notify("⚠️ Seu DaVinci Resolve está sem licença. Feche o Resolve, abra de novo e reative"
                                 " a licença antes de exportar.",
                                 "Chefe, o DaVinci Resolve ficou sem licença.", kind="resolve_license")
                last = st.state
        except Exception:
            log.exception("Erro vendo a licença do DaVinci Resolve")
        await asyncio.sleep(POLL)
