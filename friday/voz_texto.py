"""Preparo do texto e limpeza do áudio da voz própria (Qwen3-TTS). Roda só no processo da voz (friday/tts_worker.py).

- Títulos em inglês ganham aspas: com aspas o modelo pronuncia certo ("Shape of You"; sem aspas saía "Chop of You").
  Nome de banda depois de "do/da" fica sem aspas: com aspas piorava ("Mumford and Sons").
- Algumas palavras vão com outra grafia só para a voz (nome com "th" lido em inglês, por exemplo): lista em
  pronuncia.txt, na pasta da referência da voz (models/voz-propria), "palavra = grafia" por linha (fica só no PC).
- Respiros (trechos de ar entre as palavras) são abaixados depois de gerar.
- O volume é nivelado ao longo da fala: em frases longas o modelo vai perdendo força (uns 6 a 8 dB em 25 s, medido
  em 26/10), então o começo saía alto e o fim baixo.
"""
import re
from pathlib import Path

import numpy as np

# Grafia só para a fala (o texto mostrado na tela não muda). Preenchida por carregar_pronuncia().
PRONUNCIA: list[tuple[str, str]] = []


def carregar_pronuncia(arquivo: Path) -> None:
    """Lê "palavra = grafia" (uma por linha, # comenta) do pronuncia.txt ao lado da referência da voz."""
    PRONUNCIA.clear()
    if arquivo.exists():
        for line in arquivo.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                a, b = (s.strip() for s in line.split("=", 1))
                PRONUNCIA.append((rf"\b{re.escape(a)}\b", b))

# Palavras inglesas que no Brasil se falam do jeito português ("time" de futebol = "tchími").
_PT_FIXO = {"time"}
_TOKEN = re.compile(r"[A-Za-zÀ-ÿ]+(?:['’][A-Za-z]+)?|&|[^\sA-Za-zÀ-ÿ&]+|\s+")


def _z(w: str, lang: str) -> float:
    from wordfreq import zipf_frequency
    return zipf_frequency(w, lang)


def _ingles(w: str) -> bool:
    w = w.lower().replace("’", "'")
    if w in _PT_FIXO:
        return False
    en, pt = _z(w, "en"), _z(w, "pt")
    return (en >= 2.5 and pt < 1.5) or (en >= 3 and en - pt >= 0.8)


def _nome_ingles(w: str) -> bool:
    """Nome próprio que não é palavra comum em português (Sheeran, Mumford, Chrome)."""
    en, pt = _z(w.lower(), "en"), _z(w.lower(), "pt")
    return w[0].isupper() and (pt < 3.5 or en >= pt) and w.lower() not in _PT_FIXO


def trechos(text: str) -> list[tuple[str, str]]:
    """Divide o texto em [(idioma, trecho)]: nomes e termos em inglês viram 'en', o resto 'pt'."""
    toks = _TOKEN.findall(text)
    lang = ["pt"] * len(toks)
    words = [i for i, t in enumerate(toks) if t[0].isalpha() or t == "&"]
    i = 0
    while i < len(words):
        # sequência de palavras só separadas por espaço
        j = i
        while j + 1 < len(words) and all(toks[k].isspace() for k in range(words[j] + 1, words[j + 1])):
            j += 1
        run = words[i:j + 1]
        for k in run:
            if toks[k] == "&" or _ingles(toks[k]):
                lang[k] = "en"
        # dois ou mais nomes próprios estrangeiros seguidos (Ed Sheeran)
        for a in range(len(run) - 1):
            if _nome_ingles(toks[run[a]]) and _nome_ingles(toks[run[a + 1]]):
                lang[run[a]] = lang[run[a + 1]] = "en"
        # nome próprio colado a uma palavra inglesa vira inglês também (Mumford, Sons, Rhapsody)
        changed = True
        while changed:
            changed = False
            for a, k in enumerate(run):
                if lang[k] == "pt" and _nome_ingles(toks[k]) and (
                        (a > 0 and lang[run[a - 1]] == "en") or (a + 1 < len(run) and lang[run[a + 1]] == "en")):
                    lang[k] = "en"
                    changed = True
        i = j + 1
    out: list[list[str]] = []
    for k, t in enumerate(toks):
        lg = lang[k] if (t[0].isalpha() or t == "&") else (out[-1][0] if out else "pt")  # espaço e pontuação: trecho anterior
        if out and out[-1][0] == lg:
            out[-1][1] += t
        else:
            out.append([lg, t])
    return [(lg, s) for lg, s in out]


# ---------- números por extenso ----------
# O modelo lê dígitos errado ("182" saiu "mil oitocentos e dois"), então tudo vira palavra antes de ir para ele:
# horas (7h30, 07:30), porcentagem, decimais com vírgula, milhares com ponto, ordinais curtos (1º) e inteiros.
_UNI = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze",
        "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DEZ = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
_CEN = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos", "oitocentos", "novecentos"]
_ORD = ["", "primeiro", "segundo", "terceiro", "quarto", "quinto", "sexto", "sétimo", "oitavo", "nono", "décimo"]


def _ate_999(n: int, fem: bool = False) -> str:
    if n == 100:
        return "cem"
    c, r = divmod(n, 100)
    partes = [_CEN[c]] if c else []
    if r:
        if r < 20:
            u = _UNI[r]
            if fem and r in (1, 2):
                u = {1: "uma", 2: "duas"}[r]
            partes.append(u)
        else:
            d, u = divmod(r, 10)
            s = _DEZ[d]
            if u:
                s += " e " + ({1: "uma", 2: "duas"}[u] if fem and u in (1, 2) else _UNI[u])
            partes.append(s)
    return " e ".join(partes)


def extenso(n: int, fem: bool = False) -> str:
    """Inteiro por extenso em português (até os bilhões). fem: "duas horas", "uma hora"."""
    if n < 0:
        return "menos " + extenso(-n, fem)
    if n == 0:
        return "zero"
    if n < 1000:
        return _ate_999(n, fem)
    grupos, partes = [(1_000_000_000, "bilhão", "bilhões"), (1_000_000, "milhão", "milhões"), (1000, "mil", "mil")], []
    for base, um, varios in grupos:
        q, n = divmod(n, base)
        if q:
            partes.append((q, base, "mil" if base == 1000 and q == 1 else f"{_ate_999(q)} mil" if base == 1000
                           else f"{'um' if q == 1 else extenso(q)} {um if q == 1 else varios}"))
    if n:
        partes.append((n, 1, _ate_999(n, fem)))
    # "e" só antes do último grupo, quando ele é "redondo" ou menor que cem: "mil e duzentos", "dois mil e vinte e
    # seis", "dois milhões e quinhentos mil"; sem "e" em "mil oitocentos e dois"
    q, base, ultimo = partes[-1]
    redondo = q < 100 or q % 100 == 0
    texto = " ".join(t for _, _, t in partes[:-1])
    return (texto + (" e " if redondo else " ") + ultimo) if texto else ultimo


def _hora(h: int, m: int) -> str:
    s = extenso(h, fem=True) + (" hora" if h == 1 else " horas")
    if m:
        s += " e " + extenso(m, fem=False) + (" minuto" if m == 1 else "")
    return s


_FEM = r"horas?|vez(?:es)?|pessoas?|semanas?|p[áa]ginas?|vagas?|mensagens?|casas?|ruas?|avenidas?|reuni(?:ão|ões)|notas?|tarefas?|m[úu]sicas?|faixas?|not[íi]cias?|ocorr[êe]ncias?|obras?|vias?|unidades?|toneladas?|gramas?|calorias?|s[ée]ries?|lojas?|contas?|parcelas?|cotas?"


def numeros_por_extenso(text: str) -> str:
    """Troca os números do texto por palavras, na ordem que não deixa um padrão comer o outro."""
    t = text
    t = re.sub(r"\b(\d{1,2})[h:](\d{2})\b", lambda m: _hora(int(m[1]), int(m[2])), t)   # 7h30, 07:30
    t = re.sub(r"\b(\d{1,2})h\b", lambda m: _hora(int(m[1]), 0), t)                       # 7h
    t = re.sub(r"\b(\d{1,2})[ºª°]", lambda m: _ORD[int(m[1])] if 0 < int(m[1]) <= 10 else m[0], t)   # 1º
    t = re.sub(r"R\$\s?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?", lambda m: _reais(m[1], m[2]), t)      # R$ 1.250,00
    t = re.sub(r"\b(\d{1,3}(?:\.\d{3})+)\b", lambda m: extenso(int(m[1].replace(".", ""))), t)        # 1.802
    t = re.sub(r"\b(\d+)[,.](\d+)\s?%", lambda m: f"{extenso(int(m[1]))} vírgula {' '.join(_UNI[int(c)] for c in m[2])} por cento", t)
    t = re.sub(r"\b(\d+)\s?%", lambda m: f"{extenso(int(m[1]))} por cento", t)
    t = re.sub(r"\b(\d+),(\d+)\b", lambda m: f"{extenso(int(m[1]))} vírgula {' '.join(_UNI[int(c)] for c in m[2])}", t)   # 1,5
    t = re.sub(r"\b(\d+)\.(\d{1,2})\b", lambda m: f"{extenso(int(m[1]))} ponto {' '.join(_UNI[int(c)] for c in m[2])}", t)   # 1.5 (versão)
    t = re.sub(r"\b(\d+)(\s+)(" + _FEM + r")\b", lambda m: extenso(int(m[1]), fem=True) + m[2] + m[3], t, flags=re.I)
    t = re.sub(r"\b\d+\b", lambda m: extenso(int(m[0])), t)
    return t


def _reais(inteiro: str, cent: str | None) -> str:
    n = int(inteiro.replace(".", ""))
    s = extenso(n) + (" real" if n == 1 else " reais")
    if cent and int(cent):
        c = int(cent)
        s += " e " + extenso(c) + (" centavo" if c == 1 else " centavos")
    return s


def preparar(text: str) -> str:
    """Texto como a voz deve ler: números por extenso, aspas nos títulos em inglês e grafias de pronúncia."""
    text = numeros_por_extenso(text)
    out = ""
    for lg, s in trechos(text):
        depois_de = re.search(r"\b(d[oae]s?|feat\.?|com)\s*$", out, re.I)
        if lg == "en" and (len(s.split()) >= 2 or s.strip()[0].isupper()) and "“" not in s and not depois_de:
            m = re.match(r"(\s*)(.*?\w)(\W*)$", s, re.S)
            out += f"{m[1]}“{m[2]}”{m[3]}"
        else:
            out += s
    for pat, rep in PRONUNCIA:
        out = re.sub(pat, rep, out)
    return out


def max_passos(text: str) -> int:
    """Trava de duração: o modelo às vezes não para de falar (uma vez gerou 147 s).
    ~15 letras por segundo, folga de 2x + 2 s, 12 passos por segundo de áudio."""
    return int(12 * (len(text) / 15 * 2 + 2))


# ---------- respiros ----------

def _tem_tom(x: np.ndarray, sr: int) -> bool:
    # cordas vocais vibrando: pico forte de autocorrelação entre 70 e 400 Hz
    x = x - x.mean()
    c = np.correlate(x, x, "full")[len(x) - 1:]
    if c[0] <= 0:
        return False
    lo, hi = int(sr / 400), min(int(sr / 70), len(c) - 1)
    return c[lo:hi].max() > 0.45 * c[0]


def respiros(a: np.ndarray, sr: int) -> list[tuple[int, int]]:
    """Trechos de 0,1 a 0,7 s sem tom, bem mais fracos que a fala e mais graves que "s"/"ch" (essas ficam acima de 4 kHz)."""
    n = int(sr * 0.02)
    fs = [a[i:i + n] for i in range(0, len(a) - n, n)]
    if not fs:
        return []
    db = np.array([10 * np.log10((f ** 2).mean() + 1e-12) for f in fs])
    pico = np.percentile(db, 95)
    freq = np.fft.rfftfreq(n, 1 / sr)
    janela = np.hanning(n)

    def centro(f):
        X = np.abs(np.fft.rfft(f * janela)) ** 2
        return (X * freq).sum() / (X.sum() + 1e-12)

    cand = [(not _tem_tom(f, sr)) and pico - 50 < d < pico - 20 and centro(f) < 3500 for f, d in zip(fs, db)]
    out, i = [], 0
    while i < len(cand):
        if not cand[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(cand) and cand[j + 1]:
            j += 1
        if 0.1 <= (j - i + 1) * n / sr <= 0.7:
            out.append((i * n, (j + 1) * n))
        i = j + 1
    return out


def tirar_respiros(a: np.ndarray, sr: int, ganho_db: float = -35) -> np.ndarray:
    """Abaixa os respiros em 35 dB, com rampa curta nas bordas para não estalar."""
    a = np.array(a, dtype=np.float32, copy=True)
    g, r = 10 ** (ganho_db / 20), int(0.01 * sr)
    for s, e in respiros(a, sr):
        env = np.full(e - s, g, np.float32)
        k = min(r, (e - s) // 2)
        env[:k] = np.linspace(1, g, k)
        env[-k:] = np.linspace(g, 1, k)
        a[s:e] *= env
    return a


# ---------- nível ao longo da fala ----------

def _nivel_db(a: np.ndarray, sr: int, passo: float = 0.02) -> tuple[np.ndarray, int]:
    """RMS em dB por janela de 20 ms."""
    n = int(sr * passo)
    k = len(a) // n
    if k == 0:
        return np.zeros(0), n
    q = a[:k * n].reshape(k, n).astype(np.float64)
    return 10 * np.log10((q ** 2).mean(1) + 1e-12), n


def nivelar(a: np.ndarray, sr: int, faixa_db: float = 8, janela: float = 2.5) -> np.ndarray:
    """Deixa a fala no mesmo nível do começo ao fim.

    Mede a potência só onde há fala (pausas não contam), tira a média móvel de ~2,5 s (em potência, para as sílabas
    fortes mandarem e um ataque suave não puxar o ganho para cima), e aplica o ganho que leva cada trecho à potência
    média da frase inteira, no máximo faixa_db para cima ou para baixo. Se algum pico passar do teto, a frase
    inteira desce um pouco (sem distorcer).
    """
    a = np.asarray(a, dtype=np.float32)
    db, n = _nivel_db(a, sr)
    if len(db) < 10:
        return a
    fala = db > np.percentile(db, 95) - 25  # bem abaixo do pico é pausa, respiro ou cauda
    if fala.sum() < 10:
        return a
    idx = np.arange(len(db))
    pot = 10 ** (db / 10)
    curva = np.interp(idx, idx[fala], pot[fala])  # nas pausas, segue o nível da fala em volta
    w = max(1, int(janela / 0.02))
    nucleo = np.ones(w) / w
    curva = np.convolve(np.pad(curva, w, mode="edge"), nucleo, mode="same")[w:-w]  # ida e volta: sem atraso
    alvo = pot[fala].mean()
    ganho_db = np.clip(10 * np.log10(alvo / (curva + 1e-12)), -faixa_db, faixa_db)
    centros = (idx + 0.5) * n
    ganho = 10 ** (np.interp(np.arange(len(a)), centros, ganho_db) / 20)
    out = (a * ganho).astype(np.float32)
    pico = float(np.abs(out).max()) if len(out) else 0.0
    if pico > 0.95:
        out *= 0.95 / pico
    return out
