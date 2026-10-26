"""Dados da tela holográfica (tela 3D do Orbit, orbit/sexta): treino do dia e trajeto com trânsito.

Agenda e música a tela já pega das rotas que a ilha usa (/orbit/agenda e /orbit/media). Aqui fica só o que faltava:
- treino: a linha "Treino: ..." do dia na Rotina.md do cofre, traduzida em grupos musculares do modelo de anatomia,
  mais a recuperação de cada grupo (dias desde o último treino) e os últimos 7 dias, lidos do Treinos.md;
- força: a carga de cada exercício por dia e a tendência ("supino subiu de 60 para 70 kg em 3 semanas"), do mesmo Treinos.md;
- trajeto: a rota real da TomTom (pontos e trechos lentos) em metros locais, no formato do tabuleiro do protótipo.
E a dica de cena: quando a Friday usa uma ferramenta (agenda, trânsito, música), a tela troca para a cena dela.
"""
import json
import logging
import math
import re
import threading
import time
from datetime import date, datetime, timedelta

from urllib.parse import quote

import httpx

from . import config
from .tools_common import TZ, fn

log = logging.getLogger("friday.sexta")

# ---------- Treino ----------

# palavra na Rotina.md -> passo da cena (nome na tela, grupos do anatomia.glb sem o "Musculo_", lado: 0 frente, 1 costas, .5 perfil)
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
DESCANSO = re.compile(r"descanso|folga|off\b|sem treino", re.I)


def _passos_de(texto: str) -> list[dict]:
    """Passos da cena (nome na tela, grupos do modelo, lado) que as palavras de um texto acendem."""
    passos, vistos = [], set()
    for pad, nome, grupos, lado in PASSOS:
        if re.search(pad, texto, re.I) and nome not in vistos:
            vistos.add(nome)
            passos.append({"nome": nome, "grupos": grupos, "lado": lado})
    return passos


def treino(dia: int | None = None, hoje: date | None = None) -> dict:
    """{dia, texto, passos:[{nome, grupos, lado}], descanso, recuperacao:{grupo: dias}, historico:[...]}.
    texto vazio: ele ainda não escreveu o treino desse dia. hoje: só para testar com outra data."""
    from . import today
    hoje = hoje or datetime.now(TZ).date()
    dia = hoje.weekday() if dia is None else dia
    try:
        linhas = today._rotina(dia).splitlines()
    except Exception:
        log.debug("Rotina.md indisponível", exc_info=True)
        linhas = []
    texto = ""
    for l in linhas:  # "- Treino: peito e tríceps" (o primeiro que aparecer: o do dia vem depois do "Todo dia")
        m = re.match(r"^\s*[-*]?\s*treino\s*(?:de hoje)?\s*[:\-–]\s*(.+)$", l, re.I)
        if m:
            texto = m.group(1).strip()
    passos = _passos_de(texto)
    registro = treinos_registro()
    feito = next((r for r in registro if r["data"] == hoje), None)   # o que ele contou que treinou hoje também acende
    if feito:
        vistos = {p["nome"] for p in passos}
        passos += [p for p in feito["passos"] if p["nome"] not in vistos]
        texto = texto or feito["texto"]
    return {"dia": today.DIAS[dia], "texto": texto, "passos": passos, "hoje": hoje.isoformat(),
            "descanso": bool(texto and DESCANSO.search(texto) and not passos),
            "recuperacao": recuperacao(registro, hoje), "historico": historico(registro, hoje)}


# ---------- Registro de treinos (Treinos.md no cofre: um dia por linha; quem escreve é a assistente) ----------

def _nota_treinos():
    from . import vault
    return vault.VAULT / "Treinos.md"


TREINOS_MODELO = """# Treinos

> A assistente anota aqui cada treino que você conta: grupos, exercícios, séries e cargas. Ela também lê isto:
> as cores de recuperação do avatar da tela 3D e a progressão de carga do perfil saem daqui.
> Uma linha por dia: `- dd/mm/aaaa · Grupos · Exercício séries x repetições carga kg; ...`

"""
# "Supino reto 4x10 70 kg", "Agachamento 3x8-10 com 80 kg", "Barra fixa 4x8"
RX_EXERCICIO = re.compile(r"^(?P<nome>.+?)\s+(?P<series>\d+)\s*[x×]\s*(?P<reps>\d+(?:\s*[-–a]\s*\d+)?)"
                          r"(?:\s*(?:com|de|a|@|·)?\s*(?P<carga>\d+(?:[.,]\d+)?)\s*(?P<un>kg|quilos?|lbs?)?)?\s*\.?$", re.I)
OMBRO = {"OMBRO FRONTAL", "OMBRO LATERAL", "OMBRO POSTERIOR"}
GRUPOS_MODELO = sorted({g for _, _, gs, _ in PASSOS for g in gs})   # Musculo_* do anatomia.glb (sem o prefixo)
SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
SEMANA_CURTA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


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


def recuperacao(registro: list[dict] | None = None, hoje: date | None = None) -> dict:
    """{grupo do modelo: dias desde o último treino}, só dos grupos que já apareceram no registro (os outros estão prontos).
    Na tela: 0–2 dias vermelho (machucado), 3–4 amarelo (recuperando), 5+ verde (pronto)."""
    hoje = hoje or datetime.now(TZ).date()
    out = {}
    for r in (treinos_registro() if registro is None else registro):   # em ordem: o último treino de cada grupo fica
        if r["data"] <= hoje:
            for g in r["grupos"]:
                out[g] = (hoje - r["data"]).days
    return out


def historico(registro: list[dict] | None = None, hoje: date | None = None, dias: int = 7) -> list[dict]:
    """Os treinos dos últimos `dias` dias, do mais novo ao mais antigo, prontos para a tela."""
    hoje = hoje or datetime.now(TZ).date()
    out = []
    for r in reversed(treinos_registro() if registro is None else registro):
        if 0 <= (hoje - r["data"]).days < dias:
            out.append({"data": r["data"].strftime("%d/%m"), "iso": r["data"].isoformat(), "dia": SEMANA_CURTA[r["data"].weekday()],
                        "ha": (hoje - r["data"]).days, "texto": r["texto"], "nomes": r["nomes"], "grupos": r["grupos"],
                        "passos": r["passos"], "exercicios": [_texto_exercicio(e) for e in r["exercicios"]]})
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


def forca(registro: list[dict] | None = None, hoje: date | None = None) -> list[dict]:
    """Progressão de carga por exercício, para as fichas "Força" do perfil:
    [{nome, pontos:[[dd/mm, kg]], de, para, tendencia: sobe|cai|estavel|unico, frase}], o exercício mais recente primeiro."""
    hoje = hoje or datetime.now(TZ).date()
    por: dict = {}
    for r in (treinos_registro() if registro is None else registro):
        if r["data"] > hoje:
            continue
        for e in r["exercicios"]:
            if e["carga"] is None:
                continue
            k = _sem_acento(e["nome"]).lower()
            v = por.setdefault(k, {"nome": e["nome"], "dias": {}})
            v["nome"] = e["nome"]
            v["dias"][r["data"]] = max(v["dias"].get(r["data"], 0), e["carga"])   # mais de uma vez no dia: a maior carga
    out = []
    for v in por.values():
        serie = sorted(v["dias"].items())
        (d0, de), (d1, para) = serie[0], serie[-1]
        dias, nome = (d1 - d0).days, v["nome"]
        periodo = f"em {dias} dias" if dias < 7 else ("em 1 semana" if dias < 11 else f"em {round(dias / 7)} semanas")
        if len(serie) < 2:
            tend, frase = "unico", f"{nome}: {_kg(para)} kg no primeiro registro"
        elif para > de:
            tend, frase = "sobe", f"{nome} subiu de {_kg(de)} para {_kg(para)} kg {periodo}"
        elif para < de:
            tend, frase = "cai", f"{nome} caiu de {_kg(de)} para {_kg(para)} kg {periodo}"
        else:
            tend, frase = "estavel", f"{nome} se manteve em {_kg(para)} kg {periodo}"
        out.append({"nome": nome, "pontos": [[d.strftime("%d/%m"), c] for d, c in serie], "de": de, "para": para,
                    "ultimo": d1.strftime("%d/%m/%Y"), "ha": (hoje - d1).days, "tendencia": tend, "frase": frase})
    out.sort(key=lambda x: x["ha"])
    return out


# ---------- Saúde (Saúde.md no cofre: medidas, exames e sono; quem escreve é a assistente) ----------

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


# ---------- Vias principais (menu "Vias" do mapa) ----------
# Nome para mostrar -> pedaços do nome na Overture (as marginais têm nome oficial por trecho)
VIAS_PRINCIPAIS = [
    ("Avenida Paulista", ["avenida paulista"]),
    ("Marginal Tietê", ["marginal tiete", "presidente castelo branco", "embaixador macedo soares", "otaviano alves de lima", "morvan dias de figueiredo", "simao faiguenboim", "condessa elisabeth de robiano"]),
    ("Marginal Pinheiros", ["marginal pinheiros", "nacoes unidas", "magalhaes de castro"]),
    ("Rodovia Ayrton Senna", ["ayrton senna"]),
    ("Avenida 23 de Maio", ["23 de maio", "vinte e tres de maio"]),
    ("Radial Leste", ["radial leste", "alcantara machado"]),
    ("Avenida Faria Lima", ["faria lima"]),
    ("Avenida Rebouças", ["reboucas"]),
    ("Avenida da Consolação", ["avenida da consolacao", "rua da consolacao"]),
    ("Avenida dos Bandeirantes", ["avenida dos bandeirantes"]),
    ("Avenida Washington Luís", ["washington luis"]),
    ("Avenida Santo Amaro", ["avenida santo amaro"]),
    ("Avenida Francisco Morato", ["francisco morato"]),
    ("Avenida Nove de Julho", ["nove de julho", "9 de julho"]),
    ("Avenida Brigadeiro Luís Antônio", ["brigadeiro luis antonio"]),
    ("Avenida Ibirapuera", ["avenida ibirapuera"]),
    ("Avenida Sumaré", ["avenida sumare"]),
    ("Avenida Cruzeiro do Sul", ["cruzeiro do sul"]),
    ("Avenida Tiradentes", ["avenida tiradentes"]),
    ("Avenida do Estado", ["avenida do estado"]),
    ("Avenida Aricanduva", ["aricanduva"]),
    ("Avenida Jacu-Pêssego", ["jacu-pessego", "jacu pessego"]),
    ("Avenida Salim Farah Maluf", ["salim farah maluf"]),
    ("Avenida Interlagos", ["avenida interlagos"]),
    ("Avenida Juscelino Kubitschek", ["juscelino kubitschek"]),
    ("Avenida Berrini", ["berrini"]),
    ("Avenida Morumbi", ["avenida morumbi"]),
    ("Avenida Angélica", ["avenida angelica"]),
    ("Avenida Rubem Berta", ["rubem berta"]),
    ("Avenida Inajar de Souza", ["inajar de souza"]),
    ("Avenida Sapopemba", ["sapopemba"]),
    ("Rodovia Anhanguera", ["anhanguera"]),
    ("Rodovia dos Bandeirantes", ["rodovia dos bandeirantes"]),
    ("Rodovia Castelo Branco", ["rodovia castelo branco", "castello branco"]),
    ("Rodovia Presidente Dutra", ["presidente dutra"]),
    ("Rodovia dos Imigrantes", ["imigrantes"]),
    ("Rodovia Anchieta", ["anchieta"]),
    ("Rodovia Raposo Tavares", ["raposo tavares"]),
    ("Rodovia Régis Bittencourt", ["regis bittencourt"]),
    ("Rodovia Fernão Dias", ["fernao dias"]),
]
_vias_xy: dict = {}


def _sem_acento(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _via_tracos(nome: str) -> list:
    """Traços (metros da Sé) de uma via principal: todos os segmentos da Overture cujo nome bate com os pedaços."""
    from . import mapa
    if nome in _vias_xy:
        return _vias_xy[nome]
    base = mapa.vias() or {}
    pedacos = next((p for n, p in VIAS_PRINCIPAIS if n == nome), [_sem_acento(nome)])
    tracos = []
    for nm, segs in base.items():
        k = _sem_acento(nm)
        if any(p in k for p in pedacos):
            for nivel, linha in segs:
                tracos.append([nivel, [_xy(la, lo) for lo, la in linha]])
    _vias_xy[nome] = tracos
    return tracos


def vias_principais() -> dict:
    """Lista para o menu "Vias": nome, km e centro de cada via principal que existe na base; se a base ainda não
    foi baixada, pede o download em segundo plano e avisa a tela quando chegar."""
    from . import mapa, orbit
    if mapa.vias() is None:
        mapa.baixar_vias(lambda: orbit.publish("sexta", cena="transito", mapa=True, vias=True))
        return {"mapa": "baixando" if mapa.disponivel() else "indisponivel", "vias": []}
    out = []
    for nome, _ in VIAS_PRINCIPAIS:
        tr = _via_tracos(nome)
        if not tr:
            continue
        pts = [p for _, l in tr for p in l]
        km = sum(math.hypot(l[i][0] - l[i - 1][0], l[i][1] - l[i - 1][1]) for _, l in tr for i in range(1, len(l))) / 1000
        if km < 1:   # só um toco dentro da cidade (a Anhanguera começa quase na divisa)
            continue
        xs, zs = [p[0] for p in pts], [p[1] for p in pts]
        out.append({"nome": nome, "km": round(km, 1), "caixa": [min(xs), min(zs), max(xs), max(zs)]})
    return {"mapa": "pronto", "vias": out}


def via(nome: str) -> dict:
    """Os traços de uma via principal (metros da Sé), para acender no mapa."""
    tr = _via_tracos(nome)
    return {"nome": nome, "tracos": tr} if tr else {"erro": "via desconhecida"}


# ---------- Lugares no mapa da cidade: você (celular), casa, trabalho e o que ela marcar ----------

_marcas: list = []  # as marcas dela no mapa: {"nome", "x", "z", "quando"}; ficam em memoria/marcas.json


def _arq_marcas():
    from .paths import MEMORIA
    return MEMORIA / "marcas.json"


def _ler_marcas() -> list:
    if not _marcas:
        try:
            _marcas[:] = json.loads(_arq_marcas().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return _marcas


def _salvar_marcas() -> None:
    try:
        _arq_marcas().write_text(json.dumps(_marcas, ensure_ascii=False), encoding="utf-8")
    except OSError:
        log.warning("não consegui salvar as marcas do mapa")


def remover_marca(nome: str) -> str:
    """Tira uma marca do mapa e do histórico (pela pílula da tela ou pedindo a ela)."""
    antes = len(_ler_marcas())
    alvo = _sem_acento(nome)
    bate = lambda m: alvo and (alvo in _sem_acento(m["nome"]) or _sem_acento(m["nome"]) in alvo)
    tiradas = [m["nome"] for m in _marcas if bate(m)]
    _marcas[:] = [m for m in _marcas if not bate(m)]
    if len(_marcas) == antes:
        return f"Não tinha '{nome}' marcado no mapa. Marcas atuais: " + (", ".join(m["nome"] for m in _marcas) or "nenhuma") + "."
    _salvar_marcas()
    from . import orbit
    for n in tiradas:
        orbit.publish("sexta", cena="transito", marca_removida=n)
    return "Tirei do mapa: " + ", ".join(tiradas) + "."


def _xy(la: float, lo: float) -> list:
    return [round((lo - SE[1]) * 111320 * math.cos(math.radians(SE[0]))), round(-(la - SE[0]) * 110540)]


def _lugar_xy(nome: str) -> list | None:
    try:
        if nome not in _lugares:
            _lugares[nome] = tuple(map(float, _ponto(nome).split(",")))
        return _xy(*_lugares[nome])
    except Exception:
        return None


def lugares() -> dict:
    """Pontos fixos do mapa (metros da Sé): casa e trabalho (endereços salvos), onde ele está (OwnTracks/Atalho,
    se chegou nas últimas 12 h) e as marcas que ela fez."""
    d = local_atual(max_horas=12)
    voce = None
    if d:
        x, z = _xy(d["lat"], d["lon"])
        voce = {"x": x, "z": z, "quando": d.get("quando"), "precisao": d.get("precisao")}
    return {"casa": _lugar_xy("casa"), "trabalho": _lugar_xy("trabalho"), "voce": voce, "marcas": _ler_marcas()}


def marcar_no_mapa(lugar: str) -> str:
    """Põe um pin no mapa 3D da cidade e leva a câmera até lá (de perto, os prédios de verdade sobem)."""
    try:
        la, lo = map(float, _ponto(lugar, perto=f"{SE[0]},{SE[1]}").split(","))
    except Exception:
        return f"Não achei '{lugar}' no mapa."
    x, z = _xy(la, lo)
    if math.hypot(x, z) > 60000:
        return f"Achei '{lugar}', mas fica fora de São Paulo; o mapa 3D da tela é só da cidade."
    m = {"nome": lugar.strip(), "x": x, "z": z, "quando": time.time()}
    _marcas[:] = [k for k in _ler_marcas() if k["nome"].lower() != m["nome"].lower()][-11:] + [m]
    _salvar_marcas()
    from . import orbit
    orbit.publish("sexta", cena="transito", marca=m)
    return f"Marquei {lugar} no mapa da tela 3D (pin e câmera lá)."


def ver_no_mapa(acao: str, alvo: str = "") -> str:
    """Comanda a câmera do mapa 3D da cidade: visão geral, uma zona, um lugar (sem pin), aproximar ou afastar."""
    from . import orbit
    acao = acao.strip().lower()
    if acao == "geral":
        orbit.publish("sexta", cena="transito", camera={"acao": "geral"})
        return "Mapa da cidade inteira na tela."
    if acao == "zona":
        z = _sem_acento(alvo)
        nome = next((k for k in ("centro", "norte", "sul", "leste", "oeste") if k in z), "")
        if not nome:
            return "Qual zona: centro, norte, sul, leste ou oeste?"
        orbit.publish("sexta", cena="transito", camera={"acao": "zona", "zona": nome})
        return f"Mostrando a zona {nome}."
    if acao in ("aproximar", "afastar"):
        orbit.publish("sexta", cena="transito", camera={"acao": acao})
        return "Aproximando." if acao == "aproximar" else "Afastando."
    if acao == "lugar":
        try:
            la, lo = map(float, _ponto(alvo, perto=f"{SE[0]},{SE[1]}").split(","))
        except Exception:
            return f"Não achei '{alvo}' no mapa."
        x, z = _xy(la, lo)
        orbit.publish("sexta", cena="transito", camera={"acao": "lugar", "x": x, "z": z, "nome": alvo.strip()})
        return f"Câmera em {alvo}."
    return "Ação desconhecida: use geral, zona, lugar, aproximar ou afastar."


TOOLS = {"health_record": registrar_saude, "workout_log": registrar_treino, "map_mark": marcar_no_mapa, "map_unmark": remover_marca, "map_view": ver_no_mapa}
SCHEMAS = [
    fn("health_record", "Anota um dado de saúde dele na nota Saúde.md do cofre (aparece no perfil da tela 3D). tipo:"
       " 'medida' (peso, altura, % de gordura: troca o valor atual), 'exame' (resultado de exame de sangue etc., um"
       " por item, com a referência do laudo se houver) ou 'sono' (como dormiu). Use quando ele contar esses dados.", {
        "tipo": {"type": "string", "enum": ["medida", "exame", "sono"]},
        "nome": {"type": "string", "description": "Ex.: Peso, Altura, Massa muscular, Gordura (%), Gordura visceral, Água corporal, Massa óssea, Metabolismo basal, Idade metabólica (bioimpedância), Testosterona total, Glicose, Noite de sono"},
        "valor": {"type": "string"}, "unidade": {"type": "string", "description": "Ex.: kg, m, ng/dL, mg/dL, h"},
        "referencia": {"type": "string", "description": "Faixa de referência do laudo, se houver (ex.: 249–836)"},
        "data": {"type": "string", "description": "dd/mm/aaaa; vazio = hoje"},
    }, ["tipo", "nome", "valor"]),
    fn("workout_log", "Registra um treino dele na nota Treinos.md do cofre (o avatar da tela 3D pinta cada músculo pela"
       " recuperação: vermelho 0–2 dias, amarelo 3–4, verde 5+; e o perfil mostra a progressão de carga). Use quando ele"
       " contar que treinou ou pedir para registrar o treino (ex.: 'registra treino de peito hoje, supino 4x10 com 70 kg';"
       " 'treinei costas ontem'). Não use para o que está planejado na Rotina.md.", {
        "grupos": {"type": "string", "description": "Grupos treinados, em texto: peito, costas, ombro, bíceps, tríceps, antebraço, abdômen, quadríceps, posterior de coxa, glúteo, panturrilha, lombar, trapézio (ex.: 'peito e tríceps')"},
        "exercicios": {"type": "string", "description": "Exercícios separados por ';', cada um 'nome séries x repetições carga kg' (ex.: 'Supino reto 4x10 70 kg; Crucifixo 3x12 14 kg; Barra fixa 4x8'). Vazio se ele não disse."},
        "data": {"type": "string", "description": "Quando treinou: vazio ou 'hoje', 'ontem', dia da semana ('segunda') ou dd/mm/aaaa"},
    }, ["grupos"]),
    fn("map_mark", "Marca um lugar no mapa 3D da cidade na tela 3D: põe um pin, leva a câmera até lá e os prédios"
       " de verdade sobem. Use quando ele pedir para marcar, mostrar ou achar um lugar de São Paulo no mapa (ex.:"
       " 'marca a Avenida Paulista', 'mostra o Ibirapuera no mapa').", {
        "lugar": {"type": "string", "description": "Endereço ou nome do lugar (ex.: Avenida Paulista, Parque Ibirapuera, casa)"},
    }, ["lugar"]),
    fn("map_unmark", "Tira do mapa 3D da cidade uma marca que ela fez antes (ex.: 'tira a Paulista do mapa').", {
        "nome": {"type": "string", "description": "O nome do lugar como foi marcado"},
    }, ["nome"]),
    fn("map_view", "Comanda a câmera do mapa 3D da cidade na tela 3D: 'geral' volta à visão da cidade inteira; 'zona'"
       " vai para centro/norte/sul/leste/oeste; 'lugar' leva a câmera a um endereço ou lugar sem marcar pin;"
       " 'aproximar' e 'afastar' dão zoom. Use quando ele pedir para afastar, aproximar, ver o mapa todo ou ir a um lugar.", {
        "acao": {"type": "string", "enum": ["geral", "zona", "lugar", "aproximar", "afastar"]},
        "alvo": {"type": "string", "description": "A zona (para 'zona') ou o lugar (para 'lugar')"},
    }, ["acao"]),
]


# ---------- Painel "sobre mim" ----------

def _secao(texto: str, titulo: str) -> list[str]:
    """Itens de uma seção "## Título" de uma nota (linhas com "- "), sem os [[links]] do Obsidian."""
    m = re.search(rf"^##\s*{titulo}[^\n]*\n(.*?)(?=^## |\Z)", texto, re.M | re.S | re.I)
    return [re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", l.strip()[2:]).replace("**", "")
            for l in (m.group(1).splitlines() if m else []) if l.strip().startswith("- ") and l.strip() != "-"]


def eu() -> dict:
    """Tudo sobre quem usa, para o painel da tela 3D (só leitura: quem muda é a assistente, conversando).
    Rotina do dia, lembretes, treino (com recuperação e histórico), força (carga por exercício), gastos do mês, metas, saúde e sono, projetos e o que ela observou dele."""
    from . import assistente, memory, money, proactive, today, vault
    agora = datetime.now(TZ)
    try:
        nota = vault.EU.read_text(encoding="utf-8")
    except OSError:
        nota = ""
    linhas_rotina = [l.lstrip("- ").strip() for l in today._rotina(agora.weekday()).splitlines() if l.strip()]
    def perto(r):   # lembrete de aniversário anotado meses antes não fica na tela o ano inteiro: só na semana dele
        try:
            dias = (datetime.fromisoformat(r["when"]) - agora).total_seconds() / 86400
        except (KeyError, ValueError):
            return False
        return -1 <= dias <= 7
    lembretes = sorted([r for r in proactive._load(proactive.REMINDERS, []) if not r.get("done") and perto(r)], key=lambda r: r["when"])[:6]
    mes = agora.strftime("%Y-%m")
    gastos, por_cat = money._read(mes), {}
    for r in gastos:
        por_cat[r["categoria"]] = por_cat.get(r["categoria"], 0) + float(r["valor"].replace(",", "."))
    projetos = []
    for f in sorted((vault.VAULT / "Projetos").glob("*.md")):
        texto = f.read_text(encoding="utf-8", errors="ignore")
        resumo = next((l.strip() for l in texto.splitlines() if l.strip() and not l.startswith(("#", ">", "---"))), "")
        projetos.append({"nome": f.stem, "resumo": re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", resumo).replace("**", "").lstrip("- ")[:160]})
    # o que ela observou: a seção "Aprendido por <nome>" do Eu.md e os fatos e preferências mais recentes da memória
    aprendido = _secao(nota, f"Aprendido por {assistente.NOME}") or _secao(nota, "Aprendido")
    recentes = [re.sub(r"^- \S+ \S+ \[(fato|preferencia|pessoa|decisao)\] ", "", l) for l in memory.recent_log(40).splitlines()
                if re.match(r"^- \S+ \S+ \[(fato|preferencia|pessoa|decisao)\]", l)][-6:]
    return {
        "nome": assistente.USUARIO or "Você", "assistente": assistente.NOME, "dia": today.DIAS[agora.weekday()],
        "quem": _secao(nota, "Quem sou")[:6], "rotina": linhas_rotina[:8],
        "lembretes": [{"texto": r["text"], "quando": r["when"]} for r in lembretes],
        "treino": treino(),
        "gastos": {"mes": mes, "total": round(sum(por_cat.values()), 2), "qtd": len(gastos),
                   "categorias": sorted(([c, round(v, 2)] for c, v in por_cat.items()), key=lambda x: -x[1])[:5]},
        "metas": _secao(nota, "Metas"), "saude": saude_dados(), "forca": forca(),
        "projetos": projetos, "observacoes": aprendido[-6:] + [r for r in recentes if r not in aprendido],
    }


# ---------- Trânsito da cidade ----------

_transito: dict = {}
TIPOS = {1: "acidente", 2: "neblina", 3: "perigo", 4: "chuva", 5: "gelo", 6: "lentidão", 7: "faixa fechada", 8: "via interditada",
         9: "obras", 10: "vento", 11: "alagamento", 14: "veículo quebrado"}


_bases: dict = {}  # leve -> vias/água/bairros já em metros (converter 45 mil vias a cada pedido levava segundos)


def _base_cidade(leve: bool) -> dict | None:
    from . import mapa
    if leve in _bases:
        return _bases[leve]
    base = mapa.cidade()
    if not base:
        return None
    lat0, lon0 = SE
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    xy = lambda lo, la: [round((lo - lon0) * kx), round(-(la - lat0) * ky)]
    def enxugar(l, n):   # vias pequenas com menos pontos (na escala da cidade não se vê a diferença)
        return l if n >= 3 or len(l) <= 3 else l[:-1:2] + [l[-1]]
    _bases[leve] = {"vias": [[n, [xy(lo, la) for lo, la in enxugar(l, n)]] for n, l in base["vias"] if not leve or n >= 2],
                    "agua": [[xy(lo, la) for lo, la in l] for l in base["agua"]],
                    "bairros": [[nm, *xy(lo, la)] for nm, lo, la in base["bairros"]]}
    return _bases[leve]


def transito(leve: bool = False) -> dict:
    """Mapa do trânsito de SP agora: ocorrências da TomTom (lentidão, acidentes, interdições, obras, alagamentos) por
    cima das vias principais da cidade (Overture, baixadas uma vez). Metros locais com a Praça da Sé em 0,0."""
    from . import mapa, orbit
    lat0, lon0 = -23.5505, -46.6333
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    xy = lambda lo, la: [round((lo - lon0) * kx), round(-(la - lat0) * ky)]
    hit = _transito.get("x")
    if not hit or time.time() - hit[0] > 120:
        la0, lo0, la1, lo1 = mapa.CIDADE
        try:
            r = httpx.get("https://api.tomtom.com/traffic/services/5/incidentDetails", timeout=20, params={
                "key": config.TOMTOM_API_KEY, "bbox": f"{lo0},{la0},{lo1},{la1}", "language": "pt-PT", "timeValidityFilter": "present",
                "fields": "{incidents{geometry{type,coordinates},properties{iconCategory,magnitudeOfDelay,events{description},from,to,length,delay}}}"})
            r.raise_for_status()
            hit = _transito["x"] = (time.time(), r.json().get("incidents", []), datetime.now(TZ).strftime("%H:%M"))
        except Exception as e:
            log.warning("Ocorrências da TomTom falharam: %s", e)
            if not hit:
                return {"erro": "não consegui ler o trânsito da cidade agora"}
    ocorrencias = []
    for inc in hit[1]:
        p, g = inc["properties"], inc["geometry"]
        linha = [g["coordinates"]] if g["type"] == "Point" else g["coordinates"]
        ocorrencias.append({"tipo": TIPOS.get(p.get("iconCategory"), "aviso"), "icone": p.get("iconCategory", 0), "gravidade": p.get("magnitudeOfDelay", 0),
                            "de": p.get("from") or "", "para": p.get("to") or "", "atraso_min": round((p.get("delay") or 0) / 60),
                            "km": round((p.get("length") or 0) / 1000, 1), "descricao": "; ".join(e["description"] for e in p.get("events") or []),
                            "linha": [xy(lo, la) for lo, la in linha]})
    ocorrencias.sort(key=lambda o: (-o["atraso_min"], -o["gravidade"]))
    base = _base_cidade(leve)
    out = {"medido": hit[2], "ocorrencias": ocorrencias[:150 if leve else 400],
           "resumo": {t: sum(1 for o in ocorrencias if o["tipo"] == t) for t in {o["tipo"] for o in ocorrencias}}}
    if base:
        out.update(base)
        out["mapa"] = "pronto"
    else:
        out["mapa"] = "baixando" if mapa.baixar_cidade(lambda: orbit.publish("sexta", cena="transito", mapa=True)) or mapa.disponivel() else "indisponivel"
    return out


SE = (-23.5505, -46.6333)  # origem dos mapas da cidade (Praça da Sé): metros locais, z para o sul


def _de_metros(x: float, z: float) -> tuple[float, float]:
    la0, lo0 = SE
    return la0 - z / 110540, lo0 + x / (111320 * math.cos(math.radians(la0)))


_lads: dict = {}  # (a, b) -> ladrilho pronto em metros (depois de baixado, ele não muda)
_pedidos: set = set()
_trava_pedidos = threading.Lock()
_soltar_em = None


def _baixar_juntos(k: tuple) -> None:
    """Junta os ladrilhos pedidos em ~1,5 s num download só (um por um, cada consulta à Overture leva quase o mesmo tempo)."""
    global _soltar_em
    from . import mapa, orbit
    def soltar():
        global _soltar_em
        with _trava_pedidos:
            ks, _soltar_em = sorted(_pedidos), None
            _pedidos.clear()
        mapa.baixar(ks, lambda: orbit.publish("sexta", cena="transito", mapa=True, predios=True))
    with _trava_pedidos:
        _pedidos.add(k)
        if _soltar_em is None:
            _soltar_em = threading.Timer(1.5, soltar)
            _soltar_em.daemon = True
            _soltar_em.start()


def ladrilho(a: int, b: int, leve: bool = False) -> dict:
    """Um ladrilho do cache do mapa (~2 km) em metros da Sé, para o detalhe de perto do trânsito: prédios
    ([altura, x0, z0, x1, z1, ...]) e ruas ([nível, x0, z0, ...]). A tela pede só os que estão na vista; os que
    faltam baixam em segundo plano e a tela é avisada quando chegam."""
    from . import mapa
    k = (a, b)
    r = _lads.get(k)
    if r is None:
        if mapa.faltando([k]):
            if not mapa.disponivel():
                return {"k": [a, b], "mapa": "indisponivel"}
            _baixar_juntos(k)
            return {"k": [a, b], "mapa": "baixando"}
        d = json.loads(mapa._arq(k).read_text(encoding="utf-8"))
        kx, ky = 111320 * math.cos(math.radians(SE[0])), 110540
        plano = lambda pts: [c for lo, la in pts for c in (round((lo - SE[1]) * kx), round(-(la - SE[0]) * ky))]
        r = {"k": [a, b], "mapa": "pronto", "predios": [[p["h"], *plano(p["p"])] for p in d["predios"]],
             "ruas": [[n, *plano(l)] for n, l in d["ruas"]]}
        if len(_lads) >= 48:
            _lads.pop(next(iter(_lads)))
        _lads[k] = r
    if leve and len(r["predios"]) > 5000:   # celular: os 5 mil mais altos
        r = {**r, "predios": sorted(r["predios"], key=lambda p: -p[0])[:5000]}
    return r


# Zonas de SP (aproximadas, lat0, lon0, lat1, lon1): o 3D por região é uma maquete de quadras com a altura média
ZONAS = {"centro": (-23.580, -46.680, -23.520, -46.600), "norte": (-23.525, -46.760, -23.390, -46.560),
         "sul": (-23.790, -46.780, -23.580, -46.620), "leste": (-23.630, -46.600, -23.480, -46.370),
         "oeste": (-23.640, -46.820, -23.520, -46.680)}
_zonas: dict = {}  # nome -> (ladrilhos prontos, resposta)


def zona(nome: str, leve: bool = False) -> dict:
    """Maquete de uma zona: quadras de 200 m com a altura média e a ocupação dos prédios (do cache de ladrilhos).
    Os ladrilhos que faltam baixam em segundo plano (uma consulta só), e a tela é avisada ao terminar."""
    from . import mapa, orbit
    if nome not in ZONAS:
        return {"erro": "zona desconhecida"}
    la0, lo0, la1, lo1 = ZONAS[nome]
    ks = [(a, b) for a in range(math.floor(la0 / mapa.T), math.floor(la1 / mapa.T) + 1) for b in range(math.floor(lo0 / mapa.T), math.floor(lo1 / mapa.T) + 1)]
    falta = mapa.faltando(ks)
    if falta and mapa.disponivel():
        mapa.baixar(ks, lambda: orbit.publish("sexta", cena="transito", mapa=True, zona=nome), bloco=16)
    prontos = [k for k in ks if k not in falta]
    kx, ky = 111320 * math.cos(math.radians(SE[0])), 110540
    cx, cz = ((lo0 + lo1) / 2 - SE[1]) * kx, -((la0 + la1) / 2 - SE[0]) * ky
    hit = _zonas.get(nome)
    if not hit or hit[0] != len(prontos):
        import json
        C = 200
        celulas: dict = {}   # (i, j) -> [área ocupada, soma altura×área, maior altura]
        for k in prontos:
            try:
                d = json.loads(mapa._arq(k).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for b in d["predios"]:
                p = [((lo - SE[1]) * kx, -(la - SE[0]) * ky) for lo, la in b["p"]]
                area = abs(sum(p[i][0] * p[i - 1][1] - p[i - 1][0] * p[i][1] for i in range(len(p)))) / 2
                h = b["h"] or 7
                c = celulas.setdefault((int(p[0][0] // C), int(p[0][1] // C)), [0.0, 0.0, 0.0])
                c[0] += area; c[1] += h * area; c[2] = max(c[2], h)
        quadras = [[i * C + C / 2, j * C + C / 2, round(s / a, 1), round(min(1, a / (C * C)), 2), round(m)] for (i, j), (a, s, m) in celulas.items() if a > 300]
        hit = _zonas[nome] = (len(prontos), quadras)
    return {"zona": nome, "centro": [round(cx), round(cz)], "largura": round(max((lo1 - lo0) * kx, (la1 - la0) * ky)), "quadra": 200,
            "quadras": hit[1] if not leve else [q for q in hit[1] if q[3] > .15], "pedacos": [len(prontos), len(ks)],
            "mapa": "baixando" if falta and mapa.disponivel() else "pronto" if not falta else "indisponivel"}


def massa_cidade(leve: bool = False) -> dict:
    """Maquete da cidade inteira (quarteirões de 100 m com a altura média), para o 3D de longe do mapa do trânsito.
    Se ainda não existe, começa a montar em segundo plano (uma vez; dezenas de minutos) e avisa a tela."""
    from . import mapa, orbit
    m = mapa.massa()
    if m is None:
        ok = mapa.baixar_massa(lambda: orbit.publish("sexta", cena="transito", mapa=True, massa=True))
        return {"mapa": "baixando" if ok or mapa.massa_em_andamento() else "indisponivel", "quarteiroes": []}
    return {"mapa": "pronto", "celula": mapa.CELULA, "quarteiroes": [q for q in m if q[3] > .2 and q[2] > 6] if leve else m}


def zonas_contorno() -> dict:
    """Contornos das zonas (centro, norte, sul, leste, oeste) feitos com as divisas dos distritos/bairros da Overture
    (300 áreas): centro num raio de ~4 km da Sé, o resto pela direção em relação à Sé. {zona: [[nome, [[x, z]...]]]}"""
    import json
    from . import mapa
    arq = mapa.BASE / "zonas_sp.json"
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    import duckdb
    la0, lo0, la1, lo1 = mapa.CIDADE
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET enable_progress_bar=false;")
    linhas = con.execute(f"SELECT names.primary, ST_AsGeoJSON(geometry) FROM read_parquet('{mapa.REL}/theme=divisions/type=division_area/*', hive_partitioning=1) "
                         f"WHERE subtype = 'macrohood' AND bbox.xmin > {lo0} AND bbox.xmax < {lo1} AND bbox.ymin > {la0} AND bbox.ymax < {la1}").fetchall()
    kx, ky = 111320 * math.cos(math.radians(SE[0])), 110540
    out: dict = {z: [] for z in ZONAS}
    for nome, gj in linhas:
        for anel in mapa._coords(gj):
            pts = [[round((lo - SE[1]) * kx), round(-(la - SE[0]) * ky)] for lo, la in anel[::max(1, len(anel) // 120)]]
            if len(pts) < 3:
                continue
            cx, cz = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
            ang = math.degrees(math.atan2(cx, -cz)) % 360   # 0 = norte, 90 = leste
            z = "centro" if math.hypot(cx, cz) < 4200 else "norte" if ang >= 315 or ang < 45 else "leste" if ang < 135 else "sul" if ang < 225 else "oeste"
            out[z].append([nome or "", pts])
    mapa.BASE.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return out


def relevo(n: int = 96) -> dict:
    """Altura do terreno de SP numa grade n×n (metros), dos ladrilhos de elevação abertos da AWS (Terrarium, zoom 10),
    guardada em cache. Mesma área e coordenadas do mapa do trânsito."""
    import io
    import json
    from PIL import Image
    from . import mapa
    arq = mapa.BASE / f"relevo_{n}.json"
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    la0, lo0, la1, lo1 = mapa.CIDADE
    z = 10
    def tile(la, lo):
        x = (lo + 180) / 360 * 2 ** z
        y = (1 - math.log(math.tan(math.radians(la)) + 1 / math.cos(math.radians(la))) / math.pi) / 2 * 2 ** z
        return x, y
    imgs = {}
    def altura(la, lo):
        fx, fy = tile(la, lo)
        k = (int(fx), int(fy))
        if k not in imgs:
            r = httpx.get(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{k[0]}/{k[1]}.png", timeout=20)
            r.raise_for_status()
            imgs[k] = Image.open(io.BytesIO(r.content)).convert("RGB")
        px = imgs[k].getpixel((min(255, int((fx - k[0]) * 256)), min(255, int((fy - k[1]) * 256))))
        return px[0] * 256 + px[1] + px[2] / 256 - 32768
    kx, ky = 111320 * math.cos(math.radians(SE[0])), 110540
    x0, x1 = (lo0 - SE[1]) * kx, (lo1 - SE[1]) * kx
    z0, z1 = -(la1 - SE[0]) * ky, -(la0 - SE[0]) * ky
    alturas = []
    for j in range(n):
        for i in range(n):
            x, zz = x0 + (x1 - x0) * i / (n - 1), z0 + (z1 - z0) * j / (n - 1)
            alturas.append(round(altura(*_de_metros(x, zz)), 1))
    out = {"n": n, "x0": round(x0), "z0": round(z0), "x1": round(x1), "z1": round(z1), "alturas": alturas, "min": min(alturas), "max": max(alturas)}
    mapa.BASE.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    return out


# ---------- Notícias ----------

_noticias: dict = {}  # tema -> (quando, resposta)


def noticias(tema: str = "") -> dict:
    """Manchetes do Bing Notícias (RSS, pt-BR): {tema, itens:[{titulo, resumo, fonte, quando, link, imagem}]}.
    Sem tema: as principais do dia. A imagem vem embutida (data:) para virar textura no holograma sem esbarrar em CORS."""
    import base64
    import html as H
    import xml.etree.ElementTree as ET
    from concurrent.futures import ThreadPoolExecutor
    from email.utils import parsedate_to_datetime
    from urllib.parse import parse_qs, urlparse
    chave = tema.strip().lower()
    hit = _noticias.get(chave)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    params = {"format": "rss", "setmkt": "pt-BR", "setlang": "pt-BR", "q": tema.strip() or "Brasil",
              "qft": 'sortbydate="1"'}   # mais recentes primeiro (sem isso vêm matérias de meses atrás)
    try:
        r = httpx.get("https://www.bing.com/news/search", params=params,
                      headers={"User-Agent": "Mozilla/5.0"}, timeout=15, follow_redirects=True)
        raiz = ET.fromstring(r.content)
    except Exception as e:
        log.warning("Notícias falharam: %s", e)
        return {"tema": tema, "itens": [], "erro": "não consegui buscar as notícias agora"}
    itens = []
    for it in raiz.iter("item"):
        campo = lambda nome: next((c.text or "" for c in it if c.tag.split("}")[-1] == nome), "")
        link = campo("link")
        link = parse_qs(urlparse(link).query).get("url", [link])[0]   # o Bing manda um link de redirecionamento
        try:
            quando = parsedate_to_datetime(campo("pubDate")).astimezone(TZ).strftime("%d/%m %H:%M")
        except Exception:
            quando = ""
        img = campo("Image")
        itens.append({"titulo": H.unescape(campo("title")).strip(), "resumo": H.unescape(campo("description")).strip()[:280],
                      "fonte": H.unescape(campo("Source")), "quando": quando, "link": link,
                      "imagem": (img + "&w=640&h=360&c=14") if img else ""})
        if len(itens) >= 8:
            break
    def embutir(url):
        b = httpx.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8, follow_redirects=True)
        if b.status_code == 200 and b.headers.get("content-type", "").startswith("image/") and len(b.content) < 2_500_000:
            return f"data:{b.headers['content-type'].split(';')[0]};base64,{base64.b64encode(b.content).decode()}"
        return ""
    def baixar(item):
        try:
            item["imagem"] = embutir(item["imagem"]) if item["imagem"] else ""
        except Exception:
            item["imagem"] = ""
        if item["imagem"]:
            return
        try:   # o Bing não mandou foto (ou ela falhou): a imagem de capa que o próprio site declara (og:image)
            from . import web as W
            if not W._public(item["link"]):
                return
            pg = httpx.get(item["link"], headers=W.UA, timeout=8, follow_redirects=True).text[:200_000]
            m = (re.search(r"""<meta[^>]+property=["']og:image["'][^>]+content=["']([^"']+)""", pg, re.I)
                 or re.search(r"""<meta[^>]+content=["']([^"']+)["'][^>]+property=["']og:image["']""", pg, re.I))
            if m:
                item["imagem"] = embutir(H.unescape(m.group(1)))
        except Exception:
            pass
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(baixar, itens))
    out = {"tema": tema.strip(), "itens": itens, "medido": datetime.now(TZ).strftime("%H:%M")}
    _noticias[chave] = (time.time(), out)
    return out


# ---------- Notícias "Para você" (perfil + 👍/👎) e mercado ----------

def _arq_gosto():
    from .paths import MEMORIA
    return MEMORIA / "noticias_gosto.json"


def _gosto() -> dict:
    import json
    try:
        return json.loads(_arq_gosto().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"temas": {}, "fontes": {}, "vistas": {}}


def interesses() -> list[tuple[str, str, float]]:
    """(tema da busca, por quê, peso). Vem do perfil: a seção "## Interesses" do Eu.md (ele ou a assistente
    escrevem, ex.: "- Viagem ao Japão em 2027"), os projetos do cofre e alguns temas fixos; o peso muda com o 👍/👎."""
    from . import vault
    g = _gosto()["temas"]
    try:
        nota = vault.EU.read_text(encoding="utf-8")
    except OSError:
        nota = ""
    lista = [(t, "seu interesse", 1.3) for t in _secao(nota, "Interesses")]
    # projetos: só os que dizem o que buscar (linha "Notícias: ..." na nota); o nome do projeto sozinho engana
    # ("Orbit" trazia satélite; "Mudança e estúdio", eleição)
    for f in sorted((vault.VAULT / "Projetos").glob("*.md")):
        m = re.search(r"^\s*[-*]?\s*not[ií]cias\s*:\s*(.+)$", f.read_text(encoding="utf-8", errors="ignore"), re.I | re.M)
        if m:
            lista += [(t.strip(), f"seu projeto {f.stem}", 1.1) for t in m.group(1).split(";") if t.strip()]
        elif re.search(r"gta\s*6", f.stem, re.I):
            lista.append(("GTA 6", f"seu projeto {f.stem}", 1.1))
    lista += [("inteligência artificial", "IA, que você usa no trabalho", 1.0), ("ferramentas de edição de vídeo e automação de cortes", "edição de vídeo", .9),
              ("yt-dlp YouTube downloader", "ferramentas dos cortes", .7), ("Bitcoin", "mercado", .7), ("Ibovespa bolsa", "mercado", .6),
              ("tecnologia", "tecnologia", .6), ("política Brasil", "política (baixa prioridade)", .3)]
    vistos, out = set(), []
    for tema, pq, peso in lista:
        if tema.lower() in vistos:
            continue
        vistos.add(tema.lower())
        out.append((tema, pq, max(.05, min(3.0, peso + g.get(tema.lower(), 0)))))
    return sorted(out, key=lambda x: -x[2])


def para_voce() -> dict:
    """As notícias que combinam com ele: busca os temas de maior peso, junta, tira repetidas e ordena por peso do
    tema, fonte que ele curte e novidade. Cada item traz o motivo ("por que você vê isto")."""
    from concurrent.futures import ThreadPoolExecutor
    from email.utils import parsedate_to_datetime  # noqa: F401 (as datas já vêm prontas de noticias())
    g = _gosto()
    temas = interesses()[:7]
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda t: noticias(t[0]), temas))
    itens, vistos = [], set()
    agora = datetime.now(TZ)
    PARADAS = {"para", "como", "sobre", "brasil", "ferramentas", "edição", "vídeo", "video"}
    for (tema, pq, peso), r in zip(temas, res):
        palavras = [w for w in re.findall(r"\w+", tema.lower()) if len(w) >= 4 and w not in PARADAS] or [tema.lower()]
        for i, n in enumerate(r.get("itens", [])[:5]):
            chave = re.sub(r"\W+", "", n["titulo"].lower())[:60]
            texto = (n["titulo"] + " " + n["resumo"]).lower()
            if chave in vistos or n["link"] in g.get("vistas", {}):
                continue
            if not any(w in texto for w in palavras) or re.search(r"[Ѐ-ӿ぀-ヿ一-鿿]", n["titulo"]):
                continue   # a busca do Bing é solta: só fica o que cita o tema (e em alfabeto latino)
            vistos.add(chave)
            try:
                idade = (agora - datetime.strptime(n["quando"] + f"/{agora.year}", "%d/%m %H:%M/%Y").replace(tzinfo=TZ)).total_seconds() / 3600
            except ValueError:
                idade = 48
            nota = peso * (1.2 - i * .15) + g["fontes"].get(n["fonte"].lower(), 0) - min(1.0, max(0, idade) / 72)
            itens.append({**n, "tema": tema, "porque": pq, "nota": round(nota, 2)})
    itens.sort(key=lambda n: -n["nota"])
    return {"tema": "para você", "itens": itens[:8], "medido": agora.strftime("%H:%M"), "interesses": [t for t, _, _ in temas]}


def gosto(link: str, tema: str, fonte: str, gostou: bool) -> dict:
    """👍/👎 numa notícia: sobe ou desce o peso do tema e da fonte (o "algoritmo" dela), e a notícia não volta."""
    import json
    g = _gosto()
    d = .25 if gostou else -.3
    if tema:
        g["temas"][tema.lower()] = round(max(-1.5, min(1.5, g["temas"].get(tema.lower(), 0) + d)), 2)
    if fonte:
        g["fontes"][fonte.lower()] = round(max(-1, min(1, g["fontes"].get(fonte.lower(), 0) + d / 2)), 2)
    g.setdefault("vistas", {})[link] = 1 if gostou else -1
    if len(g["vistas"]) > 500:
        g["vistas"] = dict(list(g["vistas"].items())[-400:])
    _arq_gosto().write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "peso_tema": g["temas"].get(tema.lower(), 0)}


_mercado: dict = {}


def mercado() -> dict:
    """Bitcoin, dólar e euro (AwesomeAPI) e Ibovespa (Yahoo Finance), com a variação do dia. Guarda 5 min."""
    if _mercado.get("x") and time.time() - _mercado["x"][0] < 300:
        return _mercado["x"][1]
    out = []
    try:
        d = httpx.get("https://economia.awesomeapi.com.br/json/last/BTC-BRL,USD-BRL,EUR-BRL", timeout=10).json()
        for k, nome in (("BTCBRL", "Bitcoin"), ("USDBRL", "Dólar"), ("EURBRL", "Euro")):
            if k in d:
                out.append({"nome": nome, "valor": float(d[k]["bid"]), "var": float(d[k]["pctChange"]), "moeda": "R$"})
    except Exception:
        log.debug("Cotações indisponíveis", exc_info=True)
    try:
        m = httpx.get("https://query1.finance.yahoo.com/v8/finance/chart/%5EBVSP", params={"range": "1d", "interval": "1d"},
                      headers={"User-Agent": "Mozilla/5.0"}, timeout=10).json()["chart"]["result"][0]["meta"]
        out.append({"nome": "Ibovespa", "valor": m["regularMarketPrice"], "var": (m["regularMarketPrice"] / m["chartPreviousClose"] - 1) * 100, "moeda": ""})
    except Exception:
        log.debug("Ibovespa indisponível", exc_info=True)
    res = {"itens": out, "medido": datetime.now(TZ).strftime("%H:%M")}
    _mercado["x"] = (time.time(), res)
    return res


_materias: dict = {}  # link -> (quando, matéria)


def materia(url: str) -> dict:
    hit = _materias.get(url)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    out = _materia(url)
    if "erro" not in out:
        _materias[url] = (time.time(), out)
    return out


def _materia(url: str) -> dict:
    """A matéria para ler dentro do app (modo leitura): {titulo, paragrafos, imagem (data:), link, fonte}.
    Só sites públicos (mesma trava da leitura de páginas da Friday); o texto vem dos <p> do <article>."""
    import base64
    import html as H
    from urllib.parse import urlparse
    from . import web as W
    if not url.startswith(("http://", "https://")) or not W._public(url):
        return {"erro": "endereço bloqueado"}
    try:
        r = httpx.get(url, headers=W.UA, timeout=20, follow_redirects=True)
        if not W._public(str(r.url)):
            return {"erro": "endereço bloqueado"}
    except Exception as e:
        log.warning("Matéria não abriu: %s", e)
        return {"erro": "não consegui abrir a matéria", "link": url}
    pagina = r.text
    meta = lambda prop: (re.search(rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]+content=["\']([^"\']+)', pagina, re.I) or
                         re.search(rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{prop}["\']', pagina, re.I))
    titulo = H.unescape((meta("og:title") or re.search(r"<title[^>]*>(.*?)</title>", pagina, re.S | re.I) or [None, ""])[1]).strip()
    corpo = re.search(r"(?is)<article\b.*?</article>", pagina)
    trecho = re.sub(r"(?is)<(script|style|noscript|svg|figure|aside|nav|footer|form)\b.*?</\1>", " ", corpo.group(0) if corpo else pagina)
    paragrafos = []
    for p in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", trecho):
        t = re.sub(r"\s+", " ", H.unescape(re.sub(r"(?s)<[^>]+>", "", p))).strip()
        if len(t) > 60 and t not in paragrafos and not re.search(r"cookie|assine|newsletter|todos os direitos|publicidade", t, re.I):
            paragrafos.append(t)
        if sum(len(x) for x in paragrafos) > 7000:
            break
    imagem = ""
    img = meta("og:image")
    if img:
        try:
            b = httpx.get(H.unescape(img[1]), headers=W.UA, timeout=10, follow_redirects=True)
            if b.status_code == 200 and b.headers.get("content-type", "").startswith("image/") and len(b.content) < 3_000_000:
                imagem = f"data:{b.headers['content-type'].split(';')[0]};base64,{base64.b64encode(b.content).decode()}"
        except Exception:
            pass
    return {"titulo": titulo, "paragrafos": paragrafos[:30], "imagem": imagem, "link": str(r.url), "fonte": urlparse(str(r.url)).hostname or ""}


# ---------- Música ----------

def musica() -> dict:
    """O que está tocando, no formato da tela: {titulo, artista, album, capa, tocando, pos, dur, app, fonte}.
    Spotify conectado e tocando: vem de lá (capa grande, 640 px, para o rótulo do vinil, e a posição exata).
    Senão, o que o Windows diz que toca (qualquer player; a capa é a miniatura do Windows); se nada toca no
    Windows, a última do Spotify, pausada."""
    from . import nowplaying, spotify
    sp = None
    if spotify.connected():
        try:
            r = spotify._api("GET", "/me/player/currently-playing") or {}
            it = r.get("item") or {}
            if it:   # guardado: só ganha do Windows se estiver tocando (ou se o Windows não tem nada)
                imgs = (it.get("album") or {}).get("images") or (it.get("images") or [])
                sp = {"titulo": it.get("name", ""), "artista": ", ".join(a["name"] for a in it.get("artists", [])) or (it.get("show") or {}).get("name", ""),
                        "album": (it.get("album") or {}).get("name", ""), "capa": imgs[0]["url"] if imgs else "", "tocando": bool(r.get("is_playing")),
                        "pos": (r.get("progress_ms") or 0) / 1000, "dur": (it.get("duration_ms") or 0) / 1000, "app": "Spotify", "fonte": "spotify",
                        "can": {"next": True, "previous": True, "pause": True, "seek": True}}
        except Exception:
            log.debug("Spotify indisponível para a tela", exc_info=True)
    m = nowplaying.now_playing()
    if sp:   # o id da sessão do Spotify no Windows: é por ele que a barra pula (seek_to)
        sessao = next((x for x in m.get("sessions") or [] if "spotify" in str(x.get("app", "")).lower()), {})
        sp["id"] = sessao.get("id", "")
    if sp and (sp["tocando"] or not (m.get("title") and m.get("playing"))):
        return sp
    return {"id": m.get("id") or "", "can": m.get("can") or {},"titulo": m.get("title") or "", "artista": m.get("artist") or "", "album": m.get("album") or "", "capa": m.get("art") or "",
            "tocando": bool(m.get("playing")), "pos": m.get("position") or 0, "dur": m.get("duration") or 0, "app": m.get("app") or "", "fonte": "windows"}


# ---------- Trajeto ----------

_rotas: dict = {}  # (origem, destino[, via]) -> (quando, [rotas montadas: principal e alternativas])
_tabuleiros: dict = {}  # (origem, destino, leve) -> (quando, prédios/ruas/água/bairros)


def _ponto(lugar: str, perto: str = "") -> str:
    """'lat,lon' direto (GPS do celular), lugar salvo (casa, trabalho) ou endereço. perto = 'lat,lon' da origem:
    a busca prefere resultados em volta dela (sem isso, "Praça Sete" já caiu em outro estado)."""
    from . import web
    if re.fullmatch(r"\s*-?\d+(\.\d+)?\s*,\s*-?\d+(\.\d+)?\s*", lugar):
        return lugar.replace(" ", "")
    endereco = web._place(lugar)
    if not perto or endereco != lugar:
        return web._geocode(endereco)
    la, lo = perto.split(",")
    r = httpx.get(f"https://api.tomtom.com/search/2/search/{quote(endereco)}.json", timeout=15, params={
        "key": config.TOMTOM_API_KEY, "countrySet": "BR", "limit": 1, "language": "pt-BR", "lat": la, "lon": lo})
    res = r.json().get("results") if r.status_code == 200 else None
    if not res:
        return web._geocode(endereco)
    p = res[0]["position"]
    return f"{p['lat']},{p['lon']}"


def rota(destino: str, origem: str, leve: bool = False, via: str = "", alternativa: int = 0) -> dict:
    """Trajeto (ver _rota) com a maquete da cidade em volta, se já baixada; se falta, baixa em segundo plano e avisa a
    tela (evento sexta, mapa=True) para ela pedir de novo. via/alternativa: qual das rotas da TomTom (ver _rota)."""
    from . import mapa, orbit
    out = _rota(destino, origem, via, alternativa)
    if "erro" in out:
        return out
    ks, origem0 = out.pop("_ladrilhos"), out.pop("_origem")
    if out["tipo"] != "cidade":   # viagem longa: a mesa é o estado, sem prédios
        return out
    if not mapa.faltando(ks):   # o tabuleiro montado fica guardado 15 min (montar lê dezenas de MB do disco)
        chave = (origem.strip().lower(), destino.strip().lower(), leve, out.get("alternativa", 0), out.get("via", ""))
        hit = _tabuleiros.get(chave)
        if not hit or time.time() - hit[0] > 900:
            hit = _tabuleiros[chave] = (time.time(), mapa.montar(ks, *origem0, out["rota"], out["mesa"], leve))
        return {**out, **hit[1], "mapa": "pronto"}
    if not mapa.disponivel():
        return {**out, "mapa": "indisponivel"}
    mapa.baixar(ks, lambda: orbit.publish("sexta", cena="rota", mapa=True, destino=destino, origem=origem, via=via, alternativa=alternativa))   # se já está baixando, só segue
    return {**out, "mapa": "baixando"}


def _rota(destino: str, origem: str, via: str = "", alternativa: int = 0) -> dict:
    """Rota de carro com trânsito agora: {tipo, origem, destino, comprimento_m, min_agora, min_livre, atraso_min,
    rota:[[x,z]...] em metros (origem em 0,0; z para o sul), indices, lentos:[{de, ate}], medido, nome (vias principais),
    alternativas:[{i, nome, min_agora, km, atraso_min}], alternativa (índice da escolhida), via}.
    A TomTom devolve até 3 rotas (a principal e alternativas, como o Waze). via: "Ayrton Senna" escolhe a alternativa
    que passa por essa via; se nenhuma passa, a via vira ponto de passagem e a rota é calculada por ela."""
    if not config.TOMTOM_API_KEY:
        return {"erro": "falta a chave da TomTom (TOMTOM_API_KEY no .env)"}
    via = (via or "").strip()
    chave = (origem.strip().lower(), destino.strip().lower())
    hit = _rotas.get(chave)
    if not (hit and time.time() - hit[0] < 90):
        try:
            o = _ponto(origem)
            rotas = _rotas_tomtom(o, _ponto(destino, o))
            hit = _rotas[chave] = (time.time(), [_montar_rota(rt, origem, destino) for rt in rotas])
        except Exception as e:
            log.warning("Trajeto da tela falhou: %s", e)
            return {"erro": f"não consegui calcular a rota de {origem} até {destino}"}
    rotas = hit[1]
    escolhida, via_usada = None, ""
    if via:
        k = _sem_acento(via).lower()
        escolhida = next((r for r in rotas if k in _sem_acento(" ".join(r["vias"])).lower()), None)
        if escolhida is None:   # nenhuma alternativa passa por lá: a via vira ponto de passagem
            chave_via = chave + (k,)
            hv = _rotas.get(chave_via)
            if not (hv and time.time() - hv[0] < 90):
                try:
                    o = _ponto(origem)
                    pv = _ponto(via, o)
                    hv = _rotas[chave_via] = (time.time(), [_montar_rota(rt, origem, destino) for rt in _rotas_tomtom(o, _ponto(destino, o), pv)])
                except Exception as e:
                    log.warning("Trajeto por %s falhou: %s", via, e)
                    hv = None
            if hv and hv[1]:
                rotas, escolhida, via_usada = hv[1], hv[1][0], via
        else:
            via_usada = via
    if escolhida is None:
        escolhida = rotas[max(0, min(int(alternativa or 0), len(rotas) - 1))]
    out = dict(escolhida)
    out["alternativa"] = rotas.index(escolhida)
    out["via"] = via_usada
    out["alternativas"] = [{"i": i, "nome": r["nome"], "curto": r["curto"], "min_agora": r["min_agora"], "km": round(r["comprimento_m"] / 1000, 1),
                            "atraso_min": r["atraso_min"]} for i, r in enumerate(rotas)]
    return out


def _rotas_tomtom(o: str, d: str, via: str = "") -> list:
    """Rotas da TomTom (principal + até 2 alternativas) de o até d, passando por via se houver. Lança em erro."""
    caminho = ":".join(x for x in (o, via, d) if x)
    r = httpx.get(f"https://api.tomtom.com/routing/1/calculateRoute/{caminho}/json", timeout=25, params={
        "key": config.TOMTOM_API_KEY, "traffic": "true", "travelMode": "car", "sectionType": "traffic",
        "computeTravelTimeFor": "all", "language": "pt-BR", "maxAlternatives": 2, "instructionsType": "text"})
    r.raise_for_status()
    rotas = r.json()["routes"]
    if not rotas:
        raise ValueError("sem rota")
    return rotas


def _vias_da_rota(rt: dict) -> list[str]:
    """As vias por onde a rota mais anda (pelas instruções da TomTom), da mais longa para a mais curta."""
    ins = [i for i in (rt.get("guidance") or {}).get("instructions", []) if "routeOffsetInMeters" in i]
    total = (rt.get("summary") or {}).get("lengthInMeters", 0)
    metros: dict = {}
    for k, i in enumerate(ins):
        fim = ins[k + 1]["routeOffsetInMeters"] if k + 1 < len(ins) else total
        nome = (i.get("street") or " ".join(i.get("roadNumbers") or []) or "").strip()
        if nome:
            metros[nome] = metros.get(nome, 0) + max(0, fim - i["routeOffsetInMeters"])
    return [n for n, _ in sorted(metros.items(), key=lambda x: -x[1])]


def _montar_rota(rt: dict, origem: str, destino: str) -> dict:
    """Uma rota da TomTom no formato da tela (ver _rota)."""
    pts = [(p["latitude"], p["longitude"]) for leg in rt["legs"] for p in leg["points"]]
    lat0, lon0 = pts[0]
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    xy = [[round((lo - lon0) * kx), round(-(la - lat0) * ky)] for la, lo in pts]
    # tira pontos quase repetidos (a TomTom manda um a cada poucos metros): até ~400 pontos no total
    passo = max(1, len(xy) // 400)
    idx = sorted(set(range(0, len(xy), passo)) | {len(xy) - 1})
    s = rt["summary"]
    # posição ao longo da rota (0..1) de cada ponto: os trechos lentos e as regiões se localizam por ela
    cum = [0.0]
    for i in range(1, len(xy)):
        cum.append(cum[-1] + math.hypot(xy[i][0] - xy[i - 1][0], xy[i][1] - xy[i - 1][1]))
    total = cum[-1] or 1.0
    lentos = [{"de": sec["startPointIndex"], "ate": sec["endPointIndex"], "s0": round(cum[sec["startPointIndex"]] / total, 4),
               "s1": round(cum[min(sec["endPointIndex"], len(cum) - 1)] / total, 4), "atraso_min": round((sec.get("delayInSeconds") or 0) / 60),
               "km": round((cum[min(sec["endPointIndex"], len(cum) - 1)] - cum[sec["startPointIndex"]]) / 1000, 1)}
              for sec in rt.get("sections", [])
              if sec.get("sectionType") == "TRAFFIC" and sec.get("simpleCategory") in ("JAM", "ROAD_WORK", "ROAD_CLOSURE")
              or sec.get("sectionType") == "TRAFFIC" and (sec.get("delayInSeconds") or 0) > 60]
    nome = lambda x: "você" if re.match(r"\s*-?\d", x) else x   # GPS: na tela aparece "você", não as coordenadas
    vias = _vias_da_rota(rt)
    out = {"tipo": "estado" if s["lengthInMeters"] > 150_000 else "cidade", "origem": nome(origem), "destino": destino,
           "comprimento_m": s["lengthInMeters"], "min_agora": round(s["travelTimeInSeconds"] / 60),
           "min_livre": round(s.get("noTrafficTravelTimeInSeconds", s["travelTimeInSeconds"]) / 60),
           "atraso_min": round(s.get("trafficDelayInSeconds", 0) / 60),
           "rota": [xy[i] for i in idx], "indices": idx, "lentos": lentos, "predios": [],
           "vias": vias[:6], "nome": " e ".join(_via_curta(v) for v in vias[:2]) or "rota", "curto": _via_curta(vias[0]) if vias else "rota",
           "medido": datetime.now(TZ).strftime("%d/%m %H:%M")}
    # a mesa (quadrado em volta do trajeto, mínimo 2,4 km) e os ladrilhos do mapa que cobrem a faixa da rota
    xs, zs = [p[0] for p in out["rota"]], [p[1] for p in out["rota"]]
    cx, cz, half = (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2, max(1200, max(max(xs) - min(xs), max(zs) - min(zs)) / 2 * 1.3)
    out["mesa"] = [round(cx - half), round(cz - half), round(cx + half), round(cz + half)]
    from . import mapa
    out["_origem"] = (lat0, lon0)
    out["_ladrilhos"] = mapa.ladrilhos([pts[i] for i in range(0, len(pts), max(1, len(pts) // 300))] + [pts[-1]])
    out["regioes"] = _regioes_da_rota(out["_ladrilhos"], lat0, lon0, xy, cum, total) if out["tipo"] == "cidade" else []
    return out


def _via_curta(v: str) -> str:
    """'Rodovia Ayrton Senna da Silva' -> 'Rod. Ayrton Senna'; 'Avenida Marginal Tietê Pista Central' -> 'Marginal Tietê'."""
    v = re.sub(r"\s+Pista\s+(Central|Expressa|Local)$|\s+-\s+.*$|\s+da Silva$", "", v.strip(), flags=re.I)
    v = re.sub(r"^(Avenida|Av\.?)\s+(Marginal)", r"\2", v, flags=re.I)
    return re.sub(r"^(Avenida)\b\.?", "Av.", re.sub(r"^(Rodovia)\b\.?", "Rod.", v, flags=re.I), flags=re.I)


_bairros_lad: dict = {}  # ladrilho -> bairros [nome, lon, lat, macro] (só a parte leve do arquivo)


def _regioes_da_rota(ks: list, lat0: float, lon0: float, xy: list, cum: list, total: float) -> list:
    """Regiões por onde a rota passa, na ordem: [nome, x, z, s] (s = posição 0..1 ao longo do caminho).
    Primeiro os distritos (macrohood da Overture, a 1,5 km do caminho); se forem poucos, completa com bairros
    (a 500 m), pulando os loteamentos em caixa alta com número. Só dos ladrilhos já baixados."""
    from . import mapa
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    amostra = list(range(0, len(xy), max(1, len(xy) // 300)))
    cand = {}
    for k in ks:
        if k not in _bairros_lad:
            try:
                _bairros_lad[k] = json.loads(mapa._arq(k).read_text(encoding="utf-8")).get("bairros", [])
            except (OSError, ValueError):
                continue
        for nm, lo, la, macro in _bairros_lad[k]:
            if not macro and (nm.isupper() or re.search(r"\d|loteamento|conj\.?|conjunto|gleba|chác|sítio", nm, re.I)):
                continue
            x, z = (lo - lon0) * kx, -(la - lat0) * ky
            i = min(amostra, key=lambda j: abs(xy[j][0] - x) + abs(xy[j][1] - z))
            d = math.hypot(xy[i][0] - x, xy[i][1] - z)
            if d < (1500 if macro else 500):
                chave = nm.strip().lower()
                if chave not in cand or cand[chave][4] > d:
                    cand[chave] = [nm.strip().title() if nm.isupper() else nm.strip(), round(x), round(z), round(cum[i] / total, 3), d, macro]
    distritos = sorted((c for c in cand.values() if c[5]), key=lambda c: c[3])
    bairros = sorted((c for c in cand.values() if not c[5]), key=lambda c: c[3])
    out = distritos if len(distritos) >= 3 else sorted(distritos + bairros, key=lambda c: c[3])
    # dois seguidos muito perto um do outro (s quase igual) viram um só
    limpo = []
    for c in out:
        if not limpo or c[3] - limpo[-1][3] > .03:
            limpo.append(c[:4])
    return limpo[:10]


# ---------- Onde ele está (localização do celular) ----------

def _arq_local():
    from .paths import MEMORIA
    return MEMORIA / "localizacao.json"


def guardar_local(lat: float, lon: float, precisao: float | None = None, quando: float | None = None, fonte: str = "") -> None:
    """Última posição do celular (OwnTracks ou Atalho), para o trajeto sair de onde ele está."""
    import json
    _arq_local().write_text(json.dumps({"lat": round(float(lat), 6), "lon": round(float(lon), 6), "precisao": precisao,
                                        "quando": quando or time.time(), "fonte": fonte}), encoding="utf-8")


def local_atual(max_horas: float = 3) -> dict | None:
    """A posição do celular, se chegou nas últimas horas (senão não vale: ele pode ter saído de lá)."""
    import json
    try:
        d = json.loads(_arq_local().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if time.time() - d.get("quando", 0) < max_horas * 3600 else None


_lugares: dict = {}  # "casa"/"trabalho" -> (lat, lon), resolvidos uma vez


def _perto(d: dict, lugar: str, metros: float = 600) -> bool:
    try:
        if lugar not in _lugares:
            _lugares[lugar] = tuple(map(float, _ponto(lugar).split(",")))
        la, lo = _lugares[lugar]
    except Exception:
        return False
    return math.hypot((d["lat"] - la) * 110540, (d["lon"] - lo) * 111320 * math.cos(math.radians(la))) < metros


def trajeto_padrao() -> tuple[str, str]:
    """(origem, destino) sem destino pedido. Com a localização do celular: sai de onde ele está; em casa vai para o
    trabalho, no trabalho (ou em outro lugar) para casa. Sem ela: de manhã casa -> trabalho, à tarde o contrário."""
    d = local_atual()
    if d:
        aqui = f"{d['lat']},{d['lon']}"
        return (aqui, "trabalho") if _perto(d, "casa") else (aqui, "casa")
    h = datetime.now(TZ).hour
    return ("casa", "trabalho") if h < 12 else ("trabalho", "casa")


# ---------- Dica de cena ----------

CENA_DA_FERRAMENTA = {"list_events": "agenda", "create_event": "agenda", "rsvp_event": "agenda", "my_day": "agenda",
                      "traffic": "rota", "workout_log": "treino", "spotify_play": "musica", "spotify_queue": "musica", "media_control": "musica"}


def dica(nome: str, args: dict) -> None:
    """Chamado a cada ferramenta usada: avisa a tela qual cena combina com o que ela está respondendo."""
    cena = CENA_DA_FERRAMENTA.get(nome)
    if not cena:
        return
    from . import orbit
    if nome in ("create_event", "rsvp_event"):
        orbit._agenda_cache.clear()  # a tela relê a agenda logo depois da resposta: sem esperar o cache de 2 min
    extra = {}
    if cena == "rota":
        extra = {"destino": str(args.get("destination", "")), "origem": str(args.get("origin") or "casa"), "via": str(args.get("via") or "")}
    orbit.publish("sexta", cena=cena, **extra)
