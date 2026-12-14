"""Trajeto de carro com o trânsito de agora (TomTom) e a última posição do celular.

rota() é o que a ferramenta de trânsito usa: tempo agora e sem trânsito, atraso, vias principais, trechos lentos e
as alternativas (como o Waze). A posição do celular chega pelo app do celular (OwnTracks ou Atalho).
"""
import logging
import math
import re
import time
import unicodedata
from urllib.parse import quote

import httpx

from . import config

log = logging.getLogger("friday.trajeto")


def _sem_acento(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


_rotas: dict = {}  # (origem, destino[, via]) -> (quando, [rotas montadas: principal e alternativas])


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


def rota(destino: str, origem: str, via: str = "", alternativa: int = 0) -> dict:
    """Rota de carro com trânsito agora: {origem, destino, comprimento_m, min_agora, min_livre, atraso_min,
    lentos:[{atraso_min, km}], nome (vias principais), alternativas:[{i, nome, min_agora, km, atraso_min}],
    alternativa (índice da escolhida), via}.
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
            log.warning("Trajeto falhou: %s", e)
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


def _via_curta(v: str) -> str:
    """'Rodovia Ayrton Senna da Silva' -> 'Rod. Ayrton Senna'; 'Avenida Marginal Tietê Pista Central' -> 'Marginal Tietê'."""
    v = re.sub(r"\s+Pista\s+(Central|Expressa|Local)$|\s+-\s+.*$|\s+da Silva$", "", v.strip(), flags=re.I)
    v = re.sub(r"^(Avenida|Av\.?)\s+(Marginal)", r"\2", v, flags=re.I)
    return re.sub(r"^(Avenida)\b\.?", "Av.", re.sub(r"^(Rodovia)\b\.?", "Rod.", v, flags=re.I), flags=re.I)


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


def _montar_rota(rt: dict, origem: str, destino: str) -> dict:
    """Uma rota da TomTom resumida: tempos, vias principais e trechos lentos (ver rota)."""
    pts = [(p["latitude"], p["longitude"]) for leg in rt["legs"] for p in leg["points"]]
    lat0 = pts[0][0]
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    cum = [0.0]  # metros percorridos até cada ponto: dá o tamanho de cada trecho lento
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.hypot((pts[i][1] - pts[i - 1][1]) * kx, (pts[i][0] - pts[i - 1][0]) * ky))
    s = rt["summary"]
    lentos = [{"atraso_min": round((sec.get("delayInSeconds") or 0) / 60),
               "km": round((cum[min(sec["endPointIndex"], len(cum) - 1)] - cum[sec["startPointIndex"]]) / 1000, 1)}
              for sec in rt.get("sections", [])
              if sec.get("sectionType") == "TRAFFIC" and (sec.get("simpleCategory") in ("JAM", "ROAD_WORK", "ROAD_CLOSURE")
                                                          or (sec.get("delayInSeconds") or 0) > 60)]
    vias = _vias_da_rota(rt)
    return {"origem": origem, "destino": destino, "comprimento_m": s["lengthInMeters"],
            "min_agora": round(s["travelTimeInSeconds"] / 60),
            "min_livre": round(s.get("noTrafficTravelTimeInSeconds", s["travelTimeInSeconds"]) / 60),
            "atraso_min": round(s.get("trafficDelayInSeconds", 0) / 60), "lentos": lentos,
            "vias": vias[:6], "nome": " e ".join(_via_curta(v) for v in vias[:2]) or "rota",
            "curto": _via_curta(vias[0]) if vias else "rota"}
