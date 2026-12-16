"""Logar cartão: cópia verificada de um cartão de câmera para o projeto (servidor e/ou SSD).

Porte fiel, em Python, da "logagem de cartão" do app "Gerador de Pastas" (ramo `logar-cartao`):
`core/logagem.rs` (motor), `core/cartoes.rs`, `core/destino_cartao.rs`, `core/relatorio.rs`,
`core/midia.rs`, e a fila com os comandos (`fila.rs`, `logagem_cmd.rs`). É material de gravação
insubstituível, então as regras do motor não mudam:

- O cartão só é lido. Nada é apagado, renomeado nem escrito nele; nunca se formata nada.
- Cada arquivo é copiado para `<nome>.parcial` enquanto o hash da origem é calculado, relido do
  destino com o cache do sistema desligado e só então renomeado para o nome final. Um nome final
  no destino significa "verificado".
- Arquivo já existente e igual conta como logado (é a retomada). Igual no nome e diferente no
  conteúdo para tudo: nada é sobrescrito. Só `.parcial` que sobrou de uma queda é apagado.
- Ao terminar, um relatório ASC MHL 2.0 e um `relatorio_<quando>.txt` ficam em `ascmhl/`, na
  raiz do cartão em cada destino. Hash: xxHash3-64 (`xxh3` no vocabulário do ASC MHL).

No padrão de `pastas.py` (de onde vêm `Erro`, as regras de nome e o `_log.txt`), em camadas:

* núcleo: `planejar`, `logar_com`, `checar_destinos`, `checar_espaco`, `reler_origem`...;
  cartões (`info_de_plist`, `parece_cartao`); destino (`sugerir_dia`, `caminho_final`,
  `espelhar_em_disco`...); relatório (`texto_do_relatorio`, `linha_log`); mídia (`checar_midia`).
  É o que `tests/test_logagem.py` exercita, sempre em pasta temporária.
* fila: `Fila` (só estado e contas) e `Servico` (a thread que roda um cartão por vez, o JSON
  dos pedidos pendentes e o aviso de andamento).
* comandos: uma função por ação da tela (`listar_volumes`, `listar_projetos`, `sugerir`,
  `espelhar`, `previa`, `logar`, `fila`, `retomar`, `descartar`, `tirar`, `ejetar`,
  `ferramentas`). Devolvem dicts/listas prontos para JSON.

Toda chamada ao sistema passa por uma função pequena que os testes trocam: `_rodar`
(`diskutil`, `sips`, `ffprobe`, `ffmpeg`) e `_manter_acordado` (`caffeinate`).

Variáveis de ambiente (testes e modo de teste do app):

* `GERADOR_RAIZ` (de `pastas.py`): a pasta que faz o papel de `CLIENTES`.
* `LOGAR_VOLUMES`: a pasta que faz o papel de `/Volumes`. Com ela, cada subpasta vale como um
  disco externo, o `diskutil` nunca é chamado e "ejetar" só tira o disco da lista, na memória.
* `ORBIT_LOGAR_FILE`: o JSON dos pedidos pendentes (o log local fica ao lado dele).
"""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePath
from typing import Callable

import xxhash

from . import pastas
from .pastas import achar_parecido, chave, filhos

__all__ = [
    "Erro",
    "iniciar",
    "encerrar",
    "listar_volumes",
    "listar_projetos",
    "sugerir",
    "espelhar",
    "previa",
    "logar",
    "fila",
    "retomar",
    "descartar",
    "tirar",
    "ejetar",
    "ferramentas",
]


# ======================================================================================
# erro.rs — os erros da logagem, com as mesmas mensagens do Gerador
# ======================================================================================

_MENSAGENS: dict[str, Callable[..., str]] = {
    # A origem não é uma pasta legível.
    "OrigemInvalida": lambda p: (
        f"Não consegui ler a pasta de origem:\n\n{p}\n\nConfira se o cartão ainda está conectado."
    ),
    # O destino já tem um arquivo com esse nome e conteúdo diferente.
    "Conflito": lambda p: (
        f"Já existe um arquivo com esse nome no destino, mas com conteúdo DIFERENTE:\n\n{p}\n\n"
        "A logagem parou e nada foi sobrescrito. Confira os dois arquivos antes de continuar."
    ),
    # O que foi gravado não bate com a origem, mesmo depois de tentar de novo.
    "HashDiferente": lambda p: (
        "ATENÇÃO: o arquivo gravado no destino não bate com a origem, mesmo depois de copiar "
        f"de novo:\n\n{p}\n\nA logagem parou. Verifique o cartão e a conexão com o servidor; "
        "o material NÃO está seguro no destino."
    ),
    # Falha de leitura ou escrita (caminho, motivo).
    "Copia": lambda p, m: (
        f"Falha ao copiar:\n\n{p}\n\n{m}\n\nA logagem parou. O que já foi verificado fica; "
        "rode de novo para retomar."
    ),
    # O destino não tem espaço (destino, bytes que faltam).
    "SemEspaco": lambda p, falta: (
        f"Não cabe no destino:\n\n{p}\n\nFaltam {falta / 1e9:.1f} GB livres "
        "(já contando 1 GB de folga). Nada foi copiado."
    ),
    # Paranoico: a segunda leitura do cartão deu hash diferente da primeira.
    "CartaoInstavel": lambda p: (
        f"ATENÇÃO: o cartão devolveu dados DIFERENTES ao ser lido duas vezes:\n\n{p}\n\n"
        "O cartão pode estar com defeito. NÃO formate este cartão. A cópia foi conferida contra "
        "a primeira leitura; confira esse arquivo antes de confiar nele."
    ),
    # Destino que não pode ser usado (destino, motivo).
    "DestinoInvalido": lambda p, m: (
        f"Destino inválido:\n\n{p}\n\n{m}\n\nNada foi copiado e o cartão não foi alterado."
    ),
    # Falha ao ejetar um disco (caminho, motivo).
    "Ejetar": lambda p, m: (
        f"Não consegui ejetar {p}:\n\n{m}\n\nFeche o Finder e outros apps que estejam usando "
        "o cartão e tente de novo."
    ),
    # Pedido que esperou na fila ou foi retomado: o cartão no leitor tem que ser o mesmo.
    # (No Rust é um texto solto em `logagem_cmd.rs`.)
    "CartaoTrocado": lambda p: (
        f"O cartão em {p} não é o mesmo de quando este pedido foi feito (outro cartão com o "
        "mesmo nome?).\n\nNada foi copiado e o cartão não foi alterado. Faça um pedido novo "
        "para este cartão."
    ),
    # Só deste porte: modo que a tela mandou e não existe.
    "ModoInvalido": lambda m: f'Modo de logagem desconhecido: "{m}". Nada foi copiado.',
}


class Erro(pastas.Erro):
    """Erro da logagem. `str(erro)` é a mensagem para o usuário (a mesma do `Display` do Rust).

    É uma subclasse do `pastas.Erro`: quem integra pode tratar os dois com um `except` só.
    Os códigos de `pastas.py` (`LocalInvalido`, `RaizNaoEncontrada`...) também valem aqui.
    """

    def __init__(self, codigo: str, *dados):
        if codigo in _MENSAGENS:
            self.codigo = codigo
            self.dados = dados
            Exception.__init__(self, _MENSAGENS[codigo](*dados))
        else:
            super().__init__(codigo, *dados)


def _motivo_os(e: OSError) -> str:
    """Texto curto de uma falha do sistema (o `e.to_string()` do Rust)."""
    if e.strerror:
        return f"{e.strerror} (erro {e.errno})" if e.errno is not None else e.strerror
    return str(e) or type(e).__name__


# ======================================================================================
# chamadas ao sistema — as únicas portas para fora; os testes trocam estas funções
# ======================================================================================

DISKUTIL = "/usr/sbin/diskutil"
CAFFEINATE = "/usr/bin/caffeinate"
SIPS = "/usr/bin/sips"


def _raiz_volumes() -> str:
    """Onde os discos aparecem montados: `/Volumes`, ou a pasta de `LOGAR_VOLUMES`."""
    return os.environ.get("LOGAR_VOLUMES") or "/Volumes"


def _modo_de_teste() -> bool:
    """`LOGAR_VOLUMES` definido: discos de mentira, sem `diskutil` e sem servidor de verdade."""
    return bool(os.environ.get("LOGAR_VOLUMES"))


def _rodar(args: list[str], limite: float) -> tuple[int | None, bytes, bytes]:
    """Roda um programa do sistema (`diskutil`, `sips`, `ffprobe`, `ffmpeg`) e devolve
    (código de saída, stdout, stderr). Passou de `limite` segundos: mata o processo e levanta
    `TimeoutError`. O código é `None` quando não há (ex.: morto por sinal).
    (No Rust é `midia::saida_limitada`.) Os testes trocam esta função."""
    if _modo_de_teste() and args and args[0] == DISKUTIL:
        raise RuntimeError("modo de teste (LOGAR_VOLUMES): o diskutil não é chamado")
    p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        out, err = p.communicate(timeout=limite)
    except subprocess.TimeoutExpired:
        p.kill()
        try:
            p.communicate(timeout=10)
        except Exception:
            pass
        raise TimeoutError(f"passou do tempo limite de {max(1, int(limite))} s e foi interrompido") from None
    return (p.returncode if p.returncode is not None and p.returncode >= 0 else None), out, err


def _manter_acordado():
    """Mantém o Mac acordado enquanto a logagem roda (o `caffeinate` do macOS): uma logagem
    longa não pode parar porque o computador dormiu por inatividade. Fechar a tampa ainda faz
    dormir. Devolve o processo (para `_soltar_acordado`) ou None. Os testes trocam esta função."""
    if sys.platform != "darwin" or _modo_de_teste():
        return None
    try:
        # `-i` não dorme por inatividade, `-m` mantém os discos, `-s` não dorme na tomada.
        # `-w <pid>`: se o Orbit morrer sem avisar, o caffeinate sai junto em vez de ficar para sempre.
        return subprocess.Popen(
            [CAFFEINATE, "-i", "-m", "-s", "-w", str(os.getpid())],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None


def _soltar_acordado(processo) -> None:
    if processo is None:
        return
    try:
        processo.kill()
        processo.wait(timeout=5)
    except Exception:
        pass


def _hostname() -> str:
    """Nome curto da máquina para o MHL (o mesmo do `_log.txt`)."""
    return pastas._maquina()


# ======================================================================================
# logagem.rs — o motor: planejar, copiar, verificar, MHL
# ======================================================================================

#: Tamanho do bloco de leitura/escrita.
BLOCO = 4 * 1024 * 1024
#: Sufixo dos arquivos ainda não verificados no destino.
PARCIAL = ".parcial"
#: Pasta dos relatórios na raiz do cartão no destino.
PASTA_MHL = "ascmhl"

#: Fases do progresso (os nomes são os do `enum Fase` do Rust; a tela os conhece).
COPIANDO = "Copiando"
VERIFICANDO = "Verificando"
#: Modo paranoico: o cartão lido de novo, inteiro.
SEGUNDA_LEITURA = "SegundaLeitura"


@dataclass
class Item:
    """Um arquivo da origem."""

    #: Caminho relativo à raiz do cartão, com `/`.
    rel: str
    tamanho: int
    #: Data de modificação na origem, RFC 3339 (vai para o MHL).
    modificado: str


@dataclass
class Plano:
    """Resultado de `planejar`: o que vai ser copiado."""

    origem: Path
    #: Nome do cartão (última parte da origem), usado no nome do MHL.
    nome: str
    itens: list[Item]
    bytes: int


@dataclass
class Progresso:
    """Avanço da logagem. `bytes_feitos` conta bytes lidos da origem (copiando) ou relidos do
    destino (verificando); cada fase vai de 0 ao total uma vez por destino."""

    fase: str
    bytes_feitos: int
    bytes_total: int
    arquivos_feitos: int
    arquivos_total: int
    atual: str


@dataclass
class Relatorio:
    arquivos: int
    bytes: int
    #: Copiados e verificados nesta rodada.
    copiados: int
    #: Já existiam no destino com o hash certo (contados uma vez, pelo primeiro destino).
    ja_logados: int
    #: Segundos.
    duracao: float
    destinos: list[Path]
    #: Um `.mhl` por destino.
    mhl: list[Path]
    #: Hash de cada arquivo da origem na primeira leitura, na ordem de `plano.itens`.
    hashes_origem: list[str]


def _nada(*_a) -> None:
    pass


# ---------- hash ----------


def xxh3_hex(dados: bytes) -> str:
    return xxhash.xxh3_64(dados).hexdigest()


def _sem_cache(fd: int) -> None:
    """Desliga o cache do sistema para este arquivo (macOS). Falhar aqui só deixa a leitura
    usar o cache; não é motivo para parar. Em outros sistemas segue sem isso."""
    if sys.platform != "darwin":
        return
    try:
        import fcntl

        fcntl.fcntl(fd, getattr(fcntl, "F_NOCACHE", 48), 1)
    except (OSError, ImportError):
        pass


def _para_o_disco(fd: int) -> None:
    """`File::sync_all` do Rust: no macOS é o `F_FULLFSYNC` (manda o disco gravar de verdade);
    onde ele não existe ou o volume não aceita (rede), vale o `fsync` comum."""
    if sys.platform == "darwin":
        try:
            import fcntl

            fcntl.fcntl(fd, getattr(fcntl, "F_FULLFSYNC", 51))
            return
        except (OSError, ImportError):
            pass
    os.fsync(fd)


def hash_arquivo(p, lidos: Callable[[int], None] = _nada) -> str:
    """Hash de um arquivo lido em blocos, avisando os bytes lidos. Lê sem cache do sistema
    (no Mac), para a verificação medir o que está no disco e não o que ficou na memória.
    Levanta `OSError` se não der para ler."""
    h = xxhash.xxh3_64()
    buf = bytearray(BLOCO)
    vista = memoryview(buf)
    with open(p, "rb", buffering=0) as f:
        _sem_cache(f.fileno())
        while True:
            n = f.readinto(buf)
            if not n:
                break
            h.update(vista[:n])
            lidos(n)
    return h.hexdigest()


# ---------- planejar ----------


def ignorado(nome: str) -> bool:
    """Lixo de sistema que nunca é copiado: tudo que começa com `.` (`.DS_Store`, `._x`,
    `.Spotlight-V100`, `.Trashes`, `.fseventsd`, `.TemporaryItems`...)."""
    return nome.startswith(".")


def _rfc3339(segundos: float) -> str:
    try:
        return datetime.fromtimestamp(int(segundos)).astimezone().isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return datetime.fromtimestamp(0).astimezone().isoformat(timespec="seconds")


def _percorrer(base: str, dir: str, prefixo: str, out: list[Item]) -> None:
    with os.scandir(dir) as varredura:
        for e in varredura:
            nome = e.name
            if ignorado(nome):
                continue
            # Como o `metadata()` de uma entrada no Rust: não segue links. Link e arquivo
            # especial não são pasta nem arquivo, e ficam de fora.
            meta = e.stat(follow_symlinks=False)
            rel = f"{prefixo}/{nome}" if prefixo else nome
            if e.is_dir(follow_symlinks=False):
                _percorrer(base, e.path, rel, out)
            elif e.is_file(follow_symlinks=False):
                out.append(Item(rel=rel, tamanho=meta.st_size, modificado=_rfc3339(meta.st_mtime)))


def planejar(origem) -> Plano:
    # Caminho vazio não é "a pasta atual" (como seria no Python): é origem inválida, como no Rust.
    if not os.fspath(origem):
        raise Erro("OrigemInvalida", "")
    origem = Path(origem)
    if not os.path.isdir(origem):
        raise Erro("OrigemInvalida", str(origem))
    itens: list[Item] = []
    try:
        _percorrer(str(origem), str(origem), "", itens)
    except (OSError, ValueError):
        raise Erro("OrigemInvalida", str(origem)) from None
    itens.sort(key=lambda i: i.rel)
    return Plano(origem=origem, nome=origem.name, itens=itens, bytes=sum(i.tamanho for i in itens))


# ---------- modos ----------


@dataclass(frozen=True)
class Opcoes:
    #: Paranoico: depois de tudo, o cartão é lido de novo e comparado com a primeira leitura.
    segunda_leitura: bool = False
    #: Reler do destino o que acabou de ser copiado. Só o modo rápido desliga. Arquivo que já
    #: existia no destino é relido em qualquer modo. O padrão (equilibrado) nunca é o rápido.
    reler_destino: bool = True

    def rotulo(self) -> str:
        """Como o modo fica escrito no MHL."""
        if not self.reler_destino:
            return "rápido (destino não relido)"
        if self.segunda_leitura:
            # O MHL é gravado no fim da cópia, antes da segunda leitura e da checagem de mídia.
            return "paranoico (cópia conferida; segunda leitura do cartão e checagem de mídia: ver o relatório)"
        return "equilibrado"


#: O modo escolhido na tela (como vai no JSON).
#: `rapido`: sem reler o destino; cerca de 2x mais rápido, não pega erro de gravação.
#: `paranoico`: equilibrado + segunda leitura do cartão + checagem de mídia.
RAPIDO, EQUILIBRADO, PARANOICO = "rapido", "equilibrado", "paranoico"
MODOS = (RAPIDO, EQUILIBRADO, PARANOICO)
MODO_PADRAO = EQUILIBRADO


def opcoes_do_modo(modo: str) -> Opcoes:
    return Opcoes(segunda_leitura=modo == PARANOICO, reler_destino=modo != RAPIDO)


def rotulo_do_modo(modo: str) -> str:
    """Como aparece no relatório e na linha `LOGOU`."""
    return {RAPIDO: "rápido", EQUILIBRADO: "equilibrado", PARANOICO: "paranoico"}[modo]


def modo_salvo(m) -> str:
    """Pedido salvo sem o campo (ou com um valor que não existe mais) volta como equilibrado."""
    return m if m in MODOS else MODO_PADRAO


# ---------- destinos que não podem ser usados ----------


def _comeca_com(p, base) -> bool:
    """`Path::starts_with` do Rust: por pedaços do caminho (`CARD 10` não fica dentro de `CARD 1`)."""
    pp, bb = PurePath(p).parts, PurePath(base).parts
    return pp[: len(bb)] == bb


def _raizes_de_volumes() -> list[tuple[str, ...]]:
    raiz = _raiz_volumes()
    v = [PurePath(raiz).parts]
    if _modo_de_teste():
        # Pasta temporária no Mac: `/var/...` é um link para `/private/var/...`.
        real = PurePath(os.path.realpath(raiz)).parts
        if real not in v:
            v.append(real)
    return v


def volume_de(p) -> Path | None:
    """`/Volumes/<nome>/...` → `/Volumes/<nome>`."""
    partes = PurePath(p).parts
    for r in _raizes_de_volumes():
        if len(partes) > len(r) and partes[: len(r)] == r and partes[len(r)] not in ("..", "."):
            return Path(*r, partes[len(r)])
    return None


def _resolvido(p) -> Path:
    """Caminho resolvido (links simbólicos seguidos) mesmo que o fim ainda não exista: resolve o
    ancestral mais próximo que existe e recoloca o resto."""
    faltam: list[str] = []
    atual = PurePath(p)
    while True:
        c = pastas._canonico(atual)
        if c is not None:
            base = Path(c)
            break
        nome, pai = atual.name, atual.parent
        # Não deu para resolver nada (caminho relativo sem ancestral existente, fim em `..` etc.).
        if nome in ("", "..") or pai == atual:
            base = Path(atual)
            break
        faltam.append(nome)
        atual = pai
    for n in reversed(faltam):
        base = base / n
    return base


def motivo_de_recusa(origem, destino) -> str | None:
    """Por que `destino` não pode receber a cópia de `origem` (os dois já resolvidos), ou None.
    Além de dentro/fora da pasta de origem, vale o disco inteiro: se a origem está em
    `/Volumes/X`, nada em `/Volumes/X` é destino, mesmo que a origem seja só uma subpasta."""
    o, d = PurePath(origem), PurePath(destino)
    if d.parts == o.parts:
        return "O destino é o próprio cartão."
    if _comeca_com(d, o):
        return "O destino fica dentro do cartão."
    if _comeca_com(o, d):
        return "O destino contém o cartão."
    v = volume_de(o)
    if v is not None and _comeca_com(d, v):
        return "O destino fica no mesmo disco do cartão."
    return None


def checar_destinos(origem, destinos) -> None:
    """Recusa destinos que poderiam alterar o cartão ou se misturar: nenhum destino, destino igual
    à origem, dentro dela ou que a contém, e destinos repetidos. Compara caminhos resolvidos."""
    destinos = list(destinos)
    if not destinos:
        raise Erro("DestinoInvalido", str(origem), "nenhum destino informado")
    c = pastas._canonico(origem) if os.fspath(origem) else None
    if c is None:
        raise Erro("OrigemInvalida", str(origem))
    o = PurePath(c)
    vistos: list[tuple[str, ...]] = []
    for d in destinos:
        # Relativo depende da pasta em que o programa foi aberto (que pode ser o cartão).
        if not str(d) or not PurePath(d).is_absolute():
            raise Erro("DestinoInvalido", str(d), "Informe o caminho completo do destino.")
        r = _resolvido(d)
        if ".." in r.parts:
            raise Erro("DestinoInvalido", str(d), "Não consegui resolver este caminho.")
        m = motivo_de_recusa(o, r)
        if m is not None:
            raise Erro("DestinoInvalido", str(d), m)
        if r.parts in vistos:
            raise Erro("DestinoInvalido", str(d), "O mesmo destino foi informado mais de uma vez.")
        vistos.append(r.parts)


# ---------- espaço livre ----------

#: Folga exigida além do que falta copiar.
FOLGA = 1_000_000_000


def _existente_mais_proximo(p) -> Path | None:
    alvo = Path(p)
    while not alvo.exists():
        if alvo.parent == alvo:
            return None
        alvo = alvo.parent
    return alvo


def espaco_livre(p) -> int | None:
    """Espaço livre (para usuário comum) no volume de `p`, ou da pasta existente mais próxima."""
    alvo = _existente_mais_proximo(p)
    if alvo is None:
        return None
    try:
        return shutil.disk_usage(alvo).free
    except OSError:
        return None


def disco_de(p):
    """Em que disco `p` vai ficar (o número do dispositivo da pasta existente mais próxima).
    None quando não dá para saber. Serve para somar dois destinos que dividem o mesmo espaço."""
    alvo = _existente_mais_proximo(p)
    if alvo is None:
        return None
    try:
        return os.stat(alvo).st_dev
    except OSError:
        return None


def falta_copiar(plano: Plano, destino) -> int:
    """Bytes que ainda faltam copiar para `destino` (arquivos finais que já existem não contam)."""
    d = Path(destino)
    return sum(i.tamanho for i in plano.itens if not (d / i.rel).exists())


def necessidades(plano: Plano, destinos, disco=None) -> list[int]:
    """Quanto cada destino precisa ter livre: o que falta copiar para ele, mais o que os
    destinos anteriores no MESMO disco já vão ocupar, mais a `FOLGA`. Zero se não falta nada.
    (O Rust conferia cada destino sozinho: dois destinos no mesmo disco passavam sem caber.)"""
    disco = disco or disco_de
    somas: dict = {}
    out: list[int] = []
    for n, d in enumerate(destinos):
        falta = falta_copiar(plano, d)
        if falta == 0:
            out.append(0)
            continue
        k = disco(d)
        if k is None:
            k = ("?", n)  # disco desconhecido: conta sozinho
        somas[k] = somas.get(k, 0) + falta
        out.append(somas[k] + FOLGA)
    return out


def checar_espaco(plano: Plano, destinos, livre=None, disco=None) -> None:
    """Recusa antes de começar se algum destino não tem espaço para o que falta + `FOLGA`.
    `livre` devolve None quando não dá para saber; aí o destino não é bloqueado."""
    livre = livre or espaco_livre
    destinos = list(destinos)
    for d, precisa in zip(destinos, necessidades(plano, destinos, disco)):
        if precisa == 0:
            continue
        l = livre(d)
        if l is not None and l < precisa:
            raise Erro("SemEspaco", str(d), precisa - l)


# ---------- copiar ----------


def _tamanho_confere(arquivo, lido: int, esperado: int) -> None:
    if lido != esperado:
        raise Erro(
            "Copia", str(arquivo),
            f"tamanho lido ({lido} bytes) diferente do esperado ({esperado} bytes)",
        )


def _parcial(final: Path) -> Path:
    return final.with_name(final.name + PARCIAL)


def _apagar_parcial(p: Path) -> None:
    """Apaga um `.parcial` (e só um `.parcial`): a única coisa que a logagem apaga, e só no destino."""
    if not p.name.endswith(PARCIAL):
        return
    try:
        os.remove(p)
    except OSError:
        pass


_renamex = None  # None = ainda não tentou carregar; False = não tem


def _renomear_exclusivo_do_mac(de: str, para: str) -> bool:
    """`renamex_np(..., RENAME_EXCL)` do macOS: renomeia só se o nome final não existe, numa
    operação só. Devolve False quando o sistema ou o volume não oferecem isso."""
    global _renamex
    if _renamex is None:
        try:
            import ctypes

            libc = ctypes.CDLL(None, use_errno=True)
            f = libc.renamex_np
            f.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
            f.restype = ctypes.c_int
            _renamex = (ctypes, f)
        except Exception:
            _renamex = False
    if not _renamex:
        return False
    import errno

    ctypes, f = _renamex
    if f(os.fsencode(de), os.fsencode(para), 0x00000004) == 0:  # RENAME_EXCL
        return True
    if ctypes.get_errno() == errno.EEXIST:
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), para)
    return False  # volume que não aceita (rede, exFAT...): segue pelo caminho comum


def _dar_nome_final(parcial: Path, final: Path) -> None:
    """O `.parcial` verificado ganha o nome final, sem nunca passar por cima de um arquivo que
    já exista. Levanta `FileExistsError` se o nome final apareceu no meio do caminho."""
    if os.path.lexists(final):
        raise FileExistsError(str(final))
    if sys.platform == "darwin" and _renomear_exclusivo_do_mac(str(parcial), str(final)):
        return
    os.rename(parcial, final)


def _copiar_para(origem: Path, destinos: list[Path], lidos: Callable[[int], None]) -> str:
    """Lê a origem uma vez e grava em todos os `destinos` (já com sufixo `.parcial`), devolvendo
    o hash da origem. Cria as pastas que faltarem. Os `.parcial` são criados do zero (se já
    existir um, falha em vez de escrever por cima). Vai para o disco no fim de cada um."""
    try:
        f = open(origem, "rb", buffering=0)
    except OSError as e:
        raise Erro("Copia", str(origem), _motivo_os(e)) from None
    saidas: list[int] = []
    try:
        for d in destinos:
            try:
                os.makedirs(d.parent, exist_ok=True)
                fd = os.open(d, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o666)
            except OSError as e:
                raise Erro("Copia", str(d), _motivo_os(e)) from None
            # Gravar sem cache: senão a releitura do destino pode vir da memória, não do disco.
            _sem_cache(fd)
            saidas.append(fd)
        h = xxhash.xxh3_64()
        buf = bytearray(BLOCO)
        vista = memoryview(buf)
        while True:
            try:
                n = f.readinto(buf)
            except OSError as e:
                raise Erro("Copia", str(origem), _motivo_os(e)) from None
            if not n:
                break
            h.update(vista[:n])
            for fd, d in zip(saidas, destinos):
                try:
                    resto = vista[:n]
                    while resto:
                        resto = resto[os.write(fd, resto):]
                except OSError as e:
                    raise Erro("Copia", str(d), _motivo_os(e)) from None
            lidos(n)
        for fd, d in zip(saidas, destinos):
            try:
                _para_o_disco(fd)
            except OSError as e:
                raise Erro("Copia", str(d), _motivo_os(e)) from None
        return h.hexdigest()
    finally:
        f.close()
        for fd in saidas:
            try:
                os.close(fd)
            except OSError:
                pass


class _Conta:
    """Soma os bytes lidos de um arquivo e avisa o progresso da fase."""

    def __init__(self, avisa, fase: str, base: int, atual: str):
        self.avisa, self.fase, self.lidos, self.atual = avisa, fase, base, atual

    def __call__(self, b: int) -> None:
        self.lidos += b
        self.avisa(self.fase, self.lidos, self.atual)


def _copiar_e_verificar(plano: Plano, destinos, opcoes: Opcoes, progresso) -> Relatorio:
    inicio = time.monotonic()
    destinos = [Path(d) for d in destinos]
    # Aqui e não só em `logar_com`: todo caminho até a cópia passa por esta função.
    checar_destinos(plano.origem, destinos)
    total = len(plano.itens)
    # Hash final de cada item em cada destino e se já estava lá (para o MHL).
    hashes: list[list[tuple[str, bool]]] = [[] for _ in destinos]
    copiados = 0
    ja_logados = 0

    bytes_copiados = 0
    bytes_verificados = 0
    hashes_origem: list[str] = []

    for n, item in enumerate(plano.itens):
        origem = plano.origem / item.rel
        finais = [d / item.rel for d in destinos]

        # Quem já tem o arquivo final: verificar depois contra o hash da origem.
        # (`lexists`: um link quebrado com esse nome também conta como "já tem", e para tudo.)
        existentes = [i for i in range(len(destinos)) if os.path.lexists(finais[i])]
        faltam = [i for i in range(len(destinos)) if not os.path.lexists(finais[i])]

        # Sobras de uma queda anterior são refeitas.
        for i in faltam:
            _apagar_parcial(_parcial(finais[i]))

        def avisa(fase: str, feitos: int, atual: str, n=n) -> None:
            progresso(Progresso(fase, feitos, plano.bytes, n, total, atual))

        # 1. Ler a origem uma vez: copia para quem falta e calcula o hash.
        if not faltam:
            conta = _Conta(avisa, COPIANDO, bytes_copiados, item.rel)
            try:
                hash_origem = hash_arquivo(origem, conta)
            except OSError as e:
                raise Erro("Copia", str(origem), _motivo_os(e)) from None
            _tamanho_confere(origem, conta.lidos - bytes_copiados, item.tamanho)
        else:
            parciais = [_parcial(finais[i]) for i in faltam]
            conta = _Conta(avisa, COPIANDO, bytes_copiados, item.rel)
            h = _copiar_para(origem, parciais, conta)
            # Fim de arquivo antes (ou depois) do planejado, sem erro de leitura: não é cópia boa.
            try:
                _tamanho_confere(origem, conta.lidos - bytes_copiados, item.tamanho)
            except Erro:
                for p in parciais:
                    _apagar_parcial(p)
                raise
            # 2. Reler cada destino; se não bater, copiar de novo uma vez.
            for k, i in enumerate(faltam):
                tentativa = 0
                # Modo rápido: vale o hash da leitura do cartão; o destino (já no disco) não é relido.
                while opcoes.reler_destino:
                    try:
                        hd = hash_arquivo(parciais[k], _Conta(avisa, VERIFICANDO, bytes_verificados, item.rel))
                    except OSError as e:
                        raise Erro("Copia", str(finais[i]), _motivo_os(e)) from None
                    if hd == h:
                        break
                    tentativa += 1
                    _apagar_parcial(parciais[k])
                    if tentativa > 1:
                        raise Erro("HashDiferente", str(finais[i]))
                    h2 = _copiar_para(origem, [parciais[k]], _nada)
                    if h2 != h:
                        # A própria origem mudou entre as leituras: cartão com problema.
                        _apagar_parcial(parciais[k])
                        raise Erro("HashDiferente", str(origem))
                # 3. Só agora o nome final aparece. O que foi gravado tem que ter o tamanho planejado,
                # e ninguém pode ter criado o arquivo final no meio do caminho (nada é sobrescrito).
                try:
                    gravado = os.stat(parciais[k]).st_size
                except OSError as e:
                    raise Erro("Copia", str(finais[i]), _motivo_os(e)) from None
                try:
                    _tamanho_confere(finais[i], gravado, item.tamanho)
                except Erro:
                    _apagar_parcial(parciais[k])
                    raise
                try:
                    _dar_nome_final(parciais[k], finais[i])
                except FileExistsError:
                    _apagar_parcial(parciais[k])
                    raise Erro("Conflito", str(finais[i])) from None
                except OSError as e:
                    raise Erro("Copia", str(finais[i]), _motivo_os(e)) from None
                hashes[i].append((h, False))
            copiados += 1
            hash_origem = h

        # 4. Quem já tinha o arquivo: tem que bater com a origem.
        for i in existentes:
            try:
                hd = hash_arquivo(finais[i], _Conta(avisa, VERIFICANDO, bytes_verificados, item.rel))
            except OSError as e:
                raise Erro("Copia", str(finais[i]), _motivo_os(e)) from None
            if hd != hash_origem:
                raise Erro("Conflito", str(finais[i]))
            hashes[i].append((hd, True))
        # Estava em todos os destinos: já logado. Em alguns só: contou como copiado acima.
        if not faltam:
            ja_logados += 1

        hashes_origem.append(hash_origem)
        bytes_copiados += item.tamanho
        bytes_verificados += item.tamanho

    progresso(Progresso(VERIFICANDO, plano.bytes, plano.bytes, total, total, ""))

    # 5. Relatório por destino.
    mhl = [_gravar_mhl(d, plano.nome, plano.itens, hashes[i], opcoes.rotulo()) for i, d in enumerate(destinos)]

    return Relatorio(
        arquivos=total,
        bytes=plano.bytes,
        copiados=copiados,
        ja_logados=ja_logados,
        duracao=time.monotonic() - inicio,
        destinos=destinos,
        mhl=mhl,
        hashes_origem=hashes_origem,
    )


def logar_plano(plano: Plano, destinos, progresso=_nada) -> Relatorio:
    """Copia e verifica o plano em cada destino. Levanta `Erro` no primeiro problema; o que já
    foi verificado fica no destino com o nome final e é aproveitado na próxima rodada.
    Sempre relê o destino (modo equilibrado). (No Rust é `logagem::logar`.)"""
    return _copiar_e_verificar(plano, destinos, Opcoes(), progresso)


# ---------- modo paranoico: segunda leitura ----------


def reler_origem(plano: Plano, hashes: list[str], progresso=_nada) -> None:
    """Lê o cartão de novo, inteiro, e compara cada hash com o da primeira leitura.
    Diferença = cartão devolvendo dados instáveis."""
    if len(hashes) != len(plano.itens):
        raise Erro("Copia", str(plano.origem), "hashes da primeira leitura incompletos")
    total = len(plano.itens)
    feitos = 0
    for n, (item, h1) in enumerate(zip(plano.itens, hashes)):
        origem = plano.origem / item.rel

        def avisa(fase: str, lidos: int, atual: str, n=n) -> None:
            progresso(Progresso(fase, lidos, plano.bytes, n, total, atual))

        conta = _Conta(avisa, SEGUNDA_LEITURA, feitos, item.rel)
        try:
            h2 = hash_arquivo(origem, conta)
        except OSError as e:
            raise Erro("Copia", str(origem), _motivo_os(e)) from None
        feitos = conta.lidos
        if h2 != h1:
            raise Erro("CartaoInstavel", str(origem))


def logar_com(plano: Plano, destinos, opcoes: Opcoes = Opcoes(), progresso=_nada) -> Relatorio:
    """O que a fila chama: confere os destinos e o espaço, copia e verifica em todos os destinos
    e, no modo paranoico, relê o cartão."""
    destinos = [Path(d) for d in destinos]
    checar_destinos(plano.origem, destinos)
    checar_espaco(plano, destinos, espaco_livre)
    r = _copiar_e_verificar(plano, destinos, opcoes, progresso)
    if opcoes.segunda_leitura:
        reler_origem(plano, r.hashes_origem, progresso)
    return r


# ---------- ASC MHL ----------


def escapa_xml(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def nome_mhl(geracao: int, cartao: str, quando: str) -> str:
    """`0001_CARD 1_2026-11-06_221500.mhl`"""
    return f"{geracao:04d}_{cartao}_{quando}.mhl"


def _criar_arquivo(arq: Path, dados: bytes) -> None:
    """Cria do zero (nunca sobrescreve) e manda para o disco."""
    with open(arq, "xb") as f:
        f.write(dados)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass


def _gravar_mhl(destino: Path, cartao: str, itens: list[Item], hashes: list[tuple[str, bool]], modo: str) -> Path:
    """Grava o relatório em `<destino>/ascmhl/`. Geração = quantos `.mhl` já havia + 1."""
    pasta = destino / PASTA_MHL
    try:
        os.makedirs(pasta, exist_ok=True)
    except OSError as e:
        raise Erro("Copia", str(pasta), _motivo_os(e)) from None
    try:
        existentes = sum(1 for n in os.listdir(pasta) if n.endswith(".mhl") and n != ".mhl")
    except OSError:
        existentes = 0
    agora = datetime.now().astimezone()
    arquivo = pasta / nome_mhl(existentes + 1, cartao, agora.strftime("%Y-%m-%d_%H%M%S"))
    xml = _mhl_xml(itens, hashes, agora.isoformat(timespec="seconds"), modo)
    try:
        # Nome de arquivo que não é UTF-8 válido volta para os bytes originais em vez de derrubar o relatório.
        _criar_arquivo(arquivo, xml.encode("utf-8", "surrogateescape"))
    except OSError as e:
        raise Erro("Copia", str(arquivo), _motivo_os(e)) from None
    return arquivo


def _mhl_xml(itens: list[Item], hashes: list[tuple[str, bool]], quando: str, modo: str) -> str:
    x = ['<?xml version="1.0" encoding="UTF-8"?>\n']
    x.append('<hashlist version="2.0" xmlns="urn:ASC:MHL:v2.0">\n')
    x.append("  <creatorinfo>\n")
    x.append(f"    <creationdate>{quando}</creationdate>\n")
    x.append(f"    <hostname>{escapa_xml(_hostname())}</hostname>\n")
    x.append(f'    <tool name="Gerador de Pastas" version="{pastas.VERSAO_APP}"/>\n')
    x.append(f"    <comment>modo: {escapa_xml(modo)}</comment>\n")
    x.append("  </creatorinfo>\n")
    x.append("  <processinfo>\n    <process>transfer</process>\n  </processinfo>\n")
    x.append("  <hashes>\n")
    for item, (h, ja_existia) in zip(itens, hashes):
        acao = "verified" if ja_existia else "original"
        x.append("    <hash>\n")
        x.append(
            f'      <path size="{item.tamanho}" lastmodificationdate="{item.modificado}">'
            f"{escapa_xml(item.rel)}</path>\n"
        )
        x.append(f'      <xxh3 action="{acao}" hashdate="{quando}">{h}</xxh3>\n')
        x.append("    </hash>\n")
    x.append("  </hashes>\n</hashlist>\n")
    return "".join(x)


# ======================================================================================
# cartoes.rs — discos e cartões conectados (Mac): o que o `diskutil` diz de cada
# `/Volumes/*`, e ejetar. O `diskutil` não separa cartão de SSD (um cartão num leitor USB
# vem com `RemovableMedia = false`), então "é cartão" = tem pasta de câmera na raiz.
# ======================================================================================

#: Pastas que só cartão de câmera tem na raiz.
PASTAS_DE_CAMERA = ("DCIM", "PRIVATE", "M4ROOT", "XDROOT", "CONTENTS", "AVF_INFO", "CLIP", "MISC")


def _ler_plist(xml: bytes) -> dict | None:
    try:
        d = plistlib.loads(xml)
    except Exception:
        return None
    return d if isinstance(d, dict) else None


def info_de_plist(xml: bytes) -> dict | None:
    """Campos do `diskutil info -plist` que interessam: {nome, montagem, gravavel, total, livre}.
    None se não é um disco externo montado (disco do sistema, imagem `.dmg`, rede, saída inválida)."""
    d = _ler_plist(xml)
    if d is None:
        return None

    def b(k: str) -> bool:
        return d.get(k) is True

    def s(k: str) -> str:
        v = d.get(k)
        return v if isinstance(v, str) else ""

    def n(k: str) -> int:
        v = d.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0

    if not b("RemovableMediaOrExternalDevice") or b("Internal") or s("BusProtocol") == "Disk Image":
        return None
    montagem = s("MountPoint")
    if not montagem:
        return None
    return {
        "nome": s("VolumeName"),
        "montagem": montagem,
        "gravavel": b("Writable"),
        "total": n("TotalSize"),
        "livre": n("FreeSpace"),
    }


def id_de_plist(xml: bytes) -> str | None:
    """Identidade do volume no `diskutil info -plist`: muda de um cartão para outro mesmo que os
    dois tenham o mesmo nome (e portanto o mesmo `/Volumes/<nome>`)."""
    d = _ler_plist(xml)
    if d is None:
        return None
    for k in ("VolumeUUID", "DiskUUID"):
        v = d.get(k)
        if isinstance(v, str) and v:
            return v
    return None


# Modo de teste: discos "ejetados" nesta sessão (só somem da lista; nada muda no disco).
_ejetados_de_teste: set[str] = set()
#: Modo de teste: arquivo opcional na raiz do disco de mentira com a identidade dele.
ARQUIVO_ID_DE_TESTE = ".volume_uuid"


def _plist_de_teste(vol: Path) -> bytes | None:
    """`LOGAR_VOLUMES`: o que o `diskutil` diria de uma subpasta que faz papel de disco externo."""
    if str(vol) in _ejetados_de_teste or not os.path.isdir(vol):
        return None
    try:
        uso = shutil.disk_usage(vol)
    except OSError:
        return None
    d = {
        "VolumeName": vol.name,
        "MountPoint": str(vol),
        "Internal": False,
        "RemovableMediaOrExternalDevice": True,
        "Writable": os.access(vol, os.W_OK),
        "BusProtocol": "USB",
        "TotalSize": uso.total,
        "FreeSpace": uso.free,
    }
    try:
        d["VolumeUUID"] = (vol / ARQUIVO_ID_DE_TESTE).read_text("utf-8").strip()
    except (OSError, UnicodeDecodeError):
        pass
    return plistlib.dumps(d)


def _info_do_disco(vol: Path) -> bytes | None:
    """O `diskutil info -plist` de um volume montado, ou None se ele não respondeu."""
    if _modo_de_teste():
        return _plist_de_teste(vol)
    if sys.platform != "darwin":
        return None
    try:
        codigo, saida, _ = _rodar([DISKUTIL, "info", "-plist", str(vol)], 20)
    except (OSError, TimeoutError):
        return None
    return saida if codigo == 0 else None


def id_do_volume(caminho) -> str | None:
    """Identidade do disco onde `caminho` está, se for um `/Volumes/<nome>` que o `diskutil` conhece."""
    vol = volume_de(caminho)
    if vol is None:
        return None
    xml = _info_do_disco(vol)
    return id_de_plist(xml) if xml is not None else None


def cartao_trocado(guardado: str | None, atual: str | None) -> bool:
    """O pedido foi feito para um cartão e agora há outro no mesmo caminho? Só acusa com certeza:
    sem identidade guardada ou sem conseguir ler a atual, não acusa."""
    return guardado is not None and atual is not None and guardado != atual


def parece_cartao(raiz) -> bool:
    return any(os.path.isdir(os.path.join(raiz, p)) for p in PASTAS_DE_CAMERA)


def volumes() -> list[dict]:
    """Discos externos montados: cartões primeiro, depois por nome. Cada um é um `Volume`
    {caminho, nome, cartao, gravavel, total, livre}. (No Rust é `cartoes::listar`.)"""
    raiz = _raiz_volumes()
    candidatos: list[Path] = []
    try:
        with os.scandir(raiz) as varredura:
            for e in varredura:
                try:
                    # Como o `file_type()` do Rust: o link do disco do sistema não entra.
                    if e.is_dir(follow_symlinks=False) and not e.is_symlink():
                        candidatos.append(Path(e.path))
                except OSError:
                    continue
    except OSError:
        return []
    v: list[dict] = []
    for vol in candidatos:
        xml = _info_do_disco(vol)
        i = info_de_plist(xml) if xml is not None else None
        if i is None:
            continue
        v.append({
            "caminho": i["montagem"],
            "nome": i["nome"],
            "cartao": parece_cartao(i["montagem"]),
            "gravavel": i["gravavel"],
            "total": i["total"],
            "livre": i["livre"],
        })
    v.sort(key=lambda x: (not x["cartao"], x["nome"]))
    return v


def ejetar_volume(caminho) -> None:
    """`diskutil eject`. Nunca formata nada."""
    if _modo_de_teste():
        _ejetados_de_teste.add(str(caminho))
        return
    try:
        codigo, _, err = _rodar([DISKUTIL, "eject", str(caminho)], 120)
    except (OSError, TimeoutError) as e:
        raise Erro("Ejetar", str(caminho), str(e)) from None
    if codigo != 0:
        raise Erro("Ejetar", str(caminho), err.decode("utf-8", "replace").strip())


# ======================================================================================
# destino_cartao.rs — para onde vai um cartão dentro do projeto:
# `<projeto>/02_BRUTOS/<Camera|Fotos>/DIA<n>_<dd.mm>/<operador>/CARD <n>`.
# Só lê nomes de pastas; quem grava é a logagem.
# ======================================================================================

BRUTOS = "02_BRUTOS"
#: `Tipo` do Rust: a pasta dentro de `02_BRUTOS`.
TIPOS = ("Camera", "Fotos")

_U32 = 2**32 - 1


def _u32(s: str) -> int | None:
    """`str::parse::<u32>` do Rust: só dígitos ASCII (com `+` opcional na frente)."""
    if not re.fullmatch(r"\+?[0-9]+", s):
        return None
    n = int(s)
    return n if n <= _U32 else None


def _tipo(tipo: str) -> str:
    if tipo not in TIPOS:
        raise Erro("LocalInvalido", str(tipo))
    return tipo


def ler_dia(nome: str) -> tuple[int, str] | None:
    """`DIA2_07.11` → `(2, "07.11")`."""
    if not nome.startswith("DIA"):
        return None
    n, sep, data = nome[3:].partition("_")
    if not sep:
        return None
    k = _u32(n)
    if k is None:
        return None
    ok = len(data) == 5 and data[2] == "." and all(data[i] in "0123456789" for i in (0, 1, 3, 4))
    return (k, data) if ok else None


def sugerir_dia(existentes: list[str], hoje: str) -> str:
    """O dia que já existe com a data de hoje; senão o próximo número. `hoje` = `dd.mm`."""
    maior = 0
    for nome in existentes:
        d = ler_dia(nome)
        if d is not None:
            if d[1] == hoje:
                return nome
            maior = max(maior, d[0])
    return f"DIA{maior + 1}_{hoje}"


def dir_tipo(projeto, tipo: str) -> Path:
    """`<projeto>/02_BRUTOS/<Camera|Fotos>`"""
    return Path(projeto) / BRUTOS / _tipo(tipo)


def dias(projeto, tipo: str) -> list[str]:
    """Pastas de dia existentes, em ordem de número."""
    v = []
    for n in filhos(dir_tipo(projeto, tipo)):
        d = ler_dia(n)
        if d is not None:
            v.append((d[0], n))
    v.sort()
    return [n for _, n in v]


def operadores(projeto, tipo: str, dia: str) -> list[str]:
    """Operadores do dia escolhido e do dia anterior (o maior número abaixo dele), sem repetir
    (comparando pela `chave`), em ordem alfabética. Pastas que começam com `_` ficam de fora."""
    base = dir_tipo(projeto, tipo)
    d = ler_dia(dia)
    n_dia = d[0] if d is not None else _U32
    anteriores = [x for x in dias(projeto, tipo) if ler_dia(x)[0] < n_dia]
    v: list[str] = []
    for d in [dia] + anteriores[-1:]:
        for op in filhos(base / d):
            if not op.startswith("_") and not any(chave(x) == chave(op) for x in v):
                v.append(op)
    v.sort(key=chave)
    return v


def _numero_card(nome: str) -> int | None:
    if not nome.startswith("CARD "):
        return None
    return _u32(pastas._apara(nome[5:]))


def proximo_card(dir_operador) -> str:
    """`CARD <n>` seguinte ao maior que já existe na pasta do operador."""
    maior = max((n for n in map(_numero_card, filhos(dir_operador)) if n is not None), default=0)
    return f"CARD {maior + 1}"


def proximo_card_apos(card: str) -> str:
    """`CARD 4` → `CARD 5` (usado quando o número já está reservado na fila)."""
    return f"CARD {(_numero_card(card) or 0) + 1}"


def _parte_valida(p: str) -> None:
    separadores = {"/", os.sep, os.altsep or "/"}
    if not pastas._apara(p) or any(c in p for c in separadores) or "\0" in p or p in (".", ".."):
        raise Erro("LocalInvalido", p)


def caminho_final(projeto, tipo: str, dia: str, operador: str, card: str) -> Path:
    """Pasta final do cartão. Reaproveita a grafia de um operador que já existe naquele dia
    (`OSMO_NANO` digitado vira a pasta `OSMO NANO` existente)."""
    for p in (dia, operador, card):
        _parte_valida(p)
    dir_dia = dir_tipo(projeto, tipo) / dia
    op = achar_parecido(dir_dia, operador) or operador
    return dir_dia / op / card


def espelhar_em_disco(final, outro_volume) -> Path | None:
    """Segundo destino em outro disco: o mesmo caminho relativo ao volume."""
    vol = volume_de(final)
    if vol is None:
        return None
    resto = PurePath(final).parts[len(vol.parts):]
    return Path(outro_volume, *resto)


def espelhar_em_projeto(final, outro_projeto) -> Path | None:
    """Segundo destino em outro projeto (ex.: o mesmo projeto no servidor): repete o trecho a
    partir de `02_BRUTOS`."""
    partes = PurePath(final).parts
    if BRUTOS not in partes:
        return None
    return Path(outro_projeto, *partes[partes.index(BRUTOS):])


def achar_projetos(raiz, max_prof: int, em_paralelo: bool = False) -> list[Path]:
    """Projetos (pastas com `02_BRUTOS`) abaixo de `raiz`, até `max_prof` níveis. Não desce dentro
    de um projeto nem em pastas que começam com `.`, `_` ou `@`. `em_paralelo`: cada pasta do
    primeiro nível numa thread (no servidor o custo é a latência do SMB); o resultado é o mesmo."""

    def descer(dir: Path, prof: int, out: list[Path]) -> None:
        if os.path.isdir(dir / BRUTOS):
            out.append(dir)
            return
        if prof >= max_prof:
            return
        for f in filhos(dir):
            if not f.startswith(("_", "@")):
                descer(dir / f, prof + 1, out)

    raiz = Path(raiz)
    out: list[Path] = []
    if not em_paralelo:
        descer(raiz, 0, out)
    elif os.path.isdir(raiz / BRUTOS):
        out.append(raiz)
    elif max_prof > 0:
        primeiros = [raiz / f for f in filhos(raiz) if not f.startswith(("_", "@"))]

        def varrer(d: Path) -> list[Path]:
            v: list[Path] = []
            try:
                descer(d, 1, v)
            except Exception:
                return []
            return v

        if primeiros:
            with ThreadPoolExecutor(max_workers=min(32, len(primeiros))) as tarefas:
                for v in tarefas.map(varrer, primeiros):
                    out.extend(v)
    out.sort()
    return out


# ======================================================================================
# midia.rs — modo paranoico, parte 2: abrir cada clipe e cada foto (como a conferência no
# Finder, só que em tudo). Vídeo: ffprobe (duração, áudio) + ffmpeg decodificando do primeiro
# ao último quadro. Foto: `sips` (leitor de imagens do macOS, abre RAW). E a folha de miniaturas.
#
# O sinal de erro do ffmpeg é o código de saída: com `-hwaccel videotoolbox`, um clipe bom
# pode imprimir "Failed setup for format videotoolbox_vld" e ainda assim sair com 0.
#
# Diferente do Gerador (que levava ffmpeg e ffprobe dentro do app): aqui o ffmpeg vem do
# sistema (PATH, Homebrew) ou do pacote `imageio-ffmpeg`, que não traz ffprobe. Sem ffprobe,
# a duração e a trilha de áudio saem do próprio ffmpeg.
# ======================================================================================

_VIDEO = ("mp4", "mov", "mxf", "insv", "lrv", "m4v", "avi", "mts")
_FOTO = ("rw2", "nef", "cr2", "cr3", "arw", "dng", "heic", "jpg", "jpeg", "tif", "tiff")
#: Células por folha de miniaturas (6 colunas × 20 linhas).
_POR_FOLHA = 120
_COLUNAS = 6
_CELULA = "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2:color=black"
#: Tempo máximo de uma chamada curta (ffprobe, sips, uma miniatura), em segundos.
_CURTO = 90.0

VIDEO, FOTO, OUTRO = "Video", "Foto", "Outro"


def tipo_de_midia(rel: str) -> str:
    nome = rel.rsplit("/", 1)[-1]
    ext = nome.rsplit(".", 1)[-1].lower() if "." in nome.lstrip(".") else ""
    if ext in _VIDEO:
        return VIDEO
    if ext in _FOTO:
        return FOTO
    return OUTRO


def _problema(arquivo: str, motivo: str, grave: bool) -> dict:
    """`Problema` {arquivo (relativo ao cartão), motivo, grave}. `grave=False` = só aviso
    (ex.: vídeo sem áudio)."""
    return {"arquivo": arquivo, "motivo": motivo, "grave": grave}


@dataclass
class Ferramentas:
    ffmpeg: str
    #: None = só o ffmpeg (do `imageio-ffmpeg`, por exemplo).
    ffprobe: str | None = None
    #: None fora do macOS: as fotos não são abertas.
    sips: str | None = None


def _roda(p: str) -> bool:
    # Sem limite curto aqui: a primeira execução de um binário baixado pode levar minutos na
    # checagem do macOS.
    try:
        return _rodar([p, "-version"], 1200)[0] == 0
    except (OSError, TimeoutError):
        return False


def _candidatos_de(nome: str) -> list[str]:
    exe = nome + (".exe" if os.name == "nt" else "")
    v = []
    achado = shutil.which(nome)
    if achado:
        v.append(achado)
    # O Orbit aberto pelo Finder não herda o PATH do terminal: o Homebrew entra à mão.
    for pasta in ("/opt/homebrew/bin", "/usr/local/bin"):
        p = os.path.join(pasta, exe)
        if p not in v and os.path.isfile(p):
            v.append(p)
    return v


def _ffmpeg_do_pacote() -> str | None:
    """O ffmpeg que vem no pacote `imageio-ffmpeg` (já instalado no Orbit)."""
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def localizar_ferramentas() -> Ferramentas | None:
    """ffmpeg (obrigatório), ffprobe e sips (opcionais). Confere rodando `-version`.
    None se não há ffmpeg que rode."""
    candidatos = _candidatos_de("ffmpeg")
    pacote = _ffmpeg_do_pacote()
    if pacote and pacote not in candidatos:
        candidatos.append(pacote)
    ffmpeg = next((c for c in candidatos if _roda(c)), None)
    if ffmpeg is None:
        return None
    ao_lado = os.path.join(os.path.dirname(ffmpeg), "ffprobe" + (".exe" if os.name == "nt" else ""))
    probes = ([ao_lado] if os.path.isfile(ao_lado) else []) + [c for c in _candidatos_de("ffprobe") if c != ao_lado]
    ffprobe = next((c for c in probes if _roda(c)), None)
    sips = SIPS if sys.platform == "darwin" and os.path.isfile(SIPS) else None
    return Ferramentas(ffmpeg=ffmpeg, ffprobe=ffprobe, sips=sips)


def _limite_decodificar(dur: float) -> float:
    """Tempo para decodificar um clipe inteiro: folga de 2 min mais 3× a duração (meia hora se a
    duração não for conhecida). Um decodificador travado não pode prender a fila para sempre."""
    return 120.0 + 3.0 * dur if dur > 0 else 1800.0


def _motivo(stderr: bytes) -> str:
    """Primeira linha útil do stderr, sem as mensagens de aceleração por hardware."""
    for l in stderr.decode("utf-8", "replace").splitlines():
        l = l.strip()
        if l and "videotoolbox" not in l and "hwaccel" not in l:
            return l
    return ""


def _codigo(c: int | None) -> str:
    """Código de saída do processo, ou "?" quando não há (ex.: morto por sinal)."""
    return "?" if c is None else str(c)


_DURACAO = re.compile(r"Duration:\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)")


def _sondar(f: Ferramentas, caminho) -> dict:
    """O que dá para saber do clipe sem decodificar: {erro, dur, audio}.
    `erro`: texto do problema grave (não abre / não rodou), ou None.
    `dur`: segundos; 0.0 = sem duração; None = não deu para medir. `audio`: tem trilha de áudio."""
    if f.ffprobe:
        try:
            codigo, out, err = _rodar(
                [f.ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(caminho)],
                _CURTO,
            )
        except (OSError, TimeoutError) as e:
            return {"erro": f"não consegui rodar o ffprobe: {e}", "dur": None, "audio": False}
        if codigo != 0:
            m = _motivo(err)
            return {"erro": f"não abre: {m}" if m else f"não abre (código {_codigo(codigo)})", "dur": None, "audio": False}
        try:
            j = json.loads(out.decode("utf-8", "replace"))
        except ValueError:
            j = {}
        if not isinstance(j, dict):
            j = {}
        try:
            dur = float((j.get("format") or {}).get("duration"))
        except (TypeError, ValueError, AttributeError):
            dur = 0.0
        trilhas = j.get("streams")
        audio = isinstance(trilhas, list) and any(isinstance(s, dict) and s.get("codec_type") == "audio" for s in trilhas)
        return {"erro": None, "dur": dur, "audio": audio}
    # Sem ffprobe: `ffmpeg -i` sem saída termina com erro ("falta o arquivo de saída"), mas
    # antes disso descreve a entrada no stderr.
    try:
        _, _, err = _rodar([f.ffmpeg, "-hide_banner", "-nostdin", "-i", str(caminho)], _CURTO)
    except (OSError, TimeoutError) as e:
        return {"erro": f"não consegui rodar o ffmpeg: {e}", "dur": None, "audio": False}
    texto = err.decode("utf-8", "replace")
    if "Input #0" not in texto:
        m = _motivo(err)
        return {"erro": f"não abre: {m}" if m else "não abre", "dur": None, "audio": False}
    m = _DURACAO.search(texto)
    if m:
        dur: float | None = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    elif re.search(r"Duration:\s*N/A", texto):
        dur = 0.0
    else:
        dur = None
    return {"erro": None, "dur": dur, "audio": bool(re.search(r"Stream #[^\n]*: Audio:", texto))}


def checar_video(f: Ferramentas, caminho, rel: str) -> list[dict]:
    """Um vídeo: abre, tem duração, tem áudio (sem áudio é aviso) e decodifica inteiro."""
    s = _sondar(f, caminho)
    if s["erro"]:
        return [_problema(rel, s["erro"], True)]
    out: list[dict] = []
    dur = s["dur"]
    if dur is None:
        out.append(_problema(rel, "não deu para medir a duração (sem ffprobe)", False))
    elif dur <= 0.0:
        out.append(_problema(rel, "sem duração (arquivo incompleto?)", True))
    if not s["audio"]:
        out.append(_problema(rel, "sem trilha de áudio", False))

    # Decodifica tudo; `hw` liga a aceleração. Só o código de saída conta.
    def decodifica(hw: bool):
        c = [f.ffmpeg, "-nostdin", "-v", "error", "-xerror"]
        if hw:
            c += ["-hwaccel", "videotoolbox"]
        c += ["-i", str(caminho), "-map", "0:v?", "-map", "0:a?", "-f", "null", "-"]
        return _rodar(c, _limite_decodificar(dur or 0.0))

    try:
        # A aceleração por hardware (VideoToolbox) só existe no macOS.
        codigo, _, err = decodifica(sys.platform == "darwin")
        if codigo != 0 and sys.platform == "darwin":
            # Quirk do decodificador de hardware: tenta de novo por software antes de acusar.
            codigo, _, err = decodifica(False)
        if codigo != 0:
            m = _motivo(err)
            out.append(_problema(rel, f"erro ao decodificar: {m}" if m else f"erro ao decodificar (código {_codigo(codigo)})", True))
    except (OSError, TimeoutError) as e:
        out.append(_problema(rel, f"não consegui rodar o ffmpeg: {e}", True))
    return out


def _sips_jpeg(sips: str, entrada, saida, lado: int) -> bool:
    """Converte uma imagem com o `sips` para JPEG com lado maior `lado` (`saida` fica numa pasta temporária)."""
    try:
        codigo, _, _ = _rodar([sips, "-s", "format", "jpeg", "-Z", str(lado), str(entrada), "--out", str(saida)], _CURTO)
    except (OSError, TimeoutError):
        return False
    return codigo == 0 and os.path.isfile(saida)


def checar_foto(f: Ferramentas, caminho, rel: str) -> dict | None:
    """Uma foto (inclusive RAW): abre pelo leitor de imagens do macOS."""
    if not f.sips:
        return None
    tmp = tempfile.mkdtemp(prefix="orbit-foto-")
    try:
        ok = _sips_jpeg(f.sips, caminho, os.path.join(tmp, "foto.jpg"), 64)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return None if ok else _problema(rel, "a imagem não abre", True)


def checar_midia(f: Ferramentas, raiz, itens: list[Item], progresso=_nada) -> list[dict]:
    """Todas as mídias do cartão (já no destino). Progresso: (feitos, total, arquivo atual).
    Problema em clipe nunca para a logagem: vira item da lista."""
    raiz = Path(raiz)
    midias = [i for i in itens if tipo_de_midia(i.rel) != OUTRO]
    total = len(midias)
    out: list[dict] = []
    fotos_sem_sips = 0
    for k, item in enumerate(midias):
        progresso(k, total, item.rel)
        p = raiz / item.rel
        try:
            if tipo_de_midia(item.rel) == VIDEO:
                out.extend(checar_video(f, p, item.rel))
            elif not f.sips:
                fotos_sem_sips += 1
            else:
                x = checar_foto(f, p, item.rel)
                if x is not None:
                    out.append(x)
        except Exception as e:  # nunca derruba a logagem
            out.append(_problema(item.rel, f"não consegui conferir: {e}", True))
    if fotos_sem_sips:
        out.append(_problema("(fotos)", f"{fotos_sem_sips} foto(s) não foram abertas: este sistema não tem o sips do macOS", False))
    progresso(total, total, "")
    return out


def _celula(f: Ferramentas, entrada, ss: float | None, saida) -> bool:
    """Uma célula 320×180 a partir de um quadro de vídeo (`ss` em segundos) ou de uma imagem.
    (`-y` só vale aqui: `saida` fica numa pasta temporária.)"""
    c = [f.ffmpeg, "-nostdin", "-v", "error", "-y"]
    if ss is not None:
        c += ["-ss", f"{ss:.3f}"]
    c += ["-i", str(entrada), "-frames:v", "1", "-vf", _CELULA, str(saida)]
    try:
        codigo, _, _ = _rodar(c, _CURTO)
    except (OSError, TimeoutError):
        return False
    return codigo == 0 and os.path.isfile(saida)


def folha_miniaturas(f: Ferramentas, raiz, itens: list[Item], pasta_saida, quando: str) -> list[Path]:
    """Folhas de miniaturas (6 × 20 por folha) em `pasta_saida/miniaturas_<quando>_<n>.jpg`.
    Vídeo: quadros a 5 %, 50 % e 95 % da duração. Foto: a própria imagem.
    Levanta `RuntimeError` (com a mensagem para o usuário) se não der para montar."""
    raiz, pasta_saida = Path(raiz), Path(pasta_saida)
    try:
        tmp = Path(tempfile.mkdtemp(prefix="orbit-miniaturas-"))
    except OSError as e:
        raise RuntimeError(f"Não consegui criar a pasta temporária das miniaturas: {_motivo_os(e)}") from None
    try:
        n = 0
        for item in itens:
            p = raiz / item.rel
            t = tipo_de_midia(item.rel)
            if t == VIDEO:
                d = _sondar(f, p)["dur"] or 0.0
                for frac in (0.05, 0.5, 0.95):
                    if _celula(f, p, d * frac, tmp / f"{n + 1:05d}.jpg"):
                        n += 1
            elif t == FOTO:
                jpg = tmp / "foto.jpg"
                # Sem sips (fora do macOS) o ffmpeg tenta abrir a foto direto; RAW fica de fora.
                fonte = jpg if f.sips and _sips_jpeg(f.sips, p, jpg, 640) else (None if f.sips else p)
                if fonte is not None and _celula(f, fonte, None, tmp / f"{n + 1:05d}.jpg"):
                    n += 1
        folhas: list[Path] = []
        if n > 0:
            try:
                os.makedirs(pasta_saida, exist_ok=True)
            except OSError as e:
                raise RuntimeError(f"Não consegui criar {pasta_saida}: {_motivo_os(e)}") from None
        for k, inicio in enumerate(range(1, n + 1, _POR_FOLHA)):
            qtd = min(_POR_FOLHA, n + 1 - inicio)
            linhas = -(-qtd // _COLUNAS)
            saida = pasta_saida / f"miniaturas_{quando}_{k + 1}.jpg"
            try:
                codigo, _, _ = _rodar(
                    # `-n`: a folha final nunca sobrescreve um arquivo existente.
                    [f.ffmpeg, "-nostdin", "-v", "error", "-n", "-start_number", str(inicio), "-i", str(tmp / "%05d.jpg"),
                     "-frames:v", "1", "-vf", f"tile={_COLUNAS}x{linhas}:padding=4:color=black", str(saida)],
                    _CURTO * 2,
                )
            except (OSError, TimeoutError):
                codigo = None
            if codigo != 0 or not os.path.isfile(saida):
                raise RuntimeError(f"Não consegui montar a folha de miniaturas {saida}")
            folhas.append(saida)
        return folhas
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _copiar_sem_sobrescrever(de: Path, para: Path) -> None:
    """Copia um arquivo pequeno (a folha de miniaturas) criando o destino do zero: se já existe
    um com esse nome, falha em vez de escrever por cima. (O Rust usava `fs::copy`, que sobrescreve.)"""
    with open(de, "rb") as origem, open(para, "xb") as destino:
        shutil.copyfileobj(origem, destino)


# ======================================================================================
# relatorio.rs — relatório legível da logagem (em `<CARD>/ascmhl/`) e a linha `LOGOU:` do log
# ======================================================================================


@dataclass
class Resumo:
    cartao: str
    origem: str
    destinos: list[str]
    modo: str
    #: Quem operou a câmera, quando a tela informou.
    operador: str | None
    arquivos: int
    bytes: int
    copiados: int
    ja_logados: int
    segundos: float
    problemas: list[dict] = field(default_factory=list)
    #: Paranoico sem ffmpeg neste computador: a checagem de mídia ficou de fora (só deste porte).
    midia_checada: bool = True


def gb(b: int) -> str:
    return f"{b / 1e9:.2f} GB".replace(".", ",")


def texto_do_relatorio(r: Resumo, quando: str) -> str:
    t = [f"Logagem de cartão — Gerador de Pastas v{pastas.VERSAO_APP}\n"]
    t.append(f"Data: {quando}\n")
    t.append(f"Cartão: {r.cartao} ({r.origem})\n")
    t.append(f"Modo: {rotulo_do_modo(r.modo)}\n")
    if r.operador and pastas._apara(r.operador):
        t.append(f"Operador: {r.operador}\n")
    for i, d in enumerate(r.destinos):
        t.append(f"Destino {i + 1}: {d}\n")
    t.append(f"Arquivos: {r.arquivos} ({gb(r.bytes)})\n")
    t.append(f"Copiados agora: {r.copiados} | Já estavam verificados: {r.ja_logados}\n")
    t.append(f"Tempo: {r.segundos:.0f} s\n")
    if r.modo == RAPIDO:
        t.append(
            "Resultado: arquivos copiados com hash (xxh3) da leitura do cartão. O destino NÃO foi "
            "relido: erro de gravação não seria percebido.\n"
        )
    else:
        t.append("Resultado: todos os arquivos conferidos por hash (xxh3) em todos os destinos.\n")
    if r.modo == PARANOICO:
        if r.midia_checada:
            t.append(
                "Modo paranoico: cartão lido duas vezes com hashes iguais; vídeos decodificados do "
                "início ao fim; fotos abertas.\n"
            )
        else:
            t.append(
                "Modo paranoico: cartão lido duas vezes com hashes iguais. ATENÇÃO: a checagem de "
                "mídia (decodificar os vídeos e abrir as fotos) NÃO foi feita, porque o ffmpeg não "
                "foi encontrado neste computador.\n"
            )
        if not r.problemas:
            t.append("Mídia: nenhum problema encontrado.\n" if r.midia_checada else "Mídia: não conferida.\n")
        else:
            t.append(f"Mídia: {len(r.problemas)} problema(s):\n")
            for p in r.problemas:
                t.append(f"  [{'GRAVE' if p['grave'] else 'aviso'}] {p['arquivo']}: {p['motivo']}\n")
    return "".join(t)


def linha_log(r: Resumo) -> str:
    graves = sum(1 for p in r.problemas if p["grave"])
    fim = f"ok, {graves} arquivo(s) com problema de mídia" if graves > 0 else "ok"
    return (
        f"LOGOU: {r.origem} -> {' + '.join(r.destinos)} | {r.arquivos} arquivos | {gb(r.bytes)} | "
        f"{rotulo_do_modo(r.modo)} | {r.segundos:.0f} s | {fim}"
    )


def gravar_relatorio(destino, texto: str, quando: str) -> Path:
    """`<destino>/ascmhl/relatorio_<quando>.txt`, criado do zero (nunca sobrescreve)."""
    pasta = Path(destino) / PASTA_MHL
    try:
        os.makedirs(pasta, exist_ok=True)
    except OSError as e:
        raise Erro("Copia", str(pasta), _motivo_os(e)) from None
    arq = pasta / f"relatorio_{quando}.txt"
    try:
        _criar_arquivo(arq, texto.encode("utf-8", "surrogateescape"))
    except OSError as e:
        raise Erro("Copia", str(arq), _motivo_os(e)) from None
    return arq


def arquivo_da_fila() -> Path:
    """O JSON dos pedidos pendentes: `ORBIT_LOGAR_FILE`, ou `logar_fila.json` na pasta de dados do Orbit."""
    p = os.environ.get("ORBIT_LOGAR_FILE")
    if p:
        return Path(p)
    from .paths import DATA_DIR  # só aqui: importar `paths` cria pastas de quem usa o Orbit

    return DATA_DIR / "logar_fila.json"


def arquivo_log_local() -> Path:
    """`logagem.log` na pasta de dados do Orbit (vale também sem servidor).
    (No Gerador era `~/Library/Logs/Gerador de Pastas/logagem.log`.)"""
    return arquivo_da_fila().with_name("logagem.log")


def registrar_local(evento: str) -> None:
    """Acrescenta uma linha ao log local, no formato do `_log.txt`. Levanta `OSError` se não der."""
    arq = arquivo_log_local()
    os.makedirs(arq.parent, exist_ok=True)
    quando = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    dados = pastas.linha_log(quando, pastas._usuario(), evento, pastas.VERSAO_APP).encode("utf-8", "replace")
    fd = os.open(arq, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o666)
    try:
        while dados:
            dados = dados[os.write(fd, dados):]
    finally:
        os.close(fd)


def _servidor() -> pastas.Contexto | None:
    """O servidor (`CLIENTES`), se está montado. No modo de teste só vale a raiz de mentira
    (`GERADOR_RAIZ`): com `LOGAR_VOLUMES` e sem ela, o servidor de verdade nunca é procurado."""
    if _modo_de_teste() and "GERADOR_RAIZ" not in os.environ:
        return None
    try:
        return pastas.contexto()
    except pastas.Erro:
        return None


def registrar_log(linha: str) -> None:
    """Log local sempre; no `_CONFIG/_log.txt` do servidor quando ele está montado.
    Falha no log nunca derruba a logagem."""
    try:
        registrar_local(linha)
    except OSError as e:
        print(f"não consegui gravar o log local da logagem: {e}", file=sys.stderr)
    try:
        ctx = _servidor()
        if ctx is not None:
            pastas.registrar(ctx.raiz, linha)
    except Exception as e:
        print(f"não consegui gravar a logagem no log do servidor: {e}", file=sys.stderr)


# ======================================================================================
# fila.rs — fila de logagens: um cartão por vez, no fundo. Aqui só estado e contas;
# quem executa é o `Servico`.
# ======================================================================================

ESPERANDO, RODANDO, PRONTO, FALHOU = "Esperando", "Rodando", "Pronto", "Falhou"


@dataclass
class Pedido:
    origem: str
    destinos: list[str]
    #: Pedido salvo sem este campo volta como equilibrado.
    modo: str = MODO_PADRAO
    #: Identidade do disco do cartão quando o pedido foi feito (None se a origem é uma pasta
    #: comum). Na hora de rodar, outro cartão no mesmo caminho é recusado.
    cartao_id: str | None = None
    #: Operador escolhido na tela (vai para o relatório).
    operador: str | None = None

    def para_dict(self) -> dict:
        return {
            "origem": self.origem,
            "destinos": list(self.destinos),
            "modo": self.modo,
            "cartao_id": self.cartao_id,
            "operador": self.operador,
        }

    @classmethod
    def de_dict(cls, d) -> "Pedido | None":
        """Um pedido lido do JSON; None se não tem o formato esperado."""
        if not isinstance(d, dict):
            return None
        origem, destinos = d.get("origem"), d.get("destinos")
        if not isinstance(origem, str) or not origem or not isinstance(destinos, list):
            return None
        if not all(isinstance(x, str) for x in destinos):
            return None
        cartao_id, operador = d.get("cartao_id"), d.get("operador")
        return cls(
            origem=origem,
            destinos=list(destinos),
            modo=modo_salvo(d.get("modo")),
            cartao_id=cartao_id if isinstance(cartao_id, str) and cartao_id else None,
            operador=operador if isinstance(operador, str) and operador else None,
        )


def andamento_vazio() -> dict:
    """`Andamento`: fase (`Copiando`, `Verificando`, `SegundaLeitura` ou `Midia`), pct
    (porcentagem do cartão inteiro, todas as etapas), arquivos_feitos, arquivos_total, atual."""
    return {"fase": "", "pct": 0, "arquivos_feitos": 0, "arquivos_total": 0, "atual": ""}


def nome_cartao(origem) -> str:
    return PurePath(origem).name or str(origem)


class Fila:
    """Os trabalhos, em ordem. Cada um é um `Trabalho` {id, cartao, pedido, estado}, e o estado
    é {tipo: Esperando} | {tipo: Rodando, andamento} | {tipo: Pronto, resultado} | {tipo: Falhou, erro}."""

    def __init__(self):
        self._trabalhos: list[dict] = []
        self._ultimo_id = 0

    def enfileirar(self, pedido: Pedido) -> int:
        self._ultimo_id += 1
        self._trabalhos.append({
            "id": self._ultimo_id,
            "cartao": nome_cartao(pedido.origem),
            "pedido": pedido,
            "estado": {"tipo": ESPERANDO},
        })
        return self._ultimo_id

    def _achar(self, id: int) -> dict | None:
        return next((t for t in self._trabalhos if t["id"] == id), None)

    def pegar_proximo(self) -> tuple[int, Pedido] | None:
        """O próximo da fila passa a `Rodando`. None se já há um rodando ou nada esperando."""
        if any(t["estado"]["tipo"] == RODANDO for t in self._trabalhos):
            return None
        t = next((t for t in self._trabalhos if t["estado"]["tipo"] == ESPERANDO), None)
        if t is None:
            return None
        t["estado"] = {"tipo": RODANDO, "andamento": andamento_vazio()}
        return t["id"], t["pedido"]

    def andamento(self, id: int, a: dict) -> None:
        t = self._achar(id)
        if t is not None and t["estado"]["tipo"] == RODANDO:
            t["estado"] = {"tipo": RODANDO, "andamento": a}

    def concluir(self, id: int, resultado: dict | None = None, erro: str | None = None) -> None:
        t = self._achar(id)
        if t is not None:
            t["estado"] = {"tipo": FALHOU, "erro": erro} if resultado is None else {"tipo": PRONTO, "resultado": resultado}

    def devolver(self, id: int) -> None:
        """Quem estava rodando volta a esperar (a logagem foi interrompida pelo fechamento do Orbit)."""
        t = self._achar(id)
        if t is not None and t["estado"]["tipo"] == RODANDO:
            t["estado"] = {"tipo": ESPERANDO}

    def lista(self) -> list[dict]:
        """Cópia pronta para JSON."""
        return [
            {"id": t["id"], "cartao": t["cartao"], "pedido": t["pedido"].para_dict(), "estado": json.loads(json.dumps(t["estado"]))}
            for t in self._trabalhos
        ]

    @staticmethod
    def _ativo(t: dict) -> bool:
        return t["estado"]["tipo"] in (ESPERANDO, RODANDO)

    def pendentes(self) -> list[Pedido]:
        """Pedidos ainda não terminados (para salvar e retomar depois de fechar o app)."""
        return [t["pedido"] for t in self._trabalhos if self._ativo(t)]

    def porcentagem(self) -> int | None:
        """Porcentagem do que está rodando."""
        for t in self._trabalhos:
            if t["estado"]["tipo"] == RODANDO:
                return t["estado"]["andamento"]["pct"]
        return None

    def ocupado(self, volume) -> bool:
        """Há logagem esperando ou rodando a partir deste volume (não pode ejetar)."""
        return any(self._ativo(t) and _comeca_com(t["pedido"].origem, volume) for t in self._trabalhos)

    def ocupado_como_destino(self, volume) -> bool:
        """Há logagem esperando ou rodando que grava neste volume. (Só deste porte.)"""
        return any(
            self._ativo(t) and any(_comeca_com(d, volume) for d in t["pedido"].destinos) for t in self._trabalhos
        )

    def tirar(self, id: int) -> bool:
        """Tira da lista um trabalho que já terminou (o "Ok" da tela). Quem está esperando ou
        rodando não sai. (No Rust os terminados ficavam na memória até o app fechar.)"""
        t = self._achar(id)
        if t is None or self._ativo(t):
            return False
        self._trabalhos.remove(t)
        return True


def destinos_reservados(vivos: list[Pedido], salvos: list[Pedido]) -> list[str]:
    """Destinos já tomados por pedidos vivos na fila e por pedidos salvos ainda não retomados.
    A sugestão de número de cartão pula todos eles."""
    return [d for p in list(vivos) + list(salvos) for d in p.destinos]


class Medidor:
    """Converte o progresso de cada etapa numa porcentagem única do cartão.
    Rápido e equilibrado: cópia + verificação = 100 %. Paranoico: cópia + verificação 50 %,
    releitura 25 %, mídia 25 %. Na cópia vale o contador de bytes copiados (a verificação vem
    logo atrás)."""

    def __init__(self, modo: str):
        self.paranoico = modo == PARANOICO
        self.copiado = 0

    def de_logagem(self, p: Progresso) -> dict:
        if p.fase == COPIANDO:
            self.copiado = max(self.copiado, p.bytes_feitos)
        total = float(max(p.bytes_total, 1))
        if p.fase == SEGUNDA_LEITURA:
            base, peso, frac = 0.5, 0.25, p.bytes_feitos / total
        else:
            base, peso, frac = 0.0, (0.5 if self.paranoico else 1.0), self.copiado / total
        return {
            "fase": p.fase,
            "pct": int(min((base + peso * frac) * 100.0, 100.0)),
            "arquivos_feitos": p.arquivos_feitos,
            "arquivos_total": p.arquivos_total,
            "atual": _para_tela(p.atual),
        }

    @staticmethod
    def de_midia(feitos: int, total: int, atual: str) -> dict:
        frac = 1.0 if total == 0 else feitos / total
        return {
            "fase": "Midia",
            "pct": int(75.0 + 25.0 * frac),
            "arquivos_feitos": feitos,
            "arquivos_total": total,
            "atual": _para_tela(atual),
        }


def _para_tela(s: str) -> str:
    """Texto que pode ir para JSON (nome de arquivo que não é UTF-8 válido vira `?`)."""
    return s.encode("utf-8", "replace").decode("utf-8")


# ======================================================================================
# logagem_cmd.rs — o trabalhador que roda a fila no fundo e os comandos da aba "Logar cartão"
# ======================================================================================


class _Interrompida(BaseException):
    """O Orbit está fechando: a logagem para onde está e o pedido continua salvo para retomar."""


def aviso_de_fim(cartao: str, modo: str, resultado: dict | None, erro: str | None, n_destinos: int) -> dict:
    """Título e corpo do aviso de fim de logagem: {titulo, corpo, ok}."""
    if resultado is not None:
        graves = sum(1 for p in resultado["problemas"] if p["grave"])
        if graves > 0:
            corpo = f"{graves} problema(s) grave(s): abra a aba Pastas para ver"
        else:
            corpo = f"{resultado['arquivos']} arquivos · {gb(resultado['bytes'])} · {n_destinos} destino(s)"
        # No rápido o destino não foi relido: não dizer "verificado".
        titulo = f"Cartão {cartao} copiado (destino não relido)" if modo == RAPIDO else f"Cartão {cartao} verificado"
        return {"titulo": titulo, "corpo": corpo, "ok": graves == 0}
    primeira = next((l for l in (erro or "").splitlines() if l.strip()), "")
    return {"titulo": f"Logagem parou: {cartao}", "corpo": primeira, "ok": False}


class Servico:
    """A fila viva: os trabalhos, os pedidos salvos da última vez, a thread que roda um cartão
    por vez e o aviso de cada mudança.

    `ao_mudar(estado)` recebe o mesmo dict de `fila()` a cada mudança (no máximo 5 por segundo
    durante a cópia). `ao_terminar(aviso)` recebe {titulo, corpo, ok, cartao} quando um cartão
    termina ou falha. Os dois são chamados da thread da logagem.

    `com_thread=False` (testes): nada roda sozinho; quem chama usa `processar_proximo()`.
    """

    def __init__(self, ao_mudar=None, ao_terminar=None, com_thread: bool = True):
        self.ao_mudar = ao_mudar
        self.ao_terminar = ao_terminar
        self._com_thread = com_thread
        self._fila = Fila()
        self._trava = threading.RLock()
        self._sinal = threading.Condition(self._trava)
        #: Pedidos que ficaram pela metade na última vez que o Orbit fechou (esperando "Retomar").
        self._salvos: list[Pedido] = []
        self._salvos_lidos = False
        self._trava_leitura = threading.Lock()
        self._trava_arquivo = threading.Lock()
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None
        self._ferramentas: tuple[float, Ferramentas | None] | None = None

    # ---------- pedidos salvos (retomar depois de fechar o Orbit) ----------

    def _ler_salvos(self) -> None:
        """Lê uma vez os pedidos pendentes da última sessão. Só na primeira chamada que precisa
        deles, e nunca ao ligar o Orbit: conferir os destinos toca no servidor, que pode demorar."""
        if self._salvos_lidos:
            return
        # A leitura fica fora da trava da fila: um servidor lento não pode segurar o andamento.
        with self._trava_leitura:
            if self._salvos_lidos:
                return
            try:
                bruto = json.loads(arquivo_da_fila().read_bytes().decode("utf-8"))
            except (OSError, ValueError):
                bruto = []
            pedidos = [p for p in map(Pedido.de_dict, bruto if isinstance(bruto, list) else []) if p is not None]
            # Pedido sem destino ou com destino inválido (dentro do cartão etc.) não é retomado.
            # Cartão que não está conectado agora (OrigemInvalida) continua na lista: dá para retomar depois.
            validos: list[Pedido] = []
            for p in pedidos:
                try:
                    checar_destinos(p.origem, p.destinos)
                except Erro as e:
                    if e.codigo == "DestinoInvalido":
                        continue
                except Exception:
                    pass
                validos.append(p)
            with self._trava:
                self._salvos = validos + self._salvos
                self._salvos_lidos = True

    def _salvar_pendentes(self) -> None:
        # Antes de gravar por cima, o que estava salvo tem que ter sido lido.
        self._ler_salvos()
        # Um de cada vez: o trabalhador e os comandos dividem o mesmo arquivo temporário.
        with self._trava_arquivo:
            with self._trava:
                todos = [p.para_dict() for p in self._salvos + self._fila.pendentes()]
            try:
                dados = json.dumps(todos, ensure_ascii=False, indent=2).encode("utf-8")
            except (ValueError, TypeError, UnicodeError):
                return  # se não der para serializar, não mexe no arquivo que já existe
            arq = arquivo_da_fila()
            tmp = arq.with_name(arq.name + ".tmp")
            # Grava num temporário, força para o disco e troca de uma vez: nunca fica um JSON pela metade.
            try:
                os.makedirs(arq.parent, exist_ok=True)
                with open(tmp, "wb") as f:
                    f.write(dados)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, arq)
            except OSError:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    # ---------- estado e avisos ----------

    def estado(self) -> dict:
        """O estado da fila, pronto para JSON: {trabalhos, salvos, pct}."""
        self._ler_salvos()
        with self._trava:
            return {"trabalhos": self._fila.lista(), "salvos": len(self._salvos), "pct": self._fila.porcentagem()}

    def _publicar(self) -> None:
        f = self.ao_mudar
        if f is None:
            return
        try:
            f(self.estado())
        except Exception as e:  # avisar não pode derrubar a logagem
            print(f"logagem: o aviso de andamento falhou: {e}", file=sys.stderr)

    # ---------- trabalhador ----------

    def _garantir_thread(self) -> None:
        if not self._com_thread:
            return
        with self._trava:
            if self._thread is not None and self._thread.is_alive():
                return
            self._parar.clear()
            self._thread = threading.Thread(target=self._trabalhar, name="orbit-logagem", daemon=True)
            self._thread.start()

    def _trabalhar(self) -> None:
        while True:
            with self._sinal:
                while True:
                    if self._parar.is_set():
                        return
                    proximo = self._fila.pegar_proximo()
                    if proximo is not None:
                        break
                    self._sinal.wait()
            if not self._rodar_trabalho(*proximo):
                return

    def processar_proximo(self) -> bool:
        """Roda o próximo cartão da fila aqui mesmo, até o fim (testes, sem thread).
        Devolve False se não havia nada esperando."""
        with self._trava:
            proximo = self._fila.pegar_proximo()
        if proximo is None:
            return False
        self._rodar_trabalho(*proximo)
        return True

    def _rodar_trabalho(self, id: int, pedido: Pedido) -> bool:
        """Um cartão, do começo ao fim. Devolve False se foi interrompido pelo fechamento do Orbit."""
        self._publicar()
        acordado = _manter_acordado()
        resultado: dict | None = None
        erro: str | None = None
        try:
            resultado = self._executar(id, pedido)
        except _Interrompida:
            # O pedido continua no JSON: na próxima abertura a tela oferece retomar.
            with self._trava:
                self._fila.devolver(id)
            return False
        except pastas.Erro as e:
            erro = str(e)
        except Exception as e:
            # Uma falha inesperada dentro da logagem vira "Falhou" e a fila segue (o cartão só é lido).
            erro = f"Erro interno na logagem (o cartão não foi alterado).\n\n{type(e).__name__}: {e}"
        finally:
            _soltar_acordado(acordado)
        if erro is not None:
            registrar_log(f"ERRO ao logar {pedido.origem} -> {' + '.join(pedido.destinos)}: {erro}")
        with self._trava:
            self._fila.concluir(id, resultado, erro)
        self._salvar_pendentes()
        self._publicar()
        # Avisar não pode derrubar o trabalhador: o resultado já está na fila.
        if self.ao_terminar is not None:
            try:
                aviso = aviso_de_fim(nome_cartao(pedido.origem), pedido.modo, resultado, erro, len(pedido.destinos))
                self.ao_terminar({**aviso, "cartao": nome_cartao(pedido.origem), "id": id})
            except Exception as e:
                print(f"logagem: o aviso de fim falhou: {e}", file=sys.stderr)
        return True

    def _executar(self, id: int, pedido: Pedido) -> dict:
        inicio = time.monotonic()
        modo = modo_salvo(pedido.modo)
        # Modo paranoico: procurar o ffmpeg antes de copiar (a primeira execução pode demorar).
        # Sem ffmpeg a logagem NÃO para: faz a segunda leitura do cartão e registra, no resultado
        # e no relatório, que a checagem de mídia ficou de fora. (No Gerador, com o ffmpeg dentro
        # do app, a falta dele recusava o pedido.)
        ferr = self._localizar_ferramentas() if modo == PARANOICO else None
        # Pedido que esperou na fila ou foi retomado: o cartão no leitor tem que ser o mesmo.
        if cartao_trocado(pedido.cartao_id, id_do_volume(pedido.origem)):
            raise Erro("CartaoTrocado", pedido.origem)
        plano = planejar(pedido.origem)
        ultimo = 0.0

        def andar(a: dict) -> None:
            nonlocal ultimo
            if self._parar.is_set():
                raise _Interrompida()
            agora = time.monotonic()
            if agora - ultimo < 0.2:
                return
            ultimo = agora
            with self._trava:
                self._fila.andamento(id, a)
            self._publicar()

        medidor = Medidor(modo)
        r = logar_com(plano, pedido.destinos, opcoes_do_modo(modo), lambda p: andar(medidor.de_logagem(p)))

        quando = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        problemas: list[dict] = []
        miniaturas: list[str] = []
        midia_checada = True
        if modo == PARANOICO and ferr is None:
            midia_checada = False
            problemas.append(_problema(
                "(checagem de mídia)",
                "o ffmpeg não foi encontrado neste computador: os vídeos NÃO foram decodificados e as "
                "fotos NÃO foram abertas. A cópia foi conferida por hash e o cartão foi lido duas vezes.",
                True,
            ))
        elif ferr is not None:
            base = Path(pedido.destinos[0])
            problemas = checar_midia(ferr, base, plano.itens, lambda feitos, total, atual: andar(Medidor.de_midia(feitos, total, atual)))
            # A cópia já está verificada: falha nas miniaturas vira problema grave na lista, não derruba o trabalho.
            folhas: list[Path] = []
            try:
                folhas = folha_miniaturas(ferr, base, plano.itens, base / PASTA_MHL, quando)
            except Exception as e:
                problemas.append(_problema("(folha de miniaturas)", str(e), True))
            miniaturas = [str(m) for m in folhas]
            for d in pedido.destinos[1:]:
                for m in folhas:
                    alvo = Path(d) / PASTA_MHL / m.name
                    try:
                        _copiar_sem_sobrescrever(m, alvo)
                    except OSError as e:
                        problemas.append(_problema(
                            "(folha de miniaturas)", f"Não consegui copiar as miniaturas para {alvo}: {_motivo_os(e)}", True,
                        ))

        resumo = Resumo(
            cartao=nome_cartao(pedido.origem),
            origem=pedido.origem,
            destinos=list(pedido.destinos),
            modo=modo,
            operador=pedido.operador,
            arquivos=r.arquivos,
            bytes=r.bytes,
            copiados=r.copiados,
            ja_logados=r.ja_logados,
            segundos=time.monotonic() - inicio,
            problemas=problemas,
            midia_checada=midia_checada,
        )
        texto = texto_do_relatorio(resumo, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        # A cópia já está verificada: não conseguir gravar o relatório vira problema na lista, não "Falhou".
        sem_relatorio: list[dict] = []
        for d in pedido.destinos:
            try:
                gravar_relatorio(d, texto, quando)
            except Exception as e:
                sem_relatorio.append(_problema("(relatório)", str(e), True))
        registrar_log(linha_log(resumo))
        for p in sem_relatorio:
            registrar_log(f"AVISO ao logar {pedido.origem}: relatório não gravado: {p['motivo']}")
        return {
            "arquivos": r.arquivos,
            "bytes": r.bytes,
            "copiados": r.copiados,
            "ja_logados": r.ja_logados,
            "segundos": resumo.segundos,
            "destinos": list(pedido.destinos),
            "problemas": [{"arquivo": _para_tela(p["arquivo"]), "motivo": _para_tela(p["motivo"]), "grave": p["grave"]} for p in problemas + sem_relatorio],
            "miniaturas": miniaturas,
        }

    def _localizar_ferramentas(self) -> Ferramentas | None:
        """ffmpeg/ffprobe/sips, lembrados por 10 minutos (procurar roda cada um com `-version`)."""
        agora = time.monotonic()
        with self._trava:
            guardado = self._ferramentas
        if guardado is not None and agora - guardado[0] < 600:
            return guardado[1]
        try:
            f = localizar_ferramentas()
        except Exception:
            f = None
        with self._trava:
            self._ferramentas = (agora, f)
        return f

    # ---------- comandos (o que a tela chama) ----------

    def sugerir(self, projeto: str, tipo: str, dia: str | None = None, operador: str | None = None, hoje: str | None = None) -> dict:
        """`Sugestao`: {tem_brutos, dias, dia, operadores, card, final_}. `hoje` (`dd.mm`) só os testes passam."""
        self._ler_salvos()
        # Cartões na fila e pedidos salvos (ainda sem retomar) também seguram o número.
        with self._trava:
            reservados = {PurePath(d).parts for d in destinos_reservados(self._fila.pendentes(), self._salvos)}
        proj = Path(projeto)
        _tipo(tipo)
        hoje = hoje or datetime.now().strftime("%d.%m")
        ds = dias(proj, tipo)
        d = pastas._apara(dia or "") or sugerir_dia(ds, hoje)
        ops = operadores(proj, tipo, d)
        card = final = None
        op = pastas.sanitiza(operador or "")
        if op:
            provisorio = caminho_final(proj, tipo, d, op, "CARD 0")
            dir_op = provisorio.parent
            c = proximo_card(dir_op)
            # Cartão já na fila para essa pasta: pula o número.
            while (dir_op / c).parts in reservados:
                c = proximo_card_apos(c)
            final = str(dir_op / c)
            card = c
        return {
            "tem_brutos": os.path.isdir(proj / BRUTOS),
            "dias": ds,
            "dia": d,
            "operadores": ops,
            "card": card,
            "final_": final,
        }

    def logar(self, origem: str, destinos: list[str], modo: str | None = None, operador: str | None = None) -> int:
        """Põe o cartão na fila e devolve o número do trabalho. A cópia roda no fundo."""
        if modo is None or modo == "":
            modo = MODO_PADRAO
        if modo not in MODOS:
            raise Erro("ModoInvalido", str(modo))
        origem = str(origem or "")
        destinos = [str(d) for d in (destinos or [])]
        if not origem:
            raise Erro("OrigemInvalida", origem)
        checar_destinos(origem, destinos)
        self._ler_salvos()
        op = pastas._apara(operador or "") or None
        pedido = Pedido(origem=origem, destinos=destinos, modo=modo, cartao_id=id_do_volume(origem), operador=op)
        with self._sinal:
            id = self._fila.enfileirar(pedido)
            self._sinal.notify_all()
        self._salvar_pendentes()
        self._garantir_thread()
        self._publicar()
        return id

    def retomar(self) -> int:
        """Põe na fila os pedidos que ficaram pela metade na última sessão. Devolve quantos."""
        self._ler_salvos()
        with self._sinal:
            salvos, self._salvos = self._salvos, []
            for p in salvos:
                self._fila.enfileirar(p)
            self._sinal.notify_all()
        self._salvar_pendentes()
        if salvos:
            self._garantir_thread()
        self._publicar()
        return len(salvos)

    def descartar(self) -> None:
        """Esquece os pedidos pela metade da última sessão. Nada é apagado nos destinos: o que
        já foi verificado fica, e os `.parcial` só somem numa próxima logagem para a mesma pasta."""
        self._ler_salvos()
        with self._trava:
            self._salvos = []
        self._salvar_pendentes()
        self._publicar()

    def tirar(self, id: int) -> bool:
        """O "Ok" da tela: tira da fila um trabalho que já terminou."""
        with self._trava:
            saiu = self._fila.tirar(int(id))
        if saiu:
            self._publicar()
        return saiu

    def ejetar(self, caminho: str) -> None:
        """Ejeta o disco de `caminho`. Recusa enquanto houver logagem usando o volume."""
        volume = volume_de(caminho)
        if volume is None:
            raise Erro("Ejetar", str(caminho), "não é um disco externo")
        with self._trava:
            if self._fila.ocupado(volume):
                raise Erro("Ejetar", str(volume), "ainda há logagem usando este cartão")
            if self._fila.ocupado_como_destino(volume):
                raise Erro("Ejetar", str(volume), "ainda há logagem gravando neste disco")
        ejetar_volume(volume)

    def ferramentas(self) -> dict:
        """O que o modo paranoico tem para trabalhar neste computador: {ffmpeg, ffprobe, sips}."""
        f = self._localizar_ferramentas()
        return {"ffmpeg": f is not None, "ffprobe": bool(f and f.ffprobe), "sips": bool(f and f.sips)}

    def encerrar(self, espera: float = 5.0) -> None:
        """O Orbit está fechando: a logagem em andamento para no próximo bloco e o pedido fica
        salvo para "Retomar". Espera a thread por até `espera` segundos."""
        self._parar.set()
        with self._sinal:
            self._sinal.notify_all()
        t = self._thread
        if t is not None and t is not threading.current_thread() and espera > 0:
            t.join(espera)


def projetos() -> list[dict]:
    """Projetos (pastas com `02_BRUTOS`) no servidor (ano atual) e nos discos externos que não
    são cartão. Cada um é um `ProjetoAchado` {caminho, nome, onde, servidor}."""

    def achado(p: Path, base: Path, servidor: bool) -> dict:
        try:
            pai = " › ".join(p.parent.relative_to(base).parts)
        except ValueError:
            pai = ""
        return {"caminho": str(p), "nome": p.name, "onde": f"Servidor › {pai}" if servidor else pai, "servidor": servidor}

    v: list[dict] = []
    ctx = _servidor()
    if ctx is not None:
        ano = ctx.pasta_ano()
        v.extend(achado(p, ano, True) for p in achar_projetos(ano, 6, em_paralelo=True))
    raiz = Path(_raiz_volumes())
    for vol in volumes():
        if not vol["cartao"]:
            v.extend(achado(p, raiz, False) for p in achar_projetos(vol["caminho"], 4))
    return v


def espelhar_caminho(caminho_final_: str, alvo: str, alvo_e_projeto: bool) -> str | None:
    """Onde o mesmo cartão fica num segundo destino: outro disco (`alvo` = o volume) ou outro
    projeto (`alvo` = a pasta do projeto). None quando não dá para repetir o caminho."""
    r = espelhar_em_projeto(caminho_final_, alvo) if alvo_e_projeto else espelhar_em_disco(caminho_final_, alvo)
    return str(r) if r is not None else None


def previa_de(origem: str, destinos: list[str]) -> dict:
    """`PreviaLogagem`: {arquivos, bytes, destinos: [{caminho, livre, precisa, cabe, ja_tem_arquivos}]}.
    Não cria nada. `precisa` já soma os destinos anteriores que ficam no mesmo disco."""
    plano = planejar(origem)
    caminhos = [Path(d) for d in destinos]
    checar_destinos(origem, caminhos)
    out = []
    for d, precisa in zip(caminhos, necessidades(plano, caminhos)):
        livre = espaco_livre(d)
        try:
            with os.scandir(d) as varredura:
                ja_tem = next(varredura, None) is not None
        except OSError:
            ja_tem = False
        out.append({
            "caminho": str(d),
            "livre": livre,
            "precisa": precisa,
            "cabe": livre is None or livre >= precisa,
            "ja_tem_arquivos": ja_tem,
        })
    return {"arquivos": len(plano.itens), "bytes": plano.bytes, "destinos": out}


# ---------- o serviço do Orbit e as funções que a interface chama (uma por ação) ----------

_servico: Servico | None = None
_trava_servico = threading.Lock()


def servico() -> Servico:
    """O serviço único do Orbit (criado na primeira chamada)."""
    global _servico
    with _trava_servico:
        if _servico is None:
            _servico = Servico()
        return _servico


def iniciar(ao_mudar=None, ao_terminar=None) -> None:
    """Chamar quando o bot liga: guarda os avisos. Não lê disco nem começa nada sozinho: os
    pedidos que ficaram pela metade aparecem na tela, que oferece "Retomar" ou "Descartar"."""
    s = servico()
    s.ao_mudar = ao_mudar
    s.ao_terminar = ao_terminar


def encerrar(espera: float = 5.0) -> None:
    """Chamar quando o bot encerra: para a logagem em andamento sem perder o pedido."""
    with _trava_servico:
        s = _servico
    if s is not None:
        s.encerrar(espera)


def listar_volumes() -> list[dict]:
    """Discos externos montados (cartões primeiro): [{caminho, nome, cartao, gravavel, total, livre}]."""
    return volumes()


def listar_projetos() -> list[dict]:
    """Projetos com `02_BRUTOS` no servidor e nos discos: [{caminho, nome, onde, servidor}]."""
    return projetos()


def sugerir(projeto: str, tipo: str, dia: str | None = None, operador: str | None = None) -> dict:
    """Dia, operadores e `CARD <n>` sugeridos: {tem_brutos, dias, dia, operadores, card, final_}."""
    return servico().sugerir(projeto, tipo, dia, operador)


def espelhar(caminho_final: str, alvo: str, alvo_e_projeto: bool) -> str | None:
    """O caminho do segundo destino (ou None se não dá para repetir)."""
    return espelhar_caminho(caminho_final, alvo, alvo_e_projeto)


def previa(origem: str, destinos: list[str]) -> dict:
    """O que vai ser copiado e se cabe: {arquivos, bytes, destinos: [...]}."""
    return previa_de(origem, destinos)


def logar(origem: str, destinos: list[str], modo: str | None = None, operador: str | None = None) -> int:
    """Põe o cartão na fila; devolve o número do trabalho."""
    return servico().logar(origem, destinos, modo, operador)


def fila() -> dict:
    """Estado da fila: {trabalhos, salvos, pct}."""
    return servico().estado()


def retomar() -> int:
    """Retoma os pedidos que ficaram pela metade; devolve quantos."""
    return servico().retomar()


def descartar() -> None:
    """Esquece os pedidos que ficaram pela metade."""
    servico().descartar()


def tirar(id: int) -> bool:
    """Tira da fila um trabalho terminado (o "Ok")."""
    return servico().tirar(id)


def ejetar(caminho: str) -> None:
    """Ejeta o cartão (recusado enquanto houver logagem usando o volume)."""
    servico().ejetar(caminho)


def ferramentas() -> dict:
    """{ffmpeg, ffprobe, sips}: o que o modo paranoico vai conseguir conferir neste computador."""
    return servico().ferramentas()
