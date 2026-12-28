"""Tela Itens: cadastro, áreas, subgrupos e regras aprendidas."""
from moinho.cadastro.classificador import AREAS, ORIGENS, PENDENTE, nome_norm, termo_sugerido
from moinho.cadastro.regras import aprender_regra, aprender_regra_sub, definir_sub, recalcular_sub
from moinho.nucleo.banco import areas_validas
from moinho.rotas import get, post
from moinho.telas.base import busca_em, janela_media, periodo, precos_subindo, rows


def itens(c, q):
    """Lista de itens do cadastro com total do período e seta de preço (média pela janela escolhida)."""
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
        cond, extras = busca_em(c, ['pr.name'], q['q'])
        where += ' AND ' + cond
        args += extras
    lista = rows(c, f'''SELECT pr.id, pr.name, pr.unit, pr.area, pr.origem, pr.sub, pr.sub_origem,
        COALESCE(SUM(CASE WHEN p.id IS NOT NULL THEN CAST(i.qty AS REAL) END), 0) qtd,
        COALESCE(SUM(CASE WHEN p.id IS NOT NULL THEN i.total END), 0) total,
        (SELECT COUNT(*) FROM items x WHERE x.product_id=pr.id) usos
        FROM products pr
        LEFT JOIN items i ON i.product_id=pr.id
        LEFT JOIN purchases p ON p.id=i.purchase_id AND p.status='active' AND p.day BETWEEN ? AND ?
        WHERE {where} GROUP BY pr.id ORDER BY total DESC, pr.name, pr.id''', (ini, fim, *args))
    variacao = {p['id']: p for p in precos_subindo(c, '0001-01-01', '9999-12-31', limite=-1.0,
                                                         janela=janela_media(c, ini, fim)[:2])}
    for x in lista:
        x['origem_texto'] = ORIGENS.get(x['origem'], x['origem'])
        v = variacao.get(x['id'])
        x['variacao'] = v['variacao'] if v else None
    return lista


def historico(c, q):
    """Últimas 500 compras de um item."""
    return rows(c, '''SELECT p.id compra, p.day, s.name fornecedor, i.qty, i.unit, i.price, i.total, i.description
        FROM items i JOIN purchases p ON p.id=i.purchase_id JOIN suppliers s ON s.id=p.supplier_id
        WHERE i.product_id=? AND p.status='active' AND i.sem_custo=0 ORDER BY p.day DESC LIMIT 500''',
                (int(q['id']),))


@post('/api/item')
def _item(c, o):
    """Renomear e/ou mudar a área padrão do item (vale para todas as compras sem exceção)."""
    pid = int(o['id'])
    pr = c.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
    if not pr:
        raise ValueError('Item não encontrado')
    if 'area' in o:
        if o['area'] not in areas_validas():
            raise ValueError('Área inválida')
        origem = 'manual' if o['area'] != PENDENTE else 'pendente'
        mudou = o['area'] != pr['area']
        c.execute('UPDATE products SET area=?, origem=? WHERE id=?', (o['area'], origem, pid))
        if mudou:
            recalcular_sub(c, pid)
        # exceções iguais ao novo padrão deixam de ser exceções
        c.execute('DELETE FROM item_area WHERE area=? AND item_id IN (SELECT id FROM items WHERE product_id=?)',
                  (o['area'], pid))
    termo_sub = None
    if 'sub' in o and o['sub'] != pr['sub']:
        definir_sub(c, pid, o['sub'])
        if o['sub']:
            termo_sub = termo_sugerido(pr['name'])
    unidade = str(o.get('unidade') or '').strip().upper()
    if len(unidade) > 6:
        raise ValueError('Unidade com no máximo 6 letras (ex.: UN, KG, CX).')
    if len(str(o.get('nome') or '').strip()) > 120:
        raise ValueError('Nome com no máximo 120 caracteres.')
    if unidade and unidade != pr['unit']:
        if c.execute("SELECT 1 FROM items i JOIN purchases p ON p.id=i.purchase_id WHERE i.product_id=? AND p.source<>'Manual'",
                     (pid,)).fetchone():
            raise ValueError('A unidade deste item vem da nota fiscal e não pode ser trocada.')
        if c.execute('SELECT 1 FROM products WHERE name=? AND unit=? AND id<>?', (pr['name'], unidade, pid)).fetchone():
            raise ValueError(f'Já existe "{pr["name"]}" em {unidade}. Use "Juntar com outro item".')
        c.execute('UPDATE products SET unit=? WHERE id=?', (unidade, pid))
        c.execute('UPDATE items SET unit=? WHERE product_id=?', (unidade, pid))
        c.execute('UPDATE product_names SET unit=? WHERE product_id=?', (unidade, pid))
        pr = c.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
    if o.get('nome') and o['nome'].strip() != pr['name']:
        nome = o['nome'].strip()
        if c.execute('SELECT 1 FROM products WHERE name=? AND unit=? AND id<>?', (nome, pr['unit'], pid)).fetchone():
            raise ValueError('Já existe um item com esse nome. Use "Juntar com outro item".')
        c.execute('UPDATE products SET name=? WHERE id=?', (nome, pid))
        c.execute('INSERT OR IGNORE INTO product_names VALUES(?, ?, ?)', (nome_norm(nome), pr['unit'], pid))
    r = {'ok': True}
    if 'area' in o and o['area'] != PENDENTE and mudou:
        r['termo'] = termo_sugerido(pr['name'])  # a tela oferece ensinar a regra ao programa
    if termo_sub:
        r['termo_sub'] = termo_sub
    return r


@post('/api/regra-area')
def _regra_area(c, o):
    return aprender_regra(c, o)


@post('/api/regra-sub')
def _regra_sub(c, o):
    return aprender_regra_sub(c, o)


@post('/api/regra-sub-excluir')
def _regra_sub_excluir(c, o):
    c.execute('DELETE FROM regras_sub WHERE termo=?', (str(o.get('termo') or ''),))


@get('/api/regras-sub')
def _regras_sub(c, q):
    return [dict(r) for r in c.execute('SELECT termo, area, sub FROM regras_sub ORDER BY area, sub, termo')]


@post('/api/regra-area-excluir')
def _regra_area_excluir(c, o):
    c.execute('DELETE FROM regras_area WHERE termo=?', (str(o.get('termo') or ''),))
    return {'ok': True}


@get('/api/regras')
def _regras(c, q):
    return [dict(r) for r in c.execute('SELECT termo, area FROM regras_area ORDER BY area, termo')]


@post('/api/juntar')
def _juntar(c, o):
    de, para = int(o['de']), int(o['para'])
    a = c.execute('SELECT * FROM products WHERE id=?', (de,)).fetchone()
    b = c.execute('SELECT * FROM products WHERE id=?', (para,)).fetchone()
    if not a or not b or de == para:
        raise ValueError('Escolha dois itens diferentes')
    if a['unit'] != b['unit']:
        raise ValueError(f'Unidades diferentes ({a["unit"]} e {b["unit"]}): as quantidades não podem ser somadas.')
    c.execute('''INSERT OR REPLACE INTO aliases SELECT DISTINCT p.supplier_id, i.code, i.description, i.unit, ?
                 FROM items i JOIN purchases p ON p.id=i.purchase_id WHERE i.product_id=?''', (para, de))
    c.execute('UPDATE aliases SET product_id=? WHERE product_id=?', (para, de))
    c.execute('UPDATE items SET product_id=? WHERE product_id=?', (para, de))
    c.execute('INSERT OR IGNORE INTO product_names SELECT norm, unit, ? FROM product_names WHERE product_id=?',
              (para, de))
    c.execute('DELETE FROM product_names WHERE product_id=?', (de,))
    c.execute('DELETE FROM products WHERE id=?', (de,))
    return {'ok': True}


# ---------------------------------------------------------------- rotas
get('/api/itens')(itens)
get('/api/historico')(historico)
