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

    def _despesa(self, **mudancas):
        o = {'fornecedor': 'Feira', 'day': '2026-12-03', 'itens': [{'nome': 'Tomate', 'qtd': 2, 'valor': 10, 'area': 'Cozinha'}]}
        o.update(mudancas)
        return o

    def test_entradas_invalidas_nao_gravam_nada(self):
        item = {'nome': 'Tomate', 'qtd': 1, 'valor': 10, 'area': 'Cozinha'}
        casos = [self._despesa(day='2026-02-31'), self._despesa(day='hoje'), self._despesa(itens=[]),
                 self._despesa(itens=[dict(item, qtd=0)]), self._despesa(itens=[dict(item, qtd=-2)]),
                 self._despesa(itens=[dict(item, qtd='abc')]), self._despesa(itens=[dict(item, valor='-5')]),
                 self._despesa(itens=[dict(item, valor='abc')]), self._despesa(itens=[dict(item, valor=10 ** 12)]),
                 self._despesa(itens=[dict(item, qtd=10 ** 12)]), self._despesa(itens=[dict(item, area='Inexistente')]),
                 self._despesa(itens=[dict(item, nome='N' * 500)]), self._despesa(itens=[dict(item, nome='', valor=3)]),
                 self._despesa(ref='123'), self._despesa(ref='x' * 100), self._despesa(fornecedor='F' * 500),
                 self._despesa(notes='n' * 5000), self._despesa(id=999999), self._despesa(id='abc')]
        for o in casos:
            with self.assertRaises(ValueError, msg=str(o)[:120]):
                fiscal.salvar_despesa(self.c, o)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM purchases').fetchone()[0], 0)

    def test_corrigir_so_lancamento_manual(self):
        fiscal.importar_xml(self.c, nfe(chave(61), [('ARROZ', 1, 20, '')]))
        cid = self.c.execute('SELECT id FROM purchases').fetchone()[0]
        with self.assertRaises(ValueError):
            fiscal.salvar_despesa(self.c, self._despesa(id=cid))

    def test_corrigir_nao_duplica_produto(self):
        cid = fiscal.salvar_despesa(self.c, self._despesa())
        fiscal.salvar_despesa(self.c, self._despesa(id=cid, itens=[{'nome': 'Tomate', 'qtd': 4, 'valor': 22, 'area': 'Cozinha'}]))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM products').fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM items').fetchone()[0], 1)
        self.assertEqual(relatorios.compra(self.c, {'id': cid})['total'], 2200)

    def test_sugerir_e_nomes_com_entradas_estranhas(self):
        self.assertEqual(app.GET['/api/sugerir'](self.c, {'nome': 'z' * 5000})['area'], 'A classificar')
        self.assertEqual(app.GET['/api/sugerir'](self.c, {})['area'], 'A classificar')
        self.assertIn('itens', app.GET['/api/nomes'](self.c, {}))
        with self.assertRaises(ValueError):
            app.POST['/api/cupom-ler'](self.c, {'texto': 'lixo sem nada'})

    def test_chave_com_limite_esgotado_vai_para_a_fila(self):
        """Revisão 0.11: sem consultas sobrando, a chave entra na fila em vez de chamar a SEFAZ."""
        from moinho.fiscal import fila
        from moinho.telas import lancar as tela
        k = chave(77)
        with patch.object(fila, 'limite_esgotado', return_value=True), \
             patch.object(fila, 'acordar'), patch.object(tela, 'consultar_sefaz') as consultar:
            with self.assertRaises(ValueError) as erro:
                tela.chave({'key': k, 'consultar': True, 'combinado': True})
            consultar.assert_not_called()
        self.assertIn('Fila de consultas', str(erro.exception))
        with banco.transacao() as c:
            self.assertEqual(c.execute('SELECT situacao FROM fila_sefaz WHERE chave=?', (k,)).fetchone()[0], 'na_fila')
            c.execute('DELETE FROM fila_sefaz WHERE chave=?', (k,))
