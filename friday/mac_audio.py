"""Som no Mac: volume geral, mudo, saídas, microfone e quais programas estão tocando.

Usa o Core Audio do macOS direto por ctypes (sem dependência nova). As mesmas funções e os mesmos formatos do
audio.py / audio_route.py do Windows, para a aba Som e os comandos de voz funcionarem iguais.

O macOS não tem volume por programa: a lista de programas mostra quem está tocando, sem controle individual.
A lista vem dos "process objects" do Core Audio (macOS 14.2 ou mais novo); em versões antigas fica vazia.
"""
import ctypes
import struct
from ctypes import POINTER, byref, c_bool, c_char_p, c_float, c_int32, c_long, c_uint32, c_void_p, sizeof

import psutil

_ca = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
_cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")


class _Addr(ctypes.Structure):
    _fields_ = [("sel", c_uint32), ("scope", c_uint32), ("elem", c_uint32)]


def _4(code: str) -> int:
    return struct.unpack(">I", code.encode())[0]


SYSTEM = 1  # kAudioObjectSystemObject
GLOBAL, OUTPUT, INPUT = _4("glob"), _4("outp"), _4("inpt")

_ca.AudioObjectHasProperty.argtypes = [c_uint32, POINTER(_Addr)]
_ca.AudioObjectHasProperty.restype = c_bool
_ca.AudioObjectGetPropertyDataSize.argtypes = [c_uint32, POINTER(_Addr), c_uint32, c_void_p, POINTER(c_uint32)]
_ca.AudioObjectGetPropertyData.argtypes = [c_uint32, POINTER(_Addr), c_uint32, c_void_p, POINTER(c_uint32), c_void_p]
_ca.AudioObjectSetPropertyData.argtypes = [c_uint32, POINTER(_Addr), c_uint32, c_void_p, c_uint32, c_void_p]
_ca.AudioObjectIsPropertySettable.argtypes = [c_uint32, POINTER(_Addr), POINTER(c_bool)]
_cf.CFStringGetCString.argtypes = [c_void_p, c_char_p, c_long, c_uint32]
_cf.CFStringGetCString.restype = c_bool
_cf.CFStringCreateWithCString.argtypes = [c_void_p, c_char_p, c_uint32]
_cf.CFStringCreateWithCString.restype = c_void_p
_cf.CFRelease.argtypes = [c_void_p]
_UTF8 = 0x08000100


def _has(obj: int, sel: str, scope: int = GLOBAL) -> bool:
    return bool(_ca.AudioObjectHasProperty(obj, byref(_Addr(_4(sel), scope, 0))))


def _get(obj: int, sel: str, scope: int = GLOBAL, ctype=c_uint32):
    value, size = ctype(), c_uint32(sizeof(ctype))
    if _ca.AudioObjectGetPropertyData(obj, byref(_Addr(_4(sel), scope, 0)), 0, None, byref(size), byref(value)):
        return None
    return value.value


def _set(obj: int, sel: str, scope: int, value) -> bool:
    addr, ok = _Addr(_4(sel), scope, 0), c_bool(False)
    if not _has(obj, sel, scope) or _ca.AudioObjectIsPropertySettable(obj, byref(addr), byref(ok)) or not ok.value:
        return False
    return _ca.AudioObjectSetPropertyData(obj, byref(addr), 0, None, sizeof(value), byref(value)) == 0


def _list(obj: int, sel: str, scope: int = GLOBAL) -> list[int]:
    addr, size = _Addr(_4(sel), scope, 0), c_uint32(0)
    if _ca.AudioObjectGetPropertyDataSize(obj, byref(addr), 0, None, byref(size)) or not size.value:
        return []
    buf = (c_uint32 * (size.value // 4))()
    if _ca.AudioObjectGetPropertyData(obj, byref(addr), 0, None, byref(size), buf):
        return []
    return list(buf)[: size.value // 4]


def _str(obj: int, sel: str) -> str:
    ref = _get(obj, sel, GLOBAL, c_void_p)
    if not ref:
        return ""
    buf = ctypes.create_string_buffer(512)
    ok = _cf.CFStringGetCString(ref, buf, 512, _UTF8)
    _cf.CFRelease(ref)
    return buf.value.decode("utf-8", "replace") if ok else ""


# ---------- Dispositivos ----------

def _devices(scope: int = OUTPUT) -> list[dict]:
    """Dispositivos com saída (ou entrada). O id é o UID do Core Audio, que não muda entre reinícios."""
    out = []
    for dev in _list(SYSTEM, "dev#"):
        if _list(dev, "stm#", scope):
            out.append({"id": _str(dev, "uid "), "name": _str(dev, "lnam") or "?", "dev": dev})
    return out


def _default(scope: int = OUTPUT) -> int:
    return _get(SYSTEM, "dOut" if scope == OUTPUT else "dIn ") or 0


def _volume(dev: int, scope: int = OUTPUT) -> int | None:
    v = _get(dev, "vmvc", scope, c_float)  # volume principal "virtual": o mesmo das teclas de volume
    return None if v is None else round(v * 100)


def _muted(dev: int, scope: int = OUTPUT) -> bool:
    return bool(_get(dev, "mute", scope))


# ---------- Programas tocando ----------

def _app_name(pid: int) -> tuple[str, str]:
    """(id, nome) do programa dono do processo: o primeiro .app do caminho (um Helper do Chrome vira "Google Chrome")."""
    try:
        exe = psutil.Process(pid).exe()
    except Exception:
        return "", ""
    for part in exe.split("/"):
        if part.endswith(".app"):
            name = part[:-4]
            return name.lower().replace(" ", ""), name
    name = exe.rsplit("/", 1)[-1]
    return name.lower(), name


_SYSTEM_SOUNDS = ("coreaudiod", "systemsoundserverd", "loginwindow", "controlcenter", "siri", "avconferenced", "corespeechd")


def _playing() -> dict[str, dict]:
    """Programas que estão mandando som para alguma saída agora."""
    apps: dict[str, dict] = {}
    for proc in _list(SYSTEM, "prs#"):
        if not _get(proc, "piro"):
            continue
        aid, name = _app_name(_get(proc, "ppid", GLOBAL, c_int32) or 0)
        if aid and aid not in _SYSTEM_SOUNDS:
            apps[aid] = {"id": aid, "name": name, "volume": None, "muted": False, "active": True}
    return apps


def sessions() -> dict:
    dev = _default()
    apps = sorted(_playing().values(), key=lambda a: a["name"].lower())
    vol = _volume(dev)
    return {"apps": apps, "master": vol if vol is not None else 100, "masterMuted": _muted(dev),
            "masterFixed": vol is None,  # ex.: monitor por HDMI, que não deixa o Mac mexer no volume
            "device": _str(dev, "lnam"), "perApp": False}


def set_master(volume: float | None = None, mute: bool | None = None) -> str:
    dev = _default()
    if volume is not None:
        if not _set(dev, "vmvc", OUTPUT, c_float(max(0.0, min(1.0, float(volume) / 100)))):
            return f"A saída {_str(dev, 'lnam')} não deixa o Mac mudar o volume (ajuste no próprio aparelho)."
    if mute is not None:
        _set(dev, "mute", OUTPUT, c_uint32(1 if mute else 0))
    vol = _volume(dev)
    return f"Volume geral: {vol if vol is not None else '?'}%" + (" (mudo)" if _muted(dev) else "") + "."


def set_app(app: str, volume: float | None = None, mute: bool | None = None) -> str:
    return "O macOS não tem volume por programa; só o volume geral. Diga o volume geral que eu ajusto."


def app_peak(app: str) -> float:
    """1 se o programa está mandando som agora, 0 se não (no Windows é o nível; aqui basta saber se toca)."""
    key = app.lower().replace(" ", "")
    return 1.0 if any(key in aid for aid in _playing()) else 0.0


def beat_watch(app: str, publish) -> None:
    """A batida da música vem do medidor do Windows; no Mac não tem (a onda da ilha fica parada)."""


# ---------- Saídas e microfone ----------

def outputs() -> dict:
    devs = _devices(OUTPUT)
    cur = _default(OUTPUT)
    mic = _default(INPUT)
    return {"outputs": [{"id": d["id"], "name": d["name"]} for d in devs],
            "default": next((d["id"] for d in devs if d["dev"] == cur), ""),
            "mic": _str(mic, "lnam") if mic else "", "micMuted": _mic_muted(mic) if mic else None}


def app_outputs() -> dict[str, str]:
    return {}


def set_default(dev_id: str) -> str:
    d = next((x for x in _devices(OUTPUT) if x["id"] == dev_id), None)
    if not d:
        return "Não achei esse dispositivo de saída."
    for sel in ("dOut", "sOut"):  # saída padrão e a dos sons do sistema
        _set(SYSTEM, sel, GLOBAL, c_uint32(d["dev"]))
    return f"Saída padrão: {d['name']}."


def set_app_output(app: str, dev_id: str = "") -> str:
    return "No macOS a saída de som é a mesma para todos os programas."


def _mic_muted(dev: int) -> bool:
    if _has(dev, "mute", INPUT):
        return _muted(dev, INPUT)
    return _volume(dev, INPUT) == 0


_mic_volume: dict[int, float] = {}  # microfones sem botão de mudo: guarda o volume para devolver depois


def mic_mute(mute: bool | None = None) -> str:
    """Muta (ou tira do mudo) todos os microfones. mute=None alterna."""
    devs = _devices(INPUT)
    if not devs:
        return "Nenhum microfone ligado."
    if mute is None:
        cur = _default(INPUT)
        mute = not _mic_muted(cur) if cur else True
    for d in devs:
        dev = d["dev"]
        if _set(dev, "mute", INPUT, c_uint32(1 if mute else 0)):
            continue
        if mute:  # sem mudo: zera o volume de entrada
            v = _get(dev, "vmvc", INPUT, c_float)
            if v:
                _mic_volume[dev] = v
            _set(dev, "vmvc", INPUT, c_float(0.0))
        else:
            _set(dev, "vmvc", INPUT, c_float(_mic_volume.pop(dev, 0.7)))
    return "Microfone mudo." if mute else "Microfone ligado."
