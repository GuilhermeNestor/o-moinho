"""Preparação comum dos testes.

Antes de importar o programa, aponta a pasta de dados para uma pasta temporária:
os testes NUNCA usam os seus dados reais.
"""
import json
import os
import tempfile

_PASTA = tempfile.mkdtemp(prefix='moinho-teste-')
os.environ['MOINHO_DADOS'] = _PASTA
# empresa fictícia: os testes nunca usam o CNPJ ou o certificado reais
with open(os.path.join(_PASTA, 'config.json'), 'w', encoding='utf-8') as f:
    json.dump({'empresa': 'EMPRESA TESTE LTDA', 'cnpj': '11222333000181', 'uf_codigo': '41',
               'certificado_impressao_digital': '', 'porta': 8765, 'backups_guardados': 30}, f)

from moinho.nucleo import banco  # noqa: E402  pylint: disable=wrong-import-position

banco.preparar()

from pathlib import Path  # noqa: E402  pylint: disable=wrong-import-position,wrong-import-order
from moinho.vendas import fechamentos  # noqa: E402  pylint: disable=wrong-import-position

fechamentos.PASTA_AJUDANTE = Path(_PASTA) / 'sem-ajudante'     # nem os fechamentos de verdade deste computador
