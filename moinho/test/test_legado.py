"""Testes herdados da versão 0.10.0 (antes em test_gastos.py).

Rodam sobre a nova estrutura: os nomes antigos (fiscal, relatorios, precos) apontam para os módulos novos.
Serão redistribuídos em um arquivo por módulo (test_<modulo>.py).
"""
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


class Testes(unittest.TestCase):
    def setUp(self):
        self.c = banco.conectar()

    def tearDown(self):
        self.c.rollback()
        self.c.close()

    # ---- chave de acesso
    def test_chave_com_letras(self):
        # Exemplo publicado da regra do CNPJ alfanumérico (soma 421, dígito 8)
        self.assertEqual(fiscal.chave_nfe('352607AB000000000001550010000000011000000018'),
                         '352607AB000000000001550010000000011000000018')
        with self.assertRaises(ValueError):
            fiscal.chave_nfe('352607AB000000000001550010000000011000000017')
        k = chave(5, '12ABC34501DE35')
        self.assertEqual(fiscal.importar_xml(self.c, nfe(k, [('ARROZ', 1, 10, '')], emit='12ABC34501DE35')), 'completa')

    # ---- importação
    def test_nota_completa_e_duplicada(self):
        k = chave(1)
        xml = nfe(k, [('ARROZ TIPO 1 5KG', 2, 25, '10063021'), ('CERV PILSEN 600ML', 12, 8, '22030000')], vnf=150)
        self.assertEqual(fiscal.importar_xml(self.c, xml), 'completa')
        self.assertEqual(fiscal.importar_xml(self.c, xml), 'duplicado')
        totais, ajustes = relatorios.totais_por_area(self.c, '2026-12-01', '2026-12-31')
        self.assertEqual(sum(totais.values()), 15000)       # frete distribuído, nada some
        self.assertEqual(totais['Cozinha'] + totais['Bebidas'], 15000)
        self.assertEqual(sum(ajustes.values()), 400)

    def test_muitos_itens(self):
        fiscal.importar_xml(self.c, nfe(chave(2), [('ARROZ TIPO 1 5KG', 1, 10, '')] * 990))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM items').fetchone()[0], 990)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM products').fetchone()[0], 1)

    def test_cancelamento_por_resumo_de_evento(self):
        k = chave(3)
        fiscal.importar_xml(self.c, nfe(k, [('ARROZ', 1, 100, '')]))
        ev = f'<resEvento><chNFe>{k}</chNFe><tpEvento>110111</tpEvento><xEvento>Cancelamento</xEvento></resEvento>'
        self.assertEqual(fiscal.importar_xml(self.c, ev.encode()), 'cancelamento')
        self.assertEqual(self.c.execute('SELECT status FROM purchases WHERE ref=?', (k,)).fetchone()[0], 'canceled')
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 0)

    def test_bonificacao_nao_e_gasto(self):
        self.assertEqual(fiscal.importar_xml(self.c, nfe(chave(4), [('ARROZ', 1, 100, '')], cfop='5910')), 'completa')
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 0)   # entra com custo zero
        self.assertEqual(self.c.execute('SELECT sem_custo FROM items').fetchone()[0], 1)
        self.assertEqual(fiscal.importar_xml(self.c, nfe(chave(5), [('VASILHAME', 1, 100, '')], cfop='5920')),
                         banco.SEM_COBRANCA)  # remessa não é compra
        self.assertEqual(len(relatorios.notas_pendentes(self.c)), 1)
        # bonificação misturada com compra: só a compra conta
        xml = nfe(chave(6), [('ARROZ', 1, 100, ''), ('FEIJAO', 1, 30, '')], vnf=130)
        xml = xml.replace(b'<CFOP>5102</CFOP><uCom>UN</uCom><qCom>1</qCom><vUnCom>30',
                          b'<CFOP>5910</CFOP><uCom>UN</uCom><qCom>1</qCom><vUnCom>30')
        fiscal.importar_xml(self.c, xml)
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 10000)

    def test_outras_saidas_pedem_revisao(self):
        r = fiscal.importar_xml(self.c, nfe(chave(7), [('ARROZ', 1, 100, '')], cfop='5949'))
        self.assertTrue(r.startswith('revisar'))
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 0)

    # ---- despesas manuais
    def test_despesa_manual_e_area(self):
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Açougue', 'day': '2026-12-02',
                                             'itens': [{'nome': 'Picanha', 'qtd': '2', 'valor': '180,00', 'area': 'Churrasqueira'},
                                                       {'nome': 'Detergente', 'qtd': 3, 'valor': '9.90', 'area': 'Limpeza'}]})
        r = relatorios.compra(self.c, {'id': cid})
        self.assertEqual(r['total'], 18990)
        self.assertEqual([i['area'] for i in r['itens']], ['Churrasqueira', 'Limpeza'])
        self.assertEqual(r['itens'][0]['price'], '90.0000')
        # a próxima picanha é reconhecida e mantém a área
        self.assertEqual(fiscal.produto_por_nome(self.c, 'picanha')['area'], 'Churrasqueira')

    def test_nome_manual_segue_o_cadastro(self):
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Horta', 'day': '2026-12-02',
                                       'itens': [{'nome': 'Alface', 'valor': 10, 'area': 'Cozinha'}]})
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Horta', 'day': '2026-12-09',
                                       'itens': [{'nome': 'ALFACE', 'valor': 12, 'area': 'Cozinha'}]})
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM products').fetchone()[0], 1)
        self.assertEqual({r[0] for r in self.c.execute('SELECT description FROM items')}, {'Alface'})

    def test_correcao_e_duplicidade(self):
        o = {'fornecedor': 'Mercado X', 'day': '2026-12-03', 'itens': [{'nome': 'Arroz', 'qtd': 1, 'valor': 30, 'area': 'Cozinha'}]}
        cid = fiscal.salvar_despesa(self.c, dict(o))
        with self.assertRaises(fiscal.Duplicado):
            fiscal.salvar_despesa(self.c, dict(o))
        fiscal.salvar_despesa(self.c, dict(o, confirmar=True))
        fiscal.salvar_despesa(self.c, dict(o, id=cid, itens=[{'nome': 'Arroz', 'qtd': 2, 'valor': 60, 'area': 'Cozinha'}]))
        self.assertEqual(relatorios.compra(self.c, {'id': cid})['total'], 6000)
        with self.assertRaises(ValueError):
            fiscal.salvar_despesa(self.c, {'fornecedor': 'X', 'itens': [{'nome': '', 'valor': 5}]})

    def test_excecao_de_area_e_restaurar(self):
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Y', 'day': '2026-12-04',
                                             'itens': [{'nome': 'Carvão', 'qtd': 1, 'valor': 50, 'area': 'Churrasqueira'}]})
        iid = relatorios.compra(self.c, {'id': cid})['itens'][0]['id']
        fiscal.definir_area_item(self.c, iid, 'Loja')
        totais, _ = relatorios.totais_por_area(self.c, '2026-12-01', '2026-12-31')
        self.assertEqual(totais.get('Loja'), 5000)
        fiscal.definir_area_item(self.c, iid, 'Churrasqueira')   # igual ao padrão: volta ao normal
        self.assertIsNone(self.c.execute('SELECT 1 FROM item_area WHERE item_id=?', (iid,)).fetchone())

    # ---- chave + nota completa de um lançamento manual
    def test_consulta_por_chave_e_troca_do_manual(self):
        k = chave(8)
        with self.assertRaises(ValueError):
            fiscal.resposta_salva(k)
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Z', 'day': '2026-12-06', 'ref': k,
                                             'itens': [{'nome': 'Compras', 'valor': 100, 'area': 'Cozinha'}]})
        r = fiscal.importar_resposta(self.c, k, soap(nfe(k, [('ARROZ', 1, 60, ''), ('DETERGENTE', 1, 40, '')])))
        self.assertIn(banco.NOTA_MANUAL, r['results'])
        doc = [d for d in relatorios.notas_pendentes(self.c) if d['ref'] == k][0]
        self.assertEqual(fiscal.substituir_manual(self.c, doc['hash']), cid)
        compra = relatorios.compra(self.c, {'id': cid})
        self.assertEqual((compra['source'], len(compra['itens'])), ('NF-e', 2))
        self.assertEqual({i['area'] for i in compra['itens']}, {'Cozinha', 'Limpeza'})
        with self.assertRaises(ValueError):
            fiscal.importar_resposta(self.c, chave(9), soap(nfe(k, [('ARROZ', 1, 1, '')])))

    def test_resumo_sem_itens(self):
        k = chave(10)
        res = f'<resNFe><chNFe>{k}</chNFe><xNome>Distribuidora</xNome><dhEmi>2026-12-01T10:00:00</dhEmi><vNF>10.00</vNF></resNFe>'
        r = fiscal.importar_resposta(self.c, k, soap(res.encode()))
        self.assertIsNone(r['purchase'])
        self.assertEqual(r['documents'][0]['kind'], 'resumo')

    # ---- classificação e aprendizado
    def test_classificacao(self):
        casos = {'SUCO DE LARANJA 1L': 'Bebidas', 'MOLHO DE TOMATE': 'Cozinha', 'REFRIG COLA 2L': 'Bebidas',
                 'AGUA MINERAL SEM GAS 500ML': 'Bebidas', 'CAFE EM PO 500G': 'Balcão',
                 'MUSS PECA KG': 'Cozinha', 'FILE MIGNON': 'Churrasqueira', 'AGUA SANITARIA': 'Limpeza',
                 'LAMPADA LED': 'Manutenções', 'CONTA DE LUZ': 'Gastos fixos', 'BALA FINI': 'Loja'}
        for nome, area in casos.items():
            self.assertEqual(classificar(nome)[0], area, nome)
        self.assertEqual(classificar('PRODUTO X', '02013000'), ('Churrasqueira', 'ncm'))

    def test_aprende_com_correcao(self):
        fiscal.importar_xml(self.c, nfe(chave(11), [('BISTECA SUINA KG', 1, 30, '')]))
        pid = self.c.execute("SELECT id FROM products WHERE name='BISTECA SUINA KG'").fetchone()[0]
        self.c.execute("UPDATE products SET area='Cozinha', origem='manual' WHERE id=?", (pid,))
        fiscal.importar_xml(self.c, nfe(chave(12), [('BISTECA SUINA PCT 1KG', 1, 30, '')]))
        r = self.c.execute("SELECT area, origem FROM products WHERE name='BISTECA SUINA PCT 1KG'").fetchone()
        self.assertEqual(tuple(r), ('Cozinha', 'aprendido'))

    # ---- telas
    def test_consumo_e_itens(self):
        fiscal.salvar_despesa(self.c, {'fornecedor': 'A', 'day': '2026-11-10', 'itens': [{'nome': 'Picanha', 'qtd': 1, 'valor': 80, 'area': 'Churrasqueira'}]})
        fiscal.salvar_despesa(self.c, {'fornecedor': 'A', 'day': '2026-12-10', 'itens': [{'nome': 'Picanha', 'qtd': 2, 'valor': 160, 'area': 'Churrasqueira'}]})
        d = relatorios.consumo(self.c, {'inicio': '2026-12-01', 'fim': '2026-12-31', 'area': 'Churrasqueira'})
        ch = [a for a in d['areas'] if a['label'] == 'Churrasqueira'][0]
        self.assertEqual((ch['total'], ch['anterior']), (16000, 8000))
        self.assertEqual(d['itens'][0]['qtd'], 2)
        it = relatorios.itens(self.c, {'inicio': '2026-12-01', 'fim': '2026-12-31', 'q': 'pican'})
        self.assertEqual((it[0]['qtd'], it[0]['total']), (2, 16000))
        csv = relatorios.planilha(self.c, {}).decode('utf-8-sig')
        self.assertIn('Churrasqueira', csv)
        self.assertIn('160,00', csv)

    # ---- segurança: só pesquisar, nunca emitir
    def test_scripts_so_pesquisam(self):
        textos = [(config.SCRIPTS / f).read_text(encoding='utf-8') for f in ('Coletar-SEFAZ.ps1', 'Consultar-Chave.ps1')]
        proibidos = re.compile(r'NFeAutorizacao|NFeRetAutorizacao|RecepcaoEvento|nfeRecepcao|NFeInutilizacao|'
                               r'envEvento|enviNFe|inutNFe|210210|210200|210220|210240|110111', re.I)
        for t in textos:
            self.assertIsNone(proibidos.search(t), 'script não pode emitir, cancelar ou manifestar')
            urls = set(re.findall(r'https://[^\s\'"]+', t))
            self.assertEqual(urls, {'https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx'})
        for f in [config.ROOT / 'app.py', *(config.ROOT / 'moinho').rglob('*.py')]:
            if 'test' not in f.parts:
                self.assertNotIn('NFeAutorizacao', f.read_text(encoding='utf-8'))

    # ---- notas guardadas
    def test_nota_fica_guardada_em_arquivo(self):
        k = chave(20)
        xml = nfe(k, [('ARROZ', 1, 100, '')]).replace(
            b'</total>', b'</total><cobr><dup><nDup>001</nDup><dVenc>2027-01-05</dVenc><vDup>100.00</vDup></dup></cobr>'
                         b'<pag><detPag><tPag>15</tPag><vPag>100.00</vPag></detPag></pag>')
        fiscal.importar_xml(self.c, xml)
        arquivos = list((config.NOTAS / '2026-12').glob(f'*{k}*.xml'))
        self.assertEqual(len(arquivos), 1)
        self.assertEqual(arquivos[0].read_bytes(), xml)
        lista = relatorios.notas(self.c, {'tipo': 'completas', 'q': k[:10]})
        self.assertEqual(len([n for n in lista if n['ref'] == k]), 1)
        n = relatorios.nota(self.c, {'hash': lista[0]['hash']})
        d = n['dados']
        self.assertEqual((d['tipo'], d['totais']['nota']), ('nfe', 10000))
        self.assertNotIn('vencimentos', d)
        self.assertNotIn('pagamentos', d)
        self.assertIsNotNone(n['compra'])

    def test_resumo_e_evento_aparecem_nas_notas(self):
        k = chave(21)
        fiscal.importar_xml(self.c, f'<resNFe><chNFe>{k}</chNFe><xNome>Horti</xNome><dhEmi>2026-12-02T08:00:00</dhEmi><vNF>50.00</vNF><cSitNFe>1</cSitNFe></resNFe>'.encode())
        fiscal.importar_xml(self.c, f'<resEvento><chNFe>{k}</chNFe><tpEvento>110110</tpEvento><dhEvento>2026-12-03T09:00:00</dhEvento></resEvento>'.encode())
        self.assertEqual(len(relatorios.notas(self.c, {'tipo': 'resumos'})), 1)
        self.assertEqual(len(relatorios.notas(self.c, {'tipo': 'conferir'})), 1)
        ev = relatorios.notas(self.c, {'tipo': 'eventos'})[0]
        n = relatorios.nota(self.c, {'hash': ev['hash']})
        self.assertEqual(n['dados']['evento'], 'Carta de correção')
        self.assertEqual(len(n['historico']), 1)

    def test_comprovante(self):
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Feira', 'day': '2026-12-07',
                                             'itens': [{'nome': 'Tomate', 'qtd': 5, 'valor': 30, 'area': 'Cozinha'}]})
        png = b'\x89PNG\r\n\x1a\n' + b'0' * 100
        fiscal.anexar(self.c, cid, "recibo d'água.png", png)
        r = relatorios.compra(self.c, {'id': cid})
        self.assertEqual((r['anexos'][0]['tipo'], r['anexos'][0]['tamanho']), ('image/png', len(png)))
        self.assertEqual(len(relatorios.comprovantes(self.c, {})), 1)
        self.assertEqual(len(list(config.COMPROVANTES.rglob('compra-*.png'))), 1)
        with self.assertRaises(ValueError):
            fiscal.anexar(self.c, cid, 'virus.exe', b'MZ')

    # ---- cenários do gestor
    def test_g1_manual_e_depois_xml_nao_conta_duas_vezes(self):
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Frigorífico Boi Bom', 'day': '2026-12-10',
                                             'itens': [{'nome': 'Picanha', 'qtd': 40, 'unidade': 'KG', 'valor': 3000, 'area': 'Churrasqueira'}]})
        k = chave(30)
        r = fiscal.importar_xml(self.c, nfe(k, [('PIC BOV RESF', 40, 75, '')], dia='2026-12-11', nome='FRIGORIFICO BOI BOM LTDA'))
        self.assertEqual(r, banco.POSSIVEL_DUPLICATA)
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 300000)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM suppliers').fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT doc FROM suppliers').fetchone()[0], '11111111000111')
        doc = [d for d in relatorios.notas_pendentes(self.c) if d['kind'] == banco.POSSIVEL_DUPLICATA][0]
        self.assertEqual(fiscal.substituir_manual(self.c, doc['hash']), cid)
        compra = relatorios.compra(self.c, {'id': cid})
        self.assertEqual((compra['source'], compra['ref'], compra['total']), ('NF-e', k, 300000))
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 300000)

    def test_g1b_sao_compras_diferentes(self):
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Frigorífico Boi Bom', 'day': '2026-12-10',
                                       'itens': [{'nome': 'Picanha', 'valor': 3000, 'area': 'Churrasqueira'}]})
        fiscal.importar_xml(self.c, nfe(chave(31), [('PICANHA', 1, 3000, '')], dia='2026-12-12', nome='Frigorifico Boi Bom'))
        doc = [d for d in relatorios.notas_pendentes(self.c) if d['kind'] == banco.POSSIVEL_DUPLICATA][0]
        fiscal.importar_como_nova(self.c, doc['hash'])
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 600000)

    def test_g1c_xml_antes_e_manual_depois_avisa(self):
        fiscal.importar_xml(self.c, nfe(chave(32), [('PICANHA', 1, 3000, '')], dia='2026-12-10'))
        with self.assertRaises(fiscal.Duplicado):
            fiscal.salvar_despesa(self.c, {'fornecedor': 'Outro nome', 'day': '2026-12-12',
                                           'itens': [{'nome': 'Picanha', 'valor': 3000, 'area': 'Churrasqueira'}]})

    def test_g4_devolucao_de_uma_peca(self):
        fiscal.importar_xml(self.c, nfe(chave(35), [('PICANHA', 40, 75, ''), ('MAMINHA', 10, 50, '')]))
        cid = self.c.execute('SELECT id FROM purchases').fetchone()[0]
        it = relatorios.compra(self.c, {'id': cid})['itens'][0]
        fiscal.abater(self.c, cid, it['id'], '5', '375,00', 'peça com cheiro')
        c = relatorios.compra(self.c, {'id': cid})
        self.assertEqual((c['total'], c['itens'][0]['total'], c['itens'][0]['qty']), (312500, 262500, '35'))
        cons = relatorios.consumo(self.c, {'area': 'Churrasqueira'})
        self.assertEqual(sum(i['total'] for i in cons['itens']), 312500)
        fiscal.desfazer_abatimento(self.c, c['ajustes'][0]['id'])
        self.assertEqual(relatorios.compra(self.c, {'id': cid})['total'], 350000)
        fiscal.abater(self.c, cid, None, 0, 100, 'desconto comercial')
        self.assertEqual(relatorios.compra(self.c, {'id': cid})['total'], 340000)

    def test_g5_unidade_no_lancamento(self):
        fiscal.salvar_despesa(self.c, {'fornecedor': 'A', 'day': '2026-12-01', 'itens': [{'nome': 'Picanha', 'qtd': 10, 'unidade': 'KG', 'valor': 700, 'area': 'Churrasqueira'}]})
        fiscal.salvar_despesa(self.c, {'fornecedor': 'B', 'day': '2026-12-08', 'itens': [{'nome': 'picanha', 'qtd': 5, 'unidade': 'KG', 'valor': 380, 'area': 'Churrasqueira'}]})
        self.assertEqual(self.c.execute("SELECT COUNT(*), unit FROM products").fetchone()[:], (1, 'KG'))
        it = relatorios.itens(self.c, {})[0]
        self.assertEqual((it['qtd'], it['unit']), (15, 'KG'))

    def test_g8_preco_subiu(self):
        for n, (d, v) in enumerate([('2026-11-05', 70), ('2026-11-20', 72), ('2026-12-05', 82)]):
            fiscal.salvar_despesa(self.c, {'fornecedor': f'F{n}', 'day': d, 'itens': [{'nome': 'Picanha', 'qtd': 10, 'unidade': 'KG', 'valor': v * 10, 'area': 'Churrasqueira'}]})
        alertas = relatorios.precos_subindo(self.c, '2026-12-01', '2026-12-31')
        self.assertEqual((alertas[0]['nome'], alertas[0]['antes'], alertas[0]['agora']), ('Picanha', 7100, 8200))
        self.assertAlmostEqual(alertas[0]['variacao'], 15.5)

    def test_g9_bonificacao_nao_distorce_preco(self):
        xml = nfe(chave(36), [('CERVEJA LATA', 100, 4, ''), ('CERVEJA LATA', 20, 4, '')], vnf=400)
        xml = xml.replace(b'<cProd>2</cProd><xProd>CERVEJA LATA</xProd><NCM></NCM><CFOP>5102',
                          b'<cProd>2</cProd><xProd>CERVEJA LATA</xProd><NCM></NCM><CFOP>5910')
        fiscal.importar_xml(self.c, xml)
        i = relatorios.consumo(self.c, {'area': 'Bebidas'})['itens'][0]
        self.assertEqual((i['qtd'], i['qtd_paga'], i['total']), (120, 100, 40000))
        self.assertEqual(i['total'] / i['qtd_paga'], 400)   # R$ 4,00 por lata
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 40000)   # total da nota sem o brinde: não desconta de novo

    def test_g10_comparacao_com_mesmos_dias(self):
        from datetime import date
        h = date(2026, 12, 13)
        self.assertEqual(relatorios.periodo_anterior('2026-12-01', '2026-12-31', h), ('2026-11-01', '2026-11-13', '2026-12-13'))
        self.assertEqual(relatorios.periodo_anterior('2026-01-01', '2026-12-31', h), ('2025-01-01', '2025-12-13', '2026-12-13'))
        self.assertEqual(relatorios.periodo_anterior('2026-11-01', '2026-11-30', h), ('2026-10-01', '2026-10-30', '2026-11-30'))
        self.assertEqual(relatorios.periodo_anterior('2026-12-04', '2026-12-10', h), ('2026-11-27', '2026-12-03', '2026-12-10'))
        self.assertEqual(relatorios.periodo_anterior('2026-03-01', '2026-03-31', date(2026, 3, 31)), ('2026-02-01', '2026-02-28', '2026-03-31'))

    def test_nomes_de_carne(self):
        for n in ('PIC BOV RESF', 'CX BOV RESF', 'JAVALI', 'COST SUINA'):
            self.assertEqual(classificar(n)[0], 'Churrasqueira', n)

    def nota_preco(self, i, nome, qtd, valor, un='UN', extra='', dia='2026-12-05', emit='11111111000111'):
        xml = nfe(chave(i,emit),[(nome,qtd,valor,'04011010')],dia=dia,emit=emit)
        xml = xml.replace(b'<uCom>UN',('<uCom>'+un).encode()).replace(b'</prod>',(extra+'</prod>').encode())
        self.assertEqual(fiscal.importar_xml(self.c,xml),'completa')

    def test_preco_leite_caixas_e_desconto(self):
        self.nota_preco(51,'LEITE LÍDER INT UHT 12X1L',10,61,'CX','<vDesc>10.00</vDesc>')
        self.nota_preco(52,'LEITE LAR 1000ML',6,5.24,dia='2026-12-09',emit='22222222000222')
        r = precos.consulta(self.c,{})
        self.assertEqual(r['quantidade'],1)
        x = r['lista'][0]
        self.assertEqual((x['nome'],x['tamanho'],x['ultimo'],x['compras']),('Leite','1 L',524,2))
        self.assertAlmostEqual(x['media'],(60000+3144)/126)
        self.assertAlmostEqual(x['variacao'],4.8)
        d = precos.consulta(self.c,{'grupo':x['id']})
        self.assertEqual([a['preco'] for a in d['dias']],[500,524])
        self.assertEqual(d['linhas'][1]['quantidade'],120)
        self.assertEqual(len(d['fornecedores']),2)
        self.assertEqual(precos.consulta(self.c,{'q':'lider'})['lista'][0]['ultimo'],500)
        self.assertEqual(precos.consulta(self.c,{'fim':'2026-12-08'})['lista'][0]['compras'],1)
        self.assertEqual(precos.consulta(self.c,{'fornecedor':r['fornecedores'][1]['id']})['lista'][0]['compras'],1)
        self.assertEqual(precos.consulta(self.c,{'area':'Limpeza'})['quantidade'],0)
        self.assertEqual(precos.consulta(self.c,{'filtro':'alta'})['quantidade'],1)
        self.assertEqual(precos.consulta(self.c,{'filtro':'queda'})['quantidade'],0)

    def test_preco_multiplicadores(self):
        for descricao in ['12X1L','1L x 12','12 x 1000ml','12 un 1 litro','C/12 1 LT','CX12 1L','12UNDx1L']:
            r = precos.interpretar('LEITE LAR '+descricao,'CX')
            self.assertEqual((r[0],r[2],r[3],r[-1]),('Leite',12,'1 L',''),descricao)
        self.nota_preco(51,'LEITE LAR 10×12 UN',1,600,'CX')
        self.nota_preco(52,'LEITE LIDER 10X12 UN',120,5)
        x = precos.consulta(self.c,{})['lista'][0]
        self.assertEqual((x['media'],x['ultimo'],x['compras']),(500,500,2))
        self.nota_preco(53,'LEITE LAR 10X12 UN',10,60,'CX')
        self.assertEqual(precos.consulta(self.c,{})['pendentes'],1)

    def test_preco_xml_confirma_caixas(self):
        self.nota_preco(54,'LEITE LAR 10X12 UN',10,60,'CX','<qTrib>120</qTrib><uTrib>UN</uTrib>')
        r = precos.consulta(self.c,{})
        self.assertEqual((r['pendentes'],r['lista'][0]['ultimo']),(0,500))
        self.assertTrue(precos.interpretar('SACO 10X12','CX')[-1])

    def test_preco_xml_e_devolucao(self):
        self.nota_preco(53,'LEITE LAR 1 L',10,60,'CX','<qTrib>120</qTrib><uTrib>UN</uTrib>')
        cid,iid = self.c.execute('SELECT purchase_id,id FROM items').fetchone()
        fiscal.abater(self.c,cid,iid,2,120)
        self.c.execute('DELETE FROM preco_tributacao')
        banco._migrar_v5(self.c)
        x = precos.consulta(self.c,{})['lista'][0]
        self.assertEqual(x['media'],500)
        d = precos.consulta(self.c,{'grupo':x['id']})['linhas'][0]
        self.assertEqual((d['quantidade'],d['fator']),(96,12))
        self.nota_preco(54,'LEITE LAR 12X1 L',10,60,'CX','<qTrib>60</qTrib><uTrib>UN</uTrib>')
        self.assertEqual(precos.consulta(self.c,{})['pendentes'],1)

    def test_preco_variantes(self):
        for n in ['Leite em pó','leite condensado','creme de leite','Leite de coco','Leite de soja',
                  'doce de leite','leite desnatado','LEITE ZERO LACTOSE','Leite semidesnatado','biscoito de leite']:
            self.assertNotEqual(precos.interpretar(n,'UN')[0],'Leite')
        self.nota_preco(51,'LEITE LAR 1L',10,5)
        self.nota_preco(52,'LEITE LIDER 500ML',20,2.5)
        self.nota_preco(53,'Leite',5,5,'L')
        # líquido comprado por litro vira "unidade de 1 L": nunca aparece preço por litro
        r = precos.consulta(self.c,{})
        self.assertEqual(r['quantidade'],2)
        grupos = {(x['tamanho'],x['un']):x for x in r['lista']}
        self.assertEqual(set(grupos),{('1 L','UN'),('500 ml','UN')})
        self.assertEqual((grupos[('1 L','UN')]['compras'],grupos[('1 L','UN')]['media']),(2,500))

    def test_preco_peso_mesmo_dia(self):
        self.nota_preco(51,'ARROZ BRANCO SABOR SUL 6x5KG',1,120,'FD')
        self.nota_preco(52,'ARROZ BRANCO',10,6,'KG')
        r = precos.consulta(self.c,{})
        grupos = {(x['un'],x['tamanho']):x for x in r['lista']}
        self.assertEqual(set(grupos),{('UN','5 kg'),('KG','')})       # pacote fechado x peso cobrado: separados
        self.assertEqual(grupos[('UN','5 kg')]['ultimo'],2000)        # R$ 20 o pacote de 5 kg
        self.assertEqual(grupos[('KG','')]['ultimo'],600)             # R$ 6 o kg
        d = precos.consulta(self.c,{'grupo':grupos[('UN','5 kg')]['id']})
        self.assertEqual((len(d['dias']),d['dias'][0]['preco'],len(d['linhas'])),(1,2000,1))

    def test_preco_regra_reversivel_e_por_fornecedor(self):
        self.nota_preco(51,'LATICINIO ABC',2,60,'CX')
        i = precos.consulta(self.c,{'filtro':'revisar'})['lista'][0]
        o = dict(id=i['id'],nome='Leite',base='UN',tamanho='1000 ml',fator='12')
        for campo,valor in [('fator',0),('fator','1,2'),('tamanho','dois'),('nome',''),('base','CX')]:
            with self.assertRaises(ValueError):
                precos.regra(self.c,{**o,campo:valor})
        precos.regra(self.c,o)
        self.nota_preco(52,'LATICINIO ABC',1,60,'CX')
        self.nota_preco(53,'LATICINIO ABC',1,70,'CX',emit='22222222000222')
        r = precos.consulta(self.c,{})
        x = r['lista'][0]
        self.assertEqual((x['nome'],x['media'],x['compras'],r['pendentes']),('Leite',500,2,1))
        self.assertEqual(self.c.execute('SELECT description,qty,total FROM items ORDER BY id').fetchone()[:],
                         ('LATICINIO ABC','2',12000))
        precos.regra(self.c,{'id':i['id'],'remover':True})
        self.assertEqual(precos.consulta(self.c,{})['pendentes'],2)

    def test_preco_manual_e_fora_dos_gastos(self):
        for n in range(3):
            self.nota_preco(50+n,'LEITE LIDER',1,15)
        self.c.execute("UPDATE purchases SET status='excluded' WHERE id=(SELECT MIN(id) FROM purchases)")
        self.c.execute("UPDATE purchases SET status='canceled' WHERE id=(SELECT MAX(id) FROM purchases)")
        self.c.execute("UPDATE items SET sem_custo=1 WHERE purchase_id IN (SELECT id FROM purchases WHERE status='active')")
        fiscal.salvar_despesa(self.c,dict(fornecedor='Loja X',day='2026-12-15',
                              itens=[dict(nome='Leite Lar',unidade='UN',qtd=5,valor=25,area='Cozinha')]))
        self.assertEqual(precos.consulta(self.c,{})['lista'][0]['media'],500)
        self.assertEqual(precos.consulta(self.c,{'origem':'NF-e'})['quantidade'],0)

    def test_preco_varias_linhas_e_paginacao(self):
        itens = [('Leite Lar',2,4,''),('Leite Lider',4,7,'')]
        itens += [('Teste '+str(i),1,3,'') for i in range(60)]
        fiscal.importar_xml(self.c,nfe(chave(51),itens))
        r = precos.consulta(self.c,{})
        self.assertEqual((r['quantidade'],len(r['lista'])),(61,50))
        self.assertEqual(len(precos.consulta(self.c,{'pagina':1})['lista']),11)
        x = precos.consulta(self.c,{'q':'leite'})['lista'][0]
        self.assertEqual((x['ultimo'],x['compras'],x['variacao']),(600,1,None))

    def test_itens_por_area_busca_e_periodo(self):
        for dia,nome,area,valor in [
                ('2026-11-25','Arroz branco','Cozinha',40),
                ('2026-12-01','Arroz branco','Cozinha',20),
                ('2026-12-03','Arroz integral','Loja',25),
                ('2026-12-06','Feijão','Cozinha',9),
                ('2026-12-07','Outro','A classificar',10)]:
            fiscal.salvar_despesa(self.c, {'fornecedor':nome,'day':dia,
                'itens':[{'nome':nome,'area':area,'valor':valor}]})
        listar = app.GET['/api/itens']
        q = {'area':'Cozinha','inicio':'2026-12-01','fim':'2026-12-31'}
        self.assertEqual([x['name'] for x in listar(self.c,q)], ['Arroz branco','Feijão'])
        x = listar(self.c,dict(q,q='arroz'))
        self.assertEqual([(i['name'],i['total']) for i in x], [('Arroz branco',2000)])
        self.assertEqual(len(listar(self.c,{})),4)
        self.assertEqual(listar(self.c,{'area':'A classificar'}),listar(self.c,{'pendentes':'1'}))
        self.assertEqual(listar(self.c,{'area':'A classificar'})[0]['name'],'Outro')
        app.POST['/api/item'](self.c,{'id':x[0]['id'],'area':'Balcão'})
        self.assertFalse(listar(self.c,dict(q,q='arroz')))
        self.assertEqual(listar(self.c,{'area':'Balcão'})[0]['name'],'Arroz branco')
        with self.assertRaises(ValueError):
            listar(self.c,{'area':'Desconhecida'})

    def test_sem_aba_financeira(self):
        html = (config.WEB/'index.html').read_text(encoding='utf-8')
        self.assertNotIn('/api/agenda',app.GET)
        for texto in ('Contas a pagar','paginaPagar',"ir('pagar')",'data-p="pagar"'):
            self.assertNotIn(texto,html)
        self.assertIn('data-p="precos"',html)
        self.assertIn('id="iarea"',html)
        self.assertEqual(set(relatorios.inicio(self.c,{})['pendencias']),{'sem_area','notas','duplicadas'})

    def test_iniciador_prefere_python_com_janela(self):
        with patch.object(iniciar,'instalacoes',return_value=['atual','anterior']), \
             patch.object(iniciar,'funciona',side_effect=lambda e,t: t==iniciar.CHECAR or e=='anterior'), \
             patch.object(iniciar.subprocess,'run') as rodar:
            self.assertEqual(iniciar.escolher(),'anterior')
            rodar.assert_not_called()

    def test_janela_sucesso_e_falha_sem_abrir_navegador(self):
        webview = MagicMock()
        with patch.object(sys,'argv',['app.py']), patch.dict(sys.modules,{'webview':webview}), \
             patch.object(app,'criar_servidor') as servidor, patch.object(app.threading,'Thread'), \
             patch.object(banco,'preparar'), patch.object(app.webbrowser,'open') as abrir:
            app.main()
            webview.create_window.assert_called_once()
            self.assertIn('127.0.0.1', webview.create_window.call_args.args[1])
            webview.start.assert_called_once()
            webview.start.side_effect = RuntimeError('componente indisponível')
            with self.assertRaises(RuntimeError):
                app.main()
            abrir.assert_not_called()
            self.assertEqual(servidor.return_value.server_close.call_count,2)

    def test_pessoal_painel_e_areas(self):
        fiscal.salvar_despesa(self.c, {'fornecedor':'Loja', 'day':'2026-12-05',
            'itens':[{'nome':'Arroz','area':'Cozinha','valor':'21,50'}]})
        folha = dict(tipo='funcionarios',mes='2026-12',nome='Ana',funcao='Caixa',valor='2.000,50')
        extra = dict(tipo='extras',mes='2026-12',nome='José',dia='2026-12-15',valor='120')
        for o in [folha,extra]:
            app.POST['/api/pessoal'](self.c,o)
        q = dict(inicio='2026-12-01',fim='2026-12-31')
        i = app.GET['/api/inicio'](self.c,q)
        self.assertEqual((i['total'],i['folha'],i['extras'],i['total_compras']),(214200,200050,12000,2150))
        self.assertEqual((i['compras'],),(1,))
        self.assertEqual(sum(x['total'] for x in i['areas']),i['total'])
        self.assertEqual(len(i['fornecedores']),1)
        for area,nome in [('Extras','José'),('Folha de pagamento','Ana')]:
            d = relatorios.consumo(self.c,dict(q,area=area))
            self.assertEqual(d['total_periodo'],i['total'])
            self.assertEqual(d['pessoal'][0]['nome'],nome)
            self.assertFalse(d['itens'])
        self.assertEqual(precos.consulta(self.c,q)['produtos'],1)
        self.assertEqual(len(relatorios.itens(self.c,q)),1)
        self.assertNotIn('José',relatorios.planilha(self.c,q).decode('utf-8-sig'))
        self.assertEqual(relatorios.inicio(self.c,dict(q,inicio='2026-12-15'))['total'],12000)
        self.assertEqual(relatorios.inicio(self.c,dict(q,fim='2026-12-01'))['total'],200050)
        vazio = relatorios.inicio(self.c,dict(inicio='2027-01-01'))
        self.assertEqual({x['label']:x['total'] for x in vazio['areas']},{'Folha de pagamento':0,'Extras':0})

    def test_folha_mensal_copiar_sem_duplicar(self):
        salvar = app.POST['/api/pessoal']
        copiar = app.POST['/api/folha-copiar']
        listar = app.GET['/api/pessoal']
        dez = dict(tipo='funcionarios',mes='2026-12')
        jan = dict(tipo='funcionarios',mes='2027-01')
        for nome in ['José','Maria']:
            salvar(self.c,dict(dez,nome=nome,funcao='Cozinha',valor='1.500'))
        salvar(self.c,dict(tipo='extras',mes='2026-12',dia='2026-12-24',nome='João',valor='100,00'))
        self.assertEqual(listar(self.c,jan)['quantidade_anterior'],2)
        self.assertEqual(listar(self.c,jan)['total'],0)
        self.assertEqual(copiar(self.c,jan)['copiados'],2)
        with self.assertRaises(ValueError):
            copiar(self.c,jan)
        with self.assertRaises(ValueError):
            copiar(self.c,dict(jan,tipo='extras'))
        self.assertEqual(listar(self.c,dict(jan,tipo='extras'))['total'],0)
        self.assertEqual(listar(self.c,jan)['total'],300000)
        pessoa = listar(self.c,jan)['lista'][0]
        salvar(self.c, dict(jan,id=pessoa['id'],nome='Novo nome',funcao='Caixa',valor='2000.25'))
        self.assertEqual(listar(self.c,jan)['total'],350025)
        self.assertEqual(listar(self.c,dez)['total'],300000)
        app.POST['/api/pessoal-excluir'](self.c,dict(jan,id=pessoa['id']))
        self.assertEqual(listar(self.c,jan)['total'],150000)
        self.assertEqual(listar(self.c,dez)['total'],300000)

    def test_pessoal_duplicados_e_limites(self):
        salvar = app.POST['/api/pessoal']
        base = dict(tipo='extras',mes='2026-12',dia='2026-12-14',nome='João',valor='120,50')
        r = salvar(self.c,base)
        self.assertIn('aviso',salvar(self.c,dict(base,nome=' joÃO ')))
        self.assertEqual(relatorios.inicio(self.c,{})['total'],12050)
        salvar(self.c,dict(base,confirmar=True))
        salvar(self.c,dict(base,dia='2026-12-15'))
        self.assertEqual(relatorios.inicio(self.c,{})['total'],36150)
        self.assertEqual(relatorios.inicio(self.c,{'inicio':'2026-12-15'})['extras'],12050)
        for chave,valor in [('tipo','outros'),('mes','2026-13'),('dia','2026-11-15'),('dia','2026-12-32'),
                            ('nome','  '),('valor','-1'),('valor','0'),('valor','1,009'),('valor','Infinity')]:
            with self.assertRaises(ValueError):
                salvar(self.c,{**base,chave:valor})
        with self.assertRaises(ValueError):
            salvar(self.c,dict(base,tipo='funcionarios'))
        with self.assertRaises(ValueError):
            app.POST['/api/pessoal-excluir'](self.c,dict(base,id=r['id'],tipo='funcionarios'))
        folha = dict(base,tipo='funcionarios',funcao='Atendente')
        salvar(self.c,folha)
        self.assertIn('aviso',salvar(self.c,dict(folha,valor=130)))
        self.assertEqual(relatorios.inicio(self.c,{})['folha'],12050)

    def test_pessoal_edicao_e_exclusao(self):
        dados = dict(tipo='extras',mes='2026-12',dia='2026-12-01',nome=' Maria ',valor='R$ 180,00')
        codigo = app.POST['/api/pessoal'](self.c,dados)['id']
        alterar = dict(dados,id=codigo,dia='2026-12-08',valor=200)
        app.POST['/api/pessoal'](self.c,alterar)
        lista = app.GET['/api/pessoal'](self.c,dados)['lista']
        self.assertEqual(len(lista),1)
        self.assertEqual((lista[0]['nome'],lista[0]['funcao'],lista[0]['valor']),('Maria','',20000))
        self.assertEqual(relatorios.inicio(self.c,{'fim':'2026-12-07'})['total'],0)
        app.POST['/api/pessoal-excluir'](self.c,alterar)
        self.assertEqual(relatorios.inicio(self.c,{})['total'],0)

    def test_cadastro_e_registro_dos_marcados(self):
        cad = app.POST['/api/cadastro']
        reg = app.POST['/api/pessoal-registrar']
        listar = app.GET['/api/pessoal']
        ana = cad(self.c,dict(tipo='funcionarios',nome='Ana',funcao='Caixa',valor='2.000'))['id']
        beto = cad(self.c,dict(tipo='funcionarios',nome='Beto',funcao='Cozinha',valor='1.800'))['id']
        with self.assertRaises(ValueError):
            cad(self.c,dict(tipo='funcionarios',nome=' ana ',funcao='X',valor='1'))
        jan = dict(tipo='funcionarios',mes='2027-01')
        self.assertEqual(len(listar(self.c,jan)['cadastro']),2)
        r = reg(self.c,dict(jan,itens=[{'id':ana},{'id':beto,'valor':'1.900,00'}]))
        self.assertEqual((r['registrados'],r['total']),(2,390000))
        self.assertIn('aviso',reg(self.c,dict(jan,itens=[{'id':ana}])))
        self.assertEqual(listar(self.c,jan)['total'],390000)
        self.assertEqual(listar(self.c,dict(jan,mes='2027-02'))['total'],0)
        self.assertEqual(listar(self.c,jan)['cadastro'][1]['valor'],180000)  # cadastro não muda
        app.POST['/api/cadastro-excluir'](self.c,dict(tipo='funcionarios',id=ana))
        self.assertEqual(listar(self.c,jan)['total'],390000)  # despesa já lançada continua
        x = cad(self.c,dict(tipo='extras',nome='Garçom sábado',valor='150'))['id']
        ext = dict(tipo='extras',mes='2027-01',dia='2027-01-09')
        reg(self.c,dict(ext,itens=[{'id':x}]))
        self.assertIn('aviso',reg(self.c,dict(ext,itens=[{'id':x}])))
        reg(self.c,dict(ext,dia='2027-01-16',itens=[{'id':x}]))
        self.assertEqual(listar(self.c,ext)['total'],30000)
        with self.assertRaises(ValueError):
            reg(self.c,dict(ext,itens=[]))

    def test_mes_comeca_em_dia_escolhido(self):
        app.POST['/api/inicio-mes'](self.c,{'dia':10})
        self.assertEqual(app.GET['/api/config'](self.c,{})['inicio_mes'],10)
        for dia in (0,29,'x'):
            with self.assertRaises(ValueError):
                app.POST['/api/inicio-mes'](self.c,{'dia':dia})
        salvar = app.POST['/api/pessoal']
        salvar(self.c,dict(tipo='funcionarios',mes='2027-01',nome='Ana',funcao='Caixa',valor='1000'))
        salvar(self.c,dict(tipo='extras',mes='2027-01',dia='2027-02-05',nome='Zé',valor='100'))
        with self.assertRaises(ValueError):
            salvar(self.c,dict(tipo='extras',mes='2027-01',dia='2027-01-05',nome='Zé',valor='100'))
        janeiro = dict(inicio='2027-01-10',fim='2027-02-09')
        i = relatorios.inicio(self.c,janeiro)
        self.assertEqual((i['folha'],i['extras']),(100000,10000))
        self.assertEqual(relatorios.inicio(self.c,dict(inicio='2026-12-10',fim='2027-01-09'))['total'],0)
        d = app.GET['/api/pessoal'](self.c,dict(tipo='extras',mes='2027-01'))
        self.assertEqual((d['inicio'],d['fim'],d['total']),('2027-01-10','2027-02-09',10000))
        from datetime import date
        self.assertEqual(relatorios.periodo_anterior('2027-01-10','2027-02-09',date(2027,1,20),10),
                         ('2026-12-10','2026-12-20','2027-01-20'))

    def test_preco_kg_so_para_peso_cobrado_e_embalagem_fechada_por_unidade(self):
        self.nota_preco(51,'ACUCAR REFINADO 5KG',4,20,'UN')
        self.nota_preco(52,'COCA COLA 600ML',12,4,'UN',dia='2026-12-09',emit='22222222000222')
        self.nota_preco(53,'PICANHA BOVINA',10,80,'KG',dia='2026-12-10',emit='33333333000333')
        por = {x['nome']:x for x in precos.consulta(self.c,{})['lista']}
        self.assertEqual((por['Açúcar refinado']['un'],por['Açúcar refinado']['tamanho']),('UN','5 kg'))
        self.assertAlmostEqual(por['Açúcar refinado']['ultimo'],2000)   # R$ 20,00 o pacote de 5 kg
        self.assertEqual((por['Coca cola']['un'],por['Coca cola']['tamanho']),('UN','600 ml'))
        self.assertEqual(por['Picanha bovina']['un'],'KG')              # kg só para o que é cobrado por peso
        self.assertAlmostEqual(por['Picanha bovina']['ultimo'],8000)
        for x in por.values():
            self.assertIn(x['un'],('UN','KG'))
        # fardo em litros sem tamanho de cada unidade não gera preço por litro: vai para conferir
        self.assertEqual(precos.interpretar('AGUA MINERAL','CX','L','12')[-1],'Informe quantas unidades vêm e o tamanho de cada uma.')
        # kg na nota, mas descrição em ml: inconsistente, precisa conferir
        self.assertTrue(precos.interpretar('CC ZERO PET 600ML 6U','KG')[-1])

    def test_area_bebidas_e_aprendizado(self):
        from moinho.cadastro.classificador import AREAS
        self.assertIn('Bebidas',AREAS)
        # a NF traz água sem a palavra "água": a regra ensinada vale para qualquer marca
        fiscal.importar_xml(self.c, nfe(chave(61), [('CRYSTAL SEM GAS 500ML', 12, 2, ''), ('PRODUTO QUALQUER', 1, 5, '')]))
        pid = self.c.execute("SELECT id FROM products WHERE name LIKE 'CRYSTAL%'").fetchone()[0]
        r = app.POST['/api/item'](self.c, {'id': pid, 'area': 'Cozinha'})   # o usuário corrige
        self.assertEqual(r['termo'], 'crystal')
        fiscal.aprender_regra(self.c, {'termo': 'Água mineral', 'area': 'Bebidas'})
        out = fiscal.aprender_regra(self.c, {'termo': 'crystal', 'area': 'Bebidas'})
        self.assertEqual(out['atualizados'], 0)                              # origem manual não é sobrescrita
        self.assertEqual(self.c.execute('SELECT area FROM products WHERE id=?', (pid,)).fetchone()[0], 'Cozinha')
        # próxima nota: marcas diferentes, mesma regra
        fiscal.importar_xml(self.c, nfe(chave(62), [('AGUA MINERAL SAO LOURENCO 1,5L', 6, 3, ''), ('CRYSTAL COM GAS CP', 6, 2, '')],
                                        emit='22222222000222'))
        areas = {r['name']: r['area'] for r in self.c.execute('SELECT name, area FROM products')}
        self.assertEqual(areas['AGUA MINERAL SAO LOURENCO 1,5L'], 'Bebidas')
        self.assertEqual(areas['CRYSTAL COM GAS CP'], 'Bebidas')
        self.assertEqual(len(app.GET['/api/regras'](self.c, {})), 2)
        app.POST['/api/regra-area-excluir'](self.c, {'termo': 'crystal'})
        self.assertEqual(len(app.GET['/api/regras'](self.c, {})), 1)
        with self.assertRaises(ValueError):
            fiscal.aprender_regra(self.c, {'termo': 'x', 'area': 'Bebidas'})
        with self.assertRaises(ValueError):
            fiscal.aprender_regra(self.c, {'termo': 'suco', 'area': 'Inexistente'})

    def test_regra_atualiza_itens_ja_cadastrados(self):
        fiscal.importar_xml(self.c, nfe(chave(63), [('AGUA MINERAL INDAIA 500ML', 12, 2, '')]))
        self.c.execute("UPDATE products SET area='Cozinha', origem='nome'")  # sugestão automática errada
        out = fiscal.aprender_regra(self.c, {'termo': 'agua', 'area': 'Bebidas'})
        self.assertEqual(out['atualizados'], 1)
        self.assertEqual(self.c.execute('SELECT area, origem FROM products').fetchone()[:], ('Bebidas', 'aprendido'))

    def test_sem_pagamento_no_sistema(self):
        html = (config.WEB/'index.html').read_text(encoding='utf-8')
        for texto in ('Registrar pagamento','Falta pagar','Vencimentos','pagamento-remover','Pago em compras','Em aberto nas compras'):
            self.assertNotIn(texto,html)
        for rota in ('/api/pagamento','/api/vencimentos','/api/pagamento-remover'):
            self.assertNotIn(rota,app.POST)
        self.assertFalse(hasattr(fiscal,'pagar'))
        i = relatorios.inicio(self.c,{})
        for chave_ in ('pago','aberto','juros','descontos'):
            self.assertNotIn(chave_,i)
        self.assertNotIn('payments',{r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table'")})

    def test_subgrupos_reconhecidos_e_aprendidos(self):
        from moinho.cadastro.classificador import classificar_sub, SUBGRUPOS
        casos = [('ALFACE CREPE KG', 'Cozinha', 'Hortifruti'), ('MILHO VERDE LATA 200G', 'Cozinha', 'Conservas'),
                 ('TEMPERO COMPLETO 1KG', 'Cozinha', 'Temperos'), ('PEITO DE FRANGO', 'Cozinha', 'Proteínas'),
                 ('QUEIJO MUSSARELA', 'Cozinha', 'Laticínios e frios'), ('ARROZ TIPO 1', 'Cozinha', 'Mercearia'),
                 ('PICANHA BOVINA', 'Churrasqueira', 'Bovinos'), ('CARVAO VEGETAL 10KG', 'Churrasqueira', 'Carvão e lenha'),
                 ('POLPA DE ACEROLA', 'Bebidas', 'Polpas'), ('SUCO DEL VALLE UVA', 'Bebidas', 'Polpas'),
                 ('RED BULL 250ML', 'Bebidas', 'Refrigerantes e energéticos'), ('AGUA MINERAL 500ML', 'Bebidas', 'Água'),
                 ('ACUCAR SACHE 5G', 'Balcão', 'Sachês'), ('ADOCANTE SACHE', 'Balcão', 'Sachês'),
                 ('GELO EM CUBOS', 'Balcão', 'Descartáveis e apoio'), ('DETERGENTE NEUTRO', 'Limpeza', 'Químicos'),
                 ('BALA FINI', 'Loja', ''), ('ALUGUEL', 'Gastos fixos', ''), ('LAMPADA LED', 'Manutenções', '')]
        for nome, area, esperado in casos:
            self.assertEqual(classificar_sub(nome, area)[0], esperado, nome)
        for area in ('Loja', 'Gastos fixos', 'Manutenções'):
            self.assertNotIn(area, SUBGRUPOS)
        # item novo da NF já entra com subgrupo; área sem subgrupos fica vazia
        fiscal.importar_xml(self.c, nfe(chave(71), [('ALFACE AMERICANA', 1, 5, ''), ('BALA FINI', 1, 3, '')]))
        subs = {r['name']: (r['area'], r['sub'], r['sub_origem']) for r in self.c.execute('SELECT * FROM products')}
        self.assertEqual(subs['ALFACE AMERICANA'], ('Cozinha', 'Hortifruti', 'nome'))
        self.assertEqual(subs['BALA FINI'][1], '')
        # usuário corrige e ensina: "americana" passa a ser Mercearia (qualquer marca)
        pid = self.c.execute("SELECT id FROM products WHERE name='ALFACE AMERICANA'").fetchone()[0]
        r = app.POST['/api/item'](self.c, {'id': pid, 'sub': 'Mercearia'})
        self.assertTrue(r['termo_sub'])
        with self.assertRaises(ValueError):
            app.POST['/api/item'](self.c, {'id': pid, 'sub': 'Bovinos'})   # subgrupo de outra área
        fiscal.aprender_regra_sub(self.c, {'termo': 'cenoura', 'area': 'Cozinha', 'sub': 'Conservas'})
        fiscal.importar_xml(self.c, nfe(chave(72), [('CENOURA RALADA', 1, 5, '')], emit='22222222000222'))
        self.assertEqual(self.c.execute("SELECT sub FROM products WHERE name='CENOURA RALADA'").fetchone()[0], 'Conservas')
        self.assertEqual(len(app.GET['/api/regras-sub'](self.c, {})), 1)
        # definido à mão não é sobrescrito pela regra
        out = fiscal.aprender_regra_sub(self.c, {'termo': 'alface', 'area': 'Cozinha', 'sub': 'Hortifruti'})
        self.assertEqual(self.c.execute('SELECT sub FROM products WHERE id=?', (pid,)).fetchone()[0], 'Mercearia')
        # mudar a área do item refaz o subgrupo (Mercearia não existe em Bebidas)
        app.POST['/api/item'](self.c, {'id': pid, 'area': 'Bebidas'})
        self.assertEqual(self.c.execute('SELECT sub FROM products WHERE id=?', (pid,)).fetchone()[0], '')
        app.POST['/api/regra-sub-excluir'](self.c, {'termo': 'cenoura'})
        self.assertEqual([r['termo'] for r in app.GET['/api/regras-sub'](self.c, {})], ['alface'])

    def test_subgrupos_nos_relatorios(self):
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Horta', 'day': '2026-12-02', 'itens': [
            {'nome': 'Alface', 'valor': 10, 'area': 'Cozinha'}, {'nome': 'Tomate', 'valor': 20, 'area': 'Cozinha'},
            {'nome': 'Arroz', 'valor': 30, 'area': 'Cozinha'}, {'nome': 'Coisa estranha', 'valor': 5, 'area': 'Cozinha'}]})
        d = relatorios.consumo(self.c, {'area': 'Cozinha', 'inicio': '2026-12-01', 'fim': '2026-12-31'})
        self.assertEqual({x['sub']: x['total'] for x in d['subgrupos']}, {'Hortifruti': 3000, 'Mercearia': 3000, '': 500})
        self.assertEqual(sum(x['total'] for x in d['subgrupos']), sum(i['total'] for i in d['itens']))
        itens = app.GET['/api/itens']
        self.assertEqual(sorted(i['name'] for i in itens(self.c, {'area': 'Cozinha', 'sub': 'Hortifruti'})), ['Alface', 'Tomate'])
        self.assertEqual([i['name'] for i in itens(self.c, {'area': 'Cozinha', 'sub': '-'})], ['Coisa estranha'])
        self.assertEqual(app.GET['/api/config'](self.c, {})['subgrupos']['Balcão'][0], 'Sachês')
        self.assertNotIn('Loja', app.GET['/api/config'](self.c, {})['subgrupos'])

    def test_precos_por_subgrupo(self):
        self.nota_preco(81,'ALFACE CREPE',10,3,'KG')
        self.nota_preco(82,'TOMATE ITALIANO',10,6,'KG',emit='22222222000222')
        self.nota_preco(83,'REFRIG COLA 2L',6,9,'UN',emit='33333333000333')
        todos = precos.consulta(self.c,{})['lista']
        self.assertEqual({x['nome']:(x['area'],x['sub']) for x in todos},
                         {'Alface crepe':('Cozinha','Hortifruti'),'Tomate italiano':('Cozinha','Hortifruti'),
                          'Refrig cola':('Bebidas','Refrigerantes e energéticos')})
        self.assertEqual(len(precos.consulta(self.c,{'sub':'Hortifruti'})['lista']),2)
        self.assertEqual(len(precos.consulta(self.c,{'area':'Bebidas','sub':'Cervejas'})['lista']),0)
        self.assertEqual(len(precos.consulta(self.c,{'sub':'-'})['lista']),0)
        ordem = [x['sub'] for x in precos.consulta(self.c,{'ordem':'sub'})['lista']]
        self.assertEqual(ordem,['Refrigerantes e energéticos','Hortifruti','Hortifruti'])   # Bebidas antes de Cozinha

    def test_cupom_de_mercado_le_a_pagina_da_sefaz(self):
        d = cupom.ler(cupom_html())
        self.assertEqual((d['mercado'], d['doc'], d['day'], d['numero'], d['serie']),
                         ('IRMAOS MUFFATO E CIA LTDA', '76430438011297', '2026-11-03', '197992', '16'))
        self.assertEqual(d['chave'], '41261176430438011297650160001979921123456789')
        self.assertEqual((len(d['itens']), d['total'], d['pagar'], d['aviso'], d['identificado']), (6, '315.95', '315.95', '', False))
        self.assertEqual(d['itens'][0], {'nome': 'LIMAO', 'codigo': '959', 'qtd': '2.74', 'unidade': 'KG', 'valor': '35.59'})
        self.assertEqual([i['nome'] for i in d['itens']], ['LIMAO', 'MAMAO FORMOSA', 'KIWI FRUTITAS 600G', 'BROCOLIS NINJA', 'ALHO', 'CENOURA'])
        self.assertEqual(d['itens'][2]['unidade'], 'UN')
        # também funciona com o texto copiado da página (Ctrl+A, Ctrl+C)
        texto = cupom._texto(cupom_html())
        self.assertEqual(len(cupom.ler(texto)['itens']), 6)
        # soma diferente do valor a pagar: avisa
        self.assertIn('diferente', cupom.ler(cupom_html(pagar='300,00'))['aviso'])
        with self.assertRaises(ValueError):
            cupom.ler('texto qualquer sem itens')

    def test_cupom_vira_despesa_sem_cnpj_da_empresa_e_nao_duplica(self):
        d = app.POST['/api/cupom-ler'](self.c, {'texto': cupom_html()})
        self.assertIsNone(d['existente'])
        itens = [{'nome': i['nome'], 'qtd': i['qtd'], 'unidade': i['unidade'], 'valor': i['valor'],
                  'area': app.GET['/api/sugerir'](self.c, {'nome': i['nome'], 'fornecedor': d['mercado']})['area']} for i in d['itens']]
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': d['mercado'], 'doc': d['doc'], 'day': d['day'], 'ref': d['chave'],
                                             'notes': 'Cupom NFC-e', 'itens': itens})
        compra = relatorios.compra(self.c, {'id': cid})
        self.assertEqual((compra['total'], compra['source'], len(compra['itens'])), (31595, 'Manual', 6))
        areas = {i['produto']: i['area'] for i in compra['itens']}
        self.assertEqual(areas['LIMAO'], 'Cozinha')
        self.assertEqual(areas['BROCOLIS NINJA'], 'Cozinha')
        subs = {r['name']: r['sub'] for r in self.c.execute('SELECT name, sub FROM products')}
        self.assertEqual(subs['LIMAO'], 'Hortifruti')
        self.assertEqual(app.POST['/api/cupom-ler'](self.c, {'texto': cupom_html()})['existente'], cid)
        with self.assertRaises(ValueError):
            fiscal.salvar_despesa(self.c, {'fornecedor': d['mercado'], 'day': d['day'], 'ref': d['chave'], 'itens': itens})

    def test_cupom_por_link_do_qrcode(self):
        link = 'http://www.fazenda.pr.gov.br/nfce/qrcode?p=41261176430438011297650160001979921123456789|2|1|1|AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        self.assertEqual(cupom.achar_link('veja ' + link + ' ok'), link)
        for ruim in ('http://evil.example.com/nfce/qrcode?p=1', 'https://www.fazenda.pr.gov.br/outra?p=1',
                     'http://www.fazenda.pr.gov.br.evil.com/nfce/qrcode?p=1', 'sem link'):
            self.assertIsNone(cupom.achar_link(ruim), ruim)
        pedidos = []
        antigo = cupom._abrir
        cupom._abrir = lambda url: (pedidos.append(url), cupom_html().encode('utf-8'))[1]
        try:
            d = app.POST['/api/cupom-ler'](self.c, {'texto': link})
        finally:
            cupom._abrir = antigo
        self.assertEqual(len(pedidos), 1)
        self.assertTrue(pedidos[0].startswith('https://www.fazenda.pr.gov.br/nfce/qrcode?p='))
        self.assertEqual((len(d['itens']), d['mercado'], d['doc']), (6, 'IRMAOS MUFFATO E CIA LTDA', '76430438011297'))
        with self.assertRaises(ValueError):
            cupom.baixar('http://evil.example.com/nfce/qrcode?p=1')
        def falha(url):
            raise OSError('sem rede')
        cupom._abrir = falha
        try:
            with self.assertRaises(ValueError) as erro:
                cupom.baixar(link)
        finally:
            cupom._abrir = antigo
        self.assertIn('Ctrl+A', str(erro.exception))

    def test_notas_mostra_manuais_e_cupons_so_para_consulta(self):
        fiscal.importar_xml(self.c, nfe(chave(91), [('ARROZ', 1, 20, '')]))
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Feira', 'day': '2026-12-03', 'itens': [{'nome': 'Alface', 'valor': 10, 'area': 'Cozinha'}]})
        d = app.POST['/api/cupom-ler'](self.c, {'texto': cupom_html()})
        fiscal.salvar_despesa(self.c, {'fornecedor': d['mercado'], 'doc': d['doc'], 'day': '2026-12-04', 'ref': d['chave'],
                                       'itens': [{'nome': i['nome'], 'qtd': i['qtd'], 'valor': i['valor'], 'area': 'Cozinha'} for i in d['itens']]})
        q = {'inicio': '2026-12-01', 'fim': '2026-12-31'}
        todas = relatorios.notas(self.c, q)
        self.assertEqual(sorted(n['kind'] for n in todas), ['completa', 'cupom', 'manual'])
        self.assertEqual([n['supplier'] for n in relatorios.notas(self.c, dict(q, tipo='cupons'))], ['IRMAOS MUFFATO E CIA LTDA'])
        self.assertEqual([n['supplier'] for n in relatorios.notas(self.c, dict(q, tipo='manuais'))], ['Feira'])
        self.assertEqual(len(relatorios.notas(self.c, dict(q, tipo='completas'))), 1)
        self.assertEqual([n['supplier'] for n in relatorios.notas(self.c, dict(q, q='feira'))], ['Feira'])
        self.assertTrue(all(n['compra'] for n in todas))
        # listar não cria documento nenhum (nada vai para a SEFAZ)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM documents').fetchone()[0], 1)

    def test_pack_de_refrigerante_sai_por_garrafa(self):
        # SPAL: caixa com 6 garrafas e peso no XML; o preço deve sair por garrafa, nunca por kg
        for d in ('CC Pet 600ml 6 Pack FL', 'CC Zero PET 600ml 6U FL'):
            nome, base, fator, tam, fonte, erro = precos.interpretar(d, 'CX', 'KG', '0.006')
            self.assertEqual((base, fator, tam, erro), ('UN', 6, '600 ml', ''), d)
        self.assertTrue(precos.interpretar('CC Pet 600ml FL', 'CX', 'KG', '0.006')[-1])

    def test_backup(self):
        alvo = backup.fazer_backup(agora_mesmo=True)
        con = sqlite3.connect(alvo)
        n = con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]
        con.close()
        self.assertGreater(n, 5)


