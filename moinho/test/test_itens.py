"""Testes de itens (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from datetime import date, timedelta
from moinho.test.apoio import *  # noqa: F401,F403

HOJE = date(2026, 12, 18)


def atras(dias):
    """Data (AAAA-MM-DD) alguns dias antes do 'hoje' fixo dos testes."""
    return (HOJE - timedelta(days=dias)).isoformat()


class TestesItens(Base):
    """itens"""

    def setUp(self):
        super().setUp()
        patcher = patch('moinho.telas.base.hoje', return_value=HOJE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def item(self, nome='Alface', area='Cozinha', dia=None, valor=10):
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Horta', 'day': dia or atras(3), 'confirmar': True,
                                       'itens': [{'nome': nome, 'area': area, 'valor': valor}]})
        return self.c.execute('SELECT id FROM products WHERE name=?', (nome,)).fetchone()[0]

    def test_seta_de_preco_usa_a_janela_da_media(self):
        for dias, v in [(150, 50), (40, 70), (2, 77)]:
            fiscal.salvar_despesa(self.c, {'fornecedor': f'F{dias}', 'day': atras(dias), 'itens': [
                {'nome': 'Picanha', 'qtd': 10, 'unidade': 'KG', 'valor': v * 10, 'area': 'Churrasqueira'}]})
        listar = app.GET['/api/itens']
        self.assertEqual(listar(self.c, {})[0]['variacao'], 10.0)            # 3 meses: 77 contra 70
        banco.gravar_preferencia(self.c, 'media_meses', 'tudo')
        self.assertAlmostEqual(listar(self.c, {})[0]['variacao'], 28.3)      # 77 contra a média de 50 e 70 (60)
        banco.gravar_preferencia(self.c, 'media_meses', '1')
        self.assertIsNone(listar(self.c, {})[0]['variacao'])                 # sem compra na janela

    def test_entradas_invalidas(self):
        pid = self.item()
        listar, salvar = app.GET['/api/itens'], app.POST['/api/item']
        for q in ({'inicio': '2026-02-31'}, {'area': 'Inexistente'}):
            with self.assertRaises(ValueError, msg=str(q)):
                listar(self.c, q)
        self.assertEqual(listar(self.c, {'q': 'z' * 10000}), [])
        self.assertEqual(listar(self.c, {'q': "%' OR 1=1 --"}), [])
        for o in ({'id': 999999, 'area': 'Cozinha'}, {'id': pid, 'area': 'Inexistente'}, {'id': pid, 'nome': 'N' * 500},
                  {'id': pid, 'unidade': 'UNIDADEENORME'}):
            with self.assertRaises(ValueError, msg=str(o)):
                salvar(self.c, o)
        with self.assertRaises(ValueError):
            salvar(self.c, {'id': 'x'})
        self.assertEqual(app.GET['/api/historico'](self.c, {'id': 999999}), [])
        with self.assertRaises(ValueError):
            app.GET['/api/historico'](self.c, {'id': 'x'})
        with self.assertRaises(ValueError):
            app.POST['/api/juntar'](self.c, {'de': pid, 'para': pid})
        with self.assertRaises(ValueError):
            app.POST['/api/juntar'](self.c, {'de': pid, 'para': 999999})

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
