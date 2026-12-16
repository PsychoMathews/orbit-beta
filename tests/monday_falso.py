"""Um Monday de mentira, do tamanho que o Orbit usa: responde às consultas de `friday/monday.py` a partir de dados
na memória. Serve aos testes e, rodado como servidor (`python -m tests.monday_falso [porta]`), a conferir a aba na
tela sem tocar no Monday de verdade (`ORBIT_MONDAY_URL=http://127.0.0.1:<porta>`).
"""
from __future__ import annotations

import base64
import json
import re

CORES = {"american_gray": "#808080", "egg_yolk": "#ffcb00", "bright_blue": "#579bfc", "sofia_pink": "#ff158a",
         "purple": "#a25ddc", "working_orange": "#fdab3d", "dark_purple": "#784bd1", "chili_blue": "#66ccff",
         "stuck_red": "#e2445c", "done_green": "#00c875"}


def _status(rotulos: dict, fins=(), cores=None) -> str:
    cores = cores or {}
    return json.dumps({"labels": {str(i): n for i, n in rotulos.items()}, "done_colors": list(fins),
                       "labels_colors": {str(i): {"color": cores.get(i, "#579bfc")} for i in rotulos}})


def _jwt(pessoa: int) -> str:
    """Um token com o formato dos do Monday (três pedaços, com os campos de lá), para testar a captura da área de
    transferência. A assinatura é de mentira."""
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d, separators=(",", ":")).encode()).decode().rstrip("=")
    return ".".join([b64({"alg": "HS256"}), b64({"tid": 1000 + pessoa, "aai": 11, "uid": pessoa, "iad": "2030-01-01T00:00:00.000Z",
                                                   "per": "me:write", "actid": 1, "rgn": "teste"}),
                     "assinatura-de-mentira-do-orbit-%04d" % pessoa])


class Falso:
    TOKEN = "token-de-teste-do-orbit-0001"       # a pessoa 1
    TOKEN2 = "token-de-teste-do-orbit-0002"      # a pessoa 2
    TOKEN_COPIADO = _jwt(1)                       # a pessoa 1, no formato que a pessoa copia do Monday
    TOKEN2_COPIADO = _jwt(2)
    CONTA = "exemplo"

    def __init__(self):
        self.usuarios = {"1": "Ana Editora", "2": "Beto Colorista", "3": "Caio Atendimento", "9": "edicao ilha"}
        self.tokens = {self.TOKEN: "1", self.TOKEN2: "2", self.TOKEN_COPIADO: "1", self.TOKEN2_COPIADO: "2"}
        self.equipes = [{"id": "t1", "name": "Atendimento", "users": ["3"]}]
        self.pode_privado = True   # False: plano sem quadro privado (o Standard do Monday)
        self.pode_compartilhavel = True
        self.pode_convidar = True   # falso: o Monday recusa incluir gente no quadro (quem pede não é dono)
        self.proximo = 5000
        self.chamadas = []  # nomes das operações, na ordem (os testes contam as escritas)
        self.falhar_etapa_nova = False
        self.quadros = {"100": {
            "name": "Jobs (geral)", "url": "https://exemplo.monday.com/boards/100", "hierarchy_type": "multi_level",
            "workspace_id": "7", "groups": [{"id": "g_banco", "title": "Banco Azul"}, {"id": "g_loja", "title": "Loja Sol"}],
            "columns": [
                {"id": "name", "title": "Elemento", "type": "name", "settings_str": "{}"},
                {"id": "st", "title": "Status", "type": "status", "settings_str": _status(
                    {0: "Fila", 1: "Em validação", 2: "Aguardando cliente", 3: "Editar/ Ajustar", 4: "Revisão interna",
                     6: "Aprovado", 7: "Em andamento", 8: "Link disponível", 9: "Stand by", 10: "Editar", 11: "Ajustar",
                     101: "Finalizado"},
                    fins=[101], cores={0: "#ffadad", 1: "#fdab3d", 3: "#007eb5", 4: "#a25ddc", 6: "#00c875", 7: "#579bfc",
                                       8: "#66ccff", 10: "#ffcb00", 11: "#e2445c", 101: "#9cd326"})},
                {"id": "atend", "title": "Atendimento", "type": "people", "settings_str": "{}"},
                {"id": "pos", "title": "Pós", "type": "people", "settings_str": "{}"},
                {"id": "prazo", "title": "Deadline", "type": "timeline", "settings_str": "{}"},
                {"id": "prox", "title": "Próxima versão", "type": "date", "settings_str": "{}"},
                {"id": "link", "title": "Link da entrega", "type": "link", "settings_str": "{}"},
            ],
            "itens": [
                {"id": "10", "name": "Endomarketing", "parent": None, "group": "g_banco", "v": {}},
                {"id": "11", "name": "Série Estágio", "parent": "10", "group": "g_banco", "v": {}},
                {"id": "12", "name": "vídeo 1 - Abertura", "parent": "11", "group": "g_banco",
                 "v": {"st": 7, "pos": ["1"], "prazo": ("2030-01-03", "2030-01-11")}},
                {"id": "13", "name": "vídeo 2 - Depoimentos", "parent": "11", "group": "g_banco",
                 "v": {"st": 0, "pos": ["2"], "prazo": ("2030-01-03", "2030-01-20"), "prox": "2030-01-15"}},
                {"id": "14", "name": "vídeo 0 - Teaser", "parent": "11", "group": "g_banco", "v": {"st": 101, "pos": ["1"]}},
                {"id": "20", "name": "Institucional 2030", "parent": None, "group": "g_loja",
                 "v": {"st": 3, "pos": ["1", "2"], "prazo": ("2029-12-01", "2029-12-10")}},
                {"id": "21", "name": "Reels de verão", "parent": None, "group": "g_loja", "v": {"st": 0, "pos": ["9"]}},
                {"id": "22", "name": "Campanha antiga", "parent": None, "group": "g_loja", "v": {"st": 101, "pos": ["2"]}},
                {"id": "30", "name": "Evento", "parent": None, "group": "g_loja", "v": {}},
                {"id": "31", "name": "Aftermovie", "parent": "30", "group": "g_loja", "v": {"st": 101, "pos": ["1"]}},
            ]}}

    # ----- leitura -----
    def _filhos(self, quadro, item_id):
        return [i for i in quadro["itens"] if i["parent"] == item_id]

    def _folhas(self, quadro, item):
        filhos = self._filhos(quadro, item["id"])
        if not filhos:
            return [item]
        return [f for filho in filhos for f in self._folhas(quadro, filho)]

    def _bateria(self, quadro, item, coluna):
        contas = {}
        for folha in self._folhas(quadro, item):
            if coluna in folha["v"]:
                contas[str(folha["v"][coluna])] = contas.get(str(folha["v"][coluna]), 0) + 1
        return [{"key": k, "count": n} for k, n in contas.items()]

    def _pai(self, quadro, item_id):
        if item_id is None:
            return None
        pai = next(i for i in quadro["itens"] if i["id"] == item_id)
        return {"id": pai["id"], "name": pai["name"], "parent_item": self._pai(quadro, pai["parent"])}

    def _item(self, numero, quadro, item, colunas):
        niveis = quadro["hierarchy_type"] == "multi_level"
        valores = []
        for c in quadro["columns"]:
            if c["id"] not in colunas:
                continue
            bruto = item["v"].get(c["id"])
            v = {"id": c["id"], "text": ""}
            if c["type"] == "status":
                if niveis:
                    v["battery_value"] = self._bateria(quadro, item, c["id"])
                else:
                    v["index"] = bruto
            elif c["type"] == "people":
                v["persons_and_teams"] = [{"id": p, "kind": "person"} for p in bruto or []]
            elif c["type"] == "timeline":
                v["from"], v["to"] = (f"{bruto[0]}T00:00:00+00:00", f"{bruto[1]}T00:00:00+00:00") if bruto else (None, None)
            elif c["type"] == "date":
                v["date"] = bruto or ""
            elif c["type"] == "link":
                v["url"] = (bruto or {}).get("url") or ""
            else:
                v["text"] = bruto or ""
            valores.append(v)
        grupo = next((g for g in quadro["groups"] if g["id"] == item["group"]), None)
        return {"id": item["id"], "name": item["name"], "url": f"{quadro['url']}/pulses/{item['id']}",
                "updated_at": "2030-01-01T12:00:00Z", "group": grupo, "parent_item": self._pai(quadro, item["parent"]),
                "column_values": valores}

    def _itens(self, numero, colunas, filtro):
        quadro = self.quadros[numero]
        saida = []
        for item in quadro["itens"]:
            passa = True
            for regra in (filtro or {}).get("rules") or []:
                assert regra["operator"] == "not_any_of"
                chaves = {b["key"] for b in self._bateria(quadro, item, regra["column_id"])}
                if chaves and chaves <= {str(x) for x in regra["compare_value"]}:
                    passa = False
            if passa:
                saida.append(self._item(numero, quadro, item, colunas or []))
        return saida

    # ----- escrita -----
    def _novo(self) -> str:
        self.proximo += 1
        return str(self.proximo)

    def _gravar(self, quadro, item, valores: dict):
        for coluna_id, valor in valores.items():
            coluna = next(c for c in quadro["columns"] if c["id"] == coluna_id)
            if coluna["type"] == "status":
                rotulos = json.loads(coluna["settings_str"])["labels"]
                indice = next((int(i) for i, n in rotulos.items() if n == valor["label"]), None)
                if indice is None:
                    raise ValueError(f"etiqueta inexistente: {valor['label']}")
                item["v"][coluna_id] = indice
            elif coluna["type"] == "people":
                item["v"][coluna_id] = [str(p["id"]) for p in valor["personsAndTeams"]]
            else:
                item["v"][coluna_id] = valor

    def responder(self, consulta: str, variaveis: dict, token: str) -> dict:
        nome = re.match(r"\s*(?:query|mutation)\s+(\w+)", consulta).group(1)
        self.chamadas.append(nome)
        if token not in self.tokens:
            return {"errors": [{"message": "Not Authenticated"}]}
        eu = self.tokens[token]
        v = variaveis or {}
        if nome == "OrbitEu":
            return {"data": {"me": {"id": eu, "name": self.usuarios[eu], "account": {"slug": self.CONTA}}}}
        if nome == "OrbitEquipes":
            return {"data": {"teams": [{"id": t["id"], "name": t["name"], "users": [{"id": u, "name": self.usuarios[u]} for u in t["users"]]}
                                       for t in self.equipes]}}
        if nome == "OrbitQuadros":
            if v.get("pagina", 1) > 1:
                return {"data": {"boards": []}}
            lista = [{"id": n, "name": q["name"], "type": "board", "board_kind": "private" if q.get("privado") else "public",
                      "workspace": {"name": "Produção"}} for n, q in self.quadros.items()
                     if not q.get("privado") or eu in q["membros"]]
            # o que a conta também devolve e não é quadro de trabalho
            lista += [{"id": "9001", "name": "Subelementos de Jobs (geral)", "type": "sub_items_board", "board_kind": "public", "workspace": None},
                      {"id": "9002", "name": "Roteiro dos jobs", "type": "document", "board_kind": "public", "workspace": None}]
            return {"data": {"boards": lista}}
        if nome == "OrbitMembros":
            q = self.quadros.get(str(v["id"]))
            if not q or (q.get("privado") and eu not in q["membros"]):
                return {"data": {"boards": []}}
            return {"data": {"boards": [{"board_kind": "private" if q.get("privado") else "public",
                                         "owners": [{"id": i} for i in sorted(q.get("membros") or [])][:1],
                                         "subscribers": [{"id": i} for i in sorted(q.get("membros") or [])]}]}}
        if nome == "OrbitUsuarios":
            return {"data": {"users": [{"id": i, "name": n} for i, n in self.usuarios.items()]}}
        if nome in ("OrbitQuadro", "OrbitPasta"):
            q = self.quadros.get(str(v["id"]))
            if not q or (q.get("privado") and eu not in q["membros"]):
                return {"data": {"boards": []}}
            return {"data": {"boards": [{"id": str(v["id"]), "name": q["name"], "url": q["url"],
                                         "hierarchy_type": q["hierarchy_type"], "workspace_id": q["workspace_id"],
                                         "columns": q["columns"], "groups": q["groups"]}]}}
        if nome == "OrbitItens":
            niveis = self.quadros[str(v["id"])]["hierarchy_type"] == "multi_level"
            assert ("allItems" in consulta) == niveis and ("CALCULATED" in consulta) == niveis
            return {"data": {"boards": [{"items_page": {"cursor": None, "items": self._itens(str(v["id"]), v.get("colunas"), v.get("filtro"))}}]}}
        if nome == "OrbitMais":
            return {"data": {"next_items_page": {"cursor": None, "items": []}}}
        if nome == "OrbitCriarQuadro":
            if (v["tipo"] == "private" and not self.pode_privado) or (v["tipo"] == "share" and not self.pode_compartilhavel):
                return {"errors": [{"message": "User unauthorized to perform action"}]}
            assert v["tipo"] in ("private", "share"), v["tipo"]
            numero = self._novo()
            self.quadros[numero] = {"name": v["nome"], "url": f"https://exemplo.monday.com/boards/{numero}", "hierarchy_type": None,
                                    "workspace_id": v.get("pasta"), "privado": True, "tipo": v["tipo"], "membros": {eu}, "groups": [],
                                    "columns": [{"id": "name", "title": "Name", "type": "name", "settings_str": "{}"}], "itens": []}
            return {"data": {"create_board": {"id": numero}}}
        q = self.quadros[str(v["quadro"])]
        if nome == "OrbitIncluir":
            if not self.pode_convidar:
                return {"errors": [{"message": "User unauthorized to perform action"}]}
            q["membros"] |= {str(i) for i in v["pessoas"]}
            return {"data": {"add_users_to_board": [{"id": str(i)} for i in v["pessoas"]]}}
        if nome == "OrbitCriarEtapa":
            if self.falhar_etapa_nova:
                return {"errors": [{"message": "Cannot query field create_status_column"}]}
            rotulos = {e["index"]: e["label"] for e in v["etiquetas"]}
            ajustes = _status(rotulos, fins=[e["index"] for e in v["etiquetas"] if e.get("is_done")],
                              cores={e["index"]: CORES[e["color"]] for e in v["etiquetas"]})
            q["columns"].append({"id": "etapa_x", "title": v["titulo"], "type": "status", "settings_str": ajustes})
            return {"data": {"create_status_column": {"id": "etapa_x"}}}
        if nome == "OrbitCriarColuna":
            ident = f"c{len(q['columns'])}"
            ajustes = "{}"
            if v["tipo"] == "status":
                ajustes = _status({int(i): n for i, n in json.loads(v["padrao"])["labels"].items()})
            q["columns"].append({"id": ident, "title": v["titulo"], "type": v["tipo"], "settings_str": ajustes})
            return {"data": {"create_column": {"id": ident}}}
        if nome == "OrbitCriarGrupo":
            q["groups"].append({"id": "g_novo", "title": v["nome"]})
            return {"data": {"create_group": {"id": "g_novo"}}}
        if nome == "OrbitCriarItem":
            item = {"id": self._novo(), "name": v["nome"], "parent": None, "group": v.get("grupo"), "v": {}}
            self._gravar(q, item, json.loads(v["valores"]))
            q["itens"].append(item)
            return {"data": {"create_item": {"id": item["id"]}}}
        if nome == "OrbitMudar":
            item = next(i for i in q["itens"] if i["id"] == str(v["item"]))
            self._gravar(q, item, json.loads(v["valores"]))
            return {"data": {"change_multiple_column_values": {"id": item["id"]}}}
        return {"errors": [{"message": f"operação desconhecida: {nome}"}]}


def servir(porta: int = 8791) -> None:
    """O Monday de mentira como servidor, para a aba do Orbit conversar com ele."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    falso = Falso()

    class Porta(BaseHTTPRequestHandler):
        def do_POST(self):
            corpo = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            try:
                saida = falso.responder(corpo.get("query") or "", corpo.get("variables") or {}, self.headers.get("Authorization") or "")
            except Exception as e:  # uma consulta que o falso não entende é erro do teste, não do Monday
                saida = {"errors": [{"message": f"falso: {type(e).__name__}: {e}"}]}
            dados = json.dumps(saida).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def log_message(self, *a):
            pass

    print(f"Monday de mentira em http://127.0.0.1:{porta}  (tokens: {Falso.TOKEN} e {Falso.TOKEN2})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", porta), Porta).serve_forever()


if __name__ == "__main__":
    import sys
    servir(int(sys.argv[1]) if len(sys.argv) > 1 else 8791)
