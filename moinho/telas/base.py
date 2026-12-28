"""Consultas compartilhadas pelas telas (período, totais por área, alta de preços)."""
from collections import defaultdict
from datetime import date, timedelta
import calendar
import unicodedata
from moinho.cadastro.classificador import AREAS, PENDENTE
from moinho.nucleo.banco import ler_preferencia
from moinho.nucleo.valores import dia
from moinho.telas import pessoal
from moinho.telas.pessoal import CATEGORIAS


POR_PAGINA = 50


def periodo(q):
    ini = dia(q['inicio']) if q.get('inicio') else '0001-01-01'
    fim = dia(q['fim']) if q.get('fim') else '9999-12-31'
    return ini, fim


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]


# ---------------------------------------------------------------- busca
def sem_acento(texto):
    """Minúsculas e sem acento: 'AÇOUGUE' e 'acougue' ficam iguais."""
    decomposto = unicodedata.normalize('NFKD', str(texto or ''))
    return ''.join(ch for ch in decomposto if not unicodedata.combining(ch)).casefold()


def busca_em(c, colunas, texto):
    """(condição SQL, argumentos) que acha o texto em qualquer das colunas, sem ligar para acento e maiúsculas."""
    c.create_function('sem_acento', 1, sem_acento, deterministic=True)
    alvo = sem_acento(texto.strip())
    return '(' + ' OR '.join(f'instr(sem_acento({x}), ?)>0' for x in colunas) + ')', (alvo,) * len(colunas)


# ---------------------------------------------------------------- áreas
def totais_por_area(c, ini, fim):
    """Total por área. Frete, impostos e descontos da nota são divididos entre as áreas
    na proporção do valor de cada item. Devolve (totais, parte de ajustes de cada área)."""
    totais, ajustes = defaultdict(int), defaultdict(int)
    compras = defaultdict(list)
    valor_compra = {}
    for r in c.execute(
            '''SELECT p.id pid, p.total ptotal, i.total, COALESCE(ia.area, pr.area) area
               FROM purchases p LEFT JOIN items i ON i.purchase_id=p.id
               LEFT JOIN products pr ON pr.id=i.product_id LEFT JOIN item_area ia ON ia.item_id=i.id
               WHERE p.status='active' AND p.day BETWEEN ? AND ? ORDER BY p.id, i.id''', (ini, fim)):
        valor_compra[r['pid']] = r['ptotal']
        if r['area'] is not None:
            compras[r['pid']].append((r['area'], r['total']))
    for pid, ptotal in valor_compra.items():
        itens = compras.get(pid) or [(PENDENTE, 0)]
        soma = sum(v for _, v in itens)
        diferenca = ptotal - soma
        for area, v in itens:
            totais[area] += v
        if diferenca:
            if soma <= 0:
                partes = [(itens[0][0], diferenca)]
            else:
                partes = [(a, diferenca * v // soma) for a, v in itens]
                resto = diferenca - sum(x for _, x in partes)
                maior = max(range(len(itens)), key=lambda k: itens[k][1])
                partes[maior] = (partes[maior][0], partes[maior][1] + resto)
            for area, x in partes:
                totais[area] += x
                ajustes[area] += x
    for area, valor in pessoal.totais(c, ini, fim).items():
        totais[area] += valor
    return dict(totais), dict(ajustes)


def _lista_areas(totais):
    nomes = AREAS + list(CATEGORIAS.values()) + ([PENDENTE] if totais.get(PENDENTE) else [])
    return [{'label': a, 'total': totais.get(a, 0)} for a in nomes]


# ---------------------------------------------------------------- telas
def _linhas_compras(c, where, args, limite, deslocamento=0):
    return rows(c, f'''SELECT p.id, p.day, p.source, p.ref, p.total, p.status, s.name supplier,
        (SELECT COUNT(*) FROM items i WHERE i.purchase_id=p.id) itens,
        (SELECT GROUP_CONCAT(description, ', ') FROM
            (SELECT description FROM items i WHERE i.purchase_id=p.id ORDER BY i.total DESC LIMIT 3)) resumo
        FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE {where}
        ORDER BY p.day DESC, p.id DESC LIMIT ? OFFSET ?''', (*args, limite, deslocamento))


# ---------------------------------------------------------------- comparação justa
def _somar_meses(d, k):
    a, m = divmod(d.month - 1 + k, 12)
    ano, mes = d.year + a, m + 1
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def periodo_anterior(ini, fim, hoje=None, inicio_mes=1):
    """Período anterior com o MESMO número de dias já decorridos.
    Ex.: 'este mês' no dia 13 compara 1 a 13 deste mês com 1 a 13 do mês passado.
    Devolve (início anterior, fim anterior, até quando contar o período atual) ou None."""
    if ini == '0001-01-01' or fim == '9999-12-31':
        return None
    hoje = hoje or date.today()
    d0, d1 = date.fromisoformat(ini), date.fromisoformat(fim)
    ate = min(d1, max(d0, hoje))
    depois = d1 + timedelta(days=1)  # meses da empresa: do dia N até o dia N-1 do mês seguinte
    meses_inteiros = d0.day == inicio_mes and depois.day == inicio_mes
    if meses_inteiros:
        n = (depois.year - d0.year) * 12 + depois.month - d0.month
        p0 = _somar_meses(d0, -n)
        p1 = min(p0 + (ate - d0), _somar_meses(depois, -n) - timedelta(days=1))
    else:
        dias = (ate - d0).days + 1
        p0, p1 = d0 - timedelta(days=dias), d0 - timedelta(days=1)
    return p0.isoformat(), p1.isoformat(), ate.isoformat()


# ---------------------------------------------------------------- janela da média
MEDIA_MESES = ('1', '2', '3', '4', '6', '12', 'tudo', 'tela')


def hoje():
    """Data de hoje (os testes trocam esta função para fixar o dia)."""
    return date.today()


def media_meses(c):
    """Preferência 'media_meses' (padrão 3). Valor desconhecido no banco volta ao padrão."""
    valor = str(ler_preferencia(c, 'media_meses', '3')).strip().lower()
    return valor if valor in MEDIA_MESES else '3'


def janela_media(c, ini, fim):
    """Janela da média de preços: (primeiro dia, último dia, rótulo).
    Meses contam para trás a partir de hoje; 'tela' usa o período da tela; 'tudo' é todo o histórico."""
    escolha = media_meses(c)
    if escolha == 'tela':
        return ini, fim, 'Média · período da tela'
    if escolha == 'tudo':
        return '0001-01-01', '9999-12-31', 'Média · todo o histórico'
    n = int(escolha)
    h = hoje()
    rotulo = 'Média · último mês' if n == 1 else f'Média · {n} meses'
    return _somar_meses(h, -n).isoformat(), h.isoformat(), rotulo


# ---------------------------------------------------------------- preços
def precos_subindo(c, ini, fim, limite=0.10, janela=None):
    """Itens cuja última compra (no período ini..fim) ficou mais cara que a média das compras anteriores
    dentro da janela da média (preferência 'media_meses'; ou `janela`=(primeiro dia, último dia))."""
    j_ini, j_fim = janela or janela_media(c, ini, fim)[:2]
    compras = defaultdict(list)
    for r in c.execute('''SELECT pr.id, pr.name, i.unit, p.day, SUM(i.total) total, SUM(CAST(i.qty AS REAL)) qtd,
            s.name fornecedor FROM items i JOIN purchases p ON p.id=i.purchase_id JOIN products pr ON pr.id=i.product_id
            JOIN suppliers s ON s.id=p.supplier_id
            WHERE p.status='active' AND i.sem_custo=0 AND CAST(i.qty AS REAL)>0 AND i.total>0
            GROUP BY pr.id, i.unit, p.id ORDER BY p.day'''):
        compras[(r['id'], r['unit'])].append(r)
    alertas = []
    for (pid, un), lista in compras.items():
        ultima = lista[-1]
        if not (ini <= ultima['day'] <= fim) or len(lista) < 2:
            continue
        antes = [x for x in lista[:-1] if j_ini <= x['day'] <= j_fim and x['day'] < ultima['day']]
        if not antes:
            continue
        base = sum(x['total'] for x in antes) / sum(x['qtd'] for x in antes)
        agora = ultima['total'] / ultima['qtd']
        if base <= 0:
            continue
        v = agora / base - 1
        if v > limite:
            alertas.append({'id': pid, 'nome': ultima['name'], 'unidade': un, 'antes': round(base),
                            'agora': round(agora), 'variacao': round(v * 100, 1), 'dia': ultima['day'],
                            'fornecedor': ultima['fornecedor']})
    return sorted(alertas, key=lambda a: -a['variacao'])
