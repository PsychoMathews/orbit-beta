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
        monday._cfg.update(token="", eu=None, geral="", ilha="", auto=False, atual=None, editar=False, compartilhada="",
                           conta="", editores=[], freela="")
        monday._limpar_cache()
        monday._estado.update(carregado=True, pagina="", pagina_desde=0.0, procurado=False, vistos=None, toquei=set())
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

    def test_o_quadro_geral_nao_ganha_nem_perde_linhas(self):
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

    def test_plano_sem_quadro_privado_cria_compartilhavel(self):
        self.pronto()
        self.falso.pode_privado = False
        criado = monday.criar_ilha()
        self.assertEqual(self.falso.quadros[criado["id"]]["tipo"], "share")
        self.assertEqual(len(monday.etapas()), 10)

    def test_sem_poder_criar_quadro_fechado_explica_e_nao_cria_aberto(self):
        self.pronto()
        self.falso.pode_privado = self.falso.pode_compartilhavel = False
        antes = set(self.falso.quadros)
        with self.assertRaises(monday.Erro) as e:
            monday.criar_ilha()
        self.assertIn("quadro fechado", str(e.exception))
        self.assertEqual(set(self.falso.quadros), antes)
        self.assertIsNone(monday.resumo()["ilha"])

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
        self.assertEqual(json.loads((self.equipe / "monday.json").read_text()), {"geral": "100", "ilha": criado["id"], "conta": "exemplo"})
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
        self.assertIn("ainda não está no quadro da ilha", d["erro"])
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


class Sozinho(Base):
    """Ligar o Monday é um passo só: conectar. O resto o Orbit acha."""

    def test_conectar_acha_o_quadro_geral(self):
        monday.conectar(Falso.TOKEN)
        r = monday.resumo()
        self.assertEqual((r["geral"]["id"], r["geral"]["nome"], r["ilha"]), ("100", "Jobs (geral)", None))
        self.assertEqual(json.loads((self.equipe / "monday.json").read_text()), {"geral": "100", "conta": "exemplo"})
        self.assertEqual(len(monday.info()["jobs"]), 4)

    def test_com_dois_candidatos_a_pessoa_escolhe_da_lista(self):
        self.falso.quadros["200"] = {**self.falso.quadros["100"], "name": "Jobs do ano passado", "itens": []}
        monday.conectar(Falso.TOKEN)
        self.assertIsNone(monday.resumo()["geral"])
        lista = monday.quadros()
        self.assertEqual([(q["id"], q["provavel"]) for q in lista], [("100", True), ("200", True)])  # sem subelementos nem documentos
        self.assertEqual(lista[0]["pasta"], "Produção")
        monday.configurar({"geral": "200"})
        self.assertEqual(monday.resumo()["geral"]["nome"], "Jobs do ano passado")

    def test_a_lista_de_quadros_vale_por_um_tempo(self):
        monday.conectar(Falso.TOKEN)
        antes = self.falso.chamadas.count("OrbitQuadros")
        monday.quadros(); monday.quadros()
        self.assertEqual(self.falso.chamadas.count("OrbitQuadros"), antes)
        monday.quadros(novo=True)
        self.assertEqual(self.falso.chamadas.count("OrbitQuadros"), antes + 1)

    def test_acha_o_quadro_da_ilha_que_ja_existe(self):
        monday.conectar(Falso.TOKEN)
        criado = monday.criar_ilha()
        self.falso.quadros[criado["id"]]["membros"].add("2")
        (self.equipe / "monday.json").unlink()   # sem nada combinado (a pasta da equipe estava fora do ar)
        self.zerar()
        monday.conectar(Falso.TOKEN2)
        r = monday.resumo()
        self.assertEqual((r["geral"]["id"], r["ilha"]["id"]), ("100", criado["id"]))

    def test_quadro_com_o_nome_mas_sem_as_colunas_nao_serve(self):
        self.falso.quadros["300"] = {**self.falso.quadros["100"], "name": "Ilha de Edicao", "itens": []}
        monday.conectar(Falso.TOKEN)
        self.assertIsNone(monday.resumo()["ilha"])

    def test_quem_ja_estava_conectado_tambem_acha(self):
        monday.conectar(Falso.TOKEN)
        (self.equipe / "monday.json").unlink()
        monday._cfg.update(geral="", conta="")  # conectou numa versão que ainda não procurava
        monday._estado["procurado"] = False   # o Orbit foi reaberto
        d = monday.info()
        self.assertEqual((d["geral"]["id"], len(d["jobs"])), ("100", 4))
        self.assertEqual(json.loads((self.equipe / "monday.json").read_text()), {"geral": "100", "conta": "exemplo"})
        antes = self.falso.chamadas.count("OrbitQuadros")
        monday._cfg.update(geral="")
        (self.equipe / "monday.json").unlink()
        monday.info()                          # só procura uma vez por vez que o Orbit abre
        self.assertEqual(self.falso.chamadas.count("OrbitQuadros"), antes)

    def test_a_pagina_do_token(self):
        self.assertEqual(monday.pagina_do_token(), "https://auth.monday.com/login")   # o primeiro Orbit da equipe
        monday.conectar(Falso.TOKEN)
        self.assertEqual(monday.resumo()["paginaToken"], "https://exemplo.monday.com/apps/manage/tokens")
        self.zerar()   # outro computador, antes de conectar: o endereço da conta veio da pasta da equipe
        self.assertEqual(monday.resumo()["paginaToken"], "https://exemplo.monday.com/apps/manage/tokens")
        (self.equipe / "monday.json").write_text(json.dumps({"conta": "outro.site/x?"}))
        self.assertEqual(monday.pagina_do_token(), "https://auth.monday.com/login")   # endereço estranho não vira link

    def test_o_token_copiado_do_monday_conecta(self):
        self.assertEqual(monday.conectar(Falso.TOKEN_COPIADO)["nome"], "Ana Editora")

    def test_nenhuma_conta_compartilhada_vale_para_a_equipe(self):
        self.pronto()
        monday.configurar({"compartilhada": "edicao ilha"})
        self.assertEqual(json.loads((self.equipe / "monday.json").read_text())["compartilhada"], "edicao ilha")
        monday.configurar({"compartilhada": ""})
        self.assertNotIn("compartilhada", json.loads((self.equipe / "monday.json").read_text()))
        self.assertEqual(monday.resumo()["compartilhada"], "")
        self.assertEqual([p["nome"] for p in monday.pessoas()], ["Ana Editora", "Beto Colorista", "Caio Atendimento", "edicao ilha"])


class Incluir(Base):
    """O quadro da ilha é privado: quem já está nele inclui quem da equipe ligou o Monday."""

    def setUp(self):
        super().setUp()
        self.pronto()
        self.ilha = monday.criar_ilha()["id"]

    def test_quem_esta_no_quadro_inclui_quem_falta(self):
        self.assertEqual(monday.incluir_na_ilha(["2", None, "1"], agora=1000), ["2"])
        self.assertEqual(self.falso.quadros[self.ilha]["membros"], {"1", "2"})
        self.zerar()
        monday.conectar(Falso.TOKEN2)   # o segundo Orbit não fez nada além de conectar
        d = monday.info()
        self.assertEqual((d["erro"], d["ilha"]["id"]), ("", self.ilha))

    def test_sem_gente_nova_nao_chama_o_monday(self):
        monday.incluir_na_ilha(["2"], agora=1000)
        antes = len(self.falso.chamadas)
        self.assertEqual(monday.incluir_na_ilha(["2"], agora=5000), [])
        self.assertEqual(monday.incluir_na_ilha([], agora=5000), [])
        self.assertEqual(len(self.falso.chamadas), antes)

    def test_confere_no_maximo_a_cada_dois_minutos(self):
        self.assertEqual(monday.incluir_na_ilha(["2"], agora=1000), ["2"])
        self.assertEqual(monday.incluir_na_ilha(["3"], agora=1050), [])
        self.assertEqual(monday.incluir_na_ilha(["3"], agora=1000 + monday.ESPERA_INCLUIR), ["3"])

    def test_numero_que_nao_e_da_conta_fica_de_fora(self):
        self.assertEqual(monday.incluir_na_ilha(["777", "2"], agora=1000), ["2"])
        self.assertNotIn("777", self.falso.quadros[self.ilha]["membros"])
        antes = len(self.falso.chamadas)
        self.assertEqual(monday.incluir_na_ilha(["777"], agora=9000), [])
        self.assertEqual(len(self.falso.chamadas), antes)

    def test_quem_nao_pode_convidar_nao_insiste(self):
        self.falso.pode_convidar = False
        self.assertEqual(monday.incluir_na_ilha(["2"], agora=1000), [])
        antes = len(self.falso.chamadas)
        self.assertEqual(monday.incluir_na_ilha(["2"], agora=9000), [])
        self.assertEqual(len(self.falso.chamadas), antes)

    def test_quem_nao_enxerga_o_quadro_nao_inclui_ninguem(self):
        self.zerar()
        monday.conectar(Falso.TOKEN2)
        self.assertEqual(monday.incluir_na_ilha(["3"], agora=1000), [])
        self.assertNotIn("OrbitIncluir", self.falso.chamadas)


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
        self.assertEqual(next(j for j in monday.jobs(novo=True) if j["id"] == "12")["pos"], ["1"])   # saiu da pós também

    def test_status_editavel_pela_aba(self):
        monday.definir_status("13", "em validacao")  # sem acento e minúsculo: acha a etiqueta certa
        self.assertEqual(self.status("13"), "Em validação")
        with self.assertRaises(monday.Erro):
            monday.definir_status("13", "Inventado")
        self.assertEqual([o["nome"] for o in monday.info()["statusOpcoes"]][:4], ["Fila", "Em validação", "Aguardando cliente", "Editar/ Ajustar"])

    def test_comecar_e_aprontar_mudam_o_quadro_geral(self):
        self.assertEqual(monday.comecar("13")["aviso"], "")
        self.assertEqual(self.status("13"), "Em andamento")
        self.assertEqual(monday.pronta("13")["aviso"], "")
        self.assertEqual(self.status("13"), "Revisão interna")

    def test_status_que_o_quadro_nao_tem_vira_aviso(self):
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


class Ligacao(Base):
    """A etapa da ilha e o Status do quadro geral andam juntos. A edição marca Em andamento, Revisão interna e Link
    disponível; o atendimento marca Editar, Ajustar, Em validação, Aprovado."""
    ST = {"Fila": 0, "Em validação": 1, "Aguardando cliente": 2, "Editar/ Ajustar": 3, "Revisão interna": 4, "Aprovado": 6,
          "Em andamento": 7, "Link disponível": 8, "Stand by": 9, "Editar": 10, "Ajustar": 11}

    def setUp(self):
        super().setUp()
        self.pronto()
        monday.criar_ilha()

    def etapa(self, job):
        return next(i["etapa"] for i in monday.ilha(novo=True) if i["job"] == job)

    def status(self, job):
        return next(j["status"]["nome"] for j in monday.jobs(novo=True) if j["id"] == job)

    def atendimento(self, job, rotulo):
        """Alguém muda o Status direto no Monday."""
        next(i for i in self.falso.quadros["100"]["itens"] if i["id"] == job)["v"]["st"] = self.ST[rotulo]

    def test_a_regra(self):
        casos = {("Editando", "Fila"): (None, "Em andamento"), ("Na fila", "Editar"): (None, None),
                 ("Enviado", "Editar"): ("Na fila", None), ("Enviado", "Ajustar"): ("Ajustes", None),
                 ("Na fila", "Ajustar"): ("Ajustes", None), ("Ajustes", "Ajustar"): (None, None),
                 ("Colorindo", "Em andamento"): (None, None), ("Ajustes", "Em andamento"): (None, None),
                 ("Revisão interna", "Em andamento"): (None, "Revisão interna"), ("Enviado", "Revisão interna"): (None, "Link disponível"),
                 ("Na fila", "Link disponível"): ("Enviado", None), ("Aprovado", "Em andamento"): ("Editando", None),
                 ("Editando", "Em validação"): ("Enviado", None), ("Na fila", "Em validação"): (None, None),
                 ("Enviado", "Aprovado"): ("Aprovado", None), ("Aprovado", "Aprovado"): (None, None),
                 ("Editando", "Stand by"): (None, None), ("Enviado", "Aguardando cliente"): (None, None),
                 ("Enviado", "Editar/ Ajustar"): ("Ajustes", None), ("Na fila", "Editar / Ajustar"): (None, None),
                 ("Editando", "EM ANDAMENTO"): (None, None), ("Enviado", "link disponivel"): (None, None)}
        for (etapa, status), esperado in casos.items():
            self.assertEqual(monday.ligar(etapa, status), esperado, (etapa, status))

    def test_mudar_a_etapa_muda_o_status_na_hora(self):
        for etapa, status in [("Colorindo", "Em andamento"), ("Revisão interna", "Revisão interna"), ("Enviado", "Link disponível"),
                              ("Ajustes", "Em andamento")]:
            self.assertEqual(monday.definir_etapa("13", etapa)["aviso"], "")
            self.assertEqual(self.status("13"), status, etapa)
        monday.definir_etapa("13", "Aprovado")   # aprovar é do atendimento: a ilha não mexe no geral
        self.assertEqual(self.status("13"), "Em andamento")
        self.atendimento("13", "Editar")
        monday.definir_etapa("13", "Na fila")
        self.assertEqual(self.status("13"), "Editar")

    def test_o_atendimento_pede_ajuste_e_a_ilha_acompanha(self):
        monday.comecar("13"); monday.definir_etapa("13", "Enviado")
        self.atendimento("13", "Ajustar")
        self.assertEqual(monday.conciliar(agora=1000), [{"job": "13", "nome": "vídeo 2 - Depoimentos", "etapa": "Ajustes"}])
        self.assertEqual((self.etapa("13"), self.status("13")), ("Ajustes", "Ajustar"))   # pedido, ainda não começado
        monday.comecar("13")
        self.assertEqual((self.etapa("13"), self.status("13")), ("Ajustes", "Em andamento"))
        self.assertEqual(monday.conciliar(agora=5000), [])

    def test_editar_e_ajustar_sao_coisas_diferentes(self):
        monday.definir_etapa("13", "Enviado"); monday.definir_etapa("12", "Enviado")
        self.atendimento("13", "Editar"); self.atendimento("12", "Ajustar")
        monday.conciliar(agora=1000)
        self.assertEqual((self.etapa("13"), self.etapa("12")), ("Na fila", "Ajustes"))

    def test_validacao_e_aprovado_vem_do_atendimento(self):
        monday.comecar("13")
        self.atendimento("13", "Em validação")
        monday.conciliar(agora=1000)
        self.assertEqual(self.etapa("13"), "Enviado")
        self.atendimento("13", "Aprovado")
        monday.conciliar(agora=2000)
        self.assertEqual((self.etapa("13"), self.status("13")), ("Aprovado", "Aprovado"))

    def test_mudanca_feita_direto_no_quadro_da_ilha_chega_ao_geral(self):
        monday.comecar("13")
        ilha = self.falso.quadros[monday.resumo()["ilha"]["id"]]
        coluna = next(c for c in ilha["columns"] if c["title"] == "Etapa")
        indice = next(int(i) for i, n in json.loads(coluna["settings_str"])["labels"].items() if n == "Revisão interna")
        ilha["itens"][0]["v"][coluna["id"]] = indice   # alguém trocou a etapa pelo Monday, sem o Orbit
        self.assertEqual(monday.conciliar(agora=1000), [{"job": "13", "nome": "vídeo 2 - Depoimentos", "status": "Revisão interna"}])
        self.assertEqual(self.status("13"), "Revisão interna")

    def test_cada_orbit_cuida_so_das_linhas_do_dono(self):
        monday.definir_etapa("13", "Enviado")
        self.falso.quadros[monday.resumo()["ilha"]["id"]]["membros"].add("2")
        self.atendimento("13", "Ajustar")
        self.zerar()
        monday.conectar(Falso.TOKEN2)   # o Beto não está no vídeo 13
        self.assertEqual(monday.conciliar(agora=1000), [])
        self.assertEqual(self.etapa("13"), "Enviado")

    def test_confere_no_maximo_a_cada_dois_minutos_e_nao_insiste_no_que_falhou(self):
        monday.definir_etapa("13", "Enviado")
        self.atendimento("13", "Ajustar")
        self.assertEqual(len(monday.conciliar(agora=1000)), 1)
        self.atendimento("13", "Aprovado")
        self.assertEqual(monday.conciliar(agora=1050), [])
        self.assertEqual(len(monday.conciliar(agora=1000 + monday.ESPERA_CONCILIAR)), 1)
        # o quadro geral sem o rótulo que a etapa pede: tenta uma vez só
        monday.definir_etapa("12", "Editando")
        coluna = next(c for c in self.falso.quadros["100"]["columns"] if c["id"] == "st")
        ajustes = json.loads(coluna["settings_str"]); del ajustes["labels"]["4"]
        coluna["settings_str"] = json.dumps(ajustes)
        ilha = self.falso.quadros[monday.resumo()["ilha"]["id"]]
        etapa = next(c for c in ilha["columns"] if c["title"] == "Etapa")
        linha = next(i for i in ilha["itens"] if i["name"].startswith("vídeo 1"))
        linha["v"][etapa["id"]] = next(int(i) for i, n in json.loads(etapa["settings_str"])["labels"].items() if n == "Revisão interna")
        monday._cache.update(quadros={})
        self.assertEqual(monday.conciliar(agora=9000), [])
        antes = self.falso.chamadas.count("OrbitMudar")
        self.assertEqual(monday.conciliar(agora=19000), [])
        self.assertEqual(self.falso.chamadas.count("OrbitMudar"), antes)

    def test_repassar_um_video_para_outra_pessoa(self):
        r = monday.atribuir("21", "2")   # "Reels de verão": só a conta compartilhada na pós
        self.assertEqual((r["etapa"], r["editores"], r["aviso"]), ("Na fila", ["2"], ""))
        job = next(j for j in monday.jobs(novo=True) if j["id"] == "21")
        self.assertEqual((job["pos"], job["status"]["nome"]), (["9", "2"], "Fila"))   # entrou na pós; o Status não mudou
        self.assertFalse(next(j for j in monday.info(novo=True)["jobs"] if j["id"] == "21")["livre"])
        monday.configurar({"compartilhada": "edicao ilha"})
        self.assertEqual(monday.info()["deTodos"], ["9"])   # a conta de todo mundo não entra na lista de repasse
        monday.atribuir("21", "2")   # de novo: não duplica
        self.assertEqual(next(j for j in monday.jobs(novo=True) if j["id"] == "21")["pos"], ["9", "2"])
        with self.assertRaises(monday.Erro):
            monday.atribuir("21", "777")

    def test_por_e_tirar_quem_eu_quiser(self):
        pos = lambda job: next(j for j in monday.jobs(novo=True) if j["id"] == job)["pos"]
        monday.configurar({"compartilhada": "edicao ilha"})
        monday.atribuir("21", "2"); monday.atribuir("21", "3")           # dois no vídeo
        self.assertEqual((monday.tirar("21", "3")["editores"], pos("21")), (["2"], ["9", "2"]))   # tira um, fica o outro
        monday.atribuir("21", "1")                                         # eu entro, sem começar
        self.assertIsNone(monday.resumo()["atual"])
        r = monday.tirar("21", "2")                                        # e passo adiante tirando o outro
        self.assertEqual((r["editores"], r["etapa"], r["aviso"], pos("21")), (["1"], "Na fila", "", ["9", "1"]))
        r = monday.tirar("21", "1")                                        # ninguém: a linha fica, volta a ser "sem editor"
        self.assertEqual((r["editores"], pos("21")), ([], ["9"]))
        self.assertTrue(next(j for j in monday.info(novo=True)["jobs"] if j["id"] == "21")["livre"])
        monday.tirar("21", "3")                                            # quem não está: nada acontece

    def test_tirar_quem_so_esta_na_pos_do_quadro_geral(self):
        self.assertIn("2", next(j for j in monday.jobs() if j["id"] == "13")["pos"])   # sem linha na ilha
        r = monday.tirar("13", "2")
        self.assertEqual((r["editores"], r["aviso"]), ([], ""))
        self.assertNotIn("2", next(j for j in monday.jobs(novo=True) if j["id"] == "13")["pos"])
        self.assertEqual(monday.ilha(novo=True), [])

    def test_quem_foi_tirado_do_video_atual_deixa_de_estar_nele(self):
        monday.comecar("13")
        ilha = self.falso.quadros[monday.resumo()["ilha"]["id"]]
        coluna = next(c for c in ilha["columns"] if c["type"] == "people")
        ilha["itens"][0]["v"][coluna["id"]] = []   # outra pessoa me tirou
        monday.conciliar(agora=1000)
        self.assertIsNone(monday.resumo()["atual"])

    def test_comecar_tambem_poe_na_pos(self):
        monday.comecar("21")
        self.assertEqual(next(j for j in monday.jobs(novo=True) if j["id"] == "21")["pos"], ["9", "1"])


class Editores(Base):
    """A lista de "Repassar para": todos os editores, inclusive quem ainda não pegou nenhum vídeo."""

    def nomes(self):
        return [p["nome"] for p in monday.editores()["pessoas"]]

    def test_sem_equipe_nem_escolha_vale_a_conta_inteira(self):
        self.pronto()
        monday.configurar({"compartilhada": "edicao ilha"})
        self.assertEqual(monday.editores()["fonte"], "conta")
        self.assertEqual(self.nomes(), ["Ana Editora", "Beto Colorista", "Caio Atendimento"])   # sem a conta de todo mundo
        self.assertEqual([p["nome"] for p in monday.info()["editores"]], self.nomes())

    def test_uma_equipe_pos_no_monday_e_a_lista(self):
        self.falso.equipes.append({"id": "t2", "name": "Pós", "users": ["2", "1", "9"]})
        self.pronto()
        monday.configurar({"compartilhada": "edicao ilha"})
        e = monday.editores()
        self.assertEqual((e["fonte"], e["equipe"], self.nomes()), ("equipe", "Pós", ["Ana Editora", "Beto Colorista"]))
        antes = self.falso.chamadas.count("OrbitEquipes")
        monday.editores(); monday.info()
        self.assertEqual(self.falso.chamadas.count("OrbitEquipes"), antes)   # vale por uma hora

    def test_escolhidos_em_ajustes_da_equipe_valem_para_todos(self):
        self.falso.equipes.append({"id": "t2", "name": "Ilha", "users": ["1"]})
        self.pronto()
        monday.configurar({"editores": ["2", "3", "777", "2"]})
        self.assertEqual((monday.editores()["fonte"], self.nomes()), ("escolhidos", ["Beto Colorista", "Caio Atendimento"]))
        self.assertEqual(json.loads((self.equipe / "monday.json").read_text())["editores"], ["2", "3"])
        self.zerar()
        monday.conectar(Falso.TOKEN2)   # outro computador
        self.assertEqual((self.nomes(), monday.resumo()["editoresEscolhidos"]), (["Beto Colorista", "Caio Atendimento"], ["2", "3"]))
        monday.configurar({"editores": []})   # ninguém escolhido: volta para a equipe do Monday
        self.assertNotIn("editores", json.loads((self.equipe / "monday.json").read_text()))
        self.assertEqual((monday.editores()["fonte"], self.nomes()), ("equipe", ["Ana Editora"]))

    def test_cada_video_sabe_de_quem_e_subtarefa(self):
        self.pronto()
        por = {j["id"]: j["pais"] for j in monday.jobs()}
        self.assertEqual(por["12"], [{"id": "10", "nome": "Endomarketing"}, {"id": "11", "nome": "Série Estágio"}])
        self.assertEqual(por["21"], [])


class Novidades(Base):
    """O que muda nos meus vídeos vira notificação; o que eu mesmo mudei pelo Orbit, não."""

    def setUp(self):
        super().setUp()
        self.pronto()

    def item(self, job):
        return next(i for i in self.falso.quadros["100"]["itens"] if i["id"] == job)

    def ver(self):
        monday._limpar_cache()
        return monday.novidades()

    def test_a_primeira_vez_so_tira_o_retrato(self):
        self.assertEqual(self.ver(), [])
        self.assertEqual(self.ver(), [])

    def test_puseram_um_video_comigo(self):
        self.ver()
        self.item("13")["v"]["pos"] = ["2", "1"]
        (n,) = self.ver()
        self.assertEqual((n["job"], n["tipo"]), ("13", "entrou"))
        self.assertIn("vídeo 2 - Depoimentos (Banco Azul)", n["texto"])
        self.assertIn("Status: Fila", n["texto"])
        self.assertTrue(n["link"])
        self.assertEqual(self.ver(), [])  # avisa uma vez só

    def test_o_status_de_um_video_meu_mudou(self):
        self.ver()
        self.item("12")["v"]["st"] = 11
        (n,) = self.ver()
        self.assertEqual((n["job"], n["tipo"]), ("12", "status"))
        self.assertIn("mudou para Ajustar", n["texto"])
        self.item("13")["v"]["st"] = 11  # vídeo de outra pessoa: não é comigo
        self.assertEqual(self.ver(), [])

    def test_me_tiraram_ou_o_video_fechou(self):
        self.ver()
        self.item("20")["v"]["pos"] = ["2"]
        self.item("12")["v"]["st"] = 101
        tipos = {n["job"]: n["tipo"] for n in self.ver()}
        self.assertEqual(tipos, {"20": "saiu", "12": "fechou"})

    def test_o_que_eu_mudei_pelo_orbit_nao_me_avisa(self):
        monday.criar_ilha()
        self.ver()
        monday.definir_status("12", "Revisão interna")
        monday.atribuir("13", "1")
        self.assertEqual(self.ver(), [])
        self.item("12")["v"]["st"] = 11  # depois disso, o que os outros mudam volta a avisar
        self.assertEqual([n["tipo"] for n in self.ver()], ["status"])

    def test_o_retrato_sobrevive_a_fechar_o_orbit(self):
        self.ver()
        self.item("12")["v"]["st"] = 11  # mudou com o Orbit fechado
        monday._estado.update(vistos=None, toquei=set())
        self.assertEqual([n["tipo"] for n in self.ver()], ["status"])

    def test_muita_coisa_de_uma_vez_vira_um_aviso_so(self):
        self.ver()
        for n in range(6):
            self.falso.quadros["100"]["itens"].append({"id": str(60 + n), "name": f"Corte {n}", "parent": None, "group": "g_loja",
                                                      "v": {"st": 0, "pos": ["1"]}})
        (n,) = self.ver()
        self.assertEqual(n["tipo"], "varios")
        self.assertIn("6 novidades", n["texto"])

    def test_a_conta_de_todo_mundo_nao_recebe(self):
        monday.configurar({"compartilhada": "Ana Editora"})
        self.ver()
        self.item("13")["v"]["pos"] = ["1"]
        self.assertEqual(self.ver(), [])


class Freela(Base):
    """Quem é de fora entra pela conta "Freela": aparece em todo menu de editor e recebe vídeo como qualquer pessoa."""

    def setUp(self):
        super().setUp()
        self.falso.usuarios["7"] = "Freela Externo"
        self.pronto()
        monday.criar_ilha()

    def test_sem_conta_de_freela_nao_aparece_ninguem_a_mais(self):
        self.assertFalse([p for p in monday.editores()["pessoas"] if p.get("freela")])

    def test_a_conta_dos_freelas_aparece_no_fim_como_freela(self):
        self.assertEqual(monday.configurar({"freela": "freela externo"})["freela"], "freela externo")
        gente = monday.editores()["pessoas"]
        self.assertEqual(gente[-1], {"id": "7", "nome": "Freela", "freela": True})
        self.assertEqual(len([p for p in gente if p["id"] == "7"]), 1)

    def test_entra_mesmo_com_os_editores_escolhidos(self):
        monday.configurar({"freela": "Freela Externo", "editores": ["1", "2"]})
        self.assertEqual([p["id"] for p in monday.editores()["pessoas"]], ["1", "2", "7"])

    def test_vale_para_a_equipe_e_da_para_tirar(self):
        monday.configurar({"freela": "Freela Externo"})
        self.zerar()
        monday.conectar(Falso.TOKEN2)
        self.assertEqual(monday.resumo()["freela"], "Freela Externo")
        monday.configurar({"freela": ""})
        self.assertEqual(monday.resumo()["freela"], "")

    def test_video_com_o_freela_tem_dono(self):
        monday.configurar({"freela": "Freela Externo"})
        monday.atribuir("21", "7")
        job = next(j for j in monday.info(novo=True)["jobs"] if j["id"] == "21")
        self.assertIn("7", job["editores"])
        self.assertFalse(job["livre"])

