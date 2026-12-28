"""Interpreta a planilha de boletos do financeiro (uma aba por mês da empresa). Não altera o arquivo.

Colunas: EMPRESA | PRODUTO | NOTA FISCAL | VALOR | VENCIMENTO | STATUS, achadas pelo cabeçalho (mudam entre
os meses). Também aceita a tabela PAGOS ao lado, na mesma aba. Regras:

* A aba é o mês em que o boleto foi PAGO (do dia de início ao dia anterior do mês seguinte), não o do
  vencimento. Pagamento feito um pouco depois da virada continua no mês da aba em que está.
* STATUS que começa com a palavra PAGO, PAGA, PAGOS, PAG ou PG é pago; "cancelado" é ignorado; o resto está a pagar
  ("pagar dia 25" e "pagamento agendado" também). "Pago parcial" fica em aberto, com aviso.
* A data vem do texto ("pago 07/12"). Data impossível para a aba vale só pelo número do dia, com aviso.
* Boleto em aberto repetido em outra aba conta uma vez só (mesma empresa, valor, vencimento e número da nota).
  Em aberto numa aba fechada há muito tempo vira aviso, não conta a pagar.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import re

from moinho.vendas.caixa import _data_serial, _indice, _linhas, MESES, dia_no_periodo, faixa, norm, periodo_do_dia

FOLGA = timedelta(days=10)       # pagamento logo antes ou depois da virada ainda é daquela aba
ABA_FECHADA = timedelta(days=45)
PERTO = timedelta(days=100)      # vencimento mais longe que isto do meio da aba é data digitada errada
PAGO = r'(PAGOS|PAGO|PAGA|PAG|PG)(?![A-Z])'     # a palavra, mesmo colada na data ("pago18/12")


def mesma_nota(digitada, nf):
    """'565' confere com '6012565': o financeiro às vezes anota só o fim do número."""
    return bool(digitada and nf) and (digitada == nf or (len(digitada) >= 3 and nf.endswith(digitada)))


def ler_valor(texto):
    """(centavos, exato). '1079.3', '1.079,30', '1,079,30' e '1090,17 desconto de 215' -> o primeiro número."""
    t = str(texto if texto is not None else '').replace('R$', '').strip()
    if re.fullmatch(r'\d+(\.\d+)?([eE]-?\d+)?', t):
        return int((Decimal(t) * 100).to_integral_value('ROUND_HALF_UP')), True
    m = re.match(r'\d[\d.,]*', t)
    if not m:
        return None, False
    s = m.group(0).rstrip('.,')
    decimais = re.search(r'[.,](\d{1,2})$', s)
    inteiro = re.sub(r'\D', '', s[:decimais.start()] if decimais else s)
    try:
        v = Decimal(f'{inteiro or 0}.{decimais.group(1) if decimais else 0}')
    except InvalidOperation:
        return None, False
    certo = bool(re.fullmatch(r'\d{1,3}(\.\d{3})*,\d{1,2}|\d+,\d{1,2}', t))
    return int((v * 100).to_integral_value('ROUND_HALF_UP')), certo


def _mes_da_aba(nome):
    """'DEZEMBRO-26' -> (12, 2026); 'MARÇO' -> (3, None); outra coisa -> (None, None)."""
    partes = re.findall(r'[A-Z]+|\d+', norm(nome))
    if not partes or partes[0] not in MESES:       # 'PAGOS JANEIRO' é cópia da aba do mês
        return None, None
    ano = next((int(p) for p in partes[1:] if re.fullmatch(r'20\d\d|\d\d', p)), None)
    return MESES[partes[0]], ano + 2000 if ano is not None and ano < 100 else ano


def _tabelas(linhas):
    """[(linha do cabeçalho, {campo: coluna}, colunas entre empresa e valor)]: a principal e, se houver, a de pagos."""
    cabecalhos = [n for n in sorted(linhas) if any(norm(v) == 'STATUS' for v in linhas[n].values())]
    if not cabecalhos:
        return []
    n = cabecalhos[-1]          # acima do último cabeçalho ficam só lembretes repetidos
    tabelas, inicio = [], 0
    for col in sorted(linhas[n], key=_indice):
        if norm(linhas[n][col]) != 'STATUS':
            continue
        bloco = {k: norm(v) for k, v in linhas[n].items() if inicio < _indice(k) <= _indice(col)}
        valor = next((k for k, v in bloco.items() if v == 'VALOR'), None)
        venc = next((k for k, v in bloco.items() if v.startswith('VENCIM')), None)
        empresa = next((k for k, v in bloco.items() if v == 'EMPRESA'), None if tabelas else 'A')
        if valor and venc and empresa:
            tabelas.append((n, {'empresa': empresa, 'valor': valor, 'vencimento': venc, 'status': col}))
        inicio = _indice(col)
    return tabelas


def _linhas_da_aba(cel):
    """Linhas de boleto da aba, ainda sem interpretar datas."""
    linhas, achadas = _linhas(cel), []
    for t, (cab, col) in enumerate(_tabelas(linhas)):
        for n in sorted(x for x in linhas if x > cab):
            lin = linhas[n]
            empresa = ' '.join(str(lin.get(col['empresa'], '')).split())
            if not empresa or norm(empresa) == 'TOTAL' or re.fullmatch(r'[\d.,]+', empresa):
                continue
            nf, descricao = '', []
            for k, v in lin.items():
                if _indice(col['empresa']) < _indice(k) < _indice(col['valor']):
                    if re.fullmatch(r'\d+(\.0+)?', str(v).strip()):
                        nf = str(int(float(v)))
                    else:
                        descricao.append(' '.join(str(v).split()))
            achadas.append({'linha': n, 'tabela': t, 'empresa': empresa[:120], 'nf': nf,
                            'descricao': ' '.join(d for d in descricao if d)[:120],
                            'valor': lin.get(col['valor']), 'vencimento': _data_serial(lin.get(col['vencimento'])),
                            'status': ' '.join(str(lin.get(col['status'], '')).split())})
    return achadas


def _anos(abas, nome_arquivo, titulos=None):
    """Ano de cada aba de mês, seguindo a ordem das abas (dezembro seguido de janeiro vira o ano)."""
    volta, anterior, desloca = 0, 0, {}
    for nome in abas:
        mes = _mes_da_aba(nome)[0]
        if mes <= anterior:
            volta += 1
        anterior, desloca[nome] = mes, volta
    fixos = [ano - desloca[n] for n in abas for ano in [_mes_da_aba(n)[1]] if ano]
    no_nome = re.search(r'20\d\d', nome_arquivo or '')
    votos = Counter(r['vencimento'].year - desloca[n] for n, linhas in abas.items() for r in linhas if r['vencimento'])
    if fixos:
        base = fixos[0]
    elif no_nome:
        base = int(no_nome.group(0))
    else:
        # Título copiado do ano passado fica para trás; já o mais novo que os vencimentos está certo: a aba JANEIRO
        # pode ter só boletos que venciam em dezembro.
        opcoes = [votos.most_common(1)[0][0]] if votos else []
        if titulos:
            opcoes.append(Counter(ano - desloca[n] for n, ano in titulos.items()).most_common(1)[0][0])
        if not opcoes:
            return {}
        base = max(opcoes)
    return {n: base + d for n, d in desloca.items()}


def _titulos(nomes, abas):
    """{aba: ano} pelo título da aba ('BOLETOS JANEIRO 2027')."""
    achados = {n: re.search(r'20\d\d', str(abas[n].get('A1', ''))) for n in nomes}
    return {n: int(m.group(0)) for n, m in achados.items() if m}


def meses_das_abas(abas, nome_arquivo):
    """{nome da aba: 'AAAA-MM'} de todas as abas de mês, mesmo as que ainda não têm boleto."""
    de_mes = {n: _linhas_da_aba(cel) for n, cel in abas.items() if _mes_da_aba(n)[0]}
    return {n: f'{ano}-{_mes_da_aba(n)[0]:02d}' for n, ano in _anos(de_mes, nome_arquivo, _titulos(de_mes, abas)).items()}


def _parcial(status):
    s = norm(status)
    return 'PARCIAL' in s and bool(re.search(r'\b' + PAGO, s))


def _pago(status):
    return bool(re.match(PAGO, norm(status))) and not _parcial(status)


def _data_pagamento(status, ano, mes, inicio_mes):
    """(date ou None, trocada?) a partir de 'pago 07/12' numa aba do mês (ano, mes)."""
    m = re.search(r'(\d{1,2})\s*/+\s*(\d{1,2})', status)
    if not m:
        return None, False
    ini, fim = faixa(ano, mes, inicio_mes)
    d, k = int(m.group(1)), int(m.group(2))
    for a in (ano, ano + 1):
        try:
            x = date(a, k, d)
        except ValueError:
            continue
        if ini - FOLGA <= x <= fim + FOLGA:
            return x, False
    return dia_no_periodo(ano, mes, d, inicio_mes) if 1 <= d <= 31 else None, True


def _pago_antes(status, ini, inicio_mes):
    """Data de um 'pago 28/12' anotado na primeira aba (JANEIRO), quando é do mês anterior, que não tem aba."""
    m = re.search(r'(\d{1,2})\s*/+\s*(\d{1,2})', status)
    if not m:
        return None
    antes = ini - timedelta(days=1)
    for ano in (ini.year, ini.year - 1):
        try:
            x = date(ano, int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
        if x < ini and mes_do_dia(x, inicio_mes) == mes_do_dia(antes, inicio_mes):
            return x
    return None


def _vencimento(venc, ini, fim):
    """Corrige só o ano quando a data está longe da aba e o ano vizinho a coloca no lugar."""
    meio = ini + (fim - ini) / 2
    if venc is None or abs(venc - meio) <= PERTO:
        return venc, False
    for a in (venc.year + 1, venc.year - 1):
        try:
            x = venc.replace(year=a)
        except ValueError:
            continue
        if abs(x - meio) <= PERTO:
            return x, True
    return venc, False


def _chave(r):
    return norm(r['empresa'])[:4], r['valor'], r['vencimento']


def _grupos(boletos):
    """Junta as linhas que podem ser o mesmo boleto. Números de nota diferentes separam; sem número, não."""
    por_chave = defaultdict(list)
    for r in boletos:
        por_chave[_chave(r)].append(r)
    for linhas in por_chave.values():
        notas = []
        for nf in sorted({r['nf'] for r in linhas if r['nf']}, key=lambda x: (-len(x), x)):
            if not any(mesma_nota(nf, n) for n in notas):
                notas.append(nf)
        if len(notas) < 2:
            yield linhas
            continue
        por_nota = defaultdict(list)
        for r in linhas:
            por_nota[next((n for n in notas if mesma_nota(r['nf'], n)), '')].append(r)
        yield from por_nota.values()


def interpretar(abas, nome_arquivo, inicio_mes, hoje):  # pylint: disable=too-many-locals,too-many-branches
    """{'boletos': [...], 'abas': [{aba, mes, pagos, abertos}], 'avisos': [...]}.
    Cada boleto: aba, linha, mes (AAAA-MM da aba; o anterior, se foi pago antes da primeira aba), empresa, descricao, nf,
    valor, vencimento, pago_em, pago."""
    avisos, brutas = [], {}
    for nome, cel in abas.items():
        if _mes_da_aba(nome)[0]:
            linhas = _linhas_da_aba(cel)
            if linhas:
                brutas[nome] = linhas
        elif cel and not norm(nome).startswith('PAGOS'):
            avisos.append(f'Aba "{nome}": não tem nome de mês e não foi lida.')
    # Planilha nova: as abas e as colunas estão certas, só não há boleto digitado ainda.
    em_branco = not brutas and any(_mes_da_aba(n)[0] and _tabelas(_linhas(cel)) for n, cel in abas.items())
    if em_branco:
        avisos.append('A planilha está em branco: as abas foram reconhecidas, mas ainda não há boleto nelas.')
    anos = _anos(brutas, nome_arquivo, _titulos(brutas, abas))
    boletos, resumo, vistos_mes = [], [], set()
    primeira = min(meses_das_abas(abas, nome_arquivo).values(), default='')
    for nome, linhas in brutas.items():
        if nome not in anos:
            avisos.append(f'Aba "{nome}": não deu para saber o ano (sem vencimentos).')
            continue
        ano, mes = anos[nome], _mes_da_aba(nome)[0]
        ini, fim = faixa(ano, mes, inicio_mes)
        if (ano, mes) in vistos_mes:
            avisos.append(f'Aba "{nome}": o mês {mes:02d}/{ano} aparece em mais de uma aba.')
        vistos_mes.add((ano, mes))
        lidos, sem_data = [], 0
        for r in linhas:
            onde = f'{nome}, linha {r["linha"]}, {r["empresa"]}'
            if norm(r['status']).startswith('CANC'):
                continue
            digitado = r['valor']
            r['valor'], exato = ler_valor(digitado)
            if not r['valor']:
                if digitado not in (None, '') or _pago(r['status']):
                    avisos.append(f'{onde}: sem valor que dê para ler; não entrou.')
                continue
            if not exato:
                avisos.append(f'{onde}: valor "{digitado}" lido como {r["valor"] / 100:.2f}'.replace('.', ',') + '. Confira.')
            antes = r['vencimento']
            r['vencimento'], trocado = _vencimento(antes, ini, fim)
            if trocado and hoje - fim <= ABA_FECHADA:
                avisos.append(f'{onde}: vencimento {antes:%d/%m/%Y} lido como {r["vencimento"]:%d/%m/%Y} (ano trocado).')
            r.update(aba=nome, mes=f'{ano}-{mes:02d}', pago=_pago(r['status']), pago_em=None)
            if _parcial(r['status']):
                avisos.append(f'{onde}: "{r["status"]}" é pagamento parcial; continua em aberto pelo valor inteiro. '
                              'Confira quanto falta.')
            if r['pago']:
                errada, r['pago_em'] = False, _pago_antes(r['status'], ini, inicio_mes) if r['mes'] == primeira else None
                if r['pago_em']:
                    r['mes'] = mes_do_dia(r['pago_em'], inicio_mes)
                else:
                    r['pago_em'], errada = _data_pagamento(r['status'], ano, mes, inicio_mes)
                if errada and r['pago_em']:
                    avisos.append(f'{onde}: "{r["status"]}" não combina com a aba; valeu {r["pago_em"]:%d/%m/%Y}.')
                if r['pago_em'] is None:
                    sem_data += 1
                    r['pago_em'] = max(ini, min(r['vencimento'] or fim, fim, max(ini, hoje)))
            lidos.append(r)
        if sem_data:
            avisos.append(f'Aba "{nome}": {sem_data} pago(s) sem a data do pagamento; foi usado o vencimento.')
        # Tabela PAGOS feita por fórmula repete o que está pago na principal: conta uma vez só.
        na_principal = Counter((*_chave(r), r['nf']) for r in lidos if r['tabela'] == 0 and r['pago'])
        unicos = []
        for r in lidos:
            if r['tabela'] and na_principal[(*_chave(r), r['nf'])] > 0:
                na_principal[(*_chave(r), r['nf'])] -= 1
                continue
            unicos.append(r)
        boletos += unicos
        resumo.append({'aba': nome, 'mes': f'{ano}-{mes:02d}', 'pagos': sum(1 for r in unicos if r['pago']),
                       'total_pago': sum(r['valor'] for r in unicos if r['pago']),
                       'abertos': sum(1 for r in unicos if not r['pago']), 'fim': fim.isoformat()})
    ficam, velhos = _abertos_uma_vez(boletos, resumo, avisos, hoje)
    return {'boletos': ficam, 'abas': resumo, 'avisos': avisos, 'em_branco': em_branco, 'velhos': velhos}


def _abertos_uma_vez(boletos, resumo, avisos, hoje):
    """Tira o boleto em aberto que aparece de novo (pago ou em aba seguinte) e o de aba fechada há muito tempo.
    Cada pago desconta um só: o total de boletos iguais é o que a aba mais cheia mostra (ou o total de pagos).
    Devolve (boletos que ficam, [{aba, n, total, nomes}] dos antigos sem marcação)."""
    meses = {a['aba']: a['mes'] for a in resumo}
    fins = {a['aba']: date.fromisoformat(a['fim']) for a in resumo}
    fora, velhos = set(), defaultdict(list)
    for grupo in _grupos(boletos):
        abertos = [r for r in grupo if not r['pago']]
        if not abertos:
            continue
        pagos = len(grupo) - len(abertos)
        faltam = max(pagos, *Counter(r['aba'] for r in grupo).values()) - pagos
        ultima = max((r['aba'] for r in abertos), key=meses.get)
        ficam = [r for r in abertos if r['aba'] == ultima][:faltam]
        if hoje - fins[ultima] > ABA_FECHADA:
            velhos[ultima] += ficam
            ficam = []
        fora.update(id(r) for r in abertos if all(r is not f for f in ficam))
    antigos = []
    for aba, linhas in velhos.items():
        if not linhas:
            continue
        avisos.append(f'Aba "{aba}": {len(linhas)} boleto(s) antigo(s) sem marcação de pago; não entraram em A pagar.')
        antigos.append({'aba': aba, 'n': len(linhas), 'total': sum(r['valor'] for r in linhas),
                        'nomes': [r['empresa'] for r in linhas][:8]})
    return [r for r in boletos if id(r) not in fora], antigos


def mes_do_dia(d, inicio_mes):
    """'AAAA-MM' do mês da empresa que contém o dia (date)."""
    ano, mes = periodo_do_dia(d, inicio_mes)
    return f'{ano}-{mes:02d}'
