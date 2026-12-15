"""Monday: leitura do quadro geral, criação e uso do quadro da ilha, tudo contra um Monday de mentira."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from friday import monday
from tests.monday_falso import Falso


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ["ORBIT_MONDAY_FILE"] = str(Path(self.tmp.name) / "monday.json")
        self.addCleanup(os.environ.pop, "ORBIT_MONDAY_FILE", None)
        self.falso = Falso()
        self._enviar = monday._enviar
        monday._enviar = self.falso.responder
        self.addCleanup(setattr, monday, "_enviar", self._enviar)
        self.equipe = Path(self.tmp.name) / "equipe"
        self.equipe.mkdir()
        self.zerar()

    def zerar(self):
        """Como um Orbit recém-aberto (outro computador, mesma pasta da equipe)."""
        monday._cfg.update(token="", eu=None, geral="", ilha="", auto=False, atual=None, editar=False, compartilhada="")
        monday._limpar_cache()
        monday._estado.update(carregado=True, pagina="", pagina_desde=0.0)
        monday.ligar_pasta_equipe(lambda: self.equipe)

    def pronto(self, token=Falso.TOKEN):
        monday.conectar(token)
        monday.configurar({"geral": "100"})


class Conexao(Base):
    def test_sem_token_pede_para_conectar(self):
        with self.assertRaises(monday.Erro):
            monday.jobs()
        self.assertFalse(monday.info()["conectado"])
        self.assertEqual(monday.publico(), {})

    def test_token_errado_nao_fica_guardado(self):
        with self.assertRaises(monday.Erro):
            monday.conectar("um-token-qualquer-que-nao-existe")
        self.assertFalse(monday.conectado())

    def test_conectar_guarda_e_nunca_devolve_o_token(self):
        eu = monday.conectar(Falso.TOKEN)
        self.assertEqual(eu, {"id": "1", "nome": "Ana Editora"})
        guardado = json.loads(Path(os.environ["ORBIT_MONDAY_FILE"]).read_text(encoding="utf-8"))
        self.assertEqual(guardado["token"], Falso.TOKEN)
        self.assertNotIn(Falso.TOKEN, json.dumps(monday.resumo()) + json.dumps(monday.info()))
        if os.name != "nt":
            self.assertEqual(Path(os.environ["ORBIT_MONDAY_FILE"]).stat().st_mode & 0o777, 0o600)

    def test_desconectar_apaga_o_token(self):
        self.pronto()
        monday.desconectar()
        self.assertFalse(monday.conectado())
        self.assertEqual(json.loads(Path(os.environ["ORBIT_MONDAY_FILE"]).read_text(encoding="utf-8"))["token"], "")

    def test_quadro_por_link_ou_numero(self):
        monday.conectar(Falso.TOKEN)
        self.assertEqual(monday.configurar({"geral": "https://exemplo.monday.com/boards/100/views/5"})["geral"]["id"], "100")
        with self.assertRaises(monday.Erro):
            monday.configurar({"geral": "o quadro dos jobs"})
        with self.assertRaises(monday.Erro):
            monday.configurar({"geral": "999"})  # não existe


class Geral(Base):
    def test_so_videos_em_aberto_com_o_caminho(self):
        self.pronto()
        lista = monday.jobs()
        self.assertEqual([j["nome"] for j in lista],
                         ["vídeo 1 - Abertura", "vídeo 2 - Depoimentos", "Institucional 2030", "Reels de verão"])
        v1 = lista[0]
        self.assertEqual((v1["cliente"], v1["caminho"]), ("Banco Azul", ["Endomarketing", "Série Estágio"]))
        self.assertEqual(v1["status"], {"nome": "Em andamento", "cor": "#579bfc"})
        self.assertEqual((v1["pos"], v1["posNomes"], v1["prazo"]), (["1"], ["Ana Editora"], "2030-01-11"))
        self.assertEqual(lista[1]["proxima"], "2030-01-15")

    def test_finalizados_e_pastas_ficam_de_fora(self):
        self.pronto()
        nomes = {j["nome"] for j in monday.jobs()}
        for fora in ("vídeo 0 - Teaser", "Campanha antiga", "Endomarketing", "Série Estágio", "Evento", "Aftermovie"):
            self.assertNotIn(fora, nomes)

    def test_lista_vale_por_um_tempo(self):
        self.pronto()
        monday.jobs()
        antes = self.falso.chamadas.count("OrbitItens")
        monday.jobs()
        self.assertEqual(self.falso.chamadas.count("OrbitItens"), antes)
        monday.jobs(novo=True)
        self.assertEqual(self.falso.chamadas.count("OrbitItens"), antes + 1)

    def test_o_quadro_geral_nunca_e_escrito(self):
        self.pronto()
        monday.criar_ilha()
        monday.definir_etapa("12", "Editando")
        monday.definir_etapa("12", "Aprovado")
        geral = self.falso.quadros["100"]
        self.assertEqual(next(i for i in geral["itens"] if i["id"] == "12")["v"]["st"], 7)
        self.assertEqual(len(geral["itens"]), 10)


class Ilha(Base):
    def test_criar_o_quadro_com_as_dez_etapas(self):
        self.pronto()
        criado = monday.criar_ilha()
        q = self.falso.quadros[criado["id"]]
        self.assertTrue(q["privado"])
        self.assertEqual(q["workspace_id"], "7")  # o mesmo do quadro geral
        self.assertEqual([c["title"] for c in q["columns"]], ["Name", "Etapa", "Editor", "Projeto", "Job", "Job ID"])
        rotulos = json.loads(q["columns"][1]["settings_str"])["labels"]
        self.assertEqual([rotulos[k] for k in sorted(rotulos, key=int)], monday.NOMES_ETAPAS)
        self.assertNotIn("5", rotulos)
        self.assertEqual(len(q["groups"]), 1)
        self.assertEqual([e["nome"] for e in monday.etapas()], ["Na fila", "Decupando", "Editando", "Colorindo", "Áudio",
                         "Renderizando", "Revisão interna", "Enviado", "Ajustes", "Aprovado"])
        with self.assertRaises(monday.Erro):
            monday.criar_ilha()  # já existe

    def test_criar_pelo_jeito_antigo_quando_o_novo_falha(self):
        self.pronto()
        self.falso.falhar_etapa_nova = True
        criado = monday.criar_ilha()
        monday.definir_etapa("12", "Colorindo")
        self.assertEqual(monday.ilha()[0]["etapa"], "Colorindo")
        self.assertEqual(len(self.falso.quadros[criado["id"]]["columns"]), 6)

    def test_pegar_um_video_cria_a_linha(self):
        self.pronto()
        monday.criar_ilha()
        linha = monday.definir_etapa("12", "Editando")
        self.assertEqual((linha["nome"], linha["etapa"], linha["job"]), ("vídeo 1 - Abertura", "Editando", "12"))
        self.assertEqual(linha["projeto"], "Banco Azul › Endomarketing › Série Estágio")
        self.assertEqual((linha["editores"], linha["editoresNomes"]), (["1"], ["Ana Editora"]))
        guardado = self.falso.quadros[monday._quadro("ilha")]["itens"][0]["v"]
        self.assertTrue(any(isinstance(x, dict) and x.get("url", "").endswith("/pulses/12") for x in guardado.values()))

    def test_mudar_a_etapa_usa_a_mesma_linha(self):
        self.pronto()
        monday.criar_ilha()
        monday.definir_etapa("12", "Editando")
        monday.definir_etapa("12", "Colorindo")
        self.assertEqual([(i["job"], i["etapa"]) for i in monday.ilha()], [("12", "Colorindo")])
        self.assertEqual(self.falso.chamadas.count("OrbitCriarItem"), 1)

    def test_mesma_etapa_nao_escreve_de_novo(self):
        self.pronto()
        monday.criar_ilha()
        monday.definir_etapa("12", "Editando")
        antes = self.falso.chamadas.count("OrbitMudar")
        monday.definir_etapa("12", "Editando")
        self.assertEqual(self.falso.chamadas.count("OrbitMudar"), antes)

    def test_etapa_desconhecida_e_video_que_nao_existe(self):
        self.pronto()
        monday.criar_ilha()
        with self.assertRaises(monday.Erro):
            monday.definir_etapa("12", "Tomando café")
        with self.assertRaises(monday.Erro):
            monday.definir_etapa("999", "Editando")
        with self.assertRaises(monday.Erro):
            monday.definir_etapa("14", "Editando")  # finalizado no geral
        self.assertEqual(monday.ilha(), [])

    def test_sem_quadro_da_ilha_explica(self):
        self.pronto()
        with self.assertRaises(monday.Erro) as e:
            monday.definir_etapa("12", "Editando")
        self.assertIn("quadro da ilha", str(e.exception))

    def test_a_aba_junta_geral_e_ilha(self):
        self.pronto()
        monday.criar_ilha()
        monday.definir_etapa("13", "Decupando")  # o vídeo é do Beto no geral; a Ana entrou pela ilha
        d = monday.info()
        por = {j["id"]: j for j in d["jobs"]}
        self.assertEqual((por["13"]["etapa"], por["13"]["editores"], por["13"]["meu"]), ("Decupando", ["1"], True))
        self.assertEqual((por["12"]["etapa"], por["12"]["meu"]), ("", True))   # na pós do geral
        self.assertFalse(por["21"]["meu"])
        self.assertEqual(len(d["ilhaItens"]), 1)
        self.assertEqual(d["erro"], "")


class Equipe(Base):
    def test_o_segundo_orbit_so_precisa_do_token(self):
        self.pronto()
        criado = monday.criar_ilha()
        monday.definir_etapa("12", "Editando")
        self.assertEqual(json.loads((self.equipe / "monday.json").read_text()), {"geral": "100", "ilha": criado["id"]})
        self.assertNotIn("token", (self.equipe / "monday.json").read_text())
        self.zerar()  # outro computador
        # O quadro da ilha é privado: a segunda pessoa precisa ser convidada no Monday para enxergar.
        self.falso.quadros[criado["id"]]["membros"].add("2")
        monday.conectar(Falso.TOKEN2)
        d = monday.info()
        self.assertTrue(d["geral"]["daEquipe"] and d["ilha"]["daEquipe"])
        self.assertEqual([(i["job"], i["etapa"]) for i in d["ilhaItens"]], [("12", "Editando")])
        monday.definir_etapa("12", "Colorindo")
        self.assertEqual(monday.ilha()[0]["editores"], ["1", "2"])  # entrou sem tirar a Ana

    def test_quem_nao_foi_convidado_ve_o_motivo(self):
        self.pronto()
        monday.criar_ilha()
        self.zerar()
        monday.conectar(Falso.TOKEN2)
        d = monday.info()
        self.assertIn("não tem acesso", d["erro"])
        self.assertEqual(len(d["jobs"]), 4)  # o geral continua aparecendo

    def test_estou_neste_vai_para_o_status_da_equipe(self):
        self.pronto()
        monday.criar_ilha()
        monday.definir_etapa("12", "Editando")
        monday.definir_atual("12")
        self.assertEqual(monday.publico(), {"id": "1", "job": {"id": "12", "nome": "vídeo 1 - Abertura",
                                                                 "cliente": "Banco Azul", "etapa": "Editando"}})
        monday.definir_etapa("12", "Colorindo")
        self.assertEqual(monday.publico()["job"]["etapa"], "Colorindo")
        monday.definir_etapa("12", "Aprovado")   # aprovado: deixa de ser o atual
        self.assertIsNone(monday.publico()["job"])
        monday.definir_atual("13")
        monday.definir_atual(None)
        self.assertIsNone(monday.publico()["job"])


class DaVinci(Base):
    def atual(self, etapa="Editando", auto=True):
        self.pronto()
        monday.criar_ilha()
        monday.definir_etapa("12", etapa)
        monday.definir_atual("12")
        monday.configurar({"auto": auto})

    def test_desligado_nao_sugere_nada(self):
        self.atual(auto=False)
        self.assertIsNone(monday.acompanhar("color", False, 1000))
        self.assertIsNone(monday.acompanhar("color", False, 5000))

    def test_so_muda_depois_de_um_tempo_na_pagina(self):
        self.atual()
        self.assertIsNone(monday.acompanhar("color", False, 1000))
        self.assertIsNone(monday.acompanhar("color", False, 1000 + monday.ESTAVEL - 1))
        self.assertEqual(monday.acompanhar("color", False, 1000 + monday.ESTAVEL), "Colorindo")

    def test_espiar_outra_pagina_nao_muda(self):
        self.atual()
        monday.acompanhar("color", False, 1000)
        self.assertIsNone(monday.acompanhar("edit", False, 1060))   # voltou: recomeça a contar, e já é Editando
        self.assertIsNone(monday.acompanhar("edit", False, 5000))

    def test_paginas_e_render(self):
        self.atual()
        monday.acompanhar("fairlight", False, 0)
        self.assertEqual(monday.acompanhar("fairlight", False, 999), "Áudio")
        monday.acompanhar("fusion", False, 2000)
        self.assertIsNone(monday.acompanhar("fusion", False, 9000))  # Fusion não diz a etapa
        monday.acompanhar("deliver", True, 9100)
        self.assertEqual(monday.acompanhar("deliver", True, 9101), "Renderizando")  # render vale na hora

    def test_video_enviado_nao_volta_sozinho(self):
        self.atual(etapa="Enviado")
        monday.acompanhar("edit", False, 0)
        self.assertIsNone(monday.acompanhar("edit", False, 9999))

    def test_sem_video_atual_nao_sugere(self):
        self.atual()
        monday.definir_atual(None)
        monday.acompanhar("color", False, 0)
        self.assertIsNone(monday.acompanhar("color", False, 9999))



class Tarefa(Base):
    """Começar, pausar e pronta para revisar: o modelo de tarefa do Devz OS em cima do quadro da ilha."""

    def setUp(self):
        super().setUp()
        self.pronto()
        monday.criar_ilha()

    def etapa(self, job):
        return next(i["etapa"] for i in monday.ilha(novo=True) if i["job"] == job)

    def status(self, job):
        return next(j["status"]["nome"] for j in monday.jobs(novo=True) if j["id"] == job)

    def test_comecar_um_video_novo(self):
        r = monday.comecar("21")
        self.assertEqual(r["atual"]["id"], "21")
        self.assertEqual(self.etapa("21"), "Editando")
        linha = next(i for i in monday.ilha() if i["job"] == "21")
        self.assertEqual(linha["editores"], ["1"])
        self.assertEqual(monday.publico()["job"]["etapa"], "Editando")

    def test_comecar_no_meio_do_trabalho_nao_muda_a_etapa(self):
        monday.definir_etapa("12", "Colorindo")
        monday.comecar("12")
        self.assertEqual(self.etapa("12"), "Colorindo")

    def test_comecar_o_que_ja_tinha_saido_vira_ajustes(self):
        monday.definir_etapa("12", "Enviado")
        monday.comecar("12")
        self.assertEqual(self.etapa("12"), "Ajustes")

    def test_so_um_video_atual_por_vez(self):
        monday.comecar("12")
        monday.comecar("13")
        self.assertEqual(monday.resumo()["atual"]["id"], "13")
        self.assertEqual(self.etapa("12"), "Editando")  # o anterior fica onde estava, só deixa de ser o atual

    def test_pausar_nao_muda_a_etapa(self):
        monday.comecar("12")
        monday.pausar()
        self.assertIsNone(monday.resumo()["atual"])
        self.assertEqual(self.etapa("12"), "Editando")

    def test_pronta_para_revisar(self):
        monday.comecar("12")
        monday.pronta("12")
        self.assertEqual(self.etapa("12"), "Revisão interna")
        self.assertIsNone(monday.resumo()["atual"])

    def test_largar_tira_so_a_pessoa(self):
        monday.comecar("12")
        monday.conectar(Falso.TOKEN2)
        self.falso.quadros[monday.resumo()["ilha"]["id"]]["membros"].add("2")
        monday.comecar("12")
        linha = monday.largar("12")
        self.assertEqual(linha["editores"], ["1"])
        self.assertEqual(linha["etapa"], "Editando")
        self.assertIsNone(monday.resumo()["atual"])

    def test_quadro_geral_so_leitura_de_fabrica(self):
        with self.assertRaises(monday.Erro):
            monday.definir_status("12", "Fila")
        self.falso.chamadas.clear()
        monday.comecar("13")
        monday.pronta("13")
        self.assertEqual(self.status("13"), "Fila")  # nada foi devolvido ao quadro geral
        self.assertFalse(monday.info()["editar"])

    def test_status_editavel_com_a_opcao_ligada(self):
        monday.configurar({"editar": True})
        monday.definir_status("13", "em validacao")  # sem acento e minúsculo: acha a etiqueta certa
        self.assertEqual(self.status("13"), "Em validação")
        with self.assertRaises(monday.Erro):
            monday.definir_status("13", "Inventado")
        self.assertEqual([o["nome"] for o in monday.info()["statusOpcoes"]],
                         ["Fila", "Em validação", "Editar/ Ajustar", "Revisão interna", "Em andamento", "Finalizado"])

    def test_com_a_opcao_ligada_a_ilha_devolve_dois_status(self):
        monday.configurar({"editar": True})
        self.assertEqual(monday.comecar("13")["aviso"], "")
        self.assertEqual(self.status("13"), "Em andamento")
        monday.pronta("13")
        self.assertEqual(self.status("13"), "Revisão interna")

    def test_status_que_o_quadro_nao_tem_vira_aviso(self):
        monday.configurar({"editar": True})
        coluna = next(c for c in self.falso.quadros["100"]["columns"] if c["id"] == "st")
        ajustes = json.loads(coluna["settings_str"])
        del ajustes["labels"]["7"]
        coluna["settings_str"] = json.dumps(ajustes)
        monday._limpar_cache()
        r = monday.comecar("13")
        self.assertIn("Status do quadro geral", r["aviso"])
        self.assertEqual(self.etapa("13"), "Editando")  # a ilha mudou mesmo assim

    def test_fila_comum_e_conta_compartilhada(self):
        livres = lambda: [j["id"] for j in monday.info(novo=True)["jobs"] if j["livre"]]
        self.assertEqual(livres(), [])  # o 21 está com a conta de todo mundo, que ainda não foi dita
        monday.configurar({"compartilhada": "Edicao Ilha"})
        self.assertEqual(livres(), ["21"])
        self.assertEqual(json.loads((self.equipe / "monday.json").read_text())["compartilhada"], "Edicao Ilha")
        monday.comecar("21")
        self.assertEqual(livres(), [])

    def test_decupagem_nao_vira_edicao_sozinha(self):
        monday.configurar({"auto": True})
        monday.comecar("12")
        monday.definir_etapa("12", "Decupando")
        self.assertIsNone(monday.acompanhar("edit", False, agora=1000))
        self.assertIsNone(monday.acompanhar("edit", False, agora=1000 + monday.ESTAVEL + 1))
        self.assertIsNone(monday.acompanhar("color", False, agora=3000))
        self.assertEqual(monday.acompanhar("color", False, agora=3000 + monday.ESTAVEL + 1), "Colorindo")


if __name__ == "__main__":
    unittest.main()
