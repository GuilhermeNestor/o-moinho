# Separação automática do item

Cada item cadastrado (`products`) é separado em: **produto**, **tipo**, **marca**, **características**,
**tamanho** e **embalagem**. É isso que permite à tela Preços comparar "Leite de 1 L" de todas as marcas
na mesma linha. O resultado fica na tabela `analise_item` (ver `BANCO.md`).

Código: `moinho/cadastro/separacao.py` (decisão e aprendizado), `vocabulario.py` (palavras que já vêm no
programa), `medidas.py` (tamanho e embalagem), `moinho/telas/comparacao.py` (rotas) e `web/js/separacao.js`
(formulário "Corrigir separação").

São só regras que dá para ler e corrigir; não há rede neural nem internet.

## Exemplos

Entrada (descrição na nota + unidade) e o que o programa separa. "Conferir" = o item aparece em
"Separação para conferir".

| Descrição (unidade) | Produto | Tipo | Marca | Características | Tamanho | Embalagem | Situação |
|---|---|---|---|---|---|---|---|
| `LEITE ITALAC 1L INTEGRAL C/TAMPA` (UN) | Leite | Integral | Italac | Com tampa | 1 L | 1 | certo |
| `COCA COLA LT12 350ML FL` (UN) | Refrigerante cola | | Coca-Cola | | 350 ml | 12 | certo |
| `FANTA UVA 350ML` e `SUKITA UVA 350ML` (UN) | Refrigerante uva | | Fanta / Sukita | | 350 ml | 1 | certo (os dois ficam no mesmo grupo de preço) |
| `Monster Energy 473ml 06 CP` (UN) | Energético | | Monster | Energy | 473 ml | 6 | certo |
| `BATON 32(30x16g)` (CX) | Chocolate | | Baton | | 16 g | 30 | conferir: "Confira a quantidade por caixa: a descrição diz 32(30x...)" |
| `LEITE LONGA VIDA ITALAC` (UN) | Leite | | Italac | Longa vida | 1 L (presumido) | 1 | certo |
| `ACUCAR 1KG` (UN) | Açúcar | | | | 1 kg | 1 | conferir: "Açúcar sem variante no nome" |
| `ACUCAR REFINADO ... 5KG` (UN) | Açúcar refinado | | (marca da descrição) | | 5 kg | 1 | certo |

Como ler os casos:

- `LT12` é "12 latas/garrafas na embalagem" e `350ML` é o tamanho de cada uma; por isso o preço sai por unidade
  de 350 ml, e a caixa (CX) divide pela embalagem.
- `06 CP` é "6 em pack". `32(30x16g)` mistura dois números (32 e 30): o programa fica com 30 x 16 g, mas
  avisa para você conferir quantas unidades vêm na caixa.
- No leite longa vida sem tamanho na descrição, o tamanho 1 L é **presumido** (o item fica marcado como
  presumido, mas não vai para conferir).
- Açúcar, feijão, farinha e refrigerante **precisam** de variante no nome (refinado, cristal, carioca,
  cola...); sem ela o item vai para conferir.
- **Refrigerante é comparado por sabor.** O sabor entra no nome do produto: Refrigerante cola, limão, laranja,
  uva, guaraná, citrus ou tutti-frutti. Por isso "Refrigerante uva 350 ml" junta Fanta Uva e Sukita Uva, e
  Refrigerante cola e Refrigerante uva são linhas diferentes. Quando a descrição não traz o sabor, a marca que
  já o diz completa: Coca-Cola e Pepsi = cola, Sprite = limão, Fanta e Sukita sem sabor = laranja. Refrigerante
  sem sabor reconhecível vai para conferir. Diet, Zero e Light continuam sendo **tipo** e não separam o grupo.

## Como o programa decide

1. **Limpeza do texto** (`separacao.limpar`): minúsculas, sem acento, sem códigos de nota (`[*...*]`,
   `cbenef:...`), sem número de código no começo nem preço no fim. `C/` vira "com", `S/` vira "sem".
2. **Tamanho e embalagem** (`medidas.ler_medidas`), antes de tudo, para tirar os números do texto. Entende
   `1L`, `500G`, `250MLX24`, `12X26G`, `LT12`, `6P`, `06 CP`, `CX6`, `C/12`, `6 Pack`, `SIXPACK`,
   `T1X16`, `4(6x270ml)`, `01X04X36` e o código de unidade da nota (`CX021`, `DP4`, `PCT10`, `DZ` = 12).
   Dimensões (`9 mm`, `30 cm`) e folhas (`c/ 60 fls`) não são tamanho. O tamanho vira `medida` (`ml`, `g`
   ou `un`) e `quantidade` na medida (1 L = 1000 ml; 5 kg = 5000 g). O rótulo mostrado (`1 L`, `5 kg`) vem de
   `medidas.rotulo`. `4X6UN` é lido como 24 por embalagem. Na comparação de preços, a quantidade tributável do XML
   tem prioridade sobre a embalagem; a regra salva pelo usuário vence as duas.
3. **Vocabulário** (padrão + aprendido): procura as expressões mais longas primeiro.
   - *Marca*: `MARCAS`. Uma marca pode "implicar" um produto (Skol -> Cerveja) quando a descrição não diz o
     produto. Original, Stella, Eisenbahn, Amstel, Corona e Spaten viram Cerveja quando começam a descrição e há
     volume ou embalagem de bebida (`CERVEJAS_PELO_NOME`).
   - *Produto*: `PRODUTOS`, cada um com prioridade (1 = ingrediente simples, 2 = derivado, 3 = categoria
     forte, 4 = ensinado pelo usuário). Vence a maior prioridade; empate, o mais à esquerda. Os outros
     produtos achados viram características (ex.: o "chocolate" de "sorvete de chocolate").
   - *Variante do nome* (`variante_nome`): entra no nome do produto e separa grupos (Açúcar refinado x Açúcar
     cristal; Refrigerante cola x Refrigerante uva). *Tipo* (integral, desnatado) e *característica* (longa vida, com tampa) **não** separam.
   - *Ignorar*: palavras sem significado para a separação (cx, pct, fardo, de, com...).
4. **Marca não conhecida** (só quando sobram palavras desconhecidas), nesta ordem:
   - palavra que aparece no **nome do fornecedor** (ex.: fornecedor "Distribuidora Tal LTDA" e item "...TAL...");
   - palavra que se **repete** em pelo menos 3 outros itens (vira "marca provável" e o item fica para conferir);
   - quando não sobra nada desconhecido: **prefixo do código de barras** (7 primeiros dígitos do EAN-13 =
     mesmo fabricante) igual ao de outro item que já tem marca; o item fica para conferir ("sugerida pelo
     código de barras").
5. **Tamanho** (`_medir`): nota em KG ou G -> `1 kg` (preço por kg); nota em L/LT -> `1 L`; senão o que a
   descrição trouxe; senão o **tamanho presumido** (hoje só leite UHT/longa vida = 1 L, em
   `TAMANHO_PADRAO`); senão, se o produto é *avulso* (fruta, legume, ovo, esponja... lista `AVULSOS`),
   `1 un`; senão "Sem tamanho na descrição".
   Itens genéricos (não sei, várias notinhas, diversos) não são separados. `separar_pendentes` roda ao abrir o
   programa (depois de conferir o banco) e não altera correções do usuário.
6. Se algo ficou em dúvida, o item fica `conferir` com o **motivo** escrito. Sem produto reconhecido ou sem
   tamanho, nunca é `certo`.

### O que manda para conferir e o prefixo "Tamanho/embalagem:"

Motivos ligados ao tamanho ou à embalagem começam com `Tamanho/embalagem: ` (constante `PREFIXO_TAMANHO`).
A tela Preços usa esse prefixo (`tamanho_incerto`): item com esse motivo **não** entra no preço por unidade,
porque o valor poderia estar errado (ex.: preço da caixa tratado como preço da unidade). Ele continua
aparecendo pela conversão antiga até você corrigir. Os motivos de tamanho/embalagem:

- números sem unidade na descrição; mais de um tamanho; quantidades diferentes por embalagem;
- a unidade da nota diz uma quantidade (ex.: `CX012`) e a descrição outra;
- o peso parece ser o da caixa (o programa calcula o da unidade e avisa);
- a nota cobra em `UN` mas a descrição indica caixa com N unidades (preço da caixa ou da unidade?);
- a nota cobra em `CX`/`FD` sem quantidade na descrição;
- nota em kg com descrição em volume; sem tamanho na descrição.

Motivos sem o prefixo (produto, marca, palavra desconhecida) mandam o item para "Separação para conferir",
mas não impedem o preço por unidade.

## Como corrigir na tela

- **Preços > Separação para conferir**: lista os itens em dúvida, os mais comprados primeiro, com a descrição
  original, como o programa separou e o motivo. Botão **Corrigir separação**.
- No detalhe de um produto em Preços e na tela Itens também há **Corrigir separação**.
- No formulário você pode mudar produto, tipo, marca, características, tamanho (`1 L`, `500 ml`, `2,5 kg`,
  `12 un`) e embalagem. Marcado "aplicar a itens parecidos" (padrão), o programa reaplica o que aprendeu nos
  outros itens automáticos.
- Configurações > Comparação de preços > Vocabulário: ensinar uma palavra à mão (marca, tipo, característica,
  variante, produto ou ignorar), ver e remover o que foi ensinado.

## O que o programa aprende

- A correção é gravada com `origem='usuario'` e **nunca é sobrescrita** por uma nova análise automática.
  O histórico fica em `correcoes` (campo, antes, depois, quando).
- Ao corrigir marca, produto, tipo ou característica, o programa procura na descrição a palavra que
  corresponde ao valor que você escreveu (ou, se não achar, a primeira palavra que ele não reconhecia) e a grava
  em `vocabulario`. Vale para os próximos itens e, na hora, para os itens automáticos já cadastrados.
- **A marca ensinada fica ligada ao produto** em que foi ensinada. Exemplo: ensinar "original" como marca
  de um item de Cerveja não faz "original" virar marca de outros produtos; e quando uma marca já conhecida
  aparece na mesma descrição ("Coca-Cola Original"), a conhecida vence. Tipo e característica ensinados
  também valem só para o produto em que foram ensinados; o **produto** ensinado vale para todos.
- Como o aprendizado tem prioridade sobre o vocabulário padrão, uma palavra ensinada pode mudar a
  interpretação de itens parecidos. Remover a palavra (Configurações) desfaz isso e reanalisa os itens
  automáticos. O resultado não depende da ordem em que os itens foram cadastrados (a análise roda em duas
  passadas).

## Como adicionar palavras ao vocabulário padrão (para quem mantém o código)

Edite `moinho/cadastro/vocabulario.py`. Cada linha dos blocos de texto tem campos separados por `|`; termos
sinônimos separados por vírgula; **sempre minúsculas e sem acento**:

```
classe | termos | valor | escopo | extra
produto|leite condensado,leite cond|Leite condensado||2
marca|italac|Italac|Leite
tipo|integral,int|Integral|leite
caracteristica|longa vida,lv|Longa vida|leite
variante_nome|refinado,refinada|refinado|acucar
```

- `valor` é o texto que o usuário vê. `escopo` é o `nome_norm` do produto onde a linha vale (vazio = todos).
- Em `PRODUTOS` o último campo é a prioridade (1, 2 ou 3). Em `MARCAS`, o produto que a marca implica.
- Palavras sem significado vão em `IGNORAR`; produtos vendidos por unidade sem tamanho, em `AVULSOS`;
  produtos que sempre pedem variante, em `EXIGE_VARIANTE`; sabores de refrigerante em `SABORES_REFRIGERANTE` e marcas que já dizem o sabor em `SABOR_DA_MARCA` (aplicados por `separacao._sabor_do_refrigerante`); tamanhos presumidos, em `TAMANHO_PADRAO`.
- Depois de editar, rode `.venv\Scripts\python -m pytest -q`. Itens já cadastrados só são reanalisados
  quando o usuário ensina ou remove uma palavra (ou quando `reanalisar_todos(c)` é chamado, como na migração).
- Para um novo formato de embalagem (ex.: `6 Pack`), o lugar é `moinho/cadastro/medidas.py`; acrescente o caso
  em `moinho/test/test_separacao.py` com uma descrição fictícia.

## Rotas

| Rota | Para que serve |
|---|---|
| GET `/api/comparacao/item?id=` | Um item analisado. |
| POST `/api/comparacao/corrigir` | Corrige produto, tipo, marca, características, tamanho ou embalagem. |
| GET `/api/comparacao/conferir` | Itens em dúvida, com número de compras e último dia. |
| GET `/api/comparacao/vocabulario` | O que o usuário ensinou (`padrao=1` inclui o padrão). |
| POST `/api/comparacao/vocabulario` | Ensina uma palavra. |
| POST `/api/comparacao/vocabulario-excluir` | Esquece uma palavra. |
| GET `/api/comparacao/produtos` | Produtos conhecidos (para escolher ao corrigir). |
