"""Configurações gerais (mês da empresa, pastas, backup)."""
from moinho.rotas import especial
from moinho.nucleo.backup import fazer_backup
import os
from moinho import VERSAO
from moinho.cadastro.classificador import AREAS, PENDENTE, subgrupos_de
from moinho.nucleo.backup import ultimo_backup
from moinho.nucleo.banco import definir_inicio_mes, inicio_mes
from moinho.nucleo.config import BACKUPS, CFG, COMPROVANTES, NOTAS
from moinho.rotas import get, post


# ---------------------------------------------------------------- leitura
@get('/api/config')
def _config(c, q):
    return {'versao': VERSAO, 'empresa': CFG['empresa'], 'areas': AREAS, 'pendente': PENDENTE,
            'backup': ultimo_backup(), 'windows': os.name == 'nt',
            'inicio_mes': inicio_mes(c), 'subgrupos': {a: subgrupos_de(a) for a in AREAS if subgrupos_de(a)}}


@post('/api/inicio-mes')
def _inicio_mes(c, o):
    return {'inicio_mes': definir_inicio_mes(c, o.get('dia'))}


def abrir_pasta(o):
    pastas = {'notas': NOTAS, 'comprovantes': COMPROVANTES, 'backups': BACKUPS}
    pasta = pastas.get(o.get('qual'))
    if not pasta:
        raise ValueError('Pasta inválida')
    if os.name != 'nt':
        raise ValueError(f'Abra a pasta manualmente: {pasta}')
    pasta.mkdir(parents=True, exist_ok=True)
    os.startfile(pasta)
    return {'ok': True}


# ---------------------------------------------------------------- rotas
especial('/api/abrir-pasta')(abrir_pasta)
especial('/api/backup')(lambda o: {'arquivo': fazer_backup(agora_mesmo=True).name, 'quando': ultimo_backup()})
