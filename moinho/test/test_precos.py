"""Testes de precos (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesPrecos(Base):
    """precos"""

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
        self.assertEqual((por['Coca cola']['un'],por['Coca cola']['tamanho']),('UN','600 ml'))
        self.assertEqual(por['Picanha bovina']['un'],'KG')              # kg só para o que é cobrado por peso
        self.assertAlmostEqual(por['Picanha bovina']['ultimo'],8000)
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
        self.assertEqual({x['nome']:(x['area'],x['sub']) for x in todos},
                         {'Alface crepe':('Cozinha','Hortifruti'),'Tomate italiano':('Cozinha','Hortifruti'),
                          'Refrig cola':('Bebidas','Refrigerantes e energéticos')})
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
