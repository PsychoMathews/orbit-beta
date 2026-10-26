"""Mapa 3D do trajeto (tela 3D do Orbit): prédios, ruas, rios e bairros da Overture Maps em volta da rota.

Baixar da Overture leva minutos (o DuckDB lê os arquivos públicos no S3), então tudo vira um cache local em
ladrilhos de ~2 km, guardado fora do OneDrive (%LOCALAPPDATA%/Friday/mapa). Só se baixa a faixa em volta do
trajeto e das pontas; a primeira vez num caminho novo leva alguns minutos (em segundo plano) e depois é instantâneo.
Sem o pacote duckdb (instalador dos testers), o trajeto continua funcionando, só sem a maquete.
"""
import json
import logging
import math
import os
import threading
import time
from pathlib import Path

log = logging.getLogger("friday.mapa")

BASE = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Friday" / "mapa"
REL = "s3://overturemaps-us-west-2/release/2026-10-21.0"
T = 0.02  # tamanho do ladrilho em graus (~2,2 km em São Paulo)
NIVEL = {"motorway": 3, "trunk": 3, "primary": 2, "secondary": 2, "tertiary": 1}
FORA = ("footway", "cycleway", "path", "steps", "track", "bridleway", "service", "unknown", "pedestrian")

_trava = threading.Lock()
_baixando: set = set()


def disponivel() -> bool:
    try:
        import duckdb  # noqa: F401
        return True
    except ImportError:
        return False


def _arq(k: tuple) -> Path:
    return BASE / f"{k[0]}_{k[1]}.json"


def _chave(la: float, lo: float) -> tuple:
    return (math.floor(la / T), math.floor(lo / T))


def ladrilhos(pts: list, faixa_m: float = 700, pontas_m: float = 1500) -> list:
    """Ladrilhos (em ordem ao longo da rota) que cobrem a faixa em volta do trajeto e um raio maior nas pontas."""
    vistos, ordem = set(), []
    def cobrir(la, lo, r):
        dla, dlo = r / 110540, r / (111320 * math.cos(math.radians(la)))
        for a in (la - dla, la, la + dla):
            for b in (lo - dlo, lo, lo + dlo):
                k = _chave(a, b)
                if k not in vistos:
                    vistos.add(k); ordem.append(k)
    for i, (la, lo) in enumerate(pts):
        r = pontas_m if i in (0, len(pts) - 1) else faixa_m
        cobrir(la, lo, r)
    return ordem


def faltando(ks: list) -> list:
    return [k for k in ks if not _arq(k).exists()]


def _coords(gj: str) -> list:
    g = json.loads(gj)
    c = g["coordinates"]
    return {"Polygon": lambda: [c[0]], "MultiPolygon": lambda: [p[0] for p in c], "LineString": lambda: [c],
            "MultiLineString": lambda: c}.get(g["type"], lambda: [])()


def _baixar_bloco(ks: list) -> None:
    """Uma consulta por tipo de dado à Overture para todos os ladrilhos; reparte o resultado e grava um arquivo por ladrilho."""
    import duckdb
    la0 = min(k[0] for k in ks) * T; la1 = (max(k[0] for k in ks) + 1) * T
    lo0 = min(k[1] for k in ks) * T; lo1 = (max(k[1] for k in ks) + 1) * T
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET enable_progress_bar=false;")
    # o retângulo todo deixa o DuckDB pular os arquivos de fora; a lista de ladrilhos tira o que não é da faixa
    pedacos = " OR ".join(f"(bbox.ymin >= {a * T} AND bbox.ymin < {(a + 1) * T} AND bbox.xmin >= {b * T} AND bbox.xmin < {(b + 1) * T})" for a, b in ks)
    retangulo = f"bbox.xmin > {lo0} AND bbox.xmax < {lo1} AND bbox.ymin > {la0} AND bbox.ymax < {la1}"
    caixa = f"{retangulo} AND ({pedacos})"   # rios e bairros são poucos: só o retângulo (a lista atrapalha o DuckDB a pular arquivos)
    ler = lambda tema: f"read_parquet('{REL}/{tema}/*', hive_partitioning=1)"
    dados = {k: {"predios": [], "ruas": [], "agua": [], "bairros": []} for k in ks}
    def guardar(tipo, la, lo, item):
        k = _chave(la, lo)
        if k in dados:
            dados[k][tipo].append(item)
    t = tempos = time.time()
    marca = lambda nome: log.info("Mapa: %s em %.0f s", nome, time.time() - tempos)
    for h, nf, gj in con.execute(f"SELECT height, num_floors, ST_AsGeoJSON(geometry) FROM {ler('theme=buildings/type=building')} WHERE {caixa}").fetchall():
        for anel in _coords(gj):
            if len(anel) < 4:
                continue
            p = anel[:-1]
            if len(p) > 8:
                p = p[::math.ceil(len(p) / 8)]
            alt = h or (nf * 3.1 if nf else 0)
            guardar("predios", p[0][1], p[0][0], {"p": [[round(lo, 6), round(la, 6)] for lo, la in p], "h": round(alt) if alt else 0})
    marca("prédios")
    for cls, gj in con.execute(f"SELECT class, ST_AsGeoJSON(geometry) FROM {ler('theme=transportation/type=segment')} WHERE subtype = 'road' AND {caixa}").fetchall():
        if cls in FORA:
            continue
        for linha in _coords(gj):
            guardar("ruas", linha[0][1], linha[0][0], [NIVEL.get(cls, 0), [[round(lo, 6), round(la, 6)] for lo, la in linha]])
    marca("ruas")
    for (gj,) in con.execute(f"SELECT ST_AsGeoJSON(geometry) FROM {ler('theme=base/type=water')} WHERE subtype IN ('river', 'canal', 'stream', 'lake', 'reservoir') AND {retangulo}").fetchall():
        for linha in _coords(gj):
            guardar("agua", linha[0][1], linha[0][0], [[round(lo, 6), round(la, 6)] for lo, la in linha])
    marca("água")
    for nm, sub, gj in con.execute(f"SELECT names.primary, subtype, ST_AsGeoJSON(geometry) FROM {ler('theme=divisions/type=division')} WHERE subtype IN ('neighborhood', 'macrohood') AND {retangulo}").fetchall():
        g = json.loads(gj)
        if g["type"] == "Point" and nm:
            guardar("bairros", g["coordinates"][1], g["coordinates"][0], [nm, round(g["coordinates"][0], 6), round(g["coordinates"][1], 6), 1 if sub == "macrohood" else 0])
    marca("bairros")
    BASE.mkdir(parents=True, exist_ok=True)
    for k, d in dados.items():
        _arq(k).write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8")
    log.info("Mapa: %d ladrilhos baixados em %.0f s (%d prédios)", len(ks), time.time() - t, sum(len(d["predios"]) for d in dados.values()))


def baixar(ks: list, pronto=None, bloco: int = 0) -> bool:
    """Baixa em segundo plano os ladrilhos que faltam. pronto(): chamado ao terminar.
    False se não dá (sem duckdb) ou se já estão sendo baixados."""
    falta = [k for k in faltando(ks) if k not in _baixando]
    if not falta or not disponivel():
        return False
    _baixando.update(falta)
    def trabalho():
        try:
            with _trava:   # um download por vez (a Overture é lenta; dois juntos só disputam a rede)
                resto = sorted(k for k in falta if not _arq(k).exists())
                passo = bloco or len(resto) or 1   # bloco > 0: em partes (a zona aparece aos poucos), avisando a cada parte
                for i in range(0, len(resto), passo):
                    _baixar_bloco(resto[i:i + passo])
                    if bloco and pronto and i + passo < len(resto):
                        pronto()
        except Exception:
            log.exception("Mapa: download da Overture falhou")
        finally:
            _baixando.difference_update(falta)
        if pronto:
            pronto()
    threading.Thread(target=trabalho, daemon=True, name="mapa").start()
    return True


# ---------- A cidade inteira (vias principais, rios e bairros), para o mapa do trânsito ----------

CIDADE = (-23.80, -46.83, -23.36, -46.36)   # São Paulo (lat0, lon0, lat1, lon1)
_cidade_baixando = threading.Event()


def _arq_cidade() -> Path:
    return BASE / "cidade_sp.json"


def cidade() -> dict | None:
    """Vias principais (via expressa, tronco, primária e secundária), rios e bairros de SP em lon/lat, ou None se
    ainda não foi baixado."""
    try:
        return json.loads(_arq_cidade().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def baixar_cidade(pronto=None) -> bool:
    """Baixa uma vez (alguns minutos, em segundo plano) a base da cidade para o mapa do trânsito."""
    if cidade() is not None or _cidade_baixando.is_set() or not disponivel():
        return False
    _cidade_baixando.set()
    def trabalho():
        try:
            import duckdb
            la0, lo0, la1, lo1 = CIDADE
            con = duckdb.connect()
            con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET enable_progress_bar=false;")
            caixa = f"bbox.xmin > {lo0} AND bbox.xmax < {lo1} AND bbox.ymin > {la0} AND bbox.ymax < {la1}"
            ler = lambda tema: f"read_parquet('{REL}/{tema}/*', hive_partitioning=1)"
            t = time.time()
            vias = []
            for cls, gj in con.execute(f"SELECT class, ST_AsGeoJSON(geometry) FROM {ler('theme=transportation/type=segment')} WHERE subtype = 'road' AND class IN ('motorway', 'trunk', 'primary', 'secondary') AND {caixa}").fetchall():
                for linha in _coords(gj):
                    vias.append([NIVEL.get(cls, 1), [[round(lo, 5), round(la, 5)] for lo, la in linha]])
            agua = [[[round(lo, 5), round(la, 5)] for lo, la in linha] for (gj,) in con.execute(
                f"SELECT ST_AsGeoJSON(geometry) FROM {ler('theme=base/type=water')} WHERE subtype IN ('river', 'canal', 'lake', 'reservoir') AND {caixa}").fetchall() for linha in _coords(gj)]
            bairros = []
            for nm, gj in con.execute(f"SELECT names.primary, ST_AsGeoJSON(geometry) FROM {ler('theme=divisions/type=division')} WHERE subtype = 'macrohood' AND {caixa}").fetchall():
                g = json.loads(gj)
                if g["type"] == "Point" and nm:
                    bairros.append([nm, round(g["coordinates"][0], 5), round(g["coordinates"][1], 5)])
            BASE.mkdir(parents=True, exist_ok=True)
            _arq_cidade().write_text(json.dumps({"vias": vias, "agua": agua, "bairros": bairros}, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
            log.info("Mapa: cidade baixada em %.0f s (%d vias, %d bairros)", time.time() - t, len(vias), len(bairros))
        except Exception:
            log.exception("Mapa: download da cidade falhou")
        finally:
            _cidade_baixando.clear()
        if pronto:
            pronto()
    threading.Thread(target=trabalho, daemon=True, name="mapa-cidade").start()
    return True


# ---------- Maquete da cidade inteira (quarteirões de 100 m com a altura média), para o 3D de longe ----------

CELULA = 100
_massa_baixando = threading.Event()


def _arq_massa() -> Path:
    return BASE / "cidade_massa.json"


def massa() -> list | None:
    """[[x, z, altura média, ocupação 0..1, maior altura], ...] em metros a partir da Sé, ou None se ainda não existe."""
    try:
        return json.loads(_arq_massa().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def calcular_massa(caixa_lalo: tuple = CIDADE) -> list:
    """Uma consulta à Overture que já soma os prédios por quarteirão (área construída e altura ponderada): traz
    poucos dados mesmo para a cidade inteira (não baixa a forma de cada prédio)."""
    import duckdb
    la0, lo0, la1, lo1 = caixa_lalo
    sla, slo = -23.5505, -46.6333
    kx, ky = 111320 * math.cos(math.radians(sla)), 110540
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET enable_progress_bar=false;")
    q = f"""
      WITH b AS (
        SELECT ((bbox.xmin + bbox.xmax) / 2 - ({slo})) * {kx} AS x, -((bbox.ymin + bbox.ymax) / 2 - ({sla})) * {ky} AS z,
               ST_Area(geometry) * {kx} * {ky} AS area, COALESCE(height, num_floors * 3.1, 7) AS h
        FROM read_parquet('{REL}/theme=buildings/type=building/*', hive_partitioning=1)
        WHERE bbox.xmin > {lo0} AND bbox.xmax < {lo1} AND bbox.ymin > {la0} AND bbox.ymax < {la1})
      SELECT CAST(floor(x / {CELULA}) AS INT) i, CAST(floor(z / {CELULA}) AS INT) j, sum(area), sum(area * h), max(h)
      FROM b GROUP BY i, j HAVING sum(area) > 150"""
    out = []
    for i, j, area, ah, hmax in con.execute(q).fetchall():
        out.append([i * CELULA + CELULA // 2, j * CELULA + CELULA // 2, round(ah / area, 1), round(min(1.0, area / CELULA ** 2), 2), round(hmax)])
    return out


def massa_em_andamento() -> bool:
    """Alguém (este processo ou outro, como um download avulso) está montando a maquete agora?"""
    trava = BASE / "cidade_massa.baixando"
    return _massa_baixando.is_set() or (trava.exists() and time.time() - trava.stat().st_mtime < 2 * 3600)


def baixar_massa(pronto=None) -> bool:
    if massa() is not None or massa_em_andamento() or not disponivel():
        return False
    _massa_baixando.set()
    BASE.mkdir(parents=True, exist_ok=True)
    (BASE / "cidade_massa.baixando").write_text("", encoding="utf-8")   # trava entre processos
    def trabalho():
        try:
            t = time.time()
            m = calcular_massa()
            BASE.mkdir(parents=True, exist_ok=True)
            _arq_massa().write_text(json.dumps(m, separators=(",", ":")), encoding="utf-8")
            log.info("Mapa: maquete da cidade em %.0f s (%d quarteirões)", time.time() - t, len(m))
        except Exception:
            log.exception("Mapa: maquete da cidade falhou")
        finally:
            _massa_baixando.clear()
            (BASE / "cidade_massa.baixando").unlink(missing_ok=True)
        if pronto:
            pronto()
    threading.Thread(target=trabalho, daemon=True, name="mapa-massa").start()
    return True


# ---------- vias principais com nome (menu "Vias" do mapa da cidade) ----------

def _arq_vias():
    return BASE / "vias_sp.json"


def vias() -> dict | None:
    """{nome: [[nivel, [[lon, lat], ...]], ...]} das vias grandes da cidade (motorway, trunk, primary) com nome."""
    try:
        return json.loads(_arq_vias().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


_vias_baixando = threading.Event()


def baixar_vias(pronto=None) -> bool:
    """Uma consulta à Overture (alguns minutos) com os nomes das vias principais de SP; grava vias_sp.json."""
    if vias() is not None or _vias_baixando.is_set() or not disponivel():
        return False
    _vias_baixando.set()
    def trabalho():
        try:
            import duckdb
            t = time.time()
            la0, lo0, la1, lo1 = CIDADE
            con = duckdb.connect()
            con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET enable_progress_bar=false;")
            caixa = f"bbox.xmin > {lo0} AND bbox.xmax < {lo1} AND bbox.ymin > {la0} AND bbox.ymax < {la1}"
            por_nome: dict = {}
            for nm, cls, gj in con.execute(f"SELECT names.primary, class, ST_AsGeoJSON(geometry) FROM read_parquet('{REL}/theme=transportation/type=segment/*', hive_partitioning=1)"
                                           f" WHERE subtype = 'road' AND class IN ('motorway', 'trunk', 'primary') AND names.primary IS NOT NULL AND {caixa}").fetchall():
                for linha in _coords(gj):
                    por_nome.setdefault(nm, []).append([NIVEL.get(cls, 1), [[round(lo, 5), round(la, 5)] for lo, la in linha]])
            BASE.mkdir(parents=True, exist_ok=True)
            _arq_vias().write_text(json.dumps(por_nome, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
            log.info("Mapa: vias com nome baixadas em %.0f s (%d nomes)", time.time() - t, len(por_nome))
            if pronto:
                pronto()
        except Exception:
            log.exception("Mapa: download das vias falhou")
        finally:
            _vias_baixando.clear()
    threading.Thread(target=trabalho, daemon=True, name="mapa-vias").start()
    return True


def montar(ks: list, lat0: float, lon0: float, rota_xy: list, mesa: list, leve: bool = False) -> dict:
    """Junta os ladrilhos já baixados no formato do tabuleiro (metros locais, origem em lat0/lon0, z para o sul):
    prédios mais perto da rota primeiro (até um limite), ruas (as pequenas só perto da rota), água e bairros."""
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    xy = lambda lo, la: (round((lo - lon0) * kx), round(-(la - lat0) * ky))
    x0, z0, x1, z1 = mesa
    dentro = lambda x, z: x0 <= x <= x1 and z0 <= z <= z1
    # distância até a rota por uma grade de células de 800 m: cada prédio só confere os pontos da rota da vizinhança
    # (medir contra a rota toda, com 400 mil prédios no caminho casa-trabalho, levava ~30 s)
    C = 800
    grade: dict = {}
    for a, b in rota_xy:
        grade.setdefault((a // C, b // C), []).append((a, b))
    def perto(x, z):
        cx, cz, melhor = x // C, z // C, 1e9
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for a, b in grade.get((cx + i, cz + j), ()):
                    d = abs(x - a) + abs(z - b)
                    if d < melhor:
                        melhor = d
        return melhor
    predios, ruas, agua, bairros = [], [], [], []
    for k in ks:
        try:
            d = json.loads(_arq(k).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for b in d["predios"]:
            p = [xy(lo, la) for lo, la in b["p"]]
            if dentro(*p[0]):
                predios.append((perto(*p[0]), {"p": [list(q) for q in p], "h": b["h"]}))
        for nivel, linha in d["ruas"]:
            l = [list(xy(lo, la)) for lo, la in linha]
            if nivel >= 2 or perto(*l[0]) < 900:
                ruas.append([nivel, l])
        agua += [[list(xy(lo, la)) for lo, la in linha] for linha in d["agua"]]
        bairros += [[nm, *xy(lo, la), macro] for nm, lo, la, macro in d["bairros"]]
    predios.sort(key=lambda t: t[0])
    limite = 12000 if leve else 45000
    return {"predios": [b for _, b in predios[:limite]], "ruas": ruas, "agua": agua, "bairros": bairros}
