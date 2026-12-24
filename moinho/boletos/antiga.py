"""Traz os boletos PAGOS de uma planilha antiga do financeiro (ex.: a de 2026), sem trocar a planilha em uso.

O arquivo é só lido. Serve para o lucro dos meses em que o financeiro ainda usava a outra planilha. Linha que é de um
boleto do programa marca esse boleto como pago (se ainda estava em aberto); o resto entra como conta paga só na
planilha (origem='planilha', pago_por='antiga'). Trazer de novo refaz tudo e não duplica.
"""
from datetime import date, datetime, timedelta
import json
import re

from moinho.boletos import enviar, planilha
from moinho.boletos.importar import _arquivo, _nomes_parecidos, casar, para_casar
from moinho.nucleo.banco import gravar_preferencia, inicio_mes, ler_preferencia
from moinho.vendas import xlsx
from moinho.vendas.importar import assinatura

CHAVE = 'boletos_antiga'
DIAS_REPETIDA = 15


def situacao(c):
    """O que foi trazido: {} ou {arquivo, desde, meses, n, total, ligados, repetidas, quando, mudou}. Não grava nada."""
    try:
        r = json.loads(ler_preferencia(c, CHAVE, '') or '{}')
    except ValueError:
        return {}
    if r:
        try:
            r['mudou'] = assinatura(_arquivo(r['arquivo'])) != r.pop('assinatura', None)
        except (ValueError, OSError):
            r['mudou'] = False          # o arquivo saiu do lugar: o que foi trazido continua valendo
    return r


def tirar(c):
    """Desfaz o que foi trazido."""
    c.execute("DELETE FROM boletos WHERE origem='planilha' AND pago_por='antiga'")
    for b in c.execute("SELECT id, aba FROM boletos WHERE pago_por='antiga'").fetchall():
        c.execute("""UPDATE boletos SET situacao='pendente', pago_em=NULL, mes=NULL, valor_pago=NULL, pago_por=''
                     WHERE id=?""", (b['id'],))
        if b['aba']:
            enviar.pedir(c, b['id'], 'gravar')
    gravar_preferencia(c, CHAVE, '')


def _ja_na_atual(c):
    """Linhas da planilha em uso, para não contar duas vezes a conta digitada nas duas."""
    return [(r['empresa'], r['valor'], r['vencimento']) for r in c.execute(
        "SELECT empresa, valor, vencimento FROM boletos WHERE origem='planilha' AND pago_por<>'antiga'")]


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
    tirar(c)
    casados, atuais, novas = casar(linhas, para_casar(c)), _ja_na_atual(c), []
    agora = datetime.now().isoformat(timespec='seconds')
    for i, r in enumerate(linhas):
        b, venc = casados.get(i), r['vencimento'] and r['vencimento'].isoformat()
        if b is not None:
            if b['situacao'] == 'pendente':
                c.execute("""UPDATE boletos SET situacao='pago', pago_em=?, mes=?, valor_pago=?, pago_por='antiga'
                             WHERE id=?""", (r['pago_em'].isoformat(), r['mes'], r['valor'], b['id']))
                if b['aba']:
                    enviar.pedir(c, b['id'], 'gravar')
            continue
        igual = next((a for a in atuais if a[1:] == (r['valor'], venc) and _nomes_parecidos(a[0], r['empresa'])), None)
        if igual:
            atuais.remove(igual)
            continue
        novas.append(r)
        c.execute("""INSERT INTO boletos(origem, empresa, descricao, nf, valor, vencimento, situacao, pago_em, mes,
                     valor_pago, pago_por, criado) VALUES('planilha',?,?,?,?,?,'pago',?,?,?,'antiga',?)""",
                  (r['empresa'], r['descricao'], r['nf'], r['valor'], venc, r['pago_em'].isoformat(), r['mes'],
                   r['valor'], agora))
    resumo = {'arquivo': str(p), 'desde': desde, 'meses': sorted({r['mes'] for r in linhas}), 'n': len(novas),
              'total': sum(r['valor'] for r in novas), 'ligados': len(casados), 'repetidas': _repetidas(c, novas),
              'quando': agora, 'assinatura': marca}
    gravar_preferencia(c, CHAVE, json.dumps(resumo, ensure_ascii=False))
    return resumo


def _caminho(texto):
    try:
        return _arquivo(texto).resolve()
    except (ValueError, OSError):
        return None
