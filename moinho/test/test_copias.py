"""Cópias de segurança: avisos de falha e de espaço, banco grande e restauração. Tudo em pasta temporária."""
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access,unused-argument
from collections import namedtuple
import json
from unittest.mock import MagicMock

import pytest

from moinho import rotas
from moinho.boletos import enviar
from moinho.fiscal import fila
from moinho.nucleo import backup, banco
from moinho.telas import copias, inicio
from moinho.test.apoio_copias import _compra, _dias, _pref, pasta  # noqa: F401  pylint: disable=unused-import


# ---------------------------------------------------------------- avisos das cópias
def test_falha_de_backup_aparece_e_some_quando_volta_a_dar_certo(pasta, monkeypatch):
    original = backup.copiar_banco
    monkeypatch.setattr(backup, 'copiar_banco', MagicMock(side_effect=OSError('disco cheio')))
    backup.avisar_mudanca()
    backup.finalizar()
    assert any('FALHOU' in a and 'disco cheio' in a for a in backup.avisos())
    with banco.transacao() as c:
        assert any('disco cheio' in a for a in rotas.GET['/api/backup/situacao'](c, {})['avisos'])
        assert any('disco cheio' in a for a in inicio.inicio(c, {})['copias']['avisos'])
    monkeypatch.setattr(backup, 'copiar_banco', original)
    backup.fazer_backup()
    assert not any('FALHOU' in a for a in backup.avisos()) and backup.ultimo_backup()


def test_pouco_espaco_no_disco(pasta, monkeypatch):
    uso = namedtuple('uso', 'total used free')
    monkeypatch.setattr(backup.shutil, 'disk_usage', lambda p: uso(10**12, 0, 3 * 1024**3))
    assert not backup.avisos()
    monkeypatch.setattr(backup.shutil, 'disk_usage', lambda p: uso(10**12, 0, 1024**3))
    assert 'Pouco espaço' in backup.avisos()[0]


def test_aviso_de_copias_so_neste_computador_uma_vez(pasta):
    with banco.transacao() as c:
        assert copias.avisos(c)['sem_extra']
        copias.aviso_visto(c, {})
        assert not copias.avisos(c)['sem_extra']


def test_banco_grande_faz_menos_copias_automaticas(pasta, monkeypatch):
    for dia in range(1, 29):
        for hora in ('10', '12'):
            (pasta / 'backups').mkdir(exist_ok=True)
            (pasta / 'backups' / f'auto-202612{dia:02d}-{hora}0000.sqlite3').write_bytes(b'x')
    monkeypatch.setattr(backup, 'BANCO_GRANDE', 1)
    backup.rotacionar(pasta / 'backups', backup.datetime(2026, 12, 28, 15))
    nomes = sorted(p.name for p in (pasta / 'backups').glob('auto-*'))
    assert 'auto-20261214-120000.sqlite3' in nomes and 'auto-20261213-120000.sqlite3' not in nomes
    assert 'auto-20261220-100000.sqlite3' not in nomes      # 1 por dia; só as 8 últimas ficam todas
    assert 'auto-20261225-100000.sqlite3' in nomes
    backup.backup_apos_mudanca()
    backup.avisar_mudanca()
    assert backup._agenda['timer'].interval > 3000          # espaçado, mas fecha com cópia (finalizar)
    assert 'por hora' in backup.situacao()['retencao']


# ---------------------------------------------------------------- restaurar pela tela
def test_restaurar_volta_os_dados_e_segura_a_planilha(pasta):
    _pref('boletos_planilha', str(pasta / 'controle.xlsx'))
    _compra('2026-12-01')
    with banco.transacao() as c:        # um pedido velho esperando para ir à planilha
        c.execute("INSERT INTO boletos(origem,empresa,valor,criado) VALUES('manual','TESTE',100,'2026-12-01')")
        c.execute("INSERT INTO boletos_envio VALUES(1,'lancar','')")
    alvo = backup.fazer_backup(True)
    _compra('2026-12-02')
    with banco.transacao() as c:
        lista = rotas.GET['/api/backups'](c, {})['copias']
    item = next(x for x in lista if x['nome'] == alvo.name)
    assert (item['compras'], item['ultima_compra']) == (1, '2026-12-01') and item['tamanho'] > 0
    r = rotas.ESPECIAIS['/api/backup/restaurar']({'nome': alvo.name})
    assert _dias() == ['2026-12-01'] and r['planilha_em_espera']
    assert r['antes'].startswith('antes-restaurar-')
    assert banco.abrir_copia(pasta / 'backups' / r['antes']).execute(
        'SELECT COUNT(*) FROM purchases').fetchone()[0] == 2
    with banco.transacao() as c:
        assert c.execute('SELECT COUNT(*) FROM boletos_envio').fetchone()[0] == 0
    with pytest.raises(enviar.EmEspera, match='em espera'):
        enviar._trocar(pasta / 'controle.xlsx', b'', b'novo')
    rotas.ESPECIAIS['/api/backup/liberar-planilha']({})
    assert not banco.planilha_em_espera()


def test_restaurar_so_aceita_nome_da_lista_e_copia_boa(pasta):
    _compra('2026-12-01')
    fora = pasta / 'fora.sqlite3'
    fora.write_bytes(backup.fazer_backup(True).read_bytes())
    for nome in (str(fora), '../fora.sqlite3', 'nao-existe.sqlite3', None, 7):
        with pytest.raises(ValueError, match='não está na pasta'):
            copias.restaurar({'nome': nome})
    (pasta / 'backups' / 'manual-20260101-000000.sqlite3').write_bytes(b'lixo' * 300)
    with pytest.raises(ValueError, match='estragada'):
        copias.restaurar({'nome': 'manual-20260101-000000.sqlite3'})
    assert _dias() == ['2026-12-01'] and not banco.planilha_em_espera()


def test_restaurar_espera_a_consulta_a_sefaz(pasta, monkeypatch):
    alvo = backup.fazer_backup(True)
    _compra('2026-12-01')
    monkeypatch.setattr(copias, 'ESPERA_FILA', 0.1)
    with fila._TRAVA_PASSO:
        with pytest.raises(ValueError, match='consulta'):
            copias.restaurar({'nome': alvo.name})
    assert _dias() == ['2026-12-01']


def test_falha_no_meio_da_restauracao_volta_ao_que_era(pasta, monkeypatch):
    alvo = backup.fazer_backup(True)
    _compra('2026-12-01')
    monkeypatch.setattr(banco, 'preparar', MagicMock(side_effect=banco.MigracaoErro('falhou')))
    with pytest.raises(ValueError, match='continuam como estavam'):
        copias.restaurar({'nome': alvo.name})
    assert _dias() == ['2026-12-01'] and not banco.planilha_em_espera()


def test_rotas_novas_passam_pelo_servidor_como_json(pasta):
    with banco.transacao() as c:
        for caminho in ('/api/backup/situacao', '/api/backups'):
            json.dumps(rotas.GET[caminho](c, {}))
