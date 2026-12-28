"""Vocabulário padrão da separação de itens (produtos, variantes, tipos, características e marcas).

Tudo que está aqui é só o ponto de partida. O que o usuário ensina fica na tabela `vocabulario` do
banco e tem prioridade sobre este arquivo. Para o programa conhecer mais uma palavra, basta uma linha.

Formato das linhas (campos separados por `|`, termos de um mesmo significado separados por vírgula,
sempre sem acento e em minúsculas):

    classe | termos | valor | escopo | extra

* classe  - produto, variante_nome, tipo, marca, caracteristica ou ignorar;
* valor   - o texto mostrado ao usuário (ex.: Açúcar, Longa vida, Italac);
* escopo  - nome_norm do produto em que a linha vale (vazio = vale para todos);
* extra   - produto: prioridade (1 = ingrediente simples, 2 = derivado, 3 = categoria forte; o de maior
            prioridade vence, empate vale o mais à esquerda); marca, tipo e característica: produto que a
            palavra implica quando a descrição não traz o produto (ex.: Skol -> Cerveja).

Variante que entra no NOME (classe variante_nome) separa produtos: "Açúcar refinado" e "Açúcar cristal"
são comparados em grupos diferentes. Tipo (integral, desnatado) e característica não separam.
"""

PRODUTOS = '''
produto|leite|Leite||1
produto|leite condensado,leite cond|Leite condensado||2
produto|creme de leite,creme leite,cr leite,cr de leite|Creme de leite||2
produto|leite em po|Leite em pó||2
produto|leite de coco|Leite de coco||2
produto|doce de leite,doce leite,ddl|Doce de leite||2
produto|requeijao,req|Requeijão||2
produto|queijo|Queijo||1
produto|mussarela,muss,mucarela,mozarela,queijo mussarela,queijo muss|Mussarela||2
produto|parmesao,queijo parmesao|Parmesão||2
produto|cheddar|Cheddar||1
produto|manteiga|Manteiga||2
produto|margarina|Margarina||2
produto|iogurte|Iogurte||2
produto|chocolate,choc|Chocolate||1
produto|achocolatado|Achocolatado||2
produto|acucar|Açúcar||2
produto|sal|Sal||2
produto|arroz|Arroz||2
produto|feijao|Feijão||2
produto|farinha|Farinha||2
produto|macarrao,mac,massa|Macarrão||2
produto|oleo|Óleo||2
produto|azeite|Azeite||2
produto|vinagre|Vinagre||2
produto|maionese|Maionese||2
produto|ketchup,catchup|Ketchup||2
produto|mostarda|Mostarda||2
produto|molho de tomate,molho tomate|Molho de tomate||2
produto|extrato de tomate|Extrato de tomate||2
produto|polpa de tomate,polpa tomate|Polpa de tomate||3
produto|tomate seco|Tomate seco||2
produto|ervilha|Ervilha||2
produto|milho verde|Milho verde||2
produto|grao de bico|Grão-de-bico||2
produto|sagu|Sagu||2
produto|amendoim|Amendoim||2
produto|coco ralado|Coco ralado||2
produto|emulsificante e estabilizante|Emulsificante e estabilizante||2
produto|gelatina|Gelatina||3
produto|maria mole,doce maria mole|Maria mole||3
produto|polpa|Polpa||3
produto|suco|Suco||3
produto|nectar|Néctar||3
produto|refresco em po,refresco|Refresco em pó||3
produto|donuts,donut|Donuts||3
produto|picole|Picolé||3
produto|sorvete|Sorvete||3
produto|bala,balas|Bala||3
produto|pastilha|Pastilha||3
produto|chiclete,g mascar,goma de mascar|Goma de mascar||3
produto|goma,gomets|Goma||2
produto|biscoito,bolacha|Biscoito||3
produto|wafer,waffer|Wafer||3
produto|empadao|Empadão||3
produto|bacon|Bacon||2
produto|presunto|Presunto||2
produto|linguica,ling|Linguiça||2
produto|salsicha|Salsicha||2
produto|batata chips|Batata chips||3
produto|candybar|Candy bar||2
produto|chocostick|ChocoStick||3
produto|refrigerante,refri,refrig|Refrigerante||3
produto|cerveja,cerv|Cerveja||3
produto|agua mineral|Água mineral||3
produto|agua tonica,tonica|Água tônica||3
produto|agua|Água||1
produto|cafe|Café||2
produto|energetico|Energético||3
produto|isotonico|Isotônico||3
produto|cappuccino,cappu,capuccino|Cappuccino||2
produto|bebida lactea,beb lactea|Bebida láctea||3
produto|ovo de chocolate|Ovo de chocolate||3
produto|ovo|Ovo||1
produto|picanha|Picanha||2
produto|alcatra|Alcatra||2
produto|maminha da alcatra,maminha|Maminha||2
produto|contra file,contrafile|Contrafilé||2
produto|file mignon|Filé mignon||2
produto|file com bacon|Filé com bacon||2
produto|coxao mole|Coxão mole||2
produto|cupim|Cupim||2
produto|fralda|Fralda||2
produto|ponta de agulha|Ponta de agulha||2
produto|ponta de peito|Ponta de peito||2
produto|peito sem osso|Peito sem osso||2
produto|jacare|Jacaré||2
produto|costela|Costela||2
produto|frango|Frango||2
produto|miudos|Miúdos||1
produto|carne|Carne||1
produto|bife do vazio,bife de vazio,bife vazio,vazio bovino|Vazio||2
produto|marmitex,marmita|Marmitex||3
produto|copo|Copo||1
produto|batata|Batata||2
produto|cebola|Cebola||2
produto|alho poro|Alho-poró||3
produto|alho|Alho||2
produto|tomate|Tomate||2
produto|cenoura|Cenoura||2
produto|beterraba|Beterraba||2
produto|chuchu|Chuchu||2
produto|berinjela|Berinjela||2
produto|pepino|Pepino||2
produto|pimentao|Pimentão||2
produto|brocolis|Brócolis||2
produto|couve|Couve||2
produto|salsa|Salsa||2
produto|abobora|Abóbora||2
produto|abobrinha|Abobrinha||2
produto|abacaxi,abacaixi|Abacaxi||1
produto|banana|Banana||2
produto|laranja|Laranja||1
produto|limao|Limão||1
produto|maca|Maçã||1
produto|mamao|Mamão||2
produto|manga|Manga||1
produto|maracuja|Maracujá||1
produto|melancia|Melancia||2
produto|melao|Melão||2
produto|kiwi|Kiwi||2
produto|uva|Uva||1
produto|morango|Morango||1
produto|coco|Coco||1
produto|detergente,deterg|Detergente||2
produto|agua sanitaria|Água sanitária||2
produto|cloro gel|Cloro gel||2
produto|cloro|Cloro||1
produto|desinfetante|Desinfetante||2
produto|lava louca,lava loucas|Lava-louças||2
produto|sabao em po,sabao po|Sabão em pó||2
produto|esponja de aco,la de aco|Esponja de aço||3
produto|esponja|Esponja||2
produto|papel higienico,papel hig|Papel higiênico||2
produto|papel toalha,toalha pap,toalha de papel|Papel toalha||2
produto|rodo|Rodo||2
produto|pano magico|Pano mágico||2
produto|bandeija,bandeja|Bandeja||2
produto|forma|Forma||2
produto|borracha|Borracha||1
produto|mangueira de gas|Mangueira de gás||2
produto|grampo|Grampo||2
produto|recibo comercial|Recibo comercial||2
produto|cartao ponto|Cartão ponto||2
produto|samambaia|Samambaia||2
produto|cigarro|Cigarro||2
produto|detergente desincrustante,deterg desincrustante|Detergente desincrustante||3
'''

# produtos vendidos sozinhos (por unidade) que dispensam tamanho; os demais pedem tamanho (senão: conferir)
AVULSOS = set('''abacaxi laranja limao maca mamao manga maracuja melancia melao kiwi uva morango coco banana
abobora abobrinha alho alho-poro tomate cenoura beterraba chuchu berinjela pepino pimentao brocolis couve
salsa cebola batata ovo rodo pano-magico bandeja forma borracha mangueira-de-gas grampo recibo-comercial
cartao-ponto samambaia esponja papel-toalha papel-higienico'''.split())

# produtos cujo nome SEMPRE precisa de variante (sem ela: conferir)
EXIGE_VARIANTE = ('acucar', 'feijao', 'farinha', 'refrigerante')

# tamanho padrão quando a descrição não traz: produto -> (medida, quantidade, rótulo, características exigidas)
TAMANHO_PADRAO = {
    'leite': ('ml', 1000, '1 L', ('uht', 'longa vida')),
}

# o texto vira "Produto + variante": Açúcar refinado, Leite condensado, Batata doce...
VARIANTES = '''
variante_nome|refinado,refinada|refinado|acucar
variante_nome|cristal|cristal|acucar
variante_nome|demerara|demerara|acucar
variante_nome|mascavo|mascavo|acucar
variante_nome|confeiteiro|confeiteiro|acucar
variante_nome|impalpavel|impalpável|acucar
variante_nome|refinado,refinada|refinado|sal
variante_nome|grosso|grosso|sal
variante_nome|marinho|marinho|sal
variante_nome|rosa|rosa|sal
variante_nome|arborio,arboreo|arbório|arroz
variante_nome|parboilizado,parboiled|parboilizado|arroz
variante_nome|integral|integral|arroz
variante_nome|agulhinha|agulhinha|arroz
variante_nome|japones|japonês|arroz
variante_nome|carioca|carioca|feijao
variante_nome|cola|cola|refrigerante
variante_nome|guarana|guaraná|refrigerante
variante_nome|lar,laranja|laranja|refrigerante
variante_nome|uva|uva|refrigerante
variante_nome|limao|limão|refrigerante
variante_nome|citrus|citrus|refrigerante
variante_nome|tutti frutti|tutti-frutti|refrigerante
variante_nome|preto|preto|feijao
variante_nome|branco|branco|feijao
variante_nome|fradinho|fradinho|feijao
variante_nome|vermelho|vermelho|feijao
variante_nome|trigo|de trigo|farinha
variante_nome|mandioca|de mandioca|farinha
variante_nome|rosca|de rosca|farinha
variante_nome|milho|de milho|farinha
variante_nome|soja|de soja|oleo
variante_nome|girassol|de girassol|oleo
variante_nome|canola|de canola|oleo
variante_nome|milho|de milho|oleo
variante_nome|alcool|de álcool|vinagre
variante_nome|vinho|de vinho|vinagre
variante_nome|maca|de maçã|vinagre
variante_nome|balsamico|balsâmico|vinagre
variante_nome|doce|doce|batata
variante_nome|palha|palha|batata
variante_nome|palito|palito|batata
variante_nome|crocante|crocante|batata
variante_nome|cabotia|cabotiá|abobora
variante_nome|moranga|moranga|abobora
variante_nome|paulista|paulista|abobora
variante_nome|formosa|formosa|mamao
variante_nome|papaia|papaia|mamao
variante_nome|verde|verde|pimentao
variante_nome|vermelho|vermelho|pimentao
variante_nome|amarelo,amar|amarelo|pimentao
variante_nome|cozido|cozido|presunto
variante_nome|suina,suino|suína|costela
variante_nome|bovina,bovino|bovina|costela
variante_nome|coxa e sobrecoxa,coxa com sobrecoxa,coxa com sobre|coxa e sobrecoxa|frango
variante_nome|coxa|coxa|frango
variante_nome|sobrecoxa|sobrecoxa|frango
variante_nome|file de peito|filé de peito|frango
variante_nome|meio da asa|meio da asa|frango
variante_nome|coracao|coração|frango
variante_nome|asa|asa|frango
variante_nome|condensado,cond|condensado|leite
variante_nome|em po|em pó|leite
variante_nome|fermentado|fermentado|leite
variante_nome|isopor,isop|isopor|copo
variante_nome|descartavel,desc|descartável|copo
variante_nome|suina,suino|suína|carne
variante_nome|bovina,bovino|bovina|carne
'''

TIPOS = '''
tipo|integral,int|Integral|leite
tipo|desnatado,desn|Desnatado|leite
tipo|semidesnatado,semi desnatado,semi|Semidesnatado|leite
tipo|integral|Integral|
tipo|zero,zero acucar|Zero|
tipo|diet|Diet|
tipo|light|Light|
tipo|original|Original|
tipo|pilsen|Pilsen|
tipo|malzbier|Malzbier|cerveja
tipo|chopp,chp|Chopp|
tipo|caturra|Caturra|banana
tipo|taiti|Taiti|limao
tipo|monalisa|Monalisa|batata
tipo|especial|Especial|
tipo|extra|Extra|
tipo|saladete|Saladete|tomate
tipo|japones|Japonês|pepino
tipo|roxa|Roxa|
tipo|pera|Pera|laranja
tipo|amarelo|Amarelo|melao
tipo|azedo|Azedo|maracuja
tipo|folha|Folha|couve
tipo|t 1,tipo 1|Tipo 1|
tipo|t 2,tipo 2|Tipo 2|
tipo|premium|Premium|
tipo|pure gold|Gold|
'''

# classe | termos | valor | escopo (produto em que vale; vazio = todos)
CARACTERISTICAS = '''
caracteristica|longa vida,lv|Longa vida|leite
caracteristica|uht,uat|UHT|leite
caracteristica|com tampa|Com tampa|
caracteristica|com gas|Com gás|
caracteristica|sem gas|Sem gás|
caracteristica|sem lactose,zero lactose|Zero lactose|
caracteristica|sem sabor|Sem sabor|
caracteristica|incolor|Incolor|
caracteristica|lata,lt,latas|Lata|
caracteristica|pet|Pet|
caracteristica|garrafa,gf|Garrafa|
caracteristica|vidro,vd|Vidro|
caracteristica|long neck,ln|Long neck|
caracteristica|retornavel|Retornável|
caracteristica|ret|Retornável|refrigerante
caracteristica|ret|Retornável|cerveja
caracteristica|zero alcool|Zero álcool|
caracteristica|resfriado,resfriada,resfr,rf|Resfriado|
caracteristica|congelado,congelada,cong,con|Congelado|
caracteristica|bovino,bovina|Bovino|
caracteristica|suino,suina|Suíno|
caracteristica|com osso|Com osso|
caracteristica|sem osso,sem o|Sem osso|
caracteristica|com pele|Com pele|
caracteristica|sem pele,sem p|Sem pele|
caracteristica|meia carcaca|Meia carcaça|
caracteristica|aperitivo|Aperitivo|
caracteristica|manta|Manta|
caracteristica|assado|Assado|
caracteristica|massa fina|Massa fina|
caracteristica|crocante|Crocante|
caracteristica|tradicional|Tradicional|
caracteristica|profissional|Profissional|
caracteristica|umido,umid|Úmido|
caracteristica|adocado,adoc|Adoçado|
caracteristica|ao leite|Ao leite|
caracteristica|em agua|Em água|
caracteristica|para delivery,p delivery|Para delivery|
caracteristica|bdj|Bandeja|
caracteristica|env|Envelopado|
caracteristica|envelope|Envelope|
caracteristica|pote plastico|Pote plástico|
caracteristica|concentrado|Concentrado|
caracteristica|misto|Misto|
caracteristica|mix|Mix|
caracteristica|blactea|Bebida láctea|
caracteristica|masti,mastigavel|Mastigável|
caracteristica|vitc|Vitamina C|
caracteristica|swirl|Swirl|
caracteristica|ultra|Ultra|
caracteristica|fresh|Fresh|
caracteristica|joy|Joy|
caracteristica|bueno|Bueno|
caracteristica|ovo|Ovo|
caracteristica|lava piso|Lava piso|
caracteristica|passa cera|Passa cera|
caracteristica|limpeza pesada|Limpeza pesada|
caracteristica|dupla|Dupla|
caracteristica|inox|Inox|
caracteristica|galvanizado,galvanizad|Galvanizado|
caracteristica|grano duro,g d|Grano duro|
caracteristica|cheesecake|Cheesecake|
caracteristica|dark|Dark|
caracteristica|white|White|
caracteristica|laka|Laka|
caracteristica|flowpack|Flowpack|
caracteristica|multipack|Multipack|
caracteristica|claro|Claro|
caracteristica|bastao|Bastão|
caracteristica|tubo|Tubo|
caracteristica|wash machine|Wash machine|
caracteristica|frutas|Frutas|
caracteristica|salada de frutas|Salada de frutas|
caracteristica|frutas vermelhas|Frutas vermelhas|
caracteristica|creme de avela|Creme de avelã|
caracteristica|choco branco|Chocolate branco|
caracteristica|guarana|Guaraná|
caracteristica|limoneto|Limoneto|
caracteristica|cheesecake de morango|Cheesecake de morango|
caracteristica|avela|Avelã|
caracteristica|hortela|Hortelã|
caracteristica|menta|Menta|
caracteristica|mentol|Mentol|
caracteristica|tutti frutti|Tutti-frutti|
caracteristica|melancia menta|Melancia e menta|
caracteristica|pessego|Pêssego|
caracteristica|framboesa|Framboesa|
caracteristica|acerola|Acerola|
caracteristica|citrus|Citrus|
caracteristica|pomelo|Pomelo|
caracteristica|canela|Canela|
caracteristica|ddl|Doce de leite|
caracteristica|recheado,biscoito recheado|Recheado|
caracteristica|brix|Brix|
caracteristica|pizza|Pizza|
caracteristica|havai|Havaí|abacaxi
caracteristica|gel|Gel|
caracteristica|beijos|Beijos|
caracteristica|dentadura|Dentadura|
caracteristica|minhoca citrica,minhoca|Minhoca cítrica|
caracteristica|ovos fritos|Ovos fritos|
caracteristica|mgo|Manga|
caracteristica|morango silvestre|Morango silvestre|
caracteristica|citrica|Cítrica|
caracteristica|edge|Edge|
caracteristica|ninja|Ninja|brocolis
caracteristica|temp|Temperado|
caracteristica|choc leite,chocolate leite,chocolate ao leite|Chocolate ao leite|
caracteristica|palha|Palha|
caracteristica|avulso|Avulso|
caracteristica|cafeina|Sem cafeína|
caracteristica|sem cafeina|Sem cafeína|
caracteristica|rt|Retornável|
caracteristica|lavanda|Lavanda|
caracteristica|max forno|Max forno|
caracteristica|leve pague|Leve mais, pague menos|
caracteristica|sem tranca|Sem tranca|
caracteristica|bolo|Para bolo|
caracteristica|caramelo|Caramelo|
caracteristica|mor|Morango|bala
caracteristica|aco|Aço|
caracteristica|verde|Verde|
caracteristica|barbie|Barbie|
caracteristica|hot wheels|Hot Wheels|
caracteristica|eco|Eco|
caracteristica|ultr|Ultra|
caracteristica|strwbry dream|Strawberry dream|
caracteristica|peachy keen|Peachy keen|
caracteristica|energy|Energy|
caracteristica|liso|Liso|
caracteristica|mango loco|Mango loco|
caracteristica|watermelon|Melancia|
caracteristica|plas|Plástica|
caracteristica|prontinho|Pronto para beber|
caracteristica|b ready|B-Ready|
caracteristica|churrasco|Churrasco|
caracteristica|creme e cebola|Creme e cebola|
caracteristica|sugar free|Sem açúcar|
caracteristica|summer|Summer|
caracteristica|amido|Com amido|
caracteristica|gord|Com gordura vegetal|
caracteristica|scoth|Scotch|
caracteristica|cristal|Cristal|sal
caracteristica|two|Two|
caracteristica|suave|Suave|
caracteristica|balde|Balde|
caracteristica|senses|Senses|
caracteristica|int|Interfolhado|papel toalha
caracteristica|cel|Celulose|
caracteristica|luxo|Luxo|
caracteristica|canhoto|Com canhoto|
caracteristica|aparada|Aparada|
caracteristica|boi aparada|Aparada|
tipo|pil|Pilsen|
caracteristica|coracao|Coração|
caracteristica|amer|Amer|
ignorar|lt,tr||leite
caracteristica|branco|Branco|
caracteristica|sem ponta|Sem ponta|
'''

# palavras que o programa já sabe que não informam nada (nem marca, nem tipo)
IGNORAR = set('''cx caixa fardo fd fdo pct pcte pacote sh shrink npal fl fi mainline rot ks un und unid unids unidade
dp br xw ref cart cartao bandeja cp de da do das dos e o a as os em para c s com sem ao no na tipo mondelez
pc pt bd uni exb ex sc saco pack gfa kg g ml l lt tr up mm cm fls folhas folha ou por x t b m d aprox peca
pecas kit vacuo maniline novo emb dy mais ate cada refr bebida sabor padrao lb'''.split())

# marca | termos | nome | produto que a marca implica (usado quando a descrição não traz o produto)
MARCAS = '''
marca|lider|Líder|
marca|italac|Italac|Leite
marca|piracanjuba|Piracanjuba|Leite
marca|parmalat|Parmalat|Leite
marca|tirol|Tirol|Leite
marca|frimesa|Frimesa|
marca|ninho|Ninho|
marca|batavo|Batavo|
marca|elege|Elegê|
marca|lactobom|Lactobom|
marca|languiru|Languiru|
marca|aurora|Aurora|
marca|castrolanda|Castrolanda|
marca|cativa|Cativa|
marca|santa clara|Santa Clara|
marca|quata|Quatá|
marca|camponesa|Camponesa|
marca|polly|Polly|
marca|parati|Parati|
marca|sabor sul|Sabor Sul|
marca|rampineli|Rampineli|
marca|todeschini|Todeschini|
marca|camil|Camil|
marca|caldo bom|Caldo Bom|
marca|tio joao|Tio João|
marca|namorado|Namorado|
marca|urbano|Urbano|
marca|prato fino|Prato Fino|
marca|cepera|Cepêra|
marca|hemmer|Hemmer|
marca|dusul|Dusul|
marca|heinz|Heinz|
marca|quero|Quero|
marca|fugini|Fugini|
marca|marajoara|Marajoara|
marca|uniao|União|
marca|alto alegre|Alto Alegre|
marca|da barra|Da Barra|
marca|coamo|Coamo|
marca|sadia|Sadia|
marca|perdigao|Perdigão|
marca|seara|Seara|
marca|mococa|Mococa|
marca|itambe|Itambé|
marca|delta|Delta|
marca|rohden|Rohden|
marca|newbraz|Newbraz|
marca|parmato|Parmato|
marca|gaivota|Gaivota|
marca|heinig|Heinig|
marca|hellmanns|Hellmann's|Maionese
marca|maguary|Maguary|Suco
marca|stella d oro|Stella D'oro|
marca|stella artois|Stella Artois|Cerveja
marca|ducoco|Ducoco|
marca|apti|Apti|
marca|best pulp|Best Pulp|
marca|polpanorte|Polpanorte|
marca|nevasca|Nevasca|
marca|o sabor da batata|O Sabor da Batata|
marca|do chef,dochef|Do Chef|
marca|friboi|Friboi|
marca|jumbo|Jumbo|
marca|maturatta|Maturatta|
marca|moc grill|Moc Grill|
marca|cheff d casa|Cheff D Casa|
marca|granoro|Granoro|
marca|cantu|Cantu|
marca|grand valle|Grand Valle|
marca|frutitas|Frutitas|
marca|dalia|Dália|
marca|limpol|Limpol|
marca|bombril|Bombril|
marca|scotch brite|Scotch-Brite|
marca|gota limpa|Gota Limpa|
marca|m rodos|M Rodos|
marca|estera|Estera|
marca|cai cai|Cai Cai|
marca|mili|Mili|
marca|gir sol|Gir Sol|
marca|fini|Fini|
marca|pringles|Pringles|Batata chips
marca|trident|Trident|Goma de mascar
marca|halls|Halls|Bala
marca|tic tac|Tic Tac|Bala
marca|fruittella|Fruittella|Bala
marca|trento|Trento|Chocolate
marca|oreo|Oreo|Biscoito
marca|club social|Club Social|Biscoito
marca|negresco|Negresco|Biscoito
marca|bono|Bono|Biscoito
marca|bis|Bis|Chocolate
marca|baton|Baton|Chocolate
marca|garoto|Garoto|Chocolate
marca|kinder|Kinder|Chocolate
marca|nutella|Nutella|
marca|nescau|Nescau|Achocolatado
marca|nescafe|Nescafé|
marca|nest,nestle|Nestlé|
marca|coca cola,coca,cc|Coca-Cola|Refrigerante
marca|fanta|Fanta|Refrigerante
marca|sprite|Sprite|Refrigerante
marca|sukita|Sukita|Refrigerante
marca|schweppes,schw|Schweppes|Refrigerante
marca|pepsi|Pepsi|Refrigerante
marca|antarctica|Antarctica|
marca|brahma|Brahma|Cerveja
marca|skol|Skol|Cerveja
marca|heineken|Heineken|Cerveja
marca|sol premium|Sol Premium|Cerveja
marca|budweiser|Budweiser|Cerveja
marca|red bull|Red Bull|Energético
marca|monster|Monster|Energético
marca|gatorade|Gatorade|Isotônico
marca|crystal|Crystal|Água mineral
marca|h2oh|H2OH|Água saborizada
marca|del valle,dv|Del Valle|Néctar
marca|tang|Tang|Refresco em pó
marca|yopro|YoPro|
marca|do chef friboi|Do Chef|
marca|moranguete|Moranguete|
marca|gard fru|Gard Fru|
'''

# Cervejas chamadas só pelo nome ('ORIGINAL 600ML'): a palavra só vale quando começa a descrição, não há outro
# produto reconhecido e há volume ou embalagem de bebida ('BISCOITO ... ORIGINAL' e 'STELLA D'ORO' não são cerveja).
CERVEJAS_PELO_NOME = {'original': 'Original', 'stella': 'Stella Artois', 'eisenbahn': 'Eisenbahn', 'amstel': 'Amstel',
                      'corona': 'Corona', 'spaten': 'Spaten'}
EMBALAGEM_DE_BEBIDA = {'lata', 'long', 'ln', 'neck', 'garrafa', 'gf', 'gfa'}

# característica que implica um produto quando a descrição não traz o produto
# Refrigerante é comparado por sabor (decisão do usuário na 0.11): o sabor entra no nome.
# Sabores que podem vir como característica (ex.: 'Uva' é também produto/fruta e fica demovido).
SABORES_REFRIGERANTE = {'cola': 'cola', 'guarana': 'guaraná', 'laranja': 'laranja', 'uva': 'uva',
                        'limao': 'limão', 'citrus': 'citrus', 'tutti frutti': 'tutti-frutti'}
# Marcas que já dizem o sabor quando a descrição não traz (Fanta/Sukita sem sabor = laranja).
SABOR_DA_MARCA = {'Coca-Cola': 'cola', 'Pepsi': 'cola', 'Sprite': 'limão', 'Fanta': 'laranja', 'Sukita': 'laranja'}

IMPLICA_CARACTERISTICA = {'Guaraná': 'Refrigerante', 'Pilsen': 'Cerveja'}

# produto implicado pelo produto Chopp (a Brahma Chopp é cerveja)
PRODUTO_EQUIVALENTE = {'Chopp': 'Cerveja'}
