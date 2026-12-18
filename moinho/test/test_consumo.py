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
