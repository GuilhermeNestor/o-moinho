"""Testes de itens (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesItens(Base):
    """itens"""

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
