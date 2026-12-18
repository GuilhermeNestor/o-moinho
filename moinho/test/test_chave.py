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

    def test_digito_verificador_e_formato(self):
        k = chave(7)
        self.assertEqual(mod_chave.chave_nfe(k), k)
        self.assertEqual(mod_chave.chave_nfe(' '.join(k[i:i + 4] for i in range(0, 44, 4)).lower()), k)  # espaços e minúsculas
        for ruim in (k[:-1] + str((int(k[-1]) + 1) % 10), k[:43], k + '0', '', None, 'a' * 44, 'ç' * 44, k[:-1] + 'X'):
            with self.assertRaises(ValueError):
                mod_chave.chave_nfe(ruim)

    def test_modelo_da_chave(self):
        k65 = '41261176430438011297650160001979921123456789'    # cupom NFC-e de exemplo
        with self.assertRaises(ValueError):
            mod_chave.chave_nfe(k65)                            # NF-e (55) é o padrão
        self.assertEqual(mod_chave.chave_nfe(k65, ('55', '65')), k65)

    def test_cnpj_alfanumerico(self):
        k = chave(8, '12ABC34501DE35')
        self.assertEqual(mod_chave.chave_nfe(k), k)
        self.assertIsNone(mod_chave.CHAVE_RX.fullmatch('4126' + 'AB' + '1' * 38))   # letras só no lugar do CNPJ
        self.assertIsNone(mod_chave.CHAVE_RX.fullmatch('41261' + 'ç' * 39))
