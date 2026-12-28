"""Tela Vendas: vendas e pessoas das planilhas de caixa e dos fechamentos do Gourmet, comparadas com os gastos."""
import json

from moinho.nucleo.banco import inicio_mes, ler_preferencia
from moinho.rotas import get, post
from moinho.telas.base import periodo, rows, totais_por_area
from moinho.telas.pessoal import EXTRAS, FOLHA
from moinho.vendas import fechamentos, importar as imp
from moinho.vendas.caixa import NOMES_PESSOAS, NOMES_TURNO, PESSOAS

FORMAS = ('dinheiro', 'debito', 'credito', 'pix')
ORDEM_TURNOS = ('cafe', 'almoco', 'tarde', 'janta')


def _turnos(c, ini, fim):
    soma = {r['turno']: dict(r) for r in c.execute(
        f'''SELECT turno, {", ".join(f"SUM({f}) {f}" for f in FORMAS)}, COUNT(DISTINCT dia) dias
            FROM vendas WHERE dia BETWEEN ? AND ? GROUP BY turno''', (ini, fim))}
    lista = []
    for t in ORDEM_TURNOS:
        r = soma.get(t, {f: 0 for f in FORMAS} | {'dias': 0})
        lista.append({'turno': t, 'nome': NOMES_TURNO[t], **{f: r[f] for f in FORMAS},
                      'total': sum(r[f] for f in FORMAS), 'dias': r['dias']})
    return lista


def _pessoas(c, ini, fim):
    r = c.execute(f'''SELECT COUNT(*) dias, {", ".join(f"COALESCE(SUM({p}),0) {p}" for p in PESSOAS)}
                      FROM vendas_pessoas WHERE dia BETWEEN ? AND ?''', (ini, fim)).fetchone()
    return r['dias'], [{'tipo': p, 'nome': NOMES_PESSOAS[p], 'quantidade': r[p]} for p in PESSOAS]


def _por_dia(c, ini, fim):
    colunas = ', '.join(f"SUM(CASE WHEN turno='{t}' THEN dinheiro+debito+credito+pix ELSE 0 END) {t}" for t in ORDEM_TURNOS)
    por_dia = {r['dia']: dict(r) for r in c.execute(
        f'SELECT dia, {colunas} FROM vendas WHERE dia BETWEEN ? AND ? GROUP BY dia', (ini, fim))}
    pessoas = {r['dia']: dict(r) for r in c.execute(
        'SELECT * FROM vendas_pessoas WHERE dia BETWEEN ? AND ?', (ini, fim))}
    dias = []
    for d in sorted(set(por_dia) | set(pessoas), reverse=True):
        v = por_dia.get(d, {t: 0 for t in ORDEM_TURNOS})
        p = pessoas.get(d, {})
        dias.append({'dia': d, 'vendas': {t: v[t] for t in ORDEM_TURNOS}, 'total': sum(v[t] for t in ORDEM_TURNOS),
                     'pessoas': {k: p.get(k, 0) for k in PESSOAS}, 'total_pessoas': sum(p.get(k, 0) for k in PESSOAS)})
    return dias


def _eventos(c, ini, fim):
    """Eventos com dia dentro do período e, sem dia, os do mês da empresa que cabe inteiro no período."""
    return rows(c, '''SELECT e.periodo, e.dia, e.descricao, e.valor, e.tipo, e.arquivo, e.aba FROM vendas_eventos e
                      JOIN vendas_importacao i ON i.periodo=e.periodo
                      WHERE (e.dia IS NOT NULL AND e.dia BETWEEN ? AND ?)
                         OR (e.dia IS NULL AND i.inicio >= ? AND i.fim <= ?)
                      ORDER BY e.periodo DESC, COALESCE(e.dia, ''), e.id''', (ini, fim, ini, fim))


def pendente(c):
    """True se alguma planilha de caixa ou algum fechamento é novo ou mudou."""
    pasta = ler_preferencia(c, 'vendas_pasta', '')
    return bool(pasta and imp.pendente(c, pasta)) or fechamentos.pendente(c)


def _importacoes(c, pasta):
    lista = rows(c, 'SELECT * FROM vendas_importacao ORDER BY periodo DESC')
    for x in lista:
        x['avisos'] = json.loads(x['avisos'] or '[]')
    try:
        ignorados = json.loads(ler_preferencia(c, 'vendas_ignorados', '[]'))
    except ValueError:
        ignorados = []
    return {'pasta': pasta, 'meses': lista, 'ignorados': ignorados, 'pendente': pendente(c)}


def vendas(c, q):
    """Resumo do período: vendas por turno e forma, pessoas por tipo, por dia e comparação com os gastos."""
    ini, fim = periodo(q)
    turnos = _turnos(c, ini, fim)
    eventos = _eventos(c, ini, fim)
    total_eventos = sum(e['valor'] for e in eventos if e['tipo'] == 'evento')
    total_turnos = sum(t['total'] for t in turnos)
    total = total_turnos + total_eventos
    dias_pessoas, pessoas = _pessoas(c, ini, fim)
    total_pessoas = sum(p['quantidade'] for p in pessoas)
    refeicoes = sum(t['total'] for t in turnos if t['turno'] in ('almoco', 'janta'))
    totais, _ = totais_por_area(c, ini, fim)
    pessoal = totais.get(FOLHA, 0) + totais.get(EXTRAS, 0)
    gastos_total = sum(totais.values())
    compras = gastos_total - pessoal
    dias = _por_dia(c, ini, fim)
    primeira = c.execute("SELECT MIN(day) FROM purchases WHERE status='active'").fetchone()[0]
    incompleto = not primeira or primeira > ini     # o programa ainda não tinha compras no começo do período
    return {
        'total': total, 'total_turnos': total_turnos, 'turnos': turnos, 'eventos': eventos,
        'total_eventos': total_eventos, 'a_receber': sum(e['valor'] for e in eventos if e['tipo'] == 'haver'),
        'formas': {f: sum(t[f] for t in turnos) for f in FORMAS},
        'pessoas': pessoas, 'total_pessoas': total_pessoas, 'dias_pessoas': dias_pessoas,
        'venda_por_pessoa': round(refeicoes / total_pessoas) if total_pessoas else None,
        'dias_venda': sum(1 for d in dias if d['total']), 'dias': dias,
        'gastos': {'compras': compras, 'pessoal': pessoal, 'total': gastos_total,
                   'compras_pct': round(compras / total * 100, 1) if total and not incompleto else None,
                   'pessoal_pct': round(pessoal / total * 100, 1) if total and not incompleto else None,
                   'resultado': total - gastos_total, 'primeira_compra': primeira, 'incompleto': incompleto},
        'fila': c.execute("SELECT COUNT(*) FROM fila_sefaz WHERE situacao IN ('na_fila', 'resumo')").fetchone()[0],
        'fechamentos': fechamentos.resumo(c, ini, fim) | {'pasta': ler_preferencia(c, 'fechamentos_pasta', '')},
        'importacao': _importacoes(c, ler_preferencia(c, 'vendas_pasta', '')),
    }


def importar(c, o):  # pylint: disable=unused-argument
    """Lê de novo as planilhas da pasta escolhida (substitui os meses encontrados) e os fechamentos novos."""
    pasta = ler_preferencia(c, 'vendas_pasta', '')
    if pasta or not ler_preferencia(c, 'fechamentos_pasta', ''):
        r = imp.importar(c, pasta, inicio_mes(c))
    else:
        r = {'meses': 0, 'dias': 0, 'ignorados': [], 'importado': ''}
    return r | {'fechamentos': fechamentos.importar(c)}


def turno_do_fechamento(c, o):
    """Muda o turno de um fechamento do Gourmet ou deixa de usá-lo nas vendas."""
    fechamentos.definir_turno(c, o.get('id'), o.get('turno'))
    return {'ok': True}


# ---------------------------------------------------------------- rotas
get('/api/vendas')(vendas)
post('/api/vendas/importar')(importar)
post('/api/vendas/turno')(turno_do_fechamento)
