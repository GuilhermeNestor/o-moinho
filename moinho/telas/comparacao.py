"""Rotas da separação/comparação de itens: correção manual, itens para conferir e vocabulário."""
from moinho.cadastro import separacao
from moinho.cadastro.classificador import nome_norm
from moinho.rotas import get, post


def _entrada_item(o):
    if 'id' not in o:
        raise ValueError('Informe o item.')
    return int(o['id'])


@get('/api/comparacao/item')
def item(c, q):
    """Um item analisado (produto, tipo, marca, características, tamanho, embalagem, situação)."""
    return separacao.ler_item(c, _entrada_item(q))


@post('/api/comparacao/corrigir')
def corrigir(c, o):
    """O usuário corrige a análise: grava, aprende no vocabulário e reaplica nos itens parecidos."""
    pid = _entrada_item(o)
    campos = ('produto', 'tipo', 'marca', 'caracteristicas', 'tamanho', 'embalagem')
    mudancas = {k: o[k] for k in campos if k in o}
    total = separacao.corrigir(c, pid, mudancas, bool(o.get('aplicar_semelhantes', True)))
    return {'item': separacao.ler_item(c, pid), 'atualizados': max(0, total - 1)}


@get('/api/comparacao/conferir')
def conferir(c, q):  # pylint: disable=unused-argument
    """Itens que o programa não teve certeza de separar, os mais comprados primeiro."""
    linhas = c.execute('''SELECT a.product_id, COUNT(i.id) vezes, COALESCE(MAX(p.day), '') ultimo
                          FROM analise_item a JOIN products pr ON pr.id=a.product_id
                          LEFT JOIN items i ON i.product_id=a.product_id
                          LEFT JOIN purchases p ON p.id=i.purchase_id AND p.status='active'
                          WHERE a.situacao='conferir' GROUP BY a.product_id ORDER BY vezes DESC, pr.name''').fetchall()
    return [{**separacao.ler_item(c, r['product_id']), 'vezes': r['vezes'], 'ultimo_dia': r['ultimo']} for r in linhas]


@get('/api/comparacao/vocabulario')
def vocabulario(c, q):
    """O que o usuário ensinou (e, com `padrao=1`, também o vocabulário que já vem no programa)."""
    classe = q.get('classe') or ''
    linhas = [dict(r) for r in c.execute(
        '''SELECT termo, classe, valor, produto, origem FROM vocabulario WHERE (?='' OR classe=?)
           ORDER BY classe, termo''', (classe, classe))]
    if q.get('padrao') in ('1', 1, True, 'true'):
        usados = {(x['termo'], x['produto']) for x in linhas}
        for classe_p, termo, valor, produto in separacao.vocabulario_padrao():
            if (not classe or classe == classe_p) and (termo, produto) not in usados:
                linhas.append({'termo': termo, 'classe': classe_p, 'valor': valor, 'produto': produto,
                               'origem': 'padrao'})
    return linhas


@post('/api/comparacao/vocabulario')
def ensinar(c, o):
    """Ensina uma palavra (marca, tipo, característica, variante, produto ou palavra a ignorar)."""
    separacao.ensinar(c, o.get('termo'), o.get('classe'), o.get('valor'), o.get('produto') or '')
    return {'ok': True, 'atualizados': separacao.aplicar_semelhantes(c)}


@post('/api/comparacao/vocabulario-excluir')
def esquecer(c, o):
    """Apaga uma palavra ensinada e reaplica o vocabulário nos itens automáticos."""
    c.execute('DELETE FROM vocabulario WHERE termo=? AND produto=?',
              (separacao.frase(o.get('termo')), nome_norm(o.get('produto') or '')))
    return {'ok': True, 'atualizados': separacao.aplicar_semelhantes(c)}


@get('/api/comparacao/produtos')
def produtos(c, q):
    """Produtos já conhecidos (para o usuário escolher ao corrigir) e quantos itens têm cada um."""
    busca = f'%{nome_norm(q.get("q") or "")}%'
    return [dict(r) for r in c.execute(
        '''SELECT b.nome, COUNT(a.product_id) itens FROM bases b LEFT JOIN analise_item a ON a.base_id=b.id
           WHERE b.nome_norm LIKE ? GROUP BY b.id ORDER BY itens DESC, b.nome LIMIT 200''', (busca,))]
