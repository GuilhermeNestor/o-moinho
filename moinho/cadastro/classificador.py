"""Sugestão automática da ÁREA de cada item.

A sugestão é decidida nesta ordem (a primeira que responder vence):
  1. aprendido  - uma regra que você ensinou (palavra -> área) ou um item parecido que você
                  já classificou na tela Itens;
  2. nome       - palavras-chave da descrição. Vale a PRIMEIRA palavra reconhecida:
                  "SUCO DE LARANJA" é suco (Balcão), "MOLHO DE TOMATE" é molho (Cozinha);
  3. ncm        - família do produto informada na NF-e;
  4. fornecedor - fornecedor que vende quase só para uma área;
  5. pendente   - fica "A classificar" para você decidir.

Para ensinar o programa, basta corrigir a área na tela Itens: os próximos itens
parecidos seguem a sua escolha. Para mudar as palavras-chave, edite PALAVRAS abaixo.
"""
import re
import unicodedata


AREAS = ['Cozinha', 'Churrasqueira', 'Bebidas', 'Balcão', 'Loja', 'Limpeza', 'Gastos fixos', 'Manutenções']
PENDENTE = 'A classificar'

# Palavras-chave por área. Separe por vírgula; escreva sem acento e em minúsculas.
PALAVRAS = {
    'Churrasqueira': '''
        picanha, alcatra, maminha, fraldinha, fraldao, contrafile, contra file, file mignon, mignon,
        costela, costelinha, cupim, ancho, bife ancho, chorizo, bife de chorizo, prime rib, t bone,
        assado de tira, entrecot, entrecote, vazio, bisteca, lombo, pernil, cordeiro, carre,
        linguica, linguicinha, coracao, coracao de frango, tulipa, medalhao, kafta, panceta,
        queijo coalho, carvao, carvao vegetal, lenha, sal grosso, espeto, espetinho, acendedor,
        pao de alho, carne bovina, carne suina, picanha suina, bovina, bovino, suina, suino, ovino,
        javali, cabrito, carneiro, leitao, porco, costelao, matambre, chuleta, denver, tomahawk,
        short rib, baby beef, miolo de alcatra, peca bovina, cupim bovino, paleta, barriga suina''',
    'Cozinha': '''
        arroz, feijao, oleo, oleo de soja, azeite, farinha, farofa, macarrao, massa, espaguete,
        lasanha, sal, acucar, tempero, sazon, caldo, colorau, pimenta, oregano, cominho, louro,
        folha de louro, vinagre, molho, extrato de tomate, shoyu, milho, ervilha, lentilha,
        grao de bico, ovo, amido, maizena, fermento, fuba, aveia, trigo, ketchup, maionese,
        mostarda, margarina, manteiga, leite, leite condensado, creme de leite, leite de coco,
        doce de leite, queijo, mussarela, parmesao, requeijao, catupiry, iogurte, nata, presunto,
        bacon, salsicha, calabresa, mortadela, frango, peito, peito de frango, file de frango,
        coxa, sobrecoxa, asa, carne, carne moida, carne bovina moida, carne moida bovina, acem, patinho, musculo, coxao, peixe, tilapia,
        merluza, camarao, atum, sardinha, tomate, alface, batata, batata palha, cebola, alho,
        cenoura, repolho, abobrinha, abobora, beterraba, pepino, chuchu, berinjela, banana, maca,
        laranja, limao, limoes, abacaxi, melancia, melao, brocolis, couve, couve flor, agriao,
        rucula, mamao, mandioca, aipim, pimentao, salsa, salsinha, cebolinha, coentro,
        cheiro verde, verdura, legume, fruta, morango, uva, manga, maracuja, pao, paes,
        pao frances, bolo, biscoito, bolacha, torrada, achocolatado, chocolate em po, cacau,
        gas, gas glp, glp, botijao, marmitex, marmita, embalagem, bandeja, papel aluminio,
        filme pvc, filme plastico, pote, touca''',
    'Bebidas': '''
        refrigerante, coca cola, coca, pepsi, guarana, fanta, sprite, tonica, agua tonica,
        schweppes, cerveja, chopp, chope, heineken, brahma, skol, antarctica, budweiser,
        stella artois, amstel, itaipava, agua, agua mineral, agua com gas, agua sem gas,
        agua de coco, suco, nectar, refresco, vinho, espumante, vodka, cachaca, whisky, whiskey,
        gin, rum, licor, conhaque, campari, energetico, red bull, monster, isotonico, gatorade,
        cha gelado, bebida, guaraviton, h2o, h2oh, del valle, crystal, cc zero, coca zero''',
    'Balcão': '''
        cafe, cafe em po, cafezinho, capsula, cappuccino, capuccino, copo, copo descartavel,
        canudo, guardanapo, palito, palito de dente, mexedor, gelo, adocante, sache, tampa''',
    'Loja': '''
        bala, chiclete, goma de mascar, pirulito, bombom, chocolate, barra de chocolate, trufa,
        sorvete, picole, salgadinho, chips, amendoim, pacoca, doce, cigarro, isqueiro, pilha,
        souvenir, brinquedo''',
    'Limpeza': '''
        detergente, desinfetante, agua sanitaria, sanitaria, hipoclorito, cloro, sabao, sabonete,
        limpa vidro, limpa vidros, multiuso, papel higienico, papel toalha, toalha de papel,
        saco de lixo, saco para lixo, lixo, esponja, palha de aco, bombril, vassoura, rodo, pano,
        pano de chao, pano de prato, flanela, balde, luva, sanitizante, desengordurante, alcool,
        alcool gel, amaciante, lava loucas, cera, limpador, desentupidor, pastilha sanitaria,
        odorizador, aromatizador, dedetizacao, inseticida, ype, limpol''',
    'Gastos fixos': '''
        aluguel, energia, energia eletrica, conta de luz, luz, copel, conta de agua, agua e esgoto,
        sanepar, saneamento, internet, telefone, telefonia, celular, contabilidade, contador,
        honorario, honorarios, salario, salarios, folha de pagamento, pro labore, inss, fgts,
        ferias, decimo terceiro, vale transporte, vale refeicao, diarista, diaria, freelancer,
        das simples, simples nacional, darf, imposto, tributo, taxa, iptu, alvara, licenca, seguro,
        sistema, software, mensalidade, assinatura, tarifa bancaria, maquininha, juros''',
    'Manutenções': '''
        lampada, led, reator, disjuntor, tomada, interruptor, fio, fio eletrico, cabo,
        cabo eletrico, extensao, parafuso, bucha, prego, cimento, argamassa, rejunte, tinta,
        massa corrida, pincel, rolo de pintura, lixa, fita isolante, fita veda rosca, silicone,
        cola, torneira, registro, cano, tubo, joelho, conexao, sifao, valvula, boia, encanador,
        eletricista, pedreiro, pintor, conserto, reparo, manutencao, mao de obra, servico, solda,
        borracha, gas refrigerante, refrigeracao, ferramenta, chave de fenda, martelo, alicate,
        broca, extintor, recarga, luz de emergencia, oleo lubrificante, alcool combustivel''',
}

# Abreviações comuns nas descrições de NF-e (palavra inteira -> palavra completa).
ABREVIACOES = {
    'refrig': 'refrigerante', 'refri': 'refrigerante', 'refr': 'refrigerante',
    'cerv': 'cerveja', 'cerj': 'cerveja', 'beb': 'bebida', 'whisk': 'whisky',
    'muss': 'mussarela', 'mussar': 'mussarela', 'mucarela': 'mussarela', 'mozarela': 'mussarela',
    'mozzarella': 'mussarela', 'qjo': 'queijo', 'qj': 'queijo', 'req': 'requeijao',
    'requeij': 'requeijao', 'cr': 'creme', 'cond': 'condensado',
    'fgo': 'frango', 'frgo': 'frango', 'frang': 'frango', 'peit': 'peito',
    'bov': 'bovina', 'sui': 'suina', 'pic': 'picanha', 'pica': 'picanha', 'fraldi': 'fraldinha',
    'cost': 'costela', 'contraf': 'contrafile', 'alc': 'alcatra', 'contraf': 'contrafile', 'mign': 'mignon', 'alcat': 'alcatra',
    'ling': 'linguica', 'lingui': 'linguica', 'linguic': 'linguica', 'carv': 'carvao',
    'deterg': 'detergente', 'desinf': 'desinfetante', 'amac': 'amaciante', 'sanit': 'sanitaria',
    'hipoc': 'hipoclorito', 'hig': 'higienico', 'pap': 'papel', 'toal': 'toalha', 'lix': 'lixo',
    'sab': 'sabao', 'sabon': 'sabonete',
    'acuc': 'acucar', 'arr': 'arroz', 'fei': 'feijao', 'feij': 'feijao', 'marg': 'margarina',
    'mant': 'manteiga', 'choc': 'chocolate', 'chocol': 'chocolate', 'bisc': 'biscoito',
    'azeit': 'azeite', 'temp': 'tempero', 'tom': 'tomate', 'bat': 'batata', 'ceb': 'cebola',
    'extr': 'extrato', 'molh': 'molho', 'farinh': 'farinha', 'macarr': 'macarrao',
    'min': 'mineral', 'desc': 'descartavel', 'descart': 'descartavel',
    'guard': 'guardanapo', 'guardan': 'guardanapo', 'sorv': 'sorvete', 'lamp': 'lampada',
}

# Palavras que não ajudam a reconhecer um item (unidades, embalagens, ligações).
NEUTRAS = {
    'kg', 'g', 'gr', 'grs', 'ml', 'l', 'lt', 'lts', 'un', 'und', 'unid', 'cx', 'pct', 'pc', 'pt',
    'fd', 'fardo', 'emb', 'c', 'com', 'de', 'da', 'do', 'das', 'dos', 'para', 'p', 'e', 'x',
    'tipo', 'tp', 'pet', 'lata', 'garrafa', 'gf', 'sc', 'bd', 'pote', 'resf', 'resfr', 'resfriado',
    'resfriada', 'cong', 'congelado', 'congelada', 'peca', 'vacuo', 'inteira', 'inteiro', 'kit',
}

# Família de produtos pela NCM (prefixo -> área). Prefixos mais longos têm prioridade.
NCM = {
    '0201': 'Churrasqueira', '0202': 'Churrasqueira', '1601': 'Churrasqueira',
    '4401': 'Churrasqueira', '4402': 'Churrasqueira',
    '0203': 'Cozinha', '0207': 'Cozinha', '0210': 'Cozinha', '03': 'Cozinha', '04': 'Cozinha',
    '07': 'Cozinha', '08': 'Cozinha', '09': 'Cozinha', '10': 'Cozinha', '11': 'Cozinha',
    '15': 'Cozinha', '16': 'Cozinha', '17': 'Cozinha', '19': 'Cozinha', '20': 'Cozinha',
    '21': 'Cozinha', '2209': 'Cozinha', '2501': 'Cozinha', '2711': 'Cozinha', '7607': 'Cozinha',
    '0901': 'Balcão', '22': 'Bebidas', '3924': 'Balcão',
    '1704': 'Loja', '2105': 'Loja', '2402': 'Loja', '2403': 'Loja',
    '2207': 'Limpeza', '3401': 'Limpeza', '3402': 'Limpeza', '3405': 'Limpeza',
    '3808': 'Limpeza', '4818': 'Limpeza', '9603': 'Limpeza',
    '2523': 'Manutenções', '3208': 'Manutenções', '3209': 'Manutenções', '3214': 'Manutenções',
    '3917': 'Manutenções', '7318': 'Manutenções', '82': 'Manutenções', '8481': 'Manutenções',
    '8536': 'Manutenções', '8539': 'Manutenções', '8544': 'Manutenções',
}

# Subgrupos de cada área e as palavras que os reconhecem (sem acento, minúsculas).
# Áreas que não aparecem aqui (Loja, Gastos fixos, Manutenções) não têm subgrupos.
# A primeira palavra reconhecida no nome manda; a ordem abaixo desempata palavras na mesma posição.
SUBGRUPOS = {
    'Cozinha': {
        'Conservas': 'conserva, conservas, milho, ervilha, azeitona, palmito, picles, cogumelo, champignon, seleta, atomatado, goiabada',
        'Temperos': 'tempero, sazon, caldo, colorau, pimenta, oregano, cominho, louro, folha de louro, vinagre, azeite, shoyu, molho, extrato de tomate, ketchup, maionese, mostarda, sal, curry, paprica, noz moscada',
        'Hortifruti': 'tomate, alface, batata, cebola, alho, cenoura, repolho, abobrinha, abobora, beterraba, pepino, chuchu, berinjela, banana, maca, laranja, limao, abacaxi, melancia, melao, brocolis, couve, couve flor, agriao, rucula, mamao, mandioca, aipim, pimentao, salsa, salsinha, cebolinha, coentro, cheiro verde, verdura, legume, fruta, morango, uva, manga, maracuja, batata palha',
        'Proteínas': 'frango, peito, peito de frango, file de frango, coxa, sobrecoxa, asa, carne, carne moida, acem, patinho, musculo, coxao, bacon, salsicha, calabresa, mortadela, ovo, peixe, tilapia, merluza, camarao, atum, sardinha, bacalhau, file',
        'Laticínios e frios': 'leite, leite condensado, creme de leite, doce de leite, queijo, mussarela, parmesao, requeijao, catupiry, iogurte, nata, presunto, manteiga, margarina',
        'Mercearia': 'arroz, feijao, oleo, farinha, farofa, macarrao, massa, espaguete, lasanha, acucar, amido, maizena, fermento, fuba, aveia, trigo, lentilha, grao de bico, pao, paes, pao frances, bolo, biscoito, bolacha, torrada, achocolatado, cacau',
    },
    'Churrasqueira': {
        'Carvão e lenha': 'carvao, carvao vegetal, lenha, acendedor',
        'Bovinos': 'picanha, alcatra, maminha, fraldinha, fraldao, contrafile, contra file, file mignon, mignon, costela, cupim, ancho, chorizo, prime rib, t bone, assado de tira, entrecot, entrecote, vazio, bovina, bovino, costelao, matambre, chuleta, denver, tomahawk, short rib, baby beef, miolo de alcatra, peca bovina, paleta',
        'Outras carnes': 'bisteca, lombo, pernil, cordeiro, carre, linguica, linguicinha, coracao, tulipa, medalhao, kafta, panceta, suina, suino, picanha suina, ovino, javali, cabrito, carneiro, leitao, porco, costelinha, barriga suina, frango, queijo coalho, pao de alho',
    },
    'Bebidas': {
        'Cervejas': 'cerveja, chopp, chope, heineken, brahma, skol, antarctica, budweiser, stella artois, amstel, itaipava, long neck',
        'Água': 'agua, agua mineral, agua com gas, agua sem gas, crystal, h2o, h2oh',
        'Polpas': 'polpa, polpas, suco, nectar, refresco, del valle, agua de coco',
        'Vinhos e destilados': 'vinho, espumante, vodka, cachaca, whisky, whiskey, gin, rum, licor, conhaque, campari',
        'Refrigerantes e energéticos': 'refrigerante, coca cola, coca, pepsi, guarana, fanta, sprite, tonica, agua tonica, schweppes, guaraviton, cc zero, coca zero, energetico, red bull, monster, isotonico, gatorade, cha gelado',
    },
    'Balcão': {
        'Sachês': 'sache, saches, adocante, acucar sache',
        'Café e chás': 'cafe, cafe em po, cafezinho, capsula, cappuccino, capuccino, cha',
        'Descartáveis e apoio': 'copo, copo descartavel, canudo, guardanapo, palito, palito de dente, mexedor, gelo, tampa',
    },
    'Limpeza': {
        'Químicos': 'detergente, desinfetante, agua sanitaria, sanitaria, hipoclorito, cloro, sabao, limpa vidro, limpa vidros, multiuso, sanitizante, desengordurante, alcool, alcool gel, amaciante, lava loucas, cera, limpador, desentupidor, pastilha sanitaria, odorizador, aromatizador, inseticida, ype, limpol',
        'Papéis e utensílios': 'papel higienico, papel toalha, toalha de papel, sabonete, saco de lixo, saco para lixo, lixo, esponja, palha de aco, bombril, vassoura, rodo, pano, pano de chao, pano de prato, flanela, balde, luva',
    },
}
SUB_NENHUM = ''  # sem subgrupo


def subgrupos_de(area):
    return list(SUBGRUPOS.get(area, {}))


def _compilar_sub():
    out = {}
    for area, grupos in SUBGRUPOS.items():
        termo_sub = {}
        for sub, texto in grupos.items():
            for termo in texto.split(','):
                termo = ' '.join(termo.split())
                if termo:
                    termo_sub.setdefault(termo, sub)
        termos = sorted(termo_sub, key=len, reverse=True)
        out[area] = (termo_sub, re.compile(r'\b(' + '|'.join(re.escape(t) for t in termos) + r')(?:s|es)?\b'))
    return out


_SUB = _compilar_sub()


def sub_por_nome(nome, area):
    if area not in _SUB:
        return None
    termo_sub, rx = _SUB[area]
    m = rx.search(expandir(nome))
    return termo_sub[m.group(1)] if m else None


def sub_por_regras(nome, area, regras):
    """Regras ensinadas: [(palavra, área, subgrupo)]. Só valem dentro da área do item; a mais longa vence."""
    texto = f' {expandir(nome)} '
    for termo, a, sub in sorted(regras, key=lambda r: -len(r[0])):
        t = nome_norm(termo)
        if a == area and t and re.search(r'(?<![a-z0-9])' + re.escape(t) + r'(?:s|es)?(?![a-z0-9])', texto):
            return sub
    return None


def classificar_sub(nome, area, regras=()):
    """Devolve (subgrupo, origem). Vazio quando a área não tem subgrupos ou nada foi reconhecido."""
    if area not in _SUB:
        return SUB_NENHUM, ''
    sub = sub_por_regras(nome, area, regras)
    if sub in SUBGRUPOS[area]:
        return sub, 'aprendido'
    sub = sub_por_nome(nome, area)
    return (sub, 'nome') if sub else (SUB_NENHUM, '')


ORIGENS = {  # texto mostrado na tela
    'manual': 'definida por você', 'aprendido': 'aprendida', 'nome': 'pelo nome',
    'ncm': 'pela NCM', 'fornecedor': 'pelo fornecedor', 'pendente': 'sem sugestão',
}


def nome_norm(s):
    """Minúsculas, sem acento, só letras e números separados por espaço."""
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return ' '.join(re.findall(r'[a-z]+|[0-9]+', s))


def expandir(nome):
    return ' '.join(ABREVIACOES.get(t, t) for t in nome_norm(nome).split())


def _compilar():
    termo_area = {}
    for area, texto in PALAVRAS.items():
        for termo in texto.split(','):
            termo = ' '.join(termo.split())
            if termo:
                termo_area[termo] = area
    # Termos longos primeiro: na mesma posição, "agua sanitaria" vence "agua".
    termos = sorted(termo_area, key=len, reverse=True)
    rx = re.compile(r'\b(' + '|'.join(re.escape(t) for t in termos) + r')(?:s|es)?\b')
    return termo_area, rx


TERMO_AREA, TERMOS_RX = _compilar()
NCM_ORDEM = sorted(NCM.items(), key=lambda x: -len(x[0]))


def por_nome(nome):
    m = TERMOS_RX.search(expandir(nome))  # a primeira palavra reconhecida manda
    return TERMO_AREA[m.group(1)] if m else None


def por_ncm(ncm):
    ncm = re.sub(r'\D', '', str(ncm or ''))
    if len(ncm) < 4:
        return None
    for prefixo, area in NCM_ORDEM:
        if ncm.startswith(prefixo):
            return area
    return None


def palavras_uteis(nome):
    return [t for t in expandir(nome).split() if len(t) >= 3 and not t.isdigit() and t not in NEUTRAS]


def por_exemplos(nome, exemplos):
    """Procura o item já classificado por você mais parecido (mesma primeira palavra)."""
    a = palavras_uteis(nome)
    if not a:
        return None
    sa, melhor, area_melhor = set(a), 0.0, None
    for outro, area in exemplos:
        b = palavras_uteis(outro)
        if not b or b[0] != a[0]:
            continue
        sb = set(b)
        nota = len(sa & sb) / len(sa | sb)
        if nota > melhor:
            melhor, area_melhor = nota, area
    return area_melhor if melhor >= 0.5 else None


# Sabores e adjetivos: descrevem o item sem dizer o que ele é ('bala AO LEITE', 'fraldão OURO')
SABORES = set("""uva limao morango melancia laranja abacaxi maracuja manga pessego coco menta hortela chocolate leite
bacon mel canela baunilha framboesa banana maca acerola goiaba caramelo pimenta churrasco cebola alho queijo
amendoim ouro prata premium especial tradicional original natural""".split())
CORTES = re.compile(r'\b(?:picanha|alcatra|maminha|fraldinha|fraldao|fralda|contrafile|contra file|mignon|'
                    r'costela|costelinha|cupim|ancho|chorizo|t bone|entrecot|entrecote|vazio|bisteca|lombo|pernil|'
                    r'paleta|carre|linguica|'
                    r'panceta|tulipa|coxao|patinho|acem|musculo|matambre|chuleta|tomahawk)s?\b')


def _palavra_solta_vale(termo, texto):
    """Uma regra de UMA palavra decide a área deste nome? Sabor só vale como primeira palavra; as outras não
    passam por cima do que o nome já diz com segurança (a palavra do começo ou um corte de carne)."""
    rx = re.compile(r'\b' + re.escape(termo) + r'(?:s|es)?\b')
    if rx.match(texto):
        return True
    if termo in SABORES:
        return False
    achado = rx.search(texto)
    for m in (TERMOS_RX.match(texto), CORTES.search(texto)):
        if m and not (m.start() < achado.end() and achado.start() < m.end()):
            return False
    return True


def por_regras(nome, regras):
    """Regras ensinadas pelo usuário: [(palavra ou expressão, área)]. A do nome inteiro vence; depois a mais longa."""
    texto = expandir(nome)
    inteiros = {nome_norm(nome), texto}
    for termo, area in sorted(regras, key=lambda r: (nome_norm(r[0]) not in inteiros, -len(r[0]))):
        t = nome_norm(termo)
        if not t or not re.search(r'(?<![a-z0-9])' + re.escape(t) + r'(?:s|es)?(?![a-z0-9])', texto):
            continue
        if t in inteiros or ' ' in t or _palavra_solta_vale(t, texto):
            return area
    return None


def termo_sugerido(nome):
    """Palavra que melhor resume o item para virar regra (ex.: 'agua mineral')."""
    m = TERMOS_RX.search(expandir(nome))
    if m:
        return m.group(1)
    uteis = palavras_uteis(nome)
    return uteis[0] if uteis else ''


def classificar(nome, ncm='', exemplos=(), area_fornecedor=None, regras=()):
    """Devolve (área, origem). Nunca é certeza: o usuário pode corrigir."""
    for origem, area in (('aprendido', por_regras(nome, regras)),
                         ('aprendido', por_exemplos(nome, exemplos)),
                         ('nome', por_nome(nome)),
                         ('ncm', por_ncm(ncm)),
                         ('fornecedor', area_fornecedor)):
        if area in AREAS:
            return area, origem
    return PENDENTE, 'pendente'


def valid_gtin(s):
    s = str(s or '')
    if len(s) not in (8, 12, 13, 14) or not s.isdigit() or int(s) == 0:
        return False
    soma = sum(int(x) * (3 if i % 2 == 0 else 1) for i, x in enumerate(reversed(s[:-1])))
    return int(s[-1]) == (-soma) % 10
