"""Tela Compras: lista, detalhe, abatimentos, comprovantes e planilha."""
from moinho.rotas import arquivo, get
from datetime import datetime
from datetime import date
from decimal import Decimal
from pathlib import Path
import base64
import csv
import io
import re
from moinho.cadastro.regras import definir_area_item
from moinho.nucleo.arquivos import guardar_comprovante_arquivo
from moinho.nucleo.valores import dia, dinheiro, numero
from moinho.rotas import post
from moinho.telas import boletos
from moinho.telas.base import POR_PAGINA, _linhas_compras, busca_em, periodo, rows, sem_acento


VALOR_RX = re.compile(r'(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)', re.I)


def _valor_buscado(texto):
    """Centavos, se o que foi digitado é um valor ('315,95', '1.250,90', 'R$ 40'); senão None."""
    m = VALOR_RX.fullmatch(texto.strip())
    if not m or len(m[1]) > 12:       # número comprido é chave de nota, não valor
        return None
    v = m[1]
    if ',' not in v and re.fullmatch(r'\d{1,3}(?:\.\d{3})+', v):
        v = v.replace('.', '')       # '1.250' é mil duzentos e cinquenta
    return dinheiro(v)


def _filtro_busca(c, texto):
    if not texto or not texto.strip():
        return '', ()
    nos_dados, a1 = busca_em(c, ['s.name', 'p.ref', 'p.notes'], texto)
    nos_itens, a2 = busca_em(c, ['i.description', 'pr.name'], texto)
    cond = f"""{nos_dados} OR EXISTS(SELECT 1 FROM items i JOIN products pr ON pr.id=i.product_id
               WHERE i.purchase_id=p.id AND {nos_itens})"""
    args, valor = a1 + a2, _valor_buscado(texto)
    if valor is not None:
        cond, args = cond + ' OR p.total=?', args + (valor,)
    return f' AND ({cond})', args


def compras(c, q):
    """Lista de compras do período (50 por página), com busca e filtro de situação. Sem nada no período,
    'fora_do_periodo' diz quantas compras a mesma busca acha em todo o histórico."""
    ini, fim = periodo(q)
    filtro = {'fora': " AND p.status<>'active'"}.get(q.get('situacao') or 'todas', '')
    extra, extra_args = _filtro_busca(c, q.get('q'))
    where, args = 'p.day BETWEEN ? AND ?' + filtro + extra, [ini, fim, *extra_args]
    pagina = max(0, int(q.get('pagina') or 0))
    resumo = c.execute(f'''SELECT COUNT(*) n, COALESCE(SUM(CASE WHEN p.status='active' THEN p.total END),0) total
        FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE {where}''', args).fetchone()
    fora = 0
    if not resumo['n'] and (ini, fim) != ('0001-01-01', '9999-12-31'):
        fora = c.execute(f'''SELECT COUNT(*) FROM purchases p JOIN suppliers s ON s.id=p.supplier_id
            WHERE 1=1{filtro}{extra}''', extra_args).fetchone()[0]
    return {'compras': _linhas_compras(c, where, args, POR_PAGINA, pagina * POR_PAGINA),
            'quantidade': resumo['n'], 'total': resumo['total'], 'por_pagina': POR_PAGINA, 'fora_do_periodo': fora}


def fornecedor_da_conta(c, q):
    """Último fornecedor usado numa conta fixa (item do atalho, ex.: 'Energia elétrica')."""
    c.create_function('sem_acento', 1, sem_acento, deterministic=True)
    r = c.execute('''SELECT s.name FROM items i JOIN purchases p ON p.id=i.purchase_id
        JOIN suppliers s ON s.id=p.supplier_id JOIN products pr ON pr.id=i.product_id
        WHERE p.status='active' AND s.name<>'Não informado' AND ? IN (sem_acento(pr.name), sem_acento(i.description))
        ORDER BY p.day DESC, p.id DESC LIMIT 1''', (sem_acento(q.get('nome')),)).fetchone()
    return {'fornecedor': r[0] if r else ''}


def compra(c, q):
    """Detalhe de uma compra: itens, anexos, abatimentos e notas ligadas."""
    cid = int(q['id'])
    p = c.execute('''SELECT p.id, p.day, p.source, p.ref, p.total, p.status, p.notes,
                     s.name supplier, s.doc FROM purchases p JOIN suppliers s ON s.id=p.supplier_id
                     WHERE p.id=?''', (cid,)).fetchone()
    if not p:
        raise ValueError('Compra não encontrada')
    r = dict(p)
    r['pagamento'] = boletos.pagamento(c, cid)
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


def _reais(centavos):
    return f'{centavos / 100:.2f}'.replace('.', ',')


def _seguro(v):
    """Evita que o Excel trate texto como fórmula (=, +, -, @, tabulação ou retorno de linha no início)."""
    v = '' if v is None else str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@', '\t', '\r') else v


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


# ---------------------------------------------------------------- devoluções e abatimentos
def total_depois_dos_ajustes(c, cid, total_itens):
    """Total da compra = soma dos itens menos os abatimentos que continuam valendo.
    Chamar depois de trocar os itens (os abatimentos presos aos itens antigos já foram apagados)."""
    return total_itens - c.execute('SELECT COALESCE(SUM(valor),0) FROM ajustes WHERE purchase_id=?',
                                   (cid,)).fetchone()[0]


def abater(c, cid, item_id=None, qtd=0, valor=0, motivo='', dia_aj=None):
    """Devolução ou desconto depois da compra: diminui o valor (e a quantidade) e guarda o histórico."""
    p = c.execute('SELECT total, status FROM purchases WHERE id=?', (cid,)).fetchone()
    if not p or p['status'] != 'active':
        raise ValueError('Compra não encontrada ou fora dos gastos')
    valor = dinheiro(numero(valor or 0, 'Valor'))
    qtd = numero(qtd or 0, 'Quantidade')
    if valor <= 0:
        raise ValueError('Informe o valor a abater')
    if valor > p['total']:
        raise ValueError('O abatimento é maior que o valor da compra')
    dia_aj = dia(dia_aj or date.today().isoformat())   # valida a data antes de mexer em qualquer valor
    if item_id:
        it = c.execute('SELECT qty, total FROM items WHERE id=? AND purchase_id=?', (item_id, cid)).fetchone()
        if not it:
            raise ValueError('Item não encontrado nesta compra')
        if valor > it['total'] or qtd > Decimal(it['qty']):
            raise ValueError('O abatimento é maior que o item')
        c.execute('UPDATE items SET total=total-?, qty=? WHERE id=?', (valor, str(Decimal(it['qty']) - qtd), item_id))
    c.execute('UPDATE purchases SET total=total-? WHERE id=?', (valor, cid))
    c.execute('INSERT INTO ajustes(purchase_id, item_id, qtd, valor, motivo, dia, criado) VALUES(?,?,?,?,?,?,?)',
              (cid, item_id, str(qtd), valor, (motivo or 'Devolução / desconto').strip()[:200],
               dia_aj, datetime.now().isoformat(timespec='seconds')))


def desfazer_abatimento(c, ajuste_id):
    """Desfaz um abatimento: devolve o valor (e a quantidade) à compra e apaga o registro."""
    a = c.execute('SELECT * FROM ajustes WHERE id=?', (ajuste_id,)).fetchone()
    if not a:
        raise ValueError('Abatimento não encontrado')
    if a['item_id']:
        it = c.execute('SELECT qty FROM items WHERE id=?', (a['item_id'],)).fetchone()
        if it:
            c.execute('UPDATE items SET total=total+?, qty=? WHERE id=?',
                      (a['valor'], str(Decimal(it['qty']) + Decimal(a['qtd'])), a['item_id']))
    c.execute('UPDATE purchases SET total=total+? WHERE id=?', (a['valor'], a['purchase_id']))
    c.execute('DELETE FROM ajustes WHERE id=?', (ajuste_id,))


# ---------------------------------------------------------------- comprovantes
TIPOS_ANEXO = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
               'webp': 'image/webp', 'gif': 'image/gif', 'heic': 'image/heic', 'xml': 'application/xml'}


MAX_ANEXO = 15_000_000


def anexar(c, compra_id, nome, dados):
    """Guarda a foto ou PDF de um comprovante junto da compra (banco + pasta dados/comprovantes)."""
    if not c.execute('SELECT 1 FROM purchases WHERE id=?', (compra_id,)).fetchone():
        raise ValueError('Compra não encontrada')
    nome = Path(str(nome or 'comprovante')).name[:120]
    ext = nome.rpartition('.')[2].lower()
    if ext not in TIPOS_ANEXO:
        raise ValueError('Envie foto (JPG, PNG), PDF ou XML')
    if not dados or len(dados) > MAX_ANEXO:
        raise ValueError('Arquivo vazio ou maior que 15 MB')
    aid = c.execute('INSERT INTO anexos(purchase_id, nome, tipo, tamanho, dados, criado) VALUES(?,?,?,?,?,?)',
                    (compra_id, nome, TIPOS_ANEXO[ext], len(dados), dados,
                     datetime.now().isoformat(timespec='seconds'))).lastrowid
    guardar_comprovante_arquivo(compra_id, nome, dados)
    return aid


@post('/api/item-area')
def _item_area(c, o):
    definir_area_item(c, int(o['id']), o.get('area'))
    return {'ok': True}


@post('/api/abater')
def _abater(c, o):
    abater(c, int(o['id']), int(o['item']) if o.get('item') else None, o.get('qtd'), o.get('valor'),
                  o.get('motivo'), o.get('day'))
    return {'ok': True}


@post('/api/abater-desfazer')
def _abater_desfazer(c, o):
    desfazer_abatimento(c, int(o['id']))
    return {'ok': True}


@post('/api/excluir')
def _excluir(c, o):
    if c.execute("UPDATE purchases SET status='excluded' WHERE id=? AND status='active'", (int(o['id']),)).rowcount:
        boletos.compra_fora_dos_gastos(c, int(o['id']))
    return {'ok': True}


@post('/api/restaurar')
def _restaurar(c, o):
    if c.execute("UPDATE purchases SET status='active' WHERE id=? AND status='excluded'", (int(o['id']),)).rowcount:
        boletos.compra_de_volta(c, int(o['id']))
    return {'ok': True}


@post('/api/anexar')
def _anexar(c, o):
    return {'id': anexar(c, int(o['id']), o.get('nome'), base64.b64decode(o['data'], validate=True))}


@post('/api/anexo-remover')
def _anexo_remover(c, o):
    c.execute('DELETE FROM anexos WHERE id=?', (int(o['id']),))
    return {'ok': True}


# ---------------------------------------------------------------- rotas
get('/api/compras')(compras)
get('/api/compra')(compra)
get('/api/fornecedor-da-conta')(fornecedor_da_conta)


@arquivo('/api/anexo')
def _anexo(c, q):
    a = c.execute('SELECT tipo, dados FROM anexos WHERE id=?', (int(q.get('id', 0)),)).fetchone()
    if not a:
        raise ValueError('Comprovante não encontrado')
    return bytes(a['dados']), a['tipo'], {}


@arquivo('/api/planilha')
def _planilha(c, q):
    return planilha(c, q), 'text/csv; charset=utf-8', {'Content-Disposition': 'attachment; filename="moinho-gastos.csv"'}
