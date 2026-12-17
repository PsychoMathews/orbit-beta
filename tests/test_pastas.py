"""Testes de `friday/pastas.py`: os testes do Gerador de Pastas (Rust) traduzidos um a um.

* `TesteRegras`   = `src-tauri/tests/regras.rs` (casos extraídos do motor antigo).
* `TesteParidade` = `src-tauri/tests/paridade.rs` (compara com o motor antigo em bash).
* `TesteComandos` = a cola de `comandos.rs`, que no Rust não tem teste (extras deste porte).

Tudo roda em pastas temporárias. NADA aqui lê ou escreve no servidor de verdade: durante os
testes `GERADOR_RAIZ` aponta para uma pasta temporária e a busca por volumes fica bloqueada.

Rodar:  .venv/bin/python -m unittest tests.test_pastas -v
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest import mock

from friday import pastas
from friday.pastas import Contexto, Erro, Template

_guardado = {}


def setUpModule():
    # Cinto e suspensório: os testes nunca procuram (nem acham) o servidor de verdade.
    _guardado["tmp"] = tempfile.TemporaryDirectory()
    _guardado["env"] = os.environ.get("GERADOR_RAIZ")
    _guardado["candidatos"] = pastas._candidatos
    os.environ["GERADOR_RAIZ"] = _guardado["tmp"].name

    def proibido():
        raise AssertionError("os testes não podem procurar o servidor de verdade")

    pastas._candidatos = proibido
    pastas.esquecer_raiz()


def tearDownModule():
    pastas._candidatos = _guardado["candidatos"]
    if _guardado["env"] is None:
        os.environ.pop("GERADOR_RAIZ", None)
    else:
        os.environ["GERADOR_RAIZ"] = _guardado["env"]
    pastas.esquecer_raiz()
    _guardado["tmp"].cleanup()


def ctx(raiz) -> Contexto:
    return Contexto(raiz=Path(raiz), ano=2026, mes_atual="11_2026", hoje="2026-11-05", livre=None)


# Estrutura do motor antigo (`criar_estrutura`), folha a folha.
ESTRUTURA_ANTIGA = [
    "01_PROJETO/Briefing", "01_PROJETO/Roteiro", "01_PROJETO/Refs",
    "02_BRUTOS/Camera", "02_BRUTOS/Fotos", "02_BRUTOS/Inserts",
    "03_AUDIO/Trilhas", "03_AUDIO/SFX", "03_AUDIO/Locucao",
    "04_DESIGN/KV/AI", "04_DESIGN/KV/PSD", "04_DESIGN/KV/RENDER",
    "04_DESIGN/GC/AI", "04_DESIGN/GC/PSD", "04_DESIGN/GC/RENDER",
    "04_DESIGN/Lettering/AI", "04_DESIGN/Lettering/PSD", "04_DESIGN/Lettering/RENDER",
    "04_DESIGN/Vinheta/AI", "04_DESIGN/Vinheta/PSD", "04_DESIGN/Vinheta/RENDER",
    "04_DESIGN/Thumb/AI", "04_DESIGN/Thumb/PSD", "04_DESIGN/Thumb/RENDER",
    "05_EDICAO/Davinci", "05_EDICAO/After",
    "06_RENDER/OFFLINE", "06_RENDER/ONLINE",
]


def criar_projeto(c: Contexto, local: str, nome: str) -> Path:
    return pastas.criar_projeto(c, local, nome, Template.padrao_embutido())


def arvore_de(p: Path) -> list:
    """Todas as pastas e arquivos sob `p`, relativos e ordenados."""
    v = []

    def r(d: Path):
        for e in d.iterdir():
            v.append(e.relative_to(p).as_posix())
            if e.is_dir():
                r(e)

    r(p)
    v.sort()
    return v


def mk(base: Path, rels) -> None:
    for r in rels:
        (base / r).mkdir(parents=True, exist_ok=True)


class Base(unittest.TestCase):
    def tmp(self) -> Path:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        return Path(t.name)

    def erro(self, codigo, f, *a, **k) -> Erro:
        """`matches!(f(...), Err(Erro::<codigo>(..)))`; devolve o erro."""
        with self.assertRaises(Erro) as cm:
            f(*a, **k)
        self.assertEqual(cm.exception.codigo, codigo)
        return cm.exception


class TesteRegras(Base):
    """`tests/regras.rs`, na mesma ordem e com os mesmos nomes."""

    # ---------- nomes ----------
    def test_sanitiza_como_o_motor(self):
        sanitiza = pastas.sanitiza
        self.assertEqual(sanitiza("  limite garantido  "), "LIMITE_GARANTIDO")
        self.assertEqual(sanitiza("episódio 1"), "EPISÓDIO_1")
        self.assertEqual(sanitiza("a/b:c"), "A-B-C")
        self.assertEqual(sanitiza("a  __  b"), "A_B")
        self.assertEqual(sanitiza("__x__"), "X")
        self.assertEqual(sanitiza("   "), "")
        # NFD (como o Finder às vezes grava) vira NFC.
        self.assertEqual(sanitiza("e\u0301"), "\u00c9")

    def test_chave_ignora_acento_caixa_e_espaco(self):
        chave = pastas.chave
        self.assertEqual(chave("EPISODIO_1"), chave("EPISÓDIO_1"))
        self.assertEqual(chave("MINUTO IAGENTE"), chave("minuto_iagente"))
        self.assertEqual(chave(" _a  b_ "), "A_B")
        self.assertNotEqual(chave("ITAU"), chave("ITAU2"))

    def test_meses_e_validacao(self):
        self.assertEqual(pastas.mes("11_2026"), 202611)
        self.assertIsNone(pastas.mes("1_2026"))
        self.assertIsNone(pastas.mes("11-2026"))
        pastas.valida_local("ITAU/1534 Fee Mensal")  # ok: não levanta
        self.erro("LocalInvalido", pastas.valida_local, "ITAU/../X")
        self.erro("LocalInvalido", pastas.valida_local, "ITAU//X")
        self.erro("LocalInvalido", pastas.valida_local, "/etc")
        self.assertEqual(pastas.migalha("ITAU/09_2026", 2026), "ITAU › 09_2026")
        self.assertEqual(pastas.migalha("", 2026), "CLIENTES 2026")

    def test_nome_status_nao_repete_cliente(self):
        nome_status = pastas.nome_status
        self.assertEqual(nome_status("ITAU", "ITAU_PRIORIZACAO"), "ITAU_PRIORIZACAO")
        self.assertEqual(nome_status("ITAÚ", "ITAU"), "ITAU")
        self.assertEqual(nome_status("OCASULO", "ART_OF_SAFETY"), "OCASULO_ART_OF_SAFETY")
        self.assertEqual(nome_status("ITAU", "ITAUCARD"), "ITAU_ITAUCARD")

    def test_ordena_meses_recentes_primeiro(self):
        v = ["beta", "09_2026", "Alfa", "11_2026", "12_2025", "10_2026"]
        pastas.ordenar(v)
        self.assertEqual(v, ["11_2026", "10_2026", "09_2026", "12_2025", "Alfa", "beta"])

    # ---------- árvore ----------
    def test_lista_clientes_esconde_auxiliares(self):
        t = self.tmp()
        ano = t / "2026"
        mk(ano, ["ITAU", "OCASULO", "_ARQUIVO", "@Recycle", ".oculta", "abc"])
        (ano / "arquivo.txt").write_text("x")
        n = pastas.listar_nivel(ctx(t), "")
        nomes = [i["nome"] for i in n["itens"]]
        self.assertEqual(nomes, ["abc", "ITAU", "OCASULO"])
        self.assertFalse(n["pode_criar_aqui"])

    def test_esconde_pasta_que_ja_e_projeto(self):
        t = self.tmp()
        c = t / "2026/ITAU"
        mk(c, ["PROJ_VELHO/RENDER", "PROJ_VELHO/02_BRUTOS", "PROJ_NOVO/01_PROJETO", "PROJ_NOVO/06_RENDER",
               "GRUPO/so_uma/RENDER", "GRUPO/RENDER", "Outro/Audio", "Outro/1 Projetos"])
        self.assertTrue(pastas.ja_e_projeto(c / "PROJ_VELHO"))
        self.assertTrue(pastas.ja_e_projeto(c / "PROJ_NOVO"))
        self.assertTrue(pastas.ja_e_projeto(c / "Outro"))
        self.assertFalse(pastas.ja_e_projeto(c / "GRUPO"))
        self.assertEqual(pastas.navegaveis(c), ["GRUPO"])

    def test_atalho_do_mes_e_sugestoes(self):
        t = self.tmp()
        fee = t / "2026/ITAU/1534 Fee Mensal"
        mk(fee, ["09_2026/VELHO", "10_2026/MINUTO IAGENTE/X", "10_2026/PODCAST", "10_2026/_lixo"])
        c = ctx(t)

        n = pastas.listar_nivel(c, "ITAU/1534 Fee Mensal")
        self.assertEqual(n["atalho_mes"], "11_2026")
        nomes = [i["nome"] for i in n["itens"]]
        self.assertEqual(nomes, ["10_2026", "09_2026"])

        # Entrando no mês atual (ainda não existe): sugere os grupos do mês anterior (10_2026).
        n = pastas.listar_nivel(c, "ITAU/1534 Fee Mensal/11_2026")
        sug = [i["nome"] for i in n["itens"] if i["tipo"] == "sugestao"]
        self.assertEqual(sug, ["MINUTO IAGENTE", "PODCAST"])

        # Criado o mês com um grupo parecido, a sugestão some e o atalho também.
        mk(fee, ["11_2026/MINUTO_IAGENTE"])
        n = pastas.listar_nivel(c, "ITAU/1534 Fee Mensal/11_2026")
        sug = [i["nome"] for i in n["itens"] if i["tipo"] == "sugestao"]
        self.assertEqual(sug, ["PODCAST"])
        self.assertIsNone(pastas.listar_nivel(c, "ITAU/1534 Fee Mensal")["atalho_mes"])

    def test_nova_pasta_entra_na_equivalente(self):
        t = self.tmp()
        mk(t / "2026", ["ITAU/MINUTO IAGENTE"])
        c = ctx(t)
        self.assertEqual(pastas.nova_pasta_em(c, "", "itau"), "ITAU")
        self.assertEqual(pastas.nova_pasta_em(c, "", "nova marca"), "NOVA_MARCA")
        self.assertEqual(pastas.nova_pasta_em(c, "ITAU", "minuto_iagente"), "ITAU/MINUTO IAGENTE")
        self.erro("NomeVazio", pastas.nova_pasta_em, c, "", "  ")
        # Nada foi criado no disco.
        self.assertFalse((t / "2026/NOVA_MARCA").exists())

    # ---------- criação ----------
    def test_cria_estrutura_completa_e_status(self):
        t = self.tmp()
        c = ctx(t)
        p = criar_projeto(c, "OCASULO/ART OF SAFETY", "episódio 1")
        self.assertEqual(p, t / "2026/OCASULO/ART OF SAFETY/EPISÓDIO_1")
        # Mesmas pastas do motor antigo, nem uma a mais, nem uma a menos.
        esperado = set()
        for rel in ESTRUTURA_ANTIGA:
            partes = rel.split("/")
            for i in range(1, len(partes) + 1):
                esperado.add("/".join(partes[:i]))
        esperado.add("06_RENDER/STATUS.txt")
        self.assertEqual(arvore_de(p), sorted(esperado))
        s = (p / "06_RENDER/STATUS.txt").read_bytes().decode("utf-8")
        self.assertTrue(s.startswith("Projeto: OCASULO_EPISÓDIO_1\nLocal: OCASULO › ART OF SAFETY\nCriado em: 2026-11-05\n"))
        # Byte a byte igual ao heredoc do motor antigo.
        self.assertEqual(
            s,
            "Projeto: OCASULO_EPISÓDIO_1\nLocal: OCASULO › ART OF SAFETY\nCriado em: 2026-11-05\n\n"
            "Histórico de versões (preencher manualmente a cada exportação):\n"
            "--------------------------------------------------------------\n"
            "OFFLINE/  V1 -\nONLINE/   V1 -\n",
        )

    def test_nunca_sobrescreve_parecido(self):
        t = self.tmp()
        mk(t / "2026", ["ITAU/EPISÓDIO_1/sentinela"])
        c = ctx(t)
        self.erro("JaExiste", criar_projeto, c, "ITAU", "episodio 1")
        self.erro("ProjetoVazio", criar_projeto, c, "ITAU", " ")
        self.erro("SemCliente", criar_projeto, c, "", "X")
        self.erro("LocalInvalido", criar_projeto, c, "ITAU/..", "X")
        self.assertTrue((t / "2026/ITAU/EPISÓDIO_1/sentinela").is_dir())

    # ---------- log ----------
    def test_log_no_formato_antigo_com_versao(self):
        self.assertEqual(
            pastas.linha_log("2026-11-05 10:48:20", "deveza @ Fresh-Pro14", "iniciou o gerador", "2.0.0"),
            "2026-11-05 10:48:20 | deveza @ Fresh-Pro14 | iniciou o gerador | v2.0.0\n",
        )
        # Mensagem de erro com quebras vira uma linha só, como no log antigo.
        erro = str(Erro("JaExiste", "/X/27.10_MC_IRON"))
        l = pastas.linha_log("2026-10-27 14:24:04", "deveza @ M", f"ERRO ao criar em [MOVE CONCERTS]: {erro}", "2.0.0")
        self.assertEqual(l.count("\n"), 1)
        self.assertIn("(ou muito parecido): /X/27.10_MC_IRON Nada foi criado", l)
        mount = "/dev/disk3s1s1 on / (apfs, local)\n//matheus@MovID-NAS._smb._tcp.local/JOBS on /Volumes/JOBS (smbfs, nodev)\n"
        self.assertEqual(pastas.conta_da_montagem(mount, "/Volumes/JOBS"), "matheus")
        self.assertIsNone(pastas.conta_da_montagem(mount, "/Volumes/Public"))

    def test_log_ignora_nome_de_maquina_corrompido(self):
        self.assertEqual(pastas.nome_maquina_limpo("Mac-mini-de-Ivo\n"), "Mac-mini-de-Ivo")
        self.assertIsNone(pastas.nome_maquina_limpo("ï¿½}U"))
        self.assertIsNone(pastas.nome_maquina_limpo("  "))

    def test_log_grava_em_config_criando_a_pasta_e_acrescentando(self):
        t = self.tmp()
        pastas.log_registrar(t, "a @ m", "iniciou o gerador")
        pastas.log_registrar(t, "a @ m", "CRIOU: /x")
        texto = (t / "_CONFIG/_log.txt").read_bytes().decode("utf-8")
        linhas = texto.splitlines()
        self.assertEqual(len(linhas), 2)
        self.assertTrue(linhas[0].endswith(f"| a @ m | iniciou o gerador | v{pastas.VERSAO_APP}"))
        self.assertIn("| CRIOU: /x |", linhas[1])
        # _CONFIG começa com "_": continua fora da lista de clientes.
        c = ctx(t)
        (t / "2026").mkdir(parents=True, exist_ok=True)
        self.assertEqual(pastas.listar_nivel(c, "")["itens"], [])

    # ---------- escolher pasta no Finder ----------
    def test_pasta_escolhida_vira_local_do_ano(self):
        t = self.tmp()
        c = ctx(t)
        mes = t / "2026/ITAU/1534 Fee Mensal/11_2026/MINUTO IAGENTE"
        mes.mkdir(parents=True)
        for p in ["01_PROJETO", "06_RENDER/x"]:
            (mes / "ITAU_MINUTO_A" / p).mkdir(parents=True)
        (t / "2025/ITAU").mkdir(parents=True)

        self.assertEqual(pastas.local_de_caminho(c, mes), "ITAU/1534 Fee Mensal/11_2026/MINUTO IAGENTE")
        self.assertEqual(pastas.local_de_caminho(c, t / "2026"), "")
        # Caminho com ".." é resolvido antes de comparar.
        self.assertEqual(pastas.local_de_caminho(c, mes / "../../11_2026"), "ITAU/1534 Fee Mensal/11_2026")
        # Fora do ano atual.
        self.erro("ForaDoAno", pastas.local_de_caminho, c, t / "2025/ITAU")
        self.erro("ForaDoAno", pastas.local_de_caminho, c, Path("/Applications"))
        # Projeto, ou pasta dentro de um projeto.
        proj = mes / "ITAU_MINUTO_A"
        e = self.erro("DentroDeProjeto", pastas.local_de_caminho, c, proj)
        self.assertTrue(e.dados[0].endswith("MINUTO IAGENTE/ITAU_MINUTO_A"))
        self.erro("DentroDeProjeto", pastas.local_de_caminho, c, proj / "06_RENDER/x")

    # ---------- versão ----------
    # `versao_compara_numeros_nao_texto`, `versao_le_json_e_avisa_so_quando_ha_nova` e
    # `versao_link_fica_preso_em_config` testam `versao.rs` (aviso de atualização), que não
    # faz parte deste porte.

    # ---------- templates ----------
    def erro_de(self, id: str, texto: str) -> str:
        try:
            outro = Template.de_yaml(id, texto)
        except Erro as e:
            if e.codigo == "Template":
                return e.dados[1]
            outro = e
        self.fail(f"esperava erro de template, veio {outro!r}")

    def test_template_recusa_erros_antes_de_criar(self):
        erro_de = self.erro_de
        self.assertIn("pastas", erro_de("t", "nome: X\n"))
        self.assertIn("inválido", erro_de("t", "pastas:\n  A: [../fora]\n"))
        self.assertIn("inválido", erro_de("t", 'pastas:\n  A: ["b/../../c"]\n'))
        self.assertIn("desconhecida", erro_de("t", 'pastas:\n  "{{clinete}}": \n'))
        self.assertIn("sem fechar", erro_de("t", 'pastas: [A]\narquivos:\n  - caminho: A/x.txt\n    conteudo: "{{data"\n'))
        self.assertGreater(len(erro_de("t", "pastas: [A\n")), 0)

    def test_template_com_variaveis_e_arquivo(self):
        texto = (
            'nome: Podcast\npastas:\n  "{{projeto}}_CORTES": [Reels, Shorts]\n  RAW:\n'
            'arquivos:\n  - caminho: RAW/LEIA.txt\n    conteudo: "{{cliente}} {{mes}} {{ano}}"\n'
        )
        tpl = Template.de_yaml("podcast", texto)
        t = self.tmp()
        p = pastas.criar_projeto(ctx(t), "ITAU/11_2026", "ep 3", tpl)
        self.assertEqual(arvore_de(p), ["EP_3_CORTES", "EP_3_CORTES/Reels", "EP_3_CORTES/Shorts", "RAW", "RAW/LEIA.txt"])
        self.assertEqual((p / "RAW/LEIA.txt").read_bytes().decode("utf-8"), "ITAU 11_2026 2026")

    def test_catalogo_do_servidor_com_fallback(self):
        t = self.tmp()
        # Sem pasta _CONFIG: só o padrão embutido.
        c = pastas.carregar_templates(t)
        self.assertEqual(len(c.templates), 1)
        self.assertEqual(c.templates[0].id, "padrao")
        self.assertEqual(c.avisos, [])

        dir = t / "_CONFIG/templates"
        dir.mkdir(parents=True)
        (dir / "podcast.yaml").write_text("nome: Podcast\npastas: [RAW]\n", encoding="utf-8")
        (dir / "quebrado.yml").write_text("pastas: [../x]\n", encoding="utf-8")
        (dir / "padrao.yaml").write_text("nome: Padrão do servidor\npastas: [A]\n", encoding="utf-8")
        (dir / "notas.txt").write_text("ignorar", encoding="utf-8")
        c = pastas.carregar_templates(t)
        ids = [x.id for x in c.templates]
        self.assertEqual(ids, ["padrao", "podcast"])
        self.assertEqual(c.templates[0].nome, "Padrão do servidor")
        self.assertEqual(len(c.avisos), 1)
        self.assertIn("quebrado.yml", c.avisos[0])
        self.erro("TemplateNaoEncontrado", c.buscar, "nao_existe")

        # Padrão quebrado no servidor: usa o embutido e avisa.
        (dir / "padrao.yaml").write_text('pastas: "{{x}}"\n', encoding="utf-8")
        c = pastas.carregar_templates(t)
        self.assertEqual(c.templates[0].nome, "Padrão")
        self.assertTrue(any("padrao.yaml" in a for a in c.avisos))

    def test_previa_mostra_o_que_e_novo_sem_criar(self):
        t = self.tmp()
        mk(t / "2026", ["ITAU/1534 Fee Mensal/10_2026", "ITAU/1534 Fee Mensal/11_2026/X_EXISTE/RENDER"])
        c = ctx(t)
        tpl = Template.padrao_embutido()
        p = pastas.previa_de(c, "ITAU/1534 Fee Mensal/12_2026/MINUTO IAGENTE", "limite garantido", tpl)
        marcas = [(x["nome"], x["existe"]) for x in p["partes"]]
        self.assertEqual(marcas, [("ITAU", True), ("1534 Fee Mensal", True), ("12_2026", False), ("MINUTO IAGENTE", False)])
        self.assertEqual(p["projeto"], "LIMITE_GARANTIDO")
        self.assertIsNone(p["conflito"])
        g = [(x["nome"], x["subpastas"]) for x in p["grupos"]]
        self.assertEqual(g, [("01_PROJETO", 3), ("02_BRUTOS", 3), ("03_AUDIO", 3), ("04_DESIGN", 20), ("05_EDICAO", 2), ("06_RENDER", 2)])
        self.assertEqual(p["arquivos"], ["06_RENDER/STATUS.txt"])
        # 6 grupos + 33 subpastas + o projeto + 2 intermediárias novas.
        self.assertEqual(p["pastas_novas"], 6 + 33 + 1 + 2)
        self.assertFalse((t / "2026/ITAU/1534 Fee Mensal/12_2026").exists())

        p = pastas.previa_de(c, "ITAU/1534 Fee Mensal/11_2026", "x existe", tpl)
        self.assertEqual(p["conflito"], "X_EXISTE")

    def test_criar_avisa_progresso(self):
        t = self.tmp()
        passos = []
        pastas.criar_projeto_com(
            ctx(t), "ITAU", "a", Template.padrao_embutido(), lambda f, tot, atual: passos.append((f, tot, atual))
        )
        _, total, _ = passos[0]
        self.assertEqual(passos[0][0], 0)
        self.assertEqual(passos[-1], (total, total, ""))
        self.assertTrue(any(p[2] == "06_RENDER/STATUS.txt" for p in passos))

    def test_pasta_livre_cria_dentro_da_pasta_escolhida(self):
        """Modo pasta livre (SSD sem servidor): o projeto nasce dentro da pasta escolhida,
        sem cliente/ano/mês, e nada é criado fora dela."""
        ssd = self.tmp()
        (ssd / "ART OF SAFETY").mkdir()
        c = replace(ctx(ssd), livre=ssd)
        nivel = pastas.listar_nivel(c, "")
        self.assertEqual(len(nivel["itens"]), 1)
        tpl = Template.padrao_embutido()
        feito = pastas.criar_projeto(c, "ART OF SAFETY", "aftermovie", tpl)
        self.assertEqual(feito, ssd / "ART OF SAFETY/AFTERMOVIE")
        self.assertTrue((feito / "02_BRUTOS/Camera").is_dir())
        self.assertFalse((ssd / "2026").exists())


# O motor antigo (bash). Só é LIDO daqui: o teste roda uma cópia dele numa pasta temporária.
MOTOR_ANTIGO = Path(
    os.environ.get(
        "GERADOR_MOTOR_ANTIGO",
        "/Volumes/Public/Geral/Gerador de pastas/legado/_MOTOR_NAO_APAGAR/gerador_pastas.sh",
    )
)


class TesteParidade(Base):
    """`tests/paridade.rs`. No Rust os dois testes são `#[ignore]` e rodam contra o servidor
    de verdade (só leitura). Aqui rodam contra um servidor falso numa pasta temporária."""

    def servidor_falso(self, ano: int) -> Path:
        """`<tmp>/CLIENTES` com um ano parecido com o do servidor. Devolve `<tmp>`."""
        t = self.tmp()
        a = t / "CLIENTES" / str(ano)
        mk(a, [r.format(A=ano, B=ano - 1) for r in [
            "ITAU/1534 Fee Mensal/09_{A}/VELHO",
            "ITAU/1534 Fee Mensal/10_{A}/MINUTO IAGENTE/X",
            "ITAU/1534 Fee Mensal/10_{A}/PODCAST",
            "ITAU/1534 Fee Mensal/10_{A}/_lixo",
            "ITAU/1534 Fee Mensal/11_{A}/MINUTO_IAGENTE",
            "ITAU/2077 Outro Fee/09_{A}/GRUPO A",
            "ITAU/2077 Outro Fee/10_{A}/GRUPO B",
            "ITAU/2077 Outro Fee/12_{B}/ANTIGO",
            "ITAU/PROJ_VELHO/RENDER", "ITAU/PROJ_VELHO/02_BRUTOS",
            "ITAU/Avulsos/so_uma/RENDER", "ITAU/Avulsos/RENDER",
            "OCASULO/ART OF SAFETY/EPISÓDIO_1/01_PROJETO", "OCASULO/ART OF SAFETY/EPISÓDIO_1/06_RENDER",
            "OCASULO/ART OF SAFETY/Séries/Temporada 1",
            "OCASULO/Outro/Audio", "OCASULO/Outro/1 Projetos",
            "abc", "_ARQUIVO", "@Recycle", ".oculta",
        ]])
        (a / "arquivo.txt").write_text("x")
        return t

    def menu_antigo(self, motor: Path, env: dict, local: str):
        out = subprocess.run(["/bin/bash", str(motor), "--menu", local], capture_output=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr.decode("utf-8", "replace"))
        linhas = out.stdout.decode("utf-8").split("\n")
        if linhas and linhas[-1] == "":
            linhas.pop()
        itens, atalho = [], None
        for l in linhas[2:]:
            l = pastas.nfc(l)
            if l.startswith("📅  Criar pasta do mês atual: "):
                atalho = l[len("📅  Criar pasta do mês atual: "):]
            elif l.endswith("   ·  novo neste mês"):
                itens.append("+" + l[: -len("   ·  novo neste mês")])
            elif not l.startswith(("✅", "📁", "←", "➕")):
                itens.append(l)
        return itens, atalho

    def motor_em(self, t: Path, mes_atual: str):
        """Põe uma cópia do motor antigo ao lado do `CLIENTES` falso de `t` e confere que é
        esse o servidor que ele acha. Devolve (motor, env, raiz)."""
        if sys.platform != "darwin" or not os.path.exists("/usr/bin/perl"):
            self.skipTest("o motor antigo só roda no macOS (bash + perl)")
        if not MOTOR_ANTIGO.is_file():
            self.skipTest(f"motor antigo não encontrado em {MOTOR_ANTIGO}")
        self.assertTrue((t / "CLIENTES").is_dir())
        # Ele sobe a árvore a partir de onde está e acha esse CLIENTES antes de procurar em /Volumes.
        (t / "_motor").mkdir()
        motor = t / "_motor" / "gerador_pastas.sh"
        shutil.copyfile(MOTOR_ANTIGO, motor)
        env = dict(os.environ, GERADOR_MES_ATUAL=mes_atual)
        onde = subprocess.run(["/bin/bash", str(motor), "--onde"], capture_output=True, env=env)
        raiz = Path(onde.stdout.decode("utf-8").strip())
        self.assertEqual(os.path.realpath(raiz), os.path.realpath(t / "CLIENTES"), "o motor antigo achou outra raiz")
        return motor, env, raiz

    def test_listagem_igual_ao_motor_antigo(self):
        # O motor antigo usa o ano de verdade (`date +%Y`); só o mês dá para fixar.
        ano = datetime.now().year
        mes_atual = f"11_{ano}"
        t = self.servidor_falso(ano)
        motor, env, raiz = self.motor_em(t, mes_atual)

        c = Contexto(raiz=raiz, ano=ano, mes_atual=mes_atual, hoje=f"{ano}-11-05")
        # Além da descida a partir dos clientes (como no Rust), confere um mês que ainda não existe.
        fila = [f"ITAU/2077 Outro Fee/{mes_atual}", ""]
        vistos = 0
        difs = []
        while fila:
            local = fila.pop()
            if vistos >= 40:
                break
            vistos += 1
            n = pastas.listar_nivel(c, local)
            novo = [("+" + i["nome"]) if i["tipo"] == "sugestao" else i["nome"] for i in n["itens"]]
            antigo, atalho = self.menu_antigo(motor, env, local)
            # A ordem alfabética do `sort` do bash depende de locale; compara conjunto + atalho.
            if sorted(antigo) != sorted(novo) or atalho != n["atalho_mes"]:
                difs.append(f"DIFERENTE em [{local}]\n  antigo: {antigo} {atalho}\n  novo:   {novo} {n['atalho_mes']}")
            for i in [i for i in n["itens"] if i["tipo"] == "pasta"][:3]:
                fila.append(i["nome"] if not local else f"{local}/{i['nome']}")
        self.assertGreater(vistos, 10)
        self.assertEqual(difs, [], f"{vistos} níveis comparados, {len(difs)} diferenças")

    def test_nova_pasta_e_criacao_iguais_ao_motor_antigo(self):
        """Extra (não existe no paridade.rs): `--nova-pasta` e `--criar` do motor antigo, cada
        um no seu servidor falso, contra `nova_pasta_em` e `criar_projeto`."""
        ano = datetime.now().year
        mes_atual = f"11_{ano}"
        t_antigo, t_novo = self.servidor_falso(ano), self.servidor_falso(ano)
        motor, env, _ = self.motor_em(t_antigo, mes_atual)
        c = replace(Contexto.agora(t_novo / "CLIENTES"), mes_atual=mes_atual)
        self.assertEqual(c.ano, ano)

        def antigo(*args):
            out = subprocess.run(["/bin/bash", str(motor), *args], capture_output=True, env=env)
            return out.returncode, pastas.nfc(out.stdout.decode("utf-8"))

        for local, nome in [
            ("", "itau"), ("", "nova marca"), ("", "  limite   garantido  "), ("", "a/b:c"), ("", "__x__"),
            ("ITAU", "1534 fee mensal"), ("ITAU/1534 Fee Mensal/10_%d" % ano, "minuto_iagente"),
            ("OCASULO/ART OF SAFETY", "episodio 1"), ("OCASULO/ART OF SAFETY", "se\u0301ries"),
            ("OCASULO/ART OF SAFETY", "épisódio  2"),
        ]:
            codigo, saida = antigo("--nova-pasta", local, nome)
            self.assertEqual((codigo, saida), (0, f"ENTRAR\t{pastas.nova_pasta_em(c, local, nome)}\n"), (local, nome))
        self.assertEqual(antigo("--nova-pasta", "ITAU", "   ")[0], 1)
        self.erro("NomeVazio", pastas.nova_pasta_em, c, "ITAU", "   ")

        # Criação: mesma árvore e mesmo STATUS.txt, byte a byte.
        local, nome = "OCASULO/ART OF SAFETY/Séries", "itaú  priorização: v2"
        codigo, saida = antigo("--criar", local, nome)
        self.assertEqual(codigo, 0)
        feito_antigo = Path(saida.rstrip("\n"))
        feito_novo = criar_projeto(c, local, nome)
        self.assertEqual(feito_antigo.relative_to(t_antigo), feito_novo.relative_to(t_novo))
        self.assertEqual(arvore_de(feito_antigo), arvore_de(feito_novo))
        self.assertEqual((feito_antigo / "06_RENDER/STATUS.txt").read_bytes(), (feito_novo / "06_RENDER/STATUS.txt").read_bytes())
        # Os dois recusam criar de novo ao lado de uma pasta parecida.
        self.assertEqual(antigo("--criar", local, "ITAU PRIORIZACAO- V2")[0], 1)
        self.erro("JaExiste", criar_projeto, c, local, "ITAU PRIORIZACAO- V2")

    def test_tempo_do_indice(self):
        t = self.tmp()
        ano = t / "2026"
        for cli in range(4):
            for grupo in range(3):
                for m in ("10_2026", "11_2026"):
                    for sub in range(2):
                        mk(ano / f"CLIENTE_{cli}/GRUPO {grupo}/{m}/SUB {sub}", ["PROJ_A/01_PROJETO", "PROJ_A/06_RENDER/ONLINE"])
        c = ctx(t)
        tamanhos = {}
        for prof in (4, 6):
            inicio = time.monotonic()
            v = pastas.indice_do_ano(c, prof)
            tamanhos[prof] = (len(v), sum(1 for e in v if e["projeto"]), time.monotonic() - inicio)
        # prof 4: cliente › grupo › mês › subgrupo. prof 6 chega nos projetos (e não entra neles).
        self.assertEqual(tamanhos[4][:2], (4 + 12 + 24 + 48, 0))
        self.assertEqual(tamanhos[6][:2], (4 + 12 + 24 + 48 + 48, 48))


class TesteComandos(Base):
    """A camada que a interface chama (`comandos.rs` + contrato do `api.ts`).
    No Rust essa cola não tem teste; estes são extras do porte."""

    def servidor(self):
        t = self.tmp()
        mk(t / "2026", ["ITAU/1534 Fee Mensal/10_2026/PODCAST", "ITAU/PROJ_VELHO/RENDER", "ITAU/PROJ_VELHO/02_BRUTOS"])
        return t, ctx(t)

    def log(self, raiz: Path) -> list:
        arq = raiz / "_CONFIG/_log.txt"
        return arq.read_bytes().decode("utf-8").splitlines() if arq.exists() else []

    def test_chaves_iguais_ao_api_ts(self):
        t, c = self.servidor()
        nivel = pastas.listar(None, "ITAU/1534 Fee Mensal/11_2026", ctx=c)
        self.assertEqual(set(nivel), {"local", "migalha", "pode_criar_aqui", "atalho_mes", "itens"})
        self.assertEqual(nivel["itens"], [{"nome": "PODCAST", "tipo": "sugestao"}])
        self.assertEqual(pastas.listar(None, "ITAU", ctx=c)["itens"], [{"nome": "1534 Fee Mensal", "tipo": "pasta"}])

        entradas = pastas.indice(ctx=c)
        self.assertEqual(entradas[0], {"local": "ITAU", "nome": "ITAU", "projeto": False})
        self.assertIn({"local": "ITAU/PROJ_VELHO", "nome": "PROJ_VELHO", "projeto": True}, entradas)
        self.assertEqual([e["local"] for e in entradas], sorted(e["local"] for e in entradas))

        catalogo = pastas.templates(ctx=c)
        self.assertEqual(set(catalogo), {"templates", "avisos"})
        self.assertEqual(catalogo["templates"], [{"id": "padrao", "nome": "Padrão", "descricao": "Estrutura padrão MovID para projetos de vídeo"}])

        p = pastas.previa(None, "ITAU/1534 Fee Mensal/11_2026", "ep 1", None, ctx=c)
        self.assertEqual(set(p), {"partes", "projeto", "conflito", "grupos", "arquivos", "pastas_novas"})
        self.assertEqual(p["partes"][-1], {"nome": "11_2026", "existe": False})
        self.assertEqual(p["grupos"][0], {"nome": "01_PROJETO", "subpastas": 3})
        self.erro("TemplateNaoEncontrado", pastas.previa, None, "ITAU", "x", "nao_existe", ctx=c)

        self.assertEqual(pastas.nova_pasta(None, "ITAU", "1534 fee mensal", ctx=c), "ITAU/1534 Fee Mensal")
        self.assertEqual(pastas.sanitizar("  limite garantido  "), "LIMITE_GARANTIDO")

        passos = []
        criado = pastas.criar(None, "ITAU/1534 Fee Mensal/11_2026", "ep 1", None, lambda f, tot, a: passos.append((f, tot, a)), ctx=c)
        self.assertEqual(set(criado), {"caminho", "projeto", "itens", "ms"})
        self.assertEqual(criado["caminho"], str(t / "2026/ITAU/1534 Fee Mensal/11_2026/EP_1"))
        self.assertEqual(criado["projeto"], "EP_1")
        self.assertEqual(criado["itens"], 39 + 1)
        self.assertIsInstance(criado["ms"], int)
        self.assertEqual(passos[-1], (40, 40, ""))
        self.assertTrue((t / "2026/ITAU/1534 Fee Mensal/11_2026/EP_1/06_RENDER/STATUS.txt").is_file())

        escolha = pastas.escolha_de_caminho(str(t / "2026/ITAU"), ctx=c)
        self.assertEqual(escolha, {"base": None, "local": "ITAU"})
        # Tudo o que sai é JSON puro.
        json.dumps([nivel, entradas, catalogo, p, criado, escolha])

    def test_criar_grava_criou_e_erro_no_log_do_servidor(self):
        t, c = self.servidor()
        criado = pastas.criar(None, "ITAU", "ep 1", ctx=c)
        e = self.erro("JaExiste", pastas.criar, None, "ITAU", "EP 1", ctx=c)
        self.erro("TemplateNaoEncontrado", pastas.criar, None, "ITAU", "outro", "nao_existe", ctx=c)
        linhas = self.log(t)
        self.assertEqual(len(linhas), 3)
        fim = f" | v{pastas.VERSAO_APP}"
        self.assertRegex(linhas[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \| \S.* @ \S+ \| CRIOU: ")
        self.assertTrue(linhas[0].endswith(f" | CRIOU: {criado['caminho']}{fim}"))
        # A mensagem de erro (com quebras de linha) vira uma linha só.
        um_so = " ".join(s.strip() for s in str(e).splitlines() if s.strip())
        self.assertTrue(linhas[1].endswith(f" | ERRO ao criar em [ITAU]: {um_so}{fim}"))
        self.assertIn(' | ERRO ao criar em [ITAU]: Não encontrei o template "nao_existe". | v', linhas[2])
        # Nada foi sobrescrito nem criado a mais.
        self.assertEqual(pastas.navegaveis(t / "2026/ITAU"), ["1534 Fee Mensal"])
        self.assertFalse((t / "2026/ITAU/OUTRO").exists())

    def test_criar_segue_mesmo_se_o_aviso_de_progresso_falhar(self):
        t, c = self.servidor()

        def quebrado(feitos, total, atual):
            raise RuntimeError("a interface sumiu")

        criado = pastas.criar(None, "ITAU", "ep 2", None, quebrado, ctx=c)
        self.assertEqual(len(arvore_de(Path(criado["caminho"]))), 40)

    def test_pasta_livre_so_grava_log_com_servidor_montado(self):
        ssd = self.tmp()
        (ssd / "ART OF SAFETY").mkdir()
        # Sem servidor (a raiz injetada não existe): cria, usa o padrão embutido, não grava log.
        sem = ctx(ssd / "servidor_que_nao_existe")
        self.assertEqual(len(pastas.listar(str(ssd), "", ctx=sem)["itens"]), 1)
        criado = pastas.criar(str(ssd), "ART OF SAFETY", "aftermovie", ctx=sem)
        self.assertEqual(criado["caminho"], str(ssd / "ART OF SAFETY/AFTERMOVIE"))
        status = (ssd / "ART OF SAFETY/AFTERMOVIE/06_RENDER/STATUS.txt").read_bytes().decode("utf-8")
        # Fora do servidor o "cliente" é a pasta onde o projeto nasce.
        self.assertTrue(status.startswith("Projeto: ART OF SAFETY_AFTERMOVIE\nLocal: ART OF SAFETY\nCriado em: 2026-11-05\n"))
        self.assertEqual(sorted(p.name for p in ssd.iterdir()), ["ART OF SAFETY"])
        self.erro("RaizNaoEncontrada", pastas.listar, None, "", ctx=sem)
        self.erro("RaizNaoEncontrada", pastas.indice, ctx=sem)
        self.erro("RaizNaoEncontrada", pastas.templates, ctx=sem)

        # Com o servidor montado: a pasta livre continua no SSD, o log vai para o servidor.
        t, c = self.servidor()
        pastas.criar(str(ssd), "ART OF SAFETY", "teaser", ctx=c)
        self.assertTrue((ssd / "ART OF SAFETY/TEASER/02_BRUTOS/Camera").is_dir())
        self.assertFalse((ssd / "_CONFIG").exists())
        linhas = self.log(t)
        self.assertEqual(len(linhas), 1)
        self.assertIn(f" | CRIOU: {ssd / 'ART OF SAFETY/TEASER'} | v", linhas[0])

        # A pasta livre sumiu (SSD ejetado).
        e = self.erro("PastaLivreSumiu", pastas.criar, str(ssd / "ejetado"), "X", "y", ctx=c)
        self.assertEqual(len(self.log(t)), 1)  # erro antes de começar não vai para o log
        self.assertIn(str(ssd / "ejetado"), str(e))

    def test_escolha_de_caminho(self):
        t, c = self.servidor()
        fora = self.tmp()
        mk(fora, ["SSD/Trabalhos/CLIENTE X", "SSD/PROJ/RENDER", "SSD/PROJ/BRUTOS"])
        esc = pastas.escolha_de_caminho
        # Dentro de CLIENTES/<ANO>: local relativo ao ano.
        self.assertEqual(esc(str(t / "2026/ITAU/1534 Fee Mensal"), ctx=c), {"base": None, "local": "ITAU/1534 Fee Mensal"})
        self.assertEqual(esc(str(t / "2026"), ctx=c), {"base": None, "local": ""})
        # Projeto dentro do ano: recusa.
        e = self.erro("DentroDeProjeto", esc, str(t / "2026/ITAU/PROJ_VELHO"), ctx=c)
        self.assertEqual(str(e), '"ITAU › PROJ_VELHO" já é um projeto. Escolha a pasta onde o projeto novo deve ficar, não uma pasta de projeto.')
        # Fora do ano: pasta livre (base = pasta mãe, local = nome da pasta).
        livre = fora / "SSD/Trabalhos/CLIENTE X"
        self.assertEqual(esc(str(livre), ctx=c), {"base": str(fora / "SSD/Trabalhos"), "local": "CLIENTE X"})
        self.erro("DentroDeProjeto", esc, str(fora / "SSD/PROJ"), ctx=c)
        # Sem servidor, até uma pasta "do ano" vira pasta livre.
        sem = ctx(t / "nao_montado")
        self.assertEqual(esc(str(t / "2026/ITAU"), ctx=sem), {"base": str(t / "2026"), "local": "ITAU"})
        # A raiz do disco não tem pasta mãe nem nome.
        self.erro("LocalInvalido", esc, os.path.abspath(os.sep), ctx=sem)
        # A escolha livre serve direto de entrada para listar/criar.
        escolha = esc(str(livre), ctx=c)
        criado = pastas.criar(escolha["base"], escolha["local"], "filme", ctx=c)
        self.assertEqual(criado["caminho"], str(livre / "FILME"))

    def test_caminho_escolhido_fica_com_o_nome_gravado_no_disco(self):
        """Como o `fs::canonicalize` do Rust: o local sai com os nomes do disco, mesmo que o
        caminho chegue com outra caixa ou com o acento em NFD."""
        t, c = self.servidor()
        mk(t / "2026", ["ITAU/Séries"])
        if not (t / "2026/itau").is_dir():
            self.skipTest("disco que diferencia maiúsculas de minúsculas")
        # O acento decomposto (NFD) só é a mesma pasta no macOS; no Windows e no Linux seria outra pasta.
        nfd = "Se\u0301ries" if sys.platform == "darwin" else "Séries"
        self.assertEqual(pastas.local_de_caminho(c, t / "2026/itau" / nfd), "ITAU/Séries")
        self.assertEqual(pastas.escolha_de_caminho(str(t / "2026/ITAU" / nfd), ctx=c), {"base": None, "local": "ITAU/Séries"})

    def test_raiz_vem_de_GERADOR_RAIZ_e_data_de_hoje(self):
        t = self.tmp()
        hoje = datetime.now()
        mk(t / str(hoje.year), ["ITAU", "_CONFIG_FALSO"])
        with mock.patch.dict(os.environ, {"GERADOR_RAIZ": str(t)}):
            pastas.esquecer_raiz()
            self.assertEqual(pastas.descobrir_raiz(), t)
            c = pastas.contexto()
            self.assertEqual((c.raiz, c.ano, c.livre), (t, hoje.year, None))
            self.assertRegex(c.mes_atual, r"^\d\d_\d{4}$")
            self.assertRegex(c.hoje, r"^\d{4}-\d\d-\d\d$")
            nivel = pastas.listar(None, "")
            self.assertEqual(nivel["migalha"], f"CLIENTES {hoje.year}")
            self.assertEqual([i["nome"] for i in nivel["itens"]], ["ITAU"])
        # Variável apontando para o que não é pasta: não acha nada (e não sai procurando volumes).
        with mock.patch.dict(os.environ, {"GERADOR_RAIZ": str(t / "nao_existe")}):
            pastas.esquecer_raiz()
            self.assertIsNone(pastas.descobrir_raiz())
            self.erro("RaizNaoEncontrada", pastas.listar, None, "")
        with mock.patch.dict(os.environ, {"GERADOR_RAIZ": ""}):
            self.assertIsNone(pastas.descobrir_raiz())
        pastas.esquecer_raiz()


    def test_rede_ligadas_primeiro_depois_as_outras_pastas_do_mesmo_servidor(self):
        ligadas = ["\\\\servidor-teste\\Publico", "\\\\SERVIDOR-TESTE\\publico\\", "\\\\outro-teste\\Arquivo", "X:"]
        pastas_de = {"servidor-teste": ["Publico", "Trabalhos"], "outro-teste": []}
        with mock.patch.object(pastas, "_ligacoes_de_rede", return_value=ligadas), \
                mock.patch.object(pastas, "_pastas_do_servidor", side_effect=lambda s: pastas_de[s]):
            self.assertEqual(pastas._candidatos_de_rede(), [
                "\\\\servidor-teste\\Publico", "\\\\outro-teste\\Arquivo", "\\\\servidor-teste\\Trabalhos"])
        with mock.patch.object(pastas, "_ligacoes_de_rede", return_value=[]):
            self.assertEqual(pastas._candidatos_de_rede(), [])

    def test_mensagens_de_erro_iguais_as_do_rust(self):
        casos = [
            (Erro("PastaLivreSumiu", "/V/SSD/x"), "A pasta escolhida não está mais disponível:\n\n/V/SSD/x\n\nConfira se o SSD está conectado."),
            (Erro("RaizNaoEncontrada"), "Não encontrei a pasta CLIENTES do servidor.\n\nConecte-se ao servidor pelo Finder (Ir > Conectar ao servidor), ou escolha uma pasta no SSD para criar fora do servidor."),
            (Erro("LocalInvalido", "ITAU/.."), "Local inválido: ITAU/.."),
            (Erro("SemCliente"), "Escolha um cliente antes de criar o projeto."),
            (Erro("NomeVazio"), "O nome ficou vazio."),
            (Erro("ProjetoVazio"), "O nome do projeto ficou vazio. Nada foi criado."),
            (Erro("JaExiste", "/S/X"), "Já existe uma pasta com esse nome (ou muito parecido):\n\n/S/X\n\nNada foi criado, para não sobrescrever nada."),
            (Erro("SemPermissao", "/S/X"), "Não consegui criar a pasta em:\n\n/S/X\n\nVocê pode não ter permissão de escrita nessa pasta do servidor. Fale com quem administra o QNAP."),
            (Erro("Incompleta", "/S/X"), "ATENÇÃO: a estrutura ficou INCOMPLETA em:\n\n/S/X\n\nAlgumas pastas não puderam ser criadas. Verifique a conexão com o servidor."),
            (Erro("Template", "t.yaml", "problema"), 'O template "t.yaml" tem um erro e não foi usado:\n\nproblema\n\nNada foi criado. Avise quem cuida dos templates em CLIENTES/_CONFIG/templates.'),
            (Erro("TemplateNaoEncontrado", "podcast"), 'Não encontrei o template "podcast".'),
            (Erro("ForaDoAno", "/S/2025/ITAU", 2026), "Essa pasta fica fora de JOBS › CLIENTES › 2026:\n\n/S/2025/ITAU\n\nEscolha uma pasta dentro do ano atual."),
            (Erro("DentroDeProjeto", "ITAU/PROJ"), '"ITAU › PROJ" já é um projeto. Escolha a pasta onde o projeto novo deve ficar, não uma pasta de projeto.'),
        ]
        for erro, texto in casos:
            self.assertEqual(str(erro), texto, erro.codigo)
        self.assertEqual({e.codigo for e, _ in casos}, set(pastas._MENSAGENS))

    def test_yaml_lido_como_no_serde_yaml(self):
        """Nomes de pasta sem aspas continuam texto, como no Rust (serde_yaml, YAML 1.2).
        O PyYAML puro (YAML 1.1) leria ON/No como booleano, 01 como 1 e 11_2026 como 112026."""
        tpl = Template.de_yaml("t", "pastas:\n  ON: [No, Yes, OFF]\n  01: [11_2026, 2026-11-05, 007]\n  2026: [1.5, 27.10, 0x10, -3, ~, null]\n")
        self.assertEqual(tpl.pastas[:8], ["ON", "ON/No", "ON/Yes", "ON/OFF", "01", "01/11_2026", "01/2026-11-05", "01/007"])
        # Números de verdade saem como o Rust escreve o número (27.10 vira 27.1, 0x10 vira 16).
        self.assertEqual(tpl.pastas[8:13], ["2026", "2026/1.5", "2026/27.1", "2026/16", "2026/-3"])
        self.assertEqual(len(tpl.pastas), 13)
        # `true`/`false` são booleanos também no Rust: não servem de nome de pasta.
        self.assertIn("Bool(true)", self.erro("Template", Template.de_yaml, "t", "pastas: [A, true]\n").dados[1])
        self.assertIn("nome de pasta inválido", self.erro("Template", Template.de_yaml, "t", "pastas:\n  false: [A]\n").dados[1])
        # Chave repetida é erro (o PyYAML puro ficaria com a última, calado).
        self.assertIn("duplicate", self.erro("Template", Template.de_yaml, "t", "pastas:\n  A: [x]\n  A: [y]\n").dados[1])
        # Seções obrigatórias e formatos.
        for texto, pedaco in [
            ("", 'falta a seção "pastas"'),
            ("- A\n", 'falta a seção "pastas"'),
            ("pastas:\n", 'a seção "pastas" está vazia'),
            ("pastas: [A]\narquivos:\n", '"arquivos" deve ser uma lista'),
            ("pastas: [A]\narquivos:\n  - conteudo: x\n", 'arquivo sem "caminho"'),
            ("pastas: [A]\narquivos:\n  - caminho: A:x.txt\n", "caminho inválido"),
            # No PyYAML puro `12:30` seria o número 750; no Rust é o texto "12:30", que tem ":".
            ("pastas: [12:30]\n", 'caminho inválido: "12:30"'),
        ]:
            self.assertIn(pedaco, self.erro("Template", Template.de_yaml, "t", texto).dados[1], texto)


if __name__ == "__main__":
    unittest.main()
