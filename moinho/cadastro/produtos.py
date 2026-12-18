"""Cadastro de itens (produtos) e sugestão de área."""
from moinho.cadastro.classificador import PENDENTE, classificar, nome_norm, valid_gtin
from moinho.cadastro.fornecedores import area_do_fornecedor
from moinho.cadastro.regras import recalcular_sub
from moinho.cadastro import separacao


def sugerir_area(c, nome, ncm='', sid=None, cache=None):
    """Área sugerida para o nome (regras ensinadas, exemplos, NCM e fornecedor)."""
    cache = {} if cache is None else cache
    if 'exemplos' not in cache:
        cache['exemplos'] = [(r[0], r[1]) for r in c.execute(
            "SELECT name, area FROM products WHERE origem='manual' AND area<>?", (PENDENTE,))]
    if 'regras' not in cache:
        cache['regras'] = [(r[0], r[1]) for r in c.execute('SELECT termo, area FROM regras_area')]
    if sid and ('forn', sid) not in cache:
        cache[('forn', sid)] = area_do_fornecedor(c, sid)
    return classificar(nome, ncm, cache['exemplos'], cache.get(('forn', sid)), cache['regras'])


def produto(c, nome, unidade, ncm='', barcode='', sid=None, cache=None):
    """Encontra o item cadastrado equivalente ou cria um novo com área sugerida."""
    nome = (nome or '').strip()
    unidade = (unidade or 'UN').strip().upper()
    if not nome:
        raise ValueError('Informe o nome do item')
    r = c.execute('SELECT id FROM products WHERE name=? AND unit=?', (nome, unidade)).fetchone()
    if r:
        return r[0]
    ids = []
    if valid_gtin(barcode):
        ids = [r[0] for r in c.execute(
            'SELECT DISTINCT product_id FROM items WHERE barcode=? AND unit=?', (barcode, unidade))]
    if not ids:
        ids = [r[0] for r in c.execute(
            'SELECT product_id FROM product_names WHERE norm=? AND unit=?', (nome_norm(nome), unidade))]
    if len(ids) == 1:
        return ids[0]
    area, origem = sugerir_area(c, nome, ncm, sid, cache)
    pid = c.execute('INSERT INTO products(name, unit, area, origem) VALUES(?, ?, ?, ?)',
                    (nome, unidade, area, origem)).lastrowid
    c.execute('INSERT OR IGNORE INTO product_names VALUES(?, ?, ?)', (nome_norm(nome), unidade, pid))
    recalcular_sub(c, pid)
    separacao.gravar(c, pid, ean=barcode or '', fornecedor=_nome_fornecedor(c, sid, cache))
    return pid


def _nome_fornecedor(c, sid, cache=None):
    """Nome do fornecedor (ajuda a descobrir a marca na separação do item)."""
    if not sid:
        return ''
    cache = {} if cache is None else cache
    if ('nome', sid) not in cache:
        r = c.execute('SELECT name FROM suppliers WHERE id=?', (sid,)).fetchone()
        cache[('nome', sid)] = r[0] if r else ''
    return cache[('nome', sid)]


def produto_por_nome(c, nome, unidade=None):
    """Para lançamentos manuais: o item com esse nome (na unidade pedida, se houver), o mais usado."""
    return c.execute(
        '''SELECT pr.id, pr.area, pr.unit FROM product_names n JOIN products pr ON pr.id=n.product_id
           WHERE n.norm=? AND (? IS NULL OR pr.unit=?)
           ORDER BY (SELECT COUNT(*) FROM items WHERE product_id=pr.id) DESC LIMIT 1''',
        (nome_norm(nome), unidade, unidade)).fetchone()
