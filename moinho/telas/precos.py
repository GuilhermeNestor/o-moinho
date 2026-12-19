"""Tela Preços: comparação de preços."""
from moinho.cadastro.separacao import tamanho_incerto
from moinho.rotas import get, post
from collections import defaultdict
import hashlib
from moinho.cadastro.classificador import nome_norm
from moinho.cadastro.embalagem import D, MEDIDA, _embalagem, _medida, _rotulo, interpretar
from moinho.nucleo.valores import numero
from moinho.telas.base import POR_PAGINA, janela_media, periodo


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
       s.name fornecedor,s.id sid,pr.id pid,pr.name cadastro,COALESCE(ia.area,pr.area) area,
       CASE WHEN ia.area IS NULL THEN pr.sub ELSE '' END sub,
       t.unidade ut,t.fator ft,r.nome,r.base,r.fator,r.tamanho,
       an.base_id,bs.nome base_nome,an.tipo,mc.nome marca,an.medida,an.quantidade,
       an.tamanho tam_an,an.embalagem,an.situacao,an.motivo
FROM purchases p JOIN items i ON i.purchase_id=p.id
JOIN products pr ON pr.id=i.product_id JOIN suppliers s ON s.id=p.supplier_id
LEFT JOIN item_area ia ON ia.item_id=i.id
LEFT JOIN preco_tributacao t ON t.item_id=i.id
LEFT JOIN preco_regras r ON r.fornecedor=s.id AND r.codigo=COALESCE(i.code,'')
    AND r.descricao=i.description AND r.unidade=i.unit
LEFT JOIN analise_item an ON an.product_id=pr.id
LEFT JOIN bases bs ON bs.id=an.base_id
LEFT JOIN marcas mc ON mc.id=an.marca_id
WHERE p.status='active' AND i.sem_custo=0 AND i.total>0 AND CAST(i.qty AS REAL)>0
"""

CAIXAS = {'CX','CXA','CAIXA','FD','FDO','FARDO'}   # unidades da nota que trazem várias unidades dentro
SEM_TIPO, SEM_MARCA = 'Sem tipo', 'Sem marca'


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


def _com_analise(r):
    """O item tem análise com tamanho confiável e nenhuma regra manual de preço?
    Item para conferir por tamanho/embalagem usa a conversão antiga até o usuário corrigir."""
    return (r['base_id'] is not None and not r['nome']
            and (r['situacao'] == 'certo' or not tamanho_incerto(r['motivo'])))


def _converter_analise(r, legado):
    """Conversão de um item analisado: o preço sai por unidade/pacote ou por kg, nunca por litro.
    Caixa/fardo divide pela embalagem da análise (LT12 = 12); sem embalagem usa a conversão antiga."""
    qtd = D(r['qty'])
    un = (r['unit'] or '').upper()
    emb = int(r['embalagem'] or 1)
    peso = un == 'KG'
    unidades = None
    if un in CAIXAS:
        unidades = qtd*emb if emb>1 else None
    elif peso or un not in ('L','LT','LTS','ML','G','GR'):
        unidades = qtd
    erro = ''
    if unidades is None:
        unidades, erro = legado[6], legado[5]
    elif legado[5] and 'tributável' in legado[5]:
        # A própria NF-e (quantidade tributável) contradiz a embalagem da descrição: o usuário confere.
        erro = legado[5]
    destino = 'KG' if peso else 'UN'
    rotulo = '' if peso else (r['tam_an'] or '')
    fator = unidades/qtd
    return r['base_nome'],destino,fator,rotulo,'Análise do item',erro,unidades,destino,rotulo


def _chave_analise(r, conv):
    if conv[7]=='KG':
        return (r['base_id'],'kg','')
    q = D(r['quantidade']) if r['quantidade'] else D(0)
    return (r['base_id'],r['medida'] or '',f'{q.normalize():f}' if q else '')


def _linha(r, conv):
    nome,base,fator,tam,fonte,erro,qtd,un,_ = conv
    return dict(id=r['id'],compra=r['compra'],dia=r['day'],fornecedor=r['fornecedor'],
                descricao=r['description'],origem=r['source'],area=r['area'],codigo=r['code'],
                qtd=r['qty'],unidade=r['unit'],total=r['total'],nome=nome,base=base,
                fator=float(fator),tamanho=tam,fonte=fonte,erro=erro,quantidade=float(qtd),
                un=un,preco=float(r['total']/qtd) if qtd and not erro else None,
                trib=r['ut'],ftrib=float(r['ft']) if r['ft'] else None,
                marca=r['marca'] or '',tipo=r['tipo'] or '',product_id=r['pid'])


def _id(chave):
    return hashlib.sha256(repr(chave).encode()).hexdigest()[:24]


def _por_compra(linhas):
    """Preço por unidade de cada compra, na ordem das linhas: [(compra, dia, preço, linha de maior valor)]."""
    compras = {}
    for r,conv in linhas:
        g = compras.setdefault(r['compra'],[r['day'],0,D(0),r])
        g[1] += r['total']
        g[2] += conv[6]
        if r['total']>g[3]['total']:
            g[3] = r
    return [(cid,g[0],g[1]/g[2],g[3]) for cid,g in compras.items()]


def _media(linhas):
    unidades = sum((conv[6] for _,conv in linhas),D(0))
    return float(sum(r['total'] for r,_ in linhas)/unidades) if linhas else None


def _menor(todas):
    """Menor preço por compra em todo o histórico (empate: a compra mais recente)."""
    melhor = None
    for _,dia_,valor,r in _por_compra(todas):
        if melhor is None or valor<=melhor[0]:
            melhor = (valor,dia_,r)
    if melhor is None:
        return None
    return dict(valor=float(melhor[0]),dia=melhor[1],marca=melhor[2]['marca'] or '',fornecedor=melhor[2]['fornecedor'])


def _resumo(chave, linhas, janela=(), todas=(), rotulo=''):
    # Linhas já ordenadas por data, compra e item. Empates seguem a ordem de lançamento.
    nome = linhas[0][1][0]
    _,_,_,_,_,_,_,un,tam = linhas[0][1]
    compras = _por_compra(linhas)
    valores = [float(v) for _,_,v,_ in compras]
    ult = linhas[-1][0]
    variacao = (valores[-1]/valores[-2]-1)*100 if len(valores)>1 else None
    analisado = _com_analise(ult)
    return dict(id=_id(chave),nome=nome,un=un,tamanho=tam,dia=ult['day'],fornecedor=ult['fornecedor'],
                compras=len(compras),media=_media(janela),ultimo=valores[-1],
                minimo=min(valores),maximo=max(valores),variacao=variacao,
                area=ult['area'],sub=ult['sub'] or '',produto=nome,product_id=ult['pid'],
                marcas=len({r['marca'] for r,_ in linhas if r['marca']}),
                conferir=not analisado or any(r['situacao']=='conferir' for r,_ in linhas),
                media_rotulo=rotulo,menor=_menor(todas or linhas))


def _quebra(campo, vazio, linhas, janela, todas):
    """Resumo por marca ou por tipo (campo da análise). Itens sem análise não geram quebra."""
    nomes = {r[campo] or vazio for r,_ in linhas}
    if nomes<={vazio}:
        return []
    saida = []
    for nome in sorted(nomes):
        meus = [x for x in linhas if (x[0][campo] or vazio)==nome]
        compras = _por_compra(meus)
        saida.append(dict(nome=nome,media=_media([x for x in janela if (x[0][campo] or vazio)==nome]),
                          ultimo=float(compras[-1][2]),
                          menor=float(min(v for _,_,v,_ in _por_compra([x for x in todas if (x[0][campo] or vazio)==nome]))),
                          compras=len(compras),dia=compras[-1][1]))
    return saida


def _detalhe(resumo, linhas, janela=(), todas=()):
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
    analisado = _com_analise(linhas[0][0])
    return dict(resumo=resumo,dias=[finalizar(g) for g in dias.values()],
                fornecedores=sorted((finalizar(g) for g in fornecedores.values()),key=lambda f:f['ultimo']),
                por_marca=_quebra('marca',SEM_MARCA,linhas,janela,todas or linhas) if analisado else [],
                por_tipo=_quebra('tipo',SEM_TIPO,linhas,janela,todas or linhas) if analisado else [],
                linhas=[_linha(r,conv) for r,conv in reversed(linhas)])


def consulta(c, q):
    """Lista de preços (ou, com `grupo`, o detalhe de um produto + tamanho; com filtro 'revisar', os itens a conferir).
    Itens analisados juntam todas as marcas e tipos do mesmo produto e tamanho. A média usa a janela
    escolhida em Configurações; o menor valor vem de todo o histórico."""
    ini,fim = periodo(q)
    if ini>fim:
        raise ValueError('A data inicial precisa vir antes da data final.')
    j_ini,j_fim,rotulo = janela_media(c,ini,fim)
    busca = nome_norm(q.get('q')).split()
    visiveis,janela,todas = defaultdict(list),defaultdict(list),defaultdict(list)
    pendentes,fornecedores = {},{}
    por_medida = False  # kg só quando a nota cobra em kg (carnes); embalagem fechada é unidade/pacote
    detalhe = q.get('grupo')
    for r in c.execute(_SQL + ' ORDER BY p.day,p.id,i.id'):
        no_periodo = ini<=r['day']<=fim
        if no_periodo:
            fornecedores[r['sid']] = r['fornecedor']
        conv = _converter(r,por_medida)
        if _com_analise(r):
            conv = _converter_analise(r,conv)
            chave = _chave_analise(r,conv)
        else:
            chave = (nome_norm(conv[0]),conv[7],conv[8])
        nome,_,_,_,_,erro,_,un,tam = conv
        filtros = True
        if q.get('fornecedor') and str(r['sid'])!=str(q['fornecedor']):
            filtros = False
        if q.get('area') and q['area']!=r['area']:
            filtros = False
        if q.get('sub') and (r['sub'] or '')!=('' if q['sub']=='-' else q['sub']):
            filtros = False
        if q.get('origem') and q['origem']!=r['source']:
            filtros = False
        if filtros and busca:
            alvo = nome_norm(' '.join([nome,r['description'],r['cadastro'],r['code'] or '',r['fornecedor']]))
            filtros = all(p in alvo for p in busca)
        passa = filtros and no_periodo
        if erro:
            if passa:
                pendentes[(r['sid'],r['code'],r['description'],r['unit'])] = (r,conv)
            continue
        todas[chave].append((r,conv))
        if passa:
            visiveis[chave].append((r,conv))
        if filtros and j_ini<=r['day']<=j_fim:
            janela[chave].append((r,conv))
    grupos = visiveis
    if detalhe:
        for chave,linhas in grupos.items():
            if _id(chave)==detalhe:
                return _detalhe(_resumo(chave,linhas,janela[chave],todas[chave],rotulo),linhas,janela[chave],todas[chave])
        raise ValueError('Este grupo mudou. Atualize a lista.')
    revisao = q.get('filtro')=='revisar'
    if revisao:
        lista = [_linha(*x) for x in pendentes.values()]
        lista.sort(key=lambda i:i['dia'],reverse=True)
    else:
        lista = [_resumo(k,linhas,janela[k],todas[k],rotulo) for k,linhas in grupos.items()]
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
