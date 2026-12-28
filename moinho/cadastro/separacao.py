"""Separação da descrição do item em produto, tipo, marca, características e tamanho.

Exemplo: 'LEITE ITALAC 1L INTEGRAL C/TAMPA' (UN)
    produto='Leite', tipo='Integral', marca='Italac', caracteristicas=['Com tampa'],
    medida='ml', quantidade=Decimal('1000'), tamanho='1 L', embalagem=1, situacao='certo'

A Preços junta itens pelo grupo (produto, medida, quantidade): Leite 1 L e Leite 500 ml são grupos diferentes.
O que o usuário corrige (origem='usuario') nunca é sobrescrito pela análise automática.

Como decide (sem rede neural, só regras que dá para ler e corrigir):
  1. o vocabulário padrão (vocabulario.py) + o que o usuário ensinou (tabela vocabulario, tem prioridade);
  2. marcas desconhecidas são descobertas pelo nome do fornecedor, por palavras repetidas em vários itens
     e pelo prefixo do código de barras (mesmo fabricante);
  3. na dúvida o item fica 'conferir' com o motivo; a correção do usuário é gravada e reaplicada.
"""
# pylint: disable=too-many-instance-attributes,too-many-locals
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
import re
import unicodedata
from moinho.cadastro import vocabulario as voc
from moinho.cadastro.classificador import nome_norm
from moinho.cadastro.medidas import ler_medidas, ler_rotulo, rotulo, TAMANHO


VERSAO = 1
PREFIXO_TAMANHO = 'Tamanho/embalagem: '   # motivo que torna o preço por unidade incerto
SEP = ' · '
GENERICO = re.compile(r'\b(?:nao sei|varias? (?:notinhas?|notas?|compras?|coisas?)|diversos|diversas)\b')
CLASSES = ('produto', 'variante_nome', 'tipo', 'marca', 'caracteristica', 'ignorar')
GENERICAS = set('ltda me epp eireli sa cia comercio industria distribuidora distribuicao atacado alimentos produtos '
                'de da do e s a bebidas brasil indio importacao exportacao representacoes cooperativa agroindustrial '
                'ss mei'.split())


@dataclass
class Analise:
    """Resultado da separação de uma descrição."""

    produto: str = ''                 # forma de exibição: 'Leite', 'Açúcar refinado', 'Leite condensado'
    tipo: str = ''                    # 'Integral', 'Desnatado' (não separa o grupo na Preços)
    marca: str = ''                   # 'Italac'
    caracteristicas: list = field(default_factory=list)   # ['Longa vida', 'Com tampa']
    medida: str = ''                  # 'ml' | 'g' | 'un' | '' (sem tamanho)
    quantidade: Decimal | None = None  # na medida: 1 L -> 1000 (ml); 1 kg -> 1000 (g)
    tamanho: str = ''                 # rótulo: '1 L', '500 g', '600 ml'
    embalagem: int = 1                # unidades na embalagem comprada (LT12 -> 12, CX6 -> 6)
    presumido: bool = False           # tamanho veio do padrão do produto (ex.: leite UHT = 1 L)
    situacao: str = 'conferir'        # 'certo' | 'conferir'
    motivo: str = ''                  # por que está para conferir (texto para o usuário)


@dataclass
class Detalhe(Analise):
    """Análise com o que o programa precisa para aprender (não vai para o banco)."""

    marca_origem: str = 'automatico'
    restos: list = field(default_factory=list)      # palavras que não reconheceu
    tokens: list = field(default_factory=list)      # todas as palavras da descrição
    frase_produto: str = ''                         # trecho que virou o produto


# ---------------------------------------------------------------- texto
def limpar(descricao):
    """Minúsculo, sem acento, sem códigos de nota e sem preço no fim."""
    s = str(descricao or '').replace('×', 'x')
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\[\*.*?\*\]\S*', ' ', s)
    s = re.sub(r'cbenef:\S+', ' ', s)
    s = re.sub(r'^\s*\d{3,7}\s*-\s*', '', s)
    s = re.sub(r'^\s*\d{3}\s+(?=[a-z])', '', s)
    s = re.sub(r'\s\d{1,3}(?:\.\d{3})*,\d{2,4}\s*$', ' ', s)
    s = re.sub(r'\bt\.(\d)\b', r' t \1 ', s)
    return s.replace('+-', ' ')


def palavras(texto):
    """Palavras (letras e números) de um texto já limpo."""
    return re.findall(r'[a-z0-9]+', texto)


def frase(texto):
    """Normaliza um termo digitado pelo usuário: 'Tirol' -> 'tirol'."""
    return ' '.join(palavras(limpar(texto)))


def _txt(q):
    return format(Decimal(q).normalize(), 'f')


def _agora():
    return datetime.now().isoformat(timespec='seconds')


# ---------------------------------------------------------------- vocabulário
def _separar(bloco):
    for linha in bloco.strip().splitlines():
        campos = [x.strip() for x in linha.split('|')]
        campos += [''] * (5 - len(campos))
        yield campos


def _montar_padrao():
    produtos, marcas, outros = {}, {}, {}
    for _, termos, nome, _, prio in _separar(voc.PRODUTOS):
        for t in termos.split(','):
            produtos[t.strip()] = (nome, int(prio or 1), 'padrao')
    for _, termos, nome, implica, _ in _separar(voc.MARCAS):
        for t in termos.split(','):
            marcas[t.strip()] = (nome, implica, 'padrao')
    for bloco in (voc.VARIANTES, voc.TIPOS, voc.CARACTERISTICAS):
        for classe, termos, valor, escopo, _ in _separar(bloco):
            for t in termos.split(','):
                outros.setdefault(t.strip(), []).append((classe, valor, escopo, 'padrao'))
    return produtos, marcas, outros


_PADRAO = _montar_padrao()


class Vocab:
    """Vocabulário padrão + o que o usuário ensinou (tabela vocabulario, que tem prioridade)."""

    def __init__(self, c):
        self.produtos = dict(_PADRAO[0])
        self.marcas = dict(_PADRAO[1])
        self.outros = {k: list(v) for k, v in _PADRAO[2].items()}
        self.ignorar = set(voc.IGNORAR)
        nomes_base = {r[0]: r[1] for r in c.execute('SELECT nome_norm, nome FROM bases')}
        for r in c.execute('SELECT termo, classe, valor, produto FROM vocabulario'):
            t = frase(r['termo'])
            if not t:
                continue
            if r['classe'] == 'produto':
                self.produtos[t] = (r['valor'], 4, 'usuario')
            elif r['classe'] == 'marca':
                # marca ensinada lembra o produto em que foi ensinada (ex.: 'original' -> Cerveja)
                implica = nomes_base.get(r['produto'], r['produto'].capitalize()) if r['produto'] else ''
                self.marcas[t] = (r['valor'], implica, 'usuario')
            elif r['classe'] in CLASSES:
                self.outros.setdefault(t, []).append((r['classe'], r['valor'], r['produto'], 'usuario'))
        tabelas = [self.produtos, self.marcas, self.outros]
        self.maximo = max(len(k.split()) for t in tabelas for k in t)

    def escolher(self, termo, escopo):
        """Melhor entrada (não produto, não marca) para o termo no escopo do produto, ou None."""
        boas = [e for e in self.outros.get(termo, ()) if e[2] in ('', escopo)]
        if not boas:
            return None
        return min(boas, key=lambda e: (e[3] != 'usuario', e[2] == '', e[0] == 'ignorar'))


def _casar(toks, usados, tabela, minimo=1):
    """Trechos de `toks` presentes em `tabela`, os mais longos primeiro, da esquerda para a direita."""
    achados, i, n = [], 0, len(toks)
    while i < n:
        for tam in range(min(4, n - i), minimo - 1, -1):
            if tam >= 1 and not any(j in usados for j in range(i, i + tam)):
                f = ' '.join(toks[i:i + tam])
                if f in tabela:
                    achados.append((i, tam, f))
                    i += tam - 1
                    break
        i += 1
    return achados


# ---------------------------------------------------------------- análise
class Contexto:
    """Dados compartilhados por uma rodada de análises (vocabulário e consultas ao banco)."""

    def __init__(self, c):
        self.c = c
        self.vocab = Vocab(c)
        self.repeticoes = {}

    def repetida(self, palavra, descricao):
        """Em quantos outros itens a palavra aparece (ajuda a descobrir marcas)."""
        if palavra not in self.repeticoes:
            n = self.c.execute(
                "SELECT COUNT(*) FROM product_names WHERE ' ' || norm || ' ' LIKE ? AND norm<>?",
                (f'% {palavra} %', nome_norm(descricao))).fetchone()[0]
            self.repeticoes[palavra] = n
        return self.repeticoes[palavra]


def prefixo_ean(ean):
    """Prefixo do fabricante (7 primeiros dígitos do EAN-13) ou ''."""
    d = re.sub(r'\D', '', str(ean or ''))
    if len(d) == 14:
        d = d[1:]
    return d[:7] if len(d) == 13 else ''


def _marca_do_ean(c, ean):
    """Marca já conhecida de outros itens do mesmo fabricante (prefixo do EAN), se for uma só."""
    pre = prefixo_ean(ean)
    if not pre:
        return ''
    marcas = set()
    for r in c.execute('''SELECT DISTINCT i.barcode, m.nome FROM items i JOIN analise_item a ON a.product_id=i.product_id
                          JOIN marcas m ON m.id=a.marca_id WHERE i.barcode LIKE ?''', (f'%{pre}%',)):
        if prefixo_ean(r['barcode']) == pre:
            marcas.add(r['nome'])
    return marcas.pop() if len(marcas) == 1 else ''


def _marca_nova(ctx, descricao, restos, fornecedor):
    """Palavra desconhecida que parece marca: está no fornecedor ou se repete em outros itens."""
    forn = {t for t in palavras(limpar(fornecedor)) if t not in GENERICAS and len(t) > 2}
    for p in restos:
        if len(p) > 2 and p.isalpha() and p in forn:
            return p, 'fornecedor'
    for p in restos:
        if len(p) > 2 and p.isalpha() and ctx.repetida(p, descricao) >= 3:
            return p, 'automatico'
    return '', ''


def _cabecalho(vocab, toks):
    """Marcas e candidatos a produto. Devolve (marcas, usados, candidatos)."""
    usados, marcas = set(), []
    achadas = _casar(toks, usados, vocab.marcas)
    conhecida = any(vocab.marcas[f][2] != 'usuario' for _, _, f in achadas)
    for i, tam, f in achadas:
        nome, implica, origem = vocab.marcas[f]
        if conhecida and origem == 'usuario' and implica:
            continue    # marca ensinada para outro produto não disputa com marca conhecida ('Coca-Cola Original')
        marcas.append((i, vocab.marcas[f]))
        usados.update(range(i, i + tam))
    spans = [(i, i + tam) for i, tam, _ in _casar(toks, usados, vocab.outros, 2)]
    cand = []
    for i, tam, f in _casar(toks, usados, vocab.produtos):
        if any(a <= i and i + tam <= b and b - a > tam for a, b in spans):
            continue    # 'ao leite', 'em agua': o trecho maior é característica, não produto
        nome, prio, _ = vocab.produtos[f]
        cand.append((prio, -i, nome, f, i, tam))
    for i, (nome, implica, _) in marcas:
        if implica:
            cand.append((2, -i, implica, '', i, 0))
    return marcas, usados, cand


def _cerveja_pelo_nome(toks, med, marcas, usados, cand):
    """'ORIGINAL 600ML' é cerveja: ver voc.CERVEJAS_PELO_NOME."""
    if not toks or toks[0] not in voc.CERVEJAS_PELO_NOME or toks[1:3] == ['d', 'oro']:
        return
    volume = med.medida == 'ml' and 200 <= med.quantidade <= 1000
    if med.medida != 'g' and (volume or voc.EMBALAGEM_DE_BEBIDA & set(toks[1:])):
        marcas.append((0, (voc.CERVEJAS_PELO_NOME[toks[0]], 'Cerveja', 'padrao')))
        usados.add(0)
        cand.append((2, 0, 'Cerveja', '', 0, 0))


def _escolher_produto(cand, usados):
    """O candidato de maior prioridade (empate: o mais à esquerda). Os outros viram características."""
    if not cand:
        return '', '', []
    cand = sorted(cand, reverse=True)
    _, _, nome, f, i, tam = cand[0]
    usados.update(range(i, i + tam))
    demovidos = []
    for p in cand[1:]:
        if p[2] not in (nome, 'Carne') and p[2] not in demovidos and p[5]:
            demovidos.append(p[2])
        usados.update(range(p[4], p[4] + p[5]))
    return nome, f, demovidos


def analisar_com(ctx, descricao, unidade='', ean='', fornecedor=''):
    """Análise completa (com os detalhes usados para aprender)."""
    vocab, a = ctx.vocab, Detalhe()
    un = (unidade or '').strip().upper()
    s = limpar(descricao)
    por_peso = un in ('KG', 'KGS', 'G')
    med = ler_medidas(s, un)
    if por_peso:
        med.conferir = []
    texto = med.restante
    texto = re.sub(r'\bc\s*/\s*', ' com ', texto)
    texto = re.sub(r'\bs\s*/\s*', ' sem ', texto)
    toks = palavras(texto)
    a.tokens = toks
    marcas, usados, cand = _cabecalho(vocab, toks)
    if not cand:
        _cerveja_pelo_nome(toks, med, marcas, usados, cand)
    produto, a.frase_produto, extras = _escolher_produto(cand, usados)
    chave = nome_norm(produto)
    variantes, car, motivos, restos = [], [], [], []
    livres = [j for j in range(len(toks)) if j not in usados]
    i = 0
    while i < len(livres):
        achou = False
        for tam in range(min(4, len(livres) - i), 0, -1):
            idx = livres[i:i + tam]
            if idx[-1] - idx[0] != tam - 1:
                continue
            e = vocab.escolher(' '.join(toks[j] for j in idx), chave)
            if e:
                achou = True
                classe, valor = e[0], e[1]
                if classe == 'variante_nome' and e[2] == chave:
                    variantes.append(valor)
                elif classe == 'tipo' and not a.tipo:
                    a.tipo = valor
                elif classe in ('tipo', 'caracteristica'):
                    car.append(valor)
                if classe in ('tipo', 'caracteristica') and not produto and valor in voc.IMPLICA_CARACTERISTICA:
                    produto = voc.IMPLICA_CARACTERISTICA[valor]
                    chave = nome_norm(produto)
                i += tam
                break
        if achou:
            continue
        p = toks[livres[i]]
        i += 1
        if not (p in vocab.ignorar or len(p) == 1 or p.isdigit() or re.search(r'\d', p)):
            restos.append(p)
    a.restos = restos
    car = list(dict.fromkeys(extras + med.extras + car))
    _definir_marca(ctx, a, marcas, descricao, fornecedor, ean, motivos)
    if chave == 'refrigerante':
        _sabor_do_refrigerante(a, car, variantes)
    _definir_produto(a, produto, chave, variantes, motivos)
    a.caracteristicas = car
    _definir_tamanho(a, med, un, chave, s, motivos, descricao)
    a.motivo = ' '.join(dict.fromkeys(motivos))
    a.situacao = 'conferir' if a.motivo else 'certo'
    return a


def _definir_marca(ctx, a, marcas, descricao, fornecedor, ean, motivos):
    if marcas:
        a.marca = marcas[0][1][0]
        if len(marcas) > 1 and marcas[1][1][0] != a.marca:
            motivos.append(f'Duas marcas na descrição: {a.marca} e {marcas[1][1][0]}.')
        return
    nova, origem = _marca_nova(ctx, descricao, a.restos, fornecedor)
    if nova:
        a.marca, a.marca_origem = nova.capitalize(), origem
        a.restos = [p for p in a.restos if p != nova]
        if origem == 'automatico':
            motivos.append(f"Marca provável '{a.marca}' (a palavra se repete em outros itens). Confira.")
    elif not a.restos:
        a.marca = _marca_do_ean(ctx.c, ean)
        a.marca_origem = 'ean'
        if a.marca:
            motivos.append(f"Marca '{a.marca}' sugerida pelo código de barras (mesmo fabricante). Confira.")


def _sabor_do_refrigerante(a, car, variantes):
    """Refrigerante é comparado por sabor: o sabor sai das características (ou da marca) e entra no nome."""
    if not variantes:
        for x in list(car):
            sabor = voc.SABORES_REFRIGERANTE.get(nome_norm(x))
            if sabor:
                variantes.append(sabor)
                car.remove(x)
                break
    if not variantes and a.marca in voc.SABOR_DA_MARCA:
        variantes.append(voc.SABOR_DA_MARCA[a.marca])


def _definir_produto(a, produto, chave, variantes, motivos):
    if not produto:
        motivos.append('Não reconheci o produto.')
    nome = ' '.join([produto, *dict.fromkeys(variantes)]) if produto else ''
    a.produto = nome
    if produto and chave in voc.EXIGE_VARIANTE and not variantes:
        conhecidas = sorted({e[1] for k, v in _PADRAO[2].items() for e in v if e[0] == 'variante_nome' and e[2] == chave})
        motivos.append(f'{produto} sem variante no nome (ex.: {", ".join(conhecidas[:4])}).')
    if a.restos:
        lista = ', '.join(f"'{p}'" for p in a.restos)
        if produto and chave in voc.EXIGE_VARIANTE:
            motivos.append(f'Variante desconhecida de {produto}: {lista}.')
        else:
            motivos.append(f'Palavra não reconhecida: {lista} (marca, tipo ou característica?).')


def _definir_tamanho(a, med, un, chave, s, motivos, descricao):
    inicio = len(motivos)
    _medir(a, med, un, chave, s, motivos)
    motivos[inicio:] = [m if m.startswith(PREFIXO_TAMANHO) else PREFIXO_TAMANHO + m for m in motivos[inicio:]]
    if descricao and not a.produto:
        a.situacao = 'conferir'


def tamanho_incerto(motivo):
    """O item está para conferir por causa do tamanho ou da embalagem (o preço por unidade não é confiável)?"""
    return PREFIXO_TAMANHO in (motivo or '')


def _medir(a, med, un, chave, s, motivos):  # pylint: disable=too-many-branches
    motivos.extend(med.conferir)
    a.embalagem = max(1, med.embalagem)
    avulso = a.produto.lower().replace(' ', '-') in voc.AVULSOS or chave.replace(' ', '-') in voc.AVULSOS
    if un in ('KG', 'KGS', 'G'):
        a.medida, a.quantidade, a.embalagem = 'g', Decimal(1000), 1
        if any(m[1] in ('ml', 'mls', 'l', 'lt', 'lts') or m[1].startswith('lit') for m in TAMANHO.findall(s)):
            motivos.append('A nota cobra em kg, mas a descrição fala em volume. Confira a unidade.')
    elif un in ('L', 'LT'):
        a.medida, a.quantidade, a.embalagem = 'ml', Decimal(1000), 1
    elif med.medida:
        a.medida, a.quantidade = med.medida, med.quantidade
    elif med.folhas:
        a.medida, a.quantidade = 'un', Decimal(med.folhas)
    else:
        padrao = voc.TAMANHO_PADRAO.get(chave)
        achadas = {x.lower() for x in a.caracteristicas}
        if padrao and achadas & set(padrao[3]):
            a.medida, a.quantidade, a.presumido = padrao[0], Decimal(padrao[1]), True
        elif avulso:
            a.medida, a.quantidade = 'un', Decimal(1)
        else:
            motivos.append('Sem tamanho na descrição.')
    a.tamanho = rotulo(a.medida, a.quantidade)
    if a.medida == 'un':
        a.tamanho = f'{med.folhas} folhas' if med.folhas else '1 un'
    if (un in ('UN', 'UND', 'UNID', 'UNI', 'PC', 'PCT') and a.embalagem > 1
            and re.search(r'\b(?:cx|caixa|fardo|fd)\b', s)):
        motivos.append(f'A nota cobra em {un}, mas a descrição indica caixa com {a.embalagem}. '
                       'Confira se o preço é da caixa ou da unidade.')
    if un in ('CX', 'FD', 'FDO') and a.embalagem == 1 and not avulso:
        motivos.append('Caixa sem a quantidade de unidades na descrição.')


def analisar(c, descricao, unidade='', ean='', fornecedor=''):
    """Separa a descrição usando o vocabulário padrão + o aprendido (tabela vocabulario). Não grava."""
    return analisar_com(Contexto(c), descricao, unidade, ean, fornecedor)


# ---------------------------------------------------------------- banco
def _base_id(c, nome):
    if not nome:
        return None
    c.execute('INSERT OR IGNORE INTO bases(nome, nome_norm, criado) VALUES(?, ?, ?)', (nome, nome_norm(nome), _agora()))
    return c.execute('SELECT id FROM bases WHERE nome_norm=?', (nome_norm(nome),)).fetchone()[0]


def _marca_id(c, nome, origem):
    if not nome:
        return None
    c.execute('INSERT OR IGNORE INTO marcas(nome, nome_norm, origem) VALUES(?, ?, ?)', (nome, nome_norm(nome), origem))
    return c.execute('SELECT id FROM marcas WHERE nome_norm=?', (nome_norm(nome),)).fetchone()[0]


def _salvar(c, pid, a, origem='automatico', marca_origem=None):
    marca_origem = marca_origem or getattr(a, 'marca_origem', 'automatico')
    c.execute('''INSERT OR REPLACE INTO analise_item(product_id, base_id, tipo, marca_id, caracteristicas, medida, quantidade,
                 tamanho, embalagem, presumido, situacao, motivo, origem, versao, atualizado)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
              (pid, _base_id(c, a.produto), a.tipo, _marca_id(c, a.marca, marca_origem), SEP.join(a.caracteristicas),
               a.medida, _txt(a.quantidade) if a.quantidade is not None else '', a.tamanho, a.embalagem,
               int(a.presumido), a.situacao, a.motivo, origem, VERSAO, _agora()))


def _ean_do_produto(c, pid):
    r = c.execute("SELECT barcode FROM items WHERE product_id=? AND COALESCE(barcode,'')<>'' LIMIT 1", (pid,)).fetchone()
    return r[0] if r else ''


def _fornecedor_do_produto(c, pid):
    r = c.execute('''SELECT s.name FROM items i JOIN purchases p ON p.id=i.purchase_id JOIN suppliers s ON s.id=p.supplier_id
                     WHERE i.product_id=? ORDER BY p.day DESC LIMIT 1''', (pid,)).fetchone()
    return r[0] if r else ''


def _do_usuario(c, pid):
    return c.execute("SELECT 1 FROM analise_item WHERE product_id=? AND origem='usuario'", (pid,)).fetchone() is not None


def gravar(c, product_id, ean='', fornecedor=''):
    """Analisa products.name/unit e grava em analise_item (não toca em linhas com origem='usuario')."""
    if _do_usuario(c, product_id):
        return None
    pr = c.execute('SELECT name, unit FROM products WHERE id=?', (product_id,)).fetchone()
    if not pr:
        return None
    a = analisar_com(Contexto(c), pr['name'], pr['unit'], ean, fornecedor)
    _salvar(c, product_id, a)
    return a


def _assinatura(c, pid):
    r = c.execute('''SELECT b.nome_norm, a.tipo, a.marca_id, a.caracteristicas, a.medida, a.quantidade, a.embalagem,
                     a.presumido, a.situacao, a.motivo FROM analise_item a LEFT JOIN bases b ON b.id=a.base_id
                     WHERE a.product_id=?''', (pid,)).fetchone()
    return tuple(r) if r else None


def _rodada(c, passes=2):
    """Analisa os itens automáticos. Com 2 passadas o resultado não depende da ordem dos itens
    (a sugestão de marca pelo código de barras usa as marcas achadas nos outros itens)."""
    ctx = Contexto(c)
    mudaram = set()
    ids = [r[0] for r in c.execute('SELECT id FROM products ORDER BY id')]
    for _ in range(passes):
        for pid in ids:
            linha = c.execute('SELECT origem, situacao FROM analise_item WHERE product_id=?', (pid,)).fetchone()
            if linha and linha['origem'] == 'usuario':
                continue
            pr = c.execute('SELECT name, unit FROM products WHERE id=?', (pid,)).fetchone()
            antes = _assinatura(c, pid)
            a = analisar_com(ctx, pr['name'], pr['unit'], _ean_do_produto(c, pid), _fornecedor_do_produto(c, pid))
            _salvar(c, pid, a)
            if antes != _assinatura(c, pid):
                mudaram.add(pid)
    return ids, mudaram


def reanalisar_todos(c):
    """Reanalisa todos os products (usado na migração v10 e quando o vocabulário muda). Devolve o total."""
    ids, _ = _rodada(c)
    return len(ids)


def aplicar_semelhantes(c, exceto=None):
    """Reaplica o vocabulário nos itens automáticos. Devolve quantos (fora `exceto`) mudaram."""
    _, mudaram = _rodada(c, passes=1)
    mudaram.discard(exceto)
    return len(mudaram)


def generico(nome):
    """Item sem identidade própria ('não sei', 'várias notinhas', 'diversos'): não se separa nem se compara."""
    return bool(GENERICO.search(nome_norm(nome)))


def separar_pendentes(c):
    """Ao abrir o programa: separa os itens sem análise e tenta de novo os que ficaram sem produto
    (o vocabulário pode ter crescido). Não toca nas correções da pessoa. Devolve quantos mudaram."""
    pendentes = c.execute('''SELECT pr.id, pr.name, pr.unit, a.product_id analisado FROM products pr
        LEFT JOIN analise_item a ON a.product_id=pr.id
        WHERE a.product_id IS NULL OR (a.base_id IS NULL AND a.origem<>'usuario') ORDER BY pr.id''').fetchall()
    ctx, mudaram = None, 0
    for pid, nome, unidade, analisado in pendentes:
        if generico(nome):
            continue
        ctx = ctx or Contexto(c)
        a = analisar_com(ctx, nome, unidade, _ean_do_produto(c, pid), _fornecedor_do_produto(c, pid))
        if analisado is None or a.produto:
            _salvar(c, pid, a)
            mudaram += 1
    return mudaram


# ---------------------------------------------------------------- leitura
def ler_item(c, pid):
    """O item analisado no formato de resposta das rotas (ItemAnalise)."""
    r = c.execute('''SELECT pr.id, pr.name, pr.unit, b.nome produto, a.tipo, m.nome marca, a.caracteristicas, a.medida,
                     a.quantidade, a.tamanho, a.embalagem, a.presumido, a.situacao, a.motivo, a.origem
                     FROM products pr LEFT JOIN analise_item a ON a.product_id=pr.id LEFT JOIN bases b ON b.id=a.base_id
                     LEFT JOIN marcas m ON m.id=a.marca_id WHERE pr.id=?''', (pid,)).fetchone()
    if not r:
        raise ValueError('Item não encontrado.')
    if r['situacao'] is None:
        gravar(c, pid, _ean_do_produto(c, pid), _fornecedor_do_produto(c, pid))
        return ler_item(c, pid)
    return {'id': r['id'], 'descricao': r['name'], 'unidade': r['unit'], 'produto': r['produto'] or '',
            'tipo': r['tipo'], 'marca': r['marca'] or '',
            'caracteristicas': [x for x in r['caracteristicas'].split(SEP) if x],
            'tamanho': r['tamanho'], 'medida': r['medida'], 'quantidade': r['quantidade'],
            'embalagem': r['embalagem'], 'presumido': bool(r['presumido']), 'situacao': r['situacao'],
            'motivo': r['motivo'], 'origem': r['origem']}


# ---------------------------------------------------------------- aprendizado
def ensinar(c, termo, classe, valor, produto=''):
    """Grava no vocabulário (tem prioridade sobre o padrão). `produto` = nome do produto em que vale ('' = todos)."""
    t = frase(termo)
    if classe not in CLASSES:
        raise ValueError('Classe de vocabulário inválida.')
    if not t or len(t) > 60:
        raise ValueError('Informe a palavra ou expressão (até 60 letras).')
    if classe != 'ignorar' and not str(valor or '').strip():
        raise ValueError('Informe o valor.')
    c.execute('INSERT OR REPLACE INTO vocabulario(termo, classe, valor, produto, origem, criado) VALUES(?,?,?,?,?,?)',
              (t, classe, str(valor or '').strip(), nome_norm(produto), 'usuario', _agora()))
    return t


def _trechos(restos, tokens):
    """Grupos de palavras desconhecidas que estavam juntas na descrição."""
    grupos, atual, ultimo = [], [], None
    for i, p in enumerate(tokens):
        if p in restos:
            if atual and ultimo == i - 1:
                atual.append(p)
            else:
                if atual:
                    grupos.append(atual)
                atual = [p]
            ultimo = i
    if atual:
        grupos.append(atual)
    return [' '.join(g) for g in grupos]


def _aprender_campo(c, a, trechos, classe, valor, escopo):
    """Ensina o termo da descrição que corresponde ao valor corrigido pelo usuário."""
    f = frase(valor)
    texto = ' '.join(a.tokens)
    if f and re.search(r'(?<![a-z0-9])' + re.escape(f) + r'(?![a-z0-9])', texto):
        termo = f
        # as palavras já explicadas saem das desconhecidas (sobra 'mist' quando a marca era 'mooca')
        sobras = [' '.join(p for p in t.split() if p not in f.split()) for t in trechos]
        trechos[:] = [t for t in sobras if t]
    elif trechos:
        termo = trechos.pop(0)
    else:
        return
    ensinar(c, termo, classe, valor, escopo)


def _lista(v):
    if isinstance(v, str):
        v = re.split(r'\s*(?:,|·)\s*', v)
    return [str(x).strip() for x in (v or []) if str(x).strip()]


def corrigir(c, product_id, mudancas, aplicar_semelhantes=True):  # pylint: disable=redefined-outer-name
    """Correção do usuário: grava com origem='usuario', registra em correcoes, aprende no vocabulario
    e reaplica nos outros itens automáticos. Devolve quantos itens mudaram."""
    pr = c.execute('SELECT name, unit FROM products WHERE id=?', (product_id,)).fetchone()
    if not pr:
        raise ValueError('Item não encontrado.')
    atual = ler_item(c, product_id)
    auto = analisar_com(Contexto(c), pr['name'], pr['unit'], _ean_do_produto(c, product_id),
                        _fornecedor_do_produto(c, product_id))
    novo = Detalhe(produto=atual['produto'], tipo=atual['tipo'], marca=atual['marca'],
                   caracteristicas=list(atual['caracteristicas']), medida=atual['medida'],
                   quantidade=Decimal(atual['quantidade']) if atual['quantidade'] else None,
                   tamanho=atual['tamanho'], embalagem=atual['embalagem'], presumido=False)
    trechos = _trechos(set(auto.restos), auto.tokens)
    escopo = nome_norm(mudancas.get('produto') or atual['produto'])
    hist = []
    for campo in ('marca', 'produto', 'tipo', 'caracteristicas', 'tamanho', 'embalagem'):
        if campo not in mudancas or mudancas[campo] is None:
            continue
        v = mudancas[campo]
        antes = atual[campo]
        if campo == 'caracteristicas':
            v = _lista(v)
            for item in v:
                if item not in atual['caracteristicas']:
                    _aprender_campo(c, auto, trechos, 'caracteristica', item, escopo)
            novo.caracteristicas = v
            hist.append((campo, SEP.join(antes), SEP.join(v)))
        elif campo == 'tamanho':
            lido = ler_rotulo(v) if str(v).strip() else None
            if str(v).strip() and not lido:
                raise ValueError('Use um tamanho como 1 L, 500 ml ou 2,5 kg.')
            novo.medida, novo.quantidade = lido if lido else ('', None)
            novo.tamanho = '1 un' if novo.medida == 'un' and novo.quantidade == 1 else rotulo(novo.medida, novo.quantidade)
            hist.append((campo, antes, novo.tamanho))
        elif campo == 'embalagem':
            if int(v) < 1:
                raise ValueError('A embalagem precisa ser 1 ou mais.')
            novo.embalagem = int(v)
            hist.append((campo, str(antes), str(int(v))))
        else:
            v = str(v).strip()
            if campo == 'produto' and not v:
                raise ValueError('Informe o produto.')
            if v and v != antes:
                _aprender_campo(c, auto, trechos, {'marca': 'marca', 'produto': 'produto', 'tipo': 'tipo'}[campo], v,
                                '' if campo == 'produto' else escopo)
            setattr(novo, campo, v)
            hist.append((campo, antes, v))
    for campo, antes, depois in hist:
        if antes != depois:
            c.execute('INSERT INTO correcoes(product_id, campo, antes, depois, quando) VALUES(?,?,?,?,?)',
                      (product_id, campo, antes, depois, _agora()))
    novo.situacao, novo.motivo = ('certo', '') if novo.produto else ('conferir', 'Informe o produto.')
    _salvar(c, product_id, novo, 'usuario', 'usuario' if novo.marca != atual['marca'] else 'automatico')
    outros = aplicar_semelhantes_(c, product_id) if aplicar_semelhantes else 0
    return 1 + outros


def aplicar_semelhantes_(c, exceto):
    """Reaplica o vocabulário nos itens automáticos (menos `exceto`); devolve quantos mudaram."""
    return aplicar_semelhantes(c, exceto)


def vocabulario_padrao():
    """O vocabulário que já vem no programa, como (classe, termo, valor, produto) — para mostrar na tela."""
    saida = []
    for termo, (nome, _, _) in _PADRAO[0].items():
        saida.append(('produto', termo, nome, ''))
    for termo, (nome, _, _) in _PADRAO[1].items():
        saida.append(('marca', termo, nome, ''))
    for termo, entradas in _PADRAO[2].items():
        saida.extend((classe, termo, valor, escopo) for classe, valor, escopo, _ in entradas)
    return saida
