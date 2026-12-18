"""Configuração (dados/config.json) e caminhos das pastas.

A pasta de dados pode ser trocada pela variável de ambiente MOINHO_DADOS (usada pelos testes).
Empresa, CNPJ e certificado existem SOMENTE em dados/config.json, nunca no código. Sem eles o
programa abre normalmente; só o que depende deles (SEFAZ, importação de notas) avisa o que falta.
"""
from pathlib import Path
import json
import os
import re

ROOT = Path(__file__).resolve().parents[2]      # pasta do programa (onde fica o Iniciar.bat)
WEB = ROOT / 'web'
SCRIPTS = ROOT / 'scripts'
DATA = Path(os.environ.get('MOINHO_DADOS') or ROOT / 'dados')
DB = DATA / 'gastos.sqlite3'
BACKUPS = DATA / 'backups'
NOTAS = DATA / 'notas'            # cópia de cada XML recebido, organizada por mês
COMPROVANTES = DATA / 'comprovantes'  # cópia de cada foto/PDF anexado
CONFIG = DATA / 'config.json'

PADRAO = {
    'empresa': '',
    'cnpj': '',
    'uf_codigo': '41',
    'certificado_impressao_digital': '',
    'porta': 8765,
    'backups_guardados': 30,
}


class ConfigErro(Exception):
    """config.json com problema; a mensagem diz o que corrigir."""


def _inteiro(cfg, chave, minimo, maximo):
    try:
        valor = int(str(cfg[chave]).strip())
    except (TypeError, ValueError) as e:
        raise ConfigErro(f'"{chave}" no config.json precisa ser um número inteiro (está {cfg[chave]!r}).') from e
    if not minimo <= valor <= maximo:
        raise ConfigErro(f'"{chave}" no config.json precisa estar entre {minimo} e {maximo} (está {valor}).')
    return valor


def carregar_config(caminho=None, criar=True):
    """Lê o config.json (cria com os valores padrão se não existir). Erro claro se estiver errado."""
    caminho = Path(caminho or CONFIG)
    cfg = dict(PADRAO)
    if caminho.exists():
        try:
            lido = json.loads(caminho.read_text(encoding='utf-8-sig'))
        except (ValueError, OSError) as e:
            raise ConfigErro(f'O arquivo {caminho} está com erro de digitação: {e}') from e
        if not isinstance(lido, dict):
            raise ConfigErro(f'O arquivo {caminho} precisa conter um objeto { "{...}" } com os campos.')
        cfg.update(lido)
    elif criar:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
    cfg['cnpj'] = re.sub(r'[^0-9A-Za-z]', '', str(cfg.get('cnpj') or '')).upper()
    cfg['empresa'] = str(cfg.get('empresa') or '').strip()
    cfg['uf_codigo'] = str(cfg.get('uf_codigo') or PADRAO['uf_codigo']).strip()
    cfg['certificado_impressao_digital'] = str(cfg.get('certificado_impressao_digital') or '').strip()
    cfg['porta'] = _inteiro(cfg, 'porta', 1024, 65535)
    cfg['backups_guardados'] = _inteiro(cfg, 'backups_guardados', 1, 1000)
    return cfg


def exigir_cnpj(cfg=None):
    """CNPJ da empresa; ValueError com instrução clara se o config.json não tiver."""
    cnpj = (cfg or CFG).get('cnpj') or ''
    if not cnpj:
        raise ValueError(f'Informe o CNPJ da empresa no campo "cnpj" do arquivo {CONFIG} e abra o programa de novo.')
    return cnpj


def exigir_certificado(cfg=None):
    """Impressão digital do certificado; ValueError com instrução clara se faltar."""
    digital = (cfg or CFG).get('certificado_impressao_digital') or ''
    if not digital:
        raise ValueError('Informe a impressão digital do certificado no campo '
                         f'"certificado_impressao_digital" do arquivo {CONFIG}.')
    return digital


def dentro_do_onedrive(pasta=None):
    """True se a pasta (padrão: a pasta de dados) está dentro do OneDrive.

    O OneDrive sincronizando um banco SQLite aberto pode corrompê-lo."""
    alvo = Path(pasta or DATA)
    try:
        alvo = alvo.resolve()
    except OSError:
        pass
    if any(parte.lower().startswith('onedrive') for parte in alvo.parts):
        return True
    for var in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial'):
        raiz = os.environ.get(var)
        if raiz:
            try:
                alvo.relative_to(Path(raiz).resolve())
                return True
            except (ValueError, OSError):
                pass
    return False


try:
    CFG = carregar_config()
except ConfigErro as _erro:
    raise SystemExit(str(_erro)) from _erro
