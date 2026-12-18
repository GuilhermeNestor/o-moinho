"""Leitura do XML da NF-e, resumo e eventos (sem usar o banco)."""
from xml.etree import ElementTree as ET
from moinho.nucleo.banco import SEM_COBRANCA
from moinho.nucleo.valores import dia, dinheiro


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


def _dados_nota(raiz):
    inf = raiz.find('.//infNFe')
    emit = (_t(inf, 'emit/CNPJ') or _t(inf, 'emit/CPF')).upper()
    return {'inf': inf, 'ref': inf.attrib.get('Id', '').removeprefix('NFe').upper(), 'emit': emit,
            'nome': _t(inf, 'emit/xNome'), 'dia': dia(_t(inf, 'ide/dhEmi') or _t(inf, 'ide/dEmi')),
            'total': dinheiro(_t(inf, 'total/ICMSTot/vNF')), 'tipo': 'PF' if len(emit) == 11 else 'PJ'}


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
