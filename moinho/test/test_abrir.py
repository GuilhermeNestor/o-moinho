"""Abrir o programa: banco sumido ou estragado, erro antes de carregar e abrir duas vezes.
Nenhuma caixa de mensagem de verdade é aberta."""
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
from unittest.mock import MagicMock

import pytest

import app
from moinho.nucleo import backup, banco, config
from moinho.test.apoio_copias import _compra, _dias, pasta  # noqa: F401  pylint: disable=unused-import


# ---------------------------------------------------------------- abrir com o banco sumido ou estragado
def _estragar(arquivo, como):
    for sufixo in ('-wal', '-shm'):
        Path(str(arquivo) + sufixo).unlink(missing_ok=True)
    if como == 'sumido':
        arquivo.unlink()
    else:
        arquivo.write_bytes({'vazio': b'', 'lixo': b'isto nao e um banco' * 500}[como])


@pytest.mark.parametrize('como', ['sumido', 'vazio', 'lixo'])
def test_banco_ruim_com_backup_nao_cria_outro_e_oferece_o_ultimo_bom(pasta, como, monkeypatch):
    _compra('2026-12-01')
    bom = backup.fazer_backup(True)
    ruim = pasta / 'backups' / 'auto-20991231-000000.sqlite3'
    ruim.write_bytes(b'lixo' * 100)                          # o mais novo não presta
    os.utime(ruim, (time.time() + 60,) * 2)
    _estragar(banco.DB, como)
    antes = sorted(p.name for p in (pasta / 'backups').iterdir())
    with pytest.raises(banco.BancoEstragado) as e:
        banco.preparar()
    assert e.value.copia == bom
    assert banco.DB.exists() == (como != 'sumido')
    assert sorted(p.name for p in (pasta / 'backups').iterdir()) == antes      # não fez cópia do estragado
    caixa = MagicMock(return_value=7)                        # "Não"
    monkeypatch.setattr(app, 'caixa', caixa)
    assert app.preparar_banco() is False
    assert banco.DB.exists() == (como != 'sumido') and not banco.planilha_em_espera()
    caixa.return_value = 6                                   # "Sim"
    perguntas = caixa.call_count
    assert app.preparar_banco() is True and caixa.call_count == perguntas + 1
    assert _dias() == ['2026-12-01']
    if como != 'sumido':
        assert list(pasta.glob('banco-estragado-*.sqlite3'))


def test_primeira_instalacao_continua_criando_o_banco(pasta):
    _estragar(banco.DB, 'sumido')
    banco.preparar()
    assert _dias() == []


def test_banco_de_programa_mais_novo_e_recusado(pasta, monkeypatch):
    con = sqlite3.connect(banco.DB)
    con.execute(f'PRAGMA user_version={banco.VERSAO_BANCO + 1}')
    con.close()
    with pytest.raises(banco.BancoErro, match='mais antigo que os dados'):
        banco.preparar()
    caixa = MagicMock()
    monkeypatch.setattr(app, 'caixa', caixa)
    app.erro_inicializacao(banco.BancoErro('programa mais antigo que os dados'))
    assert 'Feche outras instâncias' not in caixa.call_args.args[0]


# ---------------------------------------------------------------- erro antes de o programa carregar
ENVOLTORIO = '''
import ctypes, runpy, sys, types
def caixa(dono, texto, titulo, tipo):
    print('CAIXA', texto)
    return 1
ctypes.windll = types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=caixa))
import os
if sys.argv[2]:
    sys.modules[sys.argv[2]] = None
sys.path.insert(0, os.path.dirname(sys.argv[1]))
runpy.run_path(sys.argv[1], run_name='__main__')
'''


@pytest.mark.skipif(os.name != 'nt', reason='a caixa de mensagem é do Windows')
@pytest.mark.parametrize('config_json,falta,esperado', [
    ('{"porta": 8799,}', '', 'erro de digitação'),
    ('{"porta": 8799}', 'moinho.servidor', 'Falta uma parte do programa')])
def test_erro_de_carga_mostra_caixa_e_grava_log(tmp_path, config_json, falta, esperado):
    (tmp_path / 'config.json').write_text(config_json, encoding='utf-8')
    r = subprocess.run([sys.executable, '-B', '-c', ENVOLTORIO, str(config.ROOT / 'app.py'), falta],
                       capture_output=True, timeout=60, check=False,
                       env={**os.environ, 'MOINHO_DADOS': str(tmp_path), 'PYTHONIOENCODING': 'utf-8'})
    saida = r.stdout.decode('utf-8', 'replace')
    assert r.returncode == 1 and 'CAIXA' in saida and esperado in saida, r.stderr
    assert 'Traceback' in (tmp_path / 'programa.log').read_text(encoding='utf-8')


# ---------------------------------------------------------------- abrir duas vezes
def test_segunda_copia_nao_toca_no_banco(monkeypatch):
    preparar, caixa = MagicMock(), MagicMock()
    monkeypatch.setattr(sys, 'argv', ['app.py'])
    monkeypatch.setattr(app, 'criar_servidor', MagicMock(side_effect=RuntimeError('porta ocupada')))
    monkeypatch.setattr(banco, 'preparar', preparar)
    monkeypatch.setattr(app, 'caixa', caixa)
    monkeypatch.setattr(app, 'ja_e_o_moinho', lambda: True)
    monkeypatch.setattr(app, 'trazer_para_frente', lambda: False)
    app.main()
    assert caixa.call_args.args[0] == 'O Moinho já está aberto.' and not preparar.called
    caixa.reset_mock()
    monkeypatch.setattr(app, 'trazer_para_frente', lambda: True)
    app.main()
    assert not caixa.called and not preparar.called
    monkeypatch.setattr(app, 'ja_e_o_moinho', lambda: False)       # outro programa na porta: erro de sempre
    with pytest.raises(RuntimeError):
        app.main()


@pytest.mark.parametrize('pagina,esperado', [(b'<title>O Moinho | Gastos</title>', True), (b'<title>x</title>', False)])
def test_reconhece_quem_esta_na_porta(monkeypatch, pagina, esperado):
    class Pagina(BaseHTTPRequestHandler):
        def do_GET(self):  # pylint: disable=invalid-name
            self.send_response(200)
            self.end_headers()
            self.wfile.write(pagina)

        def log_message(self, *a):  # pylint: disable=arguments-differ
            pass
    servidor = HTTPServer(('127.0.0.1', 0), Pagina)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    monkeypatch.setattr(app, 'PORTA', servidor.server_address[1])
    try:
        assert app.ja_e_o_moinho() is esperado
    finally:
        servidor.shutdown()
        servidor.server_close()


def test_abrir_a_porta_nao_cria_banco_quando_o_arquivo_sumiu(monkeypatch, tmp_path):
    """A porta abre antes da conferência do banco: se ela criasse um vazio, o backup não seria oferecido."""
    from moinho import servidor
    monkeypatch.setattr(banco, 'DB', tmp_path / 'gastos.sqlite3')
    monkeypatch.setattr(servidor, 'Servidor', MagicMock())
    servidor.criar_servidor()
    assert not (tmp_path / 'gastos.sqlite3').exists()
