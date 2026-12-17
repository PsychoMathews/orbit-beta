"""A ponte com o Offload (`friday/offload.py`), contra um Offload de mentira: nada aqui fala com o app de verdade."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from friday import offload
from tests.offload_falso import SENHA, OffloadFalso


class TesteOffload(unittest.TestCase):
    def setUp(self):
        self.falso = OffloadFalso()
        self.env = mock.patch.dict(os.environ, {"OFFLOAD_URL": self.falso.url, "OFFLOAD_SENHA": SENHA})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.falso.parar()

    def test_estado_sem_job_e_com_job(self):
        e = offload.estado()
        self.assertEqual((e["instalado"], e["aberto"], e["ligado"], e["jobs"], e["motivo"]), (True, True, True, [], ""))
        self.assertEqual((e["versao"], e["mais_novo"]), ("1.2.2", False))
        offload.comecar("/Volumes/CARTAO_A", ["/Volumes/SSD_TESTE"], " 123_26_01 ", "PROJETO TESTE")
        j = offload.estado()["jobs"][0]
        self.assertEqual((j["nome"], j["rolo"], j["estado"], j["ativo"], j["pct"], j["arquivos"]),
                         ("123_26_01 PROJETO TESTE", "A001", "running", True, 0, "0/9"))
        self.falso.jobs[0].update(bytes_feitos=int(0.6e9), arquivos="4/9")
        self.assertEqual(offload.estado()["jobs"][0]["pct"], 50)
        self.falso.jobs[0].update(estado="done", arquivos="9/9", falhas=1, avisos=["1 arquivo com 0 byte"])
        j = offload.estado()["jobs"][0]
        self.assertEqual((j["ativo"], j["pct"], j["falhas"], j["avisos"]), (False, 100, 1, ["1 arquivo com 0 byte"]))

    def test_comecar_manda_so_o_que_foi_preenchido(self):
        r = offload.comecar("/Volumes/CARTAO_B", [], "", "  ")
        self.assertEqual((r["ok"], r["rolo"]), (True, "A001"))
        self.assertEqual(self.falso.pedidos[-1], {"nome": "comecar_job", "args": {"origem": "/Volumes/CARTAO_B"}})
        offload.comecar("/Volumes/CARTAO_A", ["/Volumes/SSD_TESTE", ""], "123_26_01", "TESTE", "B007", "nota")
        self.assertEqual(self.falso.pedidos[-1]["args"], {
            "origem": "/Volumes/CARTAO_A", "destinos": ["/Volumes/SSD_TESTE"], "numero_job": "123_26_01",
            "nome_job": "TESTE", "rolo": "B007", "nota": "nota"})

    def test_arquivos_soltos_vao_como_lote_sem_origem(self):
        r = offload.comecar("/Volumes/CARTAO_A", ["/Volumes/SSD_TESTE"], nome="TESTE",
                            arquivos=["/Volumes/CARTAO_A/a.mov", "", "/Volumes/CARTAO_A/b.mov"], lote="Selecao")
        self.assertEqual((r["ok"], r["arquivos"]), (True, 2))
        self.assertEqual(self.falso.pedidos[-1]["args"], {
            "arquivos": ["/Volumes/CARTAO_A/a.mov", "/Volumes/CARTAO_A/b.mov"], "nome_lote": "Selecao",
            "destinos": ["/Volumes/SSD_TESTE"], "nome_job": "TESTE"})
        offload.comecar("/Volumes/CARTAO_B", lote="sobra")                 # sem arquivos, o nome do lote não vai
        self.assertEqual(self.falso.pedidos[-1]["args"], {"origem": "/Volumes/CARTAO_B"})

    def test_recusa_do_offload_vira_o_texto_dele(self):
        offload.comecar("/Volumes/CARTAO_A")
        for chamada, texto in ((lambda: offload.comecar("/Volumes/CARTAO_A"), "Esse cartão já está na fila."),
                               (lambda: offload.ejetar("/Volumes/CARTAO_A"), "Ainda copiando A001"),
                               (lambda: offload.comecar("/Volumes/NADA"), "Esse caminho não existe: /Volumes/NADA")):
            with self.assertRaises(offload.Erro) as e:
                chamada()
            self.assertEqual(e.exception.codigo, "recusou")
            self.assertIn(texto, str(e.exception))

    def test_cartoes_destinos_e_ejetar(self):
        c = offload.cartoes()
        self.assertEqual([(x["origem"], x["nome"], x["removivel"], x["copiado"], x["ocupado"]) for x in c], [
            ("/Volumes/CARTAO_A", "A001", True, "2026-01-02", False),
            ("/Volumes/CARTAO_B", "Leitor de teste", True, "", False),
            ("/Volumes/DISCO_INTERNO", "Disco", False, "", False)])
        self.assertEqual(offload.destinos(), [                          # sem repetir o que é favorito e recente
            {"caminho": "/Volumes/SSD_TESTE", "favorito": True, "livre_gb": 512.4},
            {"caminho": "/Volumes/HD_TESTE/Projeto Teste", "favorito": False, "livre_gb": 1830.0}])
        self.assertEqual(offload.ejetar("/Volumes/CARTAO_B"), {"ejetado": True})
        self.assertEqual(self.falso.ejetados, ["/Volumes/CARTAO_B"])

    def test_resposta_em_json_tambem_serve(self):
        self.falso.em_json = True
        self.assertEqual(len(offload.cartoes()), 3)

    def test_senha_errada_fechado_e_ausente(self):
        os.environ["OFFLOAD_SENHA"] = "outra"
        e = offload.estado()
        self.assertEqual((e["aberto"], e["ligado"], e["codigo"]), (True, False, "senha"))
        self.assertNotIn("outra", json.dumps(e))                        # a senha não aparece em resposta nenhuma
        os.environ["OFFLOAD_SENHA"] = SENHA
        self.falso.parar()
        e = offload.estado()
        self.assertEqual((e["instalado"], e["aberto"], e["ligado"], e["codigo"], e["jobs"]), (True, False, False, "fechado", []))
        self.falso = OffloadFalso()                                     # para o tearDown ter o que parar
        os.environ.pop("OFFLOAD_SENHA")
        os.environ.pop("OFFLOAD_URL")
        with tempfile.TemporaryDirectory() as t, mock.patch.object(offload, "_pastas_de_dados", return_value=[Path(t) / "nada"]), \
                mock.patch.object(offload.Path, "exists", return_value=False), \
                mock.patch.object(offload, "status_do_app", return_value=None):
            with mock.patch.object(offload.sys, "platform", "darwin"):
                e = offload.estado()
                os.environ["OFFLOAD_BAIXAR"] = "https://exemplo.invalid/offload"
                com_pagina = offload.estado()
                os.environ["OFFLOAD_BAIXAR"] = "file:///C:/qualquer.exe"     # só página https abre no navegador
                sem_pagina = offload.estado()
            with mock.patch.object(offload.sys, "platform", "win32"):        # o Offload não publica instalador aqui
                no_windows = offload.estado()
            os.environ.pop("OFFLOAD_BAIXAR")
        self.assertEqual((e["instalado"], e["ligado"], e["codigo"], e["baixar"]), (False, False, "ausente", ""))
        self.assertEqual((com_pagina["baixar"], sem_pagina["baixar"]), ("https://exemplo.invalid/offload", ""))
        self.assertEqual((no_windows["codigo"], no_windows["sistema"], no_windows["baixar"]), ("sem_versao", "Windows", ""))

    def test_fechado_diz_se_o_orbit_consegue_abrir(self):
        self.falso.parar()
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"LOCALAPPDATA": t}), \
                mock.patch.object(offload.sys, "platform", "win32"):
            self.assertFalse(offload.estado()["pode_abrir"])
            with self.assertRaises(offload.Erro):
                offload.abrir()
            exe = Path(t) / "Programs" / "movid-offload" / "movid-offload.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"")
            e = offload.estado()
            with mock.patch.object(offload.os, "startfile", create=True) as abre:
                self.assertTrue(offload.abrir())
        self.assertEqual((e["codigo"], e["pode_abrir"]), ("fechado", True))
        abre.assert_called_once_with(str(exe))
        self.falso = OffloadFalso()                                     # para o tearDown ter o que parar

    def test_interruptor_desligado_e_dito_como_tal(self):
        self.falso.controle = False
        e = offload.estado()
        self.assertEqual((e["aberto"], e["ligado"], e["codigo"], e["versao"]), (True, False, "controle", "1.2.2"))
        self.assertEqual(self.falso.pedidos, [])                        # nem tenta o /mcp
        with self.assertRaises(offload.Erro) as erro:
            offload.cartoes()
        self.assertEqual(erro.exception.codigo, "controle")

    def test_aberto_e_ligado_mas_sem_o_arquivo_de_conexao(self):
        os.environ.pop("OFFLOAD_SENHA")
        with tempfile.TemporaryDirectory() as t, mock.patch.object(offload, "_pastas_de_dados", return_value=[Path(t)]):
            e = offload.estado()
        self.assertEqual((e["aberto"], e["ligado"], e["codigo"], e["versao"]), (True, False, "conexao", "1.2.2"))
        os.environ["OFFLOAD_SENHA"] = SENHA

    def test_status_confere_quem_esta_na_porta_e_avisa_de_comandos_novos(self):
        self.assertEqual(offload.status_do_app(), {"versao": "1.2.2", "api": 1, "controle": True})
        self.falso.api = 2
        self.assertTrue(offload.estado()["mais_novo"])
        self.falso.app = "outro-programa"
        self.assertIsNone(offload.status_do_app())
        self.assertEqual(offload.estado()["codigo"], "fechado")

    def test_offload_antigo_sem_status_continua_funcionando(self):
        self.falso.parar()
        self.falso = OffloadFalso(antigo=True)
        os.environ["OFFLOAD_URL"] = self.falso.url
        self.assertEqual(offload.status_do_app(), {})
        e = offload.estado()
        self.assertEqual((e["aberto"], e["ligado"], e["versao"]), (True, True, ""))

    def test_conexao_vem_do_arquivo_do_offload(self):
        os.environ.pop("OFFLOAD_SENHA")
        os.environ.pop("OFFLOAD_URL")
        with tempfile.TemporaryDirectory() as t:
            pasta = Path(t) / "Movid Offload"
            pasta.mkdir()
            with mock.patch.object(offload, "_pastas_de_dados", return_value=[Path(t) / "outra", pasta]):
                self.assertEqual(offload._conexao(), (offload.URL_PADRAO, ""))  # interruptor desligado: sem arquivo
                (pasta / offload.ARQUIVO_DA_SENHA).write_text(json.dumps({"senha": "antiga"}), encoding="utf-8")
                self.assertEqual(offload._conexao(), (offload.URL_PADRAO, "antiga"))  # Offload até 1.2.1
                (pasta / offload.ARQUIVO_DA_CONEXAO).write_text(json.dumps(
                    {"url": self.falso.url, "senha": SENHA, "versao": "1.2.2", "api": 1}), encoding="utf-8")
                self.assertEqual(offload._conexao(), (self.falso.url, SENHA))
                self.assertTrue(offload.estado()["ligado"])
                # Endereço de fora deste computador no arquivo: a senha não vai para lá.
                (pasta / offload.ARQUIVO_DA_CONEXAO).write_text(json.dumps(
                    {"url": "http://exemplo.invalid:47821/mcp", "senha": SENHA}), encoding="utf-8")
                self.assertEqual(offload._conexao(), (offload.URL_PADRAO, SENHA))


if __name__ == "__main__":
    unittest.main()
