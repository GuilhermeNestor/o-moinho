"""Interpreta uma aba da planilha de caixa do restaurante.

Formato (uma aba por mês da empresa, do dia de início ao dia anterior do mês seguinte):

* Linha 1: DATA | TIPO | QTDD | DINHEIRO | DEBITO | CREDITO | PIX | TOTAL.
* Um bloco por dia: a DATA fica na linha do CAFÉ e as linhas seguintes são ALMOÇO, TARDE e JANTA
  (depois vem TOTAL GERAL, que é ignorado: o total é recalculado).
* Painel de pessoas à direita: cabeçalho DIA | BUFFET | RODIZIO | MAR | ... e uma linha por dia.
  O primeiro MAR é a marmita do almoço e o segundo, a da janta. "168+9" vale 177.

Cuidados (para não gravar nada errado):

* A data digitada no bloco às vezes tem o mês trocado. Vale só o número do dia: o mês e o ano vêm do
  nome da aba/arquivo (ex.: "CAIXA NOVEMBRO") e das datas da própria planilha. Toda data trocada
  aparece nos avisos.
* As colunas de pessoas mudam de lugar entre os meses: são lidas pelo nome do cabeçalho.
* Valor que não dá para entender vira aviso e não é somado escondido.
"""
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
import unicodedata

from moinho.vendas.xlsx import ref

TURNOS = {'CAFE': 'cafe', 'ALMOCO': 'almoco', 'TARDE': 'tarde', 'JANTA': 'janta'}
NOMES_TURNO = {'cafe': 'Café', 'almoco': 'Almoço', 'tarde': 'Tarde', 'janta': 'Janta'}
FORMAS = {'DINHEIRO': 'dinheiro', 'DEBITO': 'debito', 'CREDITO': 'credito', 'PIX': 'pix'}
PESSOAS = ('buffet', 'rodizio', 'marmita_almoco', 'chuleta', 'janta', 'marmita_janta')
NOMES_PESSOAS = {'buffet': 'Buffet', 'rodizio': 'Rodízio', 'marmita_almoco': 'Marmita do almoço',
                 'chuleta': 'Chuleta', 'janta': 'Janta', 'marmita_janta': 'Marmita da janta'}
MESES = {'JANEIRO': 1, 'FEVEREIRO': 2, 'MARCO': 3, 'ABRIL': 4, 'MAIO': 5, 'JUNHO': 6, 'JULHO': 7,
         'AGOSTO': 8, 'SETEMBRO': 9, 'OUTUBRO': 10, 'NOVEMBRO': 11, 'DEZEMBRO': 12}
MAX_PESSOAS_DIA = 5000     # acima disto é erro de digitação
MAX_VENDA_TURNO = Decimal(10_000_000)


def norm(texto):
    """'Almoço ' -> 'ALMOCO' (sem acento, maiúsculas, espaços simples)."""
    t = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode()
    return ' '.join(t.upper().split())


def _indice(coluna):
    n = 0
    for ch in coluna:
        n = n * 26 + ord(ch) - 64
    return n


def _soma(texto):
    """'12.5' -> 12.5; '168+9' -> 177; '-' ou vazio -> 0; None se não der para entender."""
    t = str(texto if texto is not None else '').strip().replace(' ', '')
    if t in ('', '-', '='):
        return Decimal(0)
    total = Decimal(0)
    for parte in t.lstrip('=').split('+'):
        if re.fullmatch(r'\d{1,3}(\.\d{3})+,\d{1,2}', parte):     # 1.234,50
            parte = parte.replace('.', '').replace(',', '.')
        elif re.fullmatch(r'\d+,\d+', parte):
            parte = parte.replace(',', '.')
        if not re.fullmatch(r'-?\d+(\.\d+)?([eE]-?\d+)?', parte):
            return None
        try:
            total += Decimal(parte)
        except InvalidOperation:
            return None
    return total


def _data_serial(texto):
    """Número de série do Excel (46333) -> date; None se não for uma data plausível."""
    try:
        n = float(texto)
    except (TypeError, ValueError):
        return None
    if not 36526 <= n <= 73051:          # 2000-01-01 a 2099-12-31
        return None
    return date(1899, 12, 30) + timedelta(days=int(n))


def _data_celula(texto):
    """Data da coluna A: número de série do Excel -> (date, dia); texto "02//10" ou "2/10" -> (None, 2)."""
    d = _data_serial(texto)
    if d:
        return d, d.day
    m = re.match(r'\s*(\d{1,2})\s*/', str(texto or ''))
    if m and 1 <= int(m.group(1)) <= 31:
        return None, int(m.group(1))
    return None, None


def _mes_do_texto(texto):
    palavras = re.findall(r'[A-Z]+|\d+', norm(texto))
    mes = next((MESES[p] for p in palavras if p in MESES), None)
    ano = next((int(p) for p in palavras if re.fullmatch(r'20\d\d', p)), None)
    return mes, ano


def periodo_do_dia(d, inicio_mes):
    """(ano, mês) do mês da empresa que contém o dia d."""
    if d.day >= inicio_mes:
        return d.year, d.month
    return (d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1)


def dia_no_periodo(ano, mes, numero, inicio_mes):
    """Data do dia `numero` dentro do mês da empresa (ano, mes); None se o dia não existir."""
    if numero >= inicio_mes:
        a, m = ano, mes
    else:
        a, m = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    try:
        return date(a, m, numero)
    except ValueError:
        return None


def faixa(ano, mes, inicio_mes):
    ini = date(ano, mes, inicio_mes)
    a, m = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return ini, date(a, m, inicio_mes) - timedelta(days=1)


def _linhas(cel):
    linhas = {}
    for k, v in cel.items():
        col, lin = ref(k)
        if col:
            linhas.setdefault(lin, {})[col] = v
    return linhas


def eh_planilha_de_caixa(cel):
    return norm(cel.get('A1')) == 'DATA' and norm(cel.get('B1')) == 'TIPO'


def _blocos(linhas, colunas, avisos, col_total=None):
    """Blocos de venda, um por dia: [{'linha', 'data' (digitada, ou None), 'dia', 'turnos'}].
    Um bloco começa no CAFÉ (ou quando um turno se repete) e termina no TOTAL GERAL; a data é a primeira
    da coluna A dentro do bloco."""
    blocos, atual = [], None
    for lin in sorted(linhas):
        if lin == 1:
            continue
        linha = linhas[lin]
        rotulo = norm(linha.get('B'))
        if rotulo.startswith('TOTAL'):
            atual = None
            continue
        turno = TURNOS.get(rotulo)
        if not turno:
            continue
        if atual is None or turno == 'cafe' or turno in atual['turnos']:
            atual = {'linha': lin, 'data': None, 'dia': None, 'turnos': {}}
            blocos.append(atual)
        if atual['dia'] is None:
            atual['data'], atual['dia'] = _data_celula(linha.get('A'))
        valores = {}
        for forma, col in colunas.items():
            v = _soma(linha.get(col))
            if v is None or abs(v) > MAX_VENDA_TURNO:
                avisos.append(f'Célula {col}{lin}: valor "{linha.get(col)}" não entendido; contado como zero.')
                v = Decimal(0)
            valores[forma] = int((v * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        atual['turnos'][turno] = valores
        total = _soma(linha.get(col_total)) if col_total else None
        if total is not None and linha.get(col_total) is not None:
            planilha = int((total * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
            if abs(planilha - sum(valores.values())) > 1:
                avisos.append(f'Linha {lin}: o TOTAL da planilha ({_reais(planilha)}) é diferente da soma de dinheiro, '
                              f'débito, crédito e pix ({_reais(sum(valores.values()))}); valeu a soma.')
    return blocos


def _reais(centavos):
    texto = f'{abs(centavos) / 100:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
    return ('-R$ ' if centavos < 0 else 'R$ ') + texto


def _cabecalho_pessoas(linhas):
    """(linha do cabeçalho, coluna DIA, {coluna: tipo}) ou None se a aba não tem o painel."""
    for lin in sorted(linhas)[:8]:
        linha = linhas[lin]
        col_buffet = next((c for c, v in linha.items() if norm(v) == 'BUFFET'), None)
        if not col_buffet:
            continue
        antes = sorted((c for c, v in linha.items() if norm(v) == 'DIA' and _indice(c) < _indice(col_buffet)),
                       key=_indice)
        if not antes:
            continue
        col_dia, mapa = antes[-1], {}
        for i in range(_indice(col_dia) + 1, _indice(col_dia) + 12):
            col = ''.join(chr(65 + (x % 26)) for x in _base26(i))
            nome = norm(linha.get(col))
            if nome in ('MAR', 'MARMITA') or nome.startswith('MARMITA '):
                tipo = 'marmita_almoco' if 'marmita_almoco' not in mapa.values() else 'marmita_janta'
            else:
                tipo = {'BUFFET': 'buffet', 'RODIZIO': 'rodizio', 'CHULETA': 'chuleta', 'JANTA': 'janta'}.get(nome)
            if not tipo or tipo in mapa.values():
                break
            mapa[col] = tipo
        return lin, col_dia, mapa
    return None


def _base26(n):
    """Índice 1-based -> lista de dígitos (A=0) para montar a letra da coluna."""
    digitos = []
    while n:
        n, r = divmod(n - 1, 26)
        digitos.append(r)
    return reversed(digitos)


def _pessoas(linhas, avisos):
    """{número do dia: {tipo: quantidade}} do painel de pessoas."""
    cab = _cabecalho_pessoas(linhas)
    if not cab:
        return {}
    lin_cab, col_dia, mapa = cab
    dias = {}
    for lin in sorted(linhas):
        if lin <= lin_cab:
            continue
        linha = linhas[lin]
        numero = _soma(linha.get(col_dia))
        if numero is None or numero != numero.to_integral_value() or not 1 <= numero <= 31:
            continue
        contagem = {}
        for col, tipo in mapa.items():
            v = _soma(linha.get(col))
            if v is None or v < 0 or v != v.to_integral_value() or v > MAX_PESSOAS_DIA:
                avisos.append(f'Célula {col}{lin}: "{linha.get(col)}" não é uma quantidade de pessoas; contada como zero.')
                v = Decimal(0)
            contagem[tipo] = int(v)
        if not any(contagem.values()):
            continue
        if int(numero) in dias:
            avisos.append(f'Linha {lin}: dia {int(numero)} repetido no painel de pessoas; ficou o primeiro.')
            continue
        dias[int(numero)] = contagem
    return dias


def _ano_da_pasta(ano, mes, ano_pasta, inicio_mes, avisos):
    """Nome sem ano, datas do ano anterior (modelo copiado) numa pasta do ano novo: vale o ano da pasta, para não
    gravar por cima do mês do ano passado. Só se esse mês já começou."""
    if ano_pasta != ano + 1 or faixa(ano_pasta, mes, inicio_mes)[0] > date.today():
        return ano
    avisos.append(f'As datas da planilha são de {ano}, mas ela está na pasta de {ano_pasta}: valeu {ano_pasta}. '
                  'Corrija as datas na planilha.')
    return ano_pasta


def _periodo(nome_aba, nome_arquivo, datas, inicio_mes, avisos, ano_pasta=None):
    mes, ano = _mes_do_texto(nome_aba)
    if not mes:
        mes, ano_arquivo = _mes_do_texto(nome_arquivo)
        ano = ano or ano_arquivo
    candidatos = [periodo_do_dia(d, inicio_mes) for d in datas]
    if not mes:
        if not candidatos:
            return None
        (ano, mes), _ = Counter(candidatos).most_common(1)[0]
        avisos.append('O nome da aba e do arquivo não dizem o mês; usado o mês da maioria das datas.')
        return ano, mes
    if not ano:
        anos = Counter(a for a, m in candidatos if m == mes)
        if not anos:
            anos = Counter(d.year for d in datas)
        if not anos:
            return None
        ano = _ano_da_pasta(anos.most_common(1)[0][0], mes, ano_pasta, inicio_mes, avisos)
    return ano, mes


def interpretar(nome_aba, cel, nome_arquivo, inicio_mes, ano_pasta=None):
    """Lê uma aba. Devolve None se não for planilha de caixa; senão um dict com período, vendas por dia
    e turno (centavos), pessoas por dia e avisos."""
    if not eh_planilha_de_caixa(cel):
        return None
    linhas, avisos = _linhas(cel), []
    colunas = {FORMAS[norm(v)]: c for c, v in linhas.get(1, {}).items() if norm(v) in FORMAS}
    if len(colunas) < len(FORMAS):
        faltam = ', '.join(sorted(set(FORMAS.values()) - set(colunas)))
        return {'erro': f'faltam as colunas: {faltam}'}
    col_total = next((c for c, v in linhas.get(1, {}).items() if norm(v) == 'TOTAL'), None)
    blocos = [b for b in _blocos(linhas, colunas, avisos, col_total) if any(any(t.values()) for t in b['turnos'].values())]
    pessoas_num = _pessoas(linhas, avisos)
    datas = [b['data'] for b in blocos if b['data']]
    periodo = _periodo(nome_aba, nome_arquivo, datas, inicio_mes, avisos, ano_pasta)
    if not periodo:
        return {'erro': 'sem vendas lançadas'} if not pessoas_num else {'erro': 'não foi possível saber o mês'}
    ano, mes = periodo
    vendas, datas_trocadas, anterior = {}, [], None
    for b in blocos:
        if b['dia'] is None:
            if anterior is None:
                avisos.append(f'Linha {b["linha"]}: vendas sem data e sem dia anterior; ignoradas.')
                continue
            real = anterior + timedelta(days=1)
            avisos.append(f'Linha {b["linha"]}: vendas sem data; consideradas do dia {real.strftime("%d/%m/%Y")} '
                          '(o dia seguinte ao bloco de cima).')
        else:
            real = dia_no_periodo(ano, mes, b['dia'], inicio_mes)
        if not real:
            avisos.append(f'Linha {b["linha"]}: o dia {b["dia"]} não existe neste mês; ignorado.')
            continue
        anterior = real
        if real.isoformat() in vendas:
            avisos.append(f'Linha {b["linha"]}: o dia {real.day:02d} aparece duas vezes nas vendas; ficou o primeiro.')
            continue
        if b['data'] and real != b['data']:
            datas_trocadas.append(f'{b["data"].strftime("%d/%m/%Y")} → {real.strftime("%d/%m/%Y")}')
        vendas[real.isoformat()] = b['turnos']
    if datas_trocadas:
        avisos.insert(0, f'{len(datas_trocadas)} data(s) digitada(s) com mês ou ano diferente; valeu o número do dia: '
                         + '; '.join(datas_trocadas))
    pessoas = {}
    for numero, contagem in pessoas_num.items():
        real = dia_no_periodo(ano, mes, numero, inicio_mes)
        if not real:
            avisos.append(f'Painel de pessoas: o dia {numero} não existe neste mês; ignorado.')
            continue
        pessoas[real.isoformat()] = contagem
    ini, fim = faixa(ano, mes, inicio_mes)
    return {'periodo': f'{ano}-{mes:02d}', 'inicio': ini.isoformat(), 'fim': fim.isoformat(),
            'vendas': vendas, 'pessoas': pessoas, 'avisos': avisos}


# ---------------------------------------------------------------- eventos (aba a mais no fim da planilha)
MAX_LINHAS_EVENTOS = 60
_VALOR_NO_TEXTO = re.compile(r'(?<![/\d,.])(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*$')
_DIA_NO_TEXTO = re.compile(r'\b(\d{1,2})\s*/\s*(\d{1,2})\b')


def _valor_texto(texto):
    """'1.759,20' -> Decimal('1759.20'); '9518' -> 9518."""
    if ',' in texto:
        t = texto.replace('.', '').replace(',', '.')
    else:
        t = texto.replace('.', '') if re.search(r'\.\d{3}$', texto) else texto
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def interpretar_eventos(nome_aba, cel, periodo, inicio_mes):
    """Aba de lançamentos a mais (eventos): uma linha por evento, texto e valor, na mesma célula
    ("HAVER UPL 1759,20") ou em células vizinhas ("bodas" | 9518). Linhas com HAVER são valores a receber.
    Devolve (eventos, avisos); eventos = [{'descricao', 'valor' (centavos), 'dia' ou None, 'tipo'}]."""
    linhas, eventos, avisos = _linhas(cel), [], []
    if not linhas or len(linhas) > MAX_LINHAS_EVENTOS:
        return [], []
    ano, mes = int(periodo[:4]), int(periodo[5:])
    for lin in sorted(linhas):
        celulas = [linhas[lin][c] for c in sorted(linhas[lin], key=_indice)]
        numeros = [_soma(v) for v in celulas if re.fullmatch(r'\s*-?\d+(\.\d+)?\s*', str(v))]
        textos = [str(v).strip() for v in celulas if not re.fullmatch(r'\s*-?\d+(\.\d+)?\s*', str(v)) and str(v).strip()]
        descricao = ' '.join(textos)
        valor = numeros[-1] if numeros else None
        if valor is None and descricao:
            m = _VALOR_NO_TEXTO.search(descricao)
            if m:
                valor = _valor_texto(m.group(1))
                descricao = descricao[:m.start()].strip()
        descricao = ' '.join(descricao.split())
        if valor is None or valor <= 0:
            if descricao:
                avisos.append(f'Aba {nome_aba}, linha {lin}: "{descricao[:60]}" sem valor; não entrou.')
            continue
        dia = None
        m = _DIA_NO_TEXTO.search(descricao)
        if m:
            d = dia_no_periodo(ano, mes, int(m.group(1)), inicio_mes)
            if d and d.month == int(m.group(2)):
                dia = d.isoformat()
        tipo = 'haver' if 'HAVER' in norm(descricao).split() else 'evento'
        eventos.append({'descricao': descricao or 'Evento', 'valor': int((valor * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)),
                        'dia': dia, 'tipo': tipo, 'aba': nome_aba})
    return eventos, avisos
