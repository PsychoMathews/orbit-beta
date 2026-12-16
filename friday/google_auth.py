"""Login no Google. Cada pessoa entra com a própria conta, num clique ("Entrar com Google" na aba Agenda ou em
Configurações › Permissões). O app do Google (o cliente OAuth) é um só para a produtora inteira e fica na pasta da
equipe (`google.json`), então ninguém precisa criar nada no Google Cloud. Quem instala o Orbit sozinho ainda pode
usar o próprio `credentials.json` na pasta de dados.

O login pede só a agenda. E-mail (ler e responder pelo Gmail) é um pedido à parte, para quem quiser.
Teste do terminal: .venv/bin/python -m friday.google_auth
"""
import base64
import json
import os
import shutil
import threading
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from .paths import GOOGLE_CREDENTIALS, GOOGLE_TOKEN

CREDENTIALS = GOOGLE_CREDENTIALS
TOKEN = GOOGLE_TOKEN
NA_EQUIPE = "google.json"  # o app do Google da produtora, na pasta da equipe

QUEM = ["openid", "https://www.googleapis.com/auth/userinfo.email"]  # só para mostrar "conectado como fulano"
AGENDA = ["https://www.googleapis.com/auth/calendar.events"]
EMAIL = ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.send"]
SCOPES = AGENDA + EMAIL  # nome antigo; quem importava continua funcionando

PRONTO = "Pronto! O Orbit já está ligado à sua conta do Google. Pode fechar esta aba."
_entrando = threading.Lock()


def _da_equipe() -> Path | None:
    try:
        from . import equipe
        return equipe.pasta() / NA_EQUIPE
    except Exception:
        return None


def app_file() -> Path | None:
    """O arquivo do app do Google que vale: o desta instalação, se houver; senão o da equipe."""
    if CREDENTIALS.exists():
        return CREDENTIALS
    da_equipe = _da_equipe()
    try:
        return da_equipe if da_equipe and da_equipe.exists() else None
    except OSError:  # servidor fora do ar
        return None


def connected() -> bool:
    return TOKEN.exists()


def _guardado() -> dict:
    try:
        return json.loads(TOKEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def email_connected() -> bool:
    """A pessoa também liberou o Gmail? (O login comum pede só a agenda.)"""
    return EMAIL[0] in (_guardado().get("scopes") or [])


def estado() -> dict:
    g = _guardado() if connected() else {}
    return {"connected": bool(g), "email": g.get("email") or "", "comEmail": EMAIL[0] in (g.get("scopes") or []),
            "disponivel": app_file() is not None, "daEquipe": not CREDENTIALS.exists() and app_file() is not None}


def credentials() -> Credentials:
    if not TOKEN.exists():
        raise RuntimeError("Google não conectado. Entre em Configurações › Permissões › Entrar com Google.")
    creds = Credentials.from_authorized_user_file(str(TOKEN))  # com os acessos que a pessoa liberou, nem mais nem menos
    if creds.valid:
        return creds
    if not creds.refresh_token:
        raise RuntimeError("O acesso ao Google venceu. Entre de novo em Configurações › Permissões.")
    try:
        creds.refresh(Request())
    except RefreshError as e:
        raise RuntimeError("O Google não aceitou mais este acesso. Entre de novo em Configurações › Permissões.") from e
    _gravar(creds, _guardado().get("email") or "")
    return creds


def _gravar(creds: Credentials, email: str) -> None:
    dados = json.loads(creds.to_json())
    dados["email"] = email
    TOKEN.parent.mkdir(parents=True, exist_ok=True)
    TOKEN.write_text(json.dumps(dados), encoding="utf-8")
    try:
        os.chmod(TOKEN, 0o600)
    except OSError:
        pass


def _email_do(creds) -> str:
    """O e-mail de quem entrou, lido da identidade que o próprio Google devolveu no login."""
    try:
        meio = str(creds.id_token).split(".")[1]
        return json.loads(base64.urlsafe_b64decode(meio + "=" * (-len(meio) % 4))).get("email") or ""
    except Exception:
        return ""


def _fluxo(arquivo: Path, escopos: list[str]):
    from google_auth_oauthlib.flow import InstalledAppFlow
    return InstalledAppFlow.from_client_secrets_file(str(arquivo), escopos)


def entrar(com_email: bool = False, espera: int = 300) -> dict:
    """Abre o navegador na tela de login do Google e espera a pessoa escolher a conta. Devolve `estado()`."""
    arquivo = app_file()
    if arquivo is None:
        raise RuntimeError("Falta o app do Google da produtora. Quem cuida do Orbit põe uma vez, em Configurações › Permissões.")
    if not _entrando.acquire(blocking=False):
        raise RuntimeError("Já tem um login do Google aberto no navegador. Termine por lá.")
    try:
        os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")  # o Google devolve os acessos em outra ordem
        fluxo = _fluxo(arquivo, QUEM + AGENDA + (EMAIL if com_email else []))
        try:
            creds = fluxo.run_local_server(port=0, timeout_seconds=espera, authorization_prompt_message="",
                                           success_message=PRONTO, prompt="consent")
        except Exception as e:
            raise RuntimeError("O login não terminou. Tente de novo e escolha a sua conta na página do Google.") from e
        _gravar(creds, _email_do(creds))
        return estado()
    finally:
        _entrando.release()


def sair() -> dict:
    """Desliga o Google deste computador (apaga o acesso guardado)."""
    try:
        TOKEN.unlink()
    except FileNotFoundError:
        pass
    return estado()


def guardar_app(caminho: str) -> dict:
    """Quem cuida do Orbit escolhe o arquivo baixado do Google Cloud; ele vai para a pasta da equipe (vale para todos)
    ou, sem pasta da equipe, só para esta instalação."""
    origem = Path(caminho)
    try:
        dados = json.loads(origem.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RuntimeError("Não consegui ler esse arquivo.") from e
    if not (dados.get("installed") or {}).get("client_id"):
        raise RuntimeError('Esse arquivo não é de "App para computador". No Google Cloud, crie o ID do cliente OAuth com esse tipo.')
    destino, para_todos = CREDENTIALS, False
    try:
        from . import equipe
        if equipe.compartilhando():
            destino, para_todos = equipe.pasta() / NA_EQUIPE, True
    except Exception:
        pass
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(origem, destino)
    return {**estado(), "paraTodos": para_todos}


def service(name: str, version: str):
    if name == "gmail" and connected() and not email_connected():
        raise RuntimeError("Só a agenda está ligada ao Google neste Orbit; o e-mail não foi liberado.")
    return build(name, version, credentials=credentials(), cache_discovery=False)


if __name__ == "__main__":
    print(f"Google conectado: {entrar().get('email') or '(sem e-mail)'}")
