"""Microfones: quais estão ligados, qual é o padrão do sistema e qual foi escolhido para falar com a assistente.

A escolha mora nas Configurações do Orbit (chega por POST /orbit/prefs) ou em MIC_DEVICE no .env.
"""
import sys


def _system() -> tuple[list[str], str]:
    """(nomes dos microfones ligados, nome do padrão do sistema)."""
    if sys.platform == "darwin":
        # Direto do Core Audio: enxerga o que foi ligado depois que o programa abriu (a lista do PortAudio não).
        from . import mac_audio as m
        devs = m._devices(m.INPUT)
        cur = m._default(m.INPUT)
        return [d["name"] for d in devs], next((d["name"] for d in devs if d["dev"] == cur), "")
    import sounddevice as sd
    try:
        default = sd.query_devices(kind="input")
    except Exception:
        default = None
    # No Windows cada microfone aparece uma vez por API de som (MME, DirectSound, WASAPI): fica só a do padrão.
    api = default["hostapi"] if default else sd.default.hostapi
    names = [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0 and d["hostapi"] == api]
    return list(dict.fromkeys(names)), default["name"] if default else ""


def info() -> dict:
    from . import desktop
    names, default = _system()
    chosen = desktop.mic_name()
    low = chosen.lower()
    match = None
    if chosen:
        match = next((n for n in names if n.lower() == low), None) or next((n for n in names if low in n.lower()), None)
    return {"devices": names, "default": default, "chosen": match or chosen, "missing": bool(chosen) and not match}
