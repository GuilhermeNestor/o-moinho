"""Apoio dos testes de cópias e de abertura: banco e backups numa pasta própria."""
# pylint: disable=missing-function-docstring,protected-access
import pytest

from moinho.nucleo import backup, banco, config


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    """Banco, backups e dados numa pasta própria."""
    for modulo, nome, valor in ((banco, 'DATA', tmp_path), (banco, 'DB', tmp_path / 'gastos.sqlite3'),
                                (banco, 'BACKUPS', tmp_path / 'backups'), (backup, 'BACKUPS', tmp_path / 'backups'),
                                (config, 'DATA', tmp_path)):
        monkeypatch.setattr(modulo, nome, valor)
    monkeypatch.setattr(backup, '_erros', {'extra': '', 'backup': ''})
    monkeypatch.setattr(backup, '_agenda', {'timer': None, 'primeira': 0.0, 'ultimo_auto': None})
    banco.preparar()
    yield tmp_path
    backup.cancelar_agendado()


def _compra(dia, total=1000):
    with banco.transacao() as c:
        c.execute("INSERT OR IGNORE INTO suppliers(id,name,doc,kind) VALUES(1,'TESTE','','manual')")
        c.execute("INSERT INTO purchases(source,day,supplier_id,total) VALUES('Manual',?,?,?)", (dia, 1, total))


def _dias():
    with banco.transacao() as c:
        return [r[0] for r in c.execute('SELECT day FROM purchases ORDER BY day')]


def _pref(chave, valor=None):
    with banco.transacao() as c:
        if valor is None:
            return banco.ler_preferencia(c, chave)
        banco.gravar_preferencia(c, chave, valor)
        return valor
