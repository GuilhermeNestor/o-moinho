"""Leitura de tamanho (medida + quantidade) e de embalagem (quantas unidades vêm) na descrição.

Entende padrões como 1L, 500G, 250MLX24, 12X26G, LT12, 6P, 06 CP, CP 6, CX6, C/12, 6U, 6 Pack, SIXPACK,
T1X16, 4(6x270ml), 01X04X36 e o código de unidade da nota (CX021, DP4, PCT10, DZ).
O texto de entrada já vem em minúsculas e sem acento (ver `separacao.limpar`).
"""
# pylint: disable=too-many-instance-attributes,too-many-statements
from dataclasses import dataclass, field
from decimal import Decimal
import re


D = Decimal
NUM = r'\d+(?:[.,]\d+)?'
UNIDADES = {'kg': ('g', 1000), 'kgs': ('g', 1000), 'g': ('g', 1), 'gr': ('g', 1), 'grs': ('g', 1),
            'grama': ('g', 1), 'gramas': ('g', 1), 'ml': ('ml', 1), 'mls': ('ml', 1), 'l': ('ml', 1000),
            'lt': ('ml', 1000), 'lts': ('ml', 1000), 'litro': ('ml', 1000), 'litros': ('ml', 1000)}
TAMANHO = re.compile(r'(?<![\d.,])(' + NUM + r')\s*(kgs?|grs?|gramas?|g|mls?|litros?|lts?|l)(?![a-z0-9])')


@dataclass
class Medidas:
    """O que foi lido: tamanho da unidade, quantidade por embalagem e avisos."""

    medida: str = ''
    quantidade: Decimal | None = None
    embalagem: int = 1
    embalagem_achada: bool = False
    restante: str = ''
    extras: list = field(default_factory=list)      # características achadas aqui (ex.: '9 mm', 'Lata')
    conferir: list = field(default_factory=list)    # motivos para o usuário conferir
    folhas: int = 0                                 # papel: quantidade de folhas


def _dec(texto):
    return D(texto.replace(',', '.'))


def rotulo(medida, quantidade):
    """Texto do tamanho: 1000 ml -> '1 L', 500 g -> '500 g', 5000 g -> '5 kg', 1500 ml -> '1,5 L'."""
    if not medida or quantidade is None:
        return ''
    q = D(quantidade)
    if medida == 'ml' and q >= 1000:
        return f"{format((q / 1000).normalize(), 'f').replace('.', ',')} L"
    if medida == 'g' and q >= 1000:
        return f"{format((q / 1000).normalize(), 'f').replace('.', ',')} kg"
    return f"{format(q.normalize(), 'f').replace('.', ',')} {medida if medida != 'un' else 'un'}"


def ler_rotulo(texto):
    """Lê '1 L', '500 ml', '2,5 kg', '12 un' -> (medida, Decimal) ou None."""
    s = str(texto or '').lower().strip()
    m = re.fullmatch(r'(' + NUM + r')\s*(kgs?|g|gr|ml|l|lt|litros?|un|unid|und)?', s)
    if not m or _dec(m[1]) <= 0:
        return None
    if m[2] in (None, 'un', 'unid', 'und'):
        return ('un', _dec(m[1]))
    med, fator = UNIDADES[m[2]]
    return (med, _dec(m[1]) * fator)


def ler_medidas(texto, unidade=''):
    """Separa tamanho e embalagem do texto (minúsculo, sem acento). `unidade` é a da nota (UN, CX021, DZ)."""
    r = Medidas()
    s = ' ' + texto + ' '
    s = re.sub(r'(ml|kg|g|l|un|und|unid)x(?=\d)', r'\1 x ', s)
    s = re.sub(r'(?<=\d)x(?=\d)', ' x ', s)
    # dimensões e folhas não são tamanho de produto
    s = re.sub(r'(' + NUM + r')\s*mm\b', lambda m: r.extras.append(f'{m[1]} mm') or ' ', s)
    s = re.sub(NUM + r'\s*cm(?:\s*x\s*' + NUM + r'\s*(?:cm)?)*', ' ', s)
    s = re.sub(r'\d+[.,]\d+\s*x\s*\d+[.,]\d+', ' ', s)
    def folhas(m):
        r.folhas = int(m[1].replace('.', ''))
        return ' '
    s = re.sub(r'(?:c\s*/\s*)?(\d[\d.]*)\s*fls\b', folhas, s)
    s = re.sub(r'\b0[.,]0\s*%', ' zero alcool ', s)
    tams = []
    for m in re.finditer(r'(\d+[.,]\d+)\s*gfa\b', s):
        tams.append(('ml', _dec(m[1]) * 1000))
    s = re.sub(r'(\d+[.,]\d+)\s*gfa\b', ' garrafa ', s)
    for m in re.finditer(r'\blt(\d{3,4})\b', s):
        tams.append(('ml', _dec(m[1])))
        r.extras.append('Lata')
    s = re.sub(r'\blt(\d{3,4})\b', ' M ', s)

    ligados = []

    def tamanho(m):
        med, fator = UNIDADES[m[2]]
        tams.append((med, _dec(m[1]) * fator))
        if re.match(r'\s*x\s*\d', s[m.end():]) or re.search(r'\d\s*x\s*$', s[:m.start()]):
            ligados.append(tams[-1])
        return ' M '
    s = TAMANHO.sub(tamanho, s)
    embs, fracas = [], []

    def achar(lista, grupo=1):
        def f(m):
            lista.append(int(m[grupo]))
            return ' '
        return f

    def nestle(m):
        n, a = int(m[1]), int(m[2])
        embs.append(a)
        if n != a:
            r.conferir.append(f'Confira a quantidade por caixa: a descrição diz {n}({a}x...).')
        return ' '
    s = re.sub(r'(\d+)\s*\(\s*(\d+)\s*x\s*M\s*\)', nestle, s)
    s = re.sub(r'\bt(\d+)\s*x\s*(\d+)\s*x\s*(\d+)\b',
               lambda m: embs.append(int(m[1]) * int(m[2]) * int(m[3])) or r.conferir.append(
                   'Confira a quantidade por caixa (três fatores na descrição).') or ' ', s)
    s = re.sub(r'\bt(\d+)\s*x\s*(\d+)\b', lambda m: embs.append(int(m[1]) * int(m[2])) or ' ', s)
    s = re.sub(r'(?<![\d.,])(\d+)\s*x\s*(\d+)\s*x\s*M', lambda m: embs.append(int(m[1]) * int(m[2])) or ' M ', s)

    def mondelez(m):
        if not tams:
            tams.append(('g', _dec(m[3])))
        embs.append(int(m[2]))
        if int(m[1]) != 1:
            r.conferir.append('Confira a quantidade por caixa.')
        return ' '
    s = re.sub(r'(?<![\d.,])(\d+)\s*x\s*(\d+)\s*x\s*(' + NUM + r')(?![\d.,a-z])', mondelez, s)
    s = re.sub(r'(?<![\d.,])(\d+)\s*x\s*(\d+)\s*(?:un|und|unid)\b',     # 4x6 un = 24; 40x25un = 1000
               lambda m: embs.append(int(m[1]) * int(m[2])) or ' ', s)
    s = re.sub(r'(?<![\d.,])(\d+)\s*x\s*M\b', achar(embs), s)
    s = re.sub(r'\bM\s*x\s*(\d+)\b', achar(embs), s)
    if not tams:
        def sem_unidade(m):
            if re.match(r'(dp|exb|uni)', unidade.lower()):
                tams.append(('g', _dec(m[2])))
                embs.append(int(m[1]))
            else:
                r.conferir.append('Há números sem unidade na descrição. Confira o tamanho.')
            return ' '
        s = re.sub(r'(?<![\d.,])(\d+)\s*x\s*(' + NUM + r')(?![\d.,a-z])', sem_unidade, s)
    total = re.search(r'\bcx\s*0*(\d+)\s+M\b', s)
    if total and len(tams) == 1 and int(total[1]) > 1:
        n = int(total[1])
        med, q = tams[0]
        if q % n == 0:
            tams[0] = (med, q / n)
            r.conferir.append(f'O peso na descrição parece ser o da caixa; calculei {rotulo(med, q / n)} por unidade.')
    s = re.sub(r'\bc\s*/\s*0*(\d{1,4})\b(?![.,]?\d)', achar(embs), s)
    s = re.sub(r'\bcx\s*c?\s*/?\s*0*(\d{1,4})\b(?![.,]?\d)', achar(embs), s)
    s = re.sub(r'\b(?:caixa|fd|fardo)\s*0*(\d{1,4})\b(?![.,]?\d)', achar(embs), s)
    s = re.sub(r'\blt0*(\d{1,2})\b', achar(embs), s)
    s = re.sub(r'\b(?:fl|cp)\s*0*(\d{1,3})\b', achar(embs), s)
    s = re.sub(r'\b0*(\d{1,3})\s*(?:cp|u|un|und|unid|unids|unidades?|pack|pk)\b', achar(embs), s)
    s = re.sub(r'\bsix\s*-?\s*pack\b|\bsixpack\b', lambda m: embs.append(6) or ' ', s)
    s = re.sub(r'\bfour\s*pack\b', lambda m: embs.append(4) or ' ', s)
    s = re.sub(r'\b0*(\d{1,3})\s*p\b', achar(fracas), s)
    s = re.sub(r'\(\s*0*(\d{1,3})\s*\)', achar(fracas), s)
    cand = list(dict.fromkeys(embs or fracas))
    cod = re.fullmatch(r'(?:cx|pct|dp|fd|fdo|pt|pc)0*(\d+)', unidade.lower())
    if unidade.lower() == 'dz':
        cod = None
        cand_unidade = 12
    else:
        cand_unidade = int(cod[1]) if cod else 0
    if cand_unidade and cand_unidade > 1:
        if cand and cand_unidade not in cand:
            r.conferir.append(f'A unidade da nota diz {cand_unidade} e a descrição diz {cand[0]}.')
        elif not cand:
            cand = [cand_unidade]
    if len(cand) > 1:
        r.conferir.append('A descrição traz quantidades diferentes por embalagem (' + ' e '.join(map(str, cand)) + ').')
    if cand:
        r.embalagem, r.embalagem_achada = cand[0], True
    # tamanhos: o maior, quando é a soma da caixa, não conta
    unicos = list(dict.fromkeys(tams))
    if len(unicos) > 1 and r.embalagem > 1:
        menores = [t for t in unicos if not any(o[0] == t[0] and t[1] == o[1] * r.embalagem for o in unicos)]
        unicos = menores or unicos
    if len(unicos) > 1 and len(set(ligados)) == 1:
        unicos = [ligados[0]]       # 15G 250MLX24: o tamanho da unidade é o que vem com o 'x'
    if len(unicos) > 1:
        r.conferir.append('A descrição traz mais de um tamanho. Confira qual é o da unidade.')
    if unicos and unicos[0][1] > 0:
        r.medida, r.quantidade = unicos[0]
    r.restante = ' '.join(re.sub(r'\bM\b', ' ', s).split())
    return r
