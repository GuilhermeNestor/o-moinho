"""Gravação na planilha de boletos: corte no meio, arquivo ilegível e fechar o programa."""
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access,unused-argument
import threading
import time

import pytest

from moinho.boletos import enviar
from moinho.nucleo import banco, config
from moinho.test.test_vendas import escrever_xlsx


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    for modulo, nome, valor in ((banco, 'DATA', tmp_path), (banco, 'DB', tmp_path / 'gastos.sqlite3'),
                                (banco, 'BACKUPS', tmp_path / 'backups'), (config, 'DATA', tmp_path)):
        monkeypatch.setattr(modulo, nome, valor)
    banco.preparar()
    return tmp_path


def _pref(chave, valor=None):
    with banco.transacao() as c:
        if valor is None:
            return banco.ler_preferencia(c, chave)
        banco.gravar_preferencia(c, chave, valor)
        return valor


# ---------------------------------------------------------------- gravação na planilha
def _planilha(pasta):
    arquivo = pasta / 'controle.xlsx'
    escrever_xlsx(arquivo, {'JANEIRO': {'A1': 'antes'}})
    return arquivo, arquivo.read_bytes()


@pytest.fixture
def sem_excel(monkeypatch):
    monkeypatch.setattr(enviar, '_aberta_no_excel', lambda nome: False)


def test_gravacao_cortada_no_meio_volta_a_copia_no_mesmo_arquivo(pasta, sem_excel, monkeypatch):
    arquivo, antes = _planilha(pasta)
    identidade = arquivo.stat().st_ino

    def corta(f, conteudo):
        f.seek(0)
        f.write(conteudo[:len(conteudo) // 2])
        raise KeyboardInterrupt        # o computador desligou: nada mais roda
    with monkeypatch.context() as m:
        m.setattr(enviar, '_regravar', corta)
        with pytest.raises(KeyboardInterrupt):
            enviar._trocar(arquivo, antes, b'N' * len(antes))
    assert arquivo.read_bytes() != antes
    enviar.recuperar()
    assert arquivo.read_bytes() == antes and arquivo.stat().st_ino == identidade
    assert not enviar._marca().exists()


def test_recuperar_nao_mexe_em_planilha_que_abre(pasta, sem_excel):
    arquivo, antes = _planilha(pasta)
    copia = enviar._copia(arquivo, antes)
    escrever_xlsx(arquivo, {'JANEIRO': {'A1': 'mudada por outra pessoa'}})
    depois = arquivo.read_bytes()
    enviar._anotar_gravacao(arquivo, copia)
    enviar.recuperar()
    assert arquivo.read_bytes() == depois and not enviar._marca().exists()


def test_planilha_ilegivel_aponta_a_ultima_copia(pasta):
    arquivo, antes = _planilha(pasta)
    copia = enviar._copia(arquivo, antes)
    _pref('boletos_planilha', str(arquivo))
    arquivo.write_bytes(antes[:40])
    enviar._avisar_ilegivel()
    assert str(copia) in _pref('boletos_motivo')


def test_fechar_espera_a_gravacao_com_limite(pasta, monkeypatch):
    monkeypatch.setattr(enviar, '_THREAD', [])
    terminou = []

    def gravar():
        with enviar._gravando:
            pronto.set()
            time.sleep(0.4)
            terminou.append(1)
    pronto = threading.Event()
    t = threading.Thread(target=gravar)
    t.start()
    pronto.wait()
    enviar.parar(10)
    assert terminou
    t.join()
    with enviar._gravando:
        ini = time.monotonic()
        enviar.parar(0.2)
        assert time.monotonic() - ini < 3
    enviar._parar.clear()
    enviar._acordar.clear()
