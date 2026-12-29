"""Tela Financeiro › Lucro: o que entrou menos o que foi pago no mês da empresa.

Entra: dinheiro, Pix e débito das vendas do mês, os eventos e o crédito das vendas do MÊS ANTERIOR (o cartão
de crédito cai na conta um mês depois). Sai: boletos marcados como pagos no mês (mesmo de compras de outro mês),
despesas à vista do mês, folha, extras e as taxas do cartão. Boleto em aberto não entra: aparece à parte."""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
import re

from moinho.boletos import antiga
from moinho.boletos.importar import _nomes_parecidos
from moinho.nucleo.banco import gravar_preferencia, inicio_mes, ler_preferencia
from moinho.rotas import get, post
from moinho.telas import pessoal
from moinho.telas.boletos import A_PAGAR, _mes, _situacao_planilha, notas_sem_boleto
from moinho.telas.vendas import FORMAS, gastos_do_periodo, pendente as vendas_pendente

TAXAS = ('debito', 'credito')
DIAS_DOBRO = 15
MAX_TAXA = 20
BR = '%d/%m/%Y'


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
    contas = c.execute("""SELECT empresa, valor_pago valor, pago_em FROM boletos WHERE origem='planilha'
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


def _avisos(c, d, planilha, hoje):
    """O que falta para o número ser confiável: [{texto, tela}]."""
    ini, fim, v = d['inicio'], d['fim'], d['vendas']
    lista = []

    def avisar(texto, tela=''):
        lista.append({'texto': texto, 'tela': tela})
    if hoje <= fim:
        avisar(f'O mês ainda não terminou: vai até {date.fromisoformat(fim).strftime(BR)}.')
    if not v['dias']:
        avisar('As vendas deste mês ainda não foram importadas.', 'vendas')
    elif v['ultimo'] < min(fim, hoje):
        avisar(f'As vendas estão importadas só até {date.fromisoformat(v["ultimo"]).strftime(BR)}.', 'vendas')
    if not d['dias_anterior']:
        avisar('Faltam as vendas do mês anterior: o crédito que caiu na conta neste mês ficou de fora.', 'vendas')
    else:
        comeco, ultimo = pessoal.faixa(d['anterior'], inicio_mes(c))
        primeiro, ate = d['vendas_anterior']['primeiro'], d['vendas_anterior']['ultimo']
        if ate < min(ultimo, hoje) or date.fromisoformat(primeiro) - date.fromisoformat(comeco) > timedelta(days=2):
            avisar(f'As vendas do mês anterior estão incompletas (de {date.fromisoformat(primeiro).strftime(BR)} a '
                   f'{date.fromisoformat(ate).strftime(BR)}): o crédito deste mês pode estar menor.', 'vendas')
    if not d['saidas']['folha']:
        avisar('A folha de pagamento deste mês não foi lançada.', 'funcionarios')
    primeira = c.execute("SELECT MIN(day) FROM purchases WHERE status='active'").fetchone()[0]
    if not primeira or primeira > ini:
        quando = f'só a partir de {date.fromisoformat(primeira).strftime(BR)}' if primeira else 'nenhuma até agora'
        avisar(f'As compras deste mês estão incompletas no programa ({quando}).', 'compras')
    velhas = antiga.situacao(c)
    lidos = set(planilha['meses_lidos']) | {m for v in velhas for m in v['meses']}
    if planilha['planilha'] and d['mes'] not in lidos:
        avisar('A planilha do financeiro não tem a aba deste mês. Se ele usava outra, traga os pagos dela em Boletos, '
               'no quadro "Planilhas antigas".', 'boletos')
    if any(v['mudou'] and d['mes'] in v['meses'] for v in velhas):
        avisar('A planilha antiga mudou depois que os pagos dela foram trazidos: clique em "Trazer de novo".', 'boletos')
    s = d['sem_pagamento']
    if s['n']:
        avisar(f'{s["n"]} {"compra" if s["n"] == 1 else "compras"} do mês sem forma de pagamento: diga se foi à vista '
               'ou lance o boleto.', 'boletos')
    for r in _em_dobro(c, d['mes'], ini, fim):
        valor = f'{r["valor"] / 100:.2f}'.replace('.', ',')
        avisar(f'Pode estar em dobro: {r["empresa"]}, R$ {valor}, está na planilha e também lançada como despesa à vista.',
               'compras')
    fila = _na_fila(c, d['mes'])
    if fila:
        avisar(f'{fila} {"nota deste mês ainda espera" if fila == 1 else "notas deste mês ainda esperam"} a consulta na '
               'SEFAZ e não entraram na conta.', 'lancar')
    return lista


def lucro(c, q):
    """A conta do mês escolhido, com cada parte separada."""
    mes, inicio, hoje = _mes(c, q), inicio_mes(c), date.today().isoformat()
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
    aberto = c.execute(f'''SELECT COUNT(*) n, COALESCE(SUM(b.valor),0) total FROM boletos b
                           LEFT JOIN purchases p ON p.id=b.purchase_id
                           WHERE {A_PAGAR} AND (b.vencimento IS NULL OR b.vencimento<=?)''', (fim,)).fetchone()
    d = {'mes': mes, 'anterior': anterior, 'inicio': ini, 'fim': fim, 'entradas': entradas, 'saidas': saidas,
         'entrou': entrou, 'saiu': saiu, 'lucro': entrou - saiu,
         'margem': round((entrou - saiu) / entrou * 100, 1) if entrou else None,
         'boletos': pagos, 'avista': avista, 'falta_pagar': dict(aberto), 'taxas': taxas,
         'credito_do_mes': v['credito'], 'vendas': {'dias': v['dias'], 'ultimo': v['ultimo']},
         'dias_anterior': va['dias'], 'vendas_anterior': {'primeiro': va['primeiro'], 'ultimo': va['ultimo']},
         'sem_pagamento': _sem_pagamento(c, ini, fim),
         'sobre_vendas': gastos_do_periodo(c, ini, fim, sum(v[f] for f in FORMAS) + entradas['eventos'])}
    planilha = _situacao_planilha(c)
    d['reler'] = {'boletos': bool(planilha['planilha'] and planilha['pendente']),
                  'vendas': vendas_pendente(c)}
    d['avisos'] = _avisos(c, d, planilha, hoje)
    return d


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
post('/api/lucro/taxas')(salvar_taxas)
