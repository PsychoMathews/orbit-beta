"""Treino e saúde por voz: anota no cofre o que ele conta ("registra treino de peito, supino 4x10 com 70 kg",
"meu peso hoje é 82 kg"). Fica nas notas Treinos.md e Saúde.md do cofre, que ele lê e edita como qualquer nota.
"""
import logging
import re
from datetime import date, datetime, timedelta

from .tools_common import TZ, fn

log = logging.getLogger("friday.treino")


# palavra do texto -> grupo muscular (nome que vai para a nota; os dois últimos campos vieram do modelo antigo e não são usados)
PASSOS = [
    (r"peito|supino", "PEITO", ["Peito"], 0),
    (r"tr[ií]ceps", "TRÍCEPS", ["Triceps"], 1),
    (r"costas|dorsal|remada|puxada", "COSTAS", ["Costas", "Trapezio", "Lombar"], 1),
    (r"trap[eé]zio", "TRAPÉZIO", ["Trapezio"], 1),
    (r"b[ií]ceps", "BÍCEPS", ["Biceps"], 0),
    (r"antebra[cç]o", "ANTEBRAÇO", ["Antebraco"], 0),
    (r"ombro", "OMBRO FRONTAL", ["Ombro_frontal"], 0),
    (r"ombro", "OMBRO LATERAL", ["Ombro_lateral"], .5),
    (r"ombro", "OMBRO POSTERIOR", ["Ombro_posterior"], 1),
    (r"abd[oô]men|abdominal|core", "ABDÔMEN", ["Abdomen"], 0),
    (r"perna|quadr[ií]ceps|agachamento", "QUADRÍCEPS", ["Quadriceps"], 0),
    (r"perna|posterior", "POSTERIOR DE COXA", ["Posterior"], 1),
    (r"gl[uú]teo", "GLÚTEOS", ["Gluteos"], 1),
    (r"panturrilha", "PANTURRILHA", ["Panturrilha"], 1),
    (r"lombar", "LOMBAR", ["Lombar"], 1),
]


def _passos_de(texto: str) -> list[dict]:
    """Grupos musculares citados num texto ("peito e tríceps" -> PEITO, TRÍCEPS)."""
    passos, vistos = [], set()
    for pad, nome, grupos, lado in PASSOS:
        if re.search(pad, texto, re.I) and nome not in vistos:
            vistos.add(nome)
            passos.append({"nome": nome, "grupos": grupos, "lado": lado})
    return passos


def _nota_treinos():
    from . import vault
    return vault.VAULT / "Treinos.md"


TREINOS_MODELO = """# Treinos

> A assistente anota aqui cada treino que você conta: grupos, exercícios, séries e cargas.
> Uma linha por dia: `- dd/mm/aaaa · Grupos · Exercício séries x repetições carga kg; ...`

"""


# "Supino reto 4x10 70 kg", "Agachamento 3x8-10 com 80 kg", "Barra fixa 4x8"
RX_EXERCICIO = re.compile(r"^(?P<nome>.+?)\s+(?P<series>\d+)\s*[x×]\s*(?P<reps>\d+(?:\s*[-–a]\s*\d+)?)"
                          r"(?:\s*(?:com|de|a|@|·)?\s*(?P<carga>\d+(?:[.,]\d+)?)\s*(?P<un>kg|quilos?|lbs?)?)?\s*\.?$", re.I)


OMBRO = {"OMBRO FRONTAL", "OMBRO LATERAL", "OMBRO POSTERIOR"}


SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _kg(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def _exercicio(txt: str) -> dict:
    """'Supino 4x10 70 kg' -> {nome, series, reps, carga (kg ou None), texto}. O que não casar fica só com o nome."""
    txt = re.sub(r"\s+", " ", txt.strip().rstrip("."))
    m = RX_EXERCICIO.match(txt)
    if m:
        carga = m.group("carga")
        return {"nome": m.group("nome").strip(" :-"), "series": int(m.group("series")), "reps": re.sub(r"\s*[-–a]\s*", "-", m.group("reps")),
                "carga": float(carga.replace(",", ".")) if carga else None, "texto": txt}
    c = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:kg|quilos?)\b", txt, re.I)
    nome = re.sub(r"\s*(?:com\s+)?\d+(?:[.,]\d+)?\s*(?:kg|quilos?)\b.*$", "", txt, flags=re.I).strip(" :-") or txt
    return {"nome": nome, "series": 0, "reps": "", "carga": float(c.group(1).replace(",", ".")) if c else None, "texto": txt}


def _texto_exercicio(e: dict) -> str:
    """Forma canônica que vai para a nota: 'Supino 4x10 70 kg'."""
    if not e["series"]:
        return e["texto"]
    return f"{e['nome']} {e['series']}x{e['reps']}" + (f" {_kg(e['carga'])} kg" if e["carga"] is not None else "")


def _data_de(s: str, hoje: date) -> date | None:
    """dd/mm/aaaa, dd/mm, aaaa-mm-dd, 'hoje', 'ontem', 'anteontem' ou um dia da semana (o mais recente até hoje)."""
    s = _sem_acento(s or "").strip().lower()
    if not s or s == "hoje":
        return hoje
    if s == "ontem":
        return hoje - timedelta(days=1)
    if s == "anteontem":
        return hoje - timedelta(days=2)
    for i, nome in enumerate(SEMANA):
        if s.startswith(_sem_acento(nome)[:3]):
            return hoje - timedelta(days=(hoje.weekday() - i) % 7)
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d/%m"):
        try:
            d = datetime.strptime(s, fmt).date()
            return d.replace(year=hoje.year) if fmt == "%d/%m" else d
        except ValueError:
            pass
    return None


def _nomes_grupos(passos: list[dict]) -> list[str]:
    """Nomes como vão para a nota: 'Peito', 'Tríceps'; os três lados do ombro viram só 'Ombro'."""
    nomes = [p["nome"] for p in passos]
    if OMBRO <= set(nomes):
        nomes = [n for n in nomes if n not in OMBRO]
        nomes.insert(0, "OMBRO")
    return [n.capitalize() for n in nomes]


def treinos_registro() -> list[dict]:
    """[{data (date), texto, nomes:[PEITO...], passos, grupos:[Musculo_* sem prefixo], exercicios:[...]}], do mais antigo ao mais novo."""
    try:
        texto = _nota_treinos().read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for l in texto.splitlines():
        m = re.match(r"^\s*[-*]\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*[·|:-]\s*([^·|]*)(?:[·|]\s*(.*))?$", l.strip())
        if not m:
            continue
        try:
            d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
        passos = _passos_de(m.group(4))
        out.append({"data": d, "texto": m.group(4).strip(), "nomes": [p["nome"] for p in passos], "passos": passos,
                    "grupos": sorted({g for p in passos for g in p["grupos"]}),
                    "exercicios": [_exercicio(x) for x in (m.group(5) or "").split(";") if x.strip()]})
    out.sort(key=lambda r: r["data"])
    return out


def registrar_treino(grupos: str, exercicios: str = "", data: str = "") -> str:
    """Grava um treino no Treinos.md: uma linha por dia (treinar de novo no mesmo dia soma à linha: grupos novos
    entram, exercício com o mesmo nome é trocado). Responde o que gravou e a progressão de carga de cada exercício."""
    hoje = datetime.now(TZ).date()
    dia = _data_de(data, hoje)
    if dia is None:
        return f"Não entendi a data '{data}'. Use dd/mm/aaaa, 'ontem' ou o dia da semana."
    passos = _passos_de(grupos)
    if not passos:
        return (f"Não reconheci o grupo muscular em '{grupos}'. Grupos que conheço: peito, costas, ombro, bíceps, tríceps,"
                " antebraço, abdômen, quadríceps, posterior de coxa, glúteo, panturrilha, lombar, trapézio.")
    novos = [_exercicio(x) for x in re.split(r"[;\n]", exercicios or "") if x.strip()]
    anterior = {}   # progressão: a última carga de cada exercício antes deste registro
    for r in treinos_registro():
        if r["data"] < dia:
            for e in r["exercicios"]:
                if e["carga"] is not None:
                    anterior[_sem_acento(e["nome"]).lower()] = e["carga"]
    arq = _nota_treinos()
    texto = arq.read_text(encoding="utf-8") if arq.exists() else TREINOS_MODELO
    chave = dia.strftime("%d/%m/%Y")
    linhas = texto.splitlines()
    idx = next((i for i, l in enumerate(linhas) if re.match(rf"^\s*[-*]\s*{re.escape(chave)}\s*[·|:-]", l)), None)
    nomes, exs = _nomes_grupos(passos), novos
    if idx is not None:   # soma à linha do dia
        r = next(r for r in treinos_registro() if r["data"] == dia)
        nomes = _nomes_grupos(r["passos"] + [p for p in passos if p["nome"] not in r["nomes"]])
        chaves_novas = {_sem_acento(e["nome"]).lower() for e in novos}
        exs = [e for e in r["exercicios"] if _sem_acento(e["nome"]).lower() not in chaves_novas] + novos
    linha = f"- {chave} · {', '.join(nomes)}" + (" · " + "; ".join(_texto_exercicio(e) for e in exs) if exs else "")
    if idx is not None:
        linhas[idx] = linha
    else:
        linhas.append(linha)
    eh_treino = lambda l: re.match(r"^\s*[-*]\s*\d{1,2}/\d{1,2}/\d{4}\s*[·|:-]", l)   # a nota fica em ordem de data
    cab = [l for l in linhas if not eh_treino(l)]
    reg = sorted((l for l in linhas if eh_treino(l)), key=lambda l: _data_de(re.match(r"^\s*[-*]\s*(\S+)", l).group(1), hoje) or hoje)
    arq.write_text("\n".join(cab).rstrip("\n") + "\n\n" + "\n".join(reg) + "\n", encoding="utf-8")
    quando = "hoje" if dia == hoje else ("ontem" if dia == hoje - timedelta(days=1) else f"{SEMANA[dia.weekday()]} {dia.strftime('%d/%m')}")
    resposta = f"Registrado em Treinos.md ({quando}): {', '.join(nomes)}" + (" · " + "; ".join(_texto_exercicio(e) for e in exs) if exs else "") + "."
    notas = []
    for e in novos:
        k = _sem_acento(e["nome"]).lower()
        if e["carga"] is not None and k in anterior and anterior[k] != e["carga"]:
            notas.append(f"{e['nome']}: {'subiu' if e['carga'] > anterior[k] else 'caiu'} de {_kg(anterior[k])} para {_kg(e['carga'])} kg")
    if notas:
        resposta += " Progressão: " + "; ".join(notas) + "."
    return resposta


def _nota_saude():
    from . import vault
    return vault.VAULT / "Saúde.md"


SAUDE_MODELO = """# Saúde

> A assistente anota aqui o que você conta: medidas, resultados de exame e sono. Ela também lê isto.

## Medidas

## Exames

## Sono
"""


def saude_dados() -> dict:
    """{medidas:[{nome, valor}], exames:[{data, nome, valor, ref}], sono:[texto]} lidos do Saúde.md."""
    try:
        texto = _nota_saude().read_text(encoding="utf-8")
    except OSError:
        return {"medidas": [], "exames": [], "sono": []}
    medidas = []
    for l in _secao(texto, "Medidas"):
        nome, _, valor = l.partition(":")
        medidas.append({"nome": nome.strip(), "valor": valor.strip()})
    exames = []
    for l in _secao(texto, "Exames"):   # "25/10/2026 · Testosterona total: 650 ng/dL (ref. 249–836)"
        data, _, resto = l.partition(" · ")
        nome, _, valor = resto.partition(":")
        m = re.search(r"\(ref\.?\s*([^)]*)\)", valor)
        exames.append({"data": data.strip(), "nome": nome.strip(), "valor": re.sub(r"\s*\(ref[^)]*\)", "", valor).strip(), "ref": m.group(1).strip() if m else ""})
    return {"medidas": medidas, "exames": exames[-12:], "sono": _secao(texto, "Sono")[-5:]}


def registrar_saude(tipo: str, nome: str, valor: str, unidade: str = "", referencia: str = "", data: str = "") -> str:
    """Anota no Saúde.md. medida (peso, altura...): troca o valor atual e guarda o anterior no histórico;
    exame (testosterona, glicose...): uma linha por resultado com data e referência; sono: uma linha por noite."""
    arq = _nota_saude()
    texto = arq.read_text(encoding="utf-8") if arq.exists() else SAUDE_MODELO
    dia = data.strip() or datetime.now(TZ).strftime("%d/%m/%Y")
    v = f"{valor} {unidade}".strip()
    def secao_add(texto, titulo, linha, trocar=None):
        m = re.search(rf"^## {titulo}[^\n]*\n", texto, re.M)
        if not m:
            texto = texto.rstrip() + f"\n\n## {titulo}\n"
            m = re.search(rf"^## {titulo}[^\n]*\n", texto, re.M)
        fim = re.search(r"^## ", texto[m.end():], re.M)
        corpo = texto[m.end():m.end() + fim.start()] if fim else texto[m.end():]
        if trocar:
            corpo = re.sub(rf"^- {re.escape(trocar)}:.*\n?", "", corpo, flags=re.M | re.I)
        corpo = corpo.rstrip("\n") + ("\n" if corpo.strip() else "") + linha + "\n\n"
        return texto[:m.end()] + corpo.lstrip("\n") + (texto[m.end() + fim.start():] if fim else "")
    t = tipo.lower()
    if t.startswith("medida"):
        antigo = next((x["valor"] for x in saude_dados()["medidas"] if x["nome"].lower() == nome.lower()), "")
        texto = secao_add(texto, "Medidas", f"- {nome}: {v} ({dia})", trocar=nome)
        if antigo:
            texto = secao_add(texto, "Histórico", f"- {nome}: {antigo}")
    elif t.startswith("exame"):
        texto = secao_add(texto, "Exames", f"- {dia} · {nome}: {v}" + (f" (ref. {referencia})" if referencia else ""))
    else:
        texto = secao_add(texto, "Sono", f"- {dia} · {nome}{': ' + v if v else ''}")
    arq.write_text(texto, encoding="utf-8")
    return f"Anotado em Saúde.md: {nome} {v} ({dia})."


def _sem_acento(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _secao(texto: str, titulo: str) -> list[str]:
    """Itens de uma seção "## Título" de uma nota (linhas com "- "), sem os [[links]] do Obsidian."""
    m = re.search(rf"^##\s*{titulo}[^\n]*\n(.*?)(?=^## |\Z)", texto, re.M | re.S | re.I)
    return [re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", l.strip()[2:]).replace("**", "")
            for l in (m.group(1).splitlines() if m else []) if l.strip().startswith("- ") and l.strip() != "-"]


TOOLS = {"health_record": registrar_saude, "workout_log": registrar_treino}
SCHEMAS = [
    fn("health_record", "Anota um dado de saúde dele na nota Saúde.md do cofre. tipo:"
       " 'medida' (peso, altura, % de gordura: troca o valor atual), 'exame' (resultado de exame de sangue etc., um"
       " por item, com a referência do laudo se houver) ou 'sono' (como dormiu). Use quando ele contar esses dados.", {
        "tipo": {"type": "string", "enum": ["medida", "exame", "sono"]},
        "nome": {"type": "string", "description": "Ex.: Peso, Altura, Massa muscular, Gordura (%), Testosterona total, Glicose, Sono"},
        "valor": {"type": "string"}, "unidade": {"type": "string", "description": "Ex.: kg, m, ng/dL, mg/dL, h"},
        "referencia": {"type": "string", "description": "Faixa de referência do laudo, se houver (ex.: 249–836)"},
        "data": {"type": "string", "description": "dd/mm/aaaa; vazio = hoje"},
    }, ["tipo", "nome", "valor"]),
    fn("workout_log", "Registra um treino dele na nota Treinos.md do cofre. Use quando ele contar que treinou ou pedir"
       " para registrar o treino (ex.: 'registra treino de peito hoje, supino 4x10 com 70 kg'; 'treinei costas ontem')."
       " Não use para o que está planejado na Rotina.md.", {
        "grupos": {"type": "string", "description": "Grupos treinados, em texto: peito, costas, ombro, bíceps, tríceps, antebraço, abdômen, quadríceps, posterior de coxa, glúteo, panturrilha, lombar, trapézio (ex.: 'peito e tríceps')"},
        "exercicios": {"type": "string", "description": "Exercícios separados por ';', cada um 'nome séries x repetições carga kg' (ex.: 'Supino reto 4x10 70 kg; Crucifixo 3x12 14 kg; Barra fixa 4x8'). Vazio se ele não disse."},
        "data": {"type": "string", "description": "Quando treinou: vazio ou 'hoje', 'ontem', dia da semana ('segunda') ou dd/mm/aaaa"},
    }, ["grupos"]),
]
