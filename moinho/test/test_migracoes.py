"""Testes da migração do banco: backup antes, conferência de contagens e somas, restauração em caso de erro."""
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access
from datetime import datetime
import sqlite3

import pytest

from moinho.nucleo import backup, banco

V10 = ('fila_sefaz', 'correcoes', 'vocabulario', 'analise_item', 'marcas', 'bases')


def _criar_v9(arquivo, com_dados=True):
    """Banco 'versão 9' sintético (sem as tabelas da v10), com dados fictícios."""
    con = sqlite3.connect(arquivo)
    con.executescript(banco.ESQUEMA)
    for t in V10:
        con.execute(f'DROP TABLE {t}')
    if com_dados:
        con.executescript('''
            INSERT INTO suppliers VALUES(1,'FORNECEDOR TESTE A','12345678000195','nfe'),(2,'MERCADO TESTE','','manual');
            INSERT INTO products(id,name,unit) VALUES(1,'LEITE ITALAC 1L INTEGRAL C/TAMPA','UN'),(2,'LIMAO kg','KG');
            INSERT INTO purchases(id,source,ref,day,supplier_id,total) VALUES
                (1,'NF-e','REF1','2026-11-01',1,1250),(2,'Manual',NULL,'2026-11-02',2,3559),(3,'Manual',NULL,'2026-11-03',2,1);
            INSERT INTO items(id,purchase_id,product_id,description,unit,qty,price,total) VALUES
                (1,1,1,'LEITE ITALAC 1L INTEGRAL C/TAMPA','UN','2','6.25',1250),
                (2,2,2,'LIMAO kg','KG','2.74','12.989051',3559),(3,3,2,'LIMAO kg','KG','0.01','1',1);
            INSERT INTO documents(hash,ref,kind,xml,day,supplier,total) VALUES('h1','REF1','nota','<x/>','2026-11-01','A',1250);
            INSERT INTO pessoal(tipo,dia,nome,funcao,valor) VALUES('funcionarios','2026-11-05','Ana','Cozinha',150000),
                ('extras','2026-11-06','Bia','',8000);
            INSERT INTO anexos(purchase_id,nome,tipo,tamanho,dados,criado) VALUES(1,'a.pdf','application/pdf',3,x'255044','2026-11-01');
            INSERT INTO regras_area VALUES('leite','Cozinha');
            INSERT INTO regras_sub VALUES('limao','Cozinha','Hortifruti');
        ''')
    con.execute('PRAGMA user_version=9')
    con.commit()
    con.close()


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    """Aponta o banco e os backups para uma pasta temporária."""
    monkeypatch.setattr(banco, 'DATA', tmp_path)
    monkeypatch.setattr(banco, 'DB', tmp_path / 'gastos.sqlite3')
    monkeypatch.setattr(banco, 'BACKUPS', tmp_path / 'backups')
    monkeypatch.setattr(backup, 'BACKUPS', tmp_path / 'backups')
    return tmp_path


def _estado(arquivo):
    con = sqlite3.connect(arquivo)
    con.row_factory = sqlite3.Row
    try:
        return banco.contagens(con), con.execute('PRAGMA user_version').fetchone()[0]
    finally:
        con.close()


def test_migra_v9_para_v10_sem_perder_nada(pasta):
    _criar_v9(pasta / 'gastos.sqlite3')
    antes, versao = _estado(pasta / 'gastos.sqlite3')
    assert versao == 9 and antes['purchases'] == 3 and antes['soma purchases.total'] == 4810
    assert antes['soma items.total'] == 4810 and antes['anexos'] == 1 and antes['regras_sub'] == 1
    banco.preparar()
    depois, versao = _estado(pasta / 'gastos.sqlite3')
    assert versao == banco.VERSAO_BANCO and depois == antes
    copias = list((pasta / 'backups').glob(f'antes-v{banco.VERSAO_BANCO}-*.sqlite3'))
    assert len(copias) == 1
    assert _estado(copias[0]) == (antes, 9)       # a cópia é do banco como era
    con = sqlite3.connect(pasta / 'gastos.sqlite3')
    assert con.execute("SELECT 1 FROM sqlite_master WHERE name='analise_item'").fetchone()
    con.close()


def test_copia_antes_da_migracao_nunca_e_apagada_pela_rotacao(pasta):
    _criar_v9(pasta / 'gastos.sqlite3')
    banco.preparar()
    pastab = pasta / 'backups'
    for dia in range(1, 29):                       # 28 automáticos: obriga a rotação a apagar
        (pastab / f'auto-202601{dia:02d}-100000.sqlite3').write_bytes(b'x')
    (pastab / 'manual-20260101-100000.sqlite3').write_bytes(b'x')
    backup.rotacionar(pastab, datetime(2026, 12, 18))
    assert list(pastab.glob('antes-v*.sqlite3')) and (pastab / 'manual-20260101-100000.sqlite3').exists()


def test_divergencia_nas_contagens_restaura_e_para(pasta, monkeypatch):
    _criar_v9(pasta / 'gastos.sqlite3')
    antes = _estado(pasta / 'gastos.sqlite3')

    def estraga(c):
        c.execute('DELETE FROM items WHERE id=3')      # some um item: contagem diverge
    monkeypatch.setattr(banco, '_migrar_v10', estraga)
    with pytest.raises(banco.MigracaoErro, match='restaurado'):
        banco.preparar()
    assert _estado(pasta / 'gastos.sqlite3') == antes     # voltou ao que era, ainda versão 9
    assert len(list((pasta / 'backups').glob('antes-v*.sqlite3'))) == 1


def test_divergencia_nas_somas_em_centavos_restaura(pasta, monkeypatch):
    _criar_v9(pasta / 'gastos.sqlite3')
    antes = _estado(pasta / 'gastos.sqlite3')
    monkeypatch.setattr(banco, '_migrar_v10', lambda c: c.execute('UPDATE purchases SET total=total+1 WHERE id=1'))
    with pytest.raises(banco.MigracaoErro, match='soma purchases.total'):
        banco.preparar()
    assert _estado(pasta / 'gastos.sqlite3') == antes


def test_erro_no_meio_da_migracao_restaura(pasta, monkeypatch):
    _criar_v9(pasta / 'gastos.sqlite3')
    antes = _estado(pasta / 'gastos.sqlite3')

    def quebra(c):
        c.execute("INSERT INTO pessoal(tipo,dia,nome,funcao,valor) VALUES('extras','2026-11-07','Cris','',100)")
        c.commit()
        raise RuntimeError('falha simulada')
    monkeypatch.setattr(banco, '_migrar_v10', quebra)
    with pytest.raises(banco.MigracaoErro, match='falha simulada'):
        banco.preparar()
    assert _estado(pasta / 'gastos.sqlite3') == antes


def test_banco_sem_dados_nao_gera_backup(pasta):
    _criar_v9(pasta / 'gastos.sqlite3', com_dados=False)
    banco.preparar()
    assert _estado(pasta / 'gastos.sqlite3')[1] == banco.VERSAO_BANCO
    assert not (pasta / 'backups').exists() or not list((pasta / 'backups').glob('*'))


def test_banco_novo_nao_gera_backup(pasta):
    banco.preparar()
    assert not (pasta / 'backups').exists() or not list((pasta / 'backups').glob('*'))


def test_banco_ja_na_versao_atual_nao_gera_backup(pasta):
    _criar_v9(pasta / 'gastos.sqlite3')
    banco.preparar()
    n = len(list((pasta / 'backups').glob('*.sqlite3')))
    banco.preparar()
    assert len(list((pasta / 'backups').glob('*.sqlite3'))) == n
