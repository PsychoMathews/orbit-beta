"""Dados da tela holográfica (tela 3D do Orbit, orbit/sexta): treino do dia e trajeto com trânsito.

Agenda e música a tela já pega das rotas que a ilha usa (/orbit/agenda e /orbit/media). Aqui fica só o que faltava:
- treino: a linha "Treino: ..." do dia na Rotina.md do cofre, traduzida em grupos musculares do modelo de anatomia;
- trajeto: a rota real da TomTom (pontos e trechos lentos) em metros locais, no formato do tabuleiro do protótipo.
E a dica de cena: quando a Friday usa uma ferramenta (agenda, trânsito, música), a tela troca para a cena dela.
"""
import logging
import math
import re
import time
from datetime import datetime

import httpx

from . import config
from .tools_common import TZ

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


def treino(dia: int | None = None) -> dict:
    """{dia, texto, passos:[{nome, grupos, lado}], descanso}. texto vazio: ele ainda não escreveu o treino desse dia."""
    from . import today
    dia = datetime.now(TZ).weekday() if dia is None else dia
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
    passos, vistos = [], set()
    for pad, nome, grupos, lado in PASSOS:
        if re.search(pad, texto, re.I) and nome not in vistos:
            vistos.add(nome)
            passos.append({"nome": nome, "grupos": grupos, "lado": lado})
    return {"dia": today.DIAS[dia], "texto": texto, "passos": passos, "descanso": bool(texto and DESCANSO.search(texto) and not passos)}


# ---------- Trajeto ----------

_rotas: dict = {}  # (origem, destino) -> (quando, resposta)


def _ponto(lugar: str) -> str:
    """'lat,lon' direto (GPS do celular) ou nome/endereço resolvido pela TomTom."""
    from . import web
    if re.fullmatch(r"\s*-?\d+(\.\d+)?\s*,\s*-?\d+(\.\d+)?\s*", lugar):
        return lugar.replace(" ", "")
    return web._geocode(web._place(lugar))


def rota(destino: str, origem: str) -> dict:
    """Rota de carro com trânsito agora: {tipo, origem, destino, comprimento_m, min_agora, min_livre, atraso_min,
    rota:[[x,z]...] em metros (origem em 0,0; z para o sul), indices, lentos:[{de, ate}], medido}."""
    if not config.TOMTOM_API_KEY:
        return {"erro": "falta a chave da TomTom (TOMTOM_API_KEY no .env)"}
    chave = (origem.strip().lower(), destino.strip().lower())
    hit = _rotas.get(chave)
    if hit and time.time() - hit[0] < 90:
        return hit[1]
    try:
        r = httpx.get(f"https://api.tomtom.com/routing/1/calculateRoute/{_ponto(origem)}:{_ponto(destino)}/json", timeout=20, params={
            "key": config.TOMTOM_API_KEY, "traffic": "true", "travelMode": "car", "sectionType": "traffic",
            "computeTravelTimeFor": "all", "language": "pt-BR"})
        r.raise_for_status()
        rt = r.json()["routes"][0]
    except Exception as e:
        log.warning("Trajeto da tela falhou: %s", e)
        return {"erro": f"não consegui calcular a rota de {origem} até {destino}"}
    pts = [(p["latitude"], p["longitude"]) for leg in rt["legs"] for p in leg["points"]]
    lat0, lon0 = pts[0]
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    xy = [[round((lo - lon0) * kx), round(-(la - lat0) * ky)] for la, lo in pts]
    # tira pontos quase repetidos (a TomTom manda um a cada poucos metros): até ~400 pontos no total
    passo = max(1, len(xy) // 400)
    idx = sorted(set(range(0, len(xy), passo)) | {len(xy) - 1})
    s = rt["summary"]
    lentos = [{"de": sec["startPointIndex"], "ate": sec["endPointIndex"]} for sec in rt.get("sections", [])
              if sec.get("sectionType") == "TRAFFIC" and sec.get("simpleCategory") in ("JAM", "ROAD_WORK", "ROAD_CLOSURE")
              or sec.get("sectionType") == "TRAFFIC" and (sec.get("delayInSeconds") or 0) > 60]
    out = {"tipo": "estado" if s["lengthInMeters"] > 150_000 else "cidade", "origem": origem, "destino": destino,
           "comprimento_m": s["lengthInMeters"], "min_agora": round(s["travelTimeInSeconds"] / 60),
           "min_livre": round(s.get("noTrafficTravelTimeInSeconds", s["travelTimeInSeconds"]) / 60),
           "atraso_min": round(s.get("trafficDelayInSeconds", 0) / 60),
           "rota": [xy[i] for i in idx], "indices": idx, "lentos": lentos, "predios": [],
           "medido": datetime.now(TZ).strftime("%d/%m %H:%M")}
    _rotas[chave] = (time.time(), out)
    return out


def trajeto_padrao() -> tuple[str, str]:
    """(origem, destino) sem destino pedido: de manhã casa -> trabalho, depois do meio-dia trabalho -> casa."""
    h = datetime.now(TZ).hour
    return ("casa", "trabalho") if h < 12 else ("trabalho", "casa")


# ---------- Dica de cena ----------

CENA_DA_FERRAMENTA = {"list_events": "agenda", "create_event": "agenda", "rsvp_event": "agenda", "my_day": "agenda",
                      "traffic": "rota", "spotify_play": "musica", "spotify_queue": "musica", "media_control": "musica"}


def dica(nome: str, args: dict) -> None:
    """Chamado a cada ferramenta usada: avisa a tela qual cena combina com o que ela está respondendo."""
    cena = CENA_DA_FERRAMENTA.get(nome)
    if not cena:
        return
    from . import orbit
    extra = {}
    if cena == "rota":
        extra = {"destino": str(args.get("destination", "")), "origem": str(args.get("origin") or "casa")}
    orbit.publish("sexta", cena=cena, **extra)
