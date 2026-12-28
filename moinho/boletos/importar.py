"""Leva a planilha do financeiro para o banco e casa cada linha com o boleto da nota correspondente.

Ler de novo não duplica: o que veio da leitura anterior é desfeito e refeito, só nos meses das abas do arquivo
lido (apontar para a planilha do ano seguinte não apaga os pagos do ano anterior). O que foi pago direto no
programa (pago_por='app') só volta a ficar em aberto se já tinha sido levado para a planilha e o financeiro desfez lá.
"""
from collections import defaultdict
from datetime import date, datetime
import json
from pathlib import Path
import re

from moinho.boletos import planilha
from moinho.nucleo.banco import gravar_preferencia, ler_preferencia
from moinho.vendas import xlsx
from moinho.vendas.caixa import norm
from moinho.vendas.importar import assinatura

DIAS_PERTO = 10
# Palavras que quase todo fornecedor tem: não dizem que os nomes são da mesma empresa.
GENERICAS = frozenset('''LTDA EIRELI EPP CIA COM COMERCIO COMERCIAL DIST DISTRIBUIDORA DISTRIBUIDOR DISTRIBUICAO ATACADO
    ATACADISTA ALIMENTOS ALIMENTICIOS BEBIDAS IND INDUSTRIA INDUSTRIAL BRASIL PRODUTOS IMPORTACAO EXPORTACAO
    DAS DOS'''.split())


def _arquivo(caminho):
    if not str(caminho or '').strip():
        raise ValueError('Escolha em Configurações a planilha de boletos do financeiro.')
    p = Path(caminho)
    if not p.is_file():
        raise ValueError(f'A planilha de boletos não foi encontrada: {p}')
    if p.stat().st_size > xlsx.MAX_ARQUIVO:
        raise ValueError('O arquivo é grande demais para ser a planilha de boletos.')
    return p


_mesma_nota = planilha.mesma_nota


def _nomes_parecidos(a, b):
    na, nb = norm(a), norm(b)
    pa, pb = ({p[:4] for p in re.findall(r'[A-Z0-9]+', x) if len(p) >= 3 and p not in GENERICAS} for x in (na, nb))
    return bool(pa & pb) or bool(na) and na == nb


def _contradiz(a, b):
    """Os dois têm número de nota e um não é o outro (nem o fim dele)."""
    return bool(a and b) and not (_mesma_nota(a, b) or _mesma_nota(b, a))


def _distancia(r, b):
    if not r['vencimento'] or not b['vencimento']:
        return 999
    return abs((r['vencimento'] - date.fromisoformat(b['vencimento'])).days)


def _so_valor_e_data(linhas, boletos, casados, usados):
    """Último recurso, para o nome fantasia: um só candidato dos dois lados com o mesmo valor e vencimento."""
    def cabe(r, b):
        return r['valor'] == b['valor'] and _distancia(r, b) <= 1 and not _contradiz(r['nf'], b['nf'])
    sobram = [i for i in range(len(linhas)) if i not in casados]
    achados = {}
    for i in sobram:
        opcoes = [b for b in boletos if b['id'] not in usados and cabe(linhas[i], b)]
        opcoes = [b for b in opcoes if not b.get('morta')] or opcoes
        if len(opcoes) == 1 and sum(cabe(linhas[k], opcoes[0]) for k in sobram) == 1:
            achados[i] = opcoes[0]
    return achados


def casar(linhas, boletos, fracos=None):
    """{índice da linha: boleto}. Do critério mais seguro para o menos; cada boleto casa uma vez só.
    ``fracos`` recebe os índices ligados só pelo valor e vencimento, para a pessoa conferir."""
    por_valor = defaultdict(list)
    for b in boletos:
        por_valor[b['valor']].append(b)
    criterios = (
        (lambda r: por_valor[r['valor']], lambda r, b: _mesma_nota(r['nf'], b['nf'])),
        (lambda r: por_valor[r['valor']], lambda r, b: _distancia(r, b) <= DIAS_PERTO
            and _nomes_parecidos(r['empresa'], b['empresa'])),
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
                b = min(opcoes, key=lambda x, r=r: (x.get('morta', False), _distancia(r, x)))
                casados[i] = b
                usados.add(b['id'])
    for i, b in _so_valor_e_data(linhas, boletos, casados, usados).items():
        casados[i] = b
        if fracos is not None:
            fracos.append(i)
    return casados


def para_casar(c):
    """Boletos que podem estar na planilha, com os dados como estão lá quando há uma correção esperando.
    ``morta``: em aberto de compra cancelada ou excluída; só fica com a linha se não houver outro."""
    boletos = [dict(r) for r in c.execute('''SELECT b.*, COALESCE(e.acao,'') acao, COALESCE(e.antes,'') antes,
        (b.situacao='pendente' AND COALESCE(p.status,'active')<>'active' AND COALESCE(e.acao,'')<>'excluir') morta
        FROM boletos b LEFT JOIN boletos_envio e ON e.boleto_id=b.id LEFT JOIN purchases p ON p.id=b.purchase_id
        WHERE b.origem<>'planilha' AND (b.situacao<>'cancelado' OR e.acao='excluir')''')]
    return [{**b, **(json.loads(b['antes']) if b['antes'] else {})} for b in boletos]


def _anterior(c):
    try:
        return json.loads(ler_preferencia(c, 'boletos_leitura', '{}'))
    except ValueError:
        return {}


def _desfazer_leitura(c, meses, ids, tudo):
    """Apaga o que veio da planilha nos meses relidos (e os em aberto, que valem só os do arquivo de agora)."""
    onde = '1' if tudo else f'(mes IN ({",".join("?" * len(meses))}) OR id IN ({",".join("?" * len(ids))}))'
    valores = () if tudo else (*meses, *ids)
    c.execute(f"""DELETE FROM boletos WHERE origem='planilha' AND pago_por<>'antiga'
                  AND (situacao<>'pago' OR {onde})""", valores)     # a antiga fica (antiga.py)
    c.execute(f'''UPDATE boletos SET situacao='pendente', pago_em=NULL, mes=NULL, valor_pago=NULL, pago_por=''
                  WHERE pago_por='planilha' AND {onde}''', valores)
    c.execute("UPDATE boletos SET aba=''")


def _tirar_guardado(c, r):
    """A linha de um mês sem aba (paga antes da primeira) já veio de outra leitura: sai a antiga."""
    for x in c.execute("""SELECT id, empresa FROM boletos WHERE origem='planilha' AND pago_por='planilha' AND mes=?
                          AND valor=? AND vencimento IS ?""",
                       (r['mes'], r['valor'], r['vencimento'] and r['vencimento'].isoformat())).fetchall():
        if _nomes_parecidos(x['empresa'], r['empresa']):
            c.execute('DELETE FROM boletos WHERE id=?', (x['id'],))
            return


def importar(c, caminho, inicio_mes, hoje=None):  # pylint: disable=too-many-locals
    """Lê a planilha e atualiza os boletos. Devolve o resumo para a tela."""
    from moinho.boletos import antiga       # importado aqui: antiga usa este módulo
    p = _arquivo(caminho)
    marca = assinatura(p)
    try:
        abas = xlsx.ler(p)
        lida = planilha.interpretar(abas, p.stem, inicio_mes, hoje or date.today())
    except xlsx.PlanilhaInvalida as e:
        raise ValueError(f'{e}. Se ela estiver aberta no Excel, salve, feche e tente de novo.') from None
    if not lida['abas'] and not lida['em_branco']:
        raise ValueError('Não achei nenhuma aba de mês com as colunas VALOR, VENCIMENTO e STATUS nesta planilha.')
    agora = datetime.now().isoformat(timespec='seconds')
    antes = _anterior(c)
    meses = sorted(set(planilha.meses_das_abas(abas, p.stem).values()) | {a['mes'] for a in lida['abas']})
    # Em branco e sem ano: só limpa tudo se for o mesmo arquivo da última leitura.
    tudo = lida['em_branco'] and not meses and antes.get('caminho', str(p)) == str(p) and antes.get('arquivo') == p.name
    _desfazer_leitura(c, meses, antes.get('ids_fora', []) if antes.get('meses_abas') == meses else [], tudo)
    linhas, fracos, fora = lida['boletos'], [], []
    casados = casar(linhas, para_casar(c), fracos)
    for i, r in enumerate(linhas):
        b = casados.get(i)
        pago_em = r['pago_em'].isoformat() if r['pago_em'] else None
        if b is None:
            if r['pago'] and r['mes'] not in meses:
                _tirar_guardado(c, r)
            novo = c.execute('''INSERT INTO boletos(origem, empresa, descricao, nf, valor, vencimento, situacao, pago_em,
                         mes, valor_pago, pago_por, aba, criado) VALUES('planilha',?,?,?,?,?,?,?,?,?,?,?,?)''',
                             (r['empresa'], r['descricao'], r['nf'], r['valor'],
                              r['vencimento'] and r['vencimento'].isoformat(), 'pago' if r['pago'] else 'pendente',
                              pago_em, r['mes'] if r['pago'] else None, r['valor'] if r['pago'] else None,
                              'planilha' if r['pago'] else '', r['aba'], agora))
            if r['pago'] and r['mes'] not in meses:
                fora.append(novo.lastrowid)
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
            if r['mes'] not in meses:
                fora.append(b['id'])
    antiga.sem_repetir(c)
    # Pagos pelo programa ou pela planilha antiga: a data certa é a de lá,
    # então a data que não é do mês da aba não precisa de aviso.
    daqui = tuple(f'{linhas[i]["aba"]}, linha {linhas[i]["linha"]}, ' for i, b in casados.items()
                  if b['pago_por'] in ('app', 'antiga'))
    lida['avisos'] = [a for a in lida['avisos'] if not (a.startswith(daqui) and 'não combina com a aba' in a)]
    lida['avisos'] += [f'{linhas[i]["aba"]}, linha {linhas[i]["linha"]}, {linhas[i]["empresa"]}: ligado ao boleto de '
                       f'{casados[i]["empresa"]} só pelo valor e vencimento. Confira.' for i in fracos]
    lidos_antes = [] if tudo else antes.get('meses_lidos', [a['mes'] for a in antes.get('abas', [])])
    resumo = {'arquivo': p.name, 'caminho': str(p), 'assinatura': marca, 'quando': agora, 'abas': lida['abas'],
              'avisos': lida['avisos'], 'velhos': lida['velhos'], 'lidos': len(linhas), 'com_nota': len(casados),
              'meses_abas': meses, 'meses_lidos': sorted(set(lidos_antes) | set(meses)), 'ids_fora': fora}
    gravar_preferencia(c, 'boletos_leitura', json.dumps(resumo, ensure_ascii=False))
    return resumo


def leitura(c, caminho):
    """Última leitura e se precisa ler de novo (a planilha mudou ou chegou nota nova). Não grava nada."""
    r = _anterior(c)
    erro, pendente = '', False
    if caminho:
        try:
            nova = c.execute("SELECT MAX(criado) FROM boletos WHERE origem='nota'").fetchone()[0] or ''
            pendente = assinatura(_arquivo(caminho)) != r.get('assinatura') or nova > (r.get('quando') or '')
        except (ValueError, OSError) as e:
            erro = str(e)
    return {'planilha': caminho, 'pendente': pendente, 'erro': erro, 'quando': r.get('quando'),
            'abas': r.get('abas', []), 'avisos': r.get('avisos', []), 'velhos': r.get('velhos', []),
            'meses_lidos': r.get('meses_lidos', [a['mes'] for a in r.get('abas', [])]), 'lidos': r.get('lidos', 0),
            'com_nota': r.get('com_nota', 0)}
