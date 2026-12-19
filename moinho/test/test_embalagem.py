"""Testes da leitura de tamanho e embalagem na descrição."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from decimal import Decimal
from moinho.cadastro.medidas import ler_medidas, ler_rotulo, rotulo
from moinho.test.apoio import *  # noqa: F401,F403


class TestesEmbalagem(Base):
    """embalagem"""

    def test_rotulos(self):
        self.assertEqual(rotulo('ml', Decimal(1000)), '1 L')
        self.assertEqual(rotulo('ml', Decimal(1500)), '1,5 L')
        self.assertEqual(rotulo('g', Decimal(500)), '500 g')
        self.assertEqual(rotulo('g', Decimal(5000)), '5 kg')
        self.assertEqual(ler_rotulo('2,5 kg'), ('g', Decimal('2500')))
        self.assertEqual(ler_rotulo('600 ml'), ('ml', Decimal(600)))
        self.assertIsNone(ler_rotulo('grande'))

    def test_padroes_de_embalagem(self):
        casos = {' lt12 350ml ': (12, 350), ' 6p 473ml ': (6, 473), ' 06 cp 473ml ': (6, 473), ' cp 6 473ml ': (6, 473),
                 ' cx6 350ml ': (6, 350), ' 250mlx24 ': (24, 250), ' c/12 500ml ': (12, 500), ' 12x26g ': (12, 26),
                 ' 6 pack 600ml ': (6, 600), ' 6u 350ml ': (6, 350), ' t1x16 ': (16, None), ' 4x5l ': (4, 5000)}
        for texto, (emb, qtd) in casos.items():
            m = ler_medidas(texto)
            self.assertEqual((m.embalagem, m.quantidade), (emb, None if qtd is None else Decimal(qtd)), texto)

    def test_codigo_da_unidade_da_nota(self):
        self.assertEqual(ler_medidas(' halls 28g ', 'CX021').embalagem, 21)
        self.assertEqual(ler_medidas(' skol 600ml ', 'DZ').embalagem, 12)
        self.assertEqual(ler_medidas(' x 350ml c/12 ', 'CX006').conferir[0][:20], 'A unidade da nota di')
