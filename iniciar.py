"""Escolhe um Python do Windows que tenha suporte à janela e recria os atalhos."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

PASTA = Path(__file__).resolve().parent
CHECAR = 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
JANELA = ('import webview; from webview import create_window, start; '
          'from importlib.metadata import version; version("pywebview")')


def instalacoes():
    """Usa apenas instalações existentes. O Python do comando py pode ter mudado."""
    yield sys.executable
    py = shutil.which('py')
    if py:
        lista = subprocess.run([py, '-0p'], capture_output=True, text=True, errors='replace', check=False)
        for linha in lista.stdout.splitlines():
            m = re.search(r'([a-zA-Z]:[\\/].*?python(?:\d+(?:\.\d+)?)?\.exe)\s*$', linha, re.I)
            if m:
                yield m.group(1)
    direto = shutil.which('python')
    if direto and 'windowsapps' not in direto.lower():
        yield direto


def funciona(exe, codigo):
    """True se o Python ``exe`` executa o código sem erro."""
    try:
        return subprocess.run([exe, '-c', codigo], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=30, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def escolher():
    """Escolhe (ou prepara) um Python 3.11+ com pywebview; RuntimeError se não houver."""
    tentados, compativeis = set(), []
    for exe in instalacoes():
        chave = os.path.normcase(os.path.abspath(exe))
        if chave in tentados:
            continue
        tentados.add(chave)
        if not funciona(exe, CHECAR):
            continue
        if funciona(exe, JANELA):
            return exe
        compativeis.append(exe)
    if not compativeis:
        raise RuntimeError('Instale o Python 3.11 ou mais recente para Windows.')
    for exe in compativeis:
        print('Preparando a janela com', exe, flush=True)
        args = [exe, '-m', 'pip', 'install', '--disable-pip-version-check', '--upgrade', 'pywebview']
        if not (Path(exe).parent.parent / 'pyvenv.cfg').exists():
            args.append('--user')
        if subprocess.run(args, check=False).returncode == 0 and funciona(exe, JANELA):
            return exe
    raise RuntimeError('Nao foi possivel instalar o pywebview. Confira a conexao e os erros acima.')


def main():
    """Abre o programa com o Python escolhido e devolve o código de saída."""
    exe = escolher()
    return subprocess.run([exe, str(PASTA / 'app.py'), '--atalho', '--iniciar'], cwd=PASTA, check=False).returncode


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError) as e:
        print('O Moinho:', e)
        sys.exit(1)
