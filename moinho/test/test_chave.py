"""Testes de chave (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesChave(Base):
    """chave"""

    def test_chave_com_letras(self):
        # Exemplo publicado da regra do CNPJ alfanumérico (soma 421, dígito 8)
        self.assertEqual(fiscal.chave_nfe('352607AB000000000001550010000000011000000018'),
                         '352607AB000000000001550010000000011000000018')
        with self.assertRaises(ValueError):
            fiscal.chave_nfe('352607AB000000000001550010000000011000000017')
        k = chave(5, '12ABC34501DE35')
        self.assertEqual(fiscal.importar_xml(self.c, nfe(k, [('ARROZ', 1, 10, '')], emit='12ABC34501DE35')), 'completa')
