"""Em que sistema o Orbit está rodando. O código nasceu no Windows; no Mac, o que é só do Windows fica desligado."""
import sys

WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"
NOME = "Mac" if MAC else "PC"  # como a assistente chama o computador nas respostas


def so_no_windows(schemas: list) -> list:
    """Ferramentas que só funcionam no Windows: no Mac a IA nem fica sabendo que elas existem."""
    return schemas if WIN else []
