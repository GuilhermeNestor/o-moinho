"""Tela Financeiro › Lucro: o que entrou menos o que foi pago no mês da empresa.

Entra: dinheiro, Pix e débito das vendas do mês, os eventos e o crédito das vendas do MÊS ANTERIOR (o cartão
de crédito cai na conta um mês depois). Sai: boletos marcados como pagos no mês (mesmo de compras de outro mês),
despesas à vista do mês, folha, extras e as taxas do cartão. Boleto em aberto não entra: aparece à parte.

Junto da conta vai a lista do que falta para confiar nela (`itens`): o que o programa verifica e o que só o dono sabe
(impostos, luz...), que ele marca como conferido (preferência `lucro_conferido`)."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
import json
import re

from moinho.boletos import antiga
from moinho.boletos.importar import _nomes_parecidos
from moinho.nucleo.banco import gravar_preferencia, inicio_mes, ler_preferencia
from moinho.rotas import get, post
from moinho.cadastro.classificador import PENDENTE
from moinho.telas import pessoal
from moinho.telas.base import sem_acento
from moinho.telas.boletos import A_PAGAR, _mes, _situacao_planilha, notas_sem_boleto
from moinho.telas.vendas import FORMAS, pendente as vendas_pendente
from moinho.vendas.comum_do_dia import Historico

TAXAS = ('debito', 'credito')
DIAS_DOBRO = 15
MAX_TAXA = 20
BR = '%d/%m/%Y'
PRIMEIRO_MES = '2026-11'      # antes disso o programa não tem os pagamentos: não serve de comparação
MESES_MEDIA = 12
TODOS = '*'                   # conferido que vale para todos os meses (taxa da maquininha)
IMPOSTOS = re.compile(r'\bsimples nacional\b|^simples$|^das$|\bdarf\b|\bimpostos?\b|\binss\b|\bfgts\b|receita federal')
CONTAS = {'luz': re.compile(r'\bluz\b|\benergia\b|\bcopel\b'), 'água': re.compile(r'\bsanepar\b|conta de agua|^agua$'),
          'gás': re.compile(r'liquigas|ultragaz|supergasbras|copagaz|nacional gas|gas de cozinha|botijao|^gas$'),
          'contador': re.compile(r'\bcontador\b|\bcontab')}


def _formas(c, ini, fim):
    r = c.execute(f'''SELECT {", ".join(f"COALESCE(SUM({f}),0) {f}" for f in FORMAS)}, COUNT(DISTINCT dia) dias,
                      MIN(dia) primeiro, MAX(dia) ultimo FROM vendas WHERE dia BETWEEN ? AND ?''', (ini, fim)).fetchone()
    return dict(r)


def _eventos(c, ini, fim):
    """Eventos com dia dentro do mês e os sem dia do mês importado (HAVER é a receber: não entra)."""
    return c.execute('''SELECT COALESCE(SUM(e.valor),0) FROM vendas_eventos e
                        JOIN vendas_importacao i ON i.periodo=e.periodo WHERE e.tipo='evento'
                        AND ((e.dia BETWEEN ? AND ?) OR (e.dia IS NULL AND i.inicio>=? AND i.fim<=?))''',
                     (ini, fim, ini, fim)).fetchone()[0]


def _boletos_pagos(c, mes, ini):
    """Boletos marcados como pagos no mês. O de compra tirada dos gastos não conta."""
    r = c.execute('''SELECT COUNT(*) n, COALESCE(SUM(b.valor_pago),0) total,
                     COALESCE(SUM(CASE WHEN p.day<? THEN b.valor_pago END),0) outros_meses
                     FROM boletos b LEFT JOIN purchases p ON p.id=b.purchase_id
                     WHERE b.situacao='pago' AND b.mes=? AND COALESCE(p.status,'')<>'excluded' ''', (ini, mes)).fetchone()
    return dict(r)


SEM_BOLETO = "NOT EXISTS(SELECT 1 FROM boletos b WHERE b.purchase_id=p.id AND b.situacao<>'cancelado')"


def _a_vista(c, ini, fim):
    """Compras do mês pagas na hora. Lançamento à mão sem forma de pagamento guardada vale como à vista."""
    r = c.execute(f'''SELECT COUNT(*) n, COALESCE(SUM(p.total),0) total FROM purchases p
                      LEFT JOIN boletos_notas n ON n.purchase_id=p.id
                      WHERE p.status='active' AND p.total>0 AND p.day BETWEEN ? AND ?
                      AND COALESCE(n.situacao,'avista') IN ('avista','dispensada') AND {SEM_BOLETO}''', (ini, fim)).fetchone()
    return dict(r)


def _sem_pagamento(c, ini, fim):
    """Compras do mês que não estão na conta nem como à vista nem como boleto (falta resolver em Boletos)."""
    avisadas = {n['id'] for n in notas_sem_boleto(c)}
    lista = c.execute(f'''SELECT p.id, p.total, n.situacao FROM purchases p JOIN boletos_notas n ON n.purchase_id=p.id
                          WHERE p.status='active' AND p.total>0 AND p.day BETWEEN ? AND ?
                          AND n.situacao IN ('sem_boleto','boleto') AND {SEM_BOLETO}''', (ini, fim)).fetchall()
    faltam = [p['total'] for p in lista if p['situacao'] == 'boleto' or p['id'] in avisadas]
    return {'n': len(faltam), 'total': sum(faltam)}


def _em_dobro(c, mes, ini, fim):
    """Conta só da planilha igual a uma despesa à vista do mês: pode ser a mesma, contada duas vezes."""
    contas = c.execute("""SELECT id, empresa, valor_pago valor, pago_em FROM boletos WHERE origem='planilha'
                          AND situacao='pago' AND mes=? ORDER BY pago_em, id""", (mes,)).fetchall()
    avista = [dict(p) for p in c.execute(f"""SELECT p.day, p.total, s.name FROM purchases p
        JOIN suppliers s ON s.id=p.supplier_id LEFT JOIN boletos_notas n ON n.purchase_id=p.id
        WHERE p.status='active' AND p.total>0 AND p.day BETWEEN ? AND ?
        AND COALESCE(n.situacao,'avista') IN ('avista','dispensada') AND {SEM_BOLETO}""", (ini, fim))]
    lista = []
    for r in contas:
        igual = next((p for p in avista if p['total'] == r['valor'] and _nomes_parecidos(p['name'], r['empresa'])
                      and abs(date.fromisoformat(p['day']) - date.fromisoformat(r['pago_em']))
                      <= timedelta(days=DIAS_DOBRO)), None)
        if igual:
            avista.remove(igual)
            lista.append(dict(r))
    return lista


def _na_fila(c, mes):
    """Notas emitidas no mês que ainda esperam a SEFAZ (o AAMM da emissão são os dígitos 3 a 6 da chave)."""
    return c.execute("SELECT COUNT(*) FROM fila_sefaz WHERE situacao='na_fila' AND substr(chave,3,4)=?",
                     (mes[2:4] + mes[5:],)).fetchone()[0]


def _taxas(c):
    """Percentuais gravados ('' = não informado)."""
    return {t: ler_preferencia(c, f'taxa_{t}', '') for t in TAXAS}


def _taxa(valor, percentual):
    return int((Decimal(valor) * Decimal(percentual or 0) / 100).quantize(Decimal(1), ROUND_HALF_UP))


def _conferidos(c):
    """{mês: [itens que o dono marcou como conferidos]}."""
    try:
        d = json.loads(ler_preferencia(c, 'lucro_conferido', '{}'))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _nomes_pagos(c, d):
    """Fornecedores, contas da planilha e itens digitados à mão no mês, sem acento, para procurar impostos e contas fixas."""
    nomes = c.execute("""SELECT s.name FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE p.status='active' AND p.day BETWEEN ? AND ?
        UNION SELECT i.description FROM items i JOIN purchases p ON p.id=i.purchase_id
              WHERE p.status='active' AND p.source='Manual' AND p.day BETWEEN ? AND ?
        UNION SELECT empresa FROM boletos WHERE situacao='pago' AND mes=?
        UNION SELECT descricao FROM boletos WHERE situacao='pago' AND mes=?""",
                      (d['inicio'], d['fim'], d['inicio'], d['fim'], d['mes'], d['mes']))
    return [sem_acento(n[0]).strip() for n in nomes if n[0]]


def _itens(c, d, planilha, velhas, hoje):
    """O que falta para o número ser confiável: [{id, texto, detalhe, tela, acao, pesa, pode, conferido}].
    pesa: muda bastante o lucro. pode: texto do botão que marca como conferido ('' = só resolvendo)."""
    ini, fim, v = d['inicio'], d['fim'], d['vendas']
    feitos = _conferidos(c)
    marcados = set(feitos.get(d['mes'], [])) | set(feitos.get(TODOS, []))
    lista = []

    def falta(ident, texto, tela='', acao='Abrir', detalhe='', pesa=True, pode=''):
        lista.append({'id': ident, 'texto': texto, 'detalhe': detalhe, 'tela': tela, 'acao': acao, 'pesa': pesa, 'pode': pode,
                      'conferido': bool(pode) and ident in marcados})
    if not v['dias']:
        falta('vendas', 'As vendas deste mês ainda não foram importadas.', 'leituras', 'Ver planilhas')
    elif v['ultimo'] < min(fim, hoje):
        falta('vendas', f'As vendas estão importadas só até {date.fromisoformat(v["ultimo"]).strftime(BR)}.', 'leituras', 'Ver planilhas')
    if not d['dias_anterior']:
        falta('credito', 'Faltam as vendas do mês anterior: o crédito que caiu na conta neste mês ficou de fora.', 'leituras', 'Ver planilhas')
    else:
        comeco, ultimo = pessoal.faixa(d['anterior'], inicio_mes(c))
        primeiro, ate = d['vendas_anterior']['primeiro'], d['vendas_anterior']['ultimo']
        if ate < min(ultimo, hoje) or date.fromisoformat(primeiro) - date.fromisoformat(comeco) > timedelta(days=2):
            falta('credito', f'As vendas do mês anterior estão incompletas (de {date.fromisoformat(primeiro).strftime(BR)} a '
                  f'{date.fromisoformat(ate).strftime(BR)}): o crédito deste mês pode estar menor.', 'leituras', 'Ver planilhas')
    if not d['saidas']['folha']:
        falta('folha', 'A folha de pagamento deste mês não foi lançada.', 'funcionarios', 'Lançar folha')
    primeira = d['primeira_compra']
    if d['sem_compras']:
        quando = f'só a partir de {date.fromisoformat(primeira).strftime(BR)}' if primeira else 'nenhuma até agora'
        falta('compras', f'As compras deste mês estão incompletas no programa ({quando}).', 'compras', 'Ver compras')
    elif primeira > pessoal.faixa(d['anterior'], inicio_mes(c))[0]:
        falta('anteriores', 'Podem faltar boletos de compras do mês anterior.', 'boletos', 'Abrir boletos',
              f'As compras só estão no programa desde {date.fromisoformat(primeira).strftime(BR)}. '
              'O que foi comprado antes e pago neste mês não aparece.', pode='Já conferi')
    nomes = _nomes_pagos(c, d)
    if not any(IMPOSTOS.search(n) for n in nomes):
        falta('impostos', 'Impostos (Simples)', 'lancar', 'Lançar', 'Nenhum lançamento encontrado neste mês.', pode='Não teve')
    contas = [k for k, busca in CONTAS.items() if not any(busca.search(n) for n in nomes)]
    if contas:
        texto = contas[0] if len(contas) == 1 else ', '.join(contas[:-1]) + ' e ' + contas[-1]
        falta('contas', texto[0].upper() + texto[1:], 'lancar', 'Lançar', 'Nenhum lançamento encontrado neste mês.', pode='Não teve')
    lidos = set(planilha['meses_lidos']) | {m for x in velhas for m in x['meses']}
    if planilha['planilha'] and d['mes'] not in lidos:
        falta('planilha', 'A planilha do financeiro não tem a aba deste mês. Se ele usava outra, traga os pagos dela em Boletos, '
              'no quadro "Planilhas antigas".', 'boletos', 'Abrir boletos', pesa=False, pode='Já conferi')
    if any(x['mudou'] and d['mes'] in x['meses'] for x in velhas):
        falta('antiga', 'A planilha antiga mudou depois que os pagos dela foram trazidos: clique em "Trazer de novo".', 'boletos', 'Abrir boletos')
    s = d['sem_pagamento']
    if s['n']:
        falta('sem_pagamento', f'{s["n"]} {"compra" if s["n"] == 1 else "compras"} do mês sem forma de pagamento: diga se foi à vista '
              'ou lance o boleto.', 'boletos', 'Resolver', pesa=False)
    for r in _em_dobro(c, d['mes'], ini, fim):
        valor = f'{r["valor"] / 100:.2f}'.replace('.', ',')
        falta(f'dobro-{r["id"]}', f'Pode estar em dobro: {r["empresa"]}, R$ {valor}, está na planilha e também lançada como despesa à vista.',
              'compras', 'Ver compras', pesa=False, pode='São duas mesmo')
    fila = _na_fila(c, d['mes'])
    if fila:
        falta('fila', f'{fila} {"nota deste mês ainda espera" if fila == 1 else "notas deste mês ainda esperam"} a consulta na '
              'SEFAZ e não entraram na conta.', 'lancar', 'Ver fila', pesa=False)
    if not any(d['taxas'].values()):
        falta('taxas', 'Taxa da maquininha', 'taxas', 'Informar', 'Não informada: nada foi descontado.', pesa=False, pode='Já vem descontada')
    return lista


def _conta(c, mes):
    """Entradas, saídas e resultado de um mês."""
    inicio = inicio_mes(c)
    ini, fim = pessoal.faixa(mes, inicio)
    anterior = pessoal._anterior(mes)  # pylint: disable=protected-access
    v, va = _formas(c, ini, fim), _formas(c, *pessoal.faixa(anterior, inicio))
    entradas = {'dinheiro': v['dinheiro'], 'pix': v['pix'], 'debito': v['debito'], 'eventos': _eventos(c, ini, fim),
                'credito': va['credito']}
    equipe, pagos, avista, taxas = pessoal.totais(c, ini, fim), _boletos_pagos(c, mes, ini), _a_vista(c, ini, fim), _taxas(c)
    saidas = {'boletos': pagos['total'], 'avista': avista['total'], 'folha': equipe.get(pessoal.FOLHA, 0),
              'extras': equipe.get(pessoal.EXTRAS, 0),
              'taxas': _taxa(v['debito'], taxas['debito']) + _taxa(va['credito'], taxas['credito'])}
    entrou, saiu = sum(entradas.values()), sum(saidas.values())
    primeira = c.execute("SELECT MIN(day) FROM purchases WHERE status='active'").fetchone()[0]
    return {'mes': mes, 'anterior': anterior, 'inicio': ini, 'fim': fim, 'entradas': entradas, 'saidas': saidas,
            'entrou': entrou, 'saiu': saiu, 'lucro': entrou - saiu,
            'margem': round((entrou - saiu) / entrou * 100, 1) if entrou else None,
            'boletos': pagos, 'avista': avista, 'taxas': taxas,
            'credito_do_mes': v['credito'], 'vendas': {'dias': v['dias'], 'ultimo': v['ultimo']},
            'dias_anterior': va['dias'], 'vendas_anterior': {'primeiro': va['primeiro'], 'ultimo': va['ultimo']},
            'sem_pagamento': _sem_pagamento(c, ini, fim), 'primeira_compra': primeira,
            'sem_compras': not primeira or primeira > ini}     # o programa ainda não tinha compras no começo do mês


def _ratear(valor, areas):
    """Divide um pagamento entre as áreas dos itens da compra; o resto do arredondamento fica na maior."""
    areas = {a: v for a, v in areas.items() if v > 0}
    soma = sum(areas.values())
    if not soma:
        return {PENDENTE: valor}
    partes = {a: valor * v // soma for a, v in areas.items()}
    partes[max(areas, key=areas.get)] += valor - sum(partes.values())
    return partes


def _pagamentos(c, d):
    """Cada boleto pago e cada compra à vista da conta: [{tipo, dia, nome, valor, areas}]. A soma é a mesma da conta."""
    lista = [dict(r) for r in c.execute("""SELECT 'boletos' tipo, b.pago_em dia, COALESCE(s.name, b.empresa) nome, b.valor_pago valor, b.purchase_id pid
        FROM boletos b LEFT JOIN purchases p ON p.id=b.purchase_id LEFT JOIN suppliers s ON s.id=p.supplier_id
        WHERE b.situacao='pago' AND b.mes=? AND COALESCE(p.status,'')<>'excluded' ORDER BY b.pago_em, b.id""", (d['mes'],))]
    lista += [dict(r) for r in c.execute(f"""SELECT 'avista' tipo, p.day dia, s.name nome, p.total valor, p.id pid FROM purchases p
        JOIN suppliers s ON s.id=p.supplier_id LEFT JOIN boletos_notas n ON n.purchase_id=p.id
        WHERE p.status='active' AND p.total>0 AND p.day BETWEEN ? AND ?
        AND COALESCE(n.situacao,'avista') IN ('avista','dispensada') AND {SEM_BOLETO} ORDER BY p.day, p.id""", (d['inicio'], d['fim']))]
    areas = defaultdict(lambda: defaultdict(int))
    for r in c.execute("""SELECT i.purchase_id pid, COALESCE(ia.area, pr.area, ?) area, i.total FROM items i
                          LEFT JOIN products pr ON pr.id=i.product_id LEFT JOIN item_area ia ON ia.item_id=i.id""", (PENDENTE,)):
        areas[r['pid']][r['area']] += r['total']
    for x in lista:
        x['areas'] = _ratear(x['valor'] or 0, areas.get(x.pop('pid'), {}))
    return lista


def _abertos(c, fim):
    return [dict(r) for r in c.execute(f"""SELECT COALESCE(s.name, b.empresa) nome, b.vencimento dia, b.valor FROM boletos b
        LEFT JOIN purchases p ON p.id=b.purchase_id LEFT JOIN suppliers s ON s.id=p.supplier_id
        WHERE {A_PAGAR} AND (b.vencimento IS NULL OR b.vencimento<=?) ORDER BY b.vencimento, b.id""", (fim,))]


def _fechado(d, itens, hoje):
    """O mês terminou e nada importante falta."""
    return hoje > d['fim'] and not any(x['pesa'] and not x['conferido'] for x in itens)


def _porcento(valor, media):
    return round((valor - media) / abs(media) * 100) if media else None


def _desempenho(c, d, itens, planilha, velhas, hoje):
    """Vendas comparadas com o comum dos mesmos dias da semana; lucro com a média dos meses anteriores já fechados."""
    historico = Historico(c)
    dias = [(historico.vendas[x], historico.normal(x)) for x in historico.vendas if d['inicio'] <= x <= d['fim']]
    dias = [(v, n) for v, n in dias if n]
    total, comum = sum(v for v, _ in dias), sum(n for _, n in dias)
    lucros, mes = [], d['anterior']
    while mes >= PRIMEIRO_MES and len(lucros) < MESES_MEDIA:
        outro = _conta(c, mes)
        if outro['entrou'] and _fechado(outro, _itens(c, outro, planilha, velhas, hoje), hoje):
            lucros.append(outro['lucro'])
        mes = outro['anterior']
    media = round(sum(lucros) / len(lucros)) if lucros else None
    fechado = _fechado(d, itens, hoje)
    return {'vendas': {'dias': len(dias), 'total': total, 'comum': comum, 'pct': _porcento(total, comum)},
            'lucro': {'meses': len(lucros), 'media': media, 'fechado': fechado,
                      'pct': _porcento(d['lucro'], media) if fechado and media else None}}


def lucro(c, q):
    """A conta do mês escolhido, com cada parte separada, o que falta conferir e o desempenho."""
    mes, hoje = _mes(c, q), date.today().isoformat()
    d = _conta(c, mes)
    aberto = _abertos(c, d['fim'])
    planilha, velhas = _situacao_planilha(c), antiga.situacao(c)
    itens = _itens(c, d, planilha, velhas, hoje)
    d['falta_pagar'] = {'n': len(aberto), 'total': sum(b['valor'] for b in aberto)}
    d['abertos'], d['pagamentos'], d['itens'], d['andamento'] = aberto, _pagamentos(c, d), itens, d['inicio'] <= hoje <= d['fim']
    d['pessoas'] = {'folha': c.execute("SELECT COUNT(*) FROM pessoal WHERE tipo='funcionarios' AND substr(dia,1,7)=?", (mes,)).fetchone()[0],
                    'extras': c.execute("SELECT COUNT(*) FROM pessoal WHERE tipo='extras' AND dia BETWEEN ? AND ?",
                                        (d['inicio'], d['fim'])).fetchone()[0]}
    d['desempenho'] = _desempenho(c, d, itens, planilha, velhas, hoje)
    d['reler'] = {'boletos': bool(planilha['planilha'] and planilha['pendente']),
                  'vendas': vendas_pendente(c)}
    return d


def conferir(c, o):
    """Marca (ou desmarca) um item da lista do que falta como conferido no mês."""
    mes, item, d = _mes(c, o), str(o.get('item') or ''), _conferidos(c)
    if not re.fullmatch(r'[a-z_]{1,20}(-\d{1,12})?', item):
        raise ValueError('Item inválido.')
    chave = TODOS if item == 'taxas' else mes
    marcados = [x for x in d.get(chave, []) if x != item] + ([item] if o.get('ok', True) else [])
    d[chave] = marcados
    gravar_preferencia(c, 'lucro_conferido', json.dumps({k: v for k, v in d.items() if v}))
    return {'ok': True}


def ver_taxas(c, q):  # pylint: disable=unused-argument
    """Taxas gravadas, para a tela Configurações."""
    return _taxas(c)


def salvar_taxas(c, o):
    """Taxas da maquininha em %, de 0 a 20. Vazio = o valor já cai descontado (ou não se sabe): nada é tirado."""
    novas = {}
    for t in TAXAS:
        s = str(o.get(t) or '').strip().rstrip('%').strip().replace(',', '.')
        if s and (not re.fullmatch(r'\d{1,2}(\.\d{1,2})?', s) or Decimal(s) > MAX_TAXA):
            raise ValueError(f'Informe a taxa em %, de 0 a {MAX_TAXA}. Por exemplo: 1,99.')
        novas[t] = s
    for t, s in novas.items():
        gravar_preferencia(c, f'taxa_{t}', s)
    return {'ok': True}


# ---------------------------------------------------------------- rotas
get('/api/lucro')(lucro)
get('/api/lucro/taxas')(ver_taxas)
post('/api/lucro/taxas')(salvar_taxas)
post('/api/lucro/conferir')(conferir)
