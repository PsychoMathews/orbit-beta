"""O motor da aba IA (`friday/ia.py`), com registros de mentira: nada aqui lê o Claude nem o Codex de verdade."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from friday import ia

DIA = "2026-01-02"
QUANDO = f"{DIA}T15:00:00.000Z"


def resposta(ident, modelo="claude-sonnet-5-5", ent=1000, esc=200, lei=5000, sai=300, cwd="/trabalho/PROJETO_TESTE", quando=QUANDO):
    return json.dumps({"timestamp": quando, "cwd": cwd, "message": {"id": ident, "model": modelo, "usage": {
        "input_tokens": ent, "cache_creation_input_tokens": esc, "cache_read_input_tokens": lei, "output_tokens": sai}}}) + "\n"


def codex(tipo, quando=QUANDO, **payload):
    return json.dumps({"timestamp": quando, "type": tipo, "payload": payload}) + "\n"


def contagem(entrada, cache, saida, limites=None, quando=QUANDO):
    return codex("event_msg", quando, type="token_count", rate_limits=limites,
                 info={"total_token_usage": {"input_tokens": entrada, "cached_input_tokens": cache, "output_tokens": saida}})


class TesteIA(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        raiz = Path(self.tmp.name)
        self.claude, self.codex, self.dados = raiz / "claude", raiz / "codex", raiz / "dados"
        (self.claude / "projects" / "projeto-a").mkdir(parents=True)
        (self.codex / "sessions" / "2026" / "01" / "02").mkdir(parents=True)
        self.env = mock.patch.dict(os.environ, {"ORBIT_CLAUDE_DIR": str(self.claude), "ORBIT_CODEX_DIR": str(self.codex),
                                                "ORBIT_IA_DIR": str(self.dados)})
        self.env.start()
        ia._estado.update(quando=0.0, rodando=False, cache=None)
        self.conversa = self.claude / "projects" / "projeto-a" / "conversa.jsonl"

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def esquecer(self):
        ia._estado.update(quando=0.0, rodando=False, cache=None)

    def test_claude_conta_cada_resposta_uma_vez_e_calcula_o_valor(self):
        self.conversa.write_text(resposta("m1") + resposta("m1") + resposta("m2", modelo="<synthetic>") +
                                 '{"type":"user","message":{"content":"sem usage"}}\n', encoding="utf-8")
        d = ia.varrer()["dias"][DIA]["claude"]
        self.assertEqual((d["messages"], d["input"], d["cached"], d["output"], d["unpriced"]), (1, 1200, 5000, 300, 0))
        self.assertAlmostEqual(d["cost"], 0.00975)                      # 1000 e 200 de entrada, 5000 do cache, 300 de saída
        self.assertEqual(list(d["models"]), ["claude-sonnet-5-5"])
        self.assertEqual(d["projects"]["PROJETO_TESTE"]["tokens"], 6500)

    def test_so_le_o_que_foi_acrescentado_e_espera_a_linha_terminar(self):
        self.conversa.write_text(resposta("m1"), encoding="utf-8")
        ia.varrer()
        meia = resposta("m2", sai=700)
        with self.conversa.open("a", encoding="utf-8") as f:
            f.write(meia[:40])                                          # linha ainda sendo escrita
        self.assertEqual(ia.varrer()["dias"][DIA]["claude"]["messages"], 1)
        with self.conversa.open("a", encoding="utf-8") as f:
            f.write(meia[40:])
        d = ia.varrer()["dias"][DIA]["claude"]
        self.assertEqual((d["messages"], d["output"]), (2, 1000))

    def test_conversa_de_ajudante_em_subpasta_tambem_conta(self):
        sub = self.claude / "projects" / "projeto-a" / "sessao-1" / "subagents"
        sub.mkdir(parents=True)
        self.conversa.write_text(resposta("m1"), encoding="utf-8")
        (sub / "agente.jsonl").write_text(resposta("m9", modelo="claude-haiku-5-5"), encoding="utf-8")
        d = ia.varrer()["dias"][DIA]["claude"]
        self.assertEqual((d["messages"], sorted(d["models"])), (2, ["claude-haiku-5-5", "claude-sonnet-5-5"]))

    def test_o_historico_nao_diminui_quando_o_registro_some(self):
        self.conversa.write_text(resposta("m1") + resposta("m2"), encoding="utf-8")
        ia.varrer()
        self.conversa.unlink()                                          # o Claude Code apaga conversa antiga
        self.assertEqual(ia.varrer()["dias"][DIA]["claude"]["messages"], 2)
        ia._arquivo_do_cache().unlink()                                 # e mesmo sem a conta guardada por arquivo
        self.esquecer()
        self.assertEqual(ia.varrer()["dias"][DIA]["claude"]["messages"], 2)

    def test_codex_soma_pela_diferenca_do_total_e_sem_preco_nao_inventa_valor(self):
        limites = {"plan_type": "plus", "primary": {"used_percent": 17.0, "window_minutes": 300, "resets_at": time.time() + 3600},
                   "secondary": {"used_percent": 3.0, "window_minutes": 10080, "resets_at": time.time() - 60}}
        sessao = self.codex / "sessions" / "2026" / "01" / "02" / "rollout-teste.jsonl"
        sessao.write_text(codex("session_meta", cwd="/trabalho/OUTRO_TESTE") + codex("turn_context", model="modelo-inventado") +
                          contagem(1000, 800, 50) + contagem(1000, 800, 50) + contagem(3000, 2000, 120, limites), encoding="utf-8")
        (self.codex / "auth.json").write_text("{}", encoding="utf-8")
        d = ia.varrer()["dias"][DIA]["codex"]
        self.assertEqual((d["messages"], d["input"], d["cached"], d["output"]), (2, 1000, 2000, 120))
        self.assertEqual((d["cost"], d["unpriced"]), (0.0, 3120))
        self.assertEqual(d["projects"]["OUTRO_TESTE"]["tokens"], 3120)
        with mock.patch.object(ia.shutil, "which", return_value="codex"):
            c = next(p for p in ia.provedores() if p["id"] == "codex")
        self.assertEqual((c["logado"], c["plano"]), (True, "Plus"))
        self.assertEqual([(l["rotulo"], l["pct"], l["horas"]) for l in c["limites"]], [("Sessão (5 h)", 17.0, 5), ("Semana", 0, 168)])
        self.assertIsNone(c["limites"][1]["reset"])                     # a semana já virou depois do último uso

    def test_limites_do_claude_vem_da_lista_da_conta(self):
        conta = {"plan": "max", "plan_label": "Plano Teste", "updated": 1.0, "five_hour": None,
                 "seven_day": {"used_pct": 39.0, "resets_at": 99.0},
                 "limits": [{"kind": "weekly_all", "group": "weekly", "model": "", "used_pct": 38.6, "resets_at": 99.0},
                            {"kind": "weekly_scoped", "group": "weekly", "model": "Fable", "used_pct": 36.6, "resets_at": 99.0},
                            {"kind": "coisa_nova", "group": "outro", "model": "", "used_pct": 5.0, "resets_at": None}]}
        c = ia._claude(conta)
        self.assertEqual((c["plano"], c["plano_da_conta"], c["logado"]), ("Max", "Plano Teste", True))
        self.assertEqual([(l["rotulo"], l["pct"], l["horas"]) for l in c["limites"]],
                         [("Semana", 38.6, 168), ("Semana · Fable", 36.6, 168), ("Coisa nova", 5.0, None)])
        # Claude Code antigo, sem a lista: só as janelas que vieram preenchidas (plano sem 5 h não ganha barra vazia).
        antigo = ia._claude({"five_hour": None, "seven_day": {"used_pct": 12.0, "resets_at": 99.0}})
        self.assertEqual([l["rotulo"] for l in antigo["limites"]], ["Semana"])
        self.assertEqual(ia._claude(None)["limites"], [])

    def test_chamada_paga_por_uso_entra_no_gasto(self):
        with mock.patch.object(ia.time, "time", return_value=1767366000.0):  # 2 de janeiro de 2026, 15h UTC
            ia.registrar_api("claude-opus-5-5", 1000, 0, 0, 1000)
        d = ia.varrer()["dias"]
        (dia, por_ia), = d.items()
        self.assertEqual(list(por_ia), ["api"])
        self.assertAlmostEqual(por_ia["api"]["cost"], 0.03)             # 1000 de entrada a 5 e 1000 de saída a 25, por milhão
        self.assertEqual(list(por_ia["api"]["projects"]), ["Orbit"])

    def test_uso_avisa_enquanto_a_primeira_soma_roda(self):
        self.conversa.write_text(resposta("m1"), encoding="utf-8")
        primeiro = ia.uso()
        self.assertTrue(primeiro["somando"])
        for _ in range(100):
            if ia._estado["cache"] is not None:
                break
            time.sleep(0.02)
        segundo = ia.uso()
        self.assertFalse(segundo["somando"])
        self.assertEqual(segundo["dias"][DIA]["claude"]["messages"], 1)


if __name__ == "__main__":
    unittest.main()
