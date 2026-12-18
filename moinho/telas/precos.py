"""Tela Preços: comparação de preços."""
from moinho.rotas import get, post
from collections import defaultdict
import hashlib
from moinho.cadastro.classificador import nome_norm
from moinho.cadastro.embalagem import D, MEDIDA, _embalagem, _medida, _rotulo, interpretar
from moinho.nucleo.valores import numero
from moinho.telas.base import POR_PAGINA, periodo


def regra(c, o):
    """A mesma referência do fornecedor recebe a correção em todo o histórico."""
    r = c.execute('''SELECT p.supplier_id,i.code,i.description,i.unit FROM items i
                     JOIN purchases p ON p.id=i.purchase_id WHERE i.id=?''',(int(o['id']),)).fetchone()
    if not r:
        raise ValueError('Item não encontrado. Atualize a lista.')
    chave = (r[0],r[1] or '',r[2],r[3])
    if o.get('remover'):
        c.execute('DELETE FROM preco_regras WHERE fornecedor=? AND codigo=? AND descricao=? AND unidade=?',chave)
        return {'ok':True}
    nome = ' '.join(str(o.get('nome') or '').split())
    base = o.get('base')
    fator = numero(o.get('fator'),'Fator')
    tam = str(o.get('tamanho','')).lower().strip()
    if not nome_norm(nome) or len(nome)>120 or base not in ('UN','KG'):
        raise ValueError('Confira o produto e a unidade.')
    if not D('0.000001')<=fator<=1000000 or (base=='UN' and fator!=int(fator)):
        raise ValueError('Informe um fator positivo. Para UN use um número inteiro.')
    if tam and base=='UN':
        m = MEDIDA.fullmatch(tam)
        if not m or _medida(m.groups())[0]<=0:
            raise ValueError('Use um tamanho como 1 L, 500 ml ou 5 kg.')
        tam = _rotulo(*_medida(m.groups()))
        if not MEDIDA.fullmatch(tam.lower()):
            raise ValueError('Confira a precisão do tamanho informado.')
    else:
        tam = ''
    c.execute('INSERT OR REPLACE INTO preco_regras VALUES(?,?,?,?,?,?,?,?)',
              (*chave,nome,base,str(fator),tam))
    return {'ok':True}


_SQL = """
SELECT i.id,i.description,i.unit,i.qty,i.total,i.code,p.id compra,p.day,p.source,
       s.name fornecedor,s.id sid,pr.name cadastro,COALESCE(ia.area,pr.area) area,
       CASE WHEN ia.area IS NULL THEN pr.sub ELSE '' END sub,
       t.unidade ut,t.fator ft,r.nome,r.base,r.fator,r.tamanho
FROM purchases p JOIN items i ON i.purchase_id=p.id
JOIN products pr ON pr.id=i.product_id JOIN suppliers s ON s.id=p.supplier_id
LEFT JOIN item_area ia ON ia.item_id=i.id
LEFT JOIN preco_tributacao t ON t.item_id=i.id
LEFT JOIN preco_regras r ON r.fornecedor=s.id AND r.codigo=COALESCE(i.code,'')
    AND r.descricao=i.description AND r.unidade=i.unit
WHERE p.status='active' AND i.sem_custo=0 AND i.total>0 AND CAST(i.qty AS REAL)>0
    AND p.day BETWEEN ? AND ?
"""


def _converter(r, por_medida):
    qtd = D(r['qty'])
    if r['nome']:
        nome,base,fator,tam,fonte,erro = r['nome'],r['base'],D(r['fator']),r['tamanho'],'Regra salva',''
    else:
        nome,base,fator,tam,fonte,erro = interpretar(
            r['description'],r['unit'],r['ut'] or '',r['ft'] or '',r['cadastro'])
        _, _, contagem, dupla, aviso = _embalagem(r['description'])
        # Alguns fornecedores repetem qCom no início de “10 x 12”.
        # Só eliminamos o primeiro fator se o XML confirmar a conta.
        if (dupla and not aviso and fonte=='Conversão do XML' and qtd==dupla[0]
                and fator==dupla[1] and erro=='Quantidade tributável e descrição divergem.'):
            erro = ''
        if fonte=='Quantidade já em UN' and qtd < contagem:
            erro = 'A quantidade em UN é menor que a embalagem indicada. Confira se a nota cobra pacotes.'
        if fonte=='Embalagem na descrição' and qtd>1 and dupla:
            erro = 'Confirme se o primeiro número já é a quantidade da nota.'
    unidades = qtd*fator
    destino,rotulo = base,tam
    if por_medida and base=='UN' and tam:
        medida, destino_medida = _medida(MEDIDA.fullmatch(tam.lower()).groups())
        if destino_medida=='KG':  # peso: o preço sai por kg. Volume (ml, L) fica por unidade.
            destino = 'KG'
            unidades *= medida
            rotulo = ''
    return nome,base,fator,tam,fonte,erro,unidades,destino,rotulo


def _linha(r, conv):
    nome,base,fator,tam,fonte,erro,qtd,un,_ = conv
    return dict(id=r['id'],compra=r['compra'],dia=r['day'],fornecedor=r['fornecedor'],
                descricao=r['description'],origem=r['source'],area=r['area'],codigo=r['code'],
                qtd=r['qty'],unidade=r['unit'],total=r['total'],nome=nome,base=base,
                fator=float(fator),tamanho=tam,fonte=fonte,erro=erro,quantidade=float(qtd),
                un=un,preco=float(r['total']/qtd) if qtd and not erro else None,
                trib=r['ut'],ftrib=float(r['ft']) if r['ft'] else None)


def _id(chave):
    return hashlib.sha256(repr(chave).encode()).hexdigest()[:24]


def _resumo(chave, linhas):
    # Linhas já ordenadas por data, compra e item. Empates seguem a ordem de lançamento.
    nome = linhas[0][1][0]
    _,un,tam = chave
    compras = defaultdict(lambda: [0,D(0)])
    for r,conv in linhas:
        par = compras[r['compra']]
        par[0] += r['total']
        par[1] += conv[6]
    valores = [v/q for v,q in compras.values()]
    media = sum(v for v,q in compras.values())/sum(q for v,q in compras.values())
    ult = linhas[-1][0]
    variacao = float((valores[-1]/valores[-2]-1)*100) if len(valores)>1 else None
    return dict(id=_id(chave),nome=nome,un=un,tamanho=tam,dia=ult['day'],fornecedor=ult['fornecedor'],
                compras=len(compras),media=float(media),ultimo=float(valores[-1]),
                minimo=float(min(valores)),maximo=float(max(valores)),variacao=variacao,
                area=ult['area'],sub=ult['sub'] or '')


def _detalhe(resumo, linhas):
    dias,fornecedores = {},{}
    for r,conv in linhas:
        for grupos,chave in ((dias,r['day']),(fornecedores,r['sid'])):
            g = grupos.setdefault(chave,dict(dia=r['day'],fornecedor=r['fornecedor'],
                                            total=0,qtd=D(0),compras=set(),ultimo_id=None))
            g['total'] += r['total']
            g['qtd'] += conv[6]
            g['compras'].add(r['compra'])
            g['dia'] = r['day']
            if g['ultimo_id'] != r['compra']:
                g.update(ultimo_id=r['compra'],soma=0,volume=D(0))
            g['soma'] += r['total']
            g['volume'] += conv[6]
    def finalizar(g):
        return dict(dia=g['dia'],fornecedor=g['fornecedor'],compras=len(g['compras']),
                    preco=float(g['total']/g['qtd']),ultimo=float(g['soma']/g['volume']))
    return dict(resumo=resumo,dias=[finalizar(g) for g in dias.values()],
                fornecedores=sorted((finalizar(g) for g in fornecedores.values()),key=lambda f:f['ultimo']),
                linhas=[_linha(r,conv) for r,conv in reversed(linhas)])


def consulta(c, q):
    ini,fim = periodo(q)
    if ini>fim:
        raise ValueError('A data inicial precisa vir antes da data final.')
    busca = nome_norm(q.get('q')).split()
    grupos,pendentes,fornecedores = defaultdict(list),{},{}
    por_medida = False  # kg só quando a nota cobra em kg (carnes); embalagem fechada é unidade/pacote
    detalhe = q.get('grupo')
    sql = _SQL + ' ORDER BY p.day,p.id,i.id'
    for r in c.execute(sql,(ini,fim)):
        fornecedores[r['sid']] = r['fornecedor']
        if q.get('fornecedor') and str(r['sid'])!=str(q['fornecedor']):
            continue
        if q.get('area') and q['area']!=r['area']:
            continue
        if q.get('sub') and (r['sub'] or '')!=('' if q['sub']=='-' else q['sub']):
            continue
        if q.get('origem') and q['origem']!=r['source']:
            continue
        conv = _converter(r,por_medida)
        nome,_,_,_,_,erro,_,un,tam = conv
        if busca:
            alvo = nome_norm(' '.join([nome,r['description'],r['cadastro'],r['code'] or '',r['fornecedor']]))
            if not all(p in alvo for p in busca):
                continue
        if erro:
            chave = (r['sid'],r['code'],r['description'],r['unit'])
            pendentes[chave] = (r,conv)
        else:
            grupos[nome_norm(nome),un,tam].append((r,conv))
    if detalhe:
        for chave,linhas in grupos.items():
            if _id(chave)==detalhe:
                return _detalhe(_resumo(chave,linhas),linhas)
        raise ValueError('Este grupo mudou. Atualize a lista.')
    revisao = q.get('filtro')=='revisar'
    if revisao:
        lista = [_linha(*x) for x in pendentes.values()]
        lista.sort(key=lambda i:i['dia'],reverse=True)
    else:
        lista = [_resumo(k,linhas) for k,linhas in grupos.items()]
        filtro = q.get('filtro')
        if filtro=='alta':
            lista = [i for i in lista if (i['variacao'] or 0)>0]
        if filtro=='queda':
            lista = [i for i in lista if (i['variacao'] or 0)<0]
        if filtro=='repetidos':
            lista = [i for i in lista if i['compras']>1]
        lista.sort(key=lambda i:nome_norm(i['nome']))
        ordem = q.get('ordem','recente')
        if ordem in ('alta','queda'):
            sinal = 1 if ordem=='alta' else -1
            lista.sort(key=lambda i:(i['variacao'] is None,-sinal*(i['variacao'] or 0)))
        elif ordem=='sub':
            lista.sort(key=lambda i:(i['area'],i['sub']=='',i['sub'],nome_norm(i['nome'])))
        elif ordem!='nome':
            lista.sort(key=lambda i:i[{'compras':'compras','preco':'ultimo'}.get(ordem,'dia')],reverse=True)
    pagina = min(max(0,int(q.get('pagina') or 0)),max(0,(len(lista)-1)//POR_PAGINA))
    ini_pag = pagina*POR_PAGINA
    return dict(lista=lista[ini_pag:ini_pag+POR_PAGINA],quantidade=len(lista),pagina=pagina,
                por_pagina=POR_PAGINA,pendentes=len(pendentes),produtos=len(grupos),
                fornecedores=sorted([dict(id=k,nome=v) for k,v in fornecedores.items()],key=lambda x:x['nome']))


# ---------------------------------------------------------------- rotas
get('/api/precos')(consulta)
post('/api/preco-regra')(regra)
