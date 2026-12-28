"""Testes de precos (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from datetime import date, timedelta
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.cadastro import separacao as separacao_mod

HOJE = date(2026, 12, 18)


def atras(dias):
    """Data (AAAA-MM-DD) alguns dias antes do 'hoje' fixo dos testes."""
    return (HOJE - timedelta(days=dias)).isoformat()


class TestesPrecos(Base):
    """precos"""

    def setUp(self):
        super().setUp()
        patcher = patch('moinho.telas.base.hoje', return_value=HOJE)   # a janela da média conta a partir deste dia
        patcher.start()
        self.addCleanup(patcher.stop)

    def nota_preco(self, i, nome, qtd, valor, un='UN', extra='', dia='2026-12-05', emit='11111111000111'):
        xml = nfe(chave(i,emit),[(nome,qtd,valor,'04011010')],dia=dia,emit=emit)
        xml = xml.replace(b'<uCom>UN',('<uCom>'+un).encode()).replace(b'</prod>',(extra+'</prod>').encode())
        self.assertEqual(fiscal.importar_xml(self.c,xml),'completa')

    def test_g9_bonificacao_nao_distorce_preco(self):
        xml = nfe(chave(36), [('CERVEJA LATA', 100, 4, ''), ('CERVEJA LATA', 20, 4, '')], vnf=400)
        xml = xml.replace(b'<cProd>2</cProd><xProd>CERVEJA LATA</xProd><NCM></NCM><CFOP>5102',
                          b'<cProd>2</cProd><xProd>CERVEJA LATA</xProd><NCM></NCM><CFOP>5910')
        fiscal.importar_xml(self.c, xml)
        i = relatorios.consumo(self.c, {'area': 'Bebidas'})['itens'][0]
        self.assertEqual((i['qtd'], i['qtd_paga'], i['total']), (120, 100, 40000))
        self.assertEqual(i['total'] / i['qtd_paga'], 400)   # R$ 4,00 por lata
        self.assertEqual(relatorios.inicio(self.c, {})['total'], 40000)   # total da nota sem o brinde: não desconta de novo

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

    def test_preco_kg_so_para_peso_cobrado_e_embalagem_fechada_por_unidade(self):
        self.nota_preco(51,'ACUCAR REFINADO 5KG',4,20,'UN')
        self.nota_preco(52,'COCA COLA 600ML',12,4,'UN',dia='2026-12-09',emit='22222222000222')
        self.nota_preco(53,'PICANHA BOVINA',10,80,'KG',dia='2026-12-10',emit='33333333000333')
        por = {x['nome']:x for x in precos.consulta(self.c,{})['lista']}
        self.assertEqual((por['Açúcar refinado']['un'],por['Açúcar refinado']['tamanho']),('UN','5 kg'))
        self.assertAlmostEqual(por['Açúcar refinado']['ultimo'],2000)   # R$ 20,00 o pacote de 5 kg
        # 0.11: o grupo leva o nome do produto (marca separada)
        self.assertEqual((por['Refrigerante cola']['un'],por['Refrigerante cola']['tamanho']),('UN','600 ml'))
        self.assertEqual(por['Picanha']['un'],'KG')              # kg só para o que é cobrado por peso
        self.assertAlmostEqual(por['Picanha']['ultimo'],8000)
        for x in por.values():
            self.assertIn(x['un'],('UN','KG'))
        # fardo em litros sem tamanho de cada unidade não gera preço por litro: vai para conferir
        self.assertEqual(precos.interpretar('AGUA MINERAL','CX','L','12')[-1],'Informe quantas unidades vêm e o tamanho de cada uma.')
        # kg na nota, mas descrição em ml: inconsistente, precisa conferir
        self.assertTrue(precos.interpretar('CC ZERO PET 600ML 6U','KG')[-1])

    def test_precos_por_subgrupo(self):
        self.nota_preco(81,'ALFACE CREPE',10,3,'KG')
        self.nota_preco(82,'TOMATE ITALIANO',10,6,'KG',emit='22222222000222')
        self.nota_preco(83,'REFRIG COLA 2L',6,9,'UN',emit='33333333000333')
        todos = precos.consulta(self.c,{})['lista']
        # 0.11: o grupo leva o nome do produto separado da descrição
        self.assertEqual({x['nome']:(x['area'],x['sub']) for x in todos},
                         {'Alface crepe':('Cozinha','Hortifruti'),'Tomate':('Cozinha','Hortifruti'),
                          'Refrigerante cola':('Bebidas','Refrigerantes e energéticos')})
        self.assertEqual(len(precos.consulta(self.c,{'sub':'Hortifruti'})['lista']),2)
        self.assertEqual(len(precos.consulta(self.c,{'area':'Bebidas','sub':'Cervejas'})['lista']),0)
        self.assertEqual(len(precos.consulta(self.c,{'sub':'-'})['lista']),0)
        ordem = [x['sub'] for x in precos.consulta(self.c,{'ordem':'sub'})['lista']]
        self.assertEqual(ordem,['Refrigerantes e energéticos','Hortifruti','Hortifruti'])   # Bebidas antes de Cozinha

    def test_pack_de_refrigerante_sai_por_garrafa(self):
        # SPAL: caixa com 6 garrafas e peso no XML; o preço deve sair por garrafa, nunca por kg
        for d in ('CC Pet 600ml 6 Pack FL', 'CC Zero PET 600ml 6U FL'):
            nome, base, fator, tam, fonte, erro = precos.interpretar(d, 'CX', 'KG', '0.006')
            self.assertEqual((base, fator, tam, erro), ('UN', 6, '600 ml', ''), d)
        self.assertTrue(precos.interpretar('CC Pet 600ml FL', 'CX', 'KG', '0.006')[-1])

    def test_embalagem_incerta_nao_vira_preco_por_unidade(self):
        """Revisão 0.11 (visto nos dados reais): 'BATON 32(30X16G)' em UN é preço da caixa; a separação
        não sabe quantas unidades vêm, então o item fica para conferir em vez de aparecer por unidade de 16 g."""
        self.nota_preco(61, 'BATON 32(30X16G) BR', 1, 41.19, 'UN')
        r = precos.consulta(self.c, {})
        self.assertEqual((r['quantidade'], r['pendentes']), (0, 1))
        self.assertTrue(separacao_mod.tamanho_incerto(
            self.c.execute('SELECT motivo FROM analise_item').fetchone()[0]))


class TestesPrecosPorProduto(Base):
    """precos: junção por produto e tamanho, menor valor e janela da média (dados fictícios)."""

    def setUp(self):
        super().setUp()
        patcher = patch('moinho.telas.base.hoje', return_value=HOJE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def compra(self, nome, qtd, valor, dias, fornecedor='Mercado A', unidade='UN'):
        fiscal.salvar_despesa(self.c, {'fornecedor': fornecedor, 'day': atras(dias), 'confirmar': True,
                                       'itens': [{'nome': nome, 'qtd': qtd, 'valor': valor, 'unidade': unidade,
                                                  'area': 'Cozinha'}]})

    def analise(self, nome, base, marca='', tipo='', medida='ml', quantidade='1000', tamanho='1 L',
                embalagem=1, situacao='certo'):
        pid = self.c.execute('SELECT id FROM products WHERE name=?', (nome,)).fetchone()[0]
        self.c.execute('INSERT OR IGNORE INTO bases(nome, nome_norm, criado) VALUES(?,?,?)',
                       (base, base.lower(), '2026-12-01'))
        bid = self.c.execute('SELECT id FROM bases WHERE nome_norm=?', (base.lower(),)).fetchone()[0]
        mid = None
        if marca:
            self.c.execute('INSERT OR IGNORE INTO marcas(nome, nome_norm) VALUES(?,?)', (marca, marca.lower()))
            mid = self.c.execute('SELECT id FROM marcas WHERE nome_norm=?', (marca.lower(),)).fetchone()[0]
        self.c.execute('INSERT OR REPLACE INTO analise_item(product_id, base_id, tipo, marca_id, medida, quantidade,'
                       ' tamanho, embalagem, situacao, atualizado) VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (pid, bid, tipo, mid, medida, quantidade, tamanho, embalagem, situacao, '2026-12-01'))

    def leites(self):
        """Três marcas e dois tipos de leite de 1 L, e um leite de 500 ml."""
        dados = [('Leite Italac 1L', 'Italac', 'Integral', 10, 5.00), ('Leite Piracanjuba 1L', 'Piracanjuba', 'Integral', 6, 6.00),
                 ('Leite Parmalat 1L', 'Parmalat', 'Desnatado', 2, 4.50)]
        for nome, marca, tipo, dias, preco in dados:
            self.compra(nome, 10, preco * 10, dias, fornecedor='F ' + marca)
            self.analise(nome, 'Leite', marca, tipo)
        self.compra('Leite Italac 500ml', 10, 30, 3)
        self.analise('Leite Italac 500ml', 'Leite', 'Italac', 'Integral', quantidade='500', tamanho='500 ml')

    def test_marcas_e_tipos_juntos_e_tamanhos_separados(self):
        self.leites()
        r = precos.consulta(self.c, {})
        self.assertEqual(r['quantidade'], 2)
        por_tam = {x['tamanho']: x for x in r['lista']}
        um = por_tam['1 L']
        self.assertEqual((um['nome'], um['produto'], um['compras'], um['marcas'], um['un']), ('Leite', 'Leite', 3, 3, 'UN'))
        self.assertFalse(um['conferir'])
        self.assertAlmostEqual(um['media'], 15500 / 30)   # 50 + 60 + 45 reais por 30 unidades
        self.assertEqual((um['ultimo'], um['minimo'], um['maximo']), (450, 450, 600))
        self.assertEqual(por_tam['500 ml']['compras'], 1)
        self.assertEqual(por_tam['500 ml']['ultimo'], 300)   # nunca por litro
        d = precos.consulta(self.c, {'grupo': um['id']})
        self.assertEqual([m['nome'] for m in d['por_marca']], ['Italac', 'Parmalat', 'Piracanjuba'])
        self.assertEqual([t['nome'] for t in d['por_tipo']], ['Desnatado', 'Integral'])
        italac = d['por_marca'][0]
        self.assertEqual((italac['media'], italac['ultimo'], italac['menor'], italac['compras'], italac['dia']),
                         (500, 500, 500, 1, atras(10)))
        integral = d['por_tipo'][1]
        self.assertEqual(integral['compras'], 2)
        self.assertAlmostEqual(integral['media'], 550)
        self.assertEqual(len(d['linhas']), 3)

    def test_tipo_nao_separa_o_grupo(self):
        self.compra('Leite integral X 1L', 1, 5, 5)
        self.compra('Leite desnatado X 1L', 1, 6, 4)
        self.analise('Leite integral X 1L', 'Leite', 'X', 'Integral')
        self.analise('Leite desnatado X 1L', 'Leite', 'X', 'Desnatado')
        self.assertEqual(precos.consulta(self.c, {})['quantidade'], 1)

    def test_embalagem_divide_o_preco_da_caixa(self):
        self.compra('Cerveja Skol lata 350ml cx12', 2, 24, 8, unidade='CX')
        self.compra('Cerveja Skol lata 350ml', 10, 10, 2, fornecedor='Mercado B')
        self.analise('Cerveja Skol lata 350ml cx12', 'Cerveja', 'Skol', medida='ml', quantidade='350', tamanho='350 ml', embalagem=12)
        self.analise('Cerveja Skol lata 350ml', 'Cerveja', 'Skol', medida='ml', quantidade='350', tamanho='350 ml')
        r = precos.consulta(self.c, {})
        self.assertEqual(r['quantidade'], 1)
        x = r['lista'][0]
        self.assertEqual((x['compras'], x['un'], x['tamanho']), (2, 'UN', '350 ml'))
        self.assertAlmostEqual(x['media'], 100)         # 34 reais por 34 latas: R$ 1,00
        d = precos.consulta(self.c, {'grupo': x['id']})
        self.assertEqual(sorted(l['quantidade'] for l in d['linhas']), [10, 24])

    def test_peso_cobrado_por_kg(self):
        self.compra('Picanha Friboi', 10, 800, 4, unidade='KG')
        self.analise('Picanha Friboi', 'Picanha', 'Friboi', medida='g', quantidade='', tamanho='')
        x = precos.consulta(self.c, {})['lista'][0]
        self.assertEqual((x['un'], x['ultimo']), ('KG', 8000))

    def test_menor_valor_de_todo_o_historico(self):
        self.compra('Leite Italac 1L', 10, 30, 340, fornecedor='Atacado Velho')   # R$ 3,00, fora do período e da janela
        self.compra('Leite Parmalat 1L', 10, 50, 5, fornecedor='Mercado Novo')
        self.compra('Leite Italac 1L', 10, 55, 2, fornecedor='Mercado Novo')
        self.analise('Leite Italac 1L', 'Leite', 'Italac')
        self.analise('Leite Parmalat 1L', 'Leite', 'Parmalat')
        x = precos.consulta(self.c, {'inicio': atras(10), 'fim': atras(0)})['lista'][0]
        self.assertEqual(x['compras'], 2)
        self.assertEqual(x['menor'], {'valor': 300, 'dia': atras(340), 'marca': 'Italac', 'fornecedor': 'Atacado Velho'})
        self.assertAlmostEqual(x['media'], 525)          # a compra antiga não entra na média de 3 meses
        d = precos.consulta(self.c, {'grupo': x['id'], 'inicio': atras(10), 'fim': atras(0)})
        self.assertEqual(d['resumo']['menor']['valor'], 300)
        italac = [m for m in d['por_marca'] if m['nome'] == 'Italac'][0]
        self.assertEqual(italac['menor'], 300)

    def test_janela_da_media(self):
        self.compra('Leite Italac 1L', 10, 30, 100)   # R$ 3,00 há 100 dias
        self.compra('Leite Italac 1L', 10, 50, 40)    # R$ 5,00 há 40 dias
        self.compra('Leite Italac 1L', 10, 70, 5)     # R$ 7,00 há 5 dias
        self.analise('Leite Italac 1L', 'Leite', 'Italac')
        banco.gravar_preferencia(self.c, 'media_meses', '1')
        x = precos.consulta(self.c, {})['lista'][0]
        self.assertEqual((x['media'], x['media_rotulo']), (700, 'Média · último mês'))
        banco.gravar_preferencia(self.c, 'media_meses', '3')
        x = precos.consulta(self.c, {})['lista'][0]
        self.assertEqual((x['media'], x['media_rotulo']), (600, 'Média · 3 meses'))
        banco.gravar_preferencia(self.c, 'media_meses', '4')
        x = precos.consulta(self.c, {})['lista'][0]
        self.assertEqual((x['media'], x['media_rotulo']), (500, 'Média · 4 meses'))
        banco.gravar_preferencia(self.c, 'media_meses', 'tudo')
        x = precos.consulta(self.c, {})['lista'][0]
        self.assertEqual((x['media'], x['media_rotulo']), (500, 'Média · todo o histórico'))
        self.assertEqual(x['menor']['valor'], 300)
        banco.gravar_preferencia(self.c, 'media_meses', 'tela')
        x = precos.consulta(self.c, {'inicio': atras(50), 'fim': atras(0)})['lista'][0]
        self.assertEqual((x['media'], x['media_rotulo']), (600, 'Média · período da tela'))
        x = precos.consulta(self.c, {'inicio': atras(10), 'fim': atras(0)})['lista'][0]
        self.assertEqual(x['media'], 700)
        d = precos.consulta(self.c, {'grupo': x['id'], 'inicio': atras(10), 'fim': atras(0)})
        self.assertEqual(d['resumo']['media'], 700)

    def test_rotulos_de_todas_as_janelas(self):
        self.compra('Leite Italac 1L', 1, 5, 1)
        esperado = {'1': 'Média · último mês', '2': 'Média · 2 meses', '6': 'Média · 6 meses', '12': 'Média · 12 meses',
                    'tudo': 'Média · todo o histórico', 'tela': 'Média · período da tela'}
        for valor, rotulo in esperado.items():
            banco.gravar_preferencia(self.c, 'media_meses', valor)
            self.assertEqual(precos.consulta(self.c, {})['lista'][0]['media_rotulo'], rotulo)
        banco.gravar_preferencia(self.c, 'media_meses', 'lixo')   # valor estranho no banco volta ao padrão
        self.assertEqual(precos.consulta(self.c, {})['lista'][0]['media_rotulo'], 'Média · 3 meses')

    def test_sem_compra_na_janela_media_nula(self):
        self.compra('Leite Italac 1L', 10, 30, 200)
        self.analise('Leite Italac 1L', 'Leite', 'Italac')
        x = precos.consulta(self.c, {'inicio': atras(300), 'fim': atras(100)})['lista'][0]
        self.assertIsNone(x['media'])
        self.assertEqual(x['media_rotulo'], 'Média · 3 meses')
        self.assertEqual(x['menor']['valor'], 300)
        self.assertEqual(x['ultimo'], 300)
        banco.gravar_preferencia(self.c, 'media_meses', 'tudo')
        self.assertEqual(precos.consulta(self.c, {})['lista'][0]['media'], 300)

    def test_item_sem_analise_aparece_sozinho_para_conferir(self):
        self.compra('Arroz Tio João 5kg', 4, 80, 3)            # sem linha em analise_item
        self.compra('Leite Italac 1L', 4, 20, 3)
        self.compra('Sal grosso', 1, 3, 3)
        self.c.execute('DELETE FROM analise_item')                 # como um banco antigo
        self.analise('Leite Italac 1L', 'Leite', 'Italac', situacao='conferir')   # análise com dúvida
        self.c.execute('INSERT INTO analise_item(product_id, base_id, atualizado) SELECT id, NULL, ? FROM products WHERE name=?',
                       ('2026-12-01', 'Sal grosso'))                             # sem base
        r = precos.consulta(self.c, {})
        self.assertEqual(r['quantidade'], 3)
        for x in r['lista']:
            self.assertTrue(x['conferir'], x['nome'])
        arroz = [x for x in r['lista'] if x['nome'] == 'Arroz'][0]
        self.assertEqual((arroz['marcas'], arroz['menor']['marca']), (0, ''))
        d = precos.consulta(self.c, {'grupo': arroz['id']})
        self.assertEqual((d['por_marca'], d['por_tipo']), ([], []))

    def test_regra_manual_de_preco_vale_mais_que_a_analise(self):
        self.compra('Laticinio ABC', 2, 60, 4, unidade='CX')
        self.analise('Laticinio ABC', 'Laticinio', 'ABC', tamanho='', medida='', quantidade='')
        iid = self.c.execute('SELECT id FROM items').fetchone()[0]
        precos.regra(self.c, {'id': iid, 'nome': 'Leite', 'base': 'UN', 'tamanho': '1000 ml', 'fator': '12'})
        x = precos.consulta(self.c, {})['lista'][0]
        self.assertEqual((x['nome'], x['tamanho'], x['ultimo']), ('Leite', '1 L', 250))
        self.assertTrue(x['conferir'])

    def test_entradas_invalidas(self):
        self.leites()
        for q in ({'inicio': '2026-02-31'}, {'fim': 'ontem'}, {'inicio': '2026-12-31', 'fim': '2026-12-01'},
                  {'grupo': 'naoexiste'}, {'pagina': 'abc'}):
            with self.assertRaises(ValueError, msg=str(q)):
                precos.consulta(self.c, q)
        self.assertEqual(precos.consulta(self.c, {'pagina': -4}), precos.consulta(self.c, {'pagina': 0}))
        self.assertEqual(precos.consulta(self.c, {'pagina': 999})['pagina'], 0)
        self.assertEqual(precos.consulta(self.c, {'q': 'x' * 20000})['quantidade'], 0)
        self.assertEqual(precos.consulta(self.c, {'fornecedor': "1; DROP TABLE items"})['quantidade'], 0)
        self.assertEqual(precos.consulta(self.c, {'filtro': 'xyz', 'ordem': 'xyz'})['quantidade'], 2)
        with self.assertRaises(ValueError):
            precos.regra(self.c, {'id': 999999, 'nome': 'Leite', 'base': 'UN', 'fator': '1'})
        with self.assertRaises(ValueError):
            precos.regra(self.c, {'id': 1, 'nome': 'N' * 500, 'base': 'UN', 'fator': '1'})

    def test_detalhe_traz_product_id(self):
        self.compra('Leite Italac 1L', 10, 30, 10)
        self.compra('Leite Parmalat 1L', 10, 40, 2)
        self.analise('Leite Italac 1L', 'Leite', 'Italac')
        self.analise('Leite Parmalat 1L', 'Leite', 'Parmalat')
        x = precos.consulta(self.c, {})['lista'][0]
        pid = self.c.execute("SELECT id FROM products WHERE name='Leite Parmalat 1L'").fetchone()[0]
        self.assertEqual(x['product_id'], pid)       # a compra mais recente
        d = precos.consulta(self.c, {'grupo': x['id']})
        self.assertEqual(d['resumo']['product_id'], pid)
        self.assertTrue(all(l['product_id'] for l in d['linhas']))
        for campo in ('produto', 'marcas', 'conferir', 'media_rotulo', 'menor'):
            self.assertIn(campo, d['resumo'])
