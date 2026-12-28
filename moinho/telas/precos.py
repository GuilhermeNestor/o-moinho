"""Tela Preços: comparação de preços."""
from moinho.cadastro.separacao import generico, tamanho_incerto
from moinho.rotas import get, post
from collections import defaultdict
from datetime import date
import hashlib
import re
from moinho.cadastro.classificador import CORTES, expandir, nome_norm
from moinho.cadastro.embalagem import D, MEDIDA, _embalagem, _medida, _rotulo, interpretar
from moinho.nucleo.banco import inicio_mes
from moinho.nucleo.valores import numero
from moinho.telas.base import POR_PAGINA, hoje, janela_media, periodo, periodo_anterior
from moinho.telas.vendas import _pessoas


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

CAIXAS = {'CX','CXS','CXA','CAIXA','FD','FDO','FARDO','EB','EXB'}   # unidades da nota com várias unidades dentro
DUZIAS = {'DZ','DUZ','DUZIA'}
# unidades tributáveis do XML que contam peças (GR e LT ficam de fora: podem ser grama e litro)
TRIB_PECAS = {'UN','UND','UNID','UNIDADE','PC','PCA','PEC','PECA','GF','GFA','GAR','FR','LAT','LATA'}
SEM_TIPO, SEM_MARCA = 'Sem tipo', 'Sem marca'
PECAS = {'UN','UND','UNID','UNI','PC','PÇ','PEC','PCA','PECA','GF','LATA','FR'}
EM_PACOTE = ('Marmitex','Copo','Copo isopor','Copo descartável')   # vendidos em pacotes de dezenas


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


def _fator_xml(r):
    """Unidades por unidade comercial segundo a quantidade tributável do XML (inteiro, 2 ou mais), ou 0.
    Fator 1 não informa nada: muito fornecedor repete a quantidade comercial."""
    f = D(r['ft']) if r['ft'] else D(0)
    return int(f) if (r['ut'] or '').upper() in TRIB_PECAS and 1 < f <= 10000 and f == int(f) else 0


def _converter_analise(r, legado):
    """Conversão de um item analisado: o preço sai por unidade/pacote ou por kg, nunca por litro.
    Vale a quantidade tributável do XML; sem ela, a embalagem da análise (LT12 = 12); dúzia = 12.
    Caixa/fardo sem nenhuma das duas usa a conversão antiga."""
    qtd = D(r['qty'])
    un = re.sub(r'[^A-ZÇ]','',(r['unit'] or '').upper())    # 'CX021' é caixa
    emb = int(r['embalagem'] or 1)
    peso = un == 'KG'
    xml = 0 if peso else _fator_xml(r)
    if emb <= 1 and un not in CAIXAS|DUZIAS|PECAS:
        xml = 0     # pacote 'POLPA 1KG' com 10 sachês no XML continua sendo 1 pacote de 1 kg
    unidades = None
    erro = ''
    if xml:
        unidades = qtd*xml
        # só há dúvida real quando o XML não é um múltiplo da embalagem da descrição (4x6 = 24 confere)
        if emb > 1 and xml % emb:
            erro = 'Quantidade tributável e descrição divergem.'
    elif un in DUZIAS:
        unidades = qtd*(emb if emb > 1 else 12)
    elif un in CAIXAS or (un=='DP' and emb>1):
        unidades = qtd*emb if emb>1 else None
    elif peso or un not in ('L','LT','LTS','ML','G','GR'):
        unidades = qtd
    if unidades is None:
        unidades, erro = legado[6], legado[5]
    elif not xml and legado[5] and 'tributável' in legado[5]:
        # A própria NF-e (quantidade tributável) contradiz a embalagem da descrição: o usuário confere.
        erro = legado[5]
    elif not xml and qtd < emb and r['base_nome'] in EM_PACOTE and 'menor que a embalagem' in legado[5]:
        erro = legado[5]   # 6 UN de 'marmitex 50 unid.' são 6 pacotes: não é preço por unidade
    destino = 'KG' if peso else 'UN'
    rotulo = '' if peso else (r['tam_an'] or '')
    fator = unidades/qtd
    return r['base_nome'],destino,fator,rotulo,'Análise do item',erro,unidades,destino,rotulo


def _chave_analise(r, conv):
    if conv[7]=='KG':
        return (r['base_id'],'kg','')
    q = D(r['quantidade']) if r['quantidade'] else D(0)
    return (r['base_id'],r['medida'] or '',f'{q.normalize():f}' if q else '')


def _agrupar(r, por_medida=False):
    """Conversão da linha e o grupo em que ela entra: (conv, chave)."""
    conv = _converter(r,por_medida)
    if _com_analise(r):
        conv = _converter_analise(r,conv)
        return conv, _chave_analise(r,conv)
    return conv, (nome_norm(conv[0]),conv[7],conv[8])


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
        conv,chave = _agrupar(r,por_medida)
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


# ---------------------------------------------------------------- preços que subiram (Início)
def _mistura_unidades(linhas):
    """Uma compra por pacote/caixa e outra por peça, as duas contadas como '1': não dá para comparar."""
    tipos = {(r['unit'] or '').upper() in PECAS for r,conv in linhas if conv[7]=='UN' and conv[2]==1}
    return len(tipos)>1


def altas(c, ini, fim, limite=0.10):
    """Grupos (como na tela Preços, separando o tipo) cuja última compra no período ficou mais cara que a média
    anterior na janela escolhida. Do maior para o menor impacto: aumento por unidade x quantidade do período."""
    j_ini,j_fim = janela_media(c,ini,fim)[:2]
    grupos = defaultdict(list)
    for r in c.execute(_SQL + ' ORDER BY p.day,p.id,i.id'):
        duvida = not r['nome'] and r['base_id'] is not None and tamanho_incerto(r['motivo']) and r['situacao']!='certo'
        if duvida or generico(r['description']) or generico(r['cadastro']):
            continue
        conv,chave = _agrupar(r)
        if not conv[5]:
            grupos[(chave,r['tipo'] or '')].append((r,conv))
    saida = []
    for (_,tipo),linhas in grupos.items():
        if _mistura_unidades(linhas):
            continue
        compras = _por_compra(linhas)
        cid,dia_,agora,ultima = compras[-1]
        if len(compras)<2 or not ini<=dia_<=fim:
            continue
        antes = {x[0] for x in compras[:-1] if j_ini<=x[1]<=j_fim and x[1]<dia_}
        base = _media_exata([x for x in linhas if x[0]['compra'] in antes])
        if not base or agora/base-1<=D(str(limite)):
            continue
        quantidade = sum((conv[6] for r,conv in linhas if ini<=r['day']<=fim), D(0))
        conv = linhas[-1][1]
        nome = ' · '.join(x for x in (conv[0],tipo,conv[8]) if x)
        saida.append(dict(nome=nome,unidade='kg' if conv[7]=='KG' else 'un',antes=round(base),agora=round(agora),
                          variacao=float(round((agora/base-1)*100,1)),impacto=round((agora-base)*quantidade),
                          dia=dia_,fornecedor=ultima['fornecedor']))
    return sorted(saida,key=lambda a:(-a['impacto'],-a['variacao']))


def _media_exata(linhas):
    unidades = sum((conv[6] for _,conv in linhas),D(0))
    return sum(r['total'] for r,_ in linhas)/unidades if unidades else None


# ---------------------------------------------------------------- carnes compradas
GRAFIA = {'linguica':'Linguiça','contra file':'Contrafilé','contrafile':'Contrafilé','fraldao':'Fraldão',
          'coxao':'Coxão','acem':'Acém','musculo':'Músculo','carre':'Carré','mignon':'Filé mignon'}
COM_ESPECIE = ('Bisteca','Costela','Picanha','Paleta','Carne','Outras carnes')   # existem bovina e suína
NAO_CARNE = re.compile(r'\b(?:ovos?|queijo|pao|carvao|lenha|acendedor|caldo|tempero|sal|batata|empadao|pastel|molho)\b')


def _corte(r):
    """Nome do corte: o produto da separação; 'Carne' genérica usa o corte escrito na descrição."""
    texto = expandir(r['description'])
    nome = r['base_nome']
    if nome in (None,'Carne'):
        achado = CORTES.search(texto)
        termo = achado.group().rstrip('s') if achado else ''
        nome = GRAFIA.get(termo,termo.capitalize()) or nome or 'Outras carnes'
    if nome in COM_ESPECIE and re.search(r'\bsuin',texto):
        nome += ' suína'
    return nome


def _carnes_no(c, ini, fim):
    """{corte: [kg, centavos]} comprados no período: o que a nota cobra por kg e pacotes de peso conhecido."""
    cortes = defaultdict(lambda: [D(0),0])
    for r in c.execute(_SQL + ' AND p.day BETWEEN ? AND ? ORDER BY p.day,p.id,i.id',(ini,fim)):
        if not (r['area']=='Churrasqueira' or (r['area']=='Cozinha' and r['sub']=='Proteínas')):
            continue
        if NAO_CARNE.search(expandir(r['description'])):
            continue
        conv,_ = _agrupar(r)
        kg = D(0)
        if not conv[5] and conv[7]=='KG':
            kg = conv[6]
        elif not conv[5] and _com_analise(r) and r['medida']=='g' and r['quantidade']:
            kg = conv[6]*D(r['quantidade'])/1000
        if kg>0:
            g = cortes[_corte(r)]
            g[0] += kg
            g[1] += r['total']
    return cortes


def carnes(c, q):
    """Carnes compradas no período (compra, não consumo): kg, R$/kg, variação contra o período anterior."""
    ini,fim = periodo(q)
    atual = _carnes_no(c,ini,fim)
    comp = periodo_anterior(ini,fim,hoje(),inicio_mes(c))
    antes = _carnes_no(c,comp[0],comp[1]) if comp else {}
    lista = []
    for nome,(kg,total) in atual.items():
        preco = total/kg
        base = antes[nome][1]/antes[nome][0] if nome in antes else None
        lista.append(dict(nome=nome,kg=float(round(kg,3)),preco=round(preco),total=total,
                          variacao=float(round((preco/base-1)*100,1)) if base else None))
    kg = sum((x[0] for x in atual.values()),D(0))
    dias,tipos = _pessoas(c,ini,fim)
    pessoas = sum(t['quantidade'] for t in tipos)
    # só divide quando as vendas lançadas cobrem o período: 6 dias de vendas contra um mês de compras enganam
    decorridos = (date.fromisoformat(comp[2])-date.fromisoformat(ini)).days+1 if comp else 0
    cobre = bool(decorridos) and dias >= 0.7*decorridos
    return dict(lista=sorted(lista,key=lambda x:-x['total']),kg=float(round(kg,3)),
                total=sum(x['total'] for x in lista),pessoas=pessoas,dias=dias,
                kg_pessoa=float(round(kg/pessoas,3)) if cobre and pessoas and kg else None,
                anterior=dict(inicio=comp[0],fim=comp[1]) if comp else None)


# ---------------------------------------------------------------- rotas
get('/api/precos')(consulta)
get('/api/carnes')(carnes)
post('/api/preco-regra')(regra)
