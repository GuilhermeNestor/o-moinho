"""Testes de consumo (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesConsumo(Base):
    """consumo"""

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

    def _compra_com_frete(self, ajuste):
        """Três itens de áreas diferentes (R$ 33,33 + 33,33 + 33,34) e um total de nota diferente da soma."""
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Atacado', 'day': '2026-12-10', 'itens': [
            {'nome': 'Carvão', 'valor': '33,33', 'area': 'Churrasqueira'}, {'nome': 'Detergente', 'valor': '33,33', 'area': 'Limpeza'},
            {'nome': 'Arroz', 'valor': '33,34', 'area': 'Cozinha'}]})
        self.c.execute('UPDATE purchases SET total=total+? WHERE id=?', (ajuste, cid))
        return cid

    def test_rateio_do_frete_soma_centavos_exatos(self):
        self._compra_com_frete(100)
        totais, ajustes = relatorios.totais_por_area(self.c, '2026-12-01', '2026-12-31')
        self.assertEqual(sum(totais.values()), 10100)
        self.assertEqual(sum(ajustes.values()), 100)
        self.assertEqual(sorted(ajustes.values()), [33, 33, 34])     # o centavo que sobra vai para o maior item
        self.assertEqual(totais['Cozinha'], 3334 + ajustes['Cozinha'])
        self.assertEqual(relatorios.inicio(self.c, {'inicio': '2026-12-01', 'fim': '2026-12-31'})['total'], 10100)

    def test_rateio_do_desconto_soma_centavos_exatos(self):
        self._compra_com_frete(-99)
        totais, ajustes = relatorios.totais_por_area(self.c, '2026-12-01', '2026-12-31')
        self.assertEqual(sum(totais.values()), 9901)
        self.assertEqual(sum(ajustes.values()), -99)
        self.assertTrue(all(-34 <= v <= -32 for v in ajustes.values()))

    def test_frete_em_compra_de_um_item_so_vai_para_a_area_dele(self):
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Atacado', 'day': '2026-12-10',
                                             'itens': [{'nome': 'Carvão', 'valor': 50, 'area': 'Churrasqueira'}]})
        self.c.execute('UPDATE purchases SET total=total+1 WHERE id=?', (cid,))
        totais, ajustes = relatorios.totais_por_area(self.c, '2026-12-01', '2026-12-31')
        self.assertEqual((totais['Churrasqueira'], ajustes['Churrasqueira']), (5001, 1))

    def test_entradas_invalidas(self):
        for q in ({'inicio': '2026-02-31'}, {'fim': 'abc'}):
            with self.assertRaises(ValueError, msg=str(q)):
                relatorios.consumo(self.c, q)
        self.assertEqual(relatorios.consumo(self.c, {})['total_periodo'], 0)
        self._compra_com_frete(0)
        d = relatorios.consumo(self.c, {'area': 'Area inventada', 'inicio': '2026-12-01', 'fim': '2026-12-31'})
        self.assertIn(d['area'], [a['label'] for a in d['areas']])
        self.assertEqual(relatorios.consumo(self.c, {'area': 'x' * 5000})['total_periodo'], 10000)
        self.assertEqual(relatorios.consumo(self.c, {'inicio': '2035-01-01'})['total_periodo'], 0)
