"""Tela Lançar despesa: despesa manual, cupom, chave e XML."""
from moinho.rotas import especial
from datetime import date, timedelta
from decimal import Decimal
import base64
import re
from moinho.cadastro.classificador import PENDENTE, nome_norm
from moinho.cadastro.fornecedores import fornecedor
from moinho.cadastro import separacao
from moinho.cadastro.produtos import produto_por_nome, sugerir_area
from moinho.cadastro.regras import recalcular_sub
from moinho.fiscal import fila
from moinho.fiscal.cupom import achar_link, baixar, ler
from moinho.fiscal.importar import importar_pasta, importar_resposta, importar_xml
from moinho.fiscal.sefaz import consultar_sefaz, resposta_salva, situacao_chave
from moinho.nucleo.banco import areas_validas, transacao
from moinho.nucleo.chave import chave_nfe
from moinho.nucleo.valores import dia, dinheiro, numero
from moinho.rotas import get, post
from moinho.telas.base import rows
from moinho.telas.boletos import definir_pagamento, pagamento
from moinho.telas.compras import total_depois_dos_ajustes


MAX_NOME = 120
MAX_VALOR = 1_000_000_000      # R$ 10 milhões, em centavos
MAX_QTD = 1_000_000_000
MAX_NOTAS = 1000


class Duplicado(ValueError):
    """Despesa parecida já lançada; o usuário pode confirmar e salvar mesmo assim."""


# ---------------------------------------------------------------- despesa manual
def salvar_despesa(c, o):
    """Cria ou corrige uma despesa lançada à mão. Cada item: nome, quantidade, valor, área."""
    cid = int(o['id']) if o.get('id') else None
    ref = chave_nfe(o['ref'], ('55', '65')) if o.get('ref') else None   # 65 = cupom de mercado (NFC-e)
    d = dia(o.get('day') or date.today().isoformat())
    if len(str(o.get('fornecedor') or '')) > MAX_NOME or len(str(o.get('notes') or '')) > MAX_NOTAS:
        raise ValueError('Fornecedor ou observação grande demais')
    sid = fornecedor(c, o.get('fornecedor'), o.get('doc', ''), o.get('tipo', 'PJ'))
    itens = []
    for i in o.get('itens') or []:
        nome = (i.get('nome') or '').strip()
        if not nome and not str(i.get('valor') or '').strip():
            continue  # linha vazia
        if not nome:
            raise ValueError('Há um item com valor mas sem nome')
        if len(nome) > MAX_NOME:
            raise ValueError(f'Nome do item com mais de {MAX_NOME} caracteres')
        qtd = numero(1 if i.get('qtd') in (None, '') else i['qtd'], 'Quantidade')
        if not 0 < qtd <= MAX_QTD:
            raise ValueError(f'Quantidade de "{nome}" precisa ser maior que zero e menor que {MAX_QTD}')
        valor = dinheiro(numero(i.get('valor'), f'Valor de "{nome}"'))
        if valor > MAX_VALOR:
            raise ValueError(f'Valor de "{nome}" acima do limite de R$ {MAX_VALOR // 100:,}'.replace(',', '.'))
        area = i.get('area') or PENDENTE
        if area not in areas_validas():
            raise ValueError('Área inválida')
        unidade = re.sub(r'[^A-Z0-9]', '', str(i.get('unidade') or '').upper())[:6] or None
        itens.append((nome, qtd, valor, area, unidade, bool(i.get('sugerida'))))
    if not itens:
        raise ValueError('Adicione pelo menos um item com nome e valor')
    total = sum(x[2] for x in itens)

    if ref:
        outra = c.execute('SELECT id FROM purchases WHERE ref=?', (ref,)).fetchone()
        if outra and outra['id'] != cid:
            raise ValueError('Já existe uma despesa com esta chave. Abra a existente em Compras.')
        if c.execute('SELECT 1 FROM canceled WHERE ref=?', (ref,)).fetchone():
            raise ValueError('Esta nota consta como cancelada na SEFAZ.')
    if not cid and not o.get('confirmar'):
        d0 = date.fromisoformat(d)
        parecida = c.execute(
            '''SELECT p.day, p.source, s.name FROM purchases p JOIN suppliers s ON s.id=p.supplier_id
               WHERE p.status='active' AND p.day BETWEEN ? AND ? AND ABS(p.total-?) <= MAX(100, ?/100)
               AND ((p.supplier_id=? AND s.name<>'Não informado') OR p.total=?)
               ORDER BY p.supplier_id=? DESC LIMIT 1''',
            ((d0 - timedelta(days=7)).isoformat(), (d0 + timedelta(days=7)).isoformat(), total, total,
             sid, total, sid)).fetchone()
        if parecida:
            origem = 'uma nota fiscal' if parecida['source'] == 'NF-e' else 'um lançamento'
            raise Duplicado(f'Já existe {origem} de {parecida["name"]} com valor parecido em '
                            f'{date.fromisoformat(parecida["day"]):%d/%m/%Y}. Pode ser a mesma compra.')

    if cid:
        atual = c.execute('SELECT * FROM purchases WHERE id=?', (cid,)).fetchone()
        if not atual or atual['source'] != 'Manual':
            raise ValueError('Só dá para corrigir lançamentos manuais')
        c.execute('DELETE FROM items WHERE purchase_id=?', (cid,))   # leva junto os abatimentos dos itens
        liquido = total_depois_dos_ajustes(c, cid, total)             # abatimentos da compra continuam valendo
        if liquido < 0:
            raise ValueError('Os abatimentos desta compra são maiores que o novo valor. '
                             'Desfaça o abatimento antes de corrigir.')
        c.execute('UPDATE purchases SET ref=?, day=?, supplier_id=?, total=?, notes=? WHERE id=?',
                  (ref, d, sid, liquido, o.get('notes', ''), cid))
    else:
        cid = c.execute('INSERT INTO purchases(source, ref, day, supplier_id, total, notes)'
                        ' VALUES(?,?,?,?,?,?)', ('Manual', ref, d, sid, total, o.get('notes', ''))).lastrowid

    for nome, qtd, valor, area, unidade, sugerida in itens:
        # área que o programa sugeriu e ninguém trocou não vira escolha da pessoa
        origem = _origem_da_area(c, nome, area, sid, sugerida)
        existente = produto_por_nome(c, nome, unidade)
        if existente:
            prid, padrao = existente['id'], existente['area']
            if padrao == PENDENTE and area != PENDENTE:  # aproveita para classificar o item
                c.execute('UPDATE products SET area=?, origem=? WHERE id=?', (area, origem, prid))
                recalcular_sub(c, prid)
                padrao = area
        else:
            unidade = unidade or ('UN' if qtd == int(qtd) else 'KG')     # 0,856 de um item novo é peso
            if c.execute('SELECT 1 FROM products WHERE name=? AND unit=?', (nome, unidade)).fetchone():
                prid = c.execute('SELECT id FROM products WHERE name=? AND unit=?', (nome, unidade)).fetchone()[0]
            else:
                prid = c.execute('INSERT INTO products(name, unit, area, origem) VALUES(?, ?, ?, ?)',
                                 (nome, unidade, area, origem)).lastrowid
                recalcular_sub(c, prid)
                if not separacao.generico(nome):
                    separacao.gravar(c, prid, fornecedor=str(o.get('fornecedor') or ''))
            c.execute('INSERT OR IGNORE INTO product_names VALUES(?, ?, ?)', (nome_norm(nome), unidade, prid))
            padrao = area
        pr = c.execute('SELECT unit, name FROM products WHERE id=?', (prid,)).fetchone()
        nome = pr['name']  # usa o nome já cadastrado (ALFACE, alface e Alface viram o mesmo)
        preco = (Decimal(valor) / 100 / qtd).quantize(Decimal('0.0001'))
        iid = c.execute('INSERT INTO items(purchase_id, product_id, description, unit, qty, price, total)'
                        ' VALUES(?,?,?,?,?,?,?)', (cid, prid, nome, pr['unit'], str(qtd), str(preco), valor)).lastrowid
        if area != padrao:
            c.execute('INSERT INTO item_area VALUES(?, ?)', (iid, area))

    _pagar_como(c, cid, o, total)
    return cid


def _origem_da_area(c, nome, area, sid, sugerida):
    """'manual' só quando a pessoa escolheu a área; a sugestão aceita guarda de onde veio."""
    if area == PENDENTE:
        return 'pendente'
    if not sugerida:
        return 'manual'
    certa, origem = sugerir_area(c, nome, '', sid)
    return origem if certa == area else 'nome'


def _pagar_como(c, cid, o, total):
    """À vista ou boleto. Sem dizer nada, vale à vista; na correção, fica como estava."""
    liquido = c.execute('SELECT total FROM purchases WHERE id=?', (cid,)).fetchone()[0]
    forma, parcelas = o.get('pagamento'), o.get('parcelas')
    if not forma:
        antes = pagamento(c, cid)
        if antes['forma'] != 'boleto':
            return
        forma = 'boleto'
        parcelas = [{'vencimento': p['vencimento'], 'valor': f'{p["valor"] / 100:.2f}'} for p in antes['parcelas']]
    definir_pagamento(c, cid, forma, parcelas, (total, liquido))


def nomes(c, q):
    """Itens e fornecedores já usados, para sugerir na digitação."""
    return {'itens': rows(c, '''SELECT pr.name nome, pr.area, pr.unit FROM products pr
                                ORDER BY (SELECT COUNT(*) FROM items WHERE product_id=pr.id) DESC, pr.name
                                LIMIT 3000'''),
            'fornecedores': [r[0] for r in c.execute(
                "SELECT DISTINCT name FROM suppliers WHERE name<>'Não informado' ORDER BY name")]}


@get('/api/sugerir')
def _sugerir(c, q):
    nome = (q.get('nome') or '').strip()
    existente = produto_por_nome(c, nome) if nome else None
    if existente and existente['area'] != PENDENTE:
        return {'area': existente['area'], 'motivo': 'como nas compras anteriores'}
    sid = None
    if q.get('fornecedor'):
        r = c.execute('SELECT id FROM suppliers WHERE name=? COLLATE NOCASE LIMIT 1', (q['fornecedor'],)).fetchone()
        sid = r[0] if r else None
    area, origem = sugerir_area(c, nome, '', sid)
    motivos = {'aprendido': 'parecido com item que você classificou', 'nome': 'pelo nome',
               'fornecedor': 'pelo que esse fornecedor costuma vender'}
    return {'area': area, 'motivo': motivos.get(origem, '')}


# ---------------------------------------------------------------- gravação
@post('/api/despesa')
def _despesa(c, o):
    return {'id': salvar_despesa(c, o)}


@post('/api/importar')
def _importar(c, o):
    return {'resultado': importar_xml(c, base64.b64decode(o['data'], validate=True))}


@post('/api/cupom-ler')
def _cupom_ler(c, o):
    """Lê a página de um cupom de mercado (NFC-e). Não grava nada: só devolve os dados para conferência."""
    texto = o.get('texto')
    link = achar_link(texto)
    if link and 'Qtde' not in str(texto):   # colou só o link do QR code: lê a página
        texto = baixar(link)
    d = ler(texto)
    r = c.execute('SELECT id FROM purchases WHERE ref=?', (d['chave'],)).fetchone() if d['chave'] else None
    d['existente'] = r['id'] if r else None
    return d


# ---------------------------------------------------------------- rotas especiais (sem transação única)
def chave(o):
    """Consulta/recupera uma nota pela chave de acesso (consulta à SEFAZ só com combinado)."""
    k = chave_nfe(o.get('key'))
    with transacao() as c:
        r = situacao_chave(c, k)
    if r['purchase'] or not (o.get('recuperar') or o.get('consultar')):
        return r
    if o.get('recuperar'):
        bruto = resposta_salva(k)
    else:
        if o.get('combinado') is not True:
            raise ValueError('Marque que a consulta foi combinada com o RMS.')
        if fila.limite_esgotado():
            with transacao() as c:
                fila.adicionar(c, k)
            fila.acordar()
            raise ValueError('O limite de consultas à SEFAZ acabou por agora. A nota entrou na Fila de consultas '
                             'e será pesquisada sozinha quando o limite liberar.')
        bruto = consultar_sefaz(k)
    with transacao() as c:
        return importar_resposta(c, k, bruto)


# ---------------------------------------------------------------- rotas
get('/api/nomes')(nomes)
especial('/api/chave')(chave)
especial('/api/importar-pasta')(lambda o: importar_pasta())
