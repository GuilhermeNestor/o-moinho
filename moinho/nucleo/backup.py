"""Backup automático do banco em dados/backups."""
from datetime import datetime
import sqlite3
import threading
import time
from moinho.nucleo.banco import conectar
from moinho.nucleo.config import BACKUPS, CFG


# ---------------------------------------------------------------- backup
_trava_backup = threading.Lock()


def fazer_backup(agora_mesmo=False):
    """Cópia segura do banco em dados/backups. Uma por dia, ou extra quando pedida."""
    with _trava_backup:
        BACKUPS.mkdir(parents=True, exist_ok=True)
        agora = datetime.now()
        nome = f'gastos-{agora:%Y-%m-%d-%H%M%S}' if agora_mesmo else f'gastos-{agora:%Y-%m-%d}'
        alvo = BACKUPS / f'{nome}.sqlite3'
        if alvo.exists() and not agora_mesmo:
            return alvo
        tmp = alvo.with_name(alvo.name + '.tmp')
        origem, destino = conectar(), sqlite3.connect(tmp)
        try:
            origem.backup(destino)
        finally:
            destino.close()
            origem.close()
        tmp.replace(alvo)
        guardar = max(3, int(CFG.get('backups_guardados', 30)))
        copias = sorted(BACKUPS.glob('gastos-*.sqlite3'), key=lambda p: p.stat().st_mtime)
        for velho in copias[:-guardar]:
            velho.unlink(missing_ok=True)
        return alvo


def ultimo_backup():
    copias = sorted(BACKUPS.glob('gastos-*.sqlite3'), key=lambda p: p.stat().st_mtime)
    if not copias:
        return None
    return datetime.fromtimestamp(copias[-1].stat().st_mtime).strftime('%Y-%m-%d %H:%M')


def backup_periodico():
    while True:
        try:
            fazer_backup()
        except Exception as e:
            print('Aviso: backup automático falhou:', e)
        time.sleep(3600)
