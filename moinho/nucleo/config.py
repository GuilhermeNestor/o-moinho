"""Configuração (dados/config.json) e caminhos das pastas.

A pasta de dados pode ser trocada pela variável de ambiente MOINHO_DADOS (usada pelos testes).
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

# Empresa, CNPJ e certificado ficam SOMENTE em dados/config.json (nunca no código).
PADRAO = {
    'empresa': '',
    'cnpj': '',
    'uf_codigo': '41',
    'certificado_impressao_digital': '',
    'porta': 8765,
    'backups_guardados': 30,
}


def carregar_config():
    """Lê dados/config.json (cria com os valores padrão se não existir)."""
    DATA.mkdir(parents=True, exist_ok=True)
    cfg = dict(PADRAO)
    if CONFIG.exists():
        try:
            cfg.update(json.loads(CONFIG.read_text(encoding='utf-8-sig')))
        except ValueError as e:
            raise SystemExit(f'O arquivo {CONFIG} está com erro de digitação: {e}') from e
    else:
        CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
    cfg['cnpj'] = re.sub(r'[^0-9A-Za-z]', '', str(cfg['cnpj'])).upper()
    cfg['porta'] = int(cfg['porta'])
    return cfg


CFG = carregar_config()
