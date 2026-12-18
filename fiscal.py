"""NF-e: leitura de XML, chave de acesso, itens, despesas manuais e consulta à SEFAZ."""
import base64
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import threading
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from xml.etree import ElementTree as ET

import banco
from banco import NOTA_MANUAL, POSSIVEL_DUPLICATA, SEM_COBRANCA
from classificador import (AREAS, PENDENTE, classificar, classificar_sub, nome_norm, por_regras, sub_por_regras,
                           subgrupos_de, valid_gtin)

CHAVE_RX = re.compile(r'[0-9]{6}[A-Z0-9]{12}[0-9]{26}')  # aceita CNPJ com letras (NT 2025.001)
MAX_XML = 20_000_000


def _cfops(*codigos):
    return {f'{p}{c}' for p in '56' for c in codigos}


# CFOP do fornecedor que não são compra com custo: bonificação, amostra, remessas, transferências.
SEM_CUSTO = _cfops(*[str(n) for n in range(901, 922)], '923', '924', '925',
                   '151', '152', '155', '156', '408', '409', '552', '557', '116', '117')
# Bonificação e amostra: mercadoria recebida sem custo. Entra com valor zero (conta na quantidade).
BONIFICACAO = _cfops('910', '911')
# CFOP que pedem conferência: outras saídas e devoluções.
REVISAR_CFOP = _cfops('949', '201', '202', '410', '411', '553', '556')


class Duplicado(ValueError):
    """Despesa parecida já lançada; o usuário pode confirmar e salvar mesmo assim."""


# ---------------------------------------------------------------- conversões
def dinheiro(v):
    """Reais -> centavos (inteiro). Aceita 12.5, '12.50' e '12,50'."""
    s = str(v if v not in (None, '') else 0).strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        return int((Decimal(s) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise ValueError(f'Valor inválido: {v}')


def numero(v, nome='Valor'):
    s = str(v if v not in (None, '') else '').strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(f'{nome} inválido: {v}')
    if not d.is_finite() or d < 0:
        raise ValueError(f'{nome} inválido: {v}')
    return d


def dia(v):
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ValueError('Data inválida')


def _t(e, caminho, padrao=''):
    if e is None:
        return padrao
    return (e.findtext(caminho, padrao) or padrao).strip()


def ler_xml(b):
    if len(b) > MAX_XML:
        raise ValueError('XML grande demais')
    topo = b.upper()
    if b'<!DOCTYPE' in topo or b'<!ENTITY' in topo:
        raise ValueError('XML não permitido')
    raiz = ET.fromstring(b)
    for el in raiz.iter():
        el.tag = el.tag.rsplit('}', 1)[-1]
    return raiz


# ---------------------------------------------------------------- chave de acesso
def dv_chave(base43):
    soma = sum((ord(ch) - 48) * (2 + i % 8) for i, ch in enumerate(reversed(base43)))
    r = 11 - soma % 11
    return 0 if r >= 10 else r


def chave_nfe(valor, modelos=('55',)):
    chave = re.sub(r'[\s./-]', '', str(valor or '')).upper()
    if not CHAVE_RX.fullmatch(chave) or chave[20:22] not in modelos:
        raise ValueError('Chave inválida: são 44 caracteres de uma NF-e (modelo 55). Confira no DANFE.')
    if dv_chave(chave[:43]) != int(chave[43]):
        raise ValueError('O último dígito da chave não confere. Confira se digitou certo.')
    return chave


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


def sugerir_area(c, nome, ncm='', sid=None, cache=None):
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
    return pid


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


def produto_por_nome(c, nome, unidade=None):
    """Para lançamentos manuais: o item com esse nome (na unidade pedida, se houver), o mais usado."""
    return c.execute(
        '''SELECT pr.id, pr.area, pr.unit FROM product_names n JOIN products pr ON pr.id=n.product_id
           WHERE n.norm=? AND (? IS NULL OR pr.unit=?)
           ORDER BY (SELECT COUNT(*) FROM items WHERE product_id=pr.id) DESC LIMIT 1''',
        (nome_norm(nome), unidade, unidade)).fetchone()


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
        if area not in banco.areas_validas():
            raise ValueError('Área inválida')
        c.execute('INSERT OR REPLACE INTO item_area VALUES(?, ?)', (item_id, area))


# ---------------------------------------------------------------- NF-e
def _avaliar_operacao(inf):
    """None se é compra normal; senão, o motivo para não somar nos gastos."""
    if _t(inf, 'ide/mod') != '55':
        return 'revisar operação fiscal (não é NF-e modelo 55)'
    if _t(inf, 'ide/tpNF') != '1':
        return 'revisar operação fiscal (nota de entrada do fornecedor)'
    if _t(inf, 'ide/finNFe', '1') not in ('1', '2'):
        return 'revisar operação fiscal (devolução ou ajuste)'
    cfops = {_t(d, 'prod/CFOP') for d in inf.findall('det')}
    if cfops & REVISAR_CFOP:
        return 'revisar operação fiscal (CFOP ' + ', '.join(sorted(cfops & REVISAR_CFOP)) + ')'
    if cfops and cfops <= SEM_CUSTO and not cfops <= BONIFICACAO:
        return SEM_COBRANCA  # remessas e transferências: não são compra
    return None


def guardar_conversao(c, item_id, prod):
    """Guarda a proporção original, que continua válida após devolução parcial."""
    un = _t(prod, 'uTrib').upper()
    if not un or un == _t(prod, 'uCom').upper():
        return
    try:
        qt, qc = numero(_t(prod, 'qTrib')), numero(_t(prod, 'qCom'))
    except ValueError:
        return
    if qt > 0 and qc > 0:
        c.execute('INSERT OR REPLACE INTO preco_tributacao VALUES(?,?,?)',
                  (item_id, un, str(qt / qc)))


def _inserir_itens_nfe(c, inf, compra_id, sid):
    """Grava os itens da nota. Itens sem custo (bonificação etc.) entram com valor zero."""
    cache, sem_custo = {}, 0
    for det in inf.findall('det'):
        p = det.find('prod')
        nome, un, cod = _t(p, 'xProd'), (_t(p, 'uCom') or 'UN').upper(), _t(p, 'cProd')
        ean, ncm, cfop = _t(p, 'cEAN'), _t(p, 'NCM'), _t(p, 'CFOP')
        qtd = numero(_t(p, 'qCom') or '0', 'Quantidade')
        preco = numero(_t(p, 'vUnCom') or '0', 'Preço')
        valor = dinheiro(_t(p, 'vProd')) - dinheiro(_t(p, 'vDesc'))
        livre = cfop in SEM_CUSTO
        if livre:
            sem_custo += valor
            valor = 0
        a = c.execute('SELECT product_id FROM aliases WHERE supplier_id=? AND code=? AND description=?'
                      ' AND unit=?', (sid, cod, nome, un)).fetchone()
        prid = a[0] if a else produto(c, nome, un, ncm, ean, sid, cache)
        c.execute('INSERT OR IGNORE INTO aliases VALUES(?, ?, ?, ?, ?)', (sid, cod, nome, un, prid))
        item = c.execute('''INSERT INTO items(purchase_id, product_id, description, code, barcode, ncm, cfop,
                     unit, qty, price, total, sem_custo) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                  (compra_id, prid, nome, cod, ean, ncm, cfop, un, str(qtd), str(preco), valor, int(livre)))
        guardar_conversao(c, item.lastrowid, p)
    return sem_custo


def _dados_nota(raiz):
    inf = raiz.find('.//infNFe')
    emit = (_t(inf, 'emit/CNPJ') or _t(inf, 'emit/CPF')).upper()
    return {'inf': inf, 'ref': inf.attrib.get('Id', '').removeprefix('NFe').upper(), 'emit': emit,
            'nome': _t(inf, 'emit/xNome'), 'dia': dia(_t(inf, 'ide/dhEmi') or _t(inf, 'ide/dEmi')),
            'total': dinheiro(_t(inf, 'total/ICMSTot/vNF')), 'tipo': 'PF' if len(emit) == 11 else 'PJ'}


def _criar_compra_nfe(c, raiz, b, compra_id=None):
    """Cria a compra a partir da NF-e (ou troca os itens de uma compra manual existente)."""
    n = _dados_nota(raiz)
    sid = fornecedor(c, n['nome'], n['emit'], n['tipo'])
    cancelada = c.execute('SELECT 1 FROM canceled WHERE ref=?', (n['ref'],)).fetchone()
    if compra_id:
        c.execute('DELETE FROM items WHERE purchase_id=?', (compra_id,))
        c.execute("UPDATE purchases SET source='NF-e', ref=?, day=?, supplier_id=?, total=?, xml=?,"
                  " notes=TRIM(COALESCE(notes,'') || ' Itens trocados pela NF-e completa.') WHERE id=?",
                  (n['ref'], n['dia'], sid, n['total'], b, compra_id))
    else:
        compra_id = c.execute(
            '''INSERT INTO purchases(source, ref, day, supplier_id, total, status, xml, notes)
               VALUES(?,?,?,?,?,?,?,?)''',
            ('NF-e', n['ref'], n['dia'], sid, n['total'], 'canceled' if cancelada else 'active', b, '')).lastrowid
    livre = _inserir_itens_nfe(c, n['inf'], compra_id, sid)
    if livre:
        pagos = c.execute('SELECT COALESCE(SUM(total),0) FROM items WHERE purchase_id=?', (compra_id,)).fetchone()[0]
        # Só desconta o brinde se o total da nota o incluir (há fornecedores que já deixam fora do total).
        if n['total'] - livre >= pagos - 1:
            c.execute('UPDATE purchases SET total=MAX(0, total-?) WHERE id=?', (livre, compra_id))
        c.execute("UPDATE purchases SET notes=TRIM(COALESCE(notes,'') || ?) WHERE id=?",
                  (f' Bonificação sem custo na nota: R$ {livre / 100:.2f}.', compra_id))
    return compra_id


def manual_parecido(c, sid, dia_nota, total):
    """Compra lançada à mão, sem chave, que parece ser a mesma desta nota (±7 dias, valor ±1%)."""
    d0 = date.fromisoformat(dia_nota)
    r = c.execute(
        '''SELECT id FROM purchases WHERE source='Manual' AND status='active' AND ref IS NULL
           AND day BETWEEN ? AND ? AND ABS(total-?) <= MAX(100, ?/100) AND (supplier_id=? OR total=?)
           AND NOT EXISTS(SELECT 1 FROM documents d WHERE d.compra_id=purchases.id AND d.reviewed=0)
           ORDER BY supplier_id=? DESC, ABS(julianday(day)-julianday(?)), ABS(total-?) LIMIT 1''',
        ((d0 - timedelta(days=7)).isoformat(), (d0 + timedelta(days=7)).isoformat(), total, total, sid, total,
         sid, dia_nota, total)).fetchone()
    return r[0] if r else None


def _cancelar(c, ref):
    c.execute('INSERT OR IGNORE INTO canceled VALUES(?)', (ref,))
    c.execute("UPDATE purchases SET status='canceled' WHERE ref=?", (ref,))


def importar_xml(c, b):
    """Importa um XML (NF-e, resumo ou evento). Devolve o que aconteceu, em texto."""
    cnpj = banco.CFG['cnpj']
    raiz = ler_xml(b)
    digest = hashlib.sha256(b).hexdigest()
    if c.execute('SELECT 1 FROM documents WHERE hash=?', (digest,)).fetchone():
        return 'duplicado'
    tag, inf = raiz.tag, raiz.find('.//infNFe')
    ref, d, nome, total, tipo, compra_id = '', '', '', 0, 'outro', None
    if inf is not None:
        ref = inf.attrib.get('Id', '').removeprefix('NFe').upper()
        dest = _t(inf, 'dest/CNPJ').upper()
        emit = (_t(inf, 'emit/CNPJ') or _t(inf, 'emit/CPF')).upper()
        if dest != cnpj or emit == cnpj:
            return 'ignorado (não é compra recebida)'
        if not CHAVE_RX.fullmatch(ref):
            raise ValueError('Chave da NF-e inválida no XML')
        d = dia(_t(inf, 'ide/dhEmi') or _t(inf, 'ide/dEmi'))
        nome, total, tipo = _t(inf, 'emit/xNome'), dinheiro(_t(inf, 'total/ICMSTot/vNF')), 'completa'
        existente = c.execute('SELECT source FROM purchases WHERE ref=?', (ref,)).fetchone()
        motivo = _avaliar_operacao(inf)
        if _t(raiz.find('.//protNFe/infProt'), 'cStat') not in ('100', '150'):
            tipo = 'sem protocolo de autorização'
        elif motivo:
            tipo = motivo
        elif existente:
            tipo = NOTA_MANUAL if existente['source'] == 'Manual' else 'completa duplicada'
        else:
            sid = fornecedor(c, nome, emit, 'PF' if len(emit) == 11 else 'PJ')
            parecida = manual_parecido(c, sid, d, total)
            if parecida:
                tipo, compra_id = POSSIVEL_DUPLICATA, parecida
            else:
                compra_id = _criar_compra_nfe(c, raiz, b)
        if tipo == NOTA_MANUAL:
            compra_id = c.execute('SELECT id FROM purchases WHERE ref=?', (ref,)).fetchone()[0]
    elif tag == 'resNFe':
        ref, d = _t(raiz, 'chNFe').upper(), _t(raiz, 'dhEmi')[:10]
        nome, total, tipo = _t(raiz, 'xNome'), dinheiro(_t(raiz, 'vNF')), 'resumo'
        if _t(raiz, 'cSitNFe') == '3':
            _cancelar(c, ref)
            tipo = 'cancelamento'
    elif tag in ('procEventoNFe', 'resEvento', 'evento'):
        ref = (_t(raiz, 'chNFe') or _t(raiz, './/chNFe')).upper()
        tipo_evento = _t(raiz, 'tpEvento') or _t(raiz, './/tpEvento')
        situacao = _t(raiz, './/retEvento/infEvento/cStat')
        tipo = 'evento'
        # resEvento só é distribuído para eventos já autorizados; procEventoNFe traz o cStat.
        if tipo_evento == '110111' and (tag == 'resEvento' or situacao in ('135', '136', '155')):
            _cancelar(c, ref)
            tipo = 'cancelamento'
    c.execute('''INSERT INTO documents(hash, ref, kind, xml, day, supplier, total, recebido, compra_id)
                 VALUES(?,?,?,?,?,?,?,?,?)''',
              (digest, ref, tipo, b, d, nome, total, datetime.now().isoformat(timespec='seconds'), compra_id))
    banco.guardar_nota_arquivo(d, ref, tipo, b, digest)
    return tipo


def _documento_pendente(c, doc_hash, tipos):
    doc = c.execute(f'''SELECT * FROM documents WHERE hash=? AND kind IN ({",".join("?" * len(tipos))})''',
                    (doc_hash, *tipos)).fetchone()
    if not doc:
        raise ValueError('Nota não encontrada ou já resolvida')
    return doc


def substituir_manual(c, doc_hash):
    """Troca os itens digitados à mão pelos itens da NF-e completa."""
    doc = _documento_pendente(c, doc_hash, (NOTA_MANUAL, POSSIVEL_DUPLICATA))
    compra = c.execute("SELECT * FROM purchases WHERE id=? AND source='Manual'", (doc['compra_id'],)).fetchone() \
        if doc['compra_id'] else c.execute("SELECT * FROM purchases WHERE ref=? AND source='Manual'", (doc['ref'],)).fetchone()
    if not compra:
        raise ValueError('O lançamento manual não existe mais')
    raiz = ler_xml(doc['xml'])
    total = _dados_nota(raiz)['total']
    if doc['kind'] == POSSIVEL_DUPLICATA and c.execute('SELECT 1 FROM purchases WHERE ref=?', (doc['ref'],)).fetchone():
        raise ValueError('Esta nota já foi lançada em outra compra')
    _criar_compra_nfe(c, raiz, doc['xml'], compra['id'])
    c.execute("UPDATE documents SET kind='completa', reviewed=1, compra_id=? WHERE hash=?", (compra['id'], doc_hash))
    return compra['id']


def importar_como_nova(c, doc_hash):
    """O usuário confirmou que a nota NÃO é o lançamento manual parecido: vira compra nova."""
    doc = _documento_pendente(c, doc_hash, (POSSIVEL_DUPLICATA,))
    if c.execute('SELECT 1 FROM purchases WHERE ref=?', (doc['ref'],)).fetchone():
        raise ValueError('Esta nota já foi lançada')
    cid = _criar_compra_nfe(c, ler_xml(doc['xml']), doc['xml'])
    c.execute("UPDATE documents SET kind='completa', reviewed=1, compra_id=? WHERE hash=?", (cid, doc_hash))
    return cid


# ---------------------------------------------------------------- devoluções e abatimentos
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
               dia(dia_aj or date.today().isoformat()), datetime.now().isoformat(timespec='seconds')))


def desfazer_abatimento(c, ajuste_id):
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


# ---------------------------------------------------------------- ver a nota
EVENTOS = {'110110': 'Carta de correção', '110111': 'Cancelamento', '110112': 'Cancelamento por substituição',
           '210200': 'Confirmação da operação', '210210': 'Ciência da operação',
           '210220': 'Desconhecimento da operação', '210240': 'Operação não realizada'}


def ler_nota(xml):
    """Transforma o XML guardado em dados para mostrar na tela (valores em centavos)."""
    raiz = ler_xml(bytes(xml))
    inf = raiz.find('.//infNFe')
    if inf is not None:
        emit, ide, tot = inf.find('emit'), inf.find('ide'), inf.find('total/ICMSTot')
        end = emit.find('enderEmit') if emit is not None else None
        prot = raiz.find('.//protNFe/infProt')
        return {
            'tipo': 'nfe', 'chave': inf.attrib.get('Id', '').removeprefix('NFe'),
            'numero': _t(ide, 'nNF'), 'serie': _t(ide, 'serie'), 'natureza': _t(ide, 'natOp'),
            'emissao': _t(ide, 'dhEmi') or _t(ide, 'dEmi'),
            'emitente': {'nome': _t(emit, 'xNome'), 'fantasia': _t(emit, 'xFant'),
                         'doc': _t(emit, 'CNPJ') or _t(emit, 'CPF'), 'ie': _t(emit, 'IE'),
                         'endereco': ', '.join(x for x in (_t(end, 'xLgr'), _t(end, 'nro'), _t(end, 'xBairro'),
                                                           _t(end, 'xMun') + ('/' + _t(end, 'UF') if _t(end, 'UF') else '')) if x)},
            'destinatario': {'nome': _t(inf, 'dest/xNome'), 'doc': _t(inf, 'dest/CNPJ') or _t(inf, 'dest/CPF')},
            'itens': [{'n': d.attrib.get('nItem', ''), 'codigo': _t(d, 'prod/cProd'), 'descricao': _t(d, 'prod/xProd'),
                       'ncm': _t(d, 'prod/NCM'), 'cfop': _t(d, 'prod/CFOP'), 'unidade': _t(d, 'prod/uCom'),
                       'qtd': _t(d, 'prod/qCom'), 'unitario': _t(d, 'prod/vUnCom'),
                       'total': dinheiro(_t(d, 'prod/vProd')) - dinheiro(_t(d, 'prod/vDesc')),
                       'sem_custo': _t(d, 'prod/CFOP') in SEM_CUSTO} for d in inf.findall('det')],
            'totais': {k: dinheiro(_t(tot, campo)) for k, campo in (
                ('produtos', 'vProd'), ('frete', 'vFrete'), ('seguro', 'vSeg'), ('desconto', 'vDesc'),
                ('outros', 'vOutro'), ('ipi', 'vIPI'), ('st', 'vST'), ('icms', 'vICMS'), ('nota', 'vNF'))},
            'observacoes': _t(inf, 'infAdic/infCpl'),
            'protocolo': {'numero': _t(prot, 'nProt'), 'quando': _t(prot, 'dhRecbto'),
                          'situacao': (_t(prot, 'cStat') + ' ' + _t(prot, 'xMotivo')).strip()},
        }
    if raiz.tag == 'resNFe':
        return {'tipo': 'resumo', 'chave': _t(raiz, 'chNFe'), 'emissao': _t(raiz, 'dhEmi'),
                'emitente': {'nome': _t(raiz, 'xNome'), 'doc': _t(raiz, 'CNPJ') or _t(raiz, 'CPF'), 'ie': _t(raiz, 'IE')},
                'valor': dinheiro(_t(raiz, 'vNF')), 'protocolo': {'numero': _t(raiz, 'nProt')},
                'situacao': {'1': 'Autorizada', '2': 'Denegada', '3': 'Cancelada'}.get(_t(raiz, 'cSitNFe'), '')}
    tp = _t(raiz, 'tpEvento') or _t(raiz, './/tpEvento')
    return {'tipo': 'evento', 'chave': _t(raiz, 'chNFe') or _t(raiz, './/chNFe'),
            'evento': EVENTOS.get(tp, _t(raiz, 'xEvento') or _t(raiz, './/xEvento') or tp),
            'quando': _t(raiz, 'dhEvento') or _t(raiz, './/dhEvento'),
            'justificativa': _t(raiz, './/xJust') or _t(raiz, './/xCorrecao'),
            'protocolo': {'numero': _t(raiz, 'nProt') or _t(raiz, './/nProt')}}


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
    banco.guardar_comprovante_arquivo(compra_id, nome, dados)
    return aid


# ---------------------------------------------------------------- despesa manual
def salvar_despesa(c, o):
    """Cria ou corrige uma despesa lançada à mão. Cada item: nome, quantidade, valor, área."""
    cid = int(o['id']) if o.get('id') else None
    ref = chave_nfe(o['ref'], ('55', '65')) if o.get('ref') else None   # 65 = cupom de mercado (NFC-e)
    d = dia(o.get('day') or date.today().isoformat())
    sid = fornecedor(c, o.get('fornecedor'), o.get('doc', ''), o.get('tipo', 'PJ'))
    itens = []
    for i in o.get('itens') or []:
        nome = (i.get('nome') or '').strip()
        if not nome and not str(i.get('valor') or '').strip():
            continue  # linha vazia
        if not nome:
            raise ValueError('Há um item com valor mas sem nome')
        qtd = numero(i.get('qtd') or 1, 'Quantidade')
        if qtd <= 0:
            raise ValueError(f'Quantidade de "{nome}" precisa ser maior que zero')
        valor = dinheiro(numero(i.get('valor'), f'Valor de "{nome}"'))
        area = i.get('area') or PENDENTE
        if area not in banco.areas_validas():
            raise ValueError('Área inválida')
        unidade = re.sub(r'[^A-Z0-9]', '', str(i.get('unidade') or '').upper())[:6] or None
        itens.append((nome, qtd, valor, area, unidade))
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
        c.execute('DELETE FROM items WHERE purchase_id=?', (cid,))
        c.execute('UPDATE purchases SET ref=?, day=?, supplier_id=?, total=?, notes=? WHERE id=?',
                  (ref, d, sid, total, o.get('notes', ''), cid))
    else:
        cid = c.execute('INSERT INTO purchases(source, ref, day, supplier_id, total, notes)'
                        ' VALUES(?,?,?,?,?,?)', ('Manual', ref, d, sid, total, o.get('notes', ''))).lastrowid

    for nome, qtd, valor, area, unidade in itens:
        existente = produto_por_nome(c, nome, unidade)
        if existente:
            prid, padrao = existente['id'], existente['area']
            if padrao == PENDENTE and area != PENDENTE:  # aproveita para classificar o item
                c.execute("UPDATE products SET area=?, origem='manual' WHERE id=?", (area, prid))
                recalcular_sub(c, prid)
                padrao = area
        else:
            unidade = unidade or 'UN'
            if c.execute('SELECT 1 FROM products WHERE name=? AND unit=?', (nome, unidade)).fetchone():
                prid = c.execute('SELECT id FROM products WHERE name=? AND unit=?', (nome, unidade)).fetchone()[0]
            else:
                prid = c.execute('INSERT INTO products(name, unit, area, origem) VALUES(?, ?, ?, ?)',
                                 (nome, unidade, area, 'manual' if area != PENDENTE else 'pendente')).lastrowid
                recalcular_sub(c, prid)
            c.execute('INSERT OR IGNORE INTO product_names VALUES(?, ?, ?)', (nome_norm(nome), unidade, prid))
            padrao = area
        pr = c.execute('SELECT unit, name FROM products WHERE id=?', (prid,)).fetchone()
        nome = pr['name']  # usa o nome já cadastrado (ALFACE, alface e Alface viram o mesmo)
        preco = (Decimal(valor) / 100 / qtd).quantize(Decimal('0.0001'))
        iid = c.execute('INSERT INTO items(purchase_id, product_id, description, unit, qty, price, total)'
                        ' VALUES(?,?,?,?,?,?,?)', (cid, prid, nome, pr['unit'], str(qtd), str(preco), valor)).lastrowid
        if area != padrao:
            c.execute('INSERT INTO item_area VALUES(?, ?)', (iid, area))

    return cid


# ---------------------------------------------------------------- SEFAZ
def situacao_chave(c, chave):
    p = c.execute('SELECT id, source, status FROM purchases WHERE ref=?', (chave,)).fetchone()
    docs = [dict(r) for r in c.execute(
        'SELECT kind, day, supplier, total FROM documents WHERE ref=? ORDER BY rowid DESC', (chave,))]
    return {'key': chave, 'purchase': dict(p) if p else None, 'documents': docs}


_TRAVA_SEFAZ = threading.Lock()


def consultar_sefaz(chave):
    if os.name != 'nt':
        raise ValueError('A consulta à SEFAZ só funciona no Windows com o certificado instalado.')
    exe = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    if not _TRAVA_SEFAZ.acquire(blocking=False):
        raise ValueError('Já existe uma consulta em andamento. Aguarde.')
    try:
        banco.desbloquear(banco.ROOT / 'Consultar-Chave.ps1')   # zip baixado vem "bloqueado" pelo Windows
        try:
            out = subprocess.run(
                [str(exe), '-NoProfile', '-NonInteractive', '-File', str(banco.ROOT / 'Consultar-Chave.ps1'),
                 '-Chave', chave], capture_output=True, timeout=180,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired:
            raise ValueError('A consulta demorou demais. Não repita agora; tente mais tarde.')
        if out.returncode:
            erro = out.stderr.decode('utf-8', 'replace').strip() or out.stdout.decode('utf-8', 'replace').strip()
            raise ValueError('Falha na consulta: ' + erro[:1500])
        meta = json.loads(out.stdout.decode('utf-8-sig').strip())
        nome = meta['file']
        if not re.fullmatch(r'chave-' + chave + r'-[0-9-]+\.xml', nome):
            raise ValueError('Resposta do script inválida')
        return (banco.DATA / 'respostas-sefaz' / nome).read_bytes()
    finally:
        _TRAVA_SEFAZ.release()


def resposta_salva(chave):
    pasta = banco.DATA / 'respostas-sefaz'
    candidatos = sorted((p for p in pasta.glob('chave-' + chave + '-*.xml')
                         if re.fullmatch(r'chave-' + chave + r'-[0-9-]+\.xml', p.name)), reverse=True)
    if not candidatos:
        raise ValueError('Não há resposta salva para esta chave. Nenhuma consulta nova foi feita.')
    with candidatos[0].open('rb') as f:
        bruto = f.read(30_000_001)
    if len(bruto) > 30_000_000:
        raise ValueError('Resposta salva grande demais')
    return bruto


def importar_resposta(c, chave, bruto):
    ret = ler_xml(bruto).find('.//retDistDFeInt')
    if ret is None:
        raise ValueError('Resposta da SEFAZ em formato inesperado')
    status, motivo, resultados = _t(ret, 'cStat'), _t(ret, 'xMotivo'), []
    if status == '138':
        for doc in ret.findall('.//docZip'):
            with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(doc.text or '', validate=True))) as z:
                b = z.read(MAX_XML + 1)
            x = ler_xml(b)
            inf = x.find('.//infNFe')
            achada = inf.attrib.get('Id', '').removeprefix('NFe') if inf is not None else (
                _t(x, 'chNFe') or _t(x, './/chNFe'))
            if achada.upper() != chave:
                raise ValueError('A SEFAZ devolveu documento de outra chave')
            resultados.append(importar_xml(c, b))
    r = situacao_chave(c, chave)
    r.update(status=status, reason=motivo, results=resultados)
    return r


def importar_pasta():
    """Importa os XMLs baixados pelo coletor e move os processados para 'importados'."""
    pasta = banco.DATA / 'sefaz'
    feitos = pasta / 'importados'
    feitos.mkdir(parents=True, exist_ok=True)
    resultado = {}
    for f in sorted(pasta.glob('*.xml')):
        try:
            with banco.transacao() as c:
                k = importar_xml(c, f.read_bytes())
            f.replace(feitos / f.name)
        except Exception as e:
            k = 'erro: ' + str(e)
        resultado[k] = resultado.get(k, 0) + 1
    return resultado
