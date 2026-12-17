"""Testes de `friday/logagem.py`: os testes da logagem do Gerador de Pastas (Rust) traduzidos um a um.

* `TesteMotor`     = `src-tauri/tests/logagem.rs` (cópia verificada, MHL, espaço, modos).
* `TesteCartoes`   = `src-tauri/tests/cartoes.rs` (leitura do `diskutil`, identidade do cartão).
* `TesteDestino`   = `src-tauri/tests/destino_cartao.rs` (dia, operador, CARD, espelhar).
* `TesteRelatorio` = `src-tauri/tests/relatorio.rs`.
* `TesteMidia`     = `src-tauri/tests/midia.rs`, com ffmpeg/ffprobe/sips de mentira.
* `TesteFila`      = os testes de `src/fila.rs`.
* `TesteServico` e `TesteComandos` = a fila rodando e a cola de `logagem_cmd.rs`, que no Rust
  não têm teste (extras deste porte): retomada, conflito, reserva de CARD, ejetar, espaço.

Tudo roda em pastas temporárias. NADA aqui toca `/Volumes`, o servidor ou um cartão de verdade:
`LOGAR_VOLUMES` e `GERADOR_RAIZ` apontam para pastas temporárias, e qualquer chamada a um programa
do sistema (`diskutil`, `caffeinate`, `sips`, `ffprobe`, `ffmpeg`) que não tenha sido trocada por
uma de mentira derruba o teste.

Rodar:  .venv/bin/python -m unittest tests.test_logagem -v
(Para conferir também com o ffmpeg de verdade desta máquina: LOGAR_TESTE_FFMPEG=1.)
"""

import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from friday import logagem, pastas
from friday.logagem import Erro, Ferramentas, Fila, Medidor, Opcoes, Pedido, Progresso, Servico

_guardado = {}
#: A função de verdade, para os dois testes do tempo limite (que só rodam `/bin/sh` e `/bin/sleep`).
_RODAR_DE_VERDADE = logagem._rodar


def link(alvo, nome) -> bool:
    """Cria um link simbólico. No Windows sem modo de desenvolvedor (ou sem ser administrador) não dá: devolve False."""
    try:
        os.symlink(alvo, nome)
        return True
    except OSError:
        return False


def setUpModule():
    # Cinto e suspensório: os testes nunca procuram o servidor nem chamam programas do sistema.
    _guardado["tmp"] = tempfile.TemporaryDirectory()
    base = Path(_guardado["tmp"].name)
    _guardado["env"] = {k: os.environ.get(k) for k in ("GERADOR_RAIZ", "LOGAR_VOLUMES", "ORBIT_LOGAR_FILE")}
    os.environ["GERADOR_RAIZ"] = str(base / "CLIENTES")
    os.environ["LOGAR_VOLUMES"] = str(base / "Volumes")
    os.environ["ORBIT_LOGAR_FILE"] = str(base / "dados" / "logar_fila.json")
    for nome in ("_candidatos", "quem"):
        _guardado[nome] = getattr(pastas, nome)
    for nome in ("_rodar", "_manter_acordado", "_hostname", "_servico"):
        _guardado[nome] = getattr(logagem, nome)

    def proibido(*_a, **_k):
        raise AssertionError("os testes não podem procurar o servidor de verdade")

    def sem_sistema(args, limite):
        raise AssertionError(f"os testes não chamam programas do sistema: {args}")

    pastas._candidatos = proibido
    pastas.quem = lambda raiz: "teste @ maquina-de-teste"  # sem `mount` nem `hostname`
    logagem._rodar = sem_sistema
    logagem._manter_acordado = lambda: None
    logagem._hostname = lambda: "maquina-de-teste"
    pastas.esquecer_raiz()


def tearDownModule():
    for nome in ("_candidatos", "quem"):
        setattr(pastas, nome, _guardado[nome])
    for nome in ("_rodar", "_manter_acordado", "_hostname", "_servico"):
        setattr(logagem, nome, _guardado[nome])
    for k, v in _guardado["env"].items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    pastas.esquecer_raiz()
    _guardado["tmp"].cleanup()


# ---------- ajudantes ----------

GRANDE = bytes([7]) * (5 * 1024 * 1024 + 13)


def escreve(base: Path, rel: str, conteudo: bytes) -> Path:
    p = Path(base) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(conteudo)
    return p


def monta_cartao(c: Path) -> Path:
    """Um "cartão" parecido com os da Lumix: DCIM + PRIVATE + lixo do sistema."""
    escreve(c, "DCIM/100MVD_2/PM020001.MP4", GRANDE)
    escreve(c, "DCIM/100MVD_2/PM020002.MP4", b"segundo clipe")
    escreve(c, "DCIM/100MVD_2/PM020002.RW2", b"")
    escreve(c, "PRIVATE/PANA_GRP/PAVC/LUMIX/info.bin", b"\x00\x01\x02")
    escreve(c, ".DS_Store", b"lixo")
    escreve(c, "DCIM/._PM020001.MP4", b"appledouble")
    escreve(c, ".Spotlight-V100/store", b"indice")
    escreve(c, ".Trashes/501/x", b"lixeira")
    return c


def cartao(base: Path) -> Path:
    return monta_cartao(Path(base) / "CARD 1")


def arquivos_de(p: Path) -> list:
    v = []
    for raiz, _, nomes in os.walk(p):
        for n in nomes:
            v.append((Path(raiz) / n).relative_to(p).as_posix())
    v.sort()
    return v


def pasta(base: Path, rel: str) -> Path:
    p = Path(base) / rel
    p.mkdir(parents=True, exist_ok=True)
    return p


def unico_mhl(destino: Path) -> str:
    v = [p for p in (Path(destino) / "ascmhl").iterdir() if p.suffix == ".mhl"]
    assert len(v) == 1, v
    return v[0].read_text("utf-8")


class Base(unittest.TestCase):
    """Cada teste tem os seus discos (`LOGAR_VOLUMES`), o seu servidor (`GERADOR_RAIZ`) e o seu
    JSON da fila (`ORBIT_LOGAR_FILE`), todos de mentira e numa pasta temporária só dele."""

    def setUp(self):
        self.base = self.tmp()
        self.volumes = pasta(self.base, "Volumes")
        self.clientes = pasta(self.base, "CLIENTES")
        self.arquivo_fila = self.base / "dados" / "logar_fila.json"
        env = mock.patch.dict(os.environ, {
            "LOGAR_VOLUMES": str(self.volumes),
            "GERADOR_RAIZ": str(self.clientes),
            "ORBIT_LOGAR_FILE": str(self.arquivo_fila),
        })
        env.start()
        self.addCleanup(env.stop)
        pastas.esquecer_raiz()
        self.addCleanup(pastas.esquecer_raiz)
        logagem._ejetados_de_teste.clear()

    def tmp(self) -> Path:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        return Path(t.name)

    def erro(self, codigo, f, *a, **k) -> Erro:
        """`matches!(f(...), Err(Erro::<codigo>(..)))`; devolve o erro."""
        with self.assertRaises(pastas.Erro) as cm:
            f(*a, **k)
        self.assertEqual(cm.exception.codigo, codigo, str(cm.exception))
        return cm.exception

    def trocar(self, alvo, nome: str, valor):
        p = mock.patch.object(alvo, nome, valor)
        p.start()
        self.addCleanup(p.stop)

    def log_local(self) -> list:
        arq = self.arquivo_fila.with_name("logagem.log")
        return arq.read_text("utf-8").splitlines() if arq.exists() else []

    def log_servidor(self) -> list:
        arq = self.clientes / "_CONFIG/_log.txt"
        return arq.read_text("utf-8").splitlines() if arq.exists() else []


# ======================================================================================
# tests/logagem.rs — motor de cópia verificada
# ======================================================================================


class TesteMotor(Base):
    """`tests/logagem.rs`, na mesma ordem e com os mesmos nomes."""

    # ---------- hash ----------
    def test_xxh3_de_conteudo_conhecido(self):
        # Valores de referência da implementação original (xxHash, Yann Collet).
        self.assertEqual(logagem.xxh3_hex(b""), "2d06800538d394c2")
        self.assertEqual(logagem.xxh3_hex(b"abc"), "78af5f94892f3950")

    def test_hash_de_arquivo_em_blocos_igual_ao_de_memoria(self):
        t = self.tmp()
        dados = bytes([42]) * (9 * 1024 * 1024 + 1)  # mais de dois blocos, com resto
        p = escreve(t, "grande.bin", dados)
        lidos = []
        self.assertEqual(logagem.hash_arquivo(p, lidos.append), logagem.xxh3_hex(dados))
        self.assertEqual(sum(lidos), len(dados))
        self.assertEqual(logagem.BLOCO, 4 * 1024 * 1024)

    # ---------- planejar ----------
    def test_planejar_ignora_lixo_do_sistema(self):
        c = cartao(self.tmp())
        plano = logagem.planejar(c)
        self.assertEqual(sorted(i.rel for i in plano.itens), [
            "DCIM/100MVD_2/PM020001.MP4",
            "DCIM/100MVD_2/PM020002.MP4",
            "DCIM/100MVD_2/PM020002.RW2",
            "PRIVATE/PANA_GRP/PAVC/LUMIX/info.bin",
        ])
        self.assertEqual(plano.bytes, 5 * 1024 * 1024 + 13 + 13 + 0 + 3)
        self.assertEqual(plano.nome, "CARD 1")

    def test_planejar_recusa_origem_que_nao_e_pasta(self):
        t = self.tmp()
        p = escreve(t, "arquivo.txt", b"x")
        self.erro("OrigemInvalida", logagem.planejar, p)
        self.erro("OrigemInvalida", logagem.planejar, t / "nao-existe")
        # Extra: caminho vazio não vira "a pasta em que o programa foi aberto".
        self.erro("OrigemInvalida", logagem.planejar, "")
        self.erro("OrigemInvalida", logagem.checar_destinos, "", [t / "d"])
        self.erro("OrigemInvalida", logagem.previa, "", [str(t / "d")])

    # ---------- copiar ----------
    def test_copia_preserva_arvore_e_gera_mhl(self):
        t = self.tmp()
        c = cartao(t)
        destino = t / "servidor/02_BRUTOS/Camera/DIA1/JU/CARD 1"
        plano = logagem.planejar(c)

        fases = []
        rel = logagem.logar_plano(plano, [destino], lambda p: fases.append((p.fase, p.bytes_feitos <= p.bytes_total)))

        self.assertEqual(rel.arquivos, 4)
        self.assertEqual(rel.copiados, 4)
        self.assertEqual(rel.ja_logados, 0)
        self.assertEqual(rel.bytes, plano.bytes)
        self.assertEqual(len(rel.mhl), 1)

        # Conteúdo idêntico, byte a byte.
        for item in plano.itens:
            self.assertEqual((c / item.rel).read_bytes(), (destino / item.rel).read_bytes(), item.rel)
        # Nada de lixo nem de .parcial; só os 4 arquivos e o MHL.
        no_destino = arquivos_de(destino)
        self.assertEqual(len(no_destino), 5, no_destino)
        self.assertTrue(all(".parcial" not in a and ".DS_Store" not in a and "._" not in a for a in no_destino))
        self.assertTrue(any(a.startswith("ascmhl/0001_CARD 1_") and a.endswith(".mhl") for a in no_destino))

        # As duas fases aparecem e nunca passam do total.
        self.assertTrue(any(f == logagem.COPIANDO for f, _ in fases))
        self.assertTrue(any(f == logagem.VERIFICANDO for f, _ in fases))
        self.assertTrue(all(ok for _, ok in fases))

        # MHL lista cada arquivo com o hash certo.
        mhl = rel.mhl[0].read_text("utf-8")
        self.assertTrue(mhl.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
        self.assertIn('<hashlist version="2.0"', mhl)
        for item in plano.itens:
            h = logagem.xxh3_hex((c / item.rel).read_bytes())
            self.assertIn(f'<path size="{item.tamanho}"', mhl, item.rel)
            self.assertIn(f">{item.rel}</path>", mhl, item.rel)
            self.assertIn('<xxh3 action="original"', mhl)
            self.assertIn(f">{h}</xxh3>", mhl, item.rel)
        self.assertIn('<tool name="Gerador de Pastas"', mhl)
        self.assertIn("<hostname>maquina-de-teste</hostname>", mhl)

    def test_retoma_sem_recopiar_o_que_ja_esta_verificado(self):
        t = self.tmp()
        c = cartao(t)
        destino = t / "dest/CARD 1"
        # Metade já copiada e correta, um .parcial sobrando de uma queda.
        escreve(destino, "DCIM/100MVD_2/PM020002.MP4", b"segundo clipe")
        escreve(destino, "PRIVATE/PANA_GRP/PAVC/LUMIX/info.bin", b"\x00\x01\x02")
        escreve(destino, "DCIM/100MVD_2/PM020001.MP4.parcial", b"pela metade")

        plano = logagem.planejar(c)
        rel = logagem.logar_plano(plano, [destino])

        self.assertEqual(rel.copiados, 2)
        self.assertEqual(rel.ja_logados, 2)
        self.assertFalse((destino / "DCIM/100MVD_2/PM020001.MP4.parcial").exists())
        self.assertEqual(len((destino / "DCIM/100MVD_2/PM020001.MP4").read_bytes()), 5 * 1024 * 1024 + 13)

        # Os já existentes entram no MHL como verificados.
        mhl = rel.mhl[0].read_text("utf-8")
        self.assertEqual(mhl.count('action="verified"'), 2)
        self.assertEqual(mhl.count('action="original"'), 2)

        # Rodar de novo: tudo já logado, nada copiado, segunda geração de MHL.
        rel2 = logagem.logar_plano(plano, [destino])
        self.assertEqual((rel2.copiados, rel2.ja_logados), (0, 4))
        self.assertTrue(rel2.mhl[0].name.startswith("0002_"))

    def test_conflito_para_e_nao_sobrescreve(self):
        t = self.tmp()
        c = cartao(t)
        destino = t / "dest/CARD 1"
        escreve(destino, "DCIM/100MVD_2/PM020002.MP4", b"OUTRO conteudo com o mesmo nome")

        plano = logagem.planejar(c)
        e = self.erro("Conflito", logagem.logar_plano, plano, [destino])
        self.assertTrue(Path(e.dados[0]).as_posix().endswith("DCIM/100MVD_2/PM020002.MP4"), e.dados[0])
        self.assertEqual((destino / "DCIM/100MVD_2/PM020002.MP4").read_bytes(), b"OUTRO conteudo com o mesmo nome")
        self.assertFalse((destino / "ascmhl").exists(), "sem MHL quando a logagem falha")
        # Nada sobrou pela metade.
        self.assertTrue(all(not a.endswith(".parcial") for a in arquivos_de(destino)))

    def test_dois_destinos_recebem_a_mesma_copia(self):
        t = self.tmp()
        c = cartao(t)
        d1 = t / "servidor/CARD 1"
        d2 = t / "backup/CARD 1"
        plano = logagem.planejar(c)
        rel = logagem.logar_plano(plano, [d1, d2])
        self.assertEqual(len(rel.mhl), 2)
        for d in (d1, d2):
            for item in plano.itens:
                self.assertEqual((c / item.rel).read_bytes(), (d / item.rel).read_bytes())

    def test_origem_nunca_e_alterada(self):
        t = self.tmp()
        c = cartao(t)
        antes = arquivos_de(c)
        marcas = {a: ((c / a).stat().st_mtime_ns, (c / a).stat().st_size) for a in antes}
        plano = logagem.planejar(c)
        logagem.logar_plano(plano, [t / "dest"])
        self.assertEqual(arquivos_de(c), antes)
        self.assertEqual({a: ((c / a).stat().st_mtime_ns, (c / a).stat().st_size) for a in antes}, marcas)

    # ---------- mhl ----------
    def test_escape_xml(self):
        self.assertEqual(logagem.escapa_xml("A & B <c> \"d\" 'e'"), "A &amp; B &lt;c&gt; &quot;d&quot; &apos;e&apos;")

    def test_nome_do_arquivo_mhl(self):
        self.assertEqual(logagem.nome_mhl(1, "CARD 1", "2026-11-06_221500"), "0001_CARD 1_2026-11-06_221500.mhl")
        self.assertEqual(logagem.nome_mhl(12, "OSMO NANO", "2026-11-07_090000"), "0012_OSMO NANO_2026-11-07_090000.mhl")

    # ---------- espaço livre ----------
    def test_checar_espaco_bloqueia_destino_cheio(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        d = t / "destino"
        e = self.erro("SemEspaco", logagem.checar_espaco, plano, [d], lambda _: 10)
        self.assertEqual(e.dados[0], str(d))
        self.assertEqual(e.dados[1], plano.bytes + logagem.FOLGA - 10)
        logagem.checar_espaco(plano, [d], lambda _: 2**64 - 1)
        logagem.checar_espaco(plano, [d], lambda _: None)

    def test_checar_espaco_desconta_o_que_ja_esta_no_destino(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        d = t / "destino"
        logagem.logar_plano(plano, [d])
        self.assertEqual(logagem.falta_copiar(plano, d), 0)
        logagem.checar_espaco(plano, [d], lambda _: 0)

    def test_espaco_livre_do_disco_temporario(self):
        t = self.tmp()
        self.assertGreater(logagem.espaco_livre(t / "ainda/nao/existe"), 0)

    # ---------- segunda leitura (modo paranoico) ----------
    def test_segunda_leitura_aceita_cartao_estavel(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        r = logagem.logar_com(plano, [t / "d"], logagem.opcoes_do_modo("paranoico"))
        self.assertEqual(len(r.hashes_origem), len(plano.itens))
        self.assertEqual(r.hashes_origem[0], logagem.hash_arquivo(c / plano.itens[0].rel))

    def test_segunda_leitura_pega_cartao_que_muda(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        r = logagem.logar_plano(plano, [t / "d"])
        # Mesmo tamanho, conteúdo diferente: como um cartão que devolve outro dado na releitura.
        (c / "DCIM/100MVD_2/PM020002.MP4").write_bytes(b"SEGUNDO CLIPE")
        fases = []
        e = self.erro("CartaoInstavel", logagem.reler_origem, plano, r.hashes_origem, lambda p: fases.append(p.fase))
        self.assertTrue(Path(e.dados[0]).as_posix().endswith("DCIM/100MVD_2/PM020002.MP4"), e.dados[0])
        self.assertIn(logagem.SEGUNDA_LEITURA, fases)

    # ---------- destinos que não podem ser usados ----------
    def recusa(self, origem, destinos) -> Erro:
        return self.erro("DestinoInvalido", logagem.checar_destinos, origem, destinos)

    def test_destino_igual_a_origem_e_recusado(self):
        c = cartao(self.tmp())
        self.recusa(c, [c])

    def test_destino_dentro_da_origem_e_recusado_mesmo_que_nao_exista(self):
        c = cartao(self.tmp())
        self.recusa(c, [c / "DCIM"])
        self.recusa(c, [c / "copia/CARD 2"])

    def test_origem_dentro_do_destino_e_recusada(self):
        t = self.tmp()
        c = cartao(t)
        self.recusa(c, [t])

    def test_destinos_repetidos_sao_recusados(self):
        t = self.tmp()
        c = cartao(t)
        d = t / "d"
        self.recusa(c, [d, d])
        # Mesmo lugar escrito de outro jeito (a pasta `x` existe, então o `..` é resolvido).
        (t / "x").mkdir()
        e = self.recusa(c, [d, f"{t}/x/../d"])
        self.assertIn("mais de uma vez", e.dados[1])

    def test_lista_vazia_de_destinos_e_recusada(self):
        c = cartao(self.tmp())
        self.recusa(c, [])

    def test_destino_irmao_e_aceito(self):
        t = self.tmp()
        c = cartao(t)
        logagem.checar_destinos(c, [t / "d", t / "outro/CARD 1"])
        # "CARD 10" não está dentro de "CARD 1": só o nome começa igual.
        logagem.checar_destinos(c, [t / "CARD 10"])

    def test_logar_com_destino_dentro_da_origem_nao_cria_nada_nela(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        antes = arquivos_de(c)
        dirs_antes = sorted(os.listdir(c))
        self.erro("DestinoInvalido", logagem.logar_com, plano, [c / "copia/CARD 1"], Opcoes())
        self.assertEqual(arquivos_de(c), antes)
        self.assertEqual(sorted(os.listdir(c)), dirs_antes)
        self.assertFalse((c / "copia").exists())

    def test_logar_direto_tambem_recusa_destino_dentro_da_origem(self):
        # Quem chama o núcleo sem passar por `logar_com`: a recusa tem que estar no núcleo.
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        antes = arquivos_de(c)
        self.erro("DestinoInvalido", logagem.logar_plano, plano, [c / "copia/CARD 1"])
        self.assertEqual(arquivos_de(c), antes)
        self.assertFalse((c / "copia").exists())

    def test_destino_relativo_e_recusado(self):
        # Um caminho relativo depende de onde o programa foi aberto: aberto dentro do cartão,
        # `copia` gravaria no cartão.
        c = cartao(self.tmp())
        self.recusa(c, ["copia"])
        self.recusa(c, ["copia/CARD 1"])
        self.recusa(c, ["./copia"])

    def test_destino_no_mesmo_disco_do_cartao_e_recusado(self):
        # Origem numa subpasta do cartão: o resto do cartão também não pode receber nada.
        # (Só contas com nomes de caminho: nada aqui é lido do disco.)
        def conferir(v: str):
            o = f"{v}/LUMIX/DCIM/100MEDIA"
            self.assertIsNotNone(logagem.motivo_de_recusa(o, f"{v}/LUMIX/backup"))
            self.assertIsNotNone(logagem.motivo_de_recusa(o, f"{v}/LUMIX"))
            self.assertIsNone(logagem.motivo_de_recusa(o, f"{v}/LUMIX 2/backup"))
            self.assertIsNone(logagem.motivo_de_recusa(o, f"{v}/SSD/JOB/CARD 1"))

        conferir(str(self.volumes))
        with mock.patch.dict(os.environ):
            del os.environ["LOGAR_VOLUMES"]  # o valor de fábrica: `/Volumes`
            conferir("/Volumes")
        # Fora dos discos (pasta de teste no Mac): só vale a regra de dentro/fora.
        o = "/Users/x/cartao"
        self.assertIsNone(logagem.motivo_de_recusa(o, "/Users/x/copia"))
        self.assertIsNotNone(logagem.motivo_de_recusa(o, "/Users/x/cartao/copia"))

    # ---------- três modos ----------
    def test_opcoes_padrao_rele_o_destino_e_modo_padrao_e_equilibrado(self):
        self.assertTrue(Opcoes().reler_destino)
        self.assertFalse(Opcoes().segunda_leitura)
        self.assertEqual(logagem.MODO_PADRAO, "equilibrado")
        o = logagem.opcoes_do_modo
        self.assertTrue(not o("rapido").reler_destino and not o("rapido").segunda_leitura)
        self.assertTrue(o("equilibrado").reler_destino and not o("equilibrado").segunda_leitura)
        self.assertTrue(o("paranoico").reler_destino and o("paranoico").segunda_leitura)
        self.assertEqual(logagem.MODOS, ("rapido", "equilibrado", "paranoico"))
        self.assertEqual([logagem.rotulo_do_modo(m) for m in logagem.MODOS], ["rápido", "equilibrado", "paranoico"])

    def test_rapido_copia_sem_reler_o_destino(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        antes = arquivos_de(c)
        d = t / "d/CARD 1"
        relidos = []
        r = logagem.logar_com(
            plano, [d], logagem.opcoes_do_modo("rapido"),
            lambda p: relidos.append(p) if p.fase == logagem.VERIFICANDO and p.atual else None,
        )
        self.assertEqual(len(relidos), 0, "o modo rápido não relê o destino")
        self.assertEqual((r.arquivos, r.copiados, r.ja_logados), (4, 4, 0))
        self.assertEqual((d / "DCIM/100MVD_2/PM020002.MP4").read_bytes(), b"segundo clipe")
        self.assertEqual((d / "DCIM/100MVD_2/PM020001.MP4").read_bytes(), GRANDE)
        self.assertTrue(all(not a.endswith(".parcial") for a in arquivos_de(d)))
        self.assertIn("<comment>modo: rápido (destino não relido)</comment>", unico_mhl(d))
        self.assertEqual(arquivos_de(c), antes)

    def test_rapido_ainda_confere_arquivo_que_ja_existia(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        d = t / "d/CARD 1"
        ja = escreve(d, "DCIM/100MVD_2/PM020002.MP4", b"outro conteudo")
        self.erro("Conflito", logagem.logar_com, plano, [d], logagem.opcoes_do_modo("rapido"))
        self.assertEqual(ja.read_bytes(), b"outro conteudo")

    def test_rapido_retoma_conferindo_o_que_ja_estava(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        d = t / "d/CARD 1"
        logagem.logar_com(plano, [d], logagem.opcoes_do_modo("rapido"))
        relidos = []
        r = logagem.logar_com(
            plano, [d], logagem.opcoes_do_modo("rapido"),
            lambda p: relidos.append(p) if p.fase == logagem.VERIFICANDO and p.atual else None,
        )
        self.assertEqual((r.copiados, r.ja_logados), (0, 4))
        self.assertGreater(len(relidos), 0, "o que já existia é relido em qualquer modo")

    def test_mhl_registra_o_modo(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        a = t / "a/CARD 1"
        logagem.logar_plano(plano, [a])
        self.assertIn("<comment>modo: equilibrado</comment>", unico_mhl(a))
        b = t / "b/CARD 1"
        logagem.logar_com(plano, [b], logagem.opcoes_do_modo("paranoico"))
        x = unico_mhl(b)
        # O MHL sai antes da segunda leitura do cartão: não pode afirmar que ela já aconteceu.
        self.assertIn(
            "<comment>modo: paranoico (cópia conferida; segunda leitura do cartão e checagem de mídia: "
            "ver o relatório)</comment>", x,
        )

    # ---------- leitura curta do cartão ----------
    def test_leitura_mais_curta_que_o_planejado_nao_passa_como_boa(self):
        # Cartão ou leitor que devolve fim de arquivo antes da hora, sem erro de leitura.
        for modo in ("rapido", "equilibrado"):
            with self.subTest(modo=modo):
                t = self.tmp()
                c = cartao(t)
                plano = logagem.planejar(c)
                (c / "DCIM/100MVD_2/PM020001.MP4").write_bytes(bytes([7]) * 1200)
                d = t / "d/CARD 1"
                self.erro("Copia", logagem.logar_com, plano, [d], logagem.opcoes_do_modo(modo))
                self.assertFalse((d / "DCIM/100MVD_2/PM020001.MP4").exists(), "arquivo truncado ganhou nome final")
                self.assertTrue(all(not a.endswith(".parcial") for a in arquivos_de(d)), "sobrou .parcial")

    def test_leitura_curta_tambem_e_pega_quando_o_destino_ja_tem_o_arquivo(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        d = t / "d/CARD 1"
        logagem.logar_plano(plano, [d])
        # Cartão e destino truncados do mesmo jeito: os hashes batem, mas o tamanho não é o planejado.
        (c / "DCIM/100MVD_2/PM020001.MP4").write_bytes(bytes([7]) * 1200)
        (d / "DCIM/100MVD_2/PM020001.MP4").write_bytes(bytes([7]) * 1200)
        self.erro("Copia", logagem.logar_plano, plano, [d])

    # ---------- extras deste porte ----------
    def test_hash_que_nao_bate_copia_de_novo_uma_vez_e_depois_para(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        de_verdade = logagem.hash_arquivo
        estragos = {"n": 1}

        def hash_com_defeito(p, lidos=lambda b: None):
            h = de_verdade(p, lidos)
            if str(p).endswith("PM020002.MP4.parcial") and estragos["n"] > 0:
                estragos["n"] -= 1
                return "0" * 16  # o destino devolveu outro dado na releitura
            return h

        self.trocar(logagem, "hash_arquivo", hash_com_defeito)
        d = t / "d1/CARD 1"
        r = logagem.logar_plano(plano, [d])  # uma vez só: copia de novo e segue
        self.assertEqual(r.copiados, 4)
        self.assertEqual((d / "DCIM/100MVD_2/PM020002.MP4").read_bytes(), b"segundo clipe")

        estragos["n"] = 2  # duas vezes seguidas: para, e o arquivo não ganha nome final
        d2 = t / "d2/CARD 1"
        e = self.erro("HashDiferente", logagem.logar_plano, plano, [d2])
        self.assertTrue(e.dados[0].endswith("PM020002.MP4"))
        self.assertFalse((d2 / "DCIM/100MVD_2/PM020002.MP4").exists())
        self.assertTrue(all(not a.endswith(".parcial") for a in arquivos_de(d2)))
        self.assertIn("NÃO está seguro", str(e))

    def test_nome_final_nunca_passa_por_cima_de_arquivo_que_apareceu(self):
        t = self.tmp()
        parcial = escreve(t, "a.MP4.parcial", b"novo")
        final = escreve(t, "a.MP4", b"ja estava aqui")
        with self.assertRaises(FileExistsError):
            logagem._dar_nome_final(parcial, final)
        self.assertEqual(final.read_bytes(), b"ja estava aqui")
        self.assertEqual(parcial.read_bytes(), b"novo")
        if sys.platform == "darwin":
            # O arquivo apareceu depois da conferência: o próprio sistema recusa (renamex_np).
            with mock.patch.object(logagem.os.path, "lexists", lambda p: False):
                with self.assertRaises(FileExistsError):
                    logagem._dar_nome_final(parcial, final)
            self.assertEqual(final.read_bytes(), b"ja estava aqui")
        final.unlink()
        logagem._dar_nome_final(parcial, final)
        self.assertEqual(final.read_bytes(), b"novo")
        self.assertFalse(parcial.exists())

    def test_arquivo_final_que_aparece_no_meio_da_copia_vira_conflito(self):
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        d = t / "d/CARD 1"
        intruso = d / "DCIM/100MVD_2/PM020002.MP4"

        def progresso(p: Progresso):
            # Outro programa cria o arquivo final enquanto o `.parcial` ainda está sendo conferido.
            if p.atual == "DCIM/100MVD_2/PM020002.MP4" and not intruso.exists():
                intruso.write_bytes(b"de outro programa")

        self.erro("Conflito", logagem.logar_plano, plano, [d], progresso)
        self.assertEqual(intruso.read_bytes(), b"de outro programa")
        self.assertTrue(all(not a.endswith(".parcial") for a in arquivos_de(d)))

    def test_parcial_so_e_apagado_se_for_parcial(self):
        t = self.tmp()
        bom = escreve(t, "clipe.MP4", b"x")
        logagem._apagar_parcial(bom)
        self.assertTrue(bom.exists(), "só `.parcial` pode ser apagado")
        resto = escreve(t, "clipe.MP4.parcial", b"x")
        logagem._apagar_parcial(resto)
        self.assertFalse(resto.exists())

    def test_link_dentro_do_cartao_nao_e_seguido(self):
        t = self.tmp()
        c = cartao(t)
        fora = escreve(t, "fora/segredo.txt", b"nao e do cartao")
        if not link(fora, c / "DCIM/atalho.txt"):
            self.skipTest("este Windows não deixa criar link sem ser administrador")
        link(t / "fora", c / "DCIM/pasta_atalho")
        self.assertEqual(len(logagem.planejar(c).itens), 4)

    def test_dois_destinos_no_mesmo_disco_somam_o_espaco(self):
        # O Rust conferia cada destino sozinho: dois destinos no mesmo disco passavam sem caber.
        t = self.tmp()
        c = cartao(t)
        plano = logagem.planejar(c)
        d1, d2 = t / "a/CARD 1", t / "b/CARD 1"
        cabe_um = plano.bytes + logagem.FOLGA + 5
        mesmo = lambda _: "disco-unico"
        self.assertEqual(logagem.necessidades(plano, [d1, d2], mesmo), [plano.bytes + logagem.FOLGA, 2 * plano.bytes + logagem.FOLGA])
        e = self.erro("SemEspaco", logagem.checar_espaco, plano, [d1, d2], lambda _: cabe_um, mesmo)
        self.assertEqual(e.dados, (str(d2), plano.bytes - 5))
        # Em discos diferentes cada um responde por si; disco desconhecido conta sozinho.
        logagem.checar_espaco(plano, [d1, d2], lambda _: cabe_um, lambda d: str(d))
        logagem.checar_espaco(plano, [d1, d2], lambda _: cabe_um, lambda _: None)
        # De verdade: as duas pastas temporárias estão no mesmo disco.
        self.assertEqual(logagem.disco_de(d1), logagem.disco_de(d2))
        self.assertIsNotNone(logagem.disco_de(d1))

    def test_mensagens_dos_erros(self):
        self.assertIn("Faltam 2.5 GB livres (já contando 1 GB de folga). Nada foi copiado.", str(Erro("SemEspaco", "/x", 2_500_000_000)))
        self.assertIn("conteúdo DIFERENTE:\n\n/x/a.MP4\n\nA logagem parou e nada foi sobrescrito.", str(Erro("Conflito", "/x/a.MP4")))
        self.assertIn("NÃO formate este cartão", str(Erro("CartaoInstavel", "/x")))
        self.assertIn("Nada foi copiado e o cartão não foi alterado.", str(Erro("DestinoInvalido", "/x", "motivo")))
        self.assertIn("Confira se o cartão ainda está conectado.", str(Erro("OrigemInvalida", "/x")))
        self.assertIn("rode de novo para retomar", str(Erro("Copia", "/x", "motivo")))
        self.assertIn("Não consegui ejetar /x:", str(Erro("Ejetar", "/x", "motivo")))
        # Os códigos de `pastas.py` continuam valendo, e a classe é a mesma família.
        self.assertEqual(str(Erro("LocalInvalido", "..")), "Local inválido: ..")
        self.assertIsInstance(Erro("Conflito", "/x"), pastas.Erro)
        with self.assertRaises(ValueError):
            Erro("NaoExiste")


# ======================================================================================
# tests/cartoes.rs — discos conectados
# ======================================================================================


def plist(campos: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        f'<plist version="1.0"><dict>{campos}</dict></plist>'
    ).encode("utf-8")


#: O que o `diskutil` responde para um cartão num leitor USB (o caminho é só um texto no plist).
CARTAO_USB = (
    "<key>VolumeName</key><string>LUMIX</string>"
    "<key>MountPoint</key><string>/Volumes/LUMIX</string>"
    "<key>Internal</key><false/><key>RemovableMedia</key><false/><key>Ejectable</key><true/>"
    "<key>RemovableMediaOrExternalDevice</key><true/><key>Writable</key><false/>"
    "<key>BusProtocol</key><string>USB</string>"
    "<key>TotalSize</key><integer>255993577472</integer><key>FreeSpace</key><integer>208430956544</integer>"
)


class TesteCartoes(Base):
    """`tests/cartoes.rs`. (O `mostra_discos_conectados`, que lá é `#[ignore]` e lista os discos
    de verdade, não tem tradução: nenhum teste daqui olha os discos da máquina.)"""

    def test_le_cartao_externo(self):
        i = logagem.info_de_plist(plist(CARTAO_USB))
        self.assertEqual(i["nome"], "LUMIX")
        self.assertEqual(i["montagem"], "/Volumes/LUMIX")
        self.assertFalse(i["gravavel"])
        self.assertEqual(i["total"], 255993577472)
        self.assertEqual(i["livre"], 208430956544)

    def test_ignora_disco_interno_imagem_e_lixo(self):
        interno = CARTAO_USB.replace("<key>Internal</key><false/>", "<key>Internal</key><true/>")
        self.assertIsNone(logagem.info_de_plist(plist(interno)))
        dmg = CARTAO_USB.replace("<string>USB</string>", "<string>Disk Image</string>")
        self.assertIsNone(logagem.info_de_plist(plist(dmg)))
        rede = CARTAO_USB.replace(
            "<key>RemovableMediaOrExternalDevice</key><true/>", "<key>RemovableMediaOrExternalDevice</key><false/>",
        )
        self.assertIsNone(logagem.info_de_plist(plist(rede)))
        sem_montagem = CARTAO_USB.replace("<string>/Volumes/LUMIX</string>", "<string></string>")
        self.assertIsNone(logagem.info_de_plist(plist(sem_montagem)))
        self.assertIsNone(logagem.info_de_plist(b"nao e plist"))

    def test_reconhece_cartao_pelas_pastas_da_camera(self):
        t = self.tmp()
        self.assertFalse(logagem.parece_cartao(t))
        pasta(t, "DCIM/100MVD_2")
        self.assertTrue(logagem.parece_cartao(t))
        ssd = self.tmp()
        pasta(ssd, "FESTIVAL AURORA")
        self.assertFalse(logagem.parece_cartao(ssd))

    def test_identidade_do_volume_e_cartao_trocado(self):
        def com(uuid: str) -> bytes:
            return (
                '<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>'
                f"<key>VolumeName</key><string>LUMIX</string>{uuid}</dict></plist>"
            ).encode("utf-8")

        self.assertEqual(logagem.id_de_plist(com("<key>VolumeUUID</key><string>AAAA-1</string>")), "AAAA-1")
        self.assertEqual(logagem.id_de_plist(com("<key>DiskUUID</key><string>D-9</string>")), "D-9")
        self.assertIsNone(logagem.id_de_plist(com("<key>VolumeUUID</key><string></string>")))
        self.assertIsNone(logagem.id_de_plist(com("")))
        self.assertTrue(logagem.cartao_trocado("A", "B"))
        self.assertFalse(logagem.cartao_trocado("A", "A"))
        # Sem certeza, não acusa: pasta comum, pedido antigo sem identidade, diskutil sem resposta.
        self.assertFalse(logagem.cartao_trocado(None, "B"))
        self.assertFalse(logagem.cartao_trocado("A", None))
        self.assertFalse(logagem.cartao_trocado(None, None))

    # ---------- extras deste porte ----------
    def test_discos_de_mentira_cartoes_primeiro_e_ejetar_so_tira_da_lista(self):
        monta_cartao(self.volumes / "LUMIX")
        pasta(self.volumes, "SSD_AURORA/FESTIVAL AURORA")
        pasta(self.volumes, "ARQUIVO")
        escreve(self.volumes, "solto.txt", b"arquivo nao e disco")
        link(os.path.abspath(os.sep), self.volumes / "Disco do Sistema")  # como o link do disco do sistema
        (self.volumes / "LUMIX" / logagem.ARQUIVO_ID_DE_TESTE).write_text("UUID-1\n")

        v = logagem.listar_volumes()
        self.assertEqual([(x["nome"], x["cartao"]) for x in v], [("LUMIX", True), ("ARQUIVO", False), ("SSD_AURORA", False)])
        self.assertEqual(set(v[0]), {"caminho", "nome", "cartao", "gravavel", "total", "livre"})
        self.assertEqual(v[0]["caminho"], str(self.volumes / "LUMIX"))
        self.assertTrue(v[0]["gravavel"])
        self.assertGreater(v[0]["total"], 0)
        self.assertEqual(logagem.id_do_volume(self.volumes / "LUMIX/DCIM"), "UUID-1")
        self.assertIsNone(logagem.id_do_volume(self.volumes / "ARQUIVO"))
        self.assertIsNone(logagem.id_do_volume(self.tmp()))

        # Ejetar no modo de teste: some da lista e nada muda no disco (o `_rodar` proibido não é chamado).
        antes = arquivos_de(self.volumes / "LUMIX")
        logagem.ejetar_volume(self.volumes / "LUMIX")
        self.assertEqual([x["nome"] for x in logagem.listar_volumes()], ["ARQUIVO", "SSD_AURORA"])
        self.assertEqual(arquivos_de(self.volumes / "LUMIX"), antes)

    def test_modo_de_teste_nunca_chama_o_diskutil(self):
        with self.assertRaises(RuntimeError):
            _RODAR_DE_VERDADE([logagem.DISKUTIL, "eject", str(self.volumes / "LUMIX")], 5)

    @unittest.skipUnless(sys.platform == "darwin", "o diskutil só existe no macOS")
    def test_fora_do_modo_de_teste_fala_com_o_diskutil_por_uma_porta_so(self):
        # A pasta de discos continua de mentira; só a porta `_rodar` responde como o diskutil.
        monta_cartao(self.volumes / "LUMIX")
        pasta(self.volumes, "REDE")
        chamadas = []

        def diskutil_falso(args, limite):
            chamadas.append(list(args))
            self.assertEqual(args[0], logagem.DISKUTIL)
            if args[1:3] == ["info", "-plist"]:
                if args[3].endswith("/LUMIX"):
                    campos = CARTAO_USB.replace("/Volumes/LUMIX", args[3]) + "<key>VolumeUUID</key><string>U-7</string>"
                    return 0, plist(campos), b""
                return 1, b"", b"Could not find disk"
            if args[1] == "eject":
                return (0, b"", b"") if args[2].endswith("/LUMIX") else (1, b"", b"Volume failed to eject\n")
            raise AssertionError(args)

        self.trocar(logagem, "_modo_de_teste", lambda: False)
        self.trocar(logagem, "_rodar", diskutil_falso)
        v = logagem.listar_volumes()
        self.assertEqual([(x["nome"], x["cartao"], x["gravavel"]) for x in v], [("LUMIX", True, False)])
        self.assertEqual(logagem.id_do_volume(self.volumes / "LUMIX" / "DCIM"), "U-7")
        logagem.ejetar_volume(self.volumes / "LUMIX")
        self.assertEqual(chamadas[-1], [logagem.DISKUTIL, "eject", str(self.volumes / "LUMIX")])
        e = self.erro("Ejetar", logagem.ejetar_volume, self.volumes / "REDE")
        self.assertEqual(e.dados[1], "Volume failed to eject")
        # Só `info` e `eject`: nunca um comando que apague ou formate.
        self.assertTrue(all(c[1] in ("info", "eject") for c in chamadas), chamadas)


# ======================================================================================
# tests/destino_cartao.rs — onde o cartão entra no projeto
# ======================================================================================


class TesteDestino(Base):
    """`tests/destino_cartao.rs`: 02_BRUTOS/<Camera|Fotos>/DIA<n>_<dd.mm>/<operador>/CARD <n>."""

    def test_le_nome_de_dia(self):
        self.assertEqual(logagem.ler_dia("DIA2_07.11"), (2, "07.11"))
        self.assertEqual(logagem.ler_dia("DIA10_31.12"), (10, "31.12"))
        self.assertIsNone(logagem.ler_dia("DIA_07.11"))
        self.assertIsNone(logagem.ler_dia("DIA2_7.11"))
        self.assertIsNone(logagem.ler_dia("OUTRA"))
        # Extras: o Python aceitaria estes números; o Rust (e este porte) não.
        self.assertIsNone(logagem.ler_dia("DIA 2_07.11"))
        self.assertIsNone(logagem.ler_dia("DIA-2_07.11"))
        self.assertIsNone(logagem.ler_dia("DIA2_٠٧.11"))

    def test_sugere_dia_pela_data_e_pelos_existentes(self):
        s = logagem.sugerir_dia
        self.assertEqual(s([], "07.11"), "DIA1_07.11")
        self.assertEqual(s(["DIA1_06.11"], "07.11"), "DIA2_07.11")
        self.assertEqual(s(["DIA1_06.11", "DIA2_07.11"], "07.11"), "DIA2_07.11")
        self.assertEqual(s(["DIA1_06.11", "DIA3_08.11", "Extras"], "09.11"), "DIA4_09.11")

    def test_operadores_do_dia_e_do_anterior(self):
        p = self.tmp()
        pasta(p, "02_BRUTOS/Camera/DIA1_06.11/JU/CARD 1")
        pasta(p, "02_BRUTOS/Camera/DIA1_06.11/IVO")
        pasta(p, "02_BRUTOS/Camera/DIA1_06.11/OSMO NANO")
        pasta(p, "02_BRUTOS/Camera/DIA1_06.11/_lixo")
        pasta(p, "02_BRUTOS/Camera/DIA2_07.11/MOBILE")
        pasta(p, "02_BRUTOS/Camera/DIA2_07.11/ju")
        self.assertEqual(logagem.dias(p, "Camera"), ["DIA1_06.11", "DIA2_07.11"])
        self.assertEqual(logagem.operadores(p, "Camera", "DIA2_07.11"), ["IVO", "ju", "MOBILE", "OSMO NANO"])
        # Dia novo, ainda sem pasta: vale o último dia que existe.
        self.assertEqual(logagem.operadores(p, "Camera", "DIA3_08.11"), ["ju", "MOBILE"])
        self.assertEqual(logagem.operadores(p, "Fotos", "DIA1_06.11"), [])

    def test_proximo_card_pula_buracos(self):
        t = self.tmp()
        self.assertEqual(logagem.proximo_card(t), "CARD 1")
        pasta(t, "CARD 1")
        pasta(t, "CARD 3")
        pasta(t, "CARDX")
        self.assertEqual(logagem.proximo_card(t), "CARD 4")
        self.assertEqual(logagem.proximo_card_apos("CARD 4"), "CARD 5")
        self.assertEqual(logagem.proximo_card_apos("qualquer"), "CARD 1")

    def test_caminho_final_reaproveita_grafia_do_operador(self):
        p = self.tmp()
        pasta(p, "02_BRUTOS/Camera/DIA1_06.11/OSMO NANO")
        self.assertEqual(
            logagem.caminho_final(p, "Camera", "DIA1_06.11", "OSMO_NANO", "CARD 1"),
            p / "02_BRUTOS/Camera/DIA1_06.11/OSMO NANO/CARD 1",
        )
        self.assertEqual(
            logagem.caminho_final(p, "Fotos", "DIA1_06.11", "NICO", "CARD 2"),
            p / "02_BRUTOS/Fotos/DIA1_06.11/NICO/CARD 2",
        )
        self.erro("LocalInvalido", logagem.caminho_final, p, "Camera", "DIA1_06.11", "../x", "CARD 1")
        self.erro("LocalInvalido", logagem.caminho_final, p, "Camera", "", "JU", "CARD 1")
        self.erro("LocalInvalido", logagem.caminho_final, p, "Camera", "DIA1_06.11", "JU", "..")
        # Extra: o tipo só pode ser uma das duas pastas.
        self.erro("LocalInvalido", logagem.caminho_final, p, "../Fora", "DIA1_06.11", "JU", "CARD 1")

    def test_espelha_no_outro_disco_e_no_outro_projeto(self):
        # (Só contas com nomes de caminho: nada aqui é lido do disco.)
        def conferir(v: Path, servidor: Path):
            f = v / "SSD_AURORA/FESTIVAL AURORA/FILME/02_BRUTOS/Camera/DIA2_07.11/JU/CARD 1"
            self.assertEqual(logagem.volume_de(f), v / "SSD_AURORA")
            self.assertIsNone(logagem.volume_de("/Users/x/y"))
            self.assertIsNone(logagem.volume_de(v))
            self.assertEqual(
                logagem.espelhar_em_disco(f, v / "SSD2"),
                v / "SSD2/FESTIVAL AURORA/FILME/02_BRUTOS/Camera/DIA2_07.11/JU/CARD 1",
            )
            self.assertEqual(logagem.espelhar_em_projeto(f, servidor), servidor / "02_BRUTOS/Camera/DIA2_07.11/JU/CARD 1")
            self.assertIsNone(logagem.espelhar_em_projeto(v / "X/sem/brutos", servidor))
            self.assertIsNone(logagem.espelhar_em_disco("/Users/x/02_BRUTOS/Camera", v / "SSD2"))

        conferir(self.volumes, self.clientes / "2026/CLIENTE_X/FESTIVAL AURORA/11_2026/FILME")
        with mock.patch.dict(os.environ):
            del os.environ["LOGAR_VOLUMES"]  # o valor de fábrica: `/Volumes`
            conferir(Path("/Volumes"), Path("/Volumes/SERVIDOR/CLIENTES/2026/CLIENTE_X/FESTIVAL AURORA/11_2026/FILME"))

    def test_acha_projetos_sem_descer_neles(self):
        p = self.tmp()
        pasta(p, "FESTIVAL AURORA/FILME/02_BRUTOS/Camera")
        pasta(p, "FESTIVAL AURORA/FILME/05_EDICAO/Sub/02_BRUTOS")
        pasta(p, "OUTRO JOB/nada")
        pasta(p, "_arquivo/VELHO/02_BRUTOS")
        pasta(p, "@Recycle/X/02_BRUTOS")
        self.assertEqual(logagem.achar_projetos(p, 4), [p / "FESTIVAL AURORA/FILME"])
        self.assertEqual(logagem.achar_projetos(p, 1), [])
        # Extra: a varredura em paralelo (usada no servidor) dá o mesmo resultado.
        pasta(p, "ZETA/CURTA/02_BRUTOS")
        for prof in (0, 1, 2, 4):
            self.assertEqual(logagem.achar_projetos(p, prof, em_paralelo=True), logagem.achar_projetos(p, prof), prof)
        self.assertEqual(logagem.achar_projetos(p / "ZETA/CURTA", 0, em_paralelo=True), [p / "ZETA/CURTA"])


# ======================================================================================
# tests/relatorio.rs
# ======================================================================================


def problemas() -> list:
    return [
        {"arquivo": "DCIM/100/A.MP4", "motivo": "erro ao decodificar: header damaged", "grave": True},
        {"arquivo": "DCIM/100/B.MP4", "motivo": "sem trilha de áudio", "grave": False},
    ]


class TesteRelatorio(Base):
    """`tests/relatorio.rs`. (Os caminhos são só texto do relatório.)"""

    def test_gb_com_virgula(self):
        self.assertEqual(logagem.gb(47_550_000_000), "47,55 GB")
        self.assertEqual(logagem.gb(0), "0,00 GB")

    def test_texto_e_linha_de_log(self):
        r = logagem.Resumo(
            cartao="LUMIX", origem="/Volumes/LUMIX", destinos=["/Volumes/A/CARD 1", "/Volumes/B/CARD 1"],
            modo="paranoico", operador="JU", arquivos=106, bytes=47_550_000_000, copiados=106, ja_logados=0,
            segundos=113.4, problemas=problemas(),
        )
        t = logagem.texto_do_relatorio(r, "2026-11-07 12:02:07")
        self.assertIn("Cartão: LUMIX (/Volumes/LUMIX)", t)
        self.assertIn("Destino 2: /Volumes/B/CARD 1", t)
        self.assertIn("Operador: JU\n", t)
        self.assertIn("Arquivos: 106 (47,55 GB)", t)
        self.assertIn("[GRAVE] DCIM/100/A.MP4: erro ao decodificar: header damaged", t)
        self.assertIn("[aviso] DCIM/100/B.MP4: sem trilha de áudio", t)
        self.assertIn("vídeos decodificados do início ao fim; fotos abertas", t)
        self.assertEqual(
            logagem.linha_log(r),
            "LOGOU: /Volumes/LUMIX -> /Volumes/A/CARD 1 + /Volumes/B/CARD 1 | 106 arquivos | 47,55 GB | "
            "paranoico | 113 s | ok, 1 arquivo(s) com problema de mídia",
        )

    def test_gravar_cria_arquivo_novo_e_nunca_sobrescreve(self):
        t = self.tmp()
        a = logagem.gravar_relatorio(t, "um", "2026-11-07_120207")
        self.assertEqual(a, t / "ascmhl/relatorio_2026-11-07_120207.txt")
        self.assertEqual(a.read_text("utf-8"), "um")
        self.erro("Copia", logagem.gravar_relatorio, t, "dois", "2026-11-07_120207")
        self.assertEqual(a.read_text("utf-8"), "um")

    def test_relatorio_do_modo_rapido_nao_promete_conferencia_do_destino(self):
        r = logagem.Resumo(
            cartao="LUMIX", origem="/Volumes/LUMIX", destinos=["/Volumes/A/CARD 1"], modo="rapido", operador=None,
            arquivos=10, bytes=1_000_000_000, copiados=10, ja_logados=0, segundos=5.0, problemas=[],
        )
        t = logagem.texto_do_relatorio(r, "2026-11-10 12:00:00")
        self.assertIn("Modo: rápido", t)
        self.assertNotIn("Operador:", t, "sem operador informado a linha não aparece")
        self.assertIn("NÃO foi relido", t)
        self.assertNotIn("conferidos por hash", t)
        self.assertIn("| rápido | 5 s | ok", logagem.linha_log(r))
        r.modo = "equilibrado"
        t = logagem.texto_do_relatorio(r, "2026-11-10 12:00:00")
        self.assertTrue("Modo: equilibrado" in t and "conferidos por hash" in t)

    # ---------- extra deste porte ----------
    def test_paranoico_sem_ffmpeg_nao_promete_checagem_de_midia(self):
        r = logagem.Resumo(
            cartao="LUMIX", origem="/Volumes/LUMIX", destinos=["/Volumes/A/CARD 1"], modo="paranoico", operador=None,
            arquivos=10, bytes=1_000_000_000, copiados=10, ja_logados=0, segundos=5.0, problemas=[], midia_checada=False,
        )
        t = logagem.texto_do_relatorio(r, "2026-11-10 12:00:00")
        self.assertIn("cartão lido duas vezes com hashes iguais", t)
        self.assertIn("NÃO foi feita", t)
        self.assertNotIn("vídeos decodificados do início ao fim", t)
        self.assertNotIn("nenhum problema encontrado", t)
        self.assertIn("Mídia: não conferida.", t)


# ======================================================================================
# tests/midia.rs — modo paranoico: checagem de mídia
# ======================================================================================

FERRAMENTAS = Ferramentas(ffmpeg="ffmpeg-falso", ffprobe="ffprobe-falso", sips="sips-falso")
BOM = b"VIDEO dur=2.0 audio=1 decodifica=1"
MUDO = b"VIDEO dur=2.0 audio=0 decodifica=1"
CORTADO = b"VIDEO dur=1.0 audio=1 decodifica=0"
SO_SOFTWARE = b"VIDEO dur=2.0 audio=1 decodifica=1 hw=0"
SEM_DURACAO = b"VIDEO dur=N/A audio=1 decodifica=1"
FOTO_BOA = b"FOTO boa"


class SistemaFalso:
    """Faz o papel do ffprobe, do ffmpeg e do sips. Cada "mídia" de teste é um arquivo de texto
    que diz como o programa de mentira deve reagir a ela."""

    def __init__(self):
        self.chamadas = []

    def de(self, programa: str) -> list:
        return [c for c in self.chamadas if c[0] == programa]

    def __call__(self, args, limite):
        self.chamadas.append(list(args))
        assert limite > 0
        programa = args[0]
        if "-version" in args:
            return 0, b"versao de mentira\n", b""
        if programa == "ffprobe-falso":
            dados = Path(args[-1]).read_bytes()
            if not dados.startswith(b"VIDEO"):
                return 1, b"", b"moov atom not found\n"
            campos = dict(x.split("=") for x in dados.decode().split()[1:])
            j = {"streams": [{"codec_type": "video"}] + ([{"codec_type": "audio"}] if campos["audio"] == "1" else []), "format": {}}
            if campos["dur"] != "N/A":
                j["format"]["duration"] = campos["dur"]
            return 0, json.dumps(j).encode(), b""
        if programa == "sips-falso":
            entrada, saida = args[args.index("--out") - 1], args[args.index("--out") + 1]
            if Path(entrada).read_bytes().startswith(b"FOTO"):
                Path(saida).write_bytes(b"jpeg de mentira")
                return 0, b"", b""
            return 1, b"", b"Error: Cannot extract image from file.\n"
        if programa == "ffmpeg-falso":
            if "null" in args:  # decodificar do começo ao fim
                dados = Path(args[args.index("-i") + 1]).read_bytes()
                campos = dict(x.split("=") for x in dados.decode().split()[1:])
                if "-hwaccel" in args and campos.get("hw") == "0":
                    return 1, b"", b"Failed setup for format videotoolbox_vld: hwaccel initialisation returned error.\n"
                if campos["decodifica"] != "1":
                    return 1, b"", b"hwaccel videotoolbox ruidoso\n[h264 @ 0x1] error while decoding MB 10 20\n"
                # Clipe bom também pode "reclamar" no stderr: só o código de saída conta.
                return 0, b"", b"Failed setup for format videotoolbox_vld\n"
            if "-start_number" in args:  # montar a folha (`-n`: nunca sobrescreve)
                if "-n" not in args or Path(args[-1]).exists():
                    return 1, b"", b"File already exists. Exiting.\n"
                Path(args[-1]).write_bytes(b"folha de mentira " * 100)
                return 0, b"", b""
            if "-frames:v" in args:  # uma célula
                Path(args[-1]).write_bytes(b"celula")
                return 0, b"", b""
            # `ffmpeg -i arquivo` sem saída: descreve a entrada no stderr e sai com erro.
            dados = Path(args[-1]).read_bytes()
            if not dados.startswith(b"VIDEO"):
                return 1, b"", f"[mov,mp4 @ 0x1] moov atom not found\n{args[-1]}: Invalid data found when processing input\n".encode()
            campos = dict(x.split("=") for x in dados.decode().split()[1:])
            dur = "N/A" if campos["dur"] == "N/A" else "00:01:02.50"
            texto = f"Input #0, mov,mp4, from '{args[-1]}':\n  Duration: {dur}, start: 0.000000, bitrate: 100 kb/s\n  Stream #0:0[0x1](und): Video: h264\n"
            if campos["audio"] == "1":
                texto += "  Stream #0:1[0x2](und): Audio: aac (LC), 48000 Hz\n"
            return 1, b"", (texto + "At least one output file must be specified\n").encode()
        raise AssertionError(f"programa inesperado: {args}")


class TesteMidia(Base):
    """`tests/midia.rs`. Lá os testes geram clipes com o ffmpeg de verdade (e pulam se não há
    ffmpeg); aqui o ffmpeg, o ffprobe e o sips são de mentira, porque os testes não podem depender
    deles. A conferência com o ffmpeg de verdade fica em `TesteMidiaDeVerdade` (desligada por padrão)."""

    def setUp(self):
        super().setUp()
        self.sistema = SistemaFalso()
        self.trocar(logagem, "_rodar", self.sistema)

    def test_tipo_pela_extensao(self):
        tipo = logagem.tipo_de_midia
        self.assertEqual(tipo("DCIM/100MVD_2/PM022600.MP4"), logagem.VIDEO)
        self.assertEqual(tipo("x/VID_1.insv"), logagem.VIDEO)
        self.assertEqual(tipo("DCIM/P1000001.RW2"), logagem.FOTO)
        self.assertEqual(tipo("a.NEF"), logagem.FOTO)
        self.assertEqual(tipo("PRIVATE/PANA_GRP/PAVC/LUMIX/FILEINFO.TBL"), logagem.OUTRO)
        self.assertEqual(tipo("sem_extensao"), logagem.OUTRO)
        self.assertEqual(tipo("pasta.mp4/sem_extensao"), logagem.OUTRO)
        self.assertEqual(tipo(".mp4"), logagem.OUTRO)

    def test_video_bom_nao_tem_problema(self):
        p = escreve(self.tmp(), "bom.mp4", BOM)
        self.assertEqual(logagem.checar_video(FERRAMENTAS, p, "bom.mp4"), [])
        decodificou = [c for c in self.sistema.de("ffmpeg-falso") if "null" in c]
        self.assertEqual(len(decodificou), 1)
        # Decodifica vídeo e áudio inteiros, para lugar nenhum, parando no primeiro erro.
        for pedaco in (["-xerror"], ["-map", "0:v?", "-map", "0:a?", "-f", "null", "-"], ["-i", str(p)]):
            self.assertIn(" ".join(pedaco), " ".join(decodificou[0]))

    def test_video_sem_audio_e_so_aviso(self):
        p = escreve(self.tmp(), "mudo.mp4", MUDO)
        r = logagem.checar_video(FERRAMENTAS, p, "mudo.mp4")
        self.assertEqual(len(r), 1)
        self.assertFalse(r[0]["grave"])
        self.assertIn("áudio", r[0]["motivo"])

    def test_video_cortado_ou_zerado_e_grave(self):
        t = self.tmp()
        r = logagem.checar_video(FERRAMENTAS, escreve(t, "cortado.mp4", CORTADO), "cortado.mp4")
        self.assertTrue(any(p["grave"] and "decodificar" in p["motivo"] for p in r), r)
        # O motivo é a primeira linha útil, sem o ruído da aceleração por hardware.
        self.assertEqual(r[0]["motivo"], "erro ao decodificar: [h264 @ 0x1] error while decoding MB 10 20")
        r = logagem.checar_video(FERRAMENTAS, escreve(t, "lixo.mp4", b"nao sou um video"), "lixo.mp4")
        self.assertEqual(r, [{"arquivo": "lixo.mp4", "motivo": "não abre: moov atom not found", "grave": True}])
        r = logagem.checar_video(FERRAMENTAS, escreve(t, "vazio.mp4", SEM_DURACAO), "vazio.mp4")
        self.assertEqual([(p["motivo"], p["grave"]) for p in r], [("sem duração (arquivo incompleto?)", True)])

    def test_foto_boa_e_foto_quebrada(self):
        t = self.tmp()
        boa = escreve(t, "boa.jpg", FOTO_BOA)
        self.assertIsNone(logagem.checar_foto(FERRAMENTAS, boa, "boa.jpg"))
        ruim = escreve(t, "ruim.jpg", b"nao sou uma foto")
        p = logagem.checar_foto(FERRAMENTAS, ruim, "ruim.jpg")
        self.assertTrue(p["grave"])
        # O sips só escreve em pasta temporária, nunca ao lado da foto.
        self.assertEqual(arquivos_de(t), ["boa.jpg", "ruim.jpg"])
        for c in self.sistema.de("sips-falso"):
            self.assertFalse(c[c.index("--out") + 1].startswith(str(t)))

    def test_checar_cartao_inteiro_e_folha_de_miniaturas(self):
        t = self.tmp()
        card = t / "CARD 1"
        escreve(card, "DCIM/100/A.MP4", BOM)
        escreve(card, "DCIM/100/B.MP4", BOM)
        escreve(card, "DCIM/100/C.JPG", FOTO_BOA)
        escreve(card, "DCIM/100/D.JPG", b"quebrada")
        escreve(card, "PRIVATE/INDEX.TBL", b"indice")
        plano = logagem.planejar(card)
        antes = arquivos_de(card)

        passos = []
        achados = logagem.checar_midia(FERRAMENTAS, card, plano.itens, lambda feitos, total, _: passos.append((feitos, total)))
        self.assertEqual(len(achados), 1)
        self.assertEqual(achados[0]["arquivo"], "DCIM/100/D.JPG")
        self.assertEqual(passos[-1], (4, 4), "4 mídias; o .TBL fica de fora")

        saida = t / "ascmhl"
        folhas = logagem.folha_miniaturas(FERRAMENTAS, card, plano.itens, saida, "2026-11-07_120000")
        self.assertEqual(folhas, [saida / "miniaturas_2026-11-07_120000_1.jpg"])
        self.assertGreater(folhas[0].stat().st_size, 1000)
        # 3 quadros por vídeo (5 %, 50 % e 95 % de 2 s) + 1 foto boa = 7 células, 2 linhas de 6.
        montagem = [c for c in self.sistema.de("ffmpeg-falso") if "-start_number" in c][0]
        self.assertIn("tile=6x2:padding=4:color=black", montagem)
        self.assertIn("-n", montagem)
        tempos = [c[c.index("-ss") + 1] for c in self.sistema.de("ffmpeg-falso") if "-ss" in c]
        self.assertEqual(tempos, ["0.100", "1.000", "1.900"] * 2)
        # Nada novo dentro do cartão conferido; e a folha nunca sobrescreve uma que já existe.
        self.assertEqual(arquivos_de(card), antes)
        with self.assertRaises(RuntimeError):
            logagem.folha_miniaturas(FERRAMENTAS, card, plano.itens, saida, "2026-11-07_120000")

    # ---------- tempo limite (a porta de verdade, com programas inofensivos) ----------
    @unittest.skipUnless(os.path.exists("/bin/sleep"), "precisa de /bin/sleep")
    def test_processo_que_trava_e_morto_no_tempo_limite(self):
        inicio = time.monotonic()
        with self.assertRaises(TimeoutError) as cm:
            _RODAR_DE_VERDADE(["/bin/sleep", "30"], 0.4)
        self.assertIn("tempo limite", str(cm.exception))
        self.assertLess(time.monotonic() - inicio, 5)

    @unittest.skipUnless(os.path.exists("/bin/sh"), "precisa de /bin/sh")
    def test_processo_normal_devolve_saida_e_codigo(self):
        codigo, out, err = _RODAR_DE_VERDADE(["/bin/sh", "-c", "echo oi; echo erro >&2; exit 3"], 10)
        self.assertEqual(out.decode().strip(), "oi")
        self.assertEqual(err.decode().strip(), "erro")
        self.assertEqual(codigo, 3)

    # ---------- extras deste porte ----------
    @unittest.skipUnless(sys.platform == "darwin", "a aceleração por hardware só é tentada no macOS")
    def test_falha_da_aceleracao_por_hardware_tenta_de_novo_por_software(self):
        p = escreve(self.tmp(), "so_software.mp4", SO_SOFTWARE)
        self.assertEqual(logagem.checar_video(FERRAMENTAS, p, "so_software.mp4"), [])
        decodificou = [c for c in self.sistema.de("ffmpeg-falso") if "null" in c]
        self.assertEqual(["-hwaccel" in c for c in decodificou], [True, False])

    def test_sem_ffprobe_a_duracao_e_o_audio_saem_do_ffmpeg(self):
        so_ffmpeg = Ferramentas(ffmpeg="ffmpeg-falso", ffprobe=None, sips="sips-falso")
        t = self.tmp()
        self.assertEqual(logagem._sondar(so_ffmpeg, escreve(t, "bom.mp4", BOM)), {"erro": None, "dur": 62.5, "audio": True})
        self.assertEqual(logagem.checar_video(so_ffmpeg, t / "bom.mp4", "bom.mp4"), [])
        r = logagem.checar_video(so_ffmpeg, escreve(t, "mudo.mp4", MUDO), "mudo.mp4")
        self.assertEqual([(p["motivo"], p["grave"]) for p in r], [("sem trilha de áudio", False)])
        r = logagem.checar_video(so_ffmpeg, escreve(t, "vazio.mp4", SEM_DURACAO), "vazio.mp4")
        self.assertEqual([(p["motivo"], p["grave"]) for p in r], [("sem duração (arquivo incompleto?)", True)])
        r = logagem.checar_video(so_ffmpeg, escreve(t, "lixo.mp4", b"nao sou um video"), "lixo.mp4")
        self.assertEqual([(p["motivo"], p["grave"]) for p in r], [("não abre: [mov,mp4 @ 0x1] moov atom not found", True)])
        self.assertEqual(self.sistema.de("ffprobe-falso"), [])

    def test_sem_sips_as_fotos_viram_um_aviso_so(self):
        sem_sips = Ferramentas(ffmpeg="ffmpeg-falso", ffprobe="ffprobe-falso", sips=None)
        card = self.tmp()
        escreve(card, "DCIM/A.MP4", BOM)
        escreve(card, "DCIM/C.JPG", FOTO_BOA)
        escreve(card, "DCIM/D.RW2", b"quebrada")
        r = logagem.checar_midia(sem_sips, card, logagem.planejar(card).itens)
        self.assertEqual([(p["arquivo"], p["grave"]) for p in r], [("(fotos)", False)])
        self.assertIn("2 foto(s)", r[0]["motivo"])

    def test_clipe_que_trava_vira_problema_e_a_checagem_segue(self):
        card = self.tmp()
        escreve(card, "DCIM/A.MP4", BOM)
        escreve(card, "DCIM/B.MP4", BOM)
        falso = self.sistema

        def trava_no_primeiro(args, limite):
            if "null" in args and args[args.index("-i") + 1].endswith("A.MP4"):
                raise TimeoutError("passou do tempo limite de 126 s e foi interrompido")
            return falso(args, limite)

        self.trocar(logagem, "_rodar", trava_no_primeiro)
        r = logagem.checar_midia(FERRAMENTAS, card, logagem.planejar(card).itens)
        self.assertEqual([(p["arquivo"], p["grave"]) for p in r], [("DCIM/A.MP4", True)])
        self.assertIn("tempo limite", r[0]["motivo"])
        self.assertEqual(logagem._limite_decodificar(2.0), 126.0)
        self.assertEqual(logagem._limite_decodificar(0.0), 1800.0)

    def test_localiza_ffmpeg_do_pacote_quando_nao_ha_outro(self):
        self.trocar(logagem, "_candidatos_de", lambda nome: [])
        self.trocar(logagem, "_ffmpeg_do_pacote", lambda: "/pacote/ffmpeg-falso")
        f = logagem.localizar_ferramentas()
        self.assertEqual((f.ffmpeg, f.ffprobe), ("/pacote/ffmpeg-falso", None))
        self.assertEqual(self.sistema.chamadas, [["/pacote/ffmpeg-falso", "-version"]])
        self.trocar(logagem, "_ffmpeg_do_pacote", lambda: None)
        self.assertIsNone(logagem.localizar_ferramentas())

    def test_miniaturas_nao_sobrescrevem_no_segundo_destino(self):
        t = self.tmp()
        folha = escreve(t, "a/miniaturas_1.jpg", b"folha nova")
        ja = escreve(t, "b/miniaturas_1.jpg", b"ja estava aqui")
        with self.assertRaises(FileExistsError):
            logagem._copiar_sem_sobrescrever(folha, ja)
        self.assertEqual(ja.read_bytes(), b"ja estava aqui")
        logagem._copiar_sem_sobrescrever(folha, t / "b/miniaturas_2.jpg")
        self.assertEqual((t / "b/miniaturas_2.jpg").read_bytes(), b"folha nova")


@unittest.skipUnless(os.environ.get("LOGAR_TESTE_FFMPEG") == "1", "só com LOGAR_TESTE_FFMPEG=1 (usa o ffmpeg desta máquina)")
class TesteMidiaDeVerdade(Base):
    """`tests/midia.rs` como no Rust, com o ffmpeg/ffprobe/sips de verdade. Desligado por padrão:
    os testes não podem depender do ffmpeg. Só gera e lê arquivos em pasta temporária."""

    def setUp(self):
        super().setUp()
        self.trocar(logagem, "_rodar", _RODAR_DE_VERDADE)
        self.f = logagem.localizar_ferramentas()
        if self.f is None:
            self.skipTest("ffmpeg não encontrado")

    def gerar_video(self, saida: Path, com_audio: bool) -> Path:
        saida.parent.mkdir(parents=True, exist_ok=True)
        c = [self.f.ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=25"]
        if com_audio:
            c += ["-f", "lavfi", "-i", "sine=duration=2", "-c:a", "aac", "-shortest"]
        c += ["-c:v", "mpeg4", str(saida)]
        self.assertEqual(_RODAR_DE_VERDADE(c, 120)[0], 0)
        return saida

    def gerar_foto(self, saida: Path) -> Path:
        saida.parent.mkdir(parents=True, exist_ok=True)
        c = [self.f.ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=640x480", "-frames:v", "1", str(saida)]
        self.assertEqual(_RODAR_DE_VERDADE(c, 120)[0], 0)
        return saida

    def variantes(self):
        yield "como achado", self.f
        if self.f.ffprobe:
            yield "sem ffprobe", Ferramentas(ffmpeg=self.f.ffmpeg, ffprobe=None, sips=self.f.sips)

    def test_videos_bons_mudos_cortados_e_zerados(self):
        t = self.tmp()
        bom = self.gerar_video(t / "bom.mp4", True)
        mudo = self.gerar_video(t / "mudo.mp4", False)
        dados = bom.read_bytes()
        cortado = escreve(t, "cortado.mp4", dados[: len(dados) // 2])
        z = bytearray(dados)
        z[len(z) // 3: len(z) // 3 + 4000] = bytes(4000)
        zerado = escreve(t, "zerado.mp4", bytes(z))
        for nome, f in self.variantes():
            with self.subTest(nome):
                self.assertEqual(logagem.checar_video(f, bom, "bom.mp4"), [])
                r = logagem.checar_video(f, mudo, "mudo.mp4")
                self.assertEqual([p["grave"] for p in r], [False], r)
                self.assertIn("áudio", r[0]["motivo"])
                r = logagem.checar_video(f, cortado, "cortado.mp4")
                self.assertTrue(any(p["grave"] for p in r), r)
                r = logagem.checar_video(f, zerado, "zerado.mp4")
                self.assertTrue(any(p["grave"] and "decodificar" in p["motivo"] for p in r), r)

    def test_fotos_cartao_inteiro_e_folha_de_miniaturas(self):
        t = self.tmp()
        card = t / "CARD 1"
        self.gerar_video(card / "DCIM/100/A.MP4", True)
        self.gerar_video(card / "DCIM/100/B.MP4", True)
        self.gerar_foto(card / "DCIM/100/C.JPG")
        escreve(card, "DCIM/100/D.JPG", b"quebrada")
        escreve(card, "PRIVATE/INDEX.TBL", b"indice")
        plano = logagem.planejar(card)
        for nome, f in self.variantes():
            with self.subTest(nome):
                if f.sips:
                    self.assertIsNone(logagem.checar_foto(f, card / "DCIM/100/C.JPG", "C.JPG"))
                    self.assertTrue(logagem.checar_foto(f, card / "DCIM/100/D.JPG", "D.JPG")["grave"])
                passos = []
                achados = logagem.checar_midia(f, card, plano.itens, lambda feitos, total, _: passos.append((feitos, total)))
                if f.sips:
                    self.assertEqual([p["arquivo"] for p in achados], ["DCIM/100/D.JPG"], achados)
                self.assertEqual(passos[-1], (4, 4))
                saida = t / nome / "ascmhl"
                folhas = logagem.folha_miniaturas(f, card, plano.itens, saida, "2026-11-07_120000")
                self.assertEqual(folhas, [saida / "miniaturas_2026-11-07_120000_1.jpg"])
                self.assertGreater(folhas[0].stat().st_size, 1000)


# ======================================================================================
# src/fila.rs — a fila (só estado e contas)
# ======================================================================================


class TesteFila(Base):
    """Os testes de dentro de `src/fila.rs`. (Os caminhos são só nomes: a fila não lê disco.)"""

    def pedido(self, origem: str) -> Pedido:
        return Pedido(origem=str(self.volumes / origem), destinos=[str(self.volumes / "SSD/CARD 1")])

    def resultado(self) -> dict:
        return {"arquivos": 1, "bytes": 1, "copiados": 1, "ja_logados": 0, "segundos": 1.0, "destinos": [], "problemas": [], "miniaturas": []}

    def test_um_cartao_por_vez_em_ordem(self):
        f = Fila()
        a = f.enfileirar(self.pedido("A"))
        b = f.enfileirar(self.pedido("B"))
        self.assertEqual(f.pegar_proximo()[0], a)
        self.assertIsNone(f.pegar_proximo(), "um já está rodando")
        f.concluir(a, self.resultado())
        self.assertEqual(f.pegar_proximo()[0], b)
        f.concluir(b, erro="parou")
        self.assertIsNone(f.pegar_proximo())
        self.assertEqual(f.lista()[1]["estado"], {"tipo": "Falhou", "erro": "parou"})
        self.assertEqual(f.lista()[0]["cartao"], "A")
        self.assertEqual(f.lista()[0]["estado"]["tipo"], "Pronto")

    def test_pendentes_ocupado_e_porcentagem(self):
        f = Fila()
        a = f.enfileirar(self.pedido("LUMIX"))
        f.enfileirar(self.pedido("OUTRO/DCIM"))
        f.pegar_proximo()
        f.andamento(a, {**logagem.andamento_vazio(), "pct": 42})
        self.assertEqual(f.porcentagem(), 42)
        self.assertEqual(len(f.pendentes()), 2)
        self.assertTrue(f.ocupado(self.volumes / "LUMIX"))
        self.assertTrue(f.ocupado(self.volumes / "OUTRO"))
        self.assertFalse(f.ocupado(self.volumes / "LUMI"), "só o nome começa igual")
        f.concluir(a, self.resultado())
        self.assertFalse(f.ocupado(self.volumes / "LUMIX"))
        self.assertEqual(len(f.pendentes()), 1)
        self.assertIsNone(f.porcentagem())

    def test_reservados_incluem_pedidos_salvos(self):
        vivo = self.pedido("A")
        salvo = self.pedido("B")
        salvo.destinos = [str(self.volumes / "SSD/CARD 2"), str(self.volumes / "SRV/CARD 2")]
        self.assertEqual(
            logagem.destinos_reservados([vivo], [salvo]),
            [str(self.volumes / "SSD/CARD 1"), str(self.volumes / "SSD/CARD 2"), str(self.volumes / "SRV/CARD 2")],
        )
        self.assertEqual(logagem.destinos_reservados([], []), [])

    def prog(self, fase: str, feitos: int) -> Progresso:
        return Progresso(fase, feitos, 100, 1, 2, "a")

    def test_medidor_soma_as_etapas(self):
        m = Medidor("equilibrado")
        self.assertEqual(m.de_logagem(self.prog(logagem.COPIANDO, 50))["pct"], 50)
        self.assertEqual(m.de_logagem(self.prog(logagem.VERIFICANDO, 10))["pct"], 50, "verificação não recua a barra")
        p = Medidor("paranoico")
        self.assertEqual(p.de_logagem(self.prog(logagem.COPIANDO, 100))["pct"], 50)
        self.assertEqual(p.de_logagem(self.prog(logagem.SEGUNDA_LEITURA, 50))["pct"], 62)
        self.assertEqual(Medidor.de_midia(2, 4, "x")["pct"], 87)
        self.assertEqual(Medidor.de_midia(0, 0, "")["pct"], 100)
        a = m.de_logagem(self.prog(logagem.SEGUNDA_LEITURA, 50))
        self.assertEqual(set(a), {"fase", "pct", "arquivos_feitos", "arquivos_total", "atual"})
        self.assertEqual((a["fase"], a["arquivos_feitos"], a["arquivos_total"], a["atual"]), ("SegundaLeitura", 1, 2, "a"))

    def test_pedido_salvo_sem_modo_volta_equilibrado(self):
        p = Pedido.de_dict(json.loads('{"origem":"/x/LUMIX","destinos":["/x/SSD/CARD 1"],"paranoico":true}'))
        self.assertEqual(p.modo, "equilibrado")
        p = Pedido.de_dict(json.loads('{"origem":"/x/LUMIX","destinos":[],"modo":"rapido"}'))
        self.assertEqual(p.modo, "rapido")
        # Extras: vai e volta do JSON; lixo não vira pedido.
        p = Pedido(origem="/x/LUMIX", destinos=["/x/A"], modo="paranoico", cartao_id="U-1", operador="JU")
        self.assertEqual(Pedido.de_dict(json.loads(json.dumps(p.para_dict()))), p)
        for lixo in (None, 3, "x", {}, {"origem": "/x"}, {"origem": 3, "destinos": []}, {"origem": "/x", "destinos": [1]}):
            self.assertIsNone(Pedido.de_dict(lixo), lixo)

    def test_medidor_no_rapido_chega_a_100_so_com_a_copia(self):
        m = Medidor("rapido")
        p = lambda fase, feitos: Progresso(fase, feitos, 100, 0, 1, "a")
        self.assertEqual(m.de_logagem(p(logagem.COPIANDO, 50))["pct"], 50)
        self.assertEqual(m.de_logagem(p(logagem.COPIANDO, 100))["pct"], 100)
        m = Medidor("paranoico")
        self.assertEqual(m.de_logagem(p(logagem.COPIANDO, 100))["pct"], 50)

    # ---------- extras deste porte ----------
    def test_tirar_so_trabalho_terminado(self):
        f = Fila()
        a = f.enfileirar(self.pedido("A"))
        b = f.enfileirar(self.pedido("B"))
        self.assertFalse(f.tirar(a), "esperando não sai")
        f.pegar_proximo()
        self.assertFalse(f.tirar(a), "rodando não sai")
        f.concluir(a, self.resultado())
        self.assertTrue(f.tirar(a))
        self.assertFalse(f.tirar(a))
        self.assertFalse(f.tirar(999))
        self.assertEqual([t["id"] for t in f.lista()], [b])
        # O número de um trabalho tirado não é reaproveitado.
        self.assertEqual(f.enfileirar(self.pedido("C")), 3)

    def test_ocupado_como_destino(self):
        f = Fila()
        a = f.enfileirar(self.pedido("LUMIX"))
        self.assertTrue(f.ocupado_como_destino(self.volumes / "SSD"))
        self.assertFalse(f.ocupado_como_destino(self.volumes / "LUMIX"))
        f.pegar_proximo()
        f.concluir(a, erro="parou")
        self.assertFalse(f.ocupado_como_destino(self.volumes / "SSD"))


# ======================================================================================
# logagem_cmd.rs — a fila rodando e os comandos da tela (extras deste porte)
# ======================================================================================


class ComProjeto(Base):
    """Um cartão, um SSD com um projeto e o mesmo projeto no servidor, tudo de mentira."""

    def setUp(self):
        super().setUp()
        self.cartao = monta_cartao(self.volumes / "LUMIX")
        self.projeto = pasta(self.volumes, "SSD_AURORA/FESTIVAL AURORA/FILME")
        pasta(self.projeto, "02_BRUTOS/Camera")
        self.ano = str(datetime.now().year)
        self.projeto_servidor = pasta(self.clientes, f"{self.ano}/CLIENTE_X/FESTIVAL AURORA/FILME")
        pasta(self.projeto_servidor, "02_BRUTOS/Camera")
        self.destino = self.projeto / "02_BRUTOS/Camera/DIA1_06.11/JU/CARD 1"
        self.mudancas = []
        self.avisos = []

    def servico(self, **k) -> Servico:
        s = Servico(ao_mudar=self.mudancas.append, ao_terminar=self.avisos.append, com_thread=False, **k)
        self.addCleanup(s.encerrar, 0)
        return s

    def trabalho(self, s: Servico, id: int) -> dict:
        return next(t for t in s.estado()["trabalhos"] if t["id"] == id)

    def identico(self, destino: Path):
        plano = logagem.planejar(self.cartao)
        for item in plano.itens:
            self.assertEqual((self.cartao / item.rel).read_bytes(), (Path(destino) / item.rel).read_bytes(), item.rel)
        self.assertTrue(all(not a.endswith(".parcial") for a in arquivos_de(destino)), arquivos_de(destino))


class TesteServico(ComProjeto):
    def test_logar_copia_confere_e_deixa_relatorio_e_log(self):
        acordado = []
        self.trocar(logagem, "_manter_acordado", lambda: acordado.append("acordou") or "processo")
        self.trocar(logagem, "_soltar_acordado", lambda p: acordado.append(f"soltou {p}"))
        s = self.servico()
        antes = arquivos_de(self.cartao)
        id = s.logar(str(self.cartao), [str(self.destino)], "equilibrado", " JU ")
        self.assertEqual(self.trabalho(s, id)["estado"], {"tipo": "Esperando"})
        self.assertEqual(json.loads(self.arquivo_fila.read_text("utf-8"))[0]["origem"], str(self.cartao))
        self.assertEqual(acordado, [], "só segura o Mac acordado enquanto loga")

        self.assertTrue(s.processar_proximo())
        self.assertFalse(s.processar_proximo())
        self.assertEqual(acordado, ["acordou", "soltou processo"])

        t = self.trabalho(s, id)
        self.assertEqual(set(t), {"id", "cartao", "pedido", "estado"})
        self.assertEqual(t["cartao"], "LUMIX")
        self.assertEqual(t["pedido"], {"origem": str(self.cartao), "destinos": [str(self.destino)], "modo": "equilibrado", "cartao_id": None, "operador": "JU"})
        self.assertEqual(t["estado"]["tipo"], "Pronto")
        r = t["estado"]["resultado"]
        self.assertEqual(set(r), {"arquivos", "bytes", "copiados", "ja_logados", "segundos", "destinos", "problemas", "miniaturas"})
        self.assertEqual((r["arquivos"], r["copiados"], r["ja_logados"], r["problemas"], r["miniaturas"]), (4, 4, 0, [], []))
        self.identico(self.destino)
        self.assertEqual(arquivos_de(self.cartao), antes, "o cartão não muda")

        # ascmhl: o .mhl e o relatório.
        nomes = sorted(os.listdir(self.destino / "ascmhl"))
        self.assertEqual(len(nomes), 2, nomes)
        self.assertTrue(nomes[0].startswith("0001_LUMIX_") and nomes[0].endswith(".mhl"))
        self.assertTrue(nomes[1].startswith("relatorio_") and nomes[1].endswith(".txt"))
        texto = (self.destino / "ascmhl" / nomes[1]).read_text("utf-8")
        self.assertIn(f"Logagem de cartão — Gerador de Pastas v{pastas.VERSAO_APP}\n", texto)
        self.assertIn(f"Cartão: LUMIX ({self.cartao})\n", texto)
        self.assertIn("Modo: equilibrado\nOperador: JU\n", texto)
        self.assertIn(f"Destino 1: {self.destino}\n", texto)
        self.assertIn("Copiados agora: 4 | Já estavam verificados: 0\n", texto)

        # A linha LOGOU: no log local e no _log.txt do servidor (de mentira).
        for linhas in (self.log_local(), self.log_servidor()):
            self.assertEqual(len(linhas), 1, linhas)
            self.assertIn(f"| LOGOU: {self.cartao} -> {self.destino} | 4 arquivos | 0,01 GB | equilibrado | ", linhas[0])
            self.assertTrue(linhas[0].endswith(f"s | ok | v{pastas.VERSAO_APP}"), linhas[0])
        self.assertIn("| teste @ maquina-de-teste |", self.log_servidor()[0])

        # Fila salva vazia; andamento e aviso de fim entregues.
        self.assertEqual(json.loads(self.arquivo_fila.read_text("utf-8")), [])
        self.assertEqual(set(self.mudancas[-1]), {"trabalhos", "salvos", "pct"})
        tipos = [m["trabalhos"][0]["estado"]["tipo"] for m in self.mudancas]
        self.assertEqual((tipos[0], tipos[-1]), ("Esperando", "Pronto"))
        self.assertIn("Rodando", tipos)
        json.dumps(self.mudancas)  # tudo pronto para JSON
        self.assertEqual(self.avisos, [{"titulo": "Cartão LUMIX verificado", "corpo": "4 arquivos · 0,01 GB · 1 destino(s)", "ok": True, "cartao": "LUMIX", "id": id}])

    def test_andamento_mostra_a_porcentagem_enquanto_roda(self):
        self.trocar(logagem.time, "monotonic", iter(range(0, 10_000_000)).__next__)  # cada aviso "passa" 1 s
        s = self.servico()
        s.logar(str(self.cartao), [str(self.destino)])
        s.processar_proximo()
        rodando = [m["trabalhos"][0]["estado"]["andamento"] for m in self.mudancas if m["trabalhos"][0]["estado"]["tipo"] == "Rodando"]
        self.assertEqual(rodando[0], logagem.andamento_vazio())
        pcts = [a["pct"] for a in rodando]
        self.assertEqual(pcts, sorted(pcts), "a barra não recua")
        self.assertEqual(pcts[-1], 100)
        self.assertTrue(any(a["fase"] == "Verificando" and a["atual"] == "DCIM/100MVD_2/PM020001.MP4" for a in rodando))
        self.assertTrue(any(m["pct"] == 100 for m in self.mudancas))
        self.assertIsNone(self.mudancas[-1]["pct"])

    def test_retomada_depois_de_queda_com_parcial(self):
        # O Orbit caiu no meio: o pedido ficou no JSON, metade dos arquivos já verificada e um .parcial.
        escreve(self.destino, "DCIM/100MVD_2/PM020002.MP4", b"segundo clipe")
        escreve(self.destino, "PRIVATE/PANA_GRP/PAVC/LUMIX/info.bin", b"\x00\x01\x02")
        escreve(self.destino, "DCIM/100MVD_2/PM020001.MP4.parcial", b"pela metade")
        escreve(self.arquivo_fila.parent, self.arquivo_fila.name, json.dumps([
            {"origem": str(self.cartao), "destinos": [str(self.destino)], "modo": "equilibrado", "cartao_id": None, "operador": "JU"},
        ]).encode())

        s = self.servico()
        self.assertEqual(s.estado(), {"trabalhos": [], "salvos": 1, "pct": None}, "nada recomeça sozinho")
        self.assertFalse(s.processar_proximo())
        self.assertEqual(s.retomar(), 1)
        self.assertEqual(s.estado()["salvos"], 0)
        self.assertTrue(s.processar_proximo())
        r = s.estado()["trabalhos"][0]["estado"]["resultado"]
        self.assertEqual((r["copiados"], r["ja_logados"]), (2, 2))
        self.identico(self.destino)
        self.assertEqual(json.loads(self.arquivo_fila.read_text("utf-8")), [])
        self.assertEqual(s.retomar(), 0)

    def test_fechar_o_orbit_no_meio_deixa_o_pedido_salvo_e_retoma(self):
        s = self.servico()
        # Assim que o cartão começa a rodar, o Orbit "fecha".
        s.ao_mudar = lambda estado: s.encerrar(0) if any(t["estado"]["tipo"] == "Rodando" for t in estado["trabalhos"]) else None
        s.logar(str(self.cartao), [str(self.destino)], "equilibrado", "JU")
        s.processar_proximo()
        self.assertEqual(s.estado()["trabalhos"][0]["estado"], {"tipo": "Esperando"}, "não virou Pronto nem Falhou")
        self.assertEqual(arquivos_de(self.destino), ["DCIM/100MVD_2/PM020001.MP4.parcial"], "parou no primeiro bloco")
        self.assertLess((self.destino / "DCIM/100MVD_2/PM020001.MP4.parcial").stat().st_size, len(GRANDE))
        self.assertEqual(len(json.loads(self.arquivo_fila.read_text("utf-8"))), 1)
        self.assertEqual(self.log_local(), [], "interrupção não é erro nem LOGOU")
        self.assertEqual(self.avisos, [])

        # O Orbit abre de novo: a tela oferece retomar.
        s2 = self.servico()
        self.assertEqual(s2.estado()["salvos"], 1)
        self.assertEqual(s2.retomar(), 1)
        s2.processar_proximo()
        t = s2.estado()["trabalhos"][0]
        self.assertEqual(t["estado"]["tipo"], "Pronto", t)
        self.assertEqual(t["pedido"]["operador"], "JU")
        self.assertEqual(t["estado"]["resultado"]["copiados"], 4)
        self.identico(self.destino)

    def test_conflito_que_nao_sobrescreve(self):
        ja = escreve(self.destino, "DCIM/100MVD_2/PM020002.MP4", b"OUTRO conteudo com o mesmo nome")
        s = self.servico()
        id = s.logar(str(self.cartao), [str(self.destino)])
        s.processar_proximo()
        estado = self.trabalho(s, id)["estado"]
        self.assertEqual(estado["tipo"], "Falhou")
        self.assertIn("conteúdo DIFERENTE", estado["erro"])
        self.assertIn(str(ja), estado["erro"])
        self.assertEqual(ja.read_bytes(), b"OUTRO conteudo com o mesmo nome")
        self.assertFalse((self.destino / "ascmhl").exists(), "sem MHL nem relatório quando a logagem falha")
        self.assertTrue(all(not a.endswith(".parcial") for a in arquivos_de(self.destino)))
        # O que veio antes do conflito e foi verificado fica (é o que a retomada aproveita).
        self.assertEqual((self.destino / "DCIM/100MVD_2/PM020001.MP4").read_bytes(), GRANDE)
        self.assertEqual(len(self.log_local()), 1)
        self.assertIn(f"| ERRO ao logar {self.cartao} -> {self.destino}: Já existe um arquivo com esse nome", self.log_local()[0])
        self.assertEqual(len(self.log_servidor()), 1)
        self.assertEqual(json.loads(self.arquivo_fila.read_text("utf-8")), [], "falhou: não fica para retomar sozinho")
        self.assertEqual(self.avisos[0]["titulo"], "Logagem parou: LUMIX")
        self.assertFalse(self.avisos[0]["ok"])
        # A fila segue: o próximo cartão roda normalmente.
        outro = monta_cartao(self.volumes / "LUMIX_B")
        id2 = s.logar(str(outro), [str(self.destino.parent / "CARD 2")])
        s.processar_proximo()
        self.assertEqual(self.trabalho(s, id2)["estado"]["tipo"], "Pronto")

    def test_reserva_de_card_na_fila_e_nos_pedidos_salvos(self):
        dir_op = self.destino.parent
        pasta(dir_op, "CARD 1")
        # Um pedido salvo da última sessão (ainda sem retomar) já segura o CARD 2...
        escreve(self.arquivo_fila.parent, self.arquivo_fila.name, json.dumps([
            {"origem": str(self.volumes / "CARTAO_DE_ONTEM"), "destinos": [str(dir_op / "CARD 2")]},
        ]).encode())
        s = self.servico()
        sug = s.sugerir(str(self.projeto), "Camera", "DIA1_06.11", "ju", hoje="06.11")
        self.assertEqual((sug["card"], sug["final_"]), ("CARD 3", str(dir_op / "CARD 3")))
        # ...e um cartão na fila segura o CARD 3 (e o espelho dele no servidor).
        espelho = logagem.espelhar(sug["final_"], str(self.projeto_servidor), True)
        self.assertEqual(espelho, str(self.projeto_servidor / "02_BRUTOS/Camera/DIA1_06.11/JU/CARD 3"))
        id = s.logar(str(self.cartao), [sug["final_"], espelho])
        self.assertEqual(s.sugerir(str(self.projeto), "Camera", "DIA1_06.11", "JU", hoje="06.11")["card"], "CARD 4")
        self.assertEqual(s.sugerir(str(self.projeto_servidor), "Camera", "DIA1_06.11", "JU", hoje="06.11")["card"], "CARD 1",
                         "no servidor o CARD 3 está reservado, mas o próximo livre ainda é o 1")
        pasta(self.projeto_servidor, "02_BRUTOS/Camera/DIA1_06.11/JU/CARD 2")
        self.assertEqual(s.sugerir(str(self.projeto_servidor), "Camera", "DIA1_06.11", "JU", hoje="06.11")["card"], "CARD 4")
        # Outro operador não é afetado.
        self.assertEqual(s.sugerir(str(self.projeto), "Camera", "DIA1_06.11", "IVO", hoje="06.11")["card"], "CARD 1")
        # Depois de logado, a pasta existe e a conta continua certa sem a reserva.
        s.processar_proximo()
        self.assertEqual(self.trabalho(s, id)["estado"]["tipo"], "Pronto")
        self.assertEqual(s.sugerir(str(self.projeto), "Camera", "DIA1_06.11", "JU", hoje="06.11")["card"], "CARD 4")
        # Descartar os salvos solta o CARD 2 deles (que nunca chegou a existir).
        s.descartar()
        self.assertEqual(s.estado()["salvos"], 0)
        self.assertEqual(json.loads(self.arquivo_fila.read_text("utf-8")), [])

    def test_ejetar_recusado_durante_a_logagem(self):
        s = self.servico()
        self.erro("Ejetar", s.ejetar, str(self.tmp()))  # não é um disco
        recusas = []

        def ao_mudar(estado):
            if any(t["estado"]["tipo"] == "Rodando" for t in estado["trabalhos"]) and not recusas:
                for alvo in (self.cartao, self.cartao / "DCIM", self.volumes / "SSD_AURORA"):
                    try:
                        s.ejetar(str(alvo))
                        recusas.append(None)
                    except Erro as e:
                        recusas.append(e)

        s.ao_mudar = ao_mudar
        id = s.logar(str(self.cartao), [str(self.destino)])
        # Esperando na fila: já não pode ejetar.
        e = self.erro("Ejetar", s.ejetar, str(self.cartao))
        self.assertIn("ainda há logagem usando este cartão", str(e))
        s.processar_proximo()
        # Rodando: recusado para o cartão (e uma pasta dele) e para o disco de destino.
        self.assertEqual([e.codigo if e else None for e in recusas], ["Ejetar"] * 3)
        self.assertIn("usando este cartão", str(recusas[0]))
        self.assertIn("gravando neste disco", str(recusas[2]))
        self.assertEqual(logagem._ejetados_de_teste, set(), "nada foi ejetado")
        self.assertEqual(self.trabalho(s, id)["estado"]["tipo"], "Pronto")
        # Terminou: agora pode. (Modo de teste: o cartão só some da lista; o `_rodar` proibido não é chamado.)
        self.assertIn("LUMIX", [v["nome"] for v in logagem.listar_volumes()])
        s.ejetar(str(self.cartao))
        self.assertNotIn("LUMIX", [v["nome"] for v in logagem.listar_volumes()])
        self.assertTrue((self.cartao / "DCIM/100MVD_2/PM020001.MP4").exists())

    def test_espaco_insuficiente_para_antes_de_copiar(self):
        self.trocar(logagem, "espaco_livre", lambda p: 10)
        p = logagem.previa(str(self.cartao), [str(self.destino)])
        self.assertEqual(p["destinos"][0]["cabe"], False)
        self.assertEqual(p["destinos"][0]["precisa"], p["bytes"] + logagem.FOLGA)
        s = self.servico()
        id = s.logar(str(self.cartao), [str(self.destino)])
        s.processar_proximo()
        estado = self.trabalho(s, id)["estado"]
        self.assertEqual(estado["tipo"], "Falhou")
        self.assertIn("Não cabe no destino", estado["erro"])
        self.assertIn("Faltam 1.0 GB livres", estado["erro"])
        self.assertFalse(self.destino.exists(), "nada foi criado no destino")
        self.assertIn("ERRO ao logar", self.log_local()[0])

    def test_tirar_da_fila_no_ok(self):
        s = self.servico()
        id = s.logar(str(self.cartao), [str(self.destino)])
        self.assertFalse(s.tirar(id), "na fila: não sai")
        self.assertEqual(len(s.estado()["trabalhos"]), 1)
        s.processar_proximo()
        self.assertTrue(s.tirar(id))
        self.assertEqual(s.estado()["trabalhos"], [])
        self.assertEqual(self.mudancas[-1]["trabalhos"], [])
        self.assertFalse(s.tirar(id))
        self.identico(self.destino)  # tirar da lista não mexe em nada no disco

    def test_cartao_trocado_e_recusado(self):
        (self.cartao / logagem.ARQUIVO_ID_DE_TESTE).write_text("UUID-A")
        s = self.servico()
        id = s.logar(str(self.cartao), [str(self.destino)])
        self.assertEqual(self.trabalho(s, id)["pedido"]["cartao_id"], "UUID-A")
        # Enquanto esperava na fila, outro cartão com o mesmo nome entrou no leitor.
        (self.cartao / logagem.ARQUIVO_ID_DE_TESTE).write_text("UUID-B")
        s.processar_proximo()
        estado = self.trabalho(s, id)["estado"]
        self.assertEqual(estado["tipo"], "Falhou")
        self.assertIn("não é o mesmo de quando este pedido foi feito", estado["erro"])
        self.assertFalse(self.destino.exists())

    def test_cartao_desconectado_falha_sem_criar_nada(self):
        s = self.servico()
        id = s.logar(str(self.cartao), [str(self.destino)])
        os.rename(self.cartao, self.base / "cartao_fora_do_leitor")
        s.processar_proximo()
        estado = self.trabalho(s, id)["estado"]
        self.assertEqual(estado["tipo"], "Falhou")
        self.assertIn("Confira se o cartão ainda está conectado", estado["erro"])
        self.assertFalse(self.destino.exists())

    def test_pedidos_salvos_invalidos_ou_com_lixo(self):
        escreve(self.arquivo_fila.parent, self.arquivo_fila.name, json.dumps([
            {"origem": str(self.cartao), "destinos": [str(self.cartao / "copia")]},  # dentro do cartão: descartado
            {"origem": str(self.cartao), "destinos": []},  # sem destino: descartado
            {"origem": str(self.volumes / "NAO_CONECTADO"), "destinos": [str(self.destino)], "modo": "turbo"},  # fica
            "lixo", 7,
        ]).encode())
        s = self.servico()
        self.assertEqual(s.estado()["salvos"], 1)
        self.assertEqual(s.retomar(), 1)
        self.assertEqual(s.estado()["trabalhos"][0]["pedido"]["modo"], "equilibrado", "modo desconhecido nunca vira rápido")
        self.arquivo_fila.write_text("{ isto nao e json")
        self.assertEqual(self.servico().estado()["salvos"], 0)

    def test_salvar_nao_apaga_pedidos_salvos_que_ainda_nao_foram_lidos(self):
        outro = {"origem": str(self.volumes / "NAO_CONECTADO"), "destinos": [str(self.destino.parent / "CARD 9")]}
        escreve(self.arquivo_fila.parent, self.arquivo_fila.name, json.dumps([outro]).encode())
        s = self.servico()
        s.logar(str(self.cartao), [str(self.destino)])  # primeira coisa que o serviço faz: gravar a fila
        salvo = json.loads(self.arquivo_fila.read_text("utf-8"))
        self.assertEqual([p["origem"] for p in salvo], [outro["origem"], str(self.cartao)])
        self.assertEqual(s.estado()["salvos"], 1)

    def test_modo_invalido_e_origem_vazia_sao_recusados(self):
        s = self.servico()
        self.erro("ModoInvalido", s.logar, str(self.cartao), [str(self.destino)], "turbo")
        self.erro("OrigemInvalida", s.logar, "", [str(self.destino)])
        self.erro("DestinoInvalido", s.logar, str(self.cartao), [])
        self.erro("DestinoInvalido", s.logar, str(self.cartao), [str(self.cartao / "copia")])
        # Destino no mesmo disco do cartão (aqui os discos são as pastas de `LOGAR_VOLUMES`).
        e = self.erro("DestinoInvalido", s.logar, str(self.cartao / "DCIM"), [str(self.volumes / "LUMIX/backup")])
        self.assertEqual(e.dados[1], "O destino fica no mesmo disco do cartão.")
        self.assertEqual(s.estado()["trabalhos"], [])
        self.assertFalse(self.arquivo_fila.exists())
        # Sem modo: equilibrado.
        id = s.logar(str(self.cartao), [str(self.destino)], None)
        self.assertEqual(self.trabalho(s, id)["pedido"]["modo"], "equilibrado")

    def test_rapido_avisa_que_o_destino_nao_foi_relido(self):
        s = self.servico()
        s.logar(str(self.cartao), [str(self.destino)], "rapido")
        s.processar_proximo()
        self.assertEqual(self.avisos[0]["titulo"], "Cartão LUMIX copiado (destino não relido)")
        self.assertIn("| rápido |", self.log_local()[0])
        self.identico(self.destino)

    def test_paranoico_sem_ffmpeg_rele_o_cartao_e_registra_o_que_ficou_de_fora(self):
        self.trocar(logagem, "localizar_ferramentas", lambda: None)
        self.trocar(logagem.time, "monotonic", iter(range(0, 10_000_000)).__next__)
        s = self.servico()
        id = s.logar(str(self.cartao), [str(self.destino)], "paranoico")
        s.processar_proximo()
        estado = self.trabalho(s, id)["estado"]
        self.assertEqual(estado["tipo"], "Pronto", estado)
        r = estado["resultado"]
        self.assertEqual([(p["arquivo"], p["grave"]) for p in r["problemas"]], [("(checagem de mídia)", True)])
        self.assertIn("ffmpeg não foi encontrado", r["problemas"][0]["motivo"])
        fases = {m["trabalhos"][0]["estado"]["andamento"]["fase"] for m in self.mudancas if m["trabalhos"][0]["estado"]["tipo"] == "Rodando"}
        self.assertIn("SegundaLeitura", fases, "o cartão foi lido de novo")
        relatorio = next(p for p in (self.destino / "ascmhl").iterdir() if p.name.startswith("relatorio_")).read_text("utf-8")
        self.assertIn("Modo: paranoico", relatorio)
        self.assertIn("a checagem de mídia (decodificar os vídeos e abrir as fotos) NÃO foi feita", relatorio)
        self.assertIn("[GRAVE] (checagem de mídia):", relatorio)
        self.assertNotIn("vídeos decodificados do início ao fim", relatorio)
        self.assertFalse(self.avisos[0]["ok"])
        self.identico(self.destino)

    def test_paranoico_confere_a_midia_no_primeiro_destino_e_copia_as_miniaturas(self):
        cartao2 = self.volumes / "CAMERA_B"
        escreve(cartao2, "DCIM/100/A.MP4", BOM)
        escreve(cartao2, "DCIM/100/B.MP4", CORTADO)
        escreve(cartao2, "DCIM/100/C.JPG", FOTO_BOA)
        escreve(cartao2, "DCIM/100/M.MP4", MUDO)
        sistema = SistemaFalso()
        self.trocar(logagem, "_rodar", sistema)
        self.trocar(logagem, "localizar_ferramentas", lambda: FERRAMENTAS)
        self.trocar(logagem.time, "monotonic", iter(range(0, 10_000_000)).__next__)
        d1 = self.destino
        d2 = self.projeto_servidor / "02_BRUTOS/Camera/DIA1_06.11/JU/CARD 1"
        s = self.servico()
        id = s.logar(str(cartao2), [str(d1), str(d2)], "paranoico")
        s.processar_proximo()
        estado = self.trabalho(s, id)["estado"]
        self.assertEqual(estado["tipo"], "Pronto", estado)
        r = estado["resultado"]
        # Clipe com problema nunca para a logagem: vira item da lista.
        self.assertEqual(
            [(p["arquivo"], p["grave"]) for p in r["problemas"]],
            [("DCIM/100/B.MP4", True), ("DCIM/100/M.MP4", False)],
        )
        self.assertEqual(len(r["miniaturas"]), 1)
        folha = Path(r["miniaturas"][0])
        self.assertEqual(folha.parent, d1 / "ascmhl")
        self.assertEqual((d2 / "ascmhl" / folha.name).read_bytes(), folha.read_bytes())
        # A mídia foi conferida no primeiro destino, nunca no cartão.
        for c in sistema.chamadas:
            self.assertFalse(any(str(cartao2) in a for a in c), c)
        fases = [m["trabalhos"][0]["estado"]["andamento"] for m in self.mudancas if m["trabalhos"][0]["estado"]["tipo"] == "Rodando"]
        self.assertEqual([a["fase"] for a in fases if a["fase"] in ("SegundaLeitura", "Midia")][-1], "Midia")
        self.assertEqual(fases[-1]["pct"], 100)
        relatorio = next(p for p in (d2 / "ascmhl").iterdir() if p.name.startswith("relatorio_")).read_text("utf-8")
        self.assertIn("vídeos decodificados do início ao fim; fotos abertas", relatorio)
        self.assertIn("Mídia: 2 problema(s):", relatorio)
        self.assertIn("[GRAVE] DCIM/100/B.MP4: erro ao decodificar", relatorio)
        self.assertIn("ok, 1 arquivo(s) com problema de mídia", self.log_local()[0])
        self.assertEqual(self.avisos[0]["corpo"], "1 problema(s) grave(s): abra a aba Pastas para ver")
        for d in (d1, d2):
            for rel in ("DCIM/100/A.MP4", "DCIM/100/B.MP4", "DCIM/100/C.JPG", "DCIM/100/M.MP4"):
                self.assertEqual((d / rel).read_bytes(), (cartao2 / rel).read_bytes())

    def test_segunda_leitura_diferente_falha_com_cartao_instavel(self):
        self.trocar(logagem, "localizar_ferramentas", lambda: None)
        de_verdade = logagem.reler_origem

        def cartao_muda(plano, hashes, progresso=None):
            (self.cartao / "DCIM/100MVD_2/PM020002.MP4").write_bytes(b"SEGUNDO CLIPE")
            return de_verdade(plano, hashes, progresso)

        self.trocar(logagem, "reler_origem", cartao_muda)
        s = self.servico()
        id = s.logar(str(self.cartao), [str(self.destino)], "paranoico")
        s.processar_proximo()
        estado = self.trabalho(s, id)["estado"]
        self.assertEqual(estado["tipo"], "Falhou")
        self.assertIn("NÃO formate este cartão", estado["erro"])

    def test_falha_inesperada_vira_falhou_e_a_fila_segue(self):
        s = self.servico()
        self.trocar(logagem, "planejar", mock.Mock(side_effect=RuntimeError("defeito de mentira")))
        id = s.logar(str(self.cartao), [str(self.destino)])
        s.ao_mudar = mock.Mock(side_effect=RuntimeError("a tela caiu"))  # avisar também não derruba
        s.ao_terminar = mock.Mock(side_effect=RuntimeError("a tela caiu"))
        with mock.patch.object(sys, "stderr"):
            self.assertTrue(s.processar_proximo())
        estado = self.trabalho(s, id)["estado"]
        self.assertEqual(estado["tipo"], "Falhou")
        self.assertIn("Erro interno na logagem (o cartão não foi alterado).", estado["erro"])
        self.assertIn("defeito de mentira", estado["erro"])

    def test_com_a_thread_um_cartao_por_vez_ate_o_fim(self):
        outro = monta_cartao(self.volumes / "LUMIX_B")
        s = Servico(ao_mudar=self.mudancas.append)
        self.addCleanup(s.encerrar, 5)
        a = s.logar(str(self.cartao), [str(self.destino)])
        b = s.logar(str(outro), [str(self.destino.parent / "CARD 2")], "rapido")
        limite = time.monotonic() + 60
        while time.monotonic() < limite:
            tipos = [t["estado"]["tipo"] for t in s.estado()["trabalhos"]]
            if all(x in ("Pronto", "Falhou") for x in tipos):
                break
            time.sleep(0.05)
        self.assertEqual([self.trabalho(s, a)["estado"]["tipo"], self.trabalho(s, b)["estado"]["tipo"]], ["Pronto", "Pronto"])
        self.identico(self.destino)
        # Nunca dois rodando ao mesmo tempo.
        for m in self.mudancas:
            self.assertLessEqual(sum(1 for t in m["trabalhos"] if t["estado"]["tipo"] == "Rodando"), 1)
        s.encerrar(5)
        self.assertFalse(s._thread.is_alive())


class TesteComandos(ComProjeto):
    """As funções que a interface chama (uma por ação de `/orbit/logar/<acao>`)."""

    def setUp(self):
        super().setUp()
        self.trocar(logagem, "_servico", None)

    def test_listar_projetos_no_servidor_e_nos_discos(self):
        pasta(self.volumes, "SSD_AURORA/_arquivo/VELHO/02_BRUTOS")
        pasta(self.cartao, "PROJETO_NO_CARTAO/02_BRUTOS")  # cartão não é lugar de projeto
        pasta(self.clientes, "2001/CLIENTE_X/ANTIGO/02_BRUTOS")  # outro ano
        v = logagem.listar_projetos()
        self.assertEqual(v, [
            {"caminho": str(self.projeto_servidor), "nome": "FILME", "onde": "Servidor › CLIENTE_X › FESTIVAL AURORA", "servidor": True},
            {"caminho": str(self.projeto), "nome": "FILME", "onde": "SSD_AURORA › FESTIVAL AURORA", "servidor": False},
        ])

    def test_sem_servidor_so_os_discos_e_o_log_local(self):
        with mock.patch.dict(os.environ, {"GERADOR_RAIZ": str(self.base / "nao_montado")}):
            pastas.esquecer_raiz()
            self.assertEqual([p["servidor"] for p in logagem.listar_projetos()], [False])
            id = logagem.logar(str(self.cartao), [str(self.destino)])
            logagem.servico()._com_thread = False
        # (a thread do serviço já pode ter pego o cartão: espera terminar)
        limite = time.monotonic() + 60
        while time.monotonic() < limite and logagem.fila()["trabalhos"][0]["estado"]["tipo"] not in ("Pronto", "Falhou"):
            time.sleep(0.05)
        logagem.encerrar(5)
        self.assertEqual(logagem.fila()["trabalhos"][0]["id"], id)
        self.assertEqual(logagem.fila()["trabalhos"][0]["estado"]["tipo"], "Pronto")
        self.assertEqual(len(self.log_local()), 1)

    def test_modo_de_teste_sem_GERADOR_RAIZ_nunca_procura_o_servidor(self):
        with mock.patch.dict(os.environ):
            del os.environ["GERADOR_RAIZ"]
            pastas.esquecer_raiz()
            # `pastas._candidatos` está proibido: se o servidor fosse procurado, o teste cairia.
            self.assertIsNone(logagem._servidor())
            self.assertEqual([p["servidor"] for p in logagem.listar_projetos()], [False])
            logagem.registrar_log("LOGOU: teste")
        self.assertEqual(len(self.log_local()), 1)
        self.assertEqual(self.log_servidor(), [])

    def test_sugerir_espelhar_e_previa_com_as_chaves_da_tela(self):
        hoje = datetime.now().strftime("%d.%m")
        sug = logagem.sugerir(str(self.projeto), "Camera")
        self.assertEqual(sug, {"tem_brutos": True, "dias": [], "dia": f"DIA1_{hoje}", "operadores": [], "card": None, "final_": None})
        pasta(self.projeto, "02_BRUTOS/Camera/DIA1_01.01/OSMO NANO/CARD 1")
        sug = logagem.sugerir(str(self.projeto), "Camera", None, "osmo nano")
        self.assertEqual(sug["dias"], ["DIA1_01.01"])
        self.assertEqual(sug["dia"], f"DIA2_{hoje}" if hoje != "01.01" else "DIA1_01.01")
        self.assertEqual(sug["operadores"], ["OSMO NANO"])
        sug = logagem.sugerir(str(self.projeto), "Camera", " DIA1_01.01 ", "osmo nano")
        self.assertEqual((sug["dia"], sug["card"]), ("DIA1_01.01", "CARD 2"))
        final = str(self.projeto / "02_BRUTOS/Camera/DIA1_01.01/OSMO NANO/CARD 2")
        self.assertEqual(sug["final_"], final)
        self.assertEqual(logagem.sugerir(str(self.projeto), "Fotos", "DIA1_01.01", "Nico")["final_"], str(self.projeto / "02_BRUTOS/Fotos/DIA1_01.01/NICO/CARD 1"))
        self.assertFalse(logagem.sugerir(str(self.volumes / "SSD_AURORA"), "Camera")["tem_brutos"])
        self.erro("LocalInvalido", logagem.sugerir, str(self.projeto), "Video")
        self.erro("LocalInvalido", logagem.sugerir, str(self.projeto), "Camera", "../fora", "JU")

        pasta(self.volumes, "SSD2")
        d2 = logagem.espelhar(final, str(self.volumes / "SSD2"), False)
        self.assertEqual(d2, str(self.volumes / "SSD2/FESTIVAL AURORA/FILME/02_BRUTOS/Camera/DIA1_01.01/OSMO NANO/CARD 2"))
        d3 = logagem.espelhar(final, str(self.projeto_servidor), True)
        self.assertEqual(d3, str(self.projeto_servidor / "02_BRUTOS/Camera/DIA1_01.01/OSMO NANO/CARD 2"))
        self.assertIsNone(logagem.espelhar(str(self.base / "fora/dos/discos"), str(self.volumes / "SSD2"), False))
        self.assertIsNone(logagem.espelhar(str(self.volumes / "SSD_AURORA/sem/brutos"), str(self.projeto_servidor), True))

        escreve(Path(d3), "DCIM/100MVD_2/PM020002.MP4", b"segundo clipe")
        p = logagem.previa(str(self.cartao), [final, d2, d3])
        self.assertEqual(set(p), {"arquivos", "bytes", "destinos"})
        self.assertEqual((p["arquivos"], p["bytes"]), (4, len(GRANDE) + 13 + 3))
        self.assertEqual([set(d) for d in p["destinos"]], [{"caminho", "livre", "precisa", "cabe", "ja_tem_arquivos"}] * 3)
        self.assertEqual([d["caminho"] for d in p["destinos"]], [final, d2, d3])
        self.assertEqual([d["ja_tem_arquivos"] for d in p["destinos"]], [False, False, True])
        self.assertTrue(all(d["cabe"] and d["livre"] > 0 for d in p["destinos"]))
        # Tudo no mesmo disco de verdade (a pasta temporária): cada destino soma os anteriores.
        b = p["bytes"]
        self.assertEqual([d["precisa"] for d in p["destinos"]], [b + logagem.FOLGA, 2 * b + logagem.FOLGA, 3 * b - 13 + logagem.FOLGA])
        self.assertFalse(Path(final).exists(), "a prévia não cria nada")
        self.erro("DestinoInvalido", logagem.previa, str(self.cartao), [str(self.cartao / "x")])
        self.erro("OrigemInvalida", logagem.previa, str(self.volumes / "NAO_CONECTADO"), [final])

    def test_fila_retomar_descartar_tirar_e_ejetar_pelo_modulo(self):
        avisos = []
        logagem.iniciar(avisos.append)
        logagem.servico()._com_thread = False
        self.assertEqual(logagem.fila(), {"trabalhos": [], "salvos": 0, "pct": None})
        id = logagem.logar(str(self.cartao), [str(self.destino)], "equilibrado", "JU")
        self.assertEqual(id, 1)
        self.erro("Ejetar", logagem.ejetar, str(self.cartao))
        self.assertFalse(logagem.tirar(id))
        logagem.servico().processar_proximo()
        self.assertEqual(logagem.fila()["trabalhos"][0]["estado"]["tipo"], "Pronto")
        self.assertEqual(avisos[-1], logagem.fila())
        self.assertTrue(logagem.tirar(id))
        self.assertEqual(logagem.retomar(), 0)
        logagem.descartar()
        logagem.ejetar(str(self.cartao))
        self.assertNotIn("LUMIX", [v["nome"] for v in logagem.listar_volumes()])
        logagem.encerrar(0)

    def test_ferramentas_do_paranoico(self):
        self.trocar(logagem, "localizar_ferramentas", lambda: None)
        self.assertEqual(logagem.ferramentas(), {"ffmpeg": False, "ffprobe": False, "sips": False})
        self.trocar(logagem, "_servico", None)
        self.trocar(logagem, "localizar_ferramentas", lambda: Ferramentas(ffmpeg="ffmpeg-falso"))
        self.assertEqual(logagem.ferramentas(), {"ffmpeg": True, "ffprobe": False, "sips": False})

    def test_arquivos_do_orbit_ficam_ao_lado_do_json_da_fila(self):
        self.assertEqual(logagem.arquivo_da_fila(), self.arquivo_fila)
        self.assertEqual(logagem.arquivo_log_local(), self.arquivo_fila.with_name("logagem.log"))


if __name__ == "__main__":
    unittest.main()
