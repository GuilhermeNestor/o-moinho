"""Testes do pacote de distribuição: nunca leva dados do usuário."""
# pylint: disable=missing-function-docstring,import-error
import sys
import zipfile

from moinho.nucleo.config import ROOT

sys.path.insert(0, str(ROOT / 'ferramentas'))
import empacotar  # noqa: E402  pylint: disable=wrong-import-position,wrong-import-order

PROIBIDOS = ('.sqlite3', '.sqlite3-wal', '.pfx', '.p12', '.pyc')


def _verificar(nomes):
    for n in nomes:
        partes = n.split('/')
        assert 'dados' not in partes and '.venv' not in partes and '.git' not in partes, n
        assert '__pycache__' not in partes and 'dist' not in partes, n
        assert partes[-1] != 'config.json' and not n.endswith(PROIBIDOS), n


def test_pacote_do_ajudante_de_impressao(tmp_path):
    alvo = empacotar.empacotar_ajudante(destino=tmp_path / 'a.zip')
    with zipfile.ZipFile(alvo) as z:
        assert {n.split('/')[1] for n in z.namelist()} == {
            'AjudanteImpressao.cs', 'Instalar.bat', 'LEIA-ME.txt', 'Remover.bat', 'instalar.ps1', 'remover.ps1'}


def test_pacote_ficticio_sem_dados(tmp_path):
    raiz = tmp_path / 'prog'
    for rel in ('app.py', 'Iniciar.bat', 'moinho/a.py', 'moinho/test/test_a.py', 'web/index.html', 'scripts/x.ps1',
                'dados/gastos.sqlite3', 'dados/config.json', 'dados/backups/b.sqlite3', 'dados/cert.pfx',
                'config.json', 'x.sqlite3', 'cert.p12', '.venv/Lib/x.py', '.git/config', 'moinho/__pycache__/a.pyc',
                'dist/velho.zip', 'moinho/dados/x.txt', 'programa.log'):
        (raiz / rel).parent.mkdir(parents=True, exist_ok=True)
        (raiz / rel).write_bytes(b'x')
    destino = empacotar.empacotar('9.9.9', raiz)
    assert destino == raiz / 'dist' / 'O-Moinho-9.9.9.zip'
    with zipfile.ZipFile(destino) as z:
        nomes = set(z.namelist())
    assert nomes == {'app.py', 'Iniciar.bat', 'moinho/a.py', 'moinho/test/test_a.py', 'web/index.html', 'scripts/x.ps1'}


def test_pacote_do_programa_de_verdade(tmp_path):
    destino = empacotar.empacotar('0.11.0', destino=tmp_path / 'O-Moinho-0.11.0.zip')
    with zipfile.ZipFile(destino) as z:
        nomes = z.namelist()
        assert z.testzip() is None
    _verificar(nomes)
    for esperado in ('app.py', 'iniciar.py', 'Iniciar.bat', 'moinho/servidor.py', 'moinho/nucleo/backup.py',
                     'web/index.html', 'ferramentas/empacotar.py', 'moinho/test/test_backup.py'):
        assert esperado in nomes
