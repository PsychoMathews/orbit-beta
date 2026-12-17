"""Status da equipe (`friday/equipe.py`), numa pasta temporária: nada aqui toca no servidor."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from friday import equipe

EDIT = {"running": True, "project": "ITAU_NATAL", "timeline": "V3", "page": "edit", "rendering": False, "jobs": []}
RENDER = {**EDIT, "page": "deliver", "rendering": True,
          "jobs": [{"id": "1", "name": "ITAU_NATAL_V3.mov", "status": "Rendering", "progress": 42}]}


class TesteEquipe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name) / "Orbit" / "equipe"
        os.environ.pop("ORBIT_EQUIPE_DIR", None)
        equipe._cfg.update(id="", nome="", pasta="", compartilhar=True, remoto=False)
        equipe._gravado.update(texto="", quando=0.0, arquivo=None)
        equipe._estado.update(erro="", desde_chave=None, desde=0.0)
        equipe._cache.update(quando=0.0, pessoas=[])
        equipe.configurar({"id": "sfo", "nome": "Matheus", "pasta": str(self.pasta)})

    def tearDown(self):
        self.tmp.cleanup()

    def arquivo(self, sigla="SFO"):
        return self.pasta / "status" / f"{sigla}.json"

    def test_sigla_vira_nome_de_arquivo_seguro(self):
        self.assertEqual(equipe._sigla(" s f/o.. "), "SFO")
        self.assertEqual(equipe._sigla("../../etc"), "ETC")
        self.assertEqual(equipe.resumo()["id"], "SFO")

    def test_sem_sigla_ou_desligado_nao_publica(self):
        equipe.configurar({"id": ""})
        self.assertFalse(equipe.publicar(EDIT, agora=1000))
        equipe.configurar({"id": "SFO", "compartilhar": False})
        self.assertFalse(equipe.publicar(EDIT, agora=1000))
        self.assertFalse(self.pasta.exists())

    def test_publica_cria_a_pasta_e_grava_o_status(self):
        self.assertTrue(equipe.publicar(EDIT, "licensed", agora=1000))
        d = json.loads(self.arquivo().read_text(encoding="utf-8"))
        self.assertEqual((d["id"], d["nome"], d["t"], d["licenca"]), ("SFO", "Matheus", 1000, "licensed"))
        self.assertEqual(d["davinci"], {"aberto": True, "semScript": False, "projeto": "ITAU_NATAL", "timeline": "V3",
                                        "pagina": "edit", "renderizando": False})
        self.assertEqual([p.name for p in (self.pasta / "status").iterdir()], ["SFO.json"])  # sem temporário sobrando

    def test_so_regrava_se_mudou_ou_na_batida(self):
        self.assertTrue(equipe.publicar(EDIT, agora=1000))
        self.assertFalse(equipe.publicar(EDIT, agora=1006))
        self.assertTrue(equipe.publicar({**EDIT, "page": "color"}, agora=1012))   # mudou de página
        self.assertFalse(equipe.publicar({**EDIT, "page": "color"}, agora=1018))
        self.assertTrue(equipe.publicar({**EDIT, "page": "color"}, agora=1012 + equipe.BATIDA))  # batida

    def test_desde_so_muda_quando_muda_a_atividade(self):
        equipe.publicar(EDIT, agora=1000)
        equipe.publicar(EDIT, agora=1000 + equipe.BATIDA)
        self.assertEqual(json.loads(self.arquivo().read_text())["desde"], 1000)
        equipe.publicar(RENDER, agora=1100)
        d = json.loads(self.arquivo().read_text())
        self.assertEqual(d["desde"], 1100)
        self.assertEqual(d["davinci"]["render"], {"nome": "ITAU_NATAL_V3.mov", "progresso": 42})

    def test_servidor_fora_nao_inventa_pasta(self):
        longe = Path(self.tmp.name) / "nao" / "montado" / "Geral" / "Orbit" / "equipe"
        equipe.configurar({"pasta": str(longe)})
        self.assertFalse(equipe.publicar(EDIT, agora=1000))
        self.assertFalse((Path(self.tmp.name) / "nao").exists())
        self.assertIn("servidor", equipe.resumo()["erro"])

    def test_trocar_de_sigla_ou_desligar_tira_o_arquivo(self):
        equipe.publicar(EDIT, agora=1000)
        equipe.configurar({"id": "JFK"})
        self.assertFalse(self.arquivo("SFO").exists())
        equipe.publicar(EDIT, agora=1001)
        self.assertTrue(self.arquivo("JFK").exists())
        equipe.configurar({"compartilhar": False})
        self.assertFalse(self.arquivo("JFK").exists())

    def test_le_a_equipe_com_quem_esta_no_ar_primeiro(self):
        equipe.publicar(EDIT, agora=1000)
        status = self.pasta / "status"
        colega = {"v": 1, "id": "JFK", "nome": "Vitória", "t": 1000, "desde": 400,
                  "davinci": {"aberto": True, "projeto": "NATURA", "pagina": "color", "renderizando": False}, "licenca": "unlicensed"}
        (status / "JFK.json").write_text(json.dumps(colega), encoding="utf-8")
        (status / "HAV.json").write_text(json.dumps({**colega, "id": "HAV", "nome": "Gabi", "t": 1000 - equipe.VIVO - 5}), encoding="utf-8")
        (status / "SYD.json").write_text("{ metade de um arq", encoding="utf-8")      # lixo: ignora
        (status / "OLD.json").write_text(json.dumps({**colega, "id": "OLD", "t": 1000 - equipe.ESQUECER - 1}), encoding="utf-8")
        (status / ".SFO.123.tmp").write_text("x", encoding="utf-8")
        pessoas = equipe.ler(agora=1010)
        self.assertEqual([(p["id"], p["online"], p["eu"]) for p in pessoas],
                         [("JFK", True, False), ("SFO", True, True), ("HAV", False, False)])
        self.assertEqual(pessoas[0]["licenca"], "unlicensed")
        r = equipe.info()
        self.assertTrue(r["pastaOk"] and r["compartilhando"])

    def test_acesso_remoto_tem_arquivo_proprio_e_nao_toma_o_da_estacao(self):
        equipe.publicar(EDIT, agora=1000)                       # a estação da ilha, que ficou ligada
        estacao = self.arquivo().read_text(encoding="utf-8")
        with mock.patch.object(equipe.socket, "gethostname", return_value="notebook-teste.local"):
            equipe._gravado.update(texto="", quando=0.0, arquivo=None)
            equipe._cfg["remoto"] = True                        # outro Orbit, em casa, com a mesma sigla
            self.assertTrue(equipe.publicar(RENDER, agora=1005))
            remoto = self.arquivo("SFO--NOTEBOOK-TESTE")
            d = json.loads(remoto.read_text(encoding="utf-8"))
            self.assertEqual((d["id"], d["maquina"], d["remoto"]), ("SFO", "notebook-teste", True))
            self.assertEqual(self.arquivo().read_text(encoding="utf-8"), estacao)   # o da estação ficou intacto
            pessoas = equipe.ler(agora=1010)
            self.assertEqual([(p["id"], p["maquina"], p["remoto"], p["eu"]) for p in pessoas],
                             [("SFO", pessoas[0]["maquina"], False, False), ("SFO", "notebook-teste", True, True)])
            self.assertEqual((equipe.resumo()["remoto"], equipe.resumo()["maquina"]), (True, "notebook-teste"))
            equipe.configurar({"remoto": False})                # desligou a opção: o arquivo remoto sai
            self.assertFalse(remoto.exists())
            self.assertTrue(self.arquivo().exists())

    def test_status_antigo_sem_remoto_continua_lido(self):
        status = self.pasta / "status"; status.mkdir(parents=True)
        (status / "AAA.json").write_text(json.dumps({"v": 1, "id": "AAA", "t": 1000, "davinci": {"aberto": False}}), encoding="utf-8")
        p = equipe.ler(agora=1010)[0]
        self.assertEqual((p["id"], p["remoto"], p["maquina"]), ("AAA", False, ""))


if __name__ == "__main__":
    unittest.main()
