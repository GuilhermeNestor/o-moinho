"""Backup do banco em dados/backups.

Tipos de arquivo (o prefixo diz de quem é):
- ``auto-AAAAMMDD-HHMMSS``   feito sozinho depois de mudanças.
  Só estes passam pela rotação: últimos 20, 1 por dia nos últimos 30 dias e 1 por mês para sempre.
- ``manual-AAAAMMDD-HHMMSS`` botão "Fazer backup agora". Nunca é apagado.
- ``antes-vNN-AAAAMMDD-HHMMSS`` cópia feita antes de migrar o banco para uma versão nova. Nunca é apagada.
- ``antes-restaurar-AAAAMMDD-HHMMSS`` o banco como estava antes de restaurar uma cópia. Nunca é apagada.
- ``gastos-AAAA-MM-DD`` backups da versão 0.10. Ficam como estão: nunca são apagados.

As cópias usam a API de backup do SQLite (consistente mesmo com o banco aberto em modo WAL).
Com o banco acima de 100 MB (fotos anexadas) os automáticos ficam mais espaçados (um por hora) e menos
retidos (8 mais recentes e 1 por dia em 14 dias); continua pelo menos um por dia.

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

from moinho.nucleo import banco
from moinho.nucleo.banco import conectar, ler_preferencia
from moinho.nucleo.config import BACKUPS, dentro_do_onedrive
from moinho.nucleo.registro import registrar

ESPERA = 5.0              # segundos de calma depois da última gravação
ESPERA_MAXIMA = 60.0      # mesmo com gravações sem parar, faz o backup depois disto
ULTIMAS = 20              # backups "após mudança" mais recentes que sempre ficam
DIAS_DIARIOS = 30         # 1 por dia durante estes dias
RETENCAO = (f'Depois de cada mudança: as últimas {ULTIMAS} cópias, 1 por dia nos últimos {DIAS_DIARIOS} dias '
            'e 1 por mês para sempre. Cópias manuais e de atualização do banco nunca são apagadas.')

BANCO_GRANDE = 100 * 1024 * 1024     # acima disto cada cópia pesa: menos cópias automáticas
INTERVALO_GRANDE = 3600.0            # intervalo mínimo entre automáticos com o banco grande
ULTIMAS_GRANDE = 8
DIAS_GRANDE = 14
POUCO_ESPACO = 2 * 1024 ** 3         # avisar com menos de 2 GB livres
RETENCAO_GRANDE = ('O banco passou de 100 MB: no máximo uma cópia automática por hora, guardando as últimas 8, '
                   '1 por dia nos últimos 14 dias e 1 por mês. Cópias manuais nunca são apagadas.')

_AUTO = re.compile(r'^auto-(\d{8})-(\d{6})(?:-\d+)?\.sqlite3$')

_trava_backup = threading.Lock()      # nunca dois backups ao mesmo tempo
_trava_agenda = threading.Lock()
_agenda = {'timer': None, 'primeira': 0.0, 'ultimo_auto': None}
_erros = {'extra': '', 'backup': ''}


def _aviso(texto):
    registrar('Aviso: ' + texto)


def _banco_grande():
    try:
        return banco.DB.stat().st_size > BANCO_GRANDE
    except OSError:
        return False


# ---------------------------------------------------------------- rotação
def _data_automatico(arquivo):
    """Data/hora de um backup automático pelo nome; None se o arquivo não é automático."""
    m = _AUTO.match(arquivo.name)
    if m:
        return datetime.strptime(m.group(1) + m.group(2), '%Y%m%d%H%M%S')
    return None


def rotacionar(pasta=None, agora=None):
    """Apaga backups automáticos que sobraram. Devolve os arquivos apagados.

    Fica: os ULTIMAS mais recentes; o mais novo de cada dia nos últimos DIAS_DIARIOS dias; o mais novo
    de cada mês. Manuais e ``antes-vNN`` nunca entram aqui."""
    pasta = Path(pasta or BACKUPS)
    agora = agora or datetime.now()
    grande = _banco_grande()
    ultimas, dias = (ULTIMAS_GRANDE, DIAS_GRANDE) if grande else (ULTIMAS, DIAS_DIARIOS)
    automaticos = sorted(((_data_automatico(p), p) for p in pasta.glob('*.sqlite3') if _data_automatico(p)),
                         key=lambda x: (x[0], x[1].name))
    manter = {p for _, p in automaticos[-ultimas:]}
    limite = (agora - timedelta(days=dias)).date()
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
        try:
            origem = conectar()
            try:
                alvo = copiar_banco(origem, _nome_livre(prefixo, agora))
            finally:
                origem.close()
            if prefixo == 'auto':
                _agenda['ultimo_auto'] = time.monotonic()
                rotacionar(BACKUPS, agora)
        except (OSError, sqlite3.Error) as e:
            _erros['backup'] = f'O último backup FALHOU ({datetime.now():%d/%m %H:%M}): {e}'
            raise
        _erros['backup'] = ''
        _copiar_para_extra(alvo, agora)
        return alvo


def fazer_backup(agora_mesmo=False):
    """Cópia segura do banco. ``agora_mesmo=True`` é o botão (manual, nunca apagado);
    senão cria o automático do dia, se ainda não houver um hoje."""
    if agora_mesmo:
        return _criar('manual')
    hoje = datetime.now().date()
    existentes = sorted((d, p) for p in BACKUPS.glob('*.sqlite3') if (d := _data_automatico(p)) and d.date() == hoje)
    return existentes[-1][1] if existentes and not _erros['backup'] else _criar('auto')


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
        if _agenda['ultimo_auto'] is not None and _banco_grande():
            atraso = max(atraso, _agenda['ultimo_auto'] + INTERVALO_GRANDE - agora)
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
            'onedrive': dentro_do_onedrive(), 'retencao': RETENCAO_GRANDE if _banco_grande() else RETENCAO,
            'erro_pasta_extra': _erros['extra']}


def _espaco_livre():
    """Bytes livres no disco dos backups; None se não der para saber."""
    try:
        return shutil.disk_usage(BACKUPS if BACKUPS.is_dir() else BACKUPS.parent).free
    except OSError:
        return None


def avisos():
    """O que a pessoa precisa saber sobre as cópias, para o rodapé e o Início."""
    r = [t for t in (_erros['backup'], _erros['extra']) if t]
    livre = _espaco_livre()
    if livre is not None and livre < POUCO_ESPACO:
        r.append(f'Pouco espaço no disco: {livre / 1024 ** 3:.1f} GB livres. Libere espaço para os backups.'
                 .replace('.', ',', 1))
    return r


# ---------------------------------------------------------------- restaurar
def listar():
    """Backups da pasta, do mais novo ao mais velho, com o que há em cada um."""
    r = []
    for p in BACKUPS.glob('*.sqlite3'):
        estado = p.stat()
        item = {'nome': p.name, 'quando': datetime.fromtimestamp(estado.st_mtime).strftime('%Y-%m-%d %H:%M'),
                'tamanho': estado.st_size, 'compras': None, 'ultima_compra': None, 'ordem': estado.st_mtime}
        try:
            c = banco.abrir_copia(p)
            try:
                item['compras'], item['ultima_compra'] = c.execute(
                    "SELECT COUNT(*), MAX(day) FROM purchases WHERE status='active'").fetchone()
            finally:
                c.close()
        except (sqlite3.Error, OSError):
            pass        # cópia ilegível: aparece na lista sem os números
        r.append(item)
    r.sort(key=lambda x: x.pop('ordem'), reverse=True)
    return r


def caminho_listado(nome):
    """Arquivo da pasta de backups com este nome exato; nunca um caminho vindo de fora."""
    for p in BACKUPS.glob('*.sqlite3'):
        if p.name == nome:
            return p
    raise ValueError('Esta cópia não está na pasta de backups. Atualize a lista.')


def guardar_antes_de_restaurar():
    """Cópia do banco como está agora (nunca apagada)."""
    return _criar('antes-restaurar')


def cancelar_agendado():
    """Desiste do backup que estava esperando (o estado atual acabou de ser copiado)."""
    with _trava_agenda:
        timer, _agenda['timer'] = _agenda['timer'], None
    if timer is not None:
        timer.cancel()


def backup_periodico():
    """Garante ao menos um backup por dia mesmo sem gravações (verifica a cada hora)."""
    while True:
        try:
            fazer_backup()
        except (OSError, sqlite3.Error) as e:
            _aviso(f'backup automático falhou: {e}')
        time.sleep(3600)
