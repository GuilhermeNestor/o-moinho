"""Leva a planilha do financeiro para o banco e casa cada linha com o boleto da nota correspondente.

Ler de novo não duplica: o que veio da leitura anterior é desfeito e refeito. O que foi pago direto no
programa (pago_por='app') só volta a ficar em aberto se já tinha sido levado para a planilha e o financeiro desfez lá.
"""
from collections import defaultdict
from datetime import date, datetime
import json
from pathlib import Path

from moinho.boletos import planilha
from moinho.nucleo.banco import gravar_preferencia, ler_preferencia
from moinho.vendas import xlsx
from moinho.vendas.caixa import norm
from moinho.vendas.importar import assinatura

DIAS_PERTO = 10


def _arquivo(caminho):
    if not str(caminho or '').strip():
        raise ValueError('Escolha em Configurações a planilha de boletos do financeiro.')
    p = Path(caminho)
    if not p.is_file():
        raise ValueError(f'A planilha de boletos não foi encontrada: {p}')
    if p.stat().st_size > xlsx.MAX_ARQUIVO:
        raise ValueError('O arquivo é grande demais para ser a planilha de boletos.')
    return p


def _mesma_nota(digitada, nf):
    """'565' confere com '6012565': o financeiro às vezes anota só o fim do número."""
    return bool(digitada and nf) and (digitada == nf or (len(digitada) >= 3 and nf.endswith(digitada)))


def _nomes_parecidos(a, b):
    pa, pb = ({p[:4] for p in norm(x).replace('/', ' ').split() if len(p) >= 3} for x in (a, b))
    return bool(pa & pb)


def _distancia(r, b):
    if not r['vencimento'] or not b['vencimento']:
        return 999
    return abs((r['vencimento'] - date.fromisoformat(b['vencimento'])).days)


def casar(linhas, boletos):
    """{índice da linha: boleto}. Do critério mais seguro para o menos; cada boleto casa uma vez só."""
    por_valor = defaultdict(list)
    for b in boletos:
        por_valor[b['valor']].append(b)
    criterios = (
        (lambda r: por_valor[r['valor']], lambda r, b: _mesma_nota(r['nf'], b['nf'])),
        (lambda r: por_valor[r['valor']], lambda r, b: _distancia(r, b) <= DIAS_PERTO
            and (_nomes_parecidos(r['empresa'], b['empresa']) or _distancia(r, b) <= 1)),
        # mesmo número com valor um pouco diferente: taxa do boleto (até 2%); com nome parecido, desconto ou juros
        (lambda r: boletos, lambda r, b: len(r['nf']) >= 4 and r['nf'] == b['nf']
            and abs(r['valor'] - b['valor']) * (5 if _nomes_parecidos(r['empresa'], b['empresa']) else 50) <= b['valor']),
        (lambda r: por_valor[r['valor']], lambda r, b: not r['vencimento'] and not r['nf']
            and _nomes_parecidos(r['empresa'], b['empresa'])
            and (not r['pago_em'] or not b['vencimento']
                 or abs((r['pago_em'] - date.fromisoformat(b['vencimento'])).days) <= 40)),
    )
    casados, usados = {}, set()
    for candidatos, combina in criterios:
        for i, r in enumerate(linhas):
            if i in casados:
                continue
            opcoes = [b for b in candidatos(r) if b['id'] not in usados and combina(r, b)]
            if opcoes:
                b = min(opcoes, key=lambda x, r=r: _distancia(r, x))
                casados[i] = b
                usados.add(b['id'])
    return casados


def para_casar(c):
    """Boletos que podem estar na planilha, com os dados como estão lá quando há uma correção esperando."""
    boletos = [dict(r) for r in c.execute('''SELECT b.*, COALESCE(e.acao,'') acao, COALESCE(e.antes,'') antes
        FROM boletos b LEFT JOIN boletos_envio e ON e.boleto_id=b.id
        WHERE b.origem<>'planilha' AND (b.situacao<>'cancelado' OR e.acao='excluir')''')]
    return [{**b, **(json.loads(b['antes']) if b['antes'] else {})} for b in boletos]


def importar(c, caminho, inicio_mes, hoje=None):
    """Lê a planilha e atualiza os boletos. Devolve o resumo para a tela."""
    p = _arquivo(caminho)
    marca = assinatura(p)
    try:
        lida = planilha.interpretar(xlsx.ler(p), p.stem, inicio_mes, hoje or date.today())
    except xlsx.PlanilhaInvalida as e:
        raise ValueError(f'{e}. Se ela estiver aberta no Excel, salve, feche e tente de novo.') from None
    if not lida['abas'] and not lida['em_branco']:
        raise ValueError('Não achei nenhuma aba de mês com as colunas VALOR, VENCIMENTO e STATUS nesta planilha.')
    agora = datetime.now().isoformat(timespec='seconds')
    c.execute("DELETE FROM boletos WHERE origem='planilha' AND pago_por<>'antiga'")    # a antiga fica (antiga.py)
    c.execute('''UPDATE boletos SET situacao='pendente', pago_em=NULL, mes=NULL, valor_pago=NULL, pago_por=''
                 WHERE pago_por='planilha' ''')
    c.execute("UPDATE boletos SET aba=''")
    linhas = lida['boletos']
    casados = casar(linhas, para_casar(c))
    for i, r in enumerate(linhas):
        b = casados.get(i)
        pago_em = r['pago_em'].isoformat() if r['pago_em'] else None
        if b is None:
            c.execute('''INSERT INTO boletos(origem, empresa, descricao, nf, valor, vencimento, situacao, pago_em, mes,
                         valor_pago, pago_por, aba, criado) VALUES('planilha',?,?,?,?,?,?,?,?,?,?,?,?)''',
                      (r['empresa'], r['descricao'], r['nf'], r['valor'], r['vencimento'] and r['vencimento'].isoformat(),
                       'pago' if r['pago'] else 'pendente', pago_em, r['mes'] if r['pago'] else None,
                       r['valor'] if r['pago'] else None, 'planilha' if r['pago'] else '', r['aba'], agora))
            continue
        c.execute('UPDATE boletos SET aba=? WHERE id=?', (r['aba'], b['id']))
        if b['acao'] not in ('', 'ok', 'lancar'):
            continue                    # o que foi feito no programa ainda não chegou à planilha
        if not r['pago'] and b['pago_por'] == 'app' and b['acao'] == 'ok':
            c.execute('''UPDATE boletos SET situacao='pendente', pago_em=NULL, mes=NULL, valor_pago=NULL, pago_por=''
                         WHERE id=?''', (b['id'],))
        if r['pago'] and b['pago_por'] not in ('app', 'antiga'):     # estes já têm a data certa
            c.execute('''UPDATE boletos SET situacao='pago', pago_em=?, mes=?, valor_pago=?, pago_por='planilha'
                         WHERE id=?''', (pago_em, r['mes'], r['valor'], b['id']))
    # Pagos pelo programa ou pela planilha antiga: a data certa é a de lá,
    # então a data que não é do mês da aba não precisa de aviso.
    daqui = tuple(f'{linhas[i]["aba"]}, linha {linhas[i]["linha"]}, ' for i, b in casados.items()
                  if b['pago_por'] in ('app', 'antiga'))
    lida['avisos'] = [a for a in lida['avisos'] if not (a.startswith(daqui) and 'não combina com a aba' in a)]
    resumo = {'arquivo': p.name, 'assinatura': marca, 'quando': agora, 'abas': lida['abas'], 'avisos': lida['avisos'],
              'lidos': len(linhas), 'com_nota': len(casados)}
    gravar_preferencia(c, 'boletos_leitura', json.dumps(resumo, ensure_ascii=False))
    return resumo


def leitura(c, caminho):
    """Última leitura e se precisa ler de novo (a planilha mudou ou chegou nota nova). Não grava nada."""
    try:
        r = json.loads(ler_preferencia(c, 'boletos_leitura', '{}'))
    except ValueError:
        r = {}
    erro, pendente = '', False
    if caminho:
        try:
            nova = c.execute("SELECT MAX(criado) FROM boletos WHERE origem='nota'").fetchone()[0] or ''
            pendente = assinatura(_arquivo(caminho)) != r.get('assinatura') or nova > (r.get('quando') or '')
        except (ValueError, OSError) as e:
            erro = str(e)
    return {'planilha': caminho, 'pendente': pendente, 'erro': erro, 'quando': r.get('quando'),
            'abas': r.get('abas', []), 'avisos': r.get('avisos', []), 'lidos': r.get('lidos', 0),
            'com_nota': r.get('com_nota', 0)}
