"""Configurações gerais (mês da empresa, pastas, backup)."""
import os
import re
from moinho import VERSAO
from moinho.cadastro.classificador import AREAS, PENDENTE, subgrupos_de
from moinho.nucleo import backup
from moinho.nucleo.backup import fazer_backup, ultimo_backup
from moinho.nucleo.banco import definir_inicio_mes, gravar_preferencia, inicio_mes, ler_preferencia
from moinho.nucleo.config import BACKUPS, CFG, COMPROVANTES, NOTAS
from moinho.rotas import especial, get, post
from moinho.telas.base import MEDIA_MESES, media_meses
from moinho.vendas import fechamentos


# ---------------------------------------------------------------- configurações editáveis
SEFAZ_LIMITE = '10 consultas a cada 65 min'   # só informativo: o limite nunca pode ser aumentado
MAX_CAMINHO = 260


def _inteiro(valor, nome, minimo, maximo):
    """Número inteiro dentro da faixa; recusa texto, decimal e verdadeiro/falso."""
    if isinstance(valor, bool) or not isinstance(valor, (int, str)) or not re.fullmatch(r'\s*\d{1,6}\s*', str(valor)):
        raise ValueError(f'{nome}: informe um número inteiro entre {minimo} e {maximo}.')
    n = int(valor)
    if not minimo <= n <= maximo:
        raise ValueError(f'{nome}: informe um número inteiro entre {minimo} e {maximo}.')
    return n


def _inicio_mes(valor):
    return str(_inteiro(valor, 'Início do mês', 1, 28))


def _media_meses(valor):
    texto = str(valor).strip().lower() if isinstance(valor, (int, str)) and not isinstance(valor, bool) else ''
    if texto not in MEDIA_MESES:
        raise ValueError('Período da média: escolha 1, 2, 3, 4, 6 ou 12 meses, "tudo" ou "tela".')
    return texto


def _sim_nao(valor):
    if valor in (True, 1, '1', 'true', 'True'):
        return '1'
    if valor in (False, 0, '0', 'false', 'False'):
        return '0'
    raise ValueError('Combinado com o RMS: use sim ou não.')


def _tentativas(valor):
    return str(_inteiro(valor, 'Tentativas do resumo', 1, 5))


def _intervalo(valor):
    return str(_inteiro(valor, 'Intervalo do resumo (horas)', 6, 72))


def _pasta_extra(valor):
    texto = '' if valor is None else str(valor).strip()
    if len(texto) > MAX_CAMINHO:
        raise ValueError(f'Pasta de backup: o caminho tem mais de {MAX_CAMINHO} caracteres.')
    if any(ord(ch) < 32 or ch in '<>"|?*' for ch in texto):
        raise ValueError('Pasta de backup: o caminho tem caracteres inválidos.')
    if texto and not (os.path.isabs(texto) or re.match(r'^[A-Za-z]:[\\/]', texto) or texto.startswith('\\\\')):
        raise ValueError('Pasta de backup: informe o caminho completo (ex.: D:\\Backups\\Moinho).')
    if texto and os.path.exists(texto) and not os.path.isdir(texto):
        raise ValueError('Pasta de backup: este caminho é um arquivo, não uma pasta.')
    return texto


def _pasta_vendas(valor):
    texto = '' if valor is None else str(valor).strip().strip('"')
    if len(texto) > MAX_CAMINHO:
        raise ValueError(f'Pasta das planilhas: o caminho tem mais de {MAX_CAMINHO} caracteres.')
    if any(ord(ch) < 32 or ch in '<>"|?*' for ch in texto):
        raise ValueError('Pasta das planilhas: o caminho tem caracteres inválidos.')
    if texto and not (os.path.isabs(texto) or re.match(r'^[A-Za-z]:[\\/]', texto) or texto.startswith('\\\\')):
        raise ValueError('Pasta das planilhas: informe o caminho completo (ex.: C:\\Users\\voce\\OneDrive\\CAIXA).')
    if texto and not os.path.isdir(texto):
        raise ValueError('Pasta das planilhas: esta pasta não foi encontrada.')
    return texto


def _pasta_fechamentos(valor):
    try:
        return _pasta_vendas(valor)
    except ValueError as e:
        raise ValueError(str(e).replace('Pasta das planilhas', 'Pasta dos fechamentos')) from None


def _planilha_boletos(valor):
    texto = '' if valor is None else str(valor).strip().strip('"')
    if len(texto) > MAX_CAMINHO:
        raise ValueError(f'Planilha de boletos: o caminho tem mais de {MAX_CAMINHO} caracteres.')
    if any(ord(ch) < 32 or ch in '<>"|?*' for ch in texto):
        raise ValueError('Planilha de boletos: o caminho tem caracteres inválidos.')
    if texto and not texto.lower().endswith(('.xlsx', '.xlsm')):
        raise ValueError('Planilha de boletos: informe o arquivo do Excel (.xlsx ou .xlsm), não um link nem uma pasta.')
    if texto and not (os.path.isabs(texto) and os.path.isfile(texto)):
        raise ValueError('Planilha de boletos: este arquivo não foi encontrado. Informe o caminho completo.')
    return texto


VALIDADORES = {'inicio_mes': _inicio_mes, 'media_meses': _media_meses, 'sefaz_combinado_rms': _sim_nao,
               'fila_resumo_tentativas': _tentativas, 'fila_resumo_intervalo_horas': _intervalo,
               'backup_pasta_extra': _pasta_extra, 'vendas_pasta': _pasta_vendas,
               'fechamentos_pasta': _pasta_fechamentos,
               'boletos_planilha': _planilha_boletos, 'boletos_gravar': _sim_nao}
PADROES = {'inicio_mes': '1', 'media_meses': '3', 'sefaz_combinado_rms': '0', 'fila_resumo_tentativas': '3',
           'fila_resumo_intervalo_horas': '24', 'backup_pasta_extra': '', 'vendas_pasta': '',
           'fechamentos_pasta': '',
           'boletos_planilha': '', 'boletos_gravar': '1'}


def _cnpj_mascarado(cnpj):
    """59.***.***/0001-10: mostra só o começo, a filial e os dígitos."""
    cnpj = str(cnpj or '')
    return f'{cnpj[:2]}.***.***/{cnpj[8:12]}-{cnpj[12:]}' if len(cnpj) == 14 else ''


def _backup(c):
    extra = ler_preferencia(c, 'backup_pasta_extra', '')
    sit = {}
    funcao = getattr(backup, 'situacao', None)   # o núcleo pode ainda não ter esta função
    if callable(funcao):
        sit = dict(funcao() or {})
    guardados = max(3, int(CFG.get('backups_guardados', 30)))
    padrao = {'ultimo': ultimo_backup(), 'pasta': str(BACKUPS), 'onedrive': False,
              'retencao': f'Guarda as últimas {guardados} cópias'}
    return {**padrao, **sit, 'pasta_extra': extra}


def configuracoes(c, q):
    """Tudo o que a tela de Configurações mostra e permite mudar."""
    r = {'empresa': CFG['empresa'], 'cnpj_mascarado': _cnpj_mascarado(CFG['cnpj']), 'uf_codigo': CFG['uf_codigo'],
         'sefaz_limite': SEFAZ_LIMITE, 'backup': _backup(c),
         'pastas': {'notas': str(NOTAS), 'comprovantes': str(COMPROVANTES), 'backups': str(BACKUPS)},
         'versao': VERSAO}
    for chave in ('inicio_mes', 'fila_resumo_tentativas', 'fila_resumo_intervalo_horas'):
        try:
            r[chave] = int(ler_preferencia(c, chave, PADROES[chave]))
        except ValueError:   # valor estragado no banco: volta ao padrão
            r[chave] = int(PADROES[chave])
    r['media_meses'] = media_meses(c)
    r['sefaz_combinado_rms'] = ler_preferencia(c, 'sefaz_combinado_rms', '0') == '1'
    r['vendas_pasta'] = ler_preferencia(c, 'vendas_pasta', '')
    r['fechamentos_pasta'] = ler_preferencia(c, 'fechamentos_pasta', '')
    r['fechamentos_automatica'] = fechamentos.pasta_fechamentos(c) if not r['fechamentos_pasta'] else ''
    r['boletos_planilha'] = ler_preferencia(c, 'boletos_planilha', '')
    r['boletos_gravar'] = ler_preferencia(c, 'boletos_gravar', '1') == '1'
    return r


def salvar(c, o):
    """Grava qualquer subconjunto das preferências (tudo ou nada) e devolve o mesmo formato do GET."""
    if not isinstance(o, dict):
        raise ValueError('Pedido inválido.')
    desconhecidas = [k for k in o if k not in VALIDADORES]
    if desconhecidas:
        raise ValueError(f'Configuração desconhecida: {str(desconhecidas[0])[:40]}')
    validos = {chave: VALIDADORES[chave](valor) for chave, valor in o.items()}   # valida tudo antes de gravar
    for chave, valor in validos.items():
        gravar_preferencia(c, chave, valor)
    return configuracoes(c, {})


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
    """Abre no Explorer a pasta de notas, comprovantes ou backups."""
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
get('/api/configuracoes')(configuracoes)
post('/api/configuracoes/salvar')(salvar)
especial('/api/abrir-pasta')(abrir_pasta)
especial('/api/backup')(lambda o: {'arquivo': fazer_backup(agora_mesmo=True).name, 'quando': ultimo_backup()})
