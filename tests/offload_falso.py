"""Um Offload de mentira, para testar a ponte (`friday/offload.py`) sem o app e sem cartão nenhum.

Responde como o servidor de automação do Offload 1.2.2 responde (lido no código dele, `src/main/mcp/`):
`GET /status` sem senha (`{app, versao, api, controle}`) e `POST /mcp` com a senha no cabeçalho
`Authorization: Bearer`. 403 se vier `Origin`, se o `Host` não for deste computador ou se o interruptor estiver
desligado; 401 sem a senha certa; 405 para outro método. A resposta do `/mcp` vem como um fluxo com um único evento.
`antigo=True` imita o Offload até 1.2.1, que não tinha `/status`. Os cinco comandos devolvem os mesmos campos. Tudo aqui é inventado.

Também roda sozinho, para ver a aba na tela:

    python -m tests.offload_falso            # porta 47899, senha "senha-de-teste"
    OFFLOAD_URL=http://127.0.0.1:47899/mcp OFFLOAD_SENHA=senha-de-teste  (no .env do Orbit de teste)

Rodando sozinho, uma cópia começada anda sozinha até terminar.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SENHA = "senha-de-teste"


class OffloadFalso:
    def __init__(self, senha: str = SENHA, porta: int = 0, anda_sozinho: bool = False, em_json: bool = False,
                 antigo: bool = False):
        self.senha, self.anda_sozinho, self.em_json = senha, anda_sozinho, em_json
        self.antigo, self.controle, self.app, self.versao, self.api = antigo, True, "movid-offload", "1.2.2", 1
        self.cartoes = [
            {"origem": "/Volumes/CARTAO_A", "descricao": "Leitor de teste", "removivel": True, "rotulo": "A001",
             "copiado_antes": "2026-01-02", "em_job_ativo": False},
            {"origem": "/Volumes/CARTAO_B", "descricao": "Leitor de teste", "removivel": True, "em_job_ativo": False},
            {"origem": "/Volumes/DISCO_INTERNO", "descricao": "Disco", "removivel": False, "em_job_ativo": False},
        ]
        self.destinos = {"favoritos": [{"caminho": "/Volumes/SSD_TESTE", "livre_gb": 512.4}],
                         "recentes": [{"caminho": "/Volumes/HD_TESTE/Projeto Teste", "livre_gb": 1830.0},
                                      {"caminho": "/Volumes/SSD_TESTE", "livre_gb": 512.4}]}
        self.jobs: list[dict] = []
        self.pedidos: list[dict] = []      # tudo que chegou, para os testes conferirem
        self.ejetados: list[str] = []
        ponte = self

        class Atende(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silêncio nos testes
                pass

            def _fim(self, status: int, corpo: bytes = b"", tipo: str = "") -> None:
                self.send_response(status)
                if tipo:
                    self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def _barrado(self) -> bool:
                """Página de navegador (Origin) e nome que não é deste computador (Host) levam 403."""
                porta = self.server.server_address[1]
                if self.headers.get("Origin") is not None or self.headers.get("Host") not in (f"127.0.0.1:{porta}", f"localhost:{porta}"):
                    self._fim(403)
                    return True
                return False

            def do_GET(self):
                caminho = self.path.split("?")[0]
                if caminho == "/status" and not ponte.antigo:
                    if self._barrado():
                        return
                    corpo = json.dumps({"app": ponte.app, "versao": ponte.versao, "api": ponte.api, "controle": ponte.controle})
                    return self._fim(200, corpo.encode(), "application/json")
                self._fim(405 if caminho == "/mcp" else 404)

            def do_POST(self):
                caminho = self.path.split("?")[0]
                if caminho == "/status" and not ponte.antigo:
                    return self._fim(405)
                if caminho != "/mcp":
                    return self._fim(404)
                if self._barrado():
                    return
                if not ponte.controle:
                    return self._fim(403)
                auth = self.headers.get("Authorization") or ""
                if not auth.startswith("Bearer ") or auth[7:] != ponte.senha:
                    return self._fim(401)
                try:
                    msg = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                except ValueError:
                    return self._fim(400)
                if "text/event-stream" not in (self.headers.get("Accept") or ""):
                    return self._fim(406)
                resposta = json.dumps({"jsonrpc": "2.0", "id": msg.get("id"), "result": ponte.atender(msg)})
                if ponte.em_json:
                    return self._fim(200, resposta.encode(), "application/json")
                self._fim(200, f"event: message\ndata: {resposta}\n\n".encode(), "text/event-stream")

        self.http = ThreadingHTTPServer(("127.0.0.1", porta), Atende)
        self.porta = self.http.server_address[1]
        self.url = f"http://127.0.0.1:{self.porta}/mcp"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def parar(self) -> None:
        self.http.shutdown()
        self.http.server_close()

    # ---------- os comandos ----------

    @staticmethod
    def _ok(o) -> dict:
        return {"content": [{"type": "text", "text": json.dumps(o)}]}

    @staticmethod
    def _erro(texto: str) -> dict:
        return {"isError": True, "content": [{"type": "text", "text": texto}]}

    def _andar(self) -> None:
        if not self.anda_sozinho:
            return
        for j in self.jobs:
            if j["estado"] == "running":
                feito = min(j["bytes_total"], int((time.time() - j["inicio"]) * 60e6))
                j["bytes_feitos"] = feito
                n = j["total"]
                j["arquivos"] = f"{n * feito // j['bytes_total']}/{n}"
                j["restante_s"] = max(0, (j["bytes_total"] - feito) // int(60e6))
                if feito >= j["bytes_total"]:
                    j.update(estado="done", velocidade_mb_s=0, restante_s=None,
                             relatorio_pdf="/Volumes/SSD_TESTE/relatorio.pdf")
                    for c in self.cartoes:
                        if c["origem"] == j["origem"]:
                            c["em_job_ativo"] = False

    def atender(self, msg: dict) -> dict:
        p = msg.get("params") or {}
        nome, a = p.get("name"), p.get("arguments") or {}
        self.pedidos.append({"nome": nome, "args": a})
        self._andar()
        if nome == "listar_cartoes":
            return self._ok({"cartoes": self.cartoes})
        if nome == "listar_destinos":
            return self._ok(self.destinos)
        if nome == "status":
            return self._ok({"jobs": [{k: v for k, v in j.items() if k not in ("inicio", "total")} for j in self.jobs]})
        if nome == "comecar_job":
            if a.get("arquivos"):                                       # arquivos soltos: um lote, sem cartão
                job = {"job": f"job-{len(self.jobs) + 1}", "nome": a.get("nome_job") or "", "rolo": "",
                       "origem": a.get("nome_lote") or a.get("nome_job") or "Arquivos", "estado": "running",
                       "arquivos": f"0/{len(a['arquivos'])}", "total": len(a["arquivos"]), "inicio": time.time()}
                self.jobs.append(job)
                return self._ok({"ok": True, "job": job["job"], "arquivos": len(a["arquivos"])})
            cartao = next((c for c in self.cartoes if c["origem"] == a.get("origem")), None)
            if cartao is None:
                return self._erro(f"Esse caminho não existe: {a.get('origem')}")
            if cartao["em_job_ativo"]:
                return self._erro("Esse cartão já está na fila.")
            cartao["em_job_ativo"] = True
            rolo = a.get("rolo") or cartao.get("rotulo") or f"A{len(self.jobs) + 1:03d}"
            job = {"job": f"job-{len(self.jobs) + 1}", "nome": " ".join(x for x in (a.get("numero_job"), a.get("nome_job")) if x),
                   "rolo": rolo, "origem": cartao["origem"], "estado": "running", "arquivos": "0/9", "total": 9,
                   "bytes_feitos": 0, "bytes_total": int(1.2e9), "velocidade_mb_s": 60.0, "restante_s": 20,
                   "arquivo_atual": "C0001.MP4", "inicio": time.time()}
            self.jobs.append(job)
            return self._ok({"ok": True, "job": job["job"], "rolo": rolo, "arquivos": 9, "bytes": job["bytes_total"],
                             "destinos": a.get("destinos") or ["/Volumes/SSD_TESTE"]})
        if nome == "ejetar_cartao":
            cartao = next((c for c in self.cartoes if c["origem"] == a.get("origem")), None)
            if cartao is None:
                return self._erro("Esse caminho não é um cartão conectado.")
            if cartao["em_job_ativo"]:
                return self._erro("Ainda copiando A001 — espere terminar ou cancele.")
            self.cartoes.remove(cartao)
            self.ejetados.append(cartao["origem"])
            return self._ok({"ejetado": True})
        return self._erro("Ferramenta desconhecida.")


if __name__ == "__main__":
    falso = OffloadFalso(porta=47899, anda_sozinho=True)
    print(f"Offload de mentira em {falso.url}")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        falso.parar()
