"""Reconhecimento de voz (Whisper) num processo à parte.

Carregar o faster-whisper dentro do bot passou a derrubar o processo inteiro (access violation nativo,
2026-10-18). Aqui, no pior caso, só este processo morre e o bot segue no ar.

Protocolo (stdin/stdout binários): o bot manda 4 bytes (tamanho, little-endian; o bit mais alto pede a transcrição
sem a dica de vocabulário) + amostras float32 16 kHz;
o worker responde uma linha JSON com os trechos [{text, no_speech_prob, avg_logprob}].
Ao subir, imprime {"ready": true} quando o modelo está carregado.
"""
import json
import struct
import sys

import numpy as np


def main() -> None:
    from .voice import _PROMPT, _load_whisper
    model = _load_whisper()
    out = sys.stdout.buffer
    out.write(b'{"ready": true}\n'); out.flush()
    inp = sys.stdin.buffer
    while True:
        head = inp.read(4)
        if len(head) < 4:
            return
        (n,) = struct.unpack("<I", head)
        # Bit mais alto do tamanho = "sem dica de vocabulário" (palavra de ativação): com a dica, em áudio ruim o
        # Whisper devolve a própria dica ("AVA, Fulano."), e isso parecia alguém chamando a assistente.
        plain, n = bool(n & 0x80000000), n & 0x7FFFFFFF
        samples = np.frombuffer(inp.read(n), np.float32)
        try:
            # Palavra de ativação (plain): busca simples (beam 1), umas 2x mais leve. Roda a cada fala do ambiente e só
            # precisa acertar o nome no começo; o pedido de verdade vem na mesma transcrição e o Claude entende.
            segments, _ = model.transcribe(samples, language="pt", beam_size=1 if plain else 5, vad_filter=True,
                                           initial_prompt=None if plain else _PROMPT, condition_on_previous_text=False)
            res = [{"text": s.text, "no_speech_prob": s.no_speech_prob, "avg_logprob": s.avg_logprob} for s in segments]
        except Exception as e:
            res = {"error": str(e)}
        out.write(json.dumps(res).encode() + b"\n"); out.flush()


if __name__ == "__main__":
    main()
