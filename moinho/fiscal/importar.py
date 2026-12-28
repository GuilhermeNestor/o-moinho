"""Importação de NF-e, resumos e eventos para o banco."""
from datetime import date, datetime, timedelta
import base64
import gzip
import hashlib
import io
from moinho.boletos.notas import registrar_nota
from moinho.cadastro.fornecedores import fornecedor
from moinho.cadastro.produtos import produto
from moinho.fiscal.nfe import MAX_XML, SEM_CUSTO, _avaliar_operacao, _dados_nota, _t, ler_xml
from moinho.fiscal.sefaz import situacao_chave
from moinho.nucleo.arquivos import guardar_nota_arquivo
from moinho.nucleo.banco import NOTA_MANUAL, POSSIVEL_DUPLICATA, transacao
from moinho.nucleo.chave import CHAVE_RX, chave_nfe
from moinho.nucleo.config import DATA, exigir_cnpj
from moinho.nucleo.valores import dia, dinheiro, numero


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
    # Abatimentos da compra (não presos a itens antigos) continuam valendo depois da troca pela NF-e.
    c.execute('UPDATE purchases SET total=MAX(0, total-(SELECT COALESCE(SUM(valor),0) FROM ajustes '
              'WHERE purchase_id=?)) WHERE id=?', (compra_id, compra_id))
    registrar_nota(c, compra_id)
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
    from moinho.telas.boletos import compra_fora_dos_gastos   # importado aqui: as telas usam este módulo
    c.execute('INSERT OR IGNORE INTO canceled VALUES(?)', (ref,))
    c.execute("UPDATE purchases SET status='canceled' WHERE ref=?", (ref,))
    for compra in c.execute('SELECT id FROM purchases WHERE ref=?', (ref,)).fetchall():
        compra_fora_dos_gastos(c, compra['id'])      # o boleto em aberto sai da planilha; o pago fica e é avisado


def importar_xml(c, b):
    """Importa um XML (NF-e, resumo ou evento). Devolve o que aconteceu, em texto."""
    cnpj = exigir_cnpj()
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
        ref, d = chave_nfe(_t(raiz, 'chNFe')), _t(raiz, 'dhEmi')[:10]
        nome, total, tipo = _t(raiz, 'xNome'), dinheiro(_t(raiz, 'vNF')), 'resumo'
        if _t(raiz, 'cSitNFe') == '3':
            _cancelar(c, ref)
            tipo = 'cancelamento'
    elif tag in ('procEventoNFe', 'resEvento', 'evento'):
        ref = chave_nfe(_t(raiz, 'chNFe') or _t(raiz, './/chNFe'))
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
    guardar_nota_arquivo(d, ref, tipo, b, digest)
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
    pasta = DATA / 'sefaz'
    feitos = pasta / 'importados'
    feitos.mkdir(parents=True, exist_ok=True)
    resultado = {}
    for f in sorted(pasta.glob('*.xml')):
        try:
            with transacao() as c:
                k = importar_xml(c, f.read_bytes())
            f.replace(feitos / f.name)
        except Exception as e:
            k = 'erro: ' + str(e)
        resultado[k] = resultado.get(k, 0) + 1
    return resultado
