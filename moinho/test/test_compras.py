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
