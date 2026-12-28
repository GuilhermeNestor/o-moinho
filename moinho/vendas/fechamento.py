"""Interpreta o "Demonstrativo de Fechamento de Caixa" do Gourmet (Junsoft).

O mesmo relatório chega de dois jeitos: exportado em .xls pelo Gourmet ou capturado na impressão pelo ajudante
(.prn). Os dois viram linhas de texto e passam pela mesma leitura, por partes: cabeçalho, PRODUTOS VENDIDOS,
MOVIMENTOS, RESUMO, CARTÕES TEF e ESTORNOS.

Cuidados (para não gravar nada errado): sem número, datas ou total de vendas o fechamento é recusado; as somas
são refeitas e toda diferença vira aviso; entrada que não é venda (suprimento, duplicata) não conta como venda.
Valores em centavos.
"""
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
import re

from moinho.vendas import impressora, xls
from moinho.vendas.caixa import _reais, norm

TITULO = 'DEMONSTRATIVO DE FECHAMENTO DE CAIXA'
NUM = r'(-?[\d.]*\d,\d{2,3})'
PRODUTO = re.compile(rf'(\d{{1,8}}) (.*?) ?{NUM} {NUM}')
ESTORNO = re.compile(rf'(\d{{1,10}}) (.*?) ?{NUM} {NUM}')
CARTAO = re.compile(rf'(.+?) {NUM}')
PARTES = (('PRODUTOS VENDIDOS', 'produtos'), ('MOVIMENTOS', 'movimentos'), ('RESUMO CAIXA', 'resumo'),
          ('DEMONSTRATIVO DE CARTOES', 'cartoes'), ('DEMONSTRATIVO DE ESTORNOS', 'estornos'))
FOLGA = 5                               # centavos de arredondamento aceitos nas somas
MAIS_LONGO = timedelta(hours=8)         # caixa aberto mais que isto pega mais de um turno


class FechamentoInvalido(ValueError):
    """O arquivo não é um fechamento de caixa que se possa lançar; a mensagem diz o motivo."""


class NaoEFechamento(FechamentoInvalido):
    """É outra coisa (outro relatório, outra planilha), não um fechamento com problema."""


def _numero(texto):
    return Decimal(texto.replace('.', '').replace(',', '.'))


def _centavos(texto):
    return int((_numero(texto) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _celula(v, primeira):
    """Número do .xls escrito como no papel; na primeira coluna, número inteiro é código."""
    if isinstance(v, str):
        return v
    if primeira and v == int(v):
        return str(int(v))
    return f'{v:.3f}'.replace('.', ',')


def linhas_do_arquivo(dados):
    """Linhas de texto do arquivo (.xls exportado ou impressão capturada)."""
    if dados[:8] == xls.ASSINATURA:
        try:
            return [' '.join(_celula(v, i == 0) for i, v in enumerate(linha)) for linha in xls.linhas(dados)]
        except xls.XlsInvalido as e:
            raise FechamentoInvalido(f'não foi possível ler: {e}') from None
    if dados[:4] == b'%PDF':
        raise NaoEFechamento('é um PDF: no Gourmet, exporte em XLS (Excel)')
    if len(dados) > impressora.MAX_ARQUIVO:
        raise NaoEFechamento('arquivo grande demais para ser um fechamento')
    texto, imagem = impressora.texto(dados)
    if imagem and TITULO not in norm(texto):
        raise FechamentoInvalido('a impressão veio como desenho, sem texto. O comprovante de abertura do caixa vem assim: '
                                 'pode ignorar. Se for um fechamento, rode de novo o Instalar.bat naquele computador e '
                                 'escolha o modo 2')
    return texto.split('\n')


def _separar(linhas):
    """{parte: [linhas limpas]}; a parte 'cabecalho' vem antes dos produtos."""
    partes, atual = {'cabecalho': []}, 'cabecalho'
    for bruta in linhas:
        linha = ' '.join(bruta.split())
        n = norm(linha)
        if not n or not n.strip('=-_* '):
            continue
        nova = next((p for titulo, p in PARTES if n.startswith(titulo)), None)
        if nova:
            atual = nova
            partes.setdefault(atual, [])
            continue
        partes[atual].append(linha)
    return partes


def _campo(linhas, rotulo):
    """Texto depois de um rótulo ("Caixa Nro.: 1550" -> "1550")."""
    for linha in linhas:
        n = norm(linha)
        if n.startswith(rotulo):
            return n[len(rotulo):].lstrip(' .:')
    return ''


def _valor(linhas, rotulo):
    """Último número da primeira linha que contém o rótulo, em centavos; None se não existir."""
    for linha in linhas:
        n = norm(linha)
        if rotulo in n:
            achados = re.findall(NUM, n[n.index(rotulo) + len(rotulo):])
            if achados:
                return _centavos(achados[-1])
    return None


def _data(texto):
    m = re.search(r'(\d{2}/\d{2}/\d{4})(?: (\d{1,2}:\d{2}))?', texto)
    if not m:
        return None
    try:
        return datetime.strptime(f'{m.group(1)} {m.group(2) or "00:00"}', '%d/%m/%Y %H:%M')
    except ValueError:
        return None


def turno_de(abertura, fechamento):
    """Turno pelo meio do período em que o caixa ficou aberto (10:41 a 14:51 -> almoço)."""
    meio = abertura + (fechamento - abertura) / 2
    minutos = meio.hour * 60 + meio.minute
    if meio.date() > abertura.date():
        return 'janta'
    for limite, turno in ((10 * 60 + 30, 'cafe'), (15 * 60, 'almoco'), (18 * 60, 'tarde')):
        if minutos < limite:
            return turno
    return 'janta'


def _produtos(linhas, avisos):
    itens, estranhas = [], 0
    for linha in linhas:
        n = norm(linha)
        if n.startswith(('CODIGO', 'TOTAL')):
            continue
        m = PRODUTO.fullmatch(linha)
        if not m:
            estranhas += 1
            continue
        itens.append({'codigo': m.group(1), 'nome': m.group(2).strip(' .') or m.group(1),
                      'qtd': str(_numero(m.group(3)).normalize().quantize(Decimal('0.001'))), 'total': _centavos(m.group(4))})
    if estranhas:
        avisos.append(f'{estranhas} {"linha" if estranhas == 1 else "linhas"} de produto não {"foi entendida" if estranhas == 1 else "foram entendidas"}.')
    total = _valor(linhas, 'TOTAL DE PRODUTOS')
    soma = sum(i['total'] for i in itens)
    if total is not None and abs(total - soma) > FOLGA:
        avisos.append(f'A soma dos produtos ({_reais(soma)}) é diferente do total do relatório ({_reais(total)}).')
    return itens


def _estornos(linhas):
    lista = []
    for linha in linhas:
        n = norm(linha)
        if n.startswith(('DOCTO', 'TOTAL', 'CANCELAMENTOS', '*')):
            continue
        m = ESTORNO.fullmatch(linha)
        if m:
            lista.append({'docto': m.group(1), 'produto': m.group(2).removeprefix('Consumido').strip(' .'), 'total': _centavos(m.group(4)),
                          'qtd': str(_numero(m.group(3)).quantize(Decimal('0.001'))), 'motivo': ''})
        elif lista and not lista[-1]['motivo']:
            lista[-1]['motivo'] = linha[:80]
    return lista


def _cartoes(linhas, avisos):
    r = {'debito': 0, 'credito': 0, 'pix': 0}
    for linha in linhas:
        n = norm(linha)
        m = CARTAO.fullmatch(n)
        if not m or n.startswith(('REDE', 'TOTAL')):
            continue
        forma = 'pix' if 'PIX' in m.group(1) else 'debito' if 'DEBITO' in m.group(1) else 'credito'
        if forma == 'credito' and 'CREDITO' not in m.group(1):
            avisos.append(f'Cartão "{m.group(1)}" não diz se é débito ou crédito; contado como crédito.')
        r[forma] += _centavos(m.group(2))
    return r


def _formas(partes, a_vista, avisos):
    """Venda por forma de pagamento. O cartão do caixa é a soma de crédito, débito e Pix da maquininha."""
    mov = partes.get('movimentos', [])
    corte = next((i for i, x in enumerate(mov) if norm(x).startswith('TOTAL ENTRADAS')), len(mov))
    entradas = {k: _valor(mov[:corte], rot) or 0 for k, rot in
                (('dinheiro', 'DINHEIRO(+)'), ('cartao', 'CARTAO(+)'), ('cheque', 'CHEQUE(+)'), ('vale', 'VALE(+)'), ('banco', 'BANCO(+)'))}
    r = {'dinheiro': entradas['dinheiro'], **_cartoes(partes.get('cartoes', []), avisos)}
    falta = entradas['cartao'] - r['debito'] - r['credito'] - r['pix']
    if falta > FOLGA:
        avisos.append(f'{_reais(falta)} de cartão não aparecem na lista de crédito, débito e Pix; contados como crédito.')
        r['credito'] += falta
    elif falta < -FOLGA:
        avisos.append(f'A lista de cartões tem {_reais(-falta)} a mais que o cartão do caixa; valeu a lista.')
    for chave, forma, nome in (('cheque', 'dinheiro', 'cheque'), ('vale', 'dinheiro', 'vale'), ('banco', 'pix', 'banco')):
        if entradas[chave]:
            avisos.append(f'{_reais(entradas[chave])} em {nome}: contados como {"Pix" if forma == "pix" else forma}.')
            r[forma] += entradas[chave]
    sobra = sum(r.values()) - a_vista
    if sobra > FOLGA and sobra <= r['dinheiro']:
        avisos.append(f'Entraram {_reais(sobra)} que não são venda (troco colocado no caixa, conta recebida); não contados como venda.')
        r['dinheiro'] -= sobra
    elif abs(sobra) > FOLGA:
        avisos.append(f'As formas de pagamento somam {_reais(sum(r.values()))} e as vendas à vista, {_reais(a_vista)}.')
    return r


def pessoas(itens):
    """Pessoas atendidas pelos produtos: buffet (menos o por quilo), rodízio, chuleta e marmita. Meia conta 1 pessoa."""
    r = {'buffet': 0, 'rodizio': 0, 'chuleta': 0, 'marmita': 0, 'meias': 0}
    for i in itens:
        n, qtd = norm(i['nome']), Decimal(i['qtd'])
        if 'KILO' in n or 'QUILO' in n or qtd <= 0 or qtd != qtd.to_integral_value():
            continue
        tipo = next((t for t in ('buffet', 'rodizio', 'chuleta', 'marmita') if re.search(rf'\b{t.upper()}', n)), None)
        if tipo:
            r[tipo] += int(qtd)
            if n.startswith(('MEIO', 'MEIA')):
                r['meias'] += int(qtd)
    return r


def interpretar(linhas):
    """Dados do fechamento, prontos para gravar."""
    if not any(TITULO in norm(x) for x in linhas):
        raise NaoEFechamento('não é um fechamento de caixa do Gourmet')
    partes, avisos = _separar(linhas), []
    cab, resumo, mov = partes['cabecalho'], partes.get('resumo', []), partes.get('movimentos', [])
    numero = re.match(r'\d{1,9}', _campo(cab, 'CAIXA NRO'))
    abertura, fechamento = _data(_campo(cab, 'ABERTURA')), _data(_campo(cab, 'FECHAMENTO'))
    if not numero or not abertura:
        raise FechamentoInvalido('falta o número do caixa ou a data de abertura')
    if not fechamento:
        raise FechamentoInvalido(f'o caixa {numero.group()} ainda estava aberto quando o relatório foi feito')
    if not timedelta(0) <= fechamento - abertura <= timedelta(days=3):
        raise FechamentoInvalido(f'as datas do caixa {numero.group()} não combinam')
    total, a_prazo = _valor(resumo, 'TOTAL VENDAS'), _valor(resumo, 'VENDAS A PRAZO') or 0
    a_vista = _valor(resumo, 'VENDAS A VISTA')
    if total is None or 'movimentos' not in partes or 'produtos' not in partes:
        raise FechamentoInvalido(f'o relatório do caixa {numero.group()} está incompleto')
    if a_vista is None:
        a_vista = total - a_prazo
    itens = _produtos(partes['produtos'], avisos)
    formas = _formas(partes, a_vista, avisos)
    if a_prazo:
        avisos.append(f'{_reais(a_prazo)} vendidos a prazo não entram: ainda não foram recebidos.')
    if fechamento - abertura > MAIS_LONGO:
        avisos.append('O caixa ficou aberto mais de 8 horas: confira o turno.')
    estornos = _estornos(partes.get('estornos', []))
    return {'numero': int(numero.group()), 'usuario': _campo(cab, 'USUARIO')[:60],
            'abertura': abertura.isoformat(timespec='minutes'), 'fechamento': fechamento.isoformat(timespec='minutes'),
            'dia': abertura.date().isoformat(), 'turno': turno_de(abertura, fechamento), 'total': total, **formas,
            'a_prazo': a_prazo, 'descontos': _valor(mov, 'TOTAL DE DESCONTOS') or 0, 'diferenca': _valor(mov, 'DIFERENCA') or 0,
            'ticket': _valor(mov, 'TICKET MEDIO') or 0, 'estornado': sum(e['total'] for e in estornos),
            'pessoas': pessoas(itens), 'itens': itens, 'estornos': estornos, 'avisos': avisos}
