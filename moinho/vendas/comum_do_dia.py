"""O que é comum em cada dia da semana: serve para dizer se um dia foi forte ou fraco e quanta gente esperar.

O comum é o valor do meio (mediana) dos mesmos dias da semana nas 12 semanas anteriores, sem as datas especiais.
Com menos de 4 dias para comparar, valem todos os que existem, mesmo os que vieram depois."""
from datetime import date, timedelta

from moinho.vendas import datas
from moinho.vendas.caixa import PESSOAS

JANELA = timedelta(days=84)
MINIMO = 4
FORTE = 1.15           # data especial entra na lista das fortes a partir de 15% acima do comum


def quantil(valores, q):
    """Quantil com interpolação (0.5 = valor do meio); None sem valores."""
    if not valores:
        return None
    v = sorted(valores)
    p = (len(v) - 1) * q
    i = int(p)
    return v[i] + (v[min(i + 1, len(v) - 1)] - v[i]) * (p - i)


def _semana(dia):
    return date.fromisoformat(dia).weekday()


def _antes(dia):
    return (date.fromisoformat(dia) - JANELA).isoformat()


class Historico:
    """Todos os dias com venda: {dia: total} e {dia: pessoas por tipo}."""

    def __init__(self, c):
        self.vendas = {r[0]: r[1] for r in c.execute(
            'SELECT dia, SUM(dinheiro+debito+credito+pix) t FROM vendas GROUP BY dia HAVING t>0 ORDER BY dia')}
        self.pessoas = {r['dia']: {p: r[p] for p in PESSOAS} for r in c.execute('SELECT * FROM vendas_pessoas')}
        self.comuns = {w: [] for w in range(7)}
        for d in self.vendas:
            if not datas.nome(d):
                self.comuns[_semana(d)].append(d)

    def total_pessoas(self, dia):
        """Pessoas anotadas no dia (0 = nada anotado)."""
        return sum(self.pessoas.get(dia, {}).values())

    def parecidos(self, dia):
        """Os dias que formam o comum de `dia`: mesmo dia da semana, nas 12 semanas antes (ou todos, se forem poucos)."""
        iguais = [d for d in self.comuns[_semana(dia)] if d != dia]
        perto = [d for d in iguais if _antes(dia) <= d < dia]
        return perto if len(perto) >= MINIMO else iguais

    def parecidos_do_esperado(self, dia):
        """Como `parecidos`, para um dia sem venda lida: depois da última venda, valem as 12 semanas até ela."""
        if not self.vendas:
            return []
        d, ultima = date.fromisoformat(dia), date.fromisoformat(max(self.vendas))
        if d > ultima:
            d -= timedelta(weeks=((d - ultima).days - 1) // 7)
        return self.parecidos(d.isoformat())

    def normal(self, dia):
        """Venda comum daquele dia da semana, em centavos; None sem nada para comparar."""
        meio = quantil([self.vendas[d] for d in self.parecidos(dia)], .5)
        return None if meio is None else round(meio)

    def ultima_vez(self, nome, ano):
        """O último dia com venda em que caiu a data especial `nome`, antes de `ano`; None se não houver."""
        return next((d for y in range(ano - 1, ano - 4, -1) for d, n in datas.do_ano(y).items()
                     if n == nome and d in self.vendas), None)

    def semana_tipica(self, fim):
        """Pessoas comuns de segunda a domingo nas 12 semanas até `fim` (ou até a última venda, se vier antes)."""
        if not self.vendas:
            return []
        ate = min(fim, max(self.vendas))
        desde = (date.fromisoformat(ate) - JANELA + timedelta(1)).isoformat()
        lista = []
        for w in range(7):
            dias = [d for d in self.comuns[w] if desde <= d <= ate and self.total_pessoas(d)]

            def meio(tipos, q=.5, dias=dias):
                v = quantil([sum(self.pessoas[d][t] for t in tipos) for d in dias], q)
                return None if v is None else int(v + .5)
            lista.append({'dias': len(dias), 'pessoas': meio(PESSOAS), 'de': meio(PESSOAS, .25), 'ate': meio(PESSOAS, .75),
                          'buffet': meio(('buffet',)), 'rodizio': meio(('rodizio',)),
                          'marmita': meio(('marmita_almoco', 'marmita_janta'))})
        return lista if any(x['dias'] for x in lista) else []

    def proximas(self, hoje, quantas=5):
        """Próximas datas especiais que venderam bem acima do comum da última vez."""
        ano, lista = int(hoje[:4]), []
        for a in (ano, ano + 1):
            for dia, nome in sorted(datas.do_ano(a).items()):
                if dia < hoje or nome == 'Carnaval (segunda)' or any(x['nome'] == nome for x in lista):
                    continue
                antes = self.ultima_vez(nome, a)
                if antes and self.vendas[antes] >= FORTE * (self.normal(antes) or self.vendas[antes]):
                    lista.append({'dia': dia, 'nome': nome, 'ultima': antes, 'total': self.vendas[antes],
                                  'pessoas': self.total_pessoas(antes)})
        maiores = sorted(lista[:7], key=lambda x: -x['total'])[:quantas]     # entre as 7 mais perto, as que mais venderam
        return sorted(maiores, key=lambda x: x['dia'])
