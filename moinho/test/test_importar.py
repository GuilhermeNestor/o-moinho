"""Testes de importar (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesImportar(Base):
    """importar"""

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

    def test_resumo_sem_itens(self):
        k = chave(10)
        res = f'<resNFe><chNFe>{k}</chNFe><xNome>Distribuidora</xNome><dhEmi>2026-12-01T10:00:00</dhEmi><vNF>10.00</vNF></resNFe>'
        r = fiscal.importar_resposta(self.c, k, soap(res.encode()))
        self.assertIsNone(r['purchase'])
        self.assertEqual(r['documents'][0]['kind'], 'resumo')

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

    def test_chave_invalida_em_resumo_e_evento_e_recusada(self):
        k = chave(30)
        ruim = k[:-1] + str((int(k[-1]) + 1) % 10)          # dígito verificador trocado
        modelos = [
            f'<resNFe><chNFe>{ruim}</chNFe><xNome>X</xNome><vNF>10</vNF><dhEmi>2026-12-01T10:00:00-03:00</dhEmi></resNFe>',
            f'<resNFe><chNFe>123</chNFe><xNome>X</xNome><vNF>10</vNF></resNFe>',
            '<resNFe><xNome>X</xNome><vNF>10</vNF></resNFe>',
            f'<resEvento><chNFe>{ruim}</chNFe><tpEvento>110111</tpEvento></resEvento>',
            f'<procEventoNFe><evento><infEvento><chNFe>{ruim}</chNFe><tpEvento>110111</tpEvento></infEvento></evento></procEventoNFe>',
        ]
        antes = self.c.execute('SELECT COUNT(*) FROM documents').fetchone()[0]
        for xml in modelos:
            with self.assertRaises(ValueError):
                fiscal.importar_xml(self.c, xml.encode())
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM documents').fetchone()[0], antes)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM canceled').fetchone()[0], 0)

    def test_resumo_com_chave_valida_e_nota_repetida(self):
        k = chave(31)
        res = f'<resNFe><chNFe>{k.lower()}</chNFe><xNome>FORN</xNome><vNF>10.00</vNF><dhEmi>2026-12-01T10:00:00-03:00</dhEmi></resNFe>'.encode()
        self.assertEqual(fiscal.importar_xml(self.c, res), 'resumo')
        self.assertEqual(self.c.execute('SELECT ref FROM documents').fetchone()[0], k)   # guarda em maiúsculas
        self.assertEqual(fiscal.importar_xml(self.c, res), 'duplicado')
        nota = nfe(chave(32), [('ARROZ', 1, 10, '')])
        self.assertEqual(fiscal.importar_xml(self.c, nota), 'completa')
        self.assertEqual(fiscal.importar_xml(self.c, nota), 'duplicado')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM purchases').fetchone()[0], 1)

    def test_nfe_que_substitui_manual_mantem_abatimento_da_compra(self):
        """Revisão 0.11: a troca pela NF-e não pode apagar o desconto confirmado da compra."""
        k = chave(31)
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Z', 'day': '2026-12-06', 'ref': k,
                                             'itens': [{'nome': 'Compras', 'valor': 100, 'area': 'Cozinha'}]})
        fiscal.abater(self.c, cid, valor=10, motivo='Desconto combinado', dia_aj='2026-12-07')
        self.assertEqual(relatorios.compra(self.c, {'id': cid})['total'], 9000)
        fiscal.importar_resposta(self.c, k, soap(nfe(k, [('ARROZ', 1, 60, ''), ('DETERGENTE', 1, 40, '')])))
        doc = [d for d in relatorios.notas_pendentes(self.c) if d['ref'] == k][0]
        self.assertEqual(fiscal.substituir_manual(self.c, doc['hash']), cid)
        self.assertEqual(relatorios.compra(self.c, {'id': cid})['total'], 9000)
