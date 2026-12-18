"""Comparação de itens de compra. O catálogo e os lançamentos originais são preservados."""
import hashlib
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal
from functools import lru_cache

from classificador import nome_norm
from fiscal import numero
from relatorios import periodo, POR_PAGINA

D = Decimal
UNIDADES = {
    'UN': ('UN', 'UND', 'UNID', 'UNIDADE', 'UNIDADES', 'UNS', 'PC', 'PÇ', 'PCA', 'PECA', 'FR', 'GF', 'LATA'),
    'KG': ('KG', 'KGS', 'K', 'QUILO', 'KILO'),
    'G': ('G', 'GR', 'GRS', 'GRAMAS'),
    'L': ('L', 'LT', 'LTS', 'LITRO', 'LITROS'),
    'ML': ('ML', 'MLS'),
    'CX': ('CX', 'CXS', 'CXA', 'CAIXA', 'CAIXAS', 'FD', 'FARDO', 'FDS', 'FDO', 'PACK', 'DISPLAY'),
    'PCT': ('PCT', 'PCTE', 'PT', 'PACOTE', 'SC', 'SACO', 'BD', 'BALDE', 'GL', 'GALAO'),
    'DZ': ('DZ', 'DUZ', 'DUZIA'),
}
SIGLAS = {v: k for k, vs in UNIDADES.items() for v in vs}
MEDIDA = re.compile(r'(?<![\d.,])(\d{1,6}(?:[.,]\d{1,5})?)\s*(litros?|lts?|mls?|l|kgs?|grs?|g|gramas?)\b')
MARCAS = re.compile(
    r'\b(?:lider|lar|italac|piracanjuba|parmalat|tirol|frimesa|ninho|batavo|elege|'
    r'lactobom|languiru|aurora|castrolanda|cativa|santa clara|quata|betania|camponesa|'
    r'polly|parati|sabor sul|rampineli|todeschini|galo|camil|tio joao|namorado|'
    r'urbano|prato fino|cepera|hemmer|dusul|portobello|heinz|quero|fugini|marajoara|'
    r'uniao|alto alegre|da barra|coamo|sadia|perdigao|seara|nestle|mococa|itambe)\b')
EMBALAGEM = r'(?:cx|caixa|fardo|fd|fdo|pack|pct|pcte|pacote|unid(?:ades?)?|und|un|unds|unids)'
NOMES = {
    'acucar':'Açúcar', 'acucar cristal':'Açúcar cristal', 'acucar refinado':'Açúcar refinado',
    'arroz arborio':'Arroz arbório', 'feijao':'Feijão', 'feijao carioca':'Feijão carioca',
    'feijao branco':'Feijão branco', 'feijao preto':'Feijão preto', 'macarrao':'Macarrão',
    'macarrao espaguete':'Macarrão espaguete', 'oleo de soja':'Óleo de soja',
    'pao de alho':'Pão de alho', 'azeitona sem caroco':'Azeitona sem caroço',
    'azeitona com caroco':'Azeitona com caroço', 'agua mineral':'Água mineral',
    'cafe':'Café', 'cafe em po':'Café em pó', 'leite em po':'Leite em pó',
}
LEITE = re.compile(r'^leite\b')
TIPO_LEITE = re.compile(r'\b(?:cond\w*|coco|soja|aveia|amendoas?|po|fermentado|'
                        r'achocolatado|choc\w*|morango|sabor|doce|creme|composto|bebida|'
                        r'cabra|bufala|infantil|vegetal|evaporado|modificado|caramelo|talhado|'
                        r'mel|rosas|magnesia|tigre|amendoim|arroz|castanha|proteico|de)\b')


def _nome(texto):
    """Retira marcas conhecidas e termos de embalagem. Preserva variedades e derivados."""
    s = nome_norm(texto)
    s = re.sub(r'\b(?:c|com) (?:tampa|tampinha)\b', '', s)
    s = re.sub(r'\b' + EMBALAGEM + r'\b', ' ', s)
    s = ' '.join(s.split())
    sem_marca = ' '.join(MARCAS.sub(' ', s).split()) or s
    sem_marca = re.sub(r'^leite de vaca\b','leite',sem_marca)
    sem_marca = re.sub(r'^leite (?:longa vida|uht|uat|uhtint|int|integral)\b', 'leite', sem_marca).strip()
    sem_marca = ' '.join(sem_marca.split())
    if LEITE.match(sem_marca) and not TIPO_LEITE.search(sem_marca):
        if re.search(r'\b(?:semi\s*desn\w*|semi)\b', sem_marca):
            tipo = ' semidesnatado'
        elif re.search(r'\bdesn\w*', sem_marca):
            tipo = ' desnatado'
        else:
            tipo = ''
        if re.search(r'\b(?:zero|sem|s|0) lac\w*|\b(?:zero|z)lac\w*', sem_marca):
            tipo += ' sem lactose'
        elif 'lactose' in sem_marca:
            tipo += ' ' + sem_marca.split('leite', 1)[1].strip()
        return 'Leite' + tipo
    sem_marca = re.sub(r'\bcond\b', 'condensado', sem_marca)
    return NOMES.get(sem_marca, sem_marca.capitalize())


def _texto(v):
    return unicodedata.normalize('NFKD', v.lower().replace('×','x')).encode('ascii','ignore').decode()


def _medida(v):
    n, u = v
    n = D(n.replace(',', '.'))
    u = SIGLAS.get(u.upper(), u.upper())
    if u in ('G','ML'):
        n /= 1000
        u = 'KG' if u == 'G' else 'L'
    return n, u


def _rotulo(n, u):
    if n < 1:
        n, u = n * 1000, ('g' if u == 'KG' else 'ml')
    return f"{format(n.normalize(), 'f').replace('.', ',')} {u.replace('KG','kg')}"


@lru_cache(maxsize=16384)
def _embalagem(texto):
    """Identifica tamanho da unidade e contagem, sem usar preço para adivinhar volumes."""
    s = _texto(texto)
    s = re.sub(r'(?<=\d)\s*[x*]\s*(?=\d)', ' x ', s)
    s = re.sub(r'(?<=\d)(?=(?:un|und|unid|kg|g|ml|lt|l)x\d)', ' ', s)
    s = re.sub(r'\b(kg|g|ml|lt|l|un|und|unid)x(?=\d)', r'\1 x ', s)
    tamanhos = [_medida(m.groups()) for m in MEDIDA.finditer(s)]
    tamanho = _rotulo(*tamanhos[0]) if tamanhos and tamanhos[0][0] > 0 else ''
    erro = 'Confira os tamanhos da embalagem.' if len(tamanhos)>1 or (tamanhos and not tamanho) else ''
    s = MEDIDA.sub(' medida ', s)
    s = re.sub(r'\b(?:c\s*/|com)\s*(?=\d+\s*x)', ' ', s)
    s = re.sub(r'(\d+)\s*(?:un|und|unid)\s*x\s*medida\b',r'\1 x medida',s)
    contagens = []
    def guardar(m):
        a = [int(x) for x in re.findall(r'\d+',m.group())]
        contagens.append(a)
        return ' '
    # 10x12 UN, 10x12x1 L, 12x1 L, 1 L x 12 e C/12.
    s = re.sub(r'(?<![\d.,])\d{1,5}\s*x\s*\d{1,5}(?:\s*x\s*medida)?(?!\d)(?!\s*(?:cm|mm|m)\b)', guardar, s)
    s = re.sub(r'(?<![\d.,])\d{1,5}\s*x\s*medida\b|\bmedida\s*x\s*\d{1,5}\b', guardar, s)
    s = re.sub(r'\b(?:c\s*[/\\]\s*|com\s+|cx\s*/?\s*|fd\s*/?\s*|caixa\s+|fardo\s+)(\d{1,5})(?=\s*(?:un\w*)?\b)', guardar, s)
    s = re.sub(r'(?<![\d.,])\d{1,5}\s*(?:unid(?:ades?)?|und|un|unds|unids|u|pack|pk)\b', guardar, s)  # 6U, 6 Pack
    s = re.sub(r'\bmedida\b',' ',s)
    if len(contagens)>1 or any(n<1 for grupo in contagens for n in grupo):
        erro = 'Confira a quantidade por embalagem.'
    conta = contagens[0] if contagens else []
    fator = (conta[0] * conta[-1] if len(conta)==2 else conta[0]) if conta else None
    dupla = tuple(conta) if len(conta)==2 else ()
    if dupla and not tamanho and not re.search(r'\b(?:leite|un|und|unid|unidades)\b',nome_norm(texto)):
        erro = 'Confira se os números são dimensões ou quantidades.'
    return _nome(s), tamanho, fator, dupla, erro


@lru_cache(maxsize=32768)
def interpretar(descricao, unidade, ut='', ft='', cadastro=''):
    """Saída: nome, base, fator por unidade comercial, tamanho, origem e pendência."""
    nome, tam, quantidade, _, erro = _embalagem(descricao)
    if cadastro and nome_norm(cadastro) != nome_norm(descricao):
        nome = _embalagem(cadastro)[0] or nome
    nome = nome or descricao.strip().capitalize() or 'Sem descrição'
    sigla = _texto(unidade).upper().replace('.','').strip()
    cod = re.fullmatch(r'(CX|FD|PCT|FDO|CXS|CXA|PC[T]?E)[ /-]?(\d{1,5})',sigla)
    if cod:
        if quantidade and quantidade != int(cod[2]):
            erro = 'A unidade da nota diverge da descrição.'
        quantidade = int(cod[2])
        sigla = cod[1]
    un = SIGLAS.get(sigla,sigla)
    trib = SIGLAS.get(ut.upper())
    ftrib = D(ft) if ft else D(0)
    fonte = 'Unidade da compra'
    if un in ('KG','G'):
        fator, base = _medida(('1',un))
        if tam.split()[-1:] and tam.split()[-1] in ('ml','L'):
            return nome, base, fator, '', fonte, 'A nota cobra em kg, mas a descrição fala em volume. Confira a unidade.'
        return nome, base, fator, '', fonte, ''
    if un in ('ML','L'):  # líquido cobrado por volume: o preço sai por unidade de 1 L
        fator, _ = _medida(('1',un))
        return nome, 'UN', fator, '1 L', 'Volume da nota (1 unidade = 1 L)', ''
    if un == 'DZ':
        return nome,'UN',D(12),tam,'Dúzia',''
    fator, base = D(1), 'UN'
    if un == 'UN':
        if trib=='UN' and 1<ftrib<=1000000 and ftrib==int(ftrib):
            if not erro and quantidade and quantidade != ftrib:
                erro = 'Quantidade tributável e descrição divergem.'
            return nome,base,ftrib,tam,'Conversão do XML',erro
        # Uma descrição de atacado também aparece em notas já faturadas em unidades.
        if quantidade and quantidade > 1:
            fonte = 'Quantidade já em UN'
            if re.search(r'\b(?:cx|caixa|fardo|fd|pack|pct|pacote)\b', nome_norm(descricao)):
                erro = 'A descrição indica um pacote, mas a nota cobra em UN.'
    elif un in ('CX','PCT'):
        if trib=='UN' and (ftrib<1 or ftrib!=int(ftrib)):
            erro = 'Confira a conversão de unidades do XML.'
        elif trib=='UN' and ftrib>=1 and ftrib==int(ftrib):
            if not erro and quantidade and quantidade != ftrib:
                erro = 'Quantidade tributável e descrição divergem.'
            fator, fonte = ftrib, 'Conversão do XML'
        elif quantidade:
            fator, fonte = D(quantidade), 'Embalagem na descrição'
            if trib in ('KG','G','ML','L') and ftrib and tam:
                peso, medida = _medida(MEDIDA.fullmatch(tam.lower()).groups())
                mult, medida_xml = _medida(('1',trib))
                if medida == medida_xml and abs(peso*fator - mult*ftrib)>D('0.0001'):
                    erro = 'Medida do XML e descrição divergem.'
        elif trib in ('KG','G') and tam.split()[-1:] and tam.split()[-1] in ('ml','L'):
            erro = 'Quantas unidades vêm em cada caixa ou fardo?'  # bebida: peso do XML não serve de preço
        elif trib in ('KG','G','ML','L') and ftrib:
            mult, base = _medida(('1',trib))
            fator, fonte = mult*ftrib, 'Medida do XML'
            if tam:
                peso, medida = _medida(MEDIDA.fullmatch(tam.lower()).groups())
                if medida==base and fator/peso == int(fator/peso):
                    fator, base = fator/peso, 'UN'
                elif medida==base:
                    erro = 'Confira a medida do XML e o tamanho da unidade.'
                else:
                    tam = ''
        elif un=='PCT':
            fonte = 'Uma embalagem'
        else:
            erro = 'Quantas unidades vêm em cada caixa ou fardo?'
    else:
        erro = 'Confira a unidade de venda.'
    if fator<=0 or fator>1000000:
        erro = 'Confira o fator de conversão.'
    if base=='L':  # o preço é sempre por unidade ou por kg, nunca por litro
        erro = erro or 'Informe quantas unidades vêm e o tamanho de cada uma.'
    return nome,base,fator,tam,fonte,erro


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
