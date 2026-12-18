"""Backup do banco em dados/backups.

Tipos de arquivo (o prefixo diz de quem é):
- ``auto-AAAAMMDD-HHMMSS``   feito sozinho depois de mudanças (e ``gastos-AAAA-MM-DD`` da versão 0.10).
  Só estes passam pela rotação: últimos 20, 1 por dia nos últimos 30 dias e 1 por mês para sempre.
- ``manual-AAAAMMDD-HHMMSS`` botão "Fazer backup agora". Nunca é apagado.
- ``antes-vNN-AAAAMMDD-HHMMSS`` cópia feita antes de migrar o banco para uma versão nova. Nunca é apagada.

As cópias usam a API de backup do SQLite (consistente mesmo com o banco aberto em modo WAL).
Depois de cada gravação, o servidor chama ``avisar_mudanca()``: várias gravações seguidas geram um só backup
(espera alguns segundos de calma), numa thread, sem atrasar a resposta.
"""
from datetime import datetime, timedelta
from pathlib import Path
import re
import shutil
import sqlite3
import threading
import time

from moinho.nucleo.banco import conectar, ler_preferencia
from moinho.nucleo.config import BACKUPS, dentro_do_onedrive

ESPERA = 5.0              # segundos de calma depois da última gravação
ESPERA_MAXIMA = 60.0      # mesmo com gravações sem parar, faz o backup depois disto
ULTIMAS = 20              # backups "após mudança" mais recentes que sempre ficam
DIAS_DIARIOS = 30         # 1 por dia durante estes dias
RETENCAO = (f'Depois de cada mudança: as últimas {ULTIMAS} cópias, 1 por dia nos últimos {DIAS_DIARIOS} dias '
            'e 1 por mês para sempre. Cópias manuais e de atualização do banco nunca são apagadas.')

_AUTO = re.compile(r'^auto-(\d{8})-(\d{6})(?:-\d+)?\.sqlite3$')
_LEGADO = re.compile(r'^gastos-(\d{4})-(\d{2})-(\d{2})\.sqlite3$')

_trava_backup = threading.Lock()      # nunca dois backups ao mesmo tempo
_trava_agenda = threading.Lock()
_agenda = {'timer': None, 'primeira': 0.0}
_erros = {'extra': ''}


def _aviso(texto):
    print('Aviso:', texto, flush=True)


# ---------------------------------------------------------------- rotação
def _data_automatico(arquivo):
    """Data/hora de um backup automático pelo nome; None se o arquivo não é automático."""
    m = _AUTO.match(arquivo.name)
    if m:
        return datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S')
    m = _LEGADO.match(arquivo.name)
    if m:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 23, 59, 59)
    return None


def rotacionar(pasta=None, agora=None):
    """Apaga backups automáticos que sobraram. Devolve os arquivos apagados.

    Fica: os ULTIMAS mais recentes; o mais novo de cada dia nos últimos DIAS_DIARIOS dias; o mais novo
    de cada mês. Manuais e ``antes-vNN`` nunca entram aqui."""
    pasta = Path(pasta or BACKUPS)
    agora = agora or datetime.now()
    automaticos = sorted(((_data_automatico(p), p) for p in pasta.glob('*.sqlite3') if _data_automatico(p)),
                         key=lambda x: (x[0], x[1].name))
    manter = {p for _, p in automaticos[-ULTIMAS:]}
    limite = (agora - timedelta(days=DIAS_DIARIOS)).date()
    por_dia, por_mes = {}, {}
    for quando, p in automaticos:       # em ordem: o último de cada chave é o mais novo
        if quando.date() >= limite:
            por_dia[quando.date()] = p
        por_mes[(quando.year, quando.month)] = p
    manter |= set(por_dia.values()) | set(por_mes.values())
    apagados = []
    for _, p in automaticos:
        if p not in manter:
            p.unlink(missing_ok=True)
            apagados.append(p)
    return apagados


# ---------------------------------------------------------------- cópia
def copiar_banco(origem, alvo):
    """Copia o banco aberto ``origem`` para o arquivo ``alvo`` (API de backup do SQLite), de forma atômica."""
    alvo = Path(alvo)
    alvo.parent.mkdir(parents=True, exist_ok=True)
    tmp = alvo.with_name(alvo.name + '.tmp')
    destino = sqlite3.connect(tmp)
    try:
        origem.backup(destino)
    except BaseException:
        destino.close()
        tmp.unlink(missing_ok=True)
        raise
    destino.close()
    tmp.replace(alvo)
    return alvo


def _nome_livre(prefixo, agora):
    base = f'{prefixo}-{agora:%Y%m%d-%H%M%S}'
    alvo, n = BACKUPS / f'{base}.sqlite3', 1
    while alvo.exists():
        n += 1
        alvo = BACKUPS / f'{base}-{n}.sqlite3'
    return alvo


def pasta_extra():
    """Pasta extra configurada em Configurações (preferência backup_pasta_extra); '' se não houver."""
    origem = conectar()
    try:
        return ler_preferencia(origem, 'backup_pasta_extra', '').strip()
    finally:
        origem.close()


def _copiar_para_extra(arquivo, agora):
    """Cópia opcional para outra pasta. Se não der, registra e segue: o backup principal já existe."""
    try:
        extra = pasta_extra()
        _erros['extra'] = ''
        if not extra:
            return
        pasta = Path(extra)
        if not pasta.is_dir():
            raise OSError(f'a pasta {extra} não existe')
        shutil.copy2(arquivo, pasta / arquivo.name)
        rotacionar(pasta, agora)
    except (OSError, sqlite3.Error) as e:
        _erros['extra'] = f'Não foi possível copiar o backup para a pasta extra: {e}'
        _aviso(_erros['extra'])


def _criar(prefixo, agora=None):
    with _trava_backup:
        agora = agora or datetime.now()
        origem = conectar()
        try:
            alvo = copiar_banco(origem, _nome_livre(prefixo, agora))
        finally:
            origem.close()
        if prefixo == 'auto':
            rotacionar(BACKUPS, agora)
        _copiar_para_extra(alvo, agora)
        return alvo


def fazer_backup(agora_mesmo=False):
    """Cópia segura do banco. ``agora_mesmo=True`` é o botão (manual, nunca apagado);
    senão cria o automático do dia, se ainda não houver um hoje."""
    if agora_mesmo:
        return _criar('manual')
    hoje = datetime.now().date()
    existentes = sorted((d, p) for p in BACKUPS.glob('*.sqlite3') if (d := _data_automatico(p)) and d.date() == hoje)
    return existentes[-1][1] if existentes else _criar('auto')


def backup_apos_mudanca():
    """Backup automático feito depois de gravações (passa pela rotação)."""
    return _criar('auto')


# ---------------------------------------------------------------- debounce
def avisar_mudanca():
    """Chamado depois de cada gravação. Agenda um backup para depois de ESPERA segundos sem novas gravações."""
    with _trava_agenda:
        agora = time.monotonic()
        antigo = _agenda['timer']
        if antigo is None:
            _agenda['primeira'] = agora
        else:
            antigo.cancel()
        atraso = min(ESPERA, max(0.0, _agenda['primeira'] + ESPERA_MAXIMA - agora))
        timer = threading.Timer(atraso, _disparar)
        timer.daemon = True
        _agenda['timer'] = timer
        timer.start()


def _disparar():
    with _trava_agenda:
        if _agenda['timer'] is threading.current_thread():
            _agenda['timer'] = None
    try:
        backup_apos_mudanca()
    except (OSError, sqlite3.Error) as e:
        _aviso(f'backup automático falhou: {e}')


def pendente():
    """True se há um backup agendado e ainda não feito."""
    with _trava_agenda:
        return _agenda['timer'] is not None


def finalizar():
    """Ao fechar o programa: se havia um backup agendado, faz agora em vez de perder a mudança."""
    with _trava_agenda:
        timer, _agenda['timer'] = _agenda['timer'], None
    if timer is not None:
        timer.cancel()
        try:
            backup_apos_mudanca()
        except (OSError, sqlite3.Error) as e:
            _aviso(f'backup ao fechar falhou: {e}')


# ---------------------------------------------------------------- consulta
def ultimo_backup():
    """Data e hora ('AAAA-MM-DD HH:MM') do backup mais recente de qualquer tipo; None se não houver."""
    copias = sorted(BACKUPS.glob('*.sqlite3'), key=lambda p: p.stat().st_mtime)
    if not copias:
        return None
    return datetime.fromtimestamp(copias[-1].stat().st_mtime).strftime('%Y-%m-%d %H:%M')


def situacao():
    """Resumo para a tela de Configurações:
    {'ultimo', 'pasta', 'pasta_extra', 'onedrive', 'retencao', 'erro_pasta_extra'}."""
    return {'ultimo': ultimo_backup(), 'pasta': str(BACKUPS), 'pasta_extra': pasta_extra(),
            'onedrive': dentro_do_onedrive(), 'retencao': RETENCAO, 'erro_pasta_extra': _erros['extra']}


def backup_periodico():
    """Garante ao menos um backup por dia mesmo sem gravações (verifica a cada hora)."""
    while True:
        try:
            fazer_backup()
        except (OSError, sqlite3.Error) as e:
            _aviso(f'backup automático falhou: {e}')
        time.sleep(3600)
