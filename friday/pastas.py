"""Criar pastas: a estrutura padrão de projeto no servidor (ou numa pasta livre do SSD).

Porte fiel, em Python, do núcleo em Rust do app "Gerador de Pastas" (parte "Criar pastas"):
`core/mod.rs` (Contexto), `nomes.rs`, `arvore.rs`, `criar.rs`, `template.rs`, `raiz.rs`,
`log.rs`, `erro.rs` e a cola de `comandos.rs`. As regras são as do motor antigo
(`gerador_pastas.sh`): nada é sobrescrito nem apagado, nunca.

Módulo sozinho de propósito (só a biblioteca padrão + PyYAML): não importa nada do resto
do `friday`, para poder ser testado isolado (`tests/test_pastas.py`).

Duas camadas:

* núcleo: recebe um `Contexto` explícito (onde e quando), igual ao Rust. É o que os
  testes exercitam: `listar_nivel`, `nova_pasta_em`, `criar_projeto`, `previa_de`...
* comandos: o que a interface chama (`listar`, `indice`, `nova_pasta`, `templates`,
  `previa`, `criar`, `escolha_de_caminho`, `sanitizar`). Devolvem dicts/listas simples,
  prontos para JSON, com as mesmas chaves do contrato `api.ts` do Gerador.
  Todas aceitam `ctx=` para os testes fixarem a data e a raiz (ver `_servidor`).
"""

from __future__ import annotations

import math
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path, PurePath
from typing import Callable

import yaml

__all__ = [
    "Erro",
    "Contexto",
    "descobrir_raiz",
    "listar",
    "indice",
    "nova_pasta",
    "templates",
    "previa",
    "criar",
    "escolha_de_caminho",
    "caminho",
    "sanitizar",
]


# ======================================================================================
# erro.rs — erros com as mesmas mensagens do motor antigo, para a equipe reconhecer
# ======================================================================================

_MENSAGENS: dict[str, Callable[..., str]] = {
    "PastaLivreSumiu": lambda p: (
        f"A pasta escolhida não está mais disponível:\n\n{p}\n\nConfira se o SSD está conectado."
    ),
    "RaizNaoEncontrada": lambda: (
        "Não encontrei a pasta CLIENTES do servidor.\n\nConecte-se ao servidor pelo Finder "
        "(Ir > Conectar ao servidor), ou escolha uma pasta no SSD para criar fora do servidor."
    ),
    "LocalInvalido": lambda l: f"Local inválido: {l}",
    "SemCliente": lambda: "Escolha um cliente antes de criar o projeto.",
    "NomeVazio": lambda: "O nome ficou vazio.",
    "ProjetoVazio": lambda: "O nome do projeto ficou vazio. Nada foi criado.",
    "JaExiste": lambda p: (
        f"Já existe uma pasta com esse nome (ou muito parecido):\n\n{p}\n\n"
        "Nada foi criado, para não sobrescrever nada."
    ),
    "SemPermissao": lambda p: (
        f"Não consegui criar a pasta em:\n\n{p}\n\nVocê pode não ter permissão de escrita "
        "nessa pasta do servidor. Fale com quem administra o QNAP."
    ),
    "Incompleta": lambda p: (
        f"ATENÇÃO: a estrutura ficou INCOMPLETA em:\n\n{p}\n\nAlgumas pastas não puderam "
        "ser criadas. Verifique a conexão com o servidor."
    ),
    # Template inválido: (nome do arquivo, problema).
    "Template": lambda arq, msg: (
        f'O template "{arq}" tem um erro e não foi usado:\n\n{msg}\n\nNada foi criado. '
        "Avise quem cuida dos templates em CLIENTES/_CONFIG/templates."
    ),
    "TemplateNaoEncontrado": lambda id: f'Não encontrei o template "{id}".',
    # Pasta escolhida à mão fora de `CLIENTES/<ANO>`.
    "ForaDoAno": lambda p, ano: (
        f"Essa pasta fica fora de JOBS › CLIENTES › {ano}:\n\n{p}\n\n"
        "Escolha uma pasta dentro do ano atual."
    ),
    # Pasta escolhida à mão que já é (ou fica dentro de) um projeto.
    "DentroDeProjeto": lambda l: (
        f'"{str(l).replace("/", " › ")}" já é um projeto. Escolha a pasta onde o projeto '
        "novo deve ficar, não uma pasta de projeto."
    ),
}


class Erro(Exception):
    """Erro do gerador. `str(erro)` é a mensagem para o usuário (a mesma do `Display` do Rust).

    `codigo` é o nome da variante no Rust (`JaExiste`, `SemCliente`...) e `dados` são os
    valores que ela carrega (caminho, local, nome do arquivo...).
    """

    def __init__(self, codigo: str, *dados):
        if codigo not in _MENSAGENS:
            raise ValueError(f"código de erro desconhecido: {codigo}")
        self.codigo = codigo
        self.dados = dados
        super().__init__(_MENSAGENS[codigo](*dados))


# ======================================================================================
# mod.rs — Contexto: onde e quando o gerador está operando
# ======================================================================================


@dataclass
class Contexto:
    """Onde e quando o gerador está operando. Os testes montam um contexto falso
    (pasta temporária e mês fixo); o app usa `Contexto.agora`."""

    #: `<SERVIDOR>/CLIENTES`
    raiz: Path
    #: Ano corrente, ex. 2026.
    ano: int
    #: Mês corrente no formato das pastas, ex. `11_2026`.
    mes_atual: str
    #: Data de hoje `AAAA-MM-DD`, usada no STATUS.txt.
    hoje: str
    #: Modo pasta livre (SSD, sem servidor): os locais são relativos a esta pasta em vez
    #: de `CLIENTES/<ANO>`.
    livre: Path | None = None

    def __post_init__(self):
        self.raiz = Path(self.raiz)
        if self.livre is not None:
            self.livre = Path(self.livre)

    @classmethod
    def agora(cls, raiz) -> "Contexto":
        d = datetime.now()
        return cls(
            raiz=Path(raiz),
            ano=d.year,
            mes_atual=f"{d.month:02d}_{d.year}",
            hoje=d.strftime("%Y-%m-%d"),
            livre=None,
        )

    @classmethod
    def em_pasta_livre(cls, raiz, base) -> "Contexto":
        """Contexto para criar fora do servidor, com os locais relativos a `base`.
        `raiz` só serve para achar templates (`_CONFIG`); sem servidor, vale o padrão embutido.
        (No Rust é `Contexto::livre`.)"""
        return replace(cls.agora(raiz), livre=Path(base))

    def pasta_ano(self) -> Path:
        """`CLIENTES/<ANO>` (ou a pasta livre)."""
        if self.livre is not None:
            return self.livre
        return self.raiz / str(self.ano)

    def dir(self, local: str) -> Path:
        """Caminho absoluto de um local relativo ao ano (`ITAU/1534 Fee Mensal/11_2026`)."""
        p = self.pasta_ano()
        for parte in local.split("/"):
            if parte:
                p = p / parte
        return p


# ======================================================================================
# nomes.rs — regras de nome: sanitização, comparação tolerante e formatos
# ======================================================================================

# Espaço em branco como o Rust entende (`char::is_whitespace`, propriedade White_Space).
# O `str.isspace()` do Python inclui a mais os separadores U+001C..U+001F.
_ESPACOS = (
    "\t\n\x0b\x0c\r \x85\xa0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000"
)
_DIGITOS = "0123456789"


def _apara(s: str) -> str:
    """`str::trim` do Rust."""
    return s.strip(_ESPACOS)


def nfc(s: str) -> str:
    """Acentos podem vir em NFC ou NFD (o macOS grava NFD em alguns casos); padroniza em NFC."""
    return unicodedata.normalize("NFC", s)


def sanitiza(bruto: str) -> str:
    """Regra 3: tira espaços das pontas, `/` e `:` viram `-`, espaços viram `_`,
    junta `_` repetidos, tira `_` das pontas e deixa MAIÚSCULO preservando acentos."""
    s = nfc(bruto)
    out: list[str] = []
    sublinhado = False
    for c in _apara(s):
        if c in "/:":
            c = "-"
        elif c in _ESPACOS:
            c = "_"
        if c == "_":
            if not sublinhado:
                out.append("_")
            sublinhado = True
        else:
            sublinhado = False
            out.append(c)
    return "".join(out).strip("_").upper()


def chave(s: str) -> str:
    """Regra 4: chave de comparação "parecido". Ignora maiúsculas, espaço x underscore
    e acentos (`EPISODIO_1` = `EPISÓDIO_1`, `MINUTO IAGENTE` = `minuto_iagente`)."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", s) if not unicodedata.category(c).startswith("M")
    )
    up = sem_acento.upper()
    out: list[str] = []
    sep = False
    for c in up.strip(_ESPACOS + "_"):
        if c in _ESPACOS or c == "_":
            sep = True
        else:
            if sep:
                out.append("_")
            sep = False
            out.append(c)
    return "".join(out)


def mes(nome: str) -> int | None:
    """Pasta de mês no formato `MM_AAAA`. Devolve a chave de ordenação `AAAAMM`."""
    if len(nome) == 7 and nome[2] == "_" and all(c in _DIGITOS for i, c in enumerate(nome) if i != 2):
        return int(nome[3:7]) * 100 + int(nome[0:2])
    return None


def migalha(local: str, ano: int) -> str:
    """Texto do local para o usuário: `ITAU › 1534 Fee Mensal › 11_2026`."""
    if not local:
        return f"CLIENTES {ano}"
    return local.replace("/", " › ")


def valida_local(local: str) -> None:
    """Recusa locais que sobem de nível ou têm partes vazias."""
    if not local:
        return
    ruim = (
        local.startswith("/")
        or "\\" in local
        or any(p in ("", ".", "..") for p in local.split("/"))
    )
    if ruim:
        raise Erro("LocalInvalido", local)


def nome_status(cliente: str, projeto: str) -> str:
    """Nome para o STATUS.txt: `CLIENTE_PROJETO`, sem repetir o cliente quando o projeto
    já começa com ele (`ITAU` + `ITAU_PRIORIZACAO` → `ITAU_PRIORIZACAO`). Ignora acento."""
    c, p = chave(cliente), chave(projeto)
    if p == c or p.startswith(f"{c}_"):
        return projeto
    return f"{cliente}_{projeto}"


# ======================================================================================
# arvore.rs — navegação no servidor: o que listar em cada nível (regras 2, 5, 6, 7, 8 e 9)
# ======================================================================================


def _eh_dir(p) -> bool:
    """`Path::is_dir` do Rust: segue links e qualquer erro vira falso."""
    return os.path.isdir(p)


def filhos(dir) -> list[str]:
    """Subpastas diretas (só o nome, em NFC), sem as ocultas."""
    out: list[str] = []
    try:
        varredura = os.scandir(dir)
    except (OSError, ValueError):
        return out
    with varredura:
        while True:
            try:
                e = next(varredura)
            except StopIteration:
                break
            except OSError:
                break
            try:
                # Como o `file_type()` do Rust: link para pasta não conta como pasta.
                if not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            n = e.name
            try:
                n.encode("utf-8")
            except UnicodeEncodeError:
                continue  # nome que não é UTF-8 válido
            if n.startswith("."):
                continue
            out.append(nfc(n))
    return out


def achar_filho(dir, nome: str) -> str | None:
    """Nome real de uma subpasta, tolerando diferença de codificação de acento."""
    alvo = nfc(nome)
    for f in filhos(dir):
        if f == alvo:
            return f
    return None


def achar_parecido(dir, nome: str) -> str | None:
    """Regra 4: subpasta "equivalente" (ignora maiúsculas, espaço x underscore e acentos)."""
    alvo = chave(nome)
    for f in filhos(dir):
        if chave(f) == alvo:
            return f
    return None


_TIPOS_DE_PROJETO = ("PROJETO", "PROJETOS", "RENDER", "ARQUIVOS", "BRUTO", "BRUTOS", "AUDIO", "OUT", "ASSETS")


def _eh_pasta_de_projeto(nome: str) -> bool:
    """Nome de pasta típico de projeto: `RENDER`, `02_BRUTOS`, `01 PROJETO`, `Audio`..."""
    up = nome.upper()
    resto = up.lstrip(_DIGITOS)
    if len(resto) < len(up) and resto[:1] in (".", "_", " ", "-"):
        resto = resto[1:]
    return resto in _TIPOS_DE_PROJETO


def ja_e_projeto(dir) -> bool:
    """Regra 5: a pasta já é um projeto (tem 2+ pastas típicas de projeto dentro)."""
    return sum(1 for n in filhos(dir) if _eh_pasta_de_projeto(n)) >= 2


def _auxiliar(nome: str) -> bool:
    return nome.startswith(("_", "@"))


def navegaveis(dir) -> list[str]:
    """Regra 6 + 5: subpastas onde faz sentido entrar. Esconde as auxiliares (`_ @ .`)
    e as que já são projetos."""
    dir = Path(dir)
    return [n for n in filhos(dir) if not _auxiliar(n) and not ja_e_projeto(dir / n)]


def _alfabetica(nome: str):
    """Ordem alfabética sem diferenciar maiúsculas/acentos (desempate pelo nome exato)."""
    return (chave(nome), nome)


def ordenar(nomes: list[str]) -> None:
    """Regra 2: meses (`MM_AAAA`) primeiro, do mais recente para o mais antigo; o resto em
    ordem alfabética. Ordena a própria lista, como no Rust."""

    def k(n: str):
        m = mes(n)
        if m is not None:
            return (0, -m, "", "")
        return (1, 0, chave(n), n)

    nomes.sort(key=k)


def sugestoes(ctx: Contexto, local: str) -> list[str]:
    """Regra 8: dentro de uma pasta de mês, os grupos do mês anterior que ainda não existem
    neste mês."""
    if "/" not in local:
        return []
    pai, mes_nome = local.rsplit("/", 1)
    atual = mes(mes_nome)
    if atual is None:
        return []
    anterior: tuple[int, str] | None = None
    for n in filhos(ctx.dir(pai)):
        k = mes(n)
        # `max_by_key` do Rust fica com o último entre os iguais.
        if k is not None and k < atual and (anterior is None or k >= anterior[0]):
            anterior = (k, n)
    if anterior is None:
        return []
    aqui = ctx.dir(local)
    out = [g for g in navegaveis(ctx.dir(pai) / anterior[1]) if achar_parecido(aqui, g) is None]
    out.sort(key=_alfabetica)
    return out


def _item(nome: str, tipo: str) -> dict:
    # tipo: "pasta" (existe no disco) ou "sugestao" (grupo do mês anterior, regra 8).
    return {"nome": nome, "tipo": tipo}


def listar_nivel(ctx: Contexto, local: str) -> dict:
    """Monta um nível (`Nivel` do api.ts). `local` vazio = lista de clientes do ano (regra 1).
    (No Rust é `arvore::listar`.)"""
    valida_local(local)
    if not local:
        clientes = [n for n in filhos(ctx.pasta_ano()) if not _auxiliar(n)]
        clientes.sort(key=_alfabetica)
        return {
            "local": "",
            "migalha": migalha("", ctx.ano),
            # Falso na lista de clientes: precisa escolher um cliente antes de criar.
            "pode_criar_aqui": False,
            "atalho_mes": None,
            "itens": [_item(n, "pasta") for n in clientes],
        }
    dir = ctx.dir(local)
    todos = filhos(dir)
    # Regra 9: há pastas de mês aqui e a do mês atual ainda não existe.
    tem_mes = any(mes(n) is not None for n in todos)
    atalho_mes = ctx.mes_atual if tem_mes and achar_filho(dir, ctx.mes_atual) is None else None

    itens = [_item(n, "sugestao") for n in sugestoes(ctx, local)]
    pastas = navegaveis(dir)
    ordenar(pastas)
    itens.extend(_item(n, "pasta") for n in pastas)
    return {
        "local": local,
        "migalha": migalha(local, ctx.ano),
        "pode_criar_aqui": True,
        "atalho_mes": atalho_mes,
        "itens": itens,
    }


def nova_pasta_em(ctx: Contexto, local: str, nome: str) -> str:
    """"Nova subpasta…" / "Novo cliente…": sanitiza e, se já existe uma equivalente, entra nela.
    A pasta NÃO é criada agora: só nasce no disco junto com o projeto. Devolve o novo local.
    (No Rust é `arvore::nova_pasta`.)"""
    valida_local(local)
    nome = sanitiza(nome)
    if not nome:
        raise Erro("NomeVazio")
    real = achar_parecido(ctx.dir(local), nome) or nome
    return real if not local else f"{local}/{real}"


_SEM_LIBC = object()
_libc = None  # None = ainda não tentou carregar; False = não deu


def _realpath_do_mac(p: str):
    """`realpath(3)` do macOS, que é o que o `fs::canonicalize` do Rust chama. Além de resolver
    links e `..`, devolve cada nome como está gravado no disco (maiúsculas e acentos), coisa
    que o `os.path.realpath` do Python não faz. `_SEM_LIBC` se não der para chamar."""
    global _libc
    if _libc is None:
        try:
            import ctypes

            libc = ctypes.CDLL(None)
            libc.realpath.restype = ctypes.c_void_p
            libc.realpath.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
            libc.free.restype = None
            libc.free.argtypes = [ctypes.c_void_p]
            _libc = (ctypes, libc)
        except Exception:
            _libc = False
    if not _libc:
        return _SEM_LIBC
    ctypes, libc = _libc
    bruto = os.fsencode(p)
    if b"\0" in bruto:
        return None
    r = libc.realpath(bruto, None)
    if not r:
        return None
    try:
        return os.fsdecode(ctypes.string_at(r))
    finally:
        libc.free(r)


def _canonico(p) -> str | None:
    """`fs::canonicalize`: resolve links e `..`; falha (None) se o caminho não existe."""
    if sys.platform == "darwin":
        r = _realpath_do_mac(os.fspath(p))
        if r is not _SEM_LIBC:
            return r
    try:
        return os.path.realpath(p, strict=True)
    except (OSError, ValueError):
        return None


def local_de_caminho(ctx: Contexto, caminho) -> str:
    """Pasta escolhida à mão (diálogo do Finder) → local relativo ao ano.
    Recusa o que estiver fora de `CLIENTES/<ANO>` e o que for (ou estiver dentro de) um projeto."""
    ano = ctx.pasta_ano()
    # Resolve links e `..` dos dois lados antes de comparar.
    ano_real = Path(_canonico(ano) or ano)
    real = PurePath(_canonico(caminho) or caminho)
    base = ano_real.parts
    if real.parts[: len(base)] != base:
        raise Erro("ForaDoAno", caminho, ctx.ano)
    partes: list[str] = []
    for p in real.parts[len(base):]:
        try:
            p.encode("utf-8")
        except UnicodeEncodeError:
            raise Erro("ForaDoAno", caminho, ctx.ano) from None
        partes.append(nfc(p))
    atual = ano_real
    for i, p in enumerate(partes):
        atual = atual / p
        if ja_e_projeto(atual):
            raise Erro("DentroDeProjeto", "/".join(partes[: i + 1]))
    local = "/".join(partes)
    valida_local(local)
    return local


def indice_do_ano(ctx: Contexto, max_prof: int) -> list[dict]:
    """Índice do ano para a busca "pula direto para qualquer nível" (lista de `Entrada`).
    Desce pelas pastas navegáveis até `max_prof` níveis; projetos entram no índice mas não
    são abertos. Cada cliente é varrido numa thread (o custo é a latência do SMB, não CPU).
    (No Rust é `arvore::indice`.)"""

    def descer(dir: Path, local: str, prof: int, out: list[dict]) -> None:
        if prof >= max_prof:
            return
        for nome in filhos(dir):
            if _auxiliar(nome):
                continue
            d = dir / nome
            l = f"{local}/{nome}"
            # Já é um projeto: aparece na busca, mas não dá para entrar nem criar dentro.
            projeto = ja_e_projeto(d)
            out.append({"local": l, "nome": nome, "projeto": projeto})
            if not projeto:
                descer(d, l, prof + 1, out)

    ano = ctx.pasta_ano()
    clientes = [n for n in filhos(ano) if not _auxiliar(n)]

    def varrer(c: str) -> list[dict]:
        try:
            v = [{"local": c, "nome": c, "projeto": False}]
            descer(ano / c, c, 1, v)
            return v
        except Exception:
            return []  # como o `unwrap_or_default` da thread que falhou

    out: list[dict] = []
    if clientes:
        with ThreadPoolExecutor(max_workers=min(32, len(clientes))) as tarefas:
            for v in tarefas.map(varrer, clientes):
                out.extend(v)
    out.sort(key=lambda e: e["local"])
    return out


# ======================================================================================
# template.rs — templates de estrutura em YAML (`CLIENTES/_CONFIG/templates/*.yaml`)
# ======================================================================================

#: Cópia embutida do padrão (`config-exemplo/_CONFIG/templates/padrao.yaml` do Gerador):
#: usada se o servidor não tiver o arquivo ou ele estiver quebrado.
PADRAO_EMBUTIDO = """\
# Template padrão MovID — estrutura de projeto de vídeo.
# Fica no servidor em CLIENTES/_CONFIG/templates/padrao.yaml.
# Editar aqui muda a estrutura nas 6 máquinas, sem reinstalar nada.
#
# pastas: cada chave é uma pasta; o valor lista as subpastas.
#   Pasta: [A, B]          -> Pasta/A e Pasta/B
#   Pasta: { X: [A, B] }   -> Pasta/X/A e Pasta/X/B
#   Pasta:                 -> pasta vazia
# arquivos: caminho dentro do projeto + conteúdo.
#
# Variáveis (em nomes de pasta, caminhos e conteúdo):
#   {{cliente}}            pasta do cliente, ex. ITAU
#   {{projeto}}            nome do projeto já tratado, ex. LIMITE_GARANTIDO
#   {{projeto_completo}}   CLIENTE_PROJETO sem repetir o cliente, ex. ITAU_LIMITE_GARANTIDO
#   {{local}}              onde foi criado, ex. ITAU › 1534 Fee Mensal › 11_2026
#   {{data}}               data de criação, ex. 2026-11-05
#   {{ano}} {{mes}}        ex. 2026 e 11_2026

nome: Padrão
descricao: Estrutura padrão MovID para projetos de vídeo

pastas:
  01_PROJETO: [Briefing, Roteiro, Refs]
  02_BRUTOS: [Camera, Fotos, Inserts]
  03_AUDIO: [Trilhas, SFX, Locucao]
  04_DESIGN:
    KV: [AI, PSD, RENDER]
    GC: [AI, PSD, RENDER]
    Lettering: [AI, PSD, RENDER]
    Vinheta: [AI, PSD, RENDER]
    Thumb: [AI, PSD, RENDER]
  05_EDICAO: [Davinci, After]
  06_RENDER: [OFFLINE, ONLINE]

arquivos:
  - caminho: 06_RENDER/STATUS.txt
    conteudo: |
      Projeto: {{projeto_completo}}
      Local: {{local}}
      Criado em: {{data}}

      Histórico de versões (preencher manualmente a cada exportação):
      --------------------------------------------------------------
      OFFLINE/  V1 -
      ONLINE/   V1 -
"""
ID_PADRAO = "padrao"
PASTA_TEMPLATES = "_CONFIG/templates"

_VARIAVEIS = ("cliente", "projeto", "projeto_completo", "local", "data", "ano", "mes")


class _Problema(Exception):
    """Problema num template, ainda sem o nome do arquivo (o `Err(String)` do Rust)."""


# ---- leitura do YAML com as regras do serde_yaml (YAML 1.2), não as do PyYAML (YAML 1.1) ----
#
# No PyYAML puro, `ON`/`NO`/`Yes` viram booleano, `01` vira 1, `11_2026` vira 112026 e
# `2026-11-05` vira data. No Rust tudo isso é texto (nome de pasta). Por isso os escalares
# sem aspas são resolvidos aqui, do jeito do serde_yaml 0.9: só `true/false`, `null/~`,
# inteiros e decimais simples deixam de ser texto.

_TAG_SIMPLES = "!gerador-escalar-simples"
_TAG = "tag:yaml.org,2002:"
_U64_MAX = 2**64 - 1
_I64_MIN = -(2**63)
_U128_MAX = 2**128 - 1
_I128_MIN = -(2**127)
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_FALTA = object()


class _Leitor(yaml.SafeLoader):
    """SafeLoader sem a resolução implícita do YAML 1.1: todo escalar sem aspas e sem
    etiqueta sai marcado com `_TAG_SIMPLES` e é resolvido em `_escalar_simples`."""

    yaml_implicit_resolvers = {None: [(_TAG_SIMPLES, re.compile(r".*", re.S))]}


class _Numero:
    """Número do YAML, guardado já como o texto que o `to_string` do Rust daria."""

    def __init__(self, texto: str):
        self.texto = texto


class _Mapa:
    """Mapeamento do YAML na ordem do arquivo (as chaves podem não ser texto)."""

    def __init__(self, pares: list):
        self.pares = pares


class _Etiquetado:
    """Valor com etiqueta (`!algo`) que o gerador não entende."""

    def __init__(self, tag: str, valor):
        self.tag = tag
        self.valor = valor


def _depura(v) -> str:
    """O valor como o `{:?}` do Rust mostraria (só para mensagens de erro)."""
    if v is None:
        return "Null"
    if isinstance(v, bool):
        return f"Bool({'true' if v else 'false'})"
    if isinstance(v, _Numero):
        return f"Number({v.texto})"
    if isinstance(v, str):
        return 'String("' + v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '")'
    if isinstance(v, list):
        return "Sequence [" + ", ".join(_depura(i) for i in v) + "]"
    if isinstance(v, _Mapa):
        return "Mapping {" + ", ".join(f"{_depura(k)}: {_depura(f)}" for k, f in v.pares) + "}"
    if isinstance(v, _Etiquetado):
        return f"TaggedValue {{ tag: {v.tag}, value: {_depura(v.valor)} }}"
    return repr(v)


def _so_digitos(v: str) -> bool:
    """Zero à esquerda seguido de dígitos é texto (YAML 1.2): `01`, `007`."""
    s = v[1:] if v[:1] in ("+", "-") else v
    return len(s) > 1 and s[0] == "0" and all(c in _DIGITOS for c in s[1:])


def _inteiro(v: str) -> int | None:
    bases = (("0x", 16, "0123456789abcdefABCDEF"), ("0o", 8, "01234567"), ("0b", 2, "01"))
    n: int | None = None
    # Sem sinal (aceita um `+` na frente).
    u = v[1:] if v.startswith("+") else v
    for prefixo, base, digitos in bases:
        if u.startswith(prefixo):
            r = u[2:]
            if r and all(c in digitos for c in r):
                n = int(r, base)
            break
    if n is None and not u.startswith(("+", "-")) and not _so_digitos(v) and u and all(c in _DIGITOS for c in u):
        n = int(u)
    # Negativo.
    if n is None:
        for prefixo, base, digitos in bases:
            if v.startswith("-" + prefixo):
                r = v[3:]
                if r and all(c in digitos for c in r):
                    n = -int(r, base)
                break
    if n is None and not _so_digitos(v) and re.fullmatch(r"[+-]?[0-9]+", v):
        n = int(v)
    if n is None:
        return None
    if _I64_MIN <= n <= _U64_MAX:
        return n
    if n > _U64_MAX and n <= _U128_MAX:
        raise _Problema(f"invalid type: integer `{n}` as u128, expected any YAML value")
    if n < _I64_MIN and n >= _I128_MIN:
        raise _Problema(f"invalid type: integer `{n}` as i128, expected any YAML value")
    return None  # grande demais até para 128 bits: cai no decimal


def _decimal(v: str) -> float | None:
    if v.startswith("+"):
        u = v[1:]
        if u.startswith(("+", "-")):
            return None
    else:
        u = v
    if u in (".inf", ".Inf", ".INF"):
        return math.inf
    if v in ("-.inf", "-.Inf", "-.INF"):
        return -math.inf
    if v in (".nan", ".NaN", ".NAN"):
        return math.nan
    if _DECIMAL.fullmatch(u):
        f = float(u)
        if math.isfinite(f):
            return f
    return None


def _decimal_texto(f: float) -> str:
    """Decimal como o serde_yaml escreve (`1.5`, `27.1`, `1e16`, `.inf`)."""
    if math.isnan(f):
        return ".nan"
    if math.isinf(f):
        return "-.inf" if f < 0 else ".inf"
    r = repr(f)
    if "e" not in r:
        return r
    mantissa, expoente = r.split("e")
    e = int(expoente)
    if e == -5:
        # O Rust ainda escreve por extenso nesta faixa (0.00001234); o Python já usa expoente.
        return ("-" if f < 0 else "") + "0.0000" + mantissa.lstrip("-").replace(".", "")
    return f"{mantissa}e{e}"


def _escalar_simples(v: str):
    """Escalar sem aspas, do jeito do serde_yaml 0.9."""
    if v == "" or v in ("null", "Null", "NULL", "~"):
        return None
    if v in ("true", "True", "TRUE"):
        return True
    if v in ("false", "False", "FALSE"):
        return False
    n = _inteiro(v)
    if n is not None:
        return _Numero(str(n))
    if not _so_digitos(v):
        f = _decimal(v)
        if f is not None:
            return _Numero(_decimal_texto(f))
    return v


def _valor_do_no(no, abertos: set):
    if id(no) in abertos:
        raise _Problema("recursion limit exceeded")
    if isinstance(no, yaml.ScalarNode):
        if no.tag == _TAG_SIMPLES:
            return _escalar_simples(no.value)
        if no.tag == _TAG + "str":
            return no.value
        if no.tag == _TAG + "null":
            return None
        if no.tag in (_TAG + "bool", _TAG + "int", _TAG + "float"):
            v = _escalar_simples(no.value)
            return v if v is not None else no.value
        return _Etiquetado(no.tag, no.value)
    abertos = abertos | {id(no)}
    if isinstance(no, yaml.SequenceNode):
        itens = [_valor_do_no(i, abertos) for i in no.value]
        return itens if no.tag == _TAG + "seq" else _Etiquetado(no.tag, itens)
    if isinstance(no, yaml.MappingNode):
        pares = []
        vistas = set()
        for no_chave, no_valor in no.value:
            k = _valor_do_no(no_chave, abertos)
            marca = _depura(k)
            if marca in vistas:
                # O serde_yaml recusa chave repetida (o PyYAML ficaria com a última, calado).
                if isinstance(k, str):
                    raise _Problema('duplicate entry with key "' + k + '"')
                raise _Problema(f"duplicate entry with key {marca}")
            vistas.add(marca)
            pares.append((k, _valor_do_no(no_valor, abertos)))
        mapa = _Mapa(pares)
        return mapa if no.tag == _TAG + "map" else _Etiquetado(no.tag, mapa)
    raise _Problema("nó YAML inesperado")


def _ler_yaml(texto: str):
    """Lê um documento YAML. Erro de sintaxe vira `_Problema` com linha e coluna."""
    leitor = None
    try:
        leitor = _Leitor(texto)
        no = leitor.get_single_node()
        return None if no is None else _valor_do_no(no, set())
    except yaml.MarkedYAMLError as x:
        m = x.problem or x.context or "erro no YAML"
        marca = x.problem_mark
        if marca is not None:
            m += f" at line {marca.line + 1} column {marca.column + 1}"
        if x.problem and x.context:
            m += f", {x.context}"
            c = x.context_mark
            if c is not None and (marca is None or (c.line, c.column) != (marca.line, marca.column)):
                m += f" at line {c.line + 1} column {c.column + 1}"
        raise _Problema(m) from None
    except yaml.YAMLError as x:
        raise _Problema(str(x)) from None
    except RecursionError:
        raise _Problema("recursion limit exceeded") from None
    finally:
        if leitor is not None:
            leitor.dispose()


def _campo(doc, k: str):
    """`Value::get("k")`: só mapeamentos têm campos. `_FALTA` quando não há."""
    if isinstance(doc, _Mapa):
        for kk, v in doc.pares:
            if isinstance(kk, str) and kk == k:
                return v
    return _FALTA


class Valores:
    """Valores das variáveis para um projeto."""

    def __init__(self, ctx: Contexto, local: str, projeto: str):
        # No servidor o cliente é a primeira pasta do ano; fora dele (SSD, pasta livre) não há
        # cliente: vale a pasta onde o projeto nasce.
        partes = [p for p in local.split("/") if p]
        if not partes:
            cliente = ""
        elif ctx.livre is not None:
            cliente = partes[-1]
        else:
            cliente = partes[0]
        self.pares = {
            "projeto_completo": nome_status(cliente, projeto),
            "cliente": cliente,
            "projeto": projeto,
            "local": migalha(local, ctx.ano),
            "data": ctx.hoje,
            "ano": str(ctx.ano),
            "mes": ctx.mes_atual,
        }

    def get(self, k: str) -> str | None:
        return self.pares.get(k)


def _render(texto: str, v: Valores | None) -> str:
    """Troca `{{ variavel }}` pelo valor. Variável desconhecida ou `{{` sem fechar é erro."""
    out: list[str] = []
    resto = texto
    while True:
        i = resto.find("{{")
        if i < 0:
            break
        out.append(resto[:i])
        depois = resto[i + 2:]
        j = depois.find("}}")
        if j < 0:
            raise _Problema(f'"{{{{" sem fechar em: {texto}')
        nome = _apara(depois[:j])
        if nome not in _VARIAVEIS:
            raise _Problema(f"variável desconhecida {{{{{nome}}}}}. Use: {', '.join(_VARIAVEIS)}")
        # Sem valores (validação ao carregar), usa um marcador para checar o caminho.
        out.append("X" if v is None else (v.get(nome) or ""))
        resto = depois[j + 2:]
    out.append(resto)
    return "".join(out)


def _valida_caminho(rel: str) -> None:
    """Um caminho relativo seguro: sem `..`, `.`, partes vazias, `\\` ou `:`."""
    ruim = (
        not rel
        or rel.startswith("/")
        or "\\" in rel
        or ":" in rel
        or any(_apara(p) == "" or p in (".", "..") for p in rel.split("/"))
    )
    if ruim:
        raise _Problema(f'caminho inválido: "{rel}"')


def _chave_texto(k) -> str:
    if isinstance(k, str):
        return k
    if isinstance(k, _Numero):
        return k.texto
    raise _Problema(f"nome de pasta inválido: {_depura(k)}")


def _juntar(pai: str, nome: str) -> str:
    return nome if not pai else f"{pai}/{nome}"


def _percorrer(pai: str, v, out: list[str]) -> None:
    if v is None:
        return
    if isinstance(v, str):
        out.append(_juntar(pai, v))
    elif isinstance(v, _Numero):
        out.append(_juntar(pai, v.texto))
    elif isinstance(v, list):
        for i in v:
            _percorrer(pai, i, out)
    elif isinstance(v, _Mapa):
        for k, filho in v.pares:
            p = _juntar(pai, _chave_texto(k))
            out.append(p)
            _percorrer(p, filho, out)
    else:
        raise _Problema(f'valor inesperado em "{pai}": {_depura(v)}')


@dataclass
class Template:
    #: Nome do arquivo sem extensão (`padrao`, `podcast`...).
    id: str
    nome: str
    descricao: str
    #: Pastas relativas ao projeto, pais antes dos filhos, ainda com variáveis.
    pastas: list[str]
    #: (caminho relativo, conteúdo), ainda com variáveis.
    arquivos: list[tuple[str, str]]

    @classmethod
    def de_yaml(cls, id: str, texto: str) -> "Template":
        """Lê e valida um template. `id` é o nome do arquivo sem extensão."""

        def e(m) -> Erro:
            return Erro("Template", f"{id}.yaml", str(m))

        try:
            doc = _ler_yaml(texto)

            pastas: list[str] = []
            raiz = _campo(doc, "pastas")
            if raiz is _FALTA:
                raise _Problema('falta a seção "pastas"')
            _percorrer("", raiz, pastas)
            if not pastas:
                raise _Problema('a seção "pastas" está vazia')

            arquivos: list[tuple[str, str]] = []
            lista = _campo(doc, "arquivos")
            if lista is not _FALTA:
                if not isinstance(lista, list):
                    raise _Problema('"arquivos" deve ser uma lista')
                for a in lista:
                    caminho = _campo(a, "caminho")
                    if not isinstance(caminho, str):
                        raise _Problema('arquivo sem "caminho"')
                    conteudo = _campo(a, "conteudo")
                    arquivos.append((caminho, conteudo if isinstance(conteudo, str) else ""))

            # Valida já com variáveis vazias trocadas por um marcador, para pegar erro antes de criar.
            for p in pastas + [c for c, _ in arquivos]:
                _valida_caminho(_render(p, None))
            for _, c in arquivos:
                _render(c, None)
        except _Problema as x:
            raise e(x) from None

        nome = _campo(doc, "nome")
        descricao = _campo(doc, "descricao")
        return cls(
            id=id,
            nome=nome if isinstance(nome, str) else id,
            descricao=descricao if isinstance(descricao, str) else "",
            pastas=pastas,
            arquivos=arquivos,
        )

    @classmethod
    def padrao_embutido(cls) -> "Template":
        return cls.de_yaml(ID_PADRAO, PADRAO_EMBUTIDO)

    def aplicar(self, v: Valores) -> tuple[list[str], list[tuple[str, str]]]:
        """Caminhos finais (pastas, arquivos com conteúdo) para um projeto."""
        try:
            pastas = []
            for p in self.pastas:
                r = _render(p, v)
                _valida_caminho(r)
                pastas.append(r)
            arquivos = []
            for c, t in self.arquivos:
                c = _render(c, v)
                _valida_caminho(c)
                arquivos.append((c, _render(t, v)))
        except _Problema as x:
            raise Erro("Template", f"{self.id}.yaml", str(x)) from None
        return pastas, arquivos

    def para_dict(self) -> dict:
        """`Template` do api.ts (as pastas e os arquivos não vão para a interface)."""
        return {"id": self.id, "nome": self.nome, "descricao": self.descricao}


@dataclass
class Catalogo:
    """Templates disponíveis + avisos de arquivos com erro (mostrados na UI)."""

    templates: list[Template]
    avisos: list[str]

    def buscar(self, id: str) -> Template:
        for t in self.templates:
            if t.id == id:
                return t
        raise Erro("TemplateNaoEncontrado", id)

    def para_dict(self) -> dict:
        return {"templates": [t.para_dict() for t in self.templates], "avisos": list(self.avisos)}


def carregar_templates(raiz) -> Catalogo:
    """Lê `CLIENTES/_CONFIG/templates`. O padrão sempre existe: se faltar ou estiver quebrado
    no servidor, usa a cópia embutida (e avisa, no caso de quebrado).
    (No Rust é `template::carregar`.)"""
    lista: list[Template] = []
    avisos: list[str] = []
    pasta = Path(raiz) / PASTA_TEMPLATES
    try:
        nomes = sorted(os.listdir(pasta), key=os.fsencode)
    except OSError:
        nomes = []
    for arquivo in nomes:
        try:
            arquivo.encode("utf-8")
        except UnicodeEncodeError:
            continue
        id, ext = os.path.splitext(arquivo)
        if ext not in (".yaml", ".yml") or id.startswith("."):
            continue
        try:
            try:
                texto = (pasta / arquivo).read_bytes().decode("utf-8")
            except OSError as x:
                raise Erro("Template", arquivo, f"{x.strerror} (os error {x.errno})") from None
            except UnicodeDecodeError:
                raise Erro("Template", arquivo, "stream did not contain valid UTF-8") from None
            lista.append(Template.de_yaml(id, texto))
        except Erro as x:
            if x.codigo == "Template":
                # A mensagem cita o arquivo como está no servidor (.yaml ou .yml).
                avisos.append(str(Erro("Template", arquivo, x.dados[1])))
            else:
                avisos.append(str(x))
    if not any(t.id == ID_PADRAO for t in lista):
        lista.append(Template.padrao_embutido())
    lista.sort(key=lambda t: (t.id != ID_PADRAO, t.nome))
    return Catalogo(templates=lista, avisos=avisos)


# ======================================================================================
# criar.rs — criação da estrutura do projeto a partir de um template
# ======================================================================================


def criar_projeto(ctx: Contexto, local: str, nome: str, template: Template) -> Path:
    """Cria o projeto em `local` e devolve o caminho criado. Nunca sobrescreve:
    recusa se já existe pasta igual ou parecida, cria a pasta do projeto com `mkdir`
    (falha se ela surgir entre a checagem e a criação) e os arquivos em modo exclusivo.
    O template é aplicado por inteiro antes de tocar no disco."""
    return criar_projeto_com(ctx, local, nome, template, lambda _f, _t, _a: None)


def criar_projeto_com(
    ctx: Contexto,
    local: str,
    nome: str,
    template: Template,
    progresso: Callable[[int, int, str], None],
) -> Path:
    """Igual a `criar_projeto`, avisando o progresso: (feitos, total, caminho relativo atual)."""
    valida_local(local)
    if not local:
        raise Erro("SemCliente")
    projeto = sanitiza(nome)
    if not projeto:
        raise Erro("ProjetoVazio")
    pastas, arquivos = template.aplicar(Valores(ctx, local, projeto))

    dir = ctx.dir(local)
    parecido = achar_parecido(dir, projeto)
    if parecido is not None:
        raise Erro("JaExiste", dir / parecido)
    base = dir / projeto

    # Pastas intermediárias novas (ano/cliente/subpasta/mês) nascem agora, junto com o projeto.
    try:
        os.makedirs(dir, exist_ok=True)
    except (OSError, ValueError):
        raise Erro("SemPermissao", base) from None
    try:
        os.mkdir(base)
    except FileExistsError:
        raise Erro("JaExiste", base) from None
    except (OSError, ValueError):
        raise Erro("SemPermissao", base) from None

    total = len(pastas) + len(arquivos)
    feitos = 0
    ok = True
    for rel in pastas:
        progresso(feitos, total, rel)
        try:
            os.makedirs(base / rel, exist_ok=True)
        except OSError:
            ok = False
        feitos += 1
    for rel, conteudo in arquivos:
        progresso(feitos, total, rel)
        feitos += 1
        alvo = base / rel
        try:
            os.makedirs(alvo.parent, exist_ok=True)
        except OSError:
            ok = False
        try:
            # "x": só cria; se o arquivo já existir, falha em vez de sobrescrever.
            with open(alvo, "xb") as f:
                f.write(conteudo.encode("utf-8"))
        except OSError:
            ok = False
    progresso(total, total, "")
    if not ok:
        raise Erro("Incompleta", base)
    return base


def previa_de(ctx: Contexto, local: str, nome: str, template: Template) -> dict:
    """O que vai acontecer se clicar em Criar (`Previa` do api.ts). Não toca no disco.
    (No Rust é `criar::previa`.)"""
    valida_local(local)
    if not local:
        raise Erro("SemCliente")
    partes: list[dict] = []
    dir = ctx.pasta_ano()
    existe = _eh_dir(dir)
    for parte in local.split("/"):
        existe = existe and achar_filho(dir, parte) is not None
        dir = dir / parte
        # `existe` falso: pasta que só vai nascer junto com o projeto (mês novo, subpasta nova).
        partes.append({"nome": parte, "existe": existe})
    intermediarias = sum(1 for p in partes if not p["existe"])

    projeto = sanitiza(nome)
    if not projeto:
        # Nome final vazio enquanto não digitou.
        return {"partes": partes, "projeto": projeto, "conflito": None, "grupos": [], "arquivos": [], "pastas_novas": 0}
    pastas, arquivos = template.aplicar(Valores(ctx, local, projeto))
    # Pasta igual ou parecida que impede a criação.
    conflito = achar_parecido(dir, projeto)
    grupos: list[dict] = []
    for p in pastas:
        if "/" not in p:
            grupos.append({"nome": p, "subpastas": 0})
        else:
            topo = p.split("/", 1)[0]
            for g in grupos:
                if g["nome"] == topo:
                    g["subpastas"] += 1
                    break
    return {
        "partes": partes,
        "projeto": projeto,
        "conflito": conflito,
        "grupos": grupos,
        "arquivos": [c for c, _ in arquivos],
        # Pastas que serão criadas, contando o projeto e as intermediárias novas.
        "pastas_novas": len(pastas) + 1 + intermediarias,
    }


# ======================================================================================
# raiz.rs — descobrir onde está a pasta CLIENTES do servidor
# ======================================================================================


def _ligacoes_de_rede() -> list[str]:
    """Windows: as pastas de rede a que este computador já está ligado (`\\\\servidor\\pasta`), com ou sem letra de
    unidade. É a lista do `net use`, lida direto do sistema. Em rede local ou por VPN dá no mesmo: se o Windows
    está ligado ao servidor, a pasta aparece aqui."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    class Recurso(ctypes.Structure):
        _fields_ = [("escopo", wintypes.DWORD), ("tipo", wintypes.DWORD), ("exibicao", wintypes.DWORD),
                    ("uso", wintypes.DWORD), ("local", wintypes.LPWSTR), ("remoto", wintypes.LPWSTR),
                    ("comentario", wintypes.LPWSTR), ("provedor", wintypes.LPWSTR)]

    achadas: list[str] = []
    try:
        mpr = ctypes.WinDLL("mpr")
        mpr.WNetOpenEnumW.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                      ctypes.POINTER(wintypes.HANDLE)]
        mpr.WNetEnumResourceW.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
                                          ctypes.POINTER(wintypes.DWORD)]
        mpr.WNetCloseEnum.argtypes = [wintypes.HANDLE]
        h = wintypes.HANDLE()
        if mpr.WNetOpenEnumW(1, 1, 0, None, ctypes.byref(h)) != 0:  # ligadas agora, só discos
            return []
        try:
            buf = ctypes.create_string_buffer(32768)
            while True:
                quantos, tamanho = wintypes.DWORD(0xFFFFFFFF), wintypes.DWORD(len(buf))
                if mpr.WNetEnumResourceW(h, ctypes.byref(quantos), buf, ctypes.byref(tamanho)) != 0:
                    break
                itens = ctypes.cast(buf, ctypes.POINTER(Recurso))
                achadas += [itens[i].remoto for i in range(quantos.value) if itens[i].remoto]
        finally:
            mpr.WNetCloseEnum(h)
    except (OSError, AttributeError):
        pass
    return achadas


def _pastas_do_servidor(servidor: str) -> list[str]:
    """Windows: as pastas que um servidor compartilha (só as de disco, sem as administrativas). Vazio se ele não
    responde ou não deixa listar."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    class Pasta(ctypes.Structure):
        _fields_ = [("nome", wintypes.LPWSTR), ("tipo", wintypes.DWORD), ("comentario", wintypes.LPWSTR)]

    nomes: list[str] = []
    try:
        net = ctypes.WinDLL("netapi32")
        net.NetShareEnum.argtypes = [wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD,
                                     ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        net.NetApiBufferFree.argtypes = [ctypes.c_void_p]
        buf, lidas, total = ctypes.c_void_p(), wintypes.DWORD(), wintypes.DWORD()
        if net.NetShareEnum(servidor, 1, ctypes.byref(buf), 0xFFFFFFFF, ctypes.byref(lidas), ctypes.byref(total),
                            None) != 0:
            return []
        try:
            itens = ctypes.cast(buf, ctypes.POINTER(Pasta))
            nomes = [itens[i].nome for i in range(lidas.value) if itens[i].tipo == 0 and itens[i].nome]
        finally:
            net.NetApiBufferFree(buf)
    except (OSError, AttributeError):
        pass
    return nomes


def _candidatos_de_rede() -> list[str]:
    """Onde procurar o servidor quando nenhuma letra de unidade leva a ele: primeiro as pastas de rede já ligadas,
    depois as outras pastas dos mesmos servidores (a pessoa abriu uma pasta do servidor, mas não a dos projetos)."""
    ligadas = [l.rstrip("\\") for l in _ligacoes_de_rede() if l.startswith("\\\\") and l.count("\\") >= 3]
    vistas, saida = set(), []

    def entra(caminho: str) -> None:
        if caminho.lower() not in vistas:
            vistas.add(caminho.lower())
            saida.append(caminho)

    for l in ligadas:
        entra(l)
    for servidor in dict.fromkeys(l.split("\\")[2].lower() for l in ligadas):
        for nome in _pastas_do_servidor(servidor):
            entra(f"\\\\{servidor}\\{nome}")
    return saida


def _candidatos():
    if os.name == "nt":
        # Primeiro as letras de unidade. A rede só é consultada se nenhuma letra levar ao servidor.
        yield from (Path(f"{letra}:\\") for letra in "DEFGHIJKLMNOPQRSTUVWXYZ")
        yield from (Path(c + "\\") for c in _candidatos_de_rede())
        return
    yield from _candidatos_do_mac()


def _candidatos_do_mac() -> list[Path]:
    v: list[Path] = []
    try:
        with os.scandir("/Volumes") as varredura:
            for e in varredura:
                try:
                    # Ignora o link do disco do sistema.
                    if e.is_symlink():
                        continue
                except OSError:
                    continue
                v.append(Path(e.path))
    except OSError:
        return []
    v.sort(key=os.fsencode)
    return v


def descobrir_raiz(salvo=None) -> Path | None:
    """Procura `CLIENTES` num caminho salvo, depois em cada volume montado (`/Volumes/*` no Mac; no Windows,
    letras de unidade e depois as pastas de rede já ligadas). Ignora o link do disco do sistema."""
    # Para testes e desenvolvimento: aponta para um servidor falso, nunca para o JOBS.
    p = os.environ.get("GERADOR_RAIZ")
    if p is not None:
        return Path(p) if _eh_dir(p) else None
    if salvo is not None and _eh_dir(salvo):
        return Path(salvo)
    for v in _candidatos():
        c = v / "CLIENTES"
        if _eh_dir(c):
            return c
    return None


# ======================================================================================
# log.rs — log de auditoria no formato do `_log.txt` do motor antigo, com o app no fim:
# `AAAA-MM-DD HH:MM:SS | conta_qnap @ maquina | evento | v2.0.0-Orbit`
# ======================================================================================

#: Versão das regras portadas (a do `Cargo.toml` do Gerador de Pastas).
VERSAO_REGRAS = "2.0.0"
#: O que vai no fim de cada linha do log, depois do `v`. O Gerador grava `v2.0.0`; aqui vai
#: a mesma versão com o nome do app, para dar para saber quem gravou sem mudar o formato.
VERSAO_APP = f"{VERSAO_REGRAS}-Orbit"


def arquivo_log(raiz) -> Path:
    """`CLIENTES/_CONFIG/_log.txt`"""
    return Path(raiz) / "_CONFIG" / "_log.txt"


def linha_log(quando: str, quem: str, evento: str, versao: str) -> str:
    """Uma linha do log. O evento vira uma linha só (mensagens de erro têm quebras)."""
    pedacos = [_apara(s) for s in re.split(r"[\n\r]", evento)]
    evento = " ".join(s for s in pedacos if s)
    return f"{quando} | {quem} | {evento} | v{versao}\n"


def log_registrar(raiz, quem: str, evento: str) -> None:
    """Acrescenta uma linha ao log, criando `_CONFIG` e o arquivo se faltarem.
    A linha vai numa única escrita em modo append, para dois Macs gravando juntos não se
    misturarem. Levanta `OSError` se não der. (No Rust é `log::registrar`.)"""
    destino = arquivo_log(raiz)
    pasta = destino.parent
    if not _eh_dir(pasta):
        os.mkdir(pasta)
    quando = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    dados = linha_log(quando, quem, evento, VERSAO_APP).encode("utf-8")
    fd = os.open(destino, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o666)
    try:
        while dados:
            dados = dados[os.write(fd, dados):]
    finally:
        os.close(fd)


def conta_da_montagem(saida_mount: str, volume: str) -> str | None:
    """Lê a saída de `mount` (`//conta@servidor/JOBS on /Volumes/JOBS (smbfs, ...)`)."""
    alvo = f" on {volume} "
    for l in saida_mount.split("\n"):
        if l.startswith("//") and alvo in l:
            conta, arroba, _ = l[2:].partition("@")
            return conta if arroba and conta else None
    return None


def nome_maquina_limpo(bruto: str) -> str | None:
    """Nome da máquina só com caracteres seguros. Com o SMB instável o motor antigo chegou a
    gravar lixo (`ï¿½}U`); aqui um nome assim vira `?` em vez de sujar o log."""
    s = _apara(bruto)
    ok = bool(s) and all((c.isascii() and c.isalnum()) or c in "-_." for c in s)
    return s if ok else None


def _conta_smb(raiz) -> str | None:
    if os.name == "nt":
        return None
    partes = PurePath(raiz).parts
    if len(partes) < 3:
        return None
    volume = str(PurePath("/") / partes[1] / partes[2])
    try:
        saida = subprocess.run(["/sbin/mount"], capture_output=True).stdout
    except OSError:
        return None
    return conta_da_montagem(saida.decode("utf-8", "replace"), volume)


def _usuario() -> str:
    for var in ("USER", "USERNAME"):
        v = os.environ.get(var)
        if v is not None:
            return v
    return "?"


def _maquina() -> str:
    if os.name != "nt":
        try:
            saida = subprocess.run(["/bin/hostname", "-s"], capture_output=True).stdout
            s = nome_maquina_limpo(saida.decode("utf-8", "replace"))
            if s is not None:
                return s
        except OSError:
            pass
    v = os.environ.get("COMPUTERNAME")
    return (nome_maquina_limpo(v) if v is not None else None) or "?"


def quem(raiz) -> str:
    """Conta do QNAP usada na montagem SMB do volume + nome curto da máquina.
    Se não der para descobrir a conta, usa o usuário do sistema."""
    conta = _conta_smb(raiz)
    if conta is None:
        conta = _usuario()
    return f"{conta} @ {_maquina()}"


# ======================================================================================
# comandos.rs — o que a interface chama
# ======================================================================================

#: Profundidade do índice de busca (cliente › grupo › mês › subgrupo › ...).
PROFUNDIDADE_INDICE = 6

# Raiz descoberta uma vez e reaproveitada; redescobre se o servidor sumir.
_trava_raiz = threading.Lock()
_raiz_guardada: Path | None = None


def esquecer_raiz() -> None:
    """Esquece a raiz guardada: a próxima chamada procura o servidor de novo."""
    global _raiz_guardada
    with _trava_raiz:
        _raiz_guardada = None


def contexto() -> Contexto:
    """Contexto do servidor agora. `Erro` `RaizNaoEncontrada` se o servidor não está montado."""
    global _raiz_guardada
    with _trava_raiz:
        atual = _raiz_guardada if _raiz_guardada is not None and _eh_dir(_raiz_guardada) else None
        achada = atual if atual is not None else descobrir_raiz()
        if achada is None:
            raise Erro("RaizNaoEncontrada")
        _raiz_guardada = achada
    return Contexto.agora(achada)


def _servidor(ctx: Contexto | None) -> Contexto:
    """O contexto do servidor: o de verdade (`contexto()`) ou o injetado pelos testes.
    Um contexto injetado cuja `raiz` não é uma pasta vale como "servidor não montado"."""
    if ctx is None:
        return contexto()
    if not _eh_dir(ctx.raiz):
        raise Erro("RaizNaoEncontrada")
    return ctx


def _contexto_para(base: str | None, ctx: Contexto | None) -> tuple[Contexto, bool]:
    """Contexto do pedido: o servidor, ou a pasta livre do SSD quando a UI manda `base`.
    Devolve também se o servidor está montado (para gravar o log só nele)."""
    if base is None:
        return _servidor(ctx), True
    b = Path(base)
    if not _eh_dir(b):
        raise Erro("PastaLivreSumiu", base)
    try:
        servidor: Contexto | None = _servidor(ctx)
    except Erro:
        servidor = None
    montado = servidor is not None
    raiz = servidor.raiz if servidor is not None else b
    relogio = ctx if ctx is not None else Contexto.agora(raiz)
    return replace(relogio, raiz=raiz, livre=b), montado


VOLUMES = "/Volumes"
_REDE = ("smbfs", "afpfs", "nfs", "webdav", "ftp", "cifs")


def _fora_do_ssd() -> set[str]:
    """Nomes em /Volumes que não são destino de "SSD / disco": o disco do sistema (um atalho para `/`),
    os compartilhamentos de rede (o próprio servidor) e o volume de recuperação. No app original isso
    era uma lista fixa de nomes da MovID na interface; aqui vale para qualquer máquina."""
    fora = {"Recovery"}
    try:
        for nome in os.listdir(VOLUMES):
            if os.path.islink(os.path.join(VOLUMES, nome)):
                fora.add(nome)
        saida = subprocess.run(["/sbin/mount"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return fora
    for linha in saida.splitlines():
        m = re.match(r"^.* on (/Volumes/.+) \(([a-z0-9_]+)[,)]", linha)
        if m and m.group(2) in _REDE:
            fora.add(nfc(os.path.basename(m.group(1))))
    return fora


def listar(base: str | None, local: str, *, ctx: Contexto | None = None) -> dict:
    """`Nivel`: local, migalha, pode_criar_aqui, atalho_mes, itens[{nome, tipo}].
    `base` = pasta livre fora do servidor (SSD); None = servidor."""
    c, _ = _contexto_para(base, ctx)
    nivel = listar_nivel(c, local)
    if base == VOLUMES and not local:
        fora = _fora_do_ssd()
        nivel["itens"] = [it for it in nivel["itens"] if nfc(it["nome"]) not in fora]
    return nivel


def caminho(base: str | None, local: str, *, ctx: Contexto | None = None) -> str:
    """Caminho no disco do local aberto na tela: é onde o seletor de pastas do sistema começa."""
    c, _ = _contexto_para(base, ctx)
    valida_local(local)
    p = c.dir(local)
    while not _eh_dir(p) and p != p.parent:  # "Nova subpasta…" ainda não existe no disco
        p = p.parent
    return str(p)


def indice(*, ctx: Contexto | None = None) -> list[dict]:
    """Índice do ano para a busca: lista de `Entrada` {local, nome, projeto}."""
    return indice_do_ano(_servidor(ctx), PROFUNDIDADE_INDICE)


def nova_pasta(base: str | None, local: str, nome: str, *, ctx: Contexto | None = None) -> str:
    """Novo local depois de "Nova subpasta…"/"Novo cliente…" (nada é criado no disco)."""
    c, _ = _contexto_para(base, ctx)
    return nova_pasta_em(c, local, nome)


def templates(*, ctx: Contexto | None = None) -> dict:
    """`Catalogo`: templates[{id, nome, descricao}] + avisos. Relido do servidor a cada chamada."""
    return carregar_templates(_servidor(ctx).raiz).para_dict()


def previa(base: str | None, local: str, nome: str, template: str | None = None, *, ctx: Contexto | None = None) -> dict:
    """`Previa`: partes, projeto, conflito, grupos, arquivos, pastas_novas. Não toca no disco."""
    c, _ = _contexto_para(base, ctx)
    catalogo = carregar_templates(c.raiz)
    tpl = catalogo.buscar(template if template is not None else ID_PADRAO)
    return previa_de(c, local, nome, tpl)


def criar(
    base: str | None,
    local: str,
    nome: str,
    template: str | None = None,
    progresso: Callable[[int, int, str], None] | None = None,
    *,
    ctx: Contexto | None = None,
) -> dict:
    """Cria o projeto avisando o progresso (`progresso(feitos, total, atual)`) e devolve
    `Criado` {caminho, projeto, itens, ms}. O template é relido do servidor na hora, para
    valer a versão mais nova. Grava CRIOU/ERRO no `_CONFIG/_log.txt` quando o servidor está
    montado. NÃO abre a pasta no Finder: isso fica com quem chama."""
    c, servidor = _contexto_para(base, ctx)
    inicio = time.monotonic()
    itens = 0

    def avisar(feitos: int, total: int, atual: str) -> None:
        nonlocal itens
        itens = total
        if progresso is not None:
            try:
                progresso(feitos, total, atual)
            except Exception:
                pass  # como no Rust: a interface sumir não interrompe a criação

    try:
        catalogo = carregar_templates(c.raiz)
        tpl = catalogo.buscar(template if template is not None else ID_PADRAO)
        caminho = criar_projeto_com(c, local, nome, tpl, avisar)
        criado = {
            "caminho": str(caminho),
            "projeto": caminho.name,
            "itens": itens,
            "ms": int((time.monotonic() - inicio) * 1000),
        }
    except Erro as e:
        # Mesmos eventos do motor antigo. Falha no log nunca desfaz nem bloqueia a criação.
        # O log mora no servidor; no SSD sem servidor, não há onde gravar.
        if servidor:
            registrar(c.raiz, f"ERRO ao criar em [{local}]: {e}")
        raise
    if servidor:
        registrar(c.raiz, f"CRIOU: {criado['caminho']}")
    return criado


def escolha_de_caminho(caminho: str, *, ctx: Contexto | None = None) -> dict:
    """O que o "Escolher pasta…" faz com a pasta escolhida no seletor do sistema: `Escolha`
    {base, local}. Dentro de `CLIENTES/<ANO>` devolve o local relativo ao ano (`base` None);
    fora dele (ou sem servidor) vira pasta livre (`base` = pasta mãe, `local` = nome da pasta)."""
    try:
        servidor: Contexto | None = _servidor(ctx)
    except Erro:
        servidor = None
    if servidor is not None:
        try:
            return {"base": None, "local": local_de_caminho(servidor, caminho)}
        except Erro as e:
            if e.codigo != "ForaDoAno":
                raise
    if ja_e_projeto(caminho):
        raise Erro("DentroDeProjeto", str(caminho))
    partes = PurePath(caminho).parts
    # Sem pasta mãe ou sem nome (a raiz do disco, ou um caminho que termina em `..`).
    if not partes or partes[-1] == ".." or (len(partes) == 1 and PurePath(caminho).anchor == partes[0]):
        raise Erro("LocalInvalido", str(caminho))
    mae = str(PurePath(*partes[:-1])) if len(partes) > 1 else ""
    return {"base": mae, "local": nfc(partes[-1])}


def registrar(raiz, evento: str) -> None:
    """Grava no `_CONFIG/_log.txt`; se não der (servidor caiu, sem permissão), só avisa no terminal."""
    try:
        log_registrar(raiz, quem(raiz), evento)
    except OSError as e:
        print(f"não consegui gravar o log em {arquivo_log(raiz)}: {e}", file=sys.stderr)


def sanitizar(nome: str) -> str:
    """Prévia do nome como vai ficar no disco (mesma regra da criação)."""
    return sanitiza(nome)
