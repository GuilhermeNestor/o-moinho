"""Consultas usadas pelas telas."""
import calendar
import csv
import io
import pessoal
from collections import defaultdict
from datetime import date, timedelta

from banco import NOTA_MANUAL, POSSIVEL_DUPLICATA, SEM_COBRANCA
from classificador import AREAS, ORIGENS, PENDENTE, subgrupos_de
from fiscal import dia, ler_nota

POR_PAGINA = 50


def periodo(q):
    ini = dia(q['inicio']) if q.get('inicio') else '0001-01-01'
    fim = dia(q['fim']) if q.get('fim') else '9999-12-31'
    return ini, fim


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]


def _filtro_busca(texto):
    if not texto:
        return '', ()
    pat = f'%{texto.strip()}%'
    return (''' AND (s.name LIKE ? OR COALESCE(p.ref,'') LIKE ? OR COALESCE(p.notes,'') LIKE ?
                OR EXISTS(SELECT 1 FROM items i JOIN products pr ON pr.id=i.product_id
                          WHERE i.purchase_id=p.id AND (i.description LIKE ? OR pr.name LIKE ?)))''',
            (pat,) * 5)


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
    nomes = AREAS + list(pessoal.CATEGORIAS.values()) + ([PENDENTE] if totais.get(PENDENTE) else [])
    return [{'label': a, 'total': totais.get(a, 0)} for a in nomes]


# ---------------------------------------------------------------- telas
def _linhas_compras(c, where, args, limite, deslocamento=0):
    return rows(c, f'''SELECT p.id, p.day, p.source, p.ref, p.total, p.status, s.name supplier,
        (SELECT COUNT(*) FROM items i WHERE i.purchase_id=p.id) itens,
        (SELECT GROUP_CONCAT(description, ', ') FROM
            (SELECT description FROM items i WHERE i.purchase_id=p.id ORDER BY i.total DESC LIMIT 3)) resumo
        FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE {where}
        ORDER BY p.day DESC, p.id DESC LIMIT ? OFFSET ?''', (*args, limite, deslocamento))


PENDENTE_SQL = f"""(d.reviewed=0 AND d.kind NOT IN ('completa', 'completa duplicada', 'evento', 'cancelamento')
    AND (d.kind='{NOTA_MANUAL}' OR NOT EXISTS(SELECT 1 FROM purchases px WHERE px.ref=d.ref)))"""

TIPOS_NOTA = {
    'completas': "(d.kind LIKE 'completa%' OR d.kind=?)",
    'resumos': "d.kind='resumo'",
    'eventos': "d.kind IN ('evento', 'cancelamento')",
    'conferir': PENDENTE_SQL,
}


def rotulo_nota(kind):
    return {'completa': 'Nota completa', 'completa duplicada': 'Nota completa (cópia repetida)',
            NOTA_MANUAL: 'Nota completa de despesa lançada à mão', 'resumo': 'Resumo (sem itens)',
            POSSIVEL_DUPLICATA: 'Pode ser compra já lançada à mão',
            'cancelamento': 'Cancelamento', 'evento': 'Evento da nota', SEM_COBRANCA: 'Bonificação / remessa',
            'sem protocolo de autorização': 'Sem autorização da SEFAZ', 'outro': 'Outro arquivo'
            }.get(kind, 'Para conferir' if str(kind).startswith('revisar') else kind)


def notas(c, q):
    """Todas as notas e documentos fiscais guardados."""
    ini, fim = periodo(q)
    where = "COALESCE(NULLIF(d.day,''), substr(d.recebido,1,10), '0001-01-01') BETWEEN ? AND ?"
    args = [ini, fim]
    tipo = q.get('tipo') or 'todas'
    if tipo in TIPOS_NOTA:
        where += ' AND ' + TIPOS_NOTA[tipo]
        if tipo == 'completas':
            args.append(NOTA_MANUAL)
    if q.get('q'):
        where += ' AND (d.supplier LIKE ? OR d.ref LIKE ?)'
        args += [f'%{q["q"].strip()}%'] * 2
    lista = []
    if tipo not in ('manuais', 'cupons'):
        lista = rows(c, f'''SELECT d.hash, d.ref, d.kind, d.day, d.supplier, d.total, d.recebido,
            p.id compra, p.status, {PENDENTE_SQL} pendente
            FROM documents d LEFT JOIN purchases p ON p.ref=d.ref AND d.ref<>''
            WHERE {where} ORDER BY d.day DESC, d.rowid DESC LIMIT 1000''', args)
        for x in lista:
            x['rotulo'] = rotulo_nota(x['kind'])
    if tipo in ('todas', 'manuais', 'cupons'):
        # Só para consulta: lançamentos à mão e cupons de mercado lidos pelo QR code (NFC-e, modelo 65).
        # Ficam guardados como compras; nada disso é enviado ou registrado na SEFAZ.
        cupom = "COALESCE(substr(p.ref, 21, 2), '')='65'"
        w = "p.source='Manual' AND p.day BETWEEN ? AND ? AND NOT EXISTS(SELECT 1 FROM documents d WHERE d.ref=p.ref AND p.ref<>'')"
        a = [ini, fim]
        if tipo == 'cupons':
            w += f' AND {cupom}'
        elif tipo == 'manuais':
            w += f' AND NOT {cupom}'
        if q.get('q'):
            w += ' AND (s.name LIKE ? OR p.ref LIKE ?)'
            a += [f'%{q["q"].strip()}%'] * 2
        for x in rows(c, f'''SELECT NULL hash, p.ref, CASE WHEN {cupom} THEN 'cupom' ELSE 'manual' END kind, p.day,
                s.name supplier, p.total, NULL recebido, p.id compra, p.status, 0 pendente
                FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE {w}
                ORDER BY p.day DESC, p.id DESC LIMIT 1000''', a):
            x['rotulo'] = 'Cupom de mercado (QR code)' if x['kind'] == 'cupom' else 'Lançamento à mão'
            lista.append(x)
        lista.sort(key=lambda x: x['day'] or '', reverse=True)
    return lista[:1000]


def nota(c, q):
    d = c.execute(f'''SELECT d.*, {PENDENTE_SQL} pendente FROM documents d WHERE hash=?''', (q['hash'],)).fetchone()
    if not d:
        raise ValueError('Nota não encontrada')
    r = {k: d[k] for k in ('hash', 'ref', 'kind', 'day', 'supplier', 'total', 'recebido', 'pendente', 'compra_id')}
    r['parecida'] = None
    if d['kind'] == POSSIVEL_DUPLICATA and d['compra_id']:
        x = c.execute('''SELECT p.id, p.day, p.total, s.name fornecedor FROM purchases p JOIN suppliers s
                         ON s.id=p.supplier_id WHERE p.id=?''', (d['compra_id'],)).fetchone()
        r['parecida'] = dict(x) if x else None
    r['rotulo'] = rotulo_nota(d['kind'])
    try:
        r['dados'] = ler_nota(d['xml'])
    except Exception as e:
        r['dados'] = {'tipo': 'erro', 'erro': str(e)}
    p = c.execute('SELECT id, status FROM purchases WHERE ref=?', (d['ref'],)).fetchone() if d['ref'] else None
    r['compra'] = dict(p) if p else None
    r['historico'] = rows(c, '''SELECT hash, kind, day, recebido FROM documents WHERE ref=? AND ref<>'' AND hash<>?
                               ORDER BY rowid''', (d['ref'] or '-', d['hash']))
    for h in r['historico']:
        h['rotulo'] = rotulo_nota(h['kind'])
    return r


def comprovantes(c, q):
    ini, fim = periodo(q)
    return rows(c, '''SELECT a.id, a.nome, a.tipo, a.tamanho, a.criado, p.id compra, p.day, s.name fornecedor, p.total
        FROM anexos a JOIN purchases p ON p.id=a.purchase_id JOIN suppliers s ON s.id=p.supplier_id
        WHERE p.day BETWEEN ? AND ? ORDER BY p.day DESC, a.id DESC LIMIT 1000''', (ini, fim))


def notas_pendentes(c):
    return rows(c, f'''SELECT hash, ref, kind, day, supplier, total FROM documents d
        WHERE reviewed=0 AND kind NOT IN ('completa', 'completa duplicada', 'evento', 'cancelamento')
        AND (kind=? OR NOT EXISTS(SELECT 1 FROM purchases p WHERE p.ref=d.ref))
        ORDER BY day DESC LIMIT 500''', (NOTA_MANUAL,))


def inicio(c, q):
    ini, fim = periodo(q)
    s = c.execute('''SELECT COUNT(*) n, COALESCE(SUM(total),0) total
                     FROM purchases WHERE status='active' AND day BETWEEN ? AND ?''', (ini, fim)).fetchone()
    pendentes = notas_pendentes(c)
    sem_area = c.execute('SELECT COUNT(*) FROM products pr WHERE area=? AND EXISTS'
                         '(SELECT 1 FROM items WHERE product_id=pr.id)', (PENDENTE,)).fetchone()[0]
    totais, _ = totais_por_area(c, ini, fim)
    areas = sorted([a for a in _lista_areas(totais) if a['total'] or a['label'] in pessoal.CATEGORIAS.values()], key=lambda a: -a['total'])
    return {
        'compras': s['n'], 'total_compras': s['total'], 'total': sum(totais.values()),
        'folha': totais.get(pessoal.FOLHA, 0), 'extras': totais.get(pessoal.EXTRAS, 0), 'precos': precos_subindo(c, ini, fim)[:8],
        'areas': areas,
        'fornecedores': rows(c, '''SELECT s.name label, SUM(p.total) total FROM purchases p
            JOIN suppliers s ON s.id=p.supplier_id WHERE p.status='active' AND p.day BETWEEN ? AND ?
            GROUP BY s.id ORDER BY total DESC LIMIT 8''', (ini, fim)),
        'recentes': _linhas_compras(c, "p.day BETWEEN ? AND ?", (ini, fim), 6),
        'pendencias': {'sem_area': sem_area, 'notas': len(pendentes),
                       'duplicadas': sum(1 for n in pendentes if n['kind'] == POSSIVEL_DUPLICATA)},
    }


def compras(c, q):
    ini, fim = periodo(q)
    where, args = 'p.day BETWEEN ? AND ?', [ini, fim]
    situacao = q.get('situacao') or 'todas'
    where += {'fora': " AND p.status<>'active'"}.get(situacao, '')
    extra, extra_args = _filtro_busca(q.get('q'))
    where += extra
    args += extra_args
    pagina = max(0, int(q.get('pagina') or 0))
    resumo = c.execute(f'''SELECT COUNT(*) n, COALESCE(SUM(CASE WHEN p.status='active' THEN p.total END),0) total
        FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE {where}''', args).fetchone()
    return {'compras': _linhas_compras(c, where, args, POR_PAGINA, pagina * POR_PAGINA),
            'quantidade': resumo['n'], 'total': resumo['total'], 'por_pagina': POR_PAGINA}


def compra(c, q):
    cid = int(q['id'])
    p = c.execute('''SELECT p.id, p.day, p.source, p.ref, p.total, p.status, p.notes,
                     s.name supplier, s.doc FROM purchases p JOIN suppliers s ON s.id=p.supplier_id
                     WHERE p.id=?''', (cid,)).fetchone()
    if not p:
        raise ValueError('Compra não encontrada')
    r = dict(p)
    r['itens'] = rows(c, '''SELECT i.id, i.description, i.qty, i.unit, i.price, i.total, i.sem_custo,
        pr.id product_id, pr.name produto, pr.area area_padrao, pr.sub, COALESCE(ia.area, pr.area) area
        FROM items i JOIN products pr ON pr.id=i.product_id LEFT JOIN item_area ia ON ia.item_id=i.id
        WHERE i.purchase_id=? ORDER BY i.id''', (cid,))
    r['ajuste'] = r['total'] - sum(i['total'] for i in r['itens'])
    r['anexos'] = rows(c, 'SELECT id, nome, tipo, tamanho, criado FROM anexos WHERE purchase_id=? ORDER BY id', (cid,))
    r['ajustes'] = rows(c, '''SELECT a.id, a.qtd, a.valor, a.motivo, a.dia, i.description item, i.unit FROM ajustes a
                              LEFT JOIN items i ON i.id=a.item_id WHERE a.purchase_id=? ORDER BY a.id''', (cid,))
    r['notas'] = rows(c, 'SELECT hash, kind, day FROM documents WHERE ref=? AND ref<>\'\' ORDER BY rowid', (r['ref'] or '-',))
    return r


def consumo(c, q):
    ini, fim = periodo(q)
    totais, ajustes = totais_por_area(c, ini, fim)
    anteriores, comparacao = {}, None
    comp = periodo_anterior(ini, fim, inicio_mes=pessoal.inicio_mes(c))
    if comp:
        anteriores, _ = totais_por_area(c, comp[0], comp[1])
        comparacao = {'inicio': comp[0], 'fim': comp[1], 'ate': comp[2]}
        atual, _ = totais_por_area(c, ini, comp[2])  # mesmo número de dias dos dois lados
    areas = _lista_areas(totais)
    for a in areas:
        a['anterior'] = anteriores.get(a['label'], 0) if comp else None
        a['atual_comparavel'] = atual.get(a['label'], 0) if comp else None
    area = q.get('area')
    if area not in [a['label'] for a in areas]:
        area = max(areas, key=lambda a: a['total'])['label']
    for tipo, rotulo in pessoal.CATEGORIAS.items():
        if area == rotulo:
            return {'areas': areas, 'area': area, 'itens': [], 'ajuste': 0,
                    'tipo_pessoal': tipo, 'pessoal': pessoal.linhas(c, tipo, ini, fim),
                    'total_periodo': sum(totais.values()), 'comparacao': comparacao}
    itens = rows(c, '''SELECT pr.id, pr.name, i.unit, CASE WHEN ia.area IS NULL THEN pr.sub ELSE '' END sub,
        SUM(CAST(i.qty AS REAL)) qtd, SUM(i.total) total,
        SUM(CASE WHEN i.sem_custo=0 THEN CAST(i.qty AS REAL) ELSE 0 END) qtd_paga,
        COUNT(DISTINCT p.id) compras, MAX(p.day) ultima
        FROM items i JOIN purchases p ON p.id=i.purchase_id JOIN products pr ON pr.id=i.product_id
        LEFT JOIN item_area ia ON ia.item_id=i.id
        WHERE p.status='active' AND p.day BETWEEN ? AND ? AND COALESCE(ia.area, pr.area)=?
        GROUP BY pr.id, i.unit, sub ORDER BY total DESC, pr.name''', (ini, fim, area))
    por_sub = {}
    for i in itens:
        por_sub[i['sub']] = por_sub.get(i['sub'], 0) + i['total']
    subs = [{'sub': s, 'total': t} for s, t in sorted(por_sub.items(), key=lambda x: -x[1])] if subgrupos_de(area) else []
    return {'areas': areas, 'area': area, 'itens': itens, 'subgrupos': subs, 'ajuste': ajustes.get(area, 0),
            'total_periodo': sum(totais.values()), 'comparacao': comparacao}


def itens(c, q):
    ini, fim = periodo(q)
    where, args = '1=1', []
    area = PENDENTE if q.get('pendentes') else q.get('area')
    if area:
        if area not in AREAS + [PENDENTE]:
            raise ValueError('Área inválida')
        where += ' AND pr.area=?'
        args.append(area)
    if q.get('sub'):
        where += ' AND pr.sub=?'
        args.append('' if q['sub'] == '-' else q['sub'])   # '-' = itens sem subgrupo
    if q.get('q'):
        where += ' AND pr.name LIKE ?'
        args.append(f'%{q["q"].strip()}%')
    lista = rows(c, f'''SELECT pr.id, pr.name, pr.unit, pr.area, pr.origem, pr.sub, pr.sub_origem,
        COALESCE(SUM(CASE WHEN p.id IS NOT NULL THEN CAST(i.qty AS REAL) END), 0) qtd,
        COALESCE(SUM(CASE WHEN p.id IS NOT NULL THEN i.total END), 0) total,
        (SELECT COUNT(*) FROM items x WHERE x.product_id=pr.id) usos
        FROM products pr
        LEFT JOIN items i ON i.product_id=pr.id
        LEFT JOIN purchases p ON p.id=i.purchase_id AND p.status='active' AND p.day BETWEEN ? AND ?
        WHERE {where} GROUP BY pr.id ORDER BY total DESC, pr.name, pr.id''', (ini, fim, *args))
    variacao = {p['id']: p for p in precos_subindo(c, '0001-01-01', '9999-12-31', limite=-1.0)}
    for x in lista:
        x['origem_texto'] = ORIGENS.get(x['origem'], x['origem'])
        v = variacao.get(x['id'])
        x['variacao'] = v['variacao'] if v else None
    return lista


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


# ---------------------------------------------------------------- preços
def precos_subindo(c, ini, fim, limite=0.10):
    """Itens cuja última compra (no período) ficou mais cara que a média dos 90 dias anteriores."""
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
        corte = (date.fromisoformat(ultima['day']) - timedelta(days=90)).isoformat()
        antes = [x for x in lista[:-1] if corte <= x['day'] < ultima['day']] or [lista[-2]]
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


def historico(c, q):
    return rows(c, '''SELECT p.id compra, p.day, s.name fornecedor, i.qty, i.unit, i.price, i.total, i.description
        FROM items i JOIN purchases p ON p.id=i.purchase_id JOIN suppliers s ON s.id=p.supplier_id
        WHERE i.product_id=? AND p.status='active' AND i.sem_custo=0 ORDER BY p.day DESC LIMIT 500''',
                (int(q['id']),))


def nomes(c, q):
    return {'itens': rows(c, '''SELECT pr.name nome, pr.area, pr.unit FROM products pr
                                ORDER BY (SELECT COUNT(*) FROM items WHERE product_id=pr.id) DESC, pr.name
                                LIMIT 3000'''),
            'fornecedores': [r[0] for r in c.execute(
                "SELECT DISTINCT name FROM suppliers WHERE name<>'Não informado' ORDER BY name")]}


def _reais(centavos):
    return f'{centavos / 100:.2f}'.replace('.', ',')


def _seguro(v):
    v = '' if v is None else str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@') else v


def planilha(c, q):
    """CSV para Excel (ponto e vírgula, vírgula decimal). Um item por linha."""
    ini, fim = periodo(q)
    situacao = {'active': 'Conta nos gastos', 'excluded': 'Excluída', 'canceled': 'Cancelada'}
    saida = io.StringIO()
    w = csv.writer(saida, delimiter=';')
    w.writerow(['Data', 'Fornecedor', 'Origem', 'Chave NF-e', 'Situação', 'Descrição', 'Item', 'Área',
                'Quantidade', 'Unidade', 'Preço unitário (R$)', 'Valor do item (R$)', 'Observação'])
    for r in c.execute('''SELECT p.day, s.name, p.source, p.ref, p.status, i.description, pr.name produto,
            COALESCE(ia.area, pr.area) area, i.qty, i.unit, i.price, i.total, i.sem_custo
            FROM items i JOIN purchases p ON p.id=i.purchase_id JOIN suppliers s ON s.id=p.supplier_id
            JOIN products pr ON pr.id=i.product_id LEFT JOIN item_area ia ON ia.item_id=i.id
            WHERE p.day BETWEEN ? AND ? ORDER BY p.day, p.id, i.id''', (ini, fim)):
        w.writerow([date.fromisoformat(r['day']).strftime('%d/%m/%Y'), _seguro(r['name']), r['source'],
                    r['ref'] or '', situacao.get(r['status'], r['status']), _seguro(r['description']),
                    _seguro(r['produto']), r['area'], str(r['qty']).replace('.', ','), r['unit'],
                    str(r['price']).replace('.', ','), _reais(r['total']),
                    'Bonificação/sem custo' if r['sem_custo'] else ''])
    return saida.getvalue().encode('utf-8-sig')
