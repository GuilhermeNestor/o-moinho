"""Testes do backup: cópia consistente, debounce, retenção, manuais preservados e pasta extra."""
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access
from datetime import datetime, timedelta
import sqlite3
import threading
import time

import pytest

from moinho.nucleo import backup, banco


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    """Backups numa pasta temporária; limpa a preferência de pasta extra e o agendamento no final."""
    monkeypatch.setattr(backup, 'BACKUPS', tmp_path / 'backups')
    monkeypatch.setattr(backup, 'ESPERA', 0.15)
    monkeypatch.setattr(backup, 'ESPERA_MAXIMA', 60.0)
    yield tmp_path / 'backups'
    with banco.transacao() as c:
        c.execute("DELETE FROM preferencias WHERE chave='backup_pasta_extra'")
    with backup._trava_agenda:
        t, backup._agenda['timer'] = backup._agenda['timer'], None
    if t:
        t.cancel()
    backup._erros['extra'] = ''


def _extra(caminho):
    with banco.transacao() as c:
        banco.gravar_preferencia(c, 'backup_pasta_extra', str(caminho))


def test_backup_manual_e_uma_copia_valida(pasta):
    alvo = backup.fazer_backup(agora_mesmo=True)
    assert alvo.parent == pasta and alvo.name.startswith('manual-')
    con = sqlite3.connect(alvo)
    assert con.execute('SELECT COUNT(*) FROM sqlite_master').fetchone()[0] > 5
    assert con.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    con.close()
    assert not list(pasta.glob('*.tmp'))


def test_dois_backups_manuais_no_mesmo_segundo_nao_se_sobrescrevem(pasta):
    a, b = backup.fazer_backup(True), backup.fazer_backup(True)
    assert a != b and a.exists() and b.exists()


def test_automatico_do_dia_so_uma_vez(pasta):
    a = backup.fazer_backup()
    assert a.name.startswith('auto-') and backup.fazer_backup() == a
    assert len(list(pasta.glob('auto-*'))) == 1


def test_50_gravacoes_em_sequencia_geram_um_backup(pasta, monkeypatch):
    feitos = []
    monkeypatch.setattr(backup, 'backup_apos_mudanca', lambda: feitos.append(time.monotonic()))
    for _ in range(50):
        backup.avisar_mudanca()
    assert backup.pendente() and not feitos          # não faz na hora: a resposta não espera
    time.sleep(0.6)
    assert len(feitos) == 1 and not backup.pendente()
    backup.avisar_mudanca()
    time.sleep(0.5)
    assert len(feitos) == 2


def test_gravacoes_sem_parar_nao_adiam_para_sempre(pasta, monkeypatch):
    feitos = []
    monkeypatch.setattr(backup, 'ESPERA', 0.3)
    monkeypatch.setattr(backup, 'ESPERA_MAXIMA', 0.5)
    monkeypatch.setattr(backup, 'backup_apos_mudanca', lambda: feitos.append(1))
    fim = time.monotonic() + 1.2
    while time.monotonic() < fim:
        backup.avisar_mudanca()
        time.sleep(0.05)
    assert feitos


def test_backup_de_verdade_depois_da_mudanca(pasta):
    backup.avisar_mudanca()
    time.sleep(0.8)
    assert len(list(pasta.glob('auto-*.sqlite3'))) == 1


def test_finalizar_faz_o_backup_pendente(pasta):
    backup.avisar_mudanca()
    backup.finalizar()
    assert not backup.pendente() and len(list(pasta.glob('auto-*.sqlite3'))) == 1
    backup.finalizar()                                # sem nada pendente: não faz outro
    assert len(list(pasta.glob('auto-*.sqlite3'))) == 1


def test_nunca_dois_backups_ao_mesmo_tempo(pasta, monkeypatch):
    agora, maximo, trava = [0], [0], threading.Lock()
    original = backup.copiar_banco

    def lento(origem, alvo):
        with trava:
            agora[0] += 1
            maximo[0] = max(maximo[0], agora[0])
        time.sleep(0.05)
        try:
            return original(origem, alvo)
        finally:
            with trava:
                agora[0] -= 1
    monkeypatch.setattr(backup, 'copiar_banco', lento)
    fios = [threading.Thread(target=backup.backup_apos_mudanca) for _ in range(5)]
    for f in fios:
        f.start()
    for f in fios:
        f.join()
    assert maximo[0] == 1 and len(list(pasta.glob('auto-*.sqlite3'))) == 5


def _criar(pasta, nome):
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_bytes(b'x')


def test_retencao_com_datas_simuladas(pasta):
    agora = datetime(2026, 12, 18, 15, 0)
    for atras in range(0, 80):                                  # 80 dias, 3 cópias por dia
        d = datetime(2026, 12, 18) - timedelta(days=atras)
        for hora in ('100000', '120000', '140000'):
            _criar(pasta, f'auto-{d:%Y%m%d}-{hora}.sqlite3')
    _criar(pasta, 'manual-20260101-090000.sqlite3')
    _criar(pasta, 'antes-v10-20260102-090000.sqlite3')
    _criar(pasta, 'gastos-2026-01-15.sqlite3')                  # backup da 0.10.0
    _criar(pasta, 'gastos-2026-01-16.sqlite3')
    backup.rotacionar(pasta, agora)
    nomes = {p.name for p in pasta.glob('*.sqlite3')}
    assert 'manual-20260101-090000.sqlite3' in nomes and 'antes-v10-20260102-090000.sqlite3' in nomes
    autos = sorted(n for n in nomes if n.startswith('auto-'))
    # as 20 mais novas ficam todas
    todas_novas = [f'auto-{datetime(2026, 12, 18) - timedelta(days=a):%Y%m%d}-{h}.sqlite3'
                   for a in range(0, 7) for h in ('100000', '120000', '140000')]
    assert set(sorted(todas_novas)[-20:]) <= set(autos)
    # 1 por dia entre 20 e 30 dias atrás: só a mais nova do dia
    assert 'auto-20261125-140000.sqlite3' in nomes
    assert 'auto-20261125-100000.sqlite3' not in nomes and 'auto-20261125-120000.sqlite3' not in nomes
    # mais velho que 30 dias: 1 por mês (a mais nova do mês), o resto sai
    assert 'auto-20261031-140000.sqlite3' in nomes and 'auto-20261031-100000.sqlite3' not in nomes
    assert 'auto-20261015-140000.sqlite3' not in nomes
    assert 'auto-20260930-140000.sqlite3' in nomes
    # um mês antigo continua representado para sempre
    assert any(n.startswith('auto-202610') for n in autos) and any(n.startswith('auto-202609') for n in autos)
    # backups da 0.10.0 nunca são apagados (mesmo dois no mesmo mês)
    assert {'gastos-2026-01-15.sqlite3', 'gastos-2026-01-16.sqlite3'} <= nomes


def test_rotacao_nao_mexe_em_arquivos_desconhecidos(pasta):
    _criar(pasta, 'leia-me.txt')
    _criar(pasta, 'auto-lixo.sqlite3')
    for i in range(30):
        _criar(pasta, f'auto-20260101-{i:06d}.sqlite3')
    backup.rotacionar(pasta, datetime(2026, 12, 18))
    assert (pasta / 'leia-me.txt').exists() and (pasta / 'auto-lixo.sqlite3').exists()


def test_manuais_nao_contam_no_limite(pasta):
    for i in range(25):
        _criar(pasta, f'manual-20260101-{i:06d}.sqlite3')
    for i in range(20):
        _criar(pasta, f'auto-20261217-{i:06d}.sqlite3')
    backup.rotacionar(pasta, datetime(2026, 12, 18))
    assert len(list(pasta.glob('manual-*'))) == 25 and len(list(pasta.glob('auto-*'))) == 20


def test_pasta_extra_recebe_copia(pasta, tmp_path):
    extra = tmp_path / 'pendrive'
    extra.mkdir()
    _extra(extra)
    alvo = backup.backup_apos_mudanca()
    assert (extra / alvo.name).exists()
    assert backup.situacao()['pasta_extra'] == str(extra) and backup.situacao()['erro_pasta_extra'] == ''


def test_pasta_extra_inexistente_nao_quebra(pasta, tmp_path):
    _extra(tmp_path / 'nao-existe')
    alvo = backup.backup_apos_mudanca()
    assert alvo.exists()
    assert 'não existe' in backup.situacao()['erro_pasta_extra']
    assert not (tmp_path / 'nao-existe').exists()


def test_pasta_extra_que_e_um_arquivo_nao_quebra(pasta, tmp_path):
    arquivo = tmp_path / 'arquivo.txt'
    arquivo.write_text('x')
    _extra(arquivo)
    assert backup.backup_apos_mudanca().exists() and backup.situacao()['erro_pasta_extra']


def test_pasta_extra_sem_permissao_nao_quebra(pasta, tmp_path, monkeypatch):
    extra = tmp_path / 'sem-permissao'
    extra.mkdir()
    _extra(extra)

    def nega(*_):
        raise PermissionError('acesso negado')
    monkeypatch.setattr(backup.shutil, 'copy2', nega)
    assert backup.backup_apos_mudanca().exists()
    assert 'acesso negado' in backup.situacao()['erro_pasta_extra']


def test_situacao_tem_os_campos_combinados(pasta):
    s = backup.situacao()
    assert set(s) == {'ultimo', 'pasta', 'pasta_extra', 'onedrive', 'retencao', 'erro_pasta_extra'}
    assert s['ultimo'] is None and s['pasta'] == str(pasta) and s['onedrive'] is False
    backup.fazer_backup(True)
    assert len(backup.situacao()['ultimo']) == 16
