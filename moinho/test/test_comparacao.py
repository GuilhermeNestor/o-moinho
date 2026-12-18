"""Testes das rotas /api/comparacao/*."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesComparacao(Base):
    """comparacao"""

    def test_corrigir_devolve_item_e_atualizados(self):
        a = produtos.produto(self.c, 'LEITE XPTO UHT 1L', 'UN')
        produtos.produto(self.c, 'LEITE XPTO UHT 500ML', 'UN')
        out = app.POST['/api/comparacao/corrigir'](self.c, {'id': a, 'marca': 'Xpto', 'aplicar_semelhantes': True})
        self.assertEqual(out['item']['marca'], 'Xpto')
        self.assertEqual(out['atualizados'], 1)

    def test_conferir_traz_vezes_e_ultimo_dia(self):
        fiscal.importar_xml(self.c, nfe(chave(31), [('MIST MOOCA 395G', 1, 5, '')], dia='2026-12-05'))
        lista = app.GET['/api/comparacao/conferir'](self.c, {})
        x = [i for i in lista if i['descricao'] == 'MIST MOOCA 395G'][0]
        self.assertEqual((x['vezes'], x['ultimo_dia'], x['situacao']), (1, '2026-12-05', 'conferir'))

    def test_vocabulario_ensinar_e_excluir(self):
        pid = produtos.produto(self.c, 'LEITE TIROL 1L', 'UN')
        app.POST['/api/comparacao/vocabulario'](self.c, {'termo': 'tirol', 'classe': 'marca', 'valor': 'Tirol 2', 'produto': ''})
        self.assertEqual(app.GET['/api/comparacao/item'](self.c, {'id': pid})['marca'], 'Tirol 2')
        app.POST['/api/comparacao/vocabulario-excluir'](self.c, {'termo': 'tirol', 'produto': ''})
        self.assertEqual(app.GET['/api/comparacao/item'](self.c, {'id': pid})['marca'], 'Tirol')
        with self.assertRaises(ValueError):
            app.POST['/api/comparacao/vocabulario'](self.c, {'termo': 'x', 'classe': 'zzz', 'valor': 'Y'})
