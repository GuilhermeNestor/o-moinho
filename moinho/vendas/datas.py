"""Datas especiais (feriados nacionais, Carnaval, Páscoa, Dia das Mães...) calculadas para qualquer ano.

Servem para não misturar esses dias com um dia comum da semana e para mostrar as próximas datas fortes.
Feriado da cidade ou do estado não está aqui."""
from datetime import date, timedelta
from functools import lru_cache

FIXAS = (('01-01', 'Ano-Novo'), ('04-21', 'Tiradentes'), ('05-01', 'Dia do Trabalho'), ('06-12', 'Dia dos Namorados'),
         ('09-07', 'Independência'), ('10-12', 'N. Sra. Aparecida'), ('11-02', 'Finados'), ('11-15', 'Proclamação'),
         ('11-20', 'Consciência Negra'), ('12-24', 'Véspera de Natal'), ('12-25', 'Natal'), ('12-31', 'Véspera de Ano-Novo'))


def pascoa(ano):
    """Domingo de Páscoa (cálculo gregoriano)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    m = (a + 11 * d + 22 * e) // 451
    mes, dia = divmod(d + e - 7 * m + 114, 31)
    return date(ano, mes, dia + 1)


def _segundo_domingo(ano, mes):
    primeiro = date(ano, mes, 1)
    return primeiro + timedelta((6 - primeiro.weekday()) % 7 + 7)


@lru_cache(maxsize=None)
def do_ano(ano):
    """{dia: nome} das datas especiais do ano. Numa coincidência vale a data móvel (ex.: Páscoa em 21/04)."""
    p = pascoa(ano)
    datas = {f'{ano}-{d}': nome for d, nome in FIXAS}
    for dia, nome in ((p - timedelta(48), 'Carnaval (segunda)'), (p - timedelta(47), 'Carnaval'),
                      (p - timedelta(2), 'Sexta-feira Santa'), (p, 'Páscoa'), (p + timedelta(60), 'Corpus Christi'),
                      (_segundo_domingo(ano, 5), 'Dia das Mães'), (_segundo_domingo(ano, 8), 'Dia dos Pais')):
        datas[dia.isoformat()] = nome
    return datas


def nome(dia):
    """Nome da data especial, ou ''."""
    return do_ano(int(dia[:4])).get(dia, '')
