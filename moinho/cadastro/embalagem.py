"""Leitura de embalagem, tamanho e nome sem marca para comparar preços."""
from decimal import Decimal
from functools import lru_cache
import re
import unicodedata
from moinho.cadastro.classificador import nome_norm


D = Decimal


UNIDADES = {
    'UN': ('UN', 'UND', 'UNID', 'UNIDADE', 'UNIDADES', 'UNS', 'PC', 'PÇ', 'PCA', 'PECA', 'FR', 'GF', 'LATA'),
    'KG': ('KG', 'KGS', 'K', 'QUILO', 'KILO'),
    'G': ('G', 'GR', 'GRS', 'GRAMAS'),
    'L': ('L', 'LT', 'LTS', 'LITRO', 'LITROS'),
    'ML': ('ML', 'MLS'),
    'CX': ('CX', 'CXS', 'CXA', 'CAIXA', 'CAIXAS', 'FD', 'FARDO', 'FDS', 'FDO', 'PACK', 'DISPLAY', 'EB', 'EXB'),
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
        if trib=='UN' and 1<ftrib<=1000000 and ftrib==int(ftrib):
            return nome,'UN',ftrib,tam,'Conversão do XML',''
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
            if not erro and quantidade and ftrib % quantidade:  # 4x6 e tributável 24 conferem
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
