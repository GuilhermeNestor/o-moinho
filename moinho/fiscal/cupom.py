"""Leitura de cupom de mercado (NFC-e) a partir da página pública de consulta da SEFAZ.

Só lê: o programa não consulta, não emite e não registra nada na SEFAZ. Você abre a nota no
navegador, copia a página (Ctrl+A, Ctrl+C) ou salva como HTML, e cola ou escolhe o arquivo aqui.
O resultado preenche o formulário de despesa para você conferir antes de salvar.
Funciona com ou sem CPF/CNPJ na nota: a compra entra como uma despesa comum.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import html as _html
import re

from moinho.nucleo.chave import chave_nfe


CHAVE_RX = re.compile(r'(?<!\d)((?:\d{4}\s?){10}\d{4})(?!\d)')
ITEM_RX = re.compile(
    r'(?P<nome>[^\n]+?)\s*\(\s*C[óo]digo:\s*(?P<cod>[^)]*)\)\s*'
    r'Qtde\.?\s*:\s*(?P<qtd>[\d.,]+)\s*UN\s*:\s*(?P<un>[A-Za-z0-9]*)\s*'
    r'Vl\.?\s*Unit\.?\s*:\s*(?P<unit>[\d.,]+)\s*Vl\.?\s*Total\s*(?P<total>[\d.,]+)', re.I)


class CupomInvalido(ValueError):
    pass


LINK_RX = re.compile(r'https?://[^\s"\'<>]+', re.I)
HOST_PERMITIDO = 'www.fazenda.pr.gov.br'
# Leitor configurado para outro teclado troca ou perde : / ? = |, mas o código do cupom (chave|versão|ambiente|...) vem inteiro.
CODIGO_RX = re.compile(r'(?<![0-9])(41[0-9]{42})((?:[^0-9A-Za-z\s][0-9A-Za-z.]+){3,7})[^0-9A-Za-z\s]?$')
LIMITE = 2_000_000


def achar_link(texto):
    """Link de QR code de NFC-e da SEFAZ-PR dentro do texto colado, ou None."""
    m = LINK_RX.search(str(texto or ''))
    if not m:
        return None
    from urllib.parse import urlparse
    u = urlparse(m.group(0))
    ok = (u.hostname or '').lower() == HOST_PERMITIDO and u.path.lower().rstrip('/') == '/nfce/qrcode' and 'p=' in (u.query or '')
    return m.group(0) if ok else None


def consertar_links(texto):
    """Remonta o link do QR code que o leitor estragou. Link que veio certo, ou de outro site, fica como está."""
    def conserta(m):
        cod = None if LINK_RX.match(m.group(0)) else CODIGO_RX.search(m.group(0))
        if not cod:
            return m.group(0)
        try:
            chave_nfe(cod.group(1), ('65',))
        except ValueError:
            return m.group(0)
        partes = re.findall(r'[0-9A-Za-z.]+', cod.group(2))
        return f'http://{HOST_PERMITIDO}/nfce/qrcode?p=' + '|'.join([cod.group(1), *partes])
    return re.sub(r'\S+', conserta, texto)


def _abrir(url):
    import urllib.request
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (leitura de cupom)', 'Accept': 'text/html'})
    with urllib.request.urlopen(req, timeout=25) as r:   # verifica o certificado normalmente
        return r.read(LIMITE + 1)


def baixar(link):
    """Lê a página pública do cupom (só leitura, uma requisição). Só aceita links da consulta de NFC-e da SEFAZ-PR."""
    if not achar_link(link):
        raise CupomInvalido('Link não reconhecido. Use o link do QR code do cupom (fazenda.pr.gov.br/nfce/qrcode?p=...).')
    try:
        dados = _abrir(achar_link(link).replace('http://', 'https://', 1))
    except Exception as e:  # sem internet, certificado não confiável, site fora do ar
        raise CupomInvalido('Não consegui abrir a página da SEFAZ por este computador '
                            f'({type(e).__name__}). Abra o link no navegador, copie a página (Ctrl+A, Ctrl+C) e cole aqui.')
    if len(dados) > LIMITE:
        raise CupomInvalido('A página veio grande demais para ser um cupom.')
    return dados.decode('utf-8', errors='replace')


def texto_da_pagina(fonte):
    """HTML da página (ou o texto copiado dela) -> linhas de texto simples."""
    s = str(fonte or '')
    s = re.sub(r'(?is)<(script|style|apm_do_not_touch)\b.*?</\1>', ' ', s)
    s = re.sub(r'(?i)<\s*(br|/div|/tr|/p|/li|/h\d|/table|/ul)\b[^>]*>', '\n', s)
    s = re.sub(r'(?s)<[^>]+>', ' ', s)
    s = _html.unescape(s).replace('\xa0', ' ')
    linhas = [re.sub(r'[ \t]+', ' ', l).strip() for l in s.split('\n')]
    return '\n'.join(l for l in linhas if l)


def _num(s):
    s = str(s).strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        return Decimal(s)
    except InvalidOperation:
        raise CupomInvalido(f'Número ilegível no cupom: {s}')


def _dv_ok(chave):
    p, soma = 2, 0
    for d in reversed(chave[:43]):
        soma += int(d) * p
        p = 2 if p == 9 else p + 1
    r = soma % 11
    return int(chave[43]) == (0 if r < 2 else 11 - r)


def _limpar_nome(nome, unidade):
    """'LIMAO kg' + KG -> 'LIMAO' (a unidade já vai no campo próprio)."""
    nome = re.sub(r'\s+', ' ', nome).strip()
    u = unidade.lower()
    if u and nome.lower().endswith(' ' + u):
        nome = nome[: -(len(u) + 1)].rstrip()
    return nome or 'Item'


def ler(fonte):
    t = texto_da_pagina(fonte)
    if not t:
        raise CupomInvalido('Cole o conteúdo da página do cupom ou escolha o arquivo salvo.')
    itens = []
    for m in ITEM_RX.finditer(t):
        un = (m['un'] or 'UN').upper()
        qtd, total = _num(m['qtd']), _num(m['total'])
        if qtd <= 0:
            continue
        itens.append({'nome': _limpar_nome(m['nome'], un), 'codigo': m['cod'].strip(), 'qtd': format(qtd.normalize(), 'f'),
                      'unidade': un, 'valor': format(total.quantize(Decimal('0.01')), 'f')})
    if not itens:
        raise CupomInvalido('Não encontrei itens nesta página. Abra o cupom completo na consulta da SEFAZ e copie tudo (Ctrl+A, Ctrl+C).')

    chave = ''
    for m in CHAVE_RX.finditer(t):
        c = re.sub(r'\s', '', m.group(1))
        if len(c) == 44 and _dv_ok(c):
            chave = c
            break
    modelo = chave[20:22] if chave else ''
    if chave and modelo not in ('65', '55'):
        raise CupomInvalido('Esta chave não é de cupom de consumidor (NFC-e).')

    mercado = doc = ''
    m = re.search(r'(?i)CNPJ\s*:?\s*([\d./-]{14,18})', t)   # o número pode vir na linha de baixo
    if m:
        doc = re.sub(r'\D', '', m.group(1))
        antes = [l for l in t[:m.start()].split('\n') if l.strip()]
        mercado = antes[-1].strip() if antes else ''

    dia = ''
    m = re.search(r'Emiss[ãa]o\s*:?\s*(\d{2})/(\d{2})/(\d{4})', t, re.I)
    if m:
        dia = f'{m[3]}-{m[2]}-{m[1]}'
        try:
            datetime.strptime(dia, '%Y-%m-%d')
        except ValueError:
            dia = ''
    numero = (re.search(r'N[úu]mero\s*:?\s*(\d+)', t, re.I) or [None, ''])[1]
    serie = (re.search(r'S[ée]rie\s*:?\s*(\d+)', t, re.I) or [None, ''])[1]

    soma = sum(_num(i['valor']) for i in itens)
    pagar = None
    m = re.search(r'Valor a pagar\s*R?\$?\s*:?\s*([\d.,]+)', t, re.I)
    if m:
        pagar = _num(m.group(1))
    aviso = ''
    if pagar is not None and pagar != soma:
        aviso = (f'A soma dos itens (R$ {soma:.2f}) é diferente do valor a pagar do cupom (R$ {pagar:.2f}). '
                 'Pode haver desconto ou acréscimo no cupom: confira.')
    cpf_na_nota = bool(re.search(r'CPF\s*:?\s*[\d.\-]{11,14}', t)) and 'não identificado' not in t.lower()
    return {'mercado': mercado, 'doc': doc, 'chave': chave, 'numero': numero, 'serie': serie, 'day': dia,
            'itens': itens, 'total': format(soma.quantize(Decimal('0.01')), 'f'),
            'pagar': format(pagar.quantize(Decimal('0.01')), 'f') if pagar is not None else None,
            'aviso': aviso, 'identificado': cpf_na_nota}
