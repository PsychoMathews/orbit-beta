import subprocess as _subprocess
import sys as _sys

# O código chama subprocess com creationflags=CREATE_NO_WINDOW (esconde a janela do console no Windows).
# Fora do Windows essas constantes não existem: valendo 0, as mesmas chamadas funcionam sem mudar nada.
if _sys.platform != "win32":
    for _flag in ("CREATE_NO_WINDOW", "DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP"):
        if not hasattr(_subprocess, _flag):
            setattr(_subprocess, _flag, 0)

    # os.startfile (abrir arquivo/pasta/link no programa padrão) só existe no Windows; no Mac é o comando "open".
    if not hasattr(__import__("os"), "startfile"):
        def _startfile(path, operation=None):
            _subprocess.Popen(["open", str(path)])
        __import__("os").startfile = _startfile
