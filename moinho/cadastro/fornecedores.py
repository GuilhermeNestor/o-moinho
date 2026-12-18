"""Cadastro de fornecedores."""
import re
from moinho.cadastro.classificador import AREAS, nome_norm


# ---------------------------------------------------------------- cadastros
SUFIXOS = {'ltda', 'me', 'epp', 'eireli', 'sa', 's', 'a', 'cia', 'mei', 'ss', 'slu'}


def _nome_base(n):
    return ' '.join(t for t in nome_norm(n).split() if t not in SUFIXOS)


def _mesmo_nome(a, b):
    a, b = _nome_base(a), _nome_base(b)
    if not a or not b:
        return False
    curto, longo = sorted((a, b), key=len)
    return a == b or (len(curto.split()) >= 2 and longo.startswith(curto + ' '))


def fornecedor(c, nome, doc='', tipo='PJ'):
    nome = (nome or '').strip() or 'Não informado'
    doc = re.sub(r'[^0-9A-Za-z]', '', doc or '').upper()
    if doc:
        r = c.execute('SELECT id FROM suppliers WHERE doc=? LIMIT 1', (doc,)).fetchone()
        if r:
            return r[0]
        # Fornecedor lançado à mão sem CNPJ e com o mesmo nome: completa o cadastro em vez de duplicar.
        iguais = [r['id'] for r in c.execute("SELECT id, name FROM suppliers WHERE COALESCE(doc,'')=''")
                  if _mesmo_nome(r['name'], nome)]
        if len(iguais) == 1:
            c.execute('UPDATE suppliers SET doc=?, kind=? WHERE id=?', (doc, tipo, iguais[0]))
            return iguais[0]
    else:
        r = c.execute("SELECT id FROM suppliers WHERE name=? COLLATE NOCASE AND COALESCE(doc,'')=''"
                      ' LIMIT 1', (nome,)).fetchone()
        if r:
            return r[0]
    c.execute('INSERT OR IGNORE INTO suppliers(name, doc, kind) VALUES(?, ?, ?)', (nome, doc, tipo))
    return c.execute('SELECT id FROM suppliers WHERE name=? AND doc=?', (nome, doc)).fetchone()[0]


def area_do_fornecedor(c, sid):
    """Área dominante do fornecedor (>= 80% de pelo menos 3 itens já classificados)."""
    linhas = c.execute(
        '''SELECT COALESCE(ia.area, pr.area) a, COUNT(*) n FROM items i
           JOIN purchases p ON p.id=i.purchase_id JOIN products pr ON pr.id=i.product_id
           LEFT JOIN item_area ia ON ia.item_id=i.id
           WHERE p.supplier_id=? GROUP BY a''', (sid,)).fetchall()
    contagem = {r['a']: r['n'] for r in linhas if r['a'] in AREAS}
    total = sum(contagem.values())
    if total < 3:
        return None
    area, n = max(contagem.items(), key=lambda x: x[1])
    return area if n / total >= 0.8 else None
