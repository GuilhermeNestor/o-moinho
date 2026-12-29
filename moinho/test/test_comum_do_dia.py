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


def test_mes_sem_venda_lida_traz_o_esperado_sem_mexer_nos_totais(base):
    for i in range(6):                                              # seis quintas e, na última, também a janta
        dia = (date(2026, 10, 29) + timedelta(7 * i)).isoformat()
        lancar(base, dia, 300, 10)
        lancar(base, dia, 100, turno='janta')
    lancar(base, '2025-12-25', 900)
    d = tela.vendas(base, {'inicio': '2027-03-07', 'fim': '2027-04-06'})       # bem depois da última venda
    assert (d['total'], d['total_pessoas'], d['dias'], d['ultima_venda']) == (0, 0, [], '2026-12-03')
    assert len(d['comum']) == 31
    por = {x['dia']: x for x in d['comum']}
    quinta = por['2027-03-11']
    assert (quinta['total'], quinta['vendas']['almoco'], quinta['vendas']['janta'], quinta['total_pessoas']) == (40000, 30000, 10000, 10)
    assert quinta['formas']['almoco']['dinheiro'] == 30000
    assert por['2027-03-12']['total'] == 0                          # sexta sem nada para comparar: não inventa
    natal = tela.vendas(base, {'inicio': '2026-12-07', 'fim': '2027-01-06'})['comum'][18]
    assert (natal['dia'], natal['especial'], natal['ultima']) == ('2026-12-25', 'Natal', {'dia': '2025-12-25', 'total': 90000})


def test_esperado_vale_as_12_semanas_ate_a_ultima_venda(base):
    for i in range(16):                                             # quatro sextas antigas de 9000 e doze de 100
        lancar(base, (date(2026, 7, 3) + timedelta(7 * i)).isoformat(), 9000 if i < 4 else 100)
    h = Historico(base)
    assert h.parecidos_do_esperado('2027-02-05') == h.parecidos('2026-10-23')
    assert quantil([h.vendas[d] for d in h.parecidos_do_esperado('2027-02-05')], .5) == 10000


def test_com_venda_ou_sem_historico_nao_ha_esperado(base):
    periodo = {'inicio': '2026-11-07', 'fim': '2026-12-06'}
    assert tela.vendas(base, periodo)['comum'] == []                # banco sem venda nenhuma
    lancar(base, '2026-11-13', 100)
    assert tela.vendas(base, periodo)['comum'] == []                # mês com venda, mesmo pela metade
    assert tela.vendas(base, {'inicio': '2025-05-07', 'fim': '2025-06-06'})['comum'] == []   # antes da primeira venda
    assert tela.vendas(base, {})['comum'] == []
