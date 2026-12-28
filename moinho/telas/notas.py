"""Tela Notas."""
from moinho.rotas import arquivo, get
from moinho.fiscal.importar import importar_como_nova, substituir_manual
from moinho.fiscal.nfe import ler_nota
from moinho.nucleo.banco import NOTA_MANUAL, POSSIVEL_DUPLICATA, SEM_COBRANCA
from moinho.rotas import post
from moinho.telas.base import busca_em, periodo, rows


PENDENTE_SQL = f"""(d.reviewed=0 AND d.kind NOT IN ('completa', 'completa duplicada', 'evento', 'cancelamento')
    AND (d.kind='{NOTA_MANUAL}' OR NOT EXISTS(SELECT 1 FROM purchases px WHERE px.ref=d.ref)))"""


TIPOS_NOTA = {
    'completas': "(d.kind LIKE 'completa%' OR d.kind=?)",
    'resumos': "d.kind='resumo'",
    'eventos': "d.kind IN ('evento', 'cancelamento')",
    'conferir': PENDENTE_SQL,
}


def rotulo_nota(kind):
    """Texto amigável do tipo de documento."""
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
        cond, extras = busca_em(c, ['d.supplier', 'd.ref'], q['q'])
        where += ' AND ' + cond
        args += extras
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
            cond, extras = busca_em(c, ['s.name', 'p.ref'], q['q'])
            w += ' AND ' + cond
            a += extras
        for x in rows(c, f'''SELECT NULL hash, p.ref, CASE WHEN {cupom} THEN 'cupom' ELSE 'manual' END kind, p.day,
                s.name supplier, p.total, NULL recebido, p.id compra, p.status, 0 pendente
                FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE {w}
                ORDER BY p.day DESC, p.id DESC LIMIT 1000''', a):
            x['rotulo'] = 'Cupom de mercado (QR code)' if x['kind'] == 'cupom' else 'Lançamento à mão'
            lista.append(x)
        lista.sort(key=lambda x: x['day'] or '', reverse=True)
    return lista[:1000]


def nota(c, q):
    """Detalhe de uma nota (dados lidos do XML, histórico e compra ligada)."""
    d = c.execute(f'''SELECT d.*, {PENDENTE_SQL} pendente FROM documents d WHERE hash=?''', (str(q.get('hash') or ''),)).fetchone()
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
    """Comprovantes anexados às compras do período."""
    ini, fim = periodo(q)
    return rows(c, '''SELECT a.id, a.nome, a.tipo, a.tamanho, a.criado, p.id compra, p.day, s.name fornecedor, p.total
        FROM anexos a JOIN purchases p ON p.id=a.purchase_id JOIN suppliers s ON s.id=p.supplier_id
        WHERE p.day BETWEEN ? AND ? ORDER BY p.day DESC, a.id DESC LIMIT 1000''', (ini, fim))


@post('/api/nota-nova')
def _nota_nova(c, o):
    return {'id': importar_como_nova(c, str(o.get('hash') or ''))}


@post('/api/nota-vista')
def _nota_vista(c, o):
    c.execute('UPDATE documents SET reviewed=1 WHERE hash=?', (str(o.get('hash') or ''),))
    return {'ok': True}


@post('/api/nota-substituir')
def _nota_substituir(c, o):
    return {'id': substituir_manual(c, str(o.get('hash') or ''))}


# ---------------------------------------------------------------- rotas
get('/api/notas')(notas)
get('/api/nota')(nota)
get('/api/comprovantes')(comprovantes)


@arquivo('/api/nota-xml')
def _nota_xml(c, q):
    d = c.execute('SELECT ref, kind, xml FROM documents WHERE hash=?', (q.get('hash'),)).fetchone()
    if not d:
        raise ValueError('Nota não encontrada')
    return bytes(d['xml']), 'application/xml; charset=utf-8', {}
