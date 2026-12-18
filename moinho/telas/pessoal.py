"""Gastos de pessoal. Estes registros não geram produtos, fornecedores ou notas."""
from moinho.rotas import get, post
from datetime import date, timedelta
import re
from moinho.nucleo.banco import inicio_mes
from moinho.nucleo.valores import dinheiro




FOLHA = 'Folha de pagamento'
EXTRAS = 'Extras'
CATEGORIAS = {'funcionarios': FOLHA, 'extras': EXTRAS}


def _tipo(o):
    tipo = o.get('tipo')
    if tipo not in CATEGORIAS:
        raise ValueError('Escolha Funcionários ou Extras.')
    return tipo


def _mes(o):
    mes = str(o.get('mes') or '')
    if not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])', mes) or int(mes[:4]) < 2:
        raise ValueError('Escolha um mês válido.')
    return mes


def _campo(o, chave, rotulo):
    v = o.get(chave)
    texto = ' '.join(v.split()) if isinstance(v, str) else ''
    if not texto or len(texto) > 120:
        raise ValueError(f'Informe {rotulo} com até 120 caracteres.')
    return texto


def _centavos(v):
    s = str(v or '').strip().removeprefix('R$').strip()
    if re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{1,2})?', s):
        s = s.replace('.', '')
    if not re.fullmatch(r'[0-9]{1,10}(?:[.,][0-9]{1,2})?', s) or dinheiro(s) <= 0:
        raise ValueError('Informe um valor positivo em reais, por exemplo 1.250,50.')
    return dinheiro(s)


# A folha é guardada como AAAA-MM-01, mas entra nos gastos no dia em que o mês da
# empresa começa (preferência "inicio_mes"). Assim ela sempre cai no mês certo.
EFETIVO = "CASE WHEN tipo='funcionarios' THEN substr(dia,1,8)||printf('%02d',?) ELSE dia END"


def faixa(mes, inicio_mes=1):
    """Primeiro e último dia do mês da empresa chamado `mes` (ex.: 2026-01 com início no dia 10
    vai de 10/01 a 09/02)."""
    a = date.fromisoformat(f'{mes}-{inicio_mes:02d}')
    ano, m = (a.year + 1, 1) if a.month == 12 else (a.year, a.month + 1)
    return a.isoformat(), (date(ano, m, inicio_mes) - timedelta(days=1)).isoformat()


def totais(c, inicio, fim):
    return {CATEGORIAS[r['tipo']]: r['soma'] for r in c.execute(
        f'SELECT tipo,SUM(valor) soma FROM pessoal WHERE {EFETIVO} BETWEEN ? AND ? GROUP BY tipo',
        (inicio_mes(c), inicio, fim))}


def linhas(c, tipo, inicio, fim):
    ordem = 'nome COLLATE NOCASE, id' if tipo == 'funcionarios' else 'dia DESC, id DESC'
    return [dict(r) for r in c.execute(
        f'''SELECT id,dia,nome,funcao,valor FROM pessoal
            WHERE tipo=? AND {EFETIVO} BETWEEN ? AND ? ORDER BY {ordem}''',
        (tipo, inicio_mes(c), inicio, fim))]


def _faixa(c, mes):
    return faixa(mes, inicio_mes(c))


def excluir(c, o):
    tipo, mes = _tipo(o), _mes(o)
    r = c.execute(f'DELETE FROM pessoal WHERE id=? AND tipo=? AND {EFETIVO} BETWEEN ? AND ?',
                  (int(o['id']), tipo, inicio_mes(c), *_faixa(c, mes)))
    if r.rowcount != 1:
        raise ValueError('Lançamento não encontrado neste mês.')
    return {'ok': True}


def _anterior(mes):
    return (date.fromisoformat(mes+'-01') - timedelta(days=1)).isoformat()[:7]


def listar(c, q):
    tipo, mes = _tipo(q), _mes(q)
    ini, fim = _faixa(c, mes)
    lista = linhas(c, tipo, ini, fim)
    r = {'mes': mes, 'tipo': tipo, 'lista': lista, 'total': sum(x['valor'] for x in lista),
         'inicio': ini, 'fim': fim, 'inicio_mes': inicio_mes(c), 'cadastro': cadastro(c, tipo)}
    if tipo == 'funcionarios' and not lista:
        anterior = _anterior(mes)
        r['anterior'] = anterior
        r['quantidade_anterior'] = c.execute(
            "SELECT COUNT(*) FROM pessoal WHERE tipo='funcionarios' AND substr(dia,1,7)=?",
            (anterior,)).fetchone()[0]
    return r


def _dia(c, o, tipo, mes):
    if tipo == 'funcionarios':
        return mes+'-01'
    try:
        dia = date.fromisoformat(str(o.get('dia') or date.today())).isoformat()
    except ValueError:
        raise ValueError('Escolha uma data válida para o extra.') from None
    ini, fim = _faixa(c, mes)
    if not ini <= dia <= fim:
        raise ValueError('A data do extra precisa estar no mês selecionado.')
    return dia


def salvar(c, o):
    tipo, mes = _tipo(o), _mes(o)
    nome = _campo(o, 'nome', 'o nome')
    funcao = _campo(o, 'funcao', 'a função') if tipo == 'funcionarios' else ''
    valor = _centavos(o.get('valor'))
    dia = _dia(c, o, tipo, mes)
    codigo = int(o.get('id') or 0)
    if not c.in_transaction:
        c.execute('BEGIN IMMEDIATE')
    if o.get('confirmar') is not True:
        for x in c.execute('SELECT nome,valor FROM pessoal WHERE tipo=? AND dia=? AND id<>?',
                           (tipo, dia, codigo)):
            if x['nome'].casefold() == nome.casefold() and (tipo == 'funcionarios' or x['valor'] == valor):
                return {'aviso': ('Este nome já está na folha do mês.' if tipo == 'funcionarios'
                                  else 'Já existe um extra com este nome e valor no mesmo dia.')}
    if codigo:
        r = c.execute(f'''UPDATE pessoal SET dia=?,nome=?,funcao=?,valor=?
                          WHERE id=? AND tipo=? AND {EFETIVO} BETWEEN ? AND ?''',
                      (dia,nome,funcao,valor,codigo,tipo,inicio_mes(c),*_faixa(c, mes)))
        if r.rowcount != 1:
            raise ValueError('Lançamento não encontrado neste mês.')
    else:
        codigo = c.execute('INSERT INTO pessoal(tipo,dia,nome,funcao,valor) VALUES(?,?,?,?,?)',
                           (tipo,dia,nome,funcao,valor)).lastrowid
    return {'id': codigo}


def copiar_folha(c, o):
    """Copia apenas para um mês vazio. Os valores do mês anterior ficam independentes."""
    if _tipo(o) != 'funcionarios':
        raise ValueError('Somente a folha pode ser copiada.')
    mes = _mes(o)
    r = c.execute("""INSERT INTO pessoal(tipo,dia,nome,funcao,valor)
                     SELECT tipo,?,nome,funcao,valor FROM pessoal
                     WHERE tipo='funcionarios' AND substr(dia,1,7)=?
                       AND NOT EXISTS (SELECT 1 FROM pessoal WHERE tipo='funcionarios' AND substr(dia,1,7)=?)""",
                  (mes+'-01', _anterior(mes), mes))
    if not r.rowcount:
        raise ValueError('Confira se o mês atual está vazio e se há funcionários no mês anterior.')
    return {'copiados': r.rowcount}


# ---------------------------------------------------------------- cadastro fixo
def cadastro(c, tipo):
    return [dict(r) for r in c.execute(
        'SELECT id,nome,funcao,valor FROM cadastro_pessoal WHERE tipo=? ORDER BY nome COLLATE NOCASE, id',
        (tipo,))]


def cadastro_salvar(c, o):
    """Inclui ou altera uma pessoa do cadastro. Não mexe em despesas já registradas."""
    tipo = _tipo(o)
    nome = _campo(o, 'nome', 'o nome')
    funcao = _campo(o, 'funcao', 'a função') if tipo == 'funcionarios' else ''
    valor = _centavos(o.get('valor'))
    codigo = int(o.get('id') or 0)
    for x in c.execute('SELECT nome FROM cadastro_pessoal WHERE tipo=? AND id<>?', (tipo, codigo)):
        if x['nome'].casefold() == nome.casefold():
            raise ValueError(f'{nome} já está no cadastro.')
    if codigo:
        r = c.execute('UPDATE cadastro_pessoal SET nome=?,funcao=?,valor=? WHERE id=? AND tipo=?',
                      (nome, funcao, valor, codigo, tipo))
        if r.rowcount != 1:
            raise ValueError('Cadastro não encontrado.')
    else:
        codigo = c.execute('INSERT INTO cadastro_pessoal(tipo,nome,funcao,valor) VALUES(?,?,?,?)',
                           (tipo, nome, funcao, valor)).lastrowid
    return {'id': codigo}


def cadastro_excluir(c, o):
    r = c.execute('DELETE FROM cadastro_pessoal WHERE id=? AND tipo=?', (int(o['id']), _tipo(o)))
    if r.rowcount != 1:
        raise ValueError('Cadastro não encontrado.')
    return {'ok': True}


def registrar(c, o):
    """Lança como despesa do mês as pessoas marcadas no cadastro.
    `itens` = [{id, valor}] — o valor pode ser mudado só neste mês sem alterar o cadastro."""
    tipo, mes = _tipo(o), _mes(o)
    dia = _dia(c, o, tipo, mes)
    itens = o.get('itens')
    if not isinstance(itens, list) or not itens:
        raise ValueError('Marque pelo menos uma pessoa.')
    novos = []
    for item in itens:
        x = c.execute('SELECT nome,funcao,valor FROM cadastro_pessoal WHERE id=? AND tipo=?',
                      (int(item.get('id') or 0), tipo)).fetchone()
        if not x:
            raise ValueError('Uma das pessoas marcadas não está mais no cadastro. Atualize a tela.')
        valor = _centavos(item['valor']) if item.get('valor') not in (None, '') else x['valor']
        novos.append((x['nome'], x['funcao'], valor))
    if not c.in_transaction:
        c.execute('BEGIN IMMEDIATE')
    if o.get('confirmar') is not True:
        existentes = linhas(c, tipo, *_faixa(c, mes))
        repetidos = [n for n, _, v in novos if any(
            e['nome'].casefold() == n.casefold() and (tipo == 'funcionarios' or (e['dia'] == dia and e['valor'] == v))
            for e in existentes)]
        if repetidos:
            return {'aviso': ('Já estão na folha deste mês: ' if tipo == 'funcionarios'
                              else 'Já existe extra com mesmo nome e valor neste dia: ') + ', '.join(repetidos) + '.'}
    c.executemany('INSERT INTO pessoal(tipo,dia,nome,funcao,valor) VALUES(?,?,?,?,?)',
                  [(tipo, dia, n, f, v) for n, f, v in novos])
    return {'registrados': len(novos), 'total': sum(v for _, _, v in novos)}


# ---------------------------------------------------------------- rotas
get('/api/pessoal')(listar)
post('/api/pessoal')(salvar)
post('/api/pessoal-excluir')(excluir)
post('/api/folha-copiar')(copiar_folha)
post('/api/cadastro')(cadastro_salvar)
post('/api/cadastro-excluir')(cadastro_excluir)
post('/api/pessoal-registrar')(registrar)
