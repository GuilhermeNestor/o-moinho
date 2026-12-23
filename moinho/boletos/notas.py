"""Boletos que vêm das NF-e (grupo cobr/dup) e notas que chegaram sem boleto.

Cada compra com NF-e é classificada uma vez em ``boletos_notas``:
* boleto: a nota traz parcelas; cada uma vira um boleto a pagar;
* avista: paga na hora (dinheiro, cartão, Pix...), não precisa de boleto;
* sem_custo: nota de valor zero (bonificação);
* sem_boleto: nada disso -> a tela avisa;
* dispensada: o usuário disse que essa nota não tem boleto.
"""
from datetime import datetime

from moinho.fiscal.nfe import _t, ler_xml
from moinho.nucleo.valores import dia, dinheiro

# Formas de pagamento da NF-e (tPag) quitadas na hora: dinheiro, cheque, cartões, vales, depósito, Pix...
A_VISTA = {'01', '02', '03', '04', '10', '11', '12', '13', '16', '17', '18', '19', '20'}
BOLETO = '15'


def numero_nota(ref):
    """Número da NF-e a partir da chave de 44 posições ('' se não houver chave)."""
    return str(int(ref[25:34])) if ref and len(ref) == 44 and ref[25:34].isdigit() else ''


def _pagamento_a_vista(inf):
    formas = [_t(p, 'tPag') for p in inf.findall('pag/detPag')]
    prazos = [_t(p, 'indPag') for p in inf.findall('pag/detPag')]
    if not formas:
        return False
    return all(f in A_VISTA for f in formas) or (BOLETO not in formas and all(p == '0' for p in prazos))


def _parcelas(inf):
    """[(número da parcela, vencimento ou None, centavos)] com número único dentro da nota."""
    lista, usados = [], set()
    for i, d in enumerate(inf.findall('cobr/dup'), 1):
        valor = dinheiro(_t(d, 'vDup'))
        if valor <= 0:
            continue
        nome = _t(d, 'nDup') or str(i)
        if nome in usados:
            nome = f'{nome}-{i}'
        usados.add(nome)
        try:
            venc = dia(_t(d, 'dVenc'))
        except ValueError:
            venc = None
        lista.append((nome, venc, valor))
    return lista


def registrar_nota(c, compra_id):
    """Cria os boletos da NF-e desta compra. Rodar de novo não duplica nem mexe no que já foi pago."""
    p = c.execute('''SELECT p.ref, p.total, p.xml, s.name FROM purchases p JOIN suppliers s ON s.id=p.supplier_id
                     WHERE p.id=? AND p.source='NF-e' AND p.xml IS NOT NULL''', (compra_id,)).fetchone()
    if not p:
        return None
    try:
        inf = ler_xml(p['xml']).find('.//infNFe')
        parcelas = _parcelas(inf) if inf is not None else []
        a_vista = inf is not None and _pagamento_a_vista(inf)
    except ValueError:                     # um XML estranho não pode impedir a importação nem a abertura do programa
        parcelas, a_vista = [], False
    if a_vista:
        situacao = 'avista'
    elif parcelas:
        situacao = 'boleto'
        agora = datetime.now().isoformat(timespec='seconds')
        for nome, venc, valor in parcelas:
            c.execute('''INSERT OR IGNORE INTO boletos(origem, purchase_id, parcela, empresa, nf, valor, vencimento, criado)
                         VALUES('nota',?,?,?,?,?,?,?)''',
                      (compra_id, nome, p['name'], numero_nota(p['ref']), valor, venc, agora))
    else:
        situacao = 'sem_boleto' if p['total'] > 0 else 'sem_custo'
    c.execute('INSERT OR REPLACE INTO boletos_notas(purchase_id, situacao) VALUES(?,?)', (compra_id, situacao))
    return situacao


def sincronizar(c):
    """Classifica as NF-e que ainda não passaram por aqui (ex.: as importadas antes desta versão)."""
    faltam = [r[0] for r in c.execute('''SELECT id FROM purchases WHERE source='NF-e' AND xml IS NOT NULL
                  AND id NOT IN (SELECT purchase_id FROM boletos_notas) ORDER BY id''')]
    for compra_id in faltam:
        registrar_nota(c, compra_id)
    return len(faltam)
