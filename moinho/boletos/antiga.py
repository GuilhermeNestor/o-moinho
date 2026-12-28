"""Traz os boletos PAGOS de uma planilha antiga do financeiro (ex.: a de 2026), sem trocar a planilha em uso.

O arquivo é só lido. Serve para o lucro dos meses em que o financeiro ainda usava a outra planilha. Linha que é de um
boleto do programa marca esse boleto como pago (se ainda estava em aberto); o resto entra como conta paga só na
planilha (origem='planilha', pago_por='antiga'). Podem ser várias (2026, 2027...): trazer de novo ou tirar mexe só
nos pagos daquele arquivo. A conta que também está na planilha em uso fica escondida (situacao='cancelado'); a
comparação é refeita a cada leitura.
"""
from datetime import date, datetime, timedelta
import json
import re

from moinho.boletos import enviar, planilha
from moinho.boletos.importar import _arquivo, _contradiz, _nomes_parecidos, casar, para_casar
from moinho.nucleo.banco import gravar_preferencia, inicio_mes, ler_preferencia
from moinho.vendas import xlsx
from moinho.vendas.importar import assinatura

CHAVE = 'boletos_antiga'
DIAS_REPETIDA = 15


def _guardadas(c):
    """[uma por arquivo trazido]. Versões anteriores guardavam uma só, sem a lista de ids."""
    try:
        r = json.loads(ler_preferencia(c, CHAVE, '') or '{}')
    except ValueError:
        return []
    lista = [r] if 'arquivo' in r else r.get('arquivos', [])
    conhecidos = {i for e in lista for i in e.get('ids', [])}
    for e in lista:
        if 'ids' not in e:
            e['ids'] = [x[0] for x in c.execute("SELECT id FROM boletos WHERE pago_por='antiga' ORDER BY id")
                        if x[0] not in conhecidos]
    return lista


def _gravar(c, lista):
    gravar_preferencia(c, CHAVE, json.dumps({'arquivos': lista}, ensure_ascii=False) if lista else '')


def _so_na_planilha(c, ids):
    """Contas deste arquivo que não são boletos do programa e não estão escondidas."""
    marcas = ",".join("?" * len(ids))
    r = c.execute(f"""SELECT COUNT(*) n, COALESCE(SUM(valor_pago),0) total FROM boletos WHERE id IN ({marcas})
                      AND origem='planilha' AND pago_por='antiga' AND situacao='pago'""", ids).fetchone()
    return {'n': r['n'], 'total': r['total']}


def _mesma_conta(a, b):
    """Mesma linha em duas planilhas: valor, vencimento (sem ele, o mês), nome parecido e nota que não contradiz."""
    return (a['valor'] == b['valor'] and a['vencimento'] == b['vencimento']
            and bool(a['vencimento'] or (a['mes'] and a['mes'] == b['mes']))
            and _nomes_parecidos(a['empresa'], b['empresa']) and not _contradiz(a['nf'], b['nf']))


def sem_repetir(c):
    """Esconde a conta trazida que também está na planilha em uso (ou em outro arquivo trazido antes).
    Desfaz e refaz a cada vez: se a linha sair da outra planilha, a conta volta."""
    c.execute("""UPDATE boletos SET situacao='pago', valor_pago=valor
                 WHERE origem='planilha' AND pago_por='antiga' AND situacao='cancelado'""")
    outras = [dict(r) for r in c.execute("SELECT * FROM boletos WHERE origem='planilha' AND pago_por<>'antiga'")]
    for e in _guardadas(c):
        minhas = []
        for i in e['ids']:
            r = c.execute("SELECT * FROM boletos WHERE id=? AND origem='planilha' AND pago_por='antiga'", (i,)).fetchone()
            if not r:
                continue
            igual = next((x for x in outras if _mesma_conta(x, r)), None)
            if igual:
                outras.remove(igual)
                c.execute("UPDATE boletos SET situacao='cancelado', valor_pago=NULL WHERE id=?", (i,))
            else:
                minhas.append(dict(r))
        outras += minhas


def situacao(c):
    """O que foi trazido: [{arquivo, desde, meses, n, total, ligados, repetidas, quando, mudou}]. Não grava nada."""
    lista = _guardadas(c)
    for e in lista:
        e.update(_so_na_planilha(c, e.pop('ids')))
        try:
            e['mudou'] = assinatura(_arquivo(e['arquivo'])) != e.pop('assinatura', None)
        except (ValueError, OSError):
            e['mudou'] = False          # o arquivo saiu do lugar: o que foi trazido continua valendo
    return lista


def tirar(c, arquivo=None):
    """Desfaz o que foi trazido de um arquivo (ou de todos)."""
    lista = _guardadas(c)
    saem = [e for e in lista if not arquivo or e['arquivo'] == arquivo]
    for i in [i for e in saem for i in e['ids']]:
        b = c.execute("SELECT origem, aba FROM boletos WHERE id=? AND pago_por='antiga'", (i,)).fetchone()
        if not b:
            continue
        if b['origem'] == 'planilha':
            c.execute('DELETE FROM boletos WHERE id=?', (i,))
            continue
        c.execute("""UPDATE boletos SET situacao='pendente', pago_em=NULL, mes=NULL, valor_pago=NULL, pago_por=''
                     WHERE id=?""", (i,))
        if b['aba']:
            enviar.pedir(c, i, 'gravar')
    _gravar(c, [e for e in lista if e not in saem])
    sem_repetir(c)


def _repetidas(c, novas):
    """Contas que parecem já estar lançadas à mão como à vista: a pessoa confere e tira uma das duas."""
    avista = c.execute("""SELECT p.day, p.total, s.name FROM purchases p JOIN suppliers s ON s.id=p.supplier_id
                          LEFT JOIN boletos_notas n ON n.purchase_id=p.id WHERE p.status='active'
                          AND COALESCE(n.situacao,'avista') IN ('avista','dispensada')""").fetchall()
    lista = []
    for r in novas:
        perto = [(r['pago_em'] + timedelta(days=k)).isoformat() for k in (-DIAS_REPETIDA, DIAS_REPETIDA)]
        if any(p['total'] == r['valor'] and perto[0] <= p['day'] <= perto[1] and _nomes_parecidos(p['name'], r['empresa'])
               for p in avista):
            lista.append({'empresa': r['empresa'], 'valor': r['valor'], 'pago_em': r['pago_em'].isoformat()})
    return lista


def trazer(c, caminho, desde, hoje=None):
    """Lê a planilha antiga e guarda os pagos de ``desde`` (AAAA-MM) em diante."""
    if not re.fullmatch(r'[1-9]\d{3}-(0[1-9]|1[0-2])', str(desde or '')):
        raise ValueError('Escolha a partir de que mês trazer.')
    p = _arquivo(caminho)
    atual = ler_preferencia(c, 'boletos_planilha', '')
    if atual and p.resolve() == _caminho(atual):
        raise ValueError('Esta já é a planilha em uso: o programa lê ela sozinho.')
    marca = assinatura(p)
    try:
        lida = planilha.interpretar(xlsx.ler(p), p.stem, inicio_mes(c), hoje or date.today())
    except xlsx.PlanilhaInvalida as e:
        raise ValueError(f'{e}. Se ela estiver aberta no Excel, salve, feche e tente de novo.') from None
    linhas = [r for r in lida['boletos'] if r['pago'] and r['mes'] >= desde]
    if not linhas:
        raise ValueError('Não achei boletos pagos a partir desse mês nesta planilha.')
    for e in _guardadas(c):
        if _caminho(e['arquivo']) == p.resolve():
            tirar(c, e['arquivo'])
    anteriores = _guardadas(c)
    fracos, novas, ids = [], [], []
    casados = casar(linhas, para_casar(c), fracos)
    agora = datetime.now().isoformat(timespec='seconds')
    for i, r in enumerate(linhas):
        b, venc = casados.get(i), r['vencimento'] and r['vencimento'].isoformat()
        if b is not None:
            if b['situacao'] == 'pendente':
                c.execute("""UPDATE boletos SET situacao='pago', pago_em=?, mes=?, valor_pago=?, pago_por='antiga'
                             WHERE id=?""", (r['pago_em'].isoformat(), r['mes'], r['valor'], b['id']))
                ids.append(b['id'])
                if b['aba']:
                    enviar.pedir(c, b['id'], 'gravar')
            continue
        novo = c.execute("""INSERT INTO boletos(origem, empresa, descricao, nf, valor, vencimento, situacao, pago_em, mes,
                            valor_pago, pago_por, criado) VALUES('planilha',?,?,?,?,?,'pago',?,?,?,'antiga',?)""",
                         (r['empresa'], r['descricao'], r['nf'], r['valor'], venc, r['pago_em'].isoformat(), r['mes'],
                          r['valor'], agora))
        ids.append(novo.lastrowid)
        novas.append((novo.lastrowid, r))
    entrada = {'arquivo': str(p), 'desde': desde, 'meses': sorted({r['mes'] for r in linhas}), 'ids': ids,
               'ligados': len(casados), 'quando': agora, 'assinatura': marca,
               'conferir': [f'{linhas[i]["empresa"]} ligado ao boleto de {casados[i]["empresa"]}' for i in fracos]}
    _gravar(c, [*anteriores, entrada])
    sem_repetir(c)
    visiveis = [r for i, r in novas if c.execute("SELECT 1 FROM boletos WHERE id=? AND situacao='pago'", (i,)).fetchone()]
    entrada['repetidas'] = _repetidas(c, visiveis)
    _gravar(c, [*anteriores, entrada])
    return next(e for e in situacao(c) if e['arquivo'] == str(p))


def _caminho(texto):
    try:
        return _arquivo(texto).resolve()
    except (ValueError, OSError):
        return None
