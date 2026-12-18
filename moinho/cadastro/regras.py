"""Regras de área e subgrupo ensinadas pelo usuário."""
from moinho.cadastro.classificador import AREAS, classificar_sub, nome_norm, por_regras, sub_por_regras, subgrupos_de
from moinho.nucleo.banco import areas_validas


def recalcular_sub(c, pid):
    """Sugere o subgrupo do item (regras ensinadas, depois palavras do nome).
    O que o usuário definiu à mão só muda se deixar de pertencer à área do item."""
    pr = c.execute('SELECT name, area, sub, sub_origem FROM products WHERE id=?', (pid,)).fetchone()
    if not pr:
        return
    if pr['sub_origem'] == 'manual' and pr['sub'] in subgrupos_de(pr['area']):
        return
    regras = [(r[0], r[1], r[2]) for r in c.execute('SELECT termo, area, sub FROM regras_sub')]
    sub, origem = classificar_sub(pr['name'], pr['area'], regras)
    c.execute('UPDATE products SET sub=?, sub_origem=? WHERE id=?', (sub, origem, pid))


def definir_sub(c, pid, sub):
    """O usuário escolhe o subgrupo do item ('' = sem subgrupo)."""
    pr = c.execute('SELECT area FROM products WHERE id=?', (pid,)).fetchone()
    if not pr:
        raise ValueError('Item não encontrado')
    if sub and sub not in subgrupos_de(pr['area']):
        raise ValueError(f'"{sub}" não é um subgrupo de {pr["area"]}.')
    c.execute('UPDATE products SET sub=?, sub_origem=? WHERE id=?', (sub or '', 'manual' if sub else '', pid))
    if not sub:
        recalcular_sub(c, pid)


def aprender_regra_sub(c, o):
    """Ensina: todo item da área com esta palavra vai para o subgrupo (qualquer marca).
    Itens com subgrupo definido à mão não mudam."""
    termo = nome_norm(o.get('termo'))
    area, sub = o.get('area'), o.get('sub')
    if len(termo) < 2 or len(termo) > 60:
        raise ValueError('Informe a palavra ou expressão com 2 a 60 letras.')
    if sub not in subgrupos_de(area):
        raise ValueError('Escolha um subgrupo válido da área.')
    c.execute('INSERT OR REPLACE INTO regras_sub VALUES(?, ?, ?)', (termo, area, sub))
    atualizados = 0
    if o.get('existentes', True):
        for pr in c.execute("SELECT id, name, sub FROM products WHERE area=? AND sub_origem<>'manual'", (area,)).fetchall():
            if sub_por_regras(pr['name'], area, [(termo, area, sub)]) and pr['sub'] != sub:
                c.execute("UPDATE products SET sub=?, sub_origem='aprendido' WHERE id=?", (sub, pr['id']))
                atualizados += 1
    return {'termo': termo, 'atualizados': atualizados}


def aprender_regra(c, o):
    """Ensina o programa: todo item com esta palavra vai para a área (qualquer marca).
    Itens que o usuário definiu à mão (origem 'manual') não são alterados."""
    termo = nome_norm(o.get('termo'))
    area = o.get('area')
    if len(termo) < 2 or len(termo) > 60:
        raise ValueError('Informe a palavra ou expressão com 2 a 60 letras.')
    if area not in AREAS:
        raise ValueError('Escolha uma área válida para a regra.')
    c.execute('INSERT OR REPLACE INTO regras_area VALUES(?, ?)', (termo, area))
    atualizados = 0
    if o.get('existentes', True):
        for pr in c.execute("SELECT id, name, area FROM products WHERE origem<>'manual'").fetchall():
            if por_regras(pr['name'], [(termo, area)]) and pr['area'] != area:
                c.execute("UPDATE products SET area=?, origem='aprendido' WHERE id=?", (area, pr['id']))
                recalcular_sub(c, pr['id'])
                c.execute('DELETE FROM item_area WHERE area=? AND item_id IN (SELECT id FROM items WHERE product_id=?)',
                          (area, pr['id']))
                atualizados += 1
    return {'termo': termo, 'atualizados': atualizados}


def definir_area_item(c, item_id, area):
    """Muda a área de um item só nesta compra (vazio ou igual ao padrão = volta ao padrão)."""
    r = c.execute('SELECT pr.area FROM items i JOIN products pr ON pr.id=i.product_id WHERE i.id=?',
                  (item_id,)).fetchone()
    if not r:
        raise ValueError('Item não encontrado')
    if not area or area == r['area']:
        c.execute('DELETE FROM item_area WHERE item_id=?', (item_id,))
    else:
        if area not in areas_validas():
            raise ValueError('Área inválida')
        c.execute('INSERT OR REPLACE INTO item_area VALUES(?, ?)', (item_id, area))
