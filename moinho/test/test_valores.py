"""Testes das conversões de dinheiro, número e data (com entradas ruins)."""
# pylint: disable=missing-function-docstring
from decimal import Decimal

import pytest

from moinho.nucleo.valores import dia, dinheiro, numero


@pytest.mark.parametrize('entrada,esperado', [
    ('12,50', 1250), ('12.50', 1250), (12.5, 1250), (0, 0), (None, 0), ('', 0), ('1.234,56', 123456),
    ('0,005', 1), ('-3,10', -310), (' 7 ', 700), ('0,004', 0),
])
def test_dinheiro_valido(entrada, esperado):
    assert dinheiro(entrada) == esperado


@pytest.mark.parametrize('entrada', ['abc', '12,5,5', 'NaN', 'Infinity', '-Infinity', '1e400', '9' * 30, '1,2x', [1], {}])
def test_dinheiro_invalido_da_valueerror(entrada):
    with pytest.raises(ValueError):
        dinheiro(entrada)


def test_numero_valido():
    assert numero('1,5') == Decimal('1.5')
    assert numero('2.750') == Decimal('2.750')
    assert numero(3) == Decimal(3)
    assert numero('0') == 0


@pytest.mark.parametrize('entrada', ['', None, 'abc', '-1', 'NaN', 'Infinity', '1e400', '9' * 30])
def test_numero_invalido_usa_o_nome_na_mensagem(entrada):
    with pytest.raises(ValueError, match='Quantidade inválido'):
        numero(entrada, 'Quantidade')


def test_dia_valido_e_corta_a_hora():
    assert dia('2026-12-01') == '2026-12-01'
    assert dia('2026-12-01T10:00:00-03:00') == '2026-12-01'


@pytest.mark.parametrize('entrada', ['', None, 'ontem', '2026-13-01', '2026-02-30', '01/12/2026', '2026-1-1', 123])
def test_dia_invalido(entrada):
    with pytest.raises(ValueError, match='Data inválida'):
        dia(entrada)
