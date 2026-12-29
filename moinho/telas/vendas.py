"""Tela Vendas: vendas e pessoas das planilhas de caixa, dia a dia, comparadas com o comum de cada dia da semana.
As planilhas lidas e os fechamentos do Gourmet (só para conferir) aparecem em Configurações."""
import json
from datetime import date, timedelta

from moinho.nucleo.banco import inicio_mes, ler_preferencia
from moinho.rotas import get, post
from moinho.telas.base import periodo, rows, totais_por_area
from moinho.telas.pessoal import EXTRAS, FOLHA
from moinho.vendas import datas, fechamentos, importar as imp
from moinho.vendas.caixa import NOMES_PESSOAS, NOMES_TURNO, PESSOAS
from moinho.vendas.comum_do_dia import Historico, quantil

FORMAS = ('dinheiro', 'debito', 'credito', 'pix')
ORDEM_TURNOS = ('cafe', 'almoco', 'tarde', 'janta')
DIAS_FECHAMENTOS = 90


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


def _por_dia(c, ini, fim, historico):
    por_dia = {}
    for r in c.execute('SELECT * FROM vendas WHERE dia BETWEEN ? AND ?', (ini, fim)):
        por_dia.setdefault(r['dia'], {})[r['turno']] = {f: r[f] for f in FORMAS}
    pessoas = {r['dia']: dict(r) for r in c.execute(
        'SELECT * FROM vendas_pessoas WHERE dia BETWEEN ? AND ?', (ini, fim))}
    dias = []
    for d in sorted(set(por_dia) | set(pessoas), reverse=True):
        formas = {t: por_dia.get(d, {}).get(t) or {f: 0 for f in FORMAS} for t in ORDEM_TURNOS}
        v = {t: sum(formas[t].values()) for t in ORDEM_TURNOS}
        p = pessoas.get(d, {})
        dias.append({'dia': d, 'vendas': v, 'total': sum(v.values()), 'formas': formas,
                     'normal': historico.normal(d), 'especial': datas.nome(d),
                     'pessoas': {k: p.get(k, 0) for k in PESSOAS}, 'total_pessoas': sum(p.get(k, 0) for k in PESSOAS)})
    return dias


def _comum(c, ini, fim, historico):
    """Para um período sem venda lida: o que se espera de cada dia, pelo comum (não é venda e não entra nos totais).
    O total é o valor do meio dos dias parecidos; turnos e formas seguem a proporção desses mesmos dias."""
    primeiro, ultimo = date.fromisoformat(ini), date.fromisoformat(fim)
    if not historico.vendas or fim < min(historico.vendas) or (ultimo - primeiro).days > 400:
        return []      # antes da primeira venda lida não há o que esperar
    linhas = {}
    for r in c.execute('SELECT * FROM vendas'):
        linhas.setdefault(r['dia'], []).append(r)
    dias = []
    for n in range((ultimo - primeiro).days + 1):
        d = (primeiro + timedelta(n)).isoformat()
        base = historico.parecidos_do_esperado(d)
        total = round(quantil([historico.vendas[x] for x in base], .5) or 0)
        parte = total / sum(historico.vendas[x] for x in base) if base else 0
        formas = {t: {f: 0 for f in FORMAS} for t in ORDEM_TURNOS}
        for x in base:
            for r in linhas[x]:
                for f in FORMAS:
                    formas[r['turno']][f] += r[f]
        formas = {t: {f: round(v * parte) for f, v in formas[t].items()} for t in ORDEM_TURNOS}
        anotados = [historico.pessoas[x] for x in base if historico.total_pessoas(x)]
        pessoas = {k: int((quantil([p[k] for p in anotados], .5) or 0) + .5) for k in PESSOAS}
        nome = datas.nome(d)
        antes = historico.ultima_vez(nome, int(d[:4])) if nome else None
        dias.append({'dia': d, 'total': total, 'vendas': {t: sum(formas[t].values()) for t in ORDEM_TURNOS},
                     'formas': formas, 'pessoas': pessoas, 'total_pessoas': sum(pessoas.values()), 'especial': nome,
                     'ultima': {'dia': antes, 'total': historico.vendas[antes]} if antes else None})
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


def gastos_do_periodo(c, ini, fim, total):
    """Compras e pessoal lançados no período, em reais e em % das vendas (também usado na tela Lucro)."""
    totais, _ = totais_por_area(c, ini, fim)
    pessoal = totais.get(FOLHA, 0) + totais.get(EXTRAS, 0)
    gastos_total = sum(totais.values())
    compras = gastos_total - pessoal
    primeira = c.execute("SELECT MIN(day) FROM purchases WHERE status='active'").fetchone()[0]
    incompleto = not primeira or primeira > ini     # o programa ainda não tinha compras no começo do período
    return {'compras': compras, 'pessoal': pessoal, 'total': gastos_total,
            'compras_pct': round(compras / total * 100, 1) if total and not incompleto else None,
            'pessoal_pct': round(pessoal / total * 100, 1) if total and not incompleto else None,
            'resultado': total - gastos_total, 'primeira_compra': primeira, 'incompleto': incompleto}


def vendas(c, q):
    """Resumo do período: vendas por turno e forma, pessoas por tipo, cada dia com o seu comum e as próximas datas."""
    ini, fim = periodo(q)
    turnos = _turnos(c, ini, fim)
    eventos = _eventos(c, ini, fim)
    total_eventos = sum(e['valor'] for e in eventos if e['tipo'] == 'evento')
    total_turnos = sum(t['total'] for t in turnos)
    total = total_turnos + total_eventos
    dias_pessoas, pessoas = _pessoas(c, ini, fim)
    total_pessoas = sum(p['quantidade'] for p in pessoas)
    refeicoes = sum(t['total'] for t in turnos if t['turno'] in ('almoco', 'janta'))
    historico = Historico(c)
    dias = _por_dia(c, ini, fim, historico)
    return {
        'total': total, 'total_turnos': total_turnos, 'turnos': turnos, 'eventos': eventos,
        'total_eventos': total_eventos, 'a_receber': sum(e['valor'] for e in eventos if e['tipo'] == 'haver'),
        'formas': {f: sum(t[f] for t in turnos) for f in FORMAS},
        'pessoas': pessoas, 'total_pessoas': total_pessoas, 'dias_pessoas': dias_pessoas,
        'venda_por_pessoa': round(refeicoes / total_pessoas) if total_pessoas else None,
        'dias_venda': sum(1 for d in dias if d['total']), 'dias': dias,
        'gastos': gastos_do_periodo(c, ini, fim, total),
        'comum': [] if total_turnos or total_pessoas else _comum(c, ini, fim, historico),
        'ultima_venda': max(historico.vendas, default=None),
        'semana': historico.semana_tipica(fim or date.today().isoformat()),
        'proximas': historico.proximas(date.today().isoformat()),
        'importacao': _importacoes(c, ler_preferencia(c, 'vendas_pasta', '')),
    }


def leituras(c, q):  # pylint: disable=unused-argument
    """Para Configurações: as planilhas lidas e os fechamentos do Gourmet dos últimos 90 dias."""
    desde = (date.today() - timedelta(DIAS_FECHAMENTOS)).isoformat()
    return {'importacao': _importacoes(c, ler_preferencia(c, 'vendas_pasta', '')), 'dias_fechamentos': DIAS_FECHAMENTOS,
            'fechamentos': fechamentos.resumo(c, desde, '9999-12-31') | {'pasta': fechamentos.pasta_fechamentos(c)}}


def importar(c, o):  # pylint: disable=unused-argument
    """Lê de novo as planilhas da pasta escolhida (substitui os meses encontrados) e os fechamentos novos."""
    pasta = ler_preferencia(c, 'vendas_pasta', '')
    if pasta or not fechamentos.pasta_fechamentos(c):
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
get('/api/vendas/leituras')(leituras)
post('/api/vendas/importar')(importar)
post('/api/vendas/turno')(turno_do_fechamento)
