"""Apoio comum dos testes: notas fictícias, cupom fictício e a classe base com conexão.

Os nomes antigos (fiscal, relatorios, precos) apontam para os módulos novos, para os testes
herdados da 0.10.0 continuarem iguais. Testes novos devem importar os módulos diretamente.
"""
# pylint: disable=unused-import,wrong-import-order
import base64
import gzip
import re
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import app
import iniciar
from moinho import rotas
from moinho.fiscal import cupom
from moinho.nucleo import backup, banco, config
from moinho.nucleo.config import CFG
from moinho.telas import base, compras, consumo, inicio as tela_inicio, itens, lancar, notas, precos as tela_precos
from moinho.nucleo import chave as mod_chave, valores
from moinho.fiscal import importar, nfe, sefaz
from moinho.cadastro import embalagem, fornecedores, produtos, regras
from moinho.cadastro.classificador import classificar


class _Nomes:
    """Procura um nome antigo (ex.: fiscal.importar_xml) nos módulos novos."""

    def __init__(self, *mods):
        self._mods = mods

    def __getattr__(self, nome):
        for m in self._mods:
            if hasattr(m, nome):
                return getattr(m, nome)
        raise AttributeError(nome)


fiscal = _Nomes(valores, mod_chave, nfe, importar, sefaz, fornecedores, produtos, regras, compras, lancar)
relatorios = _Nomes(base, tela_inicio, compras, notas, consumo, itens, lancar)
precos = _Nomes(tela_precos, embalagem)
app.GET, app.POST = rotas.GET, rotas.POST
CNPJ = CFG['cnpj']


def chave(n, cnpj='11111111000111'):
    base = f'412612{cnpj}55001{n:09d}1{n:08d}'
    return base + str(fiscal.dv_chave(base))


def nfe(key, itens, vnf=None, cfop='5102', emit='11111111000111', dia='2026-12-01', prot='100', nome=None, extra=''):
    det = ''.join(f'<det nItem="{i}"><prod><cProd>{i}</cProd><xProd>{n}</xProd><NCM>{ncm}</NCM><CFOP>{cfop}</CFOP>'
                  f'<uCom>UN</uCom><qCom>{q}</qCom><vUnCom>{v}</vUnCom><vProd>{q * v}</vProd></prod></det>'
                  for i, (n, q, v, ncm) in enumerate(itens, 1))
    vnf = sum(q * v for _, q, v, _ in itens) if vnf is None else vnf
    return (f'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe{key}"><ide><dhEmi>{dia}T10:00:00-03:00</dhEmi>'
            f'<mod>55</mod><finNFe>1</finNFe><tpNF>1</tpNF></ide><emit><CNPJ>{emit}</CNPJ><xNome>{nome or "Fornecedor " + emit[:4]}</xNome></emit>'
            f'<dest><CNPJ>{CNPJ}</CNPJ></dest>{det}<total><ICMSTot><vNF>{vnf}</vNF></ICMSTot></total>{extra}</infNFe></NFe>'
            f'<protNFe><infProt><cStat>{prot}</cStat></infProt></protNFe></nfeProc>').encode()


def soap(doc):
    z = base64.b64encode(gzip.compress(doc)).decode()
    return (f'<Envelope><Body><retDistDFeInt><cStat>138</cStat><xMotivo>Documento localizado</xMotivo>'
            f'<loteDistDFeInt><docZip>{z}</docZip></loteDistDFeInt></retDistDFeInt></Body></Envelope>').encode()



CUPOM_ITENS = [('LIMAO kg','959','2,74','Kg','12,989051','35,59'), ('MAMAO FORMOSA kg','977','3,005','Kg','9,990017','30,02'),
               ('KIWI FRUTITAS 600G','314838','1','Un','8,98','8,98'), ('BROCOLIS NINJA UN','3256','10','Un','4,99','49,90'),
               ('ALHO KG','28168','10','Kg','15,9','159,00'), ('CENOURA KG','3408','10,855','Kg','2,990327','32,46')]


def cupom_html(itens=CUPOM_ITENS, pagar='315,95'):
    """Mesma estrutura da página real de consulta de NFC-e da SEFAZ-PR (com os scripts de proteção do site)."""
    linhas = ''.join(f'''<tr id="Item + {n}"><td valign="top"><span class="txtTit2">{nome}</span>
     <span class="RCod">(Código: {cod})</span><br></br><span class="Rqtd"><strong>Qtde.:</strong>{q}</span>
     <span class="RUN"><strong>UN: </strong>{un}</span><span class="RvlUnit"><strong>Vl. Unit.:</strong> {vu}</span></td>
     <td align="right" valign="top" class="txtTit3 noWrap">Vl. Total<br></br><span class="valor">{vt}</span></td></tr>'''
                     for n, (nome, cod, q, un, vu, vt) in enumerate(itens, 1))
    return f'''<html><title>DF-e Portal/Pr - Consulta DANFE NFC-e</title><head><script>var x="Qtde.: 9 Vl. Total 999";</script></head><body>
<div data-role="header"><h1 class="tit"><p>DOCUMENTO AUXILIAR DA NOTA FISCAL DE CONSUMIDOR ELETRÔNICA</p></h1></div>
<div id="conteudo"><div class="txtCenter"><div id="u20" class="txtTopo">IRMAOS MUFFATO E CIA LTDA</div>
<div class="text">
		    CNPJ:
		    76.430.438/0112-97</div><div class="text">RUA MINUANO, 937, Medianeira, PR</div></div>
<table id="tabResult">{linhas}</table>
<div id="totalNota"><div id="linhaTotal"><label>Qtd. total de itens:</label><span class="totalNumb">{len(itens)}</span></div>
<div id="linhaTotal"><label>Valor a pagar R$:</label><span class="totalNumb txtMax">{pagar}</span></div></div></div>
<div id="infos"><ul><li><strong>EMISSÃO NORMAL</strong><br></br><strong>Número: </strong>197992 <strong> Série: </strong>16
<strong> Emissão: </strong>03/11/2026 10:06:56 - Via Consumidor</li></ul>
<ul><li><strong>Chave de acesso:</strong><br></br><span class="chave">4126 1176 4304 3801 1297 6501 6000 1979 9211 2345 6789</span></li></ul>
<ul><li><strong>Consumidor não identificado</strong></li></ul></div></body></html>'''


class Base(unittest.TestCase):
    """Cada teste roda numa transação desfeita no final."""

    def setUp(self):
        self.c = banco.conectar()

    def tearDown(self):
        self.c.rollback()
        self.c.close()
