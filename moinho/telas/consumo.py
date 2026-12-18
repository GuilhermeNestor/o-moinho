"""Tela Gastos por área."""
from moinho.rotas import get
from moinho.cadastro.classificador import subgrupos_de
from moinho.nucleo.banco import inicio_mes
from moinho.telas.base import _lista_areas, periodo, periodo_anterior, rows, totais_por_area
from moinho.telas.pessoal import CATEGORIAS, linhas


def consumo(c, q):
    ini, fim = periodo(q)
    totais, ajustes = totais_por_area(c, ini, fim)
    anteriores, comparacao = {}, None
    comp = periodo_anterior(ini, fim, inicio_mes=inicio_mes(c))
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
    for tipo, rotulo in CATEGORIAS.items():
        if area == rotulo:
            return {'areas': areas, 'area': area, 'itens': [], 'ajuste': 0,
                    'tipo_pessoal': tipo, 'pessoal': linhas(c, tipo, ini, fim),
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


# ---------------------------------------------------------------- rotas
get('/api/consumo')(consumo)
