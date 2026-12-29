"""Dia forte ou fraco, quanta gente esperar e datas especiais da tela Vendas. Só números inventados."""
# pylint: disable=missing-function-docstring,redefined-outer-name
from datetime import date, timedelta

import pytest

from moinho.nucleo import banco
from moinho.telas import vendas as tela
from moinho.vendas import datas
from moinho.vendas.comum_do_dia import Historico, quantil


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(banco, 'DB', tmp_path / 'b.sqlite3')
    c = banco.conectar()
    c.executescript(banco.ESQUEMA)
    yield c
    c.close()


def lancar(c, dia, reais, buffet=0, turno='almoco'):
    c.execute('INSERT INTO vendas(dia, turno, dinheiro, debito, credito, pix) VALUES(?,?,?,0,0,0)', (dia, turno, reais * 100))
    if buffet:
        c.execute('INSERT INTO vendas_pessoas(dia, buffet, rodizio, marmita_almoco, chuleta, janta, marmita_janta) '
                  'VALUES(?,?,1,0,0,0,0)', (dia, buffet - 1))


def test_datas_moveis():
    assert [datas.pascoa(a).isoformat() for a in (2024, 2025, 2026, 2027)] == ['2024-03-31', '2025-04-20', '2026-04-05', '2027-03-28']
    assert (datas.nome('2026-05-10'), datas.nome('2026-08-09')) == ('Dia das Mães', 'Dia dos Pais')
    assert (datas.nome('2026-02-17'), datas.nome('2026-06-04'), datas.nome('2026-04-03')) == ('Carnaval', 'Corpus Christi', 'Sexta-feira Santa')
    assert datas.nome('2026-11-19') == ''


def test_quantil():
    assert quantil([], .5) is None and quantil([3], .25) == 3
    assert quantil([4, 1, 3, 2], .5) == 2.5 and quantil([1, 2, 3, 4, 5], .25) == 2


def test_comum_e_o_valor_do_meio_das_12_semanas_sem_feriado(base):
    sexta = date(2026, 11, 27)
    for i, valor in enumerate((100, 9000, 200, 300, 400), 1):        # 20/11 é a semana 1 e é feriado: não conta
        lancar(base, (sexta - timedelta(7 * i)).isoformat(), valor)
    lancar(base, (sexta - timedelta(7 * 13)).isoformat(), 1)         # antiga demais
    lancar(base, sexta.isoformat(), 5000)                             # o próprio dia não entra
    lancar(base, (sexta + timedelta(7)).isoformat(), 1)              # nem o que veio depois
    assert Historico(base).normal(sexta.isoformat()) == 35000


def test_com_pouco_historico_usa_todos_e_sem_nada_nao_inventa(base):
    lancar(base, '2026-03-02', 100)
    h = Historico(base)
    assert h.normal('2026-03-02') is None
    lancar(base, '2026-03-09', 300)
    lancar(base, '2026-03-16', 500)
    assert Historico(base).normal('2026-03-02') == 40000


def test_semana_tipica_so_com_pessoas_anotadas(base):
    assert not Historico(base).semana_tipica('2026-03-31')
    for dia, n in (('2026-03-02', 10), ('2026-03-09', 20), ('2026-03-16', 60), ('2026-03-23', 0)):
        lancar(base, dia, 100, n)
    s = Historico(base).semana_tipica('2026-12-31')
    assert (s[0]['dias'], s[0]['pessoas'], s[0]['buffet'], s[0]['rodizio']) == (3, 20, 19, 1)
    assert len(s) == 7 and s[6]['dias'] == 0 and s[6]['pessoas'] is None


def test_proximas_datas_so_as_que_venderam_bem(base):
    for dia, valor in (('2026-05-03', 100), ('2026-05-10', 300), ('2026-05-17', 100), ('2026-08-02', 100), ('2026-08-09', 101)):
        lancar(base, dia, valor, 5)
    r = Historico(base).proximas('2026-12-29')
    assert [(x['nome'], x['dia'], x['ultima'], x['total'], x['pessoas']) for x in r] == [('Dia das Mães', '2027-05-09', '2026-05-10', 30000, 5)]


def test_tela_traz_formas_por_turno_comum_e_data_especial(base):
    lancar(base, '2026-11-13', 100)
    lancar(base, '2026-11-20', 300)
    lancar(base, '2026-11-20', 50, turno='janta')
    dia = tela.vendas(base, {'inicio': '2026-11-07', 'fim': '2026-12-06'})['dias'][0]
    assert (dia['dia'], dia['especial'], dia['normal'], dia['total']) == ('2026-11-20', 'Consciência Negra', 10000, 35000)
    assert dia['formas']['janta'] == {'dinheiro': 5000, 'debito': 0, 'credito': 0, 'pix': 0} and dia['formas']['cafe']['pix'] == 0
