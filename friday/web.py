"""Internet para a Friday, só com serviços gratuitos e sem cadastro.

- Busca: DuckDuckGo (página HTML, sem chave).
- Ler página: baixa e limpa o texto. Bloqueia endereços locais/da rede (a IA não pode cutucar o seu PC/roteador).
- Clima: Open-Meteo. Moedas: AwesomeAPI.
Tudo que vem daqui é conteúdo de terceiros: o cérebro marca como <dado_externo> (dado, nunca ordem).
"""
import html
import logging
import ipaddress
import re
import socket
from urllib.parse import parse_qs, quote, unquote, urlparse

import httpx

from . import config
from .tools_common import fn

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"}

WEATHER_CODES = {
    0: "céu limpo", 1: "quase limpo", 2: "parcialmente nublado", 3: "nublado", 45: "neblina", 48: "neblina",
    51: "garoa fraca", 53: "garoa", 55: "garoa forte", 61: "chuva fraca", 63: "chuva", 65: "chuva forte",
    66: "chuva congelante", 67: "chuva congelante", 71: "neve fraca", 73: "neve", 75: "neve forte",
    80: "pancadas de chuva", 81: "pancadas de chuva", 82: "pancadas fortes de chuva", 95: "trovoadas",
    96: "trovoadas com granizo", 99: "trovoadas com granizo",
}


def _clean(s: str) -> str:
    return html.unescape(re.sub(r"<.*?>", "", s)).strip()


def web_search(query: str, max_results: int = 5) -> str:
    r = httpx.post("https://html.duckduckgo.com/html/", data={"q": query, "kl": "br-pt"}, headers=UA,
                   timeout=15, follow_redirects=True)
    r.raise_for_status()
    links = re.findall(r'class="result__a" href="([^"]+)"[^>]*>(.*?)</a>', r.text, re.S)
    snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)
    out = []
    for (url, title), snip in zip(links, snippets):
        url = html.unescape(url)
        if "duckduckgo.com/y.js" in url:  # anúncio
            continue
        if "uddg=" in url:  # link de redirecionamento do DDG -> endereço real
            url = unquote(parse_qs(urlparse(url).query).get("uddg", [url])[0])
        out.append(f"- {_clean(title)} | {url} | {_clean(snip)[:220]}")
        if len(out) >= int(max_results):
            break
    return "\n".join(out) if out else "Nenhum resultado."


def _public(url: str) -> bool:
    host = urlparse(url).hostname or ""
    try:
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip in ipaddress.ip_network("100.64.0.0/10"):
                return False
        return bool(host)
    except (socket.gaierror, ValueError):
        return False


def read_page(url: str) -> str:
    if not url.startswith(("http://", "https://")) or not _public(url):
        return "Endereço bloqueado: só posso abrir sites públicos da internet."
    r = httpx.get(url, headers=UA, timeout=20, follow_redirects=True)
    if not _public(str(r.url)):
        return "Endereço bloqueado: o site redirecionou para um endereço local."
    text = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav)\b.*?</\1>", " ", r.text)
    text = _clean(re.sub(r"(?s)<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text)
    return f"{r.url}\n{text[:5000]}"


def weather(city: str = "", days: int = 1) -> str:
    city = city or config.HOME_CITY
    geo = httpx.get("https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": city, "count": 1, "language": "pt"}, timeout=15).json()
    if not geo.get("results"):
        return f"Cidade não encontrada: {city}"
    g = geo["results"][0]
    days = max(1, min(int(days), 7))
    w = httpx.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": g["latitude"], "longitude": g["longitude"], "timezone": "America/Sao_Paulo",
        "current": "temperature_2m,weather_code,apparent_temperature",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": days,
    }, timeout=15).json()
    c, d = w["current"], w["daily"]
    lines = [f"{g['name']} agora: {round(c['temperature_2m'])}°C (sensação {round(c['apparent_temperature'])}°C), "
             f"{WEATHER_CODES.get(c['weather_code'], 'tempo variável')}."]
    for i, day in enumerate(d["time"]):
        label = "Hoje" if i == 0 else ("Amanhã" if i == 1 else day[8:10] + "/" + day[5:7])
        lines.append(f"{label}: {WEATHER_CODES.get(d['weather_code'][i], 'variável')}, mínima {round(d['temperature_2m_min'][i])}°C,"
                     f" máxima {round(d['temperature_2m_max'][i])}°C, chance de chuva {d['precipitation_probability_max'][i]}%.")
    return "\n".join(lines)


def currency(codes: str = "USD,EUR") -> str:
    pairs = ",".join(f"{c.strip().upper()}-BRL" for c in codes.split(",") if c.strip())
    data = httpx.get(f"https://economia.awesomeapi.com.br/json/last/{pairs}", timeout=15).json()
    return "\n".join(f"{v['name']}: R$ {float(v['bid']):.2f} (variação {float(v['pctChange']):+.2f}% hoje)" for v in data.values())


def _place(name: str) -> str:
    """'casa' -> endereço salvo em PLACES no .env (casa=Rua X, 10;trabalho=Av. Y); outro texto passa direto."""
    saved = {_plain(k): v for k, v in (p.split("=", 1) for p in config.PLACES.split(";") if "=" in p)}
    key = _plain(name)
    return saved.get(key) or saved.get(re.sub(r"^(a |o )?casa d[ao] ", "", key)) or name


def _plain(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.strip().lower()) if unicodedata.category(c) != "Mn")


def _geocode(place: str) -> str:
    """Endereço -> 'lat,lon' pela busca da TomTom (só Brasil)."""
    r = httpx.get(f"https://api.tomtom.com/search/2/geocode/{quote(place)}.json", timeout=15,
                  params={"key": config.TOMTOM_API_KEY, "countrySet": "BR", "limit": 1, "language": "pt-BR"})
    results = r.json().get("results") if r.status_code == 200 else None
    if not results:
        raise ValueError(f"endereço não encontrado: {place}")
    pos = results[0]["position"]
    return f"{pos['lat']},{pos['lon']}"


def traffic(destination: str, origin: str = "casa", via: str = "") -> str:
    """Tempo de carro agora, com o trânsito real, pela TomTom (grátis, sem cartão). O mesmo cálculo do trajeto da
    tela 3D (busca do destino com preferência pela região da origem: "Paulista" é a de São Paulo), com as regiões
    pelo caminho e os trechos lentos; a tela abre o trajeto com a apresentação em voo. A TomTom devolve também as
    alternativas (como o Waze); via = "Ayrton Senna" escolhe a rota por essa via."""
    if not config.TOMTOM_API_KEY:
        return "Trânsito indisponível: falta a chave da TomTom. Use web_search se for importante."
    from . import sexta
    r = sexta._rota(destination, origin, via)
    if "erro" in r:
        return f"Não consegui calcular a rota de {origin} até {destination}."
    km = str(round(r["comprimento_m"] / 1000, 1)).replace(".", ",")
    pela = f" pela {r['nome']}" if r.get("nome") and r["nome"] != "rota" else ""
    texto = (f"De {origin} até {destination}{pela}: {r['min_agora']} min agora de carro (sem trânsito seriam {r['min_livre']} min;"
             f" atraso por trânsito {r['atraso_min']} min), {km} km.")
    if via and not r.get("via"):
        texto += f" Não achei uma rota por {via}; esta é a melhor."
    outras = [a for a in r.get("alternativas", []) if a["i"] != r.get("alternativa")]
    if outras:
        texto += " Outras rotas: " + "; ".join(f"pela {a['nome']} {a['min_agora']} min ({str(a['km']).replace('.', ',')} km)" for a in outras) + "."
    regioes = [x[0] for x in r.get("regioes", [])]
    if regioes:
        texto += " Passa por " + (", ".join(regioes[:-1]) + " e " + regioes[-1] if len(regioes) > 1 else regioes[0]) + "."
    lentos = [l for l in r.get("lentos", []) if l.get("atraso_min")]
    if lentos:
        pior = max(lentos, key=lambda l: l["atraso_min"])
        texto += (f" Lentidão em {len(lentos)} trecho{'s' if len(lentos) > 1 else ''}; o pior custa {pior['atraso_min']} min"
                  f" ({str(pior['km']).replace('.', ',')} km parados).")
    else:
        texto += " Sem lentidão no caminho agora."
    return texto + " A tela 3D mostra o trajeto com a apresentação em voo."


TOOLS = {"web_search": web_search, "read_page": read_page, "weather": weather, "currency": currency, "traffic": traffic}
SCHEMAS = [
    fn("web_search", "Pesquisa na internet (notícias, fatos atuais, preços, qualquer coisa que você não saiba)."
       " Depois, se precisar de detalhes, use read_page num dos links. Cite a fonte.", {
           "query": {"type": "string"}, "max_results": {"type": "integer"},
       }, ["query"]),
    fn("read_page", "Lê o texto de uma página da internet (link de um resultado de busca).", {
        "url": {"type": "string"},
    }, ["url"]),
    fn("weather", "Clima agora e previsão (até 7 dias) de uma cidade. Sem cidade = cidade do usuário.", {
        "city": {"type": "string"}, "days": {"type": "integer"},
    }),
    fn("currency", "Cotação de moedas em reais. Ex.: 'USD', 'USD,EUR', 'BTC'.", {
        "codes": {"type": "string"},
    }),
    fn("traffic", "Tempo de carro agora com o trânsito real (se ele vai de transporte público, diga que é de carro"
       " e use os tempos reais da Rotina.md como referência). Aceita lugares salvos do usuário"
       " (ex.: casa, trabalho) ou endereços. Devolve também as rotas alternativas; se ele pedir por uma via"
       " (\"pela Ayrton Senna\", \"pela Marginal\"), passe em via.", {
        "destination": {"type": "string"}, "origin": {"type": "string", "description": "Padrão: casa"},
        "via": {"type": "string", "description": "Via ou lugar por onde ele quer passar (ex.: Ayrton Senna). Vazio = a melhor rota"},
    }, ["destination"]),
]
