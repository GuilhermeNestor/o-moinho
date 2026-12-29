"""Lista "Para conferir" da tela Lançar despesa: o que ainda depende da pessoa, num lugar só."""
from moinho.cadastro.classificador import PENDENTE
from moinho.boletos.notas import numero_nota
from moinho.rotas import get
from moinho.telas.base import rows
from moinho.telas.boletos import notas_sem_boleto
from moinho.telas.inicio import notas_pendentes

PARADAS = "SELECT chave FROM fila_sefaz WHERE situacao IN ('erro','resumo')"


def conferir(c, q):  # pylint: disable=unused-argument
    """compras: sem boleto ou com item sem área (uma linha por compra); notas: recebidas que esperam decisão;
    resumos e lancadas: o que já se sabe das chaves paradas na fila (dados do resumo e a compra já lançada)."""
    compras = {n['id']: {**n, 'sem_boleto': True, 'sem_area': 0} for n in notas_sem_boleto(c)}
    for r in rows(c, '''SELECT p.id, p.ref, p.day, p.total, s.name fornecedor, COUNT(*) sem_area
                        FROM items i JOIN purchases p ON p.id=i.purchase_id JOIN suppliers s ON s.id=p.supplier_id
                        JOIN products pr ON pr.id=i.product_id LEFT JOIN item_area ia ON ia.item_id=i.id
                        WHERE p.status='active' AND COALESCE(ia.area, pr.area)=? GROUP BY p.id''', (PENDENTE,)):
        ref = r.pop('ref')
        r['nf'] = numero_nota(ref) if ref else ''
        compras.setdefault(r['id'], {**r, 'sem_boleto': False})['sem_area'] = r['sem_area']
    paradas = {r[0] for r in c.execute(PARADAS)}
    return {
        'compras': sorted(compras.values(), key=lambda x: (x['day'], x['id']), reverse=True),
        # o resumo de uma chave que está na fila aparece uma vez só, na linha da fila
        'notas': [n for n in notas_pendentes(c) if not (n['kind'] == 'resumo' and n['ref'] in paradas)],
        'resumos': {r['ref']: r for r in rows(c, f'''SELECT ref, day dia, supplier fornecedor, total FROM documents
                                                    WHERE kind='resumo' AND ref IN ({PARADAS})''')},
        'lancadas': {r[0]: r[1] for r in c.execute(f'SELECT ref, id FROM purchases WHERE ref IN ({PARADAS})')},
    }


# ---------------------------------------------------------------- rotas
get('/api/conferir')(conferir)
