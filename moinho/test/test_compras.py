"""Testes de compras (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesCompras(Base):
    """compras"""

    def test_excecao_de_area_e_restaurar(self):
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Y', 'day': '2026-12-04',
                                             'itens': [{'nome': 'Carvão', 'qtd': 1, 'valor': 50, 'area': 'Churrasqueira'}]})
        iid = relatorios.compra(self.c, {'id': cid})['itens'][0]['id']
        fiscal.definir_area_item(self.c, iid, 'Loja')
        totais, _ = relatorios.totais_por_area(self.c, '2026-12-01', '2026-12-31')
        self.assertEqual(totais.get('Loja'), 5000)
        fiscal.definir_area_item(self.c, iid, 'Churrasqueira')   # igual ao padrão: volta ao normal
        self.assertIsNone(self.c.execute('SELECT 1 FROM item_area WHERE item_id=?', (iid,)).fetchone())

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

    def _manual(self, valor=100, **extra):
        return fiscal.salvar_despesa(self.c, {'fornecedor': 'Atacado', 'day': '2026-12-04',
                                              'itens': [{'nome': 'Farinha', 'qtd': 1, 'valor': valor, 'area': 'Cozinha'}],
                                              **extra})

    def _total(self, cid):
        return self.c.execute('SELECT total FROM purchases WHERE id=?', (cid,)).fetchone()[0]

    def test_desfazer_desconto_depois_de_corrigir_a_compra(self):
        cid = self._manual(100)
        fiscal.abater(self.c, cid, None, 0, 20, 'desconto combinado')
        self.assertEqual(self._total(cid), 8000)
        aj = self.c.execute('SELECT id FROM ajustes WHERE purchase_id=?', (cid,)).fetchone()[0]
        # corrige a compra: os itens passam a somar R$ 100,00 e o desconto continua valendo
        self._manual(100, id=cid, confirmar=True)
        self.assertEqual(self._total(cid), 8000)
        self.assertEqual(relatorios.compra(self.c, {'id': cid})['ajuste'], -2000)
        fiscal.desfazer_abatimento(self.c, aj)
        self.assertEqual(self._total(cid), 10000)

    def test_abatimento_de_item_some_junto_com_o_item_corrigido(self):
        cid = self._manual(100)
        iid = self.c.execute('SELECT id FROM items WHERE purchase_id=?', (cid,)).fetchone()[0]
        fiscal.abater(self.c, cid, iid, 0, 30, 'item avariado')
        self._manual(70, id=cid, confirmar=True)   # o usuário já digita o valor depois do abatimento
        self.assertEqual(self._total(cid), 7000)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM ajustes').fetchone()[0], 0)

    def test_abatimento_entradas_invalidas(self):
        cid = self._manual(100)
        for args in [(cid + 999, None, 0, 10), (cid, None, 0, 0), (cid, None, 0, -5), (cid, None, 0, 'abc'),
                     (cid, None, 0, 500), (cid, 999999, 0, 10), (cid, None, 'x', 10)]:
            with self.assertRaises(ValueError, msg=str(args)):
                fiscal.abater(self.c, *args)
        with self.assertRaises(ValueError):
            fiscal.abater(self.c, cid, None, 0, 10, 'm', '2026-02-31')
        with self.assertRaises(ValueError):
            fiscal.desfazer_abatimento(self.c, 987654)
        self.assertEqual(self._total(cid), 10000)
        fiscal.abater(self.c, cid, None, 0, 10, 'x' * 5000)
        self.assertLessEqual(len(self.c.execute('SELECT motivo FROM ajustes').fetchone()[0]), 200)

    def test_listas_com_entradas_estranhas(self):
        self._manual(100)
        self.assertEqual(relatorios.compras(self.c, {'pagina': 99})['compras'], [])
        self.assertEqual(relatorios.compras(self.c, {'pagina': -1}), relatorios.compras(self.c, {'pagina': 0}))
        with self.assertRaises(ValueError):
            relatorios.compras(self.c, {'pagina': 'abc'})
        with self.assertRaises(ValueError):
            relatorios.compras(self.c, {'inicio': '2026-13-45'})
        for q in ({'id': 999999}, {'id': 'x'}, {}):
            with self.assertRaises((ValueError, KeyError)):
                relatorios.compra(self.c, q)
        self.assertEqual(relatorios.compras(self.c, {'q': 'z' * 10000})['quantidade'], 0)
        self.assertEqual(relatorios.compras(self.c, {'q': "' OR 1=1 --"})['quantidade'], 0)

    def test_planilha_protege_contra_formula(self):
        for prefixo in ('=', '+', '-', '@', '\t', '\r'):
            self.assertEqual(compras._seguro(prefixo + 'CMD|calc'), "'" + prefixo + 'CMD|calc')
        self.assertEqual(compras._seguro('Arroz 5kg'), 'Arroz 5kg')
        self.assertEqual(compras._seguro(None), '')
        for n, prefixo in enumerate(('=', '+', '-', '@')):
            fiscal.salvar_despesa(self.c, {'fornecedor': f'{prefixo}Forn{n}', 'day': '2026-12-04',
                                           'itens': [{'nome': f'{prefixo}SOMA{n}(A1)', 'qtd': 1, 'valor': 10 + n,
                                                      'area': 'Cozinha'}]})
        import csv
        import io
        linhas = list(csv.reader(io.StringIO(relatorios.planilha(self.c, {}).decode('utf-8-sig')), delimiter=';'))
        self.assertEqual(len(linhas), 5)
        for linha in linhas[1:]:
            for campo in (linha[1], linha[5], linha[6]):   # fornecedor, descrição e item
                self.assertTrue(campo.startswith("'"), campo)
