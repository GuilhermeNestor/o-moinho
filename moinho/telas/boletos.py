"""Tela Boletos: a pagar, pagos no mês da empresa (pela data do pagamento) e notas sem boleto."""
from datetime import date, datetime, timedelta
import json
import re

from moinho.boletos import antiga, enviar, importar as imp
from moinho.boletos.notas import numero_nota
from moinho.boletos.planilha import mes_do_dia
from moinho.nucleo.banco import gravar_preferencia, inicio_mes, ler_preferencia
from moinho.nucleo.valores import dia
from moinho.rotas import get, post
from moinho.telas.base import rows
from moinho.telas.pessoal import _centavos, faixa

DIAS_AVISO = 7
MAX_PARCELAS = 36
DIAS_VIRADA = 5        # até quantos dias depois da virada o pagamento ainda pode contar no mês anterior
DIAS_PARECIDO = 20      # até quantos dias atrás um pagamento igual ao mesmo fornecedor merece aviso
MAX_JUNTOS = 100        # boletos marcados de uma vez
DIAS_CANCELADA = 60    # por quanto tempo avisar de nota cancelada com o boleto já pago
DIAS_SEMANA = ('segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo')
SALDOS = 'boletos_saldos'   # {id do pago em parte: {'saldo': id do restante, 'valor': valor antes de dividir}}

LINHA = '''SELECT b.id, b.origem, b.purchase_id, b.parcela, b.empresa, b.descricao, b.nf, b.valor, b.vencimento,
           b.situacao, b.pago_em, b.mes, b.valor_pago, b.pago_por, b.aba, COALESCE(e.acao,'') envio, p.day nota_dia, p.status nota_status,
           p.source compra_origem
           FROM boletos b LEFT JOIN purchases p ON p.id=b.purchase_id LEFT JOIN boletos_envio e ON e.boleto_id=b.id'''
# Boleto de compra excluída ou cancelada não é mais devido.
A_PAGAR = "b.situacao='pendente' AND (p.id IS NULL OR p.status='active')"


def _planilha(c):
    return ler_preferencia(c, 'boletos_planilha', '')


def notas_sem_boleto(c):
    """Notas a prazo que chegaram sem parcela e que ninguém resolveu (boleto lançado, na planilha ou dispensada)."""
    notas = rows(c, '''SELECT p.id, p.ref, p.day, p.total, s.name fornecedor FROM boletos_notas n
                       JOIN purchases p ON p.id=n.purchase_id JOIN suppliers s ON s.id=p.supplier_id
                       WHERE n.situacao='sem_boleto' AND p.status='active'
                       AND NOT EXISTS(SELECT 1 FROM boletos b WHERE b.purchase_id=p.id AND b.situacao<>'cancelado')
                       ORDER BY p.day DESC, p.id DESC''')
    if not notas:
        return []
    soltos = rows(c, "SELECT empresa, nf, valor FROM boletos WHERE origem='planilha'")
    lista = []
    for n in notas:
        n['nf'] = numero_nota(n.pop('ref'))
        if any(imp._nomes_parecidos(s['empresa'], n['fornecedor'])  # pylint: disable=protected-access
               and (imp._mesma_nota(s['nf'], n['nf']) or s['valor'] == n['total']) for s in soltos):  # pylint: disable=protected-access
            continue
        lista.append(n)
    return lista


def vencendo(c, hoje=None):
    """Em aberto que vencem hoje ou amanhã; na sexta e no sábado, até a segunda."""
    hoje = hoje or date.today()
    ate = hoje + timedelta(days={4: 3, 5: 2}.get(hoje.weekday(), 1))
    lista = rows(c, f'''SELECT b.id, b.empresa, b.valor, b.vencimento FROM boletos b
        LEFT JOIN purchases p ON p.id=b.purchase_id WHERE {A_PAGAR} AND b.vencimento BETWEEN ? AND ?
        ORDER BY b.vencimento, b.empresa, b.id''', (hoje.isoformat(), ate.isoformat()))
    for b in lista:
        v = date.fromisoformat(b['vencimento'])
        b['quando'] = {0: 'hoje', 1: 'amanhã'}.get((v - hoje).days, DIAS_SEMANA[v.weekday()])
    return lista


def canceladas(c, hoje=None):
    """Nota cancelada que ainda pede atenção: boleto já pago, ou em aberto com a linha ainda na planilha."""
    hoje = hoje or date.today()
    return rows(c, f'''{LINHA} WHERE p.status='canceled' AND COALESCE(e.acao,'ok')='ok' AND
        ((b.situacao='pago' AND b.pago_em>=?) OR (b.situacao='pendente' AND b.aba<>'')) ORDER BY b.id''',
                ((hoje - timedelta(days=DIAS_CANCELADA)).isoformat(),))


def pendencias(c, hoje=None):
    """Números para os avisos do Início."""
    hoje = hoje or date.today()
    r = c.execute(f'''SELECT COALESCE(SUM(b.vencimento<?),0) vencidos,
                      COALESCE(SUM(b.vencimento BETWEEN ? AND ?),0) semana
                      FROM boletos b LEFT JOIN purchases p ON p.id=b.purchase_id WHERE {A_PAGAR}''',
                  (hoje.isoformat(), hoje.isoformat(), (hoje + timedelta(days=DIAS_AVISO)).isoformat())).fetchone()
    return {'boletos_vencidos': r['vencidos'], 'boletos_semana': r['semana'], 'sem_boleto': len(notas_sem_boleto(c)),
            'vencendo': vencendo(c, hoje), 'canceladas': len(canceladas(c, hoje))}


def _situacao_planilha(c):
    r, faltam = imp.leitura(c, _planilha(c)), enviar.esperando(c)
    repetidos = [{'id': int(i), 'texto': x['texto']} for i, x in enviar.repetidos(c).items()
                 if not x['forcar'] and c.execute("SELECT 1 FROM boletos WHERE id=? AND aba='' AND situacao<>'cancelado'",
                                                  (int(i),)).fetchone()] if enviar.ativo(c) else []
    return {**r, 'grava': enviar.ativo(c), 'esperando': faltam, 'fora': len(enviar.fora(c)), 'repetidos': repetidos,
            'pendente': r['pendente'] or (bool(faltam) and not r['erro']),
            'motivo': ler_preferencia(c, 'boletos_motivo', '') if faltam else ''}


def _mes(c, q):
    mes = str(q.get('mes') or '') or mes_do_dia(date.today(), inicio_mes(c))
    if not re.fullmatch(r'[1-9]\d{3}-(0[1-9]|1[0-2])', mes):
        raise ValueError('Escolha um mês válido.')
    return mes


def _marcar_parecidos(c, abertos, hoje):
    """Põe em cada aberto a data do último pagamento de mesmo valor ao mesmo fornecedor (outra parcela da mesma compra não conta)."""
    pagos = rows(c, """SELECT empresa, valor_pago, pago_em, purchase_id FROM boletos WHERE situacao='pago' AND pago_em>=? ORDER BY pago_em""",
                 ((hoje - timedelta(days=DIAS_PARECIDO)).isoformat(),))
    for b in abertos:
        b['parecido'] = next((p['pago_em'] for p in reversed(pagos) if (p['empresa'], p['valor_pago']) == (b['empresa'], b['valor'])
                              and not (b['purchase_id'] and p['purchase_id'] == b['purchase_id'])), '')


def boletos(c, q):
    """A pagar (todos), pagos no mês escolhido, notas sem boleto e situação da planilha."""
    mes, hoje = _mes(c, q), date.today()
    ini, fim = faixa(mes, inicio_mes(c))
    abertos = rows(c, f'{LINHA} WHERE {A_PAGAR} ORDER BY b.vencimento IS NULL, b.vencimento, b.empresa, b.id')
    pagos = rows(c, f"{LINHA} WHERE b.situacao='pago' AND b.mes=? ORDER BY b.pago_em DESC, b.empresa, b.id", (mes,))
    limite = (hoje + timedelta(days=DIAS_AVISO)).isoformat()
    restantes = {s['saldo'] for s in _saldos(c).values()}
    ate = max([fim] + [b['vencimento'] for b in abertos if b['vencimento']])
    quitados = rows(c, f"{LINHA} WHERE b.situacao='pago' AND b.vencimento BETWEEN ? AND ? ORDER BY b.vencimento, b.empresa, b.id",
                    (ini, ate))     # para o calendário: pagos pelo vencimento, em qualquer mês
    _marcar_parecidos(c, abertos, hoje)
    for b in abertos + pagos + quitados:
        b['saldo'] = b['id'] in restantes

    def soma(lista):
        return {'n': len(lista), 'total': sum(b['valor'] for b in lista)}
    return {
        'mes': mes, 'inicio': ini, 'fim': fim, 'hoje': hoje.isoformat(), 'a_pagar': abertos, 'pagos': pagos,
        'mes_atual': mes_do_dia(hoje, inicio_mes(c)), 'quitados': quitados,
        'totais': {
            'a_pagar': soma(abertos),
            'vencidos': soma([b for b in abertos if b['vencimento'] and b['vencimento'] < hoje.isoformat()]),
            'semana': soma([b for b in abertos if b['vencimento'] and hoje.isoformat() <= b['vencimento'] <= limite]),
            'pagos': {'n': len(pagos), 'total': sum(b['valor_pago'] for b in pagos)},
            'pagos_com_nota': sum(b['valor_pago'] for b in pagos if b['purchase_id'])},
        'sem_boleto': notas_sem_boleto(c), 'dias_virada': DIAS_VIRADA,
        'vencendo': vencendo(c, hoje), 'canceladas': canceladas(c, hoje),
        'importacao': _situacao_planilha(c), 'antiga': antiga.situacao(c),
    }


def fornecedor(c, q):
    """Histórico de pagamentos de uma empresa: total e os 12 mais recentes, pelo vencimento."""
    lista = rows(c, "SELECT id, valor_pago valor, vencimento, pago_em FROM boletos WHERE situacao='pago' AND empresa=? "
                    "ORDER BY COALESCE(vencimento, pago_em) DESC, id DESC", (str(q.get('empresa') or ''),))
    return {'n': len(lista), 'total': sum(b['valor'] for b in lista), 'pagos': lista[:12],
            'desde': min((b['pago_em'] for b in lista), default='')}


# ---------------------------------------------------------------- gravações
def _boleto(c, o, situacao=None):
    b = c.execute('SELECT * FROM boletos WHERE id=?', (int(o.get('id') or 0),)).fetchone()
    if not b or (situacao and b['situacao'] != situacao):
        raise ValueError('Boleto não encontrado ou já alterado. Atualize a tela.')
    if b['origem'] == 'planilha' and b['pago_por'] == 'antiga':
        raise ValueError('Esta conta veio da planilha antiga: altere nela e clique em "Trazer de novo".')
    if _planilha(c) and (b['origem'] == 'planilha' or (b['pago_por'] == 'planilha' and not enviar.ativo(c))):
        raise ValueError('Este boleto vem da planilha do financeiro: altere nela e o programa atualiza sozinho.')
    return b


def _texto(o, chave, rotulo='', obrigatorio=False):
    t = ' '.join(str(o.get(chave) or '').split())
    if obrigatorio and not t:
        raise ValueError(f'Informe {rotulo}.')
    if len(t) > 120:
        raise ValueError('Use textos com até 120 caracteres.')
    return t


def _da_despesa(c, b):
    """O boleto nasceu de uma despesa lançada à mão (e não de uma nota fiscal)?"""
    return bool(b['purchase_id'] and c.execute("SELECT 1 FROM purchases WHERE id=? AND source='Manual'",
                                               (b['purchase_id'],)).fetchone())


def salvar(c, o):
    """Lança uma conta à mão ou corrige valor e vencimento de um boleto em aberto."""
    valor, venc = _centavos(o.get('valor')), dia(o.get('vencimento'))
    if o.get('id'):
        b = _boleto(c, o, 'pendente')
        if _da_despesa(c, b) and valor != b['valor']:
            raise ValueError('O valor desta conta se corrige na despesa, em Compras.')
        if b['origem'] == 'nota':
            c.execute('UPDATE boletos SET valor=?, vencimento=? WHERE id=?', (valor, venc, b['id']))
        else:
            c.execute('UPDATE boletos SET empresa=?, descricao=?, nf=?, valor=?, vencimento=? WHERE id=?',
                      (_texto(o, 'empresa', 'a empresa', True), _texto(o, 'descricao'), _texto(o, 'nf'), valor, venc, b['id']))
        if b['aba']:
            enviar.pedir(c, b['id'], 'gravar', {k: b[k] for k in ('empresa', 'nf', 'valor', 'vencimento')})
        return {'id': b['id']}
    compra = int(o.get('purchase_id') or 0) or None
    if compra and not c.execute("SELECT 1 FROM purchases WHERE id=? AND status='active'", (compra,)).fetchone():
        raise ValueError('A compra desta nota não existe mais.')
    r = c.execute('''INSERT INTO boletos(origem, purchase_id, empresa, descricao, nf, valor, vencimento, criado)
                     VALUES('manual',?,?,?,?,?,?,?)''',
                  (compra, _texto(o, 'empresa', 'a empresa', True), _texto(o, 'descricao'), _texto(o, 'nf'), valor, venc,
                   datetime.now().isoformat(timespec='seconds')))
    enviar.pedir(c, r.lastrowid, 'lancar')
    return {'id': r.lastrowid}


def _saldos(c):
    try:
        return json.loads(ler_preferencia(c, SALDOS, '') or '{}')
    except ValueError:
        return {}


def _so_leitura(c, b):
    """A conta está numa planilha que o programa só lê: mudar o valor aqui faria a linha de lá virar outra conta."""
    if b['aba'] and _planilha(c) and not enviar.ativo(c):
        raise ValueError('A gravação na planilha está desligada: anote o pagamento em parte na própria planilha.')


def _mudar_valor(c, b, valor):
    """Troca o valor de um boleto; na planilha, a linha é achada pelo valor que ainda está lá."""
    c.execute('UPDATE boletos SET valor=? WHERE id=?', (valor, b['id']))
    return {**{k: b[k] for k in ('empresa', 'nf', 'valor', 'vencimento')}, 'so_valor': True} if b['aba'] else None


def _dividir(c, b, pago):
    """Pagamento em parte: este boleto fica com o que foi pago e o restante vira outro, da mesma compra."""
    _so_leitura(c, b)
    antes = _mudar_valor(c, b, pago)
    r = c.execute('''INSERT INTO boletos(origem, purchase_id, empresa, descricao, nf, valor, vencimento, criado)
                     VALUES('manual',?,?,?,?,?,?,?)''', (b['purchase_id'], b['empresa'], b['descricao'], b['nf'],
                  b['valor'] - pago, b['vencimento'], datetime.now().isoformat(timespec='seconds')))
    gravar_preferencia(c, SALDOS, json.dumps({**_saldos(c), str(b['id']): {'saldo': r.lastrowid, 'valor': b['valor']}}))
    return r.lastrowid, antes


def pagar(c, o):
    """Marca como pago. O mês é o da data do pagamento; logo após a virada pode contar no mês anterior.
    Pago a menos: com ``resto``='saldo' o restante fica a pagar; sem isso, foi desconto e a conta está quitada."""
    b = _boleto(c, o, 'pendente')
    quando = dia(o.get('dia') or date.today().isoformat())
    if quando > date.today().isoformat():
        raise ValueError('A data do pagamento não pode ser no futuro.')
    pago = _centavos(o['valor']) if o.get('valor') else b['valor']
    d, comeco = date.fromisoformat(quando), inicio_mes(c)
    mes = mes_do_dia(d, comeco)
    if o.get('mes_anterior'):
        ini = date.fromisoformat(faixa(mes, comeco)[0])
        if (d - ini).days >= DIAS_VIRADA:
            raise ValueError(f'Só dá para contar no mês anterior nos {DIAS_VIRADA} primeiros dias do mês.')
        mes = mes_do_dia(ini - timedelta(days=1), comeco)
    saldo, antes = None, None
    if o.get('resto') == 'saldo':
        if pago >= b['valor']:
            raise ValueError('Só sobra saldo quando o valor pago é menor que o do boleto.')
        saldo, antes = _dividir(c, b, pago)
    c.execute("UPDATE boletos SET situacao='pago', pago_em=?, mes=?, valor_pago=?, pago_por='app' WHERE id=?",
              (quando, mes, pago, b['id']))
    enviar.pedir(c, b['id'], 'gravar', antes)
    if saldo:
        enviar.pedir(c, saldo, 'lancar')
    return {'id': b['id'], 'mes': mes, 'saldo': saldo}


def _varios(o):
    """Lista de ids sem repetição. Tudo ou nada: se um falhar, nenhum muda (a rota inteira é desfeita)."""
    ids = o.get('ids')
    if not isinstance(ids, list) or not ids:
        raise ValueError('Marque pelo menos um boleto.')
    ids = list(dict.fromkeys(int(i) for i in ids))
    if len(ids) > MAX_JUNTOS:
        raise ValueError(f'Marque até {MAX_JUNTOS} boletos por vez.')
    return ids


def pagar_varios(c, o):
    """Marca vários como pagos na mesma data, cada um pelo valor cheio."""
    if not o.get('dia'):
        raise ValueError('Informe a data do pagamento.')
    feitos = [pagar(c, {'id': i, 'dia': o['dia'], 'mes_anterior': o.get('mes_anterior')}) for i in _varios(o)]
    return {'n': len(feitos), 'mes': feitos[0]['mes']}


def desfazer_varios(c, o):
    """Volta vários para A pagar."""
    return {'n': len([desfazer(c, {'id': i}) for i in _varios(o)])}


def _juntar_saldo(c, b):
    """Desfaz a divisão do pagamento em parte. Devolve o que a planilha ainda tem na linha, se o valor mudou."""
    saldos = _saldos(c)
    s = saldos.pop(str(b['id']), None)
    if not s:
        return None
    resto = c.execute('SELECT * FROM boletos WHERE id=?', (s['saldo'],)).fetchone()
    if resto and resto['situacao'] == 'pago':
        raise ValueError('O saldo desta conta já foi pago: desfaça primeiro o saldo.')
    _so_leitura(c, b)
    valor = s['valor']
    if resto and resto['situacao'] == 'pendente':
        valor = b['valor'] + resto['valor']
        _tirar(c, resto)
    gravar_preferencia(c, SALDOS, json.dumps(saldos))
    return _mudar_valor(c, b, valor)


def desfazer(c, o):
    """Volta o boleto pago para A pagar (e junta de volta o saldo de um pagamento em parte)."""
    b = _boleto(c, o, 'pago')
    antes = _juntar_saldo(c, b)
    c.execute("UPDATE boletos SET situacao='pendente', pago_em=NULL, mes=NULL, valor_pago=NULL, pago_por='' WHERE id=?",
              (b['id'],))
    enviar.pedir(c, b['id'], 'gravar', antes)
    return {'id': b['id']}


def excluir(c, o):
    """Conta digitada é apagada; boleto de nota fica cancelado (para não voltar numa nova leitura da nota)."""
    b = _boleto(c, o, 'pendente')
    if _da_despesa(c, b):
        raise ValueError('Este boleto é de uma despesa lançada: em Compras, corrija para à vista ou tire dos gastos.')
    _tirar(c, b)
    return {'ok': True}


def _tirar(c, b):
    na_planilha = bool(b['aba']) and enviar.ativo(c)
    if na_planilha:
        enviar.pedir(c, b['id'], 'excluir')
    else:
        c.execute('DELETE FROM boletos_envio WHERE boleto_id=?', (b['id'],))
    if b['origem'] == 'nota' or na_planilha:    # a conta digitada some de vez depois de sair da planilha
        c.execute("UPDATE boletos SET situacao='cancelado' WHERE id=?", (b['id'],))
    else:
        c.execute('DELETE FROM boletos WHERE id=?', (b['id'],))


def repetir(c, o):
    """Copia uma conta digitada para o mês seguinte (luz, internet, contador...)."""
    b = c.execute("SELECT * FROM boletos WHERE id=? AND origem='manual'", (int(o.get('id') or 0),)).fetchone()
    if not b:
        raise ValueError('Só contas digitadas à mão podem ser repetidas.')
    if b['purchase_id']:
        raise ValueError('Esta conta é de uma despesa: use "Lançar de novo" em Compras.')
    v = date.fromisoformat(b['vencimento'])
    seguinte = (v.replace(day=1) + timedelta(days=32)).replace(day=1)
    ultimo = ((seguinte + timedelta(days=32)).replace(day=1) - timedelta(days=1)).day
    venc = seguinte.replace(day=min(v.day, ultimo)).isoformat()
    if c.execute("SELECT 1 FROM boletos WHERE origem='manual' AND empresa=? AND descricao=? AND vencimento=?",
                 (b['empresa'], b['descricao'], venc)).fetchone():
        raise ValueError('Esta conta já foi lançada para o mês seguinte.')
    r = c.execute("INSERT INTO boletos(origem, empresa, descricao, valor, vencimento, criado) VALUES('manual',?,?,?,?,?)",
                  (b['empresa'], b['descricao'], b['valor'], venc, datetime.now().isoformat(timespec='seconds')))
    enviar.pedir(c, r.lastrowid, 'lancar')
    return {'id': r.lastrowid, 'vencimento': venc}


def dispensar(c, o):
    """A nota foi paga à vista ou não tem boleto: tira o aviso."""
    n = c.execute("UPDATE boletos_notas SET situacao='dispensada' WHERE purchase_id=? AND situacao='sem_boleto'",
                  (int(o.get('purchase_id') or 0),)).rowcount
    if not n:
        raise ValueError('Esta nota já foi resolvida.')
    return {'ok': True}


def ler_planilha(c, o):  # pylint: disable=unused-argument
    """Leva para a planilha o que falta e lê de novo o que o financeiro marcou."""
    return enviar.sincronizar(c)


def trazer(c, o):
    """Traz os pagos de uma planilha antiga (só leitura) ou, com ``tirar``, desfaz (um ``arquivo`` ou todos)."""
    if o.get('tirar'):
        antiga.tirar(c, str(o.get('arquivo') or ''))
        return {'ok': True}
    return antiga.trazer(c, str(o.get('arquivo') or '').strip().strip('"'), o.get('desde'))


def levar(c, o):
    """Põe na planilha um boleto que só está no programa (ex.: o de uma nota antiga) ou, com ``todos``, todos eles."""
    if not enviar.ativo(c):
        raise ValueError('Escolha a planilha em Configurações e deixe a gravação ligada.')
    if o.get('todos'):
        lista = enviar.fora(c)
        for b in lista:
            enviar.pedir(c, b['id'], 'gravar' if b['situacao'] == 'pago' else 'lancar')
        return {'n': len(lista)}
    if o.get('mesmo_assim'):
        return _gravar_repetido(c, int(o.get('id') or 0))
    b = _boleto(c, o, 'pendente')
    if b['aba']:
        raise ValueError('Este boleto já está na planilha.')
    enviar.pedir(c, b['id'], 'lancar')
    return {'id': b['id']}


def _gravar_repetido(c, boleto_id):
    """A pessoa conferiu: a linha parecida é de outra conta, pode gravar."""
    repetidos = enviar.repetidos(c)
    b = c.execute("SELECT * FROM boletos WHERE id=? AND aba='' AND situacao<>'cancelado'", (boleto_id,)).fetchone()
    if not b or str(boleto_id) not in repetidos:
        raise ValueError('Boleto não encontrado ou já gravado. Atualize a tela.')
    repetidos[str(boleto_id)]['forcar'] = True
    enviar.gravar_repetidos(c, repetidos)
    enviar.pedir(c, boleto_id, 'gravar' if b['situacao'] == 'pago' else 'lancar')
    return {'id': boleto_id}


# ---------------------------------------------------------------- pagamento das despesas (Lançar despesa e Compras)
def _da_compra(c, compra_id):
    return c.execute("SELECT * FROM boletos WHERE purchase_id=? AND situacao<>'cancelado' ORDER BY id", (compra_id,)).fetchall()


def pagamento(c, compra_id):
    """Como a compra é paga: {'forma': 'boleto'|'avista'|'sem_boleto'|..., 'parcelas': [...]}."""
    parcelas = [{k: b[k] for k in ('id', 'valor', 'vencimento', 'situacao', 'pago_em')} for b in _da_compra(c, compra_id)]
    r = c.execute('SELECT situacao FROM boletos_notas WHERE purchase_id=?', (compra_id,)).fetchone()
    return {'forma': 'boleto' if parcelas else r['situacao'] if r else 'avista', 'parcelas': parcelas}


def _parcelas_digitadas(lista, totais):
    novas = [(dia(p.get('vencimento')), _centavos(p.get('valor'))) for p in lista or []]
    if not novas:
        raise ValueError('Informe o vencimento do boleto.')
    if len(novas) > MAX_PARCELAS:
        raise ValueError(f'Use até {MAX_PARCELAS} parcelas.')
    if sum(v for _, v in novas) not in totais:
        raise ValueError('A soma das parcelas precisa ser igual ao total da despesa.')
    return novas


def definir_pagamento(c, compra_id, forma, parcelas, totais):
    """Liga a despesa lançada à mão aos seus boletos (ou diz que foi à vista). ``totais``: valores aceitos para a
    soma das parcelas. Boleto já pago não muda: antes é preciso desfazer o pagamento."""
    if forma not in ('avista', 'boleto'):
        raise ValueError('Diga se a despesa é à vista ou no boleto.')
    p = c.execute('SELECT p.ref, s.name FROM purchases p JOIN suppliers s ON s.id=p.supplier_id WHERE p.id=?',
                  (compra_id,)).fetchone()
    if forma == 'boleto' and p['name'] == 'Não informado':
        raise ValueError('Informe o fornecedor para lançar o boleto.')
    novas = _parcelas_digitadas(parcelas, totais) if forma == 'boleto' else []
    atuais = _da_compra(c, compra_id)
    if [(b['vencimento'], b['valor']) for b in atuais] != novas and any(b['situacao'] == 'pago' for b in atuais):
        raise ValueError('Esta despesa tem boleto pago. Em Boletos, desfaça o pagamento antes de mudar o valor, '
                         'o vencimento ou a forma de pagamento.')
    itens = c.execute('SELECT description FROM items WHERE purchase_id=? ORDER BY id', (compra_id,)).fetchall()
    dados = (p['name'][:120], ', '.join(i['description'] for i in itens)[:120], numero_nota(p['ref'] or ''))
    agora = datetime.now().isoformat(timespec='seconds')
    for i, (venc, valor) in enumerate(novas):
        if i >= len(atuais):
            r = c.execute("""INSERT INTO boletos(origem, purchase_id, empresa, descricao, nf, valor, vencimento, criado)
                             VALUES('manual',?,?,?,?,?,?,?)""", (compra_id, *dados, valor, venc, agora))
            enviar.pedir(c, r.lastrowid, 'lancar')
            continue
        b = atuais[i]
        iguais = (b['empresa'], b['descricao'], b['nf'], b['valor'], b['vencimento']) == (*dados, valor, venc)
        if iguais or b['situacao'] == 'pago':
            continue
        c.execute('UPDATE boletos SET empresa=?, descricao=?, nf=?, valor=?, vencimento=? WHERE id=?',
                  (*dados, valor, venc, b['id']))
        if b['aba']:
            enviar.pedir(c, b['id'], 'gravar', {k: b[k] for k in ('empresa', 'nf', 'valor', 'vencimento')})
    for b in atuais[len(novas):]:
        _tirar(c, b)
    c.execute('INSERT OR REPLACE INTO boletos_notas(purchase_id, situacao) VALUES(?,?)', (compra_id, forma))


def compra_fora_dos_gastos(c, compra_id):
    """A compra saiu dos gastos: o boleto em aberto dela também sai da planilha."""
    for b in _da_compra(c, compra_id):
        if b['situacao'] == 'pendente' and b['aba']:
            enviar.pedir(c, b['id'], 'excluir')


def compra_de_volta(c, compra_id):
    """A compra voltou aos gastos: o boleto em aberto volta para a planilha, se estava lá."""
    for b in _da_compra(c, compra_id):
        if b['situacao'] == 'pendente':
            enviar.pedir(c, b['id'], 'lancar')


# ---------------------------------------------------------------- rotas
get('/api/boletos')(boletos)
get('/api/boletos/fornecedor')(fornecedor)
post('/api/boletos/salvar')(salvar)
post('/api/boletos/pagar')(pagar)
post('/api/boletos/desfazer')(desfazer)
post('/api/boletos/pagar-varios')(pagar_varios)
post('/api/boletos/desfazer-varios')(desfazer_varios)
post('/api/boletos/excluir')(excluir)
post('/api/boletos/repetir')(repetir)
post('/api/boletos/dispensar')(dispensar)
post('/api/boletos/importar')(ler_planilha)
post('/api/boletos/levar')(levar)
post('/api/boletos/trazer')(trazer)
