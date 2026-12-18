"""Testes de lancar (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesLancar(Base):
    """lancar"""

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

    def test_g5_unidade_no_lancamento(self):
        fiscal.salvar_despesa(self.c, {'fornecedor': 'A', 'day': '2026-12-01', 'itens': [{'nome': 'Picanha', 'qtd': 10, 'unidade': 'KG', 'valor': 700, 'area': 'Churrasqueira'}]})
        fiscal.salvar_despesa(self.c, {'fornecedor': 'B', 'day': '2026-12-08', 'itens': [{'nome': 'picanha', 'qtd': 5, 'unidade': 'KG', 'valor': 380, 'area': 'Churrasqueira'}]})
        self.assertEqual(self.c.execute("SELECT COUNT(*), unit FROM products").fetchone()[:], (1, 'KG'))
        it = relatorios.itens(self.c, {})[0]
        self.assertEqual((it['qtd'], it['unit']), (15, 'KG'))
