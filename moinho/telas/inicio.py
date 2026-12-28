"""Tela Início."""
from moinho.rotas import get
from moinho.cadastro.classificador import PENDENTE
from moinho.nucleo.banco import NOTA_MANUAL, POSSIVEL_DUPLICATA
from moinho.telas import boletos, copias
from moinho.telas.base import _linhas_compras, _lista_areas, media_meses, periodo, rows, totais_por_area
from moinho.telas.precos import altas
from moinho.telas.pessoal import CATEGORIAS, EXTRAS, FOLHA


def notas_pendentes(c):
    """Notas que ainda esperam conferência."""
    return rows(c, f'''SELECT hash, ref, kind, day, supplier, total FROM documents d
        WHERE reviewed=0 AND kind NOT IN ('completa', 'completa duplicada', 'evento', 'cancelamento')
        AND (kind=? OR NOT EXISTS(SELECT 1 FROM purchases p WHERE p.ref=d.ref))
        ORDER BY day DESC LIMIT 500''', (NOTA_MANUAL,))


def inicio(c, q):
    """Resumo do Início: totais, áreas, fornecedores, preços que subiram e pendências."""
    ini, fim = periodo(q)
    s = c.execute('''SELECT COUNT(*) n, COALESCE(SUM(total),0) total
                     FROM purchases WHERE status='active' AND day BETWEEN ? AND ?''', (ini, fim)).fetchone()
    pendentes = notas_pendentes(c)
    sem_area = c.execute('SELECT COUNT(*) FROM products pr WHERE area=? AND EXISTS'
                         '(SELECT 1 FROM items WHERE product_id=pr.id)', (PENDENTE,)).fetchone()[0]
    totais, _ = totais_por_area(c, ini, fim)
    areas = sorted([a for a in _lista_areas(totais) if a['total'] or a['label'] in CATEGORIAS.values()], key=lambda a: -a['total'])
    return {
        'compras': s['n'], 'total_compras': s['total'], 'total': sum(totais.values()),
        'folha': totais.get(FOLHA, 0), 'extras': totais.get(EXTRAS, 0), 'precos': altas(c, ini, fim)[:8],
        'precos_media': media_meses(c),
        'areas': areas,
        'copias': copias.avisos(c),
        'fornecedores': rows(c, '''SELECT s.name label, SUM(p.total) total FROM purchases p
            JOIN suppliers s ON s.id=p.supplier_id WHERE p.status='active' AND p.day BETWEEN ? AND ?
            GROUP BY s.id ORDER BY total DESC LIMIT 8''', (ini, fim)),
        'recentes': _linhas_compras(c, "p.day BETWEEN ? AND ?", (ini, fim), 6),
        'pendencias': {**boletos.pendencias(c), 'sem_area': sem_area, 'notas': len(pendentes),
                       'duplicadas': sum(1 for n in pendentes if n['kind'] == POSSIVEL_DUPLICATA),
                       'fila': c.execute("SELECT COUNT(*) FROM fila_sefaz WHERE situacao IN ('na_fila', 'resumo')"
                                         ).fetchone()[0]},
    }


# ---------------------------------------------------------------- rotas
get('/api/inicio')(inicio)
