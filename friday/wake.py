"""Palavra de ativação: chamar a assistente pelo nome, sem apertar nada ("AVA, abre o Chrome").

Não carrega modelo novo na memória. Um detector de volume barato separa as falas do silêncio, e só o começo de cada
fala passa pelo Whisper que já está carregado. Se a fala começa com o nome, o resto vira o pedido; se for só o nome,
abre o microfone como o atalho faria.

Privacidade: o que não começa com o nome é descartado na hora e nunca vai para o log, para a memória ou para a nuvem.
No mudo (e no modo jogo) o microfone fica fechado.
"""
import logging
import re
import threading
import time
import unicodedata
from collections import deque

import numpy as np

from . import assistente, config, gamemode, orbit, voice

log = logging.getLogger("friday.wake")

RATE = 16000
BLOCK = 1600            # 0,1 s
PRE_ROLL = 4            # blocos guardados antes da fala começar (o "A" de "AVA" é curto e baixo)
END_QUIET = 1.0         # silêncio que encerra a fala (menos que isso cortava o pedido na vírgula)
MIN_SECONDS = 0.3
MAX_SECONDS = 12
BUDGET = 12.0           # segundos de Whisper por minuto sem ninguém chamar; passou disso (TV, reunião), pausa
PAUSE = 60

_on = threading.Event()
_spent: deque = deque()  # (quando, segundos de Whisper) das falas que não eram para ela
_pause_until = [0.0]
_thread: threading.Thread | None = None
_LEAD = {"ei", "oi", "ola", "hey", "ok", "o", "e", "ai"}  # "ei AVA", "ô AVA"
_SWAPS = ({"a", "e"}, {"e", "i"}, {"o", "u"})  # vogais iniciais que o Whisper confunde ("Eva" por "Ava")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _key(word: str) -> str:
    """Como o Whisper costuma escrever o mesmo som: 'Eiva', 'Ávah', 'Avaa' -> 'eva', 'ava', 'ava'."""
    w = re.sub(r"[^a-z0-9]", "", _norm(word))
    w = w.replace("ei", "e").replace("ey", "e").replace("h", "")
    return re.sub(r"(.)\1+", r"\1", w)


def _dist(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _same(heard: str, name: str) -> bool:
    h, n = _key(heard), _key(name)
    if not h or not n:
        return False
    if h == n:
        return True
    if len(n) >= 6:
        return _dist(h, n) <= 2
    if len(n) == 5:
        return _dist(h, n) <= 1
    # Nome curto ("AVA"): tolerância de uma letra pegaria "asa", "ala", "ata". Só aceita vogal inicial parecida ("Eva").
    return len(h) == len(n) and h[1:] == n[1:] and {h[0], n[0]} in _SWAPS


def match(text: str) -> tuple[bool, str]:
    """(começa com o nome?, o pedido que veio depois do nome)."""
    words = list(re.finditer(r"[^\W_]+", text))
    for skip in (0, 1):
        if skip and not (len(words) > 1 and _norm(words[0].group()) in _LEAD):
            break
        for name in (assistente.NOME, *assistente.APELIDOS):
            n = max(1, len(name.split()))
            got = words[skip:skip + n]
            if len(got) == n and _same("".join(w.group() for w in got), name):
                return True, text[got[-1].end():].lstrip(" ,.!?:;-–—").strip()
            # O Whisper às vezes parte o nome em dois ("A va, abre..."). Só vale colado e idêntico: com pontuação no
            # meio ("Ah, vá!") ou letra sobrando ("A Ava é boa") é outra coisa.
            got = words[skip:skip + n + 1]
            if (len(got) == n + 1 and not text[got[0].end():got[-1].start()].strip(" ")
                    and _norm("".join(w.group() for w in got)) == re.sub(r"[^a-z0-9]", "", _norm(name))):
                return True, text[got[-1].end():].lstrip(" ,.!?:;-–—").strip()
    return False, ""


def _transcribe(samples: np.ndarray) -> tuple[str, bool]:
    """(texto, confiável?). Sem a dica de vocabulário do Whisper: com ela, em áudio ruim ele devolve a própria dica,
    que começa com o nome da assistente, e isso parecia um chamado."""
    with voice._stt_lock:
        segs = voice._worker_transcribe(samples, plain=True)
    kept = [s for s in segs if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8) and s.avg_logprob > -1.2]
    text = "".join(s.text for s in kept).strip()
    sure = bool(kept) and all(s.no_speech_prob < 0.5 and s.avg_logprob > -1.0 for s in kept)
    return text, sure


def _fix(text: str) -> str:
    for pat, rep in voice._FIXES:
        text = re.sub(pat, rep, text, flags=re.I)
    return text


def _blocked() -> bool:
    from . import desktop
    return (not _on.is_set() or desktop._busy.is_set() or orbit.muted() or gamemode.is_on()
            or time.time() < _pause_until[0])


def _handle(audio: np.ndarray) -> float:
    """Confere uma fala. Devolve os segundos de Whisper gastos, ou -1 se a assistente foi chamada."""
    from . import desktop
    t0 = time.time()
    # A fala inteira de uma vez: conferir só o começo cortava palavras no meio e o nome saía errado ("A VAC").
    text, sure = _transcribe(audio)
    hit, rest = match(text)
    if not hit:
        return time.time() - t0  # conversa dos outros: descartada, sem log
    if _blocked():
        return -1
    if rest:
        log.info("Chamada pelo nome, com pedido: %r", rest)
        desktop.ask_text(_fix(rest))
    elif sure and orbit._trigger:
        log.info("Chamada pelo nome: abrindo o microfone")
        orbit._trigger()
    return -1


def _listen() -> None:
    """Uma sessão de microfone aberto. Sai quando precisa fechar o microfone (conversa em andamento, mudo, desligada)."""
    from . import desktop
    recent = deque(maxlen=50)          # volume dos últimos 5 s, para saber o ruído do ambiente
    pre = deque(maxlen=PRE_ROLL)
    seg: list[np.ndarray] = []
    loud_run = quiet = 0
    mic = desktop.mic_version
    with desktop._open_mic() as stream:
        while not _blocked() and mic == desktop.mic_version:  # trocaram o microfone: sai e reabre no novo
            block, _ = stream.read(BLOCK)
            mono = block[:, 0].copy()
            rms = float(np.sqrt(np.mean(mono ** 2)))
            recent.append(rms)
            floor = float(np.percentile(recent, 20)) if len(recent) >= 10 else rms
            loud = rms > max(desktop.MIN_RMS * 2, floor * 2.2)
            if not seg:
                loud_run = loud_run + 1 if loud else 0
                if loud_run >= 2:  # 0,2 s seguidos acima do ruído: começou uma fala
                    seg, quiet = [*pre, mono], 0
                else:
                    pre.append(mono)
                continue
            seg.append(mono)
            quiet = 0 if loud else quiet + 1
            if quiet * BLOCK < RATE * END_QUIET and len(seg) * BLOCK < RATE * MAX_SECONDS:
                continue
            audio, seg, loud_run = np.concatenate(seg), [], 0
            pre.clear()
            if audio.size < RATE * MIN_SECONDS:
                continue
            cost = _handle(audio)
            if cost < 0:
                return  # foi chamada: a conversa assume o microfone
            now = time.time()
            _spent.append((now, cost))
            while _spent and now - _spent[0][0] > 60:
                _spent.popleft()
            if sum(c for _, c in _spent) > BUDGET:
                log.info("Muita fala no ambiente sem me chamarem: pauso a escuta do nome por %d s", PAUSE)
                _pause_until[0] = now + PAUSE
                _spent.clear()
            return  # reabre o microfone: o que entrou durante a transcrição está velho


def _run() -> None:
    log.info("Escuta do nome ligada (%s)", ", ".join([assistente.NOME, *assistente.APELIDOS]))
    while _on.is_set():
        if _blocked():
            time.sleep(0.3)
            continue
        try:
            _listen()
        except Exception:
            log.exception("Escuta do nome falhou; tento de novo em 10 s")
            time.sleep(10)
    log.info("Escuta do nome desligada")


def set_on(on: bool) -> None:
    global _thread
    if on == _on.is_set():
        return
    if not on:
        _on.clear()
        return
    _on.set()
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_run, daemon=True, name="escuta-nome")
        _thread.start()


def is_on() -> bool:
    return _on.is_set()
