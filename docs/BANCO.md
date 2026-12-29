# Banco de dados e arquivos de dados (versão 0.11.0)

O banco é um arquivo SQLite (`dados/gastos.sqlite3`, modo WAL) criado e atualizado por
`moinho/nucleo/banco.py` (`ESQUEMA`, `preparar()`). A versão atual do esquema é a **10**
(`VERSAO_BANCO`, guardada em `PRAGMA user_version`).

## Regras de ouro

- **Dinheiro sempre em centavos** (inteiro): `purchases.total`, `items.total`, `ajustes.valor`, `pessoal.valor`,
  `documents.total`. Na tela e na planilha vira reais. Nunca use ponto flutuante para guardar valores.
- **Quantidades e preços unitários** são texto Decimal (`items.qty`, `items.price`, `ajustes.qtd`), para não
  perder casas decimais. Fatores de conversão também são texto.
- **Datas** em texto `AAAA-MM-DD`; momentos em `AAAA-MM-DDTHH:MM:SS`.
- Toda gravação feita pelas telas roda numa transação (`banco.transacao()`): ou grava tudo ou nada.
- Tabelas e colunas antigas (como `purchases.paid`) continuam no banco, sem uso: o programa não controla
  pagamentos desde a 0.10.0.

## Tabelas

### Compras e notas

| Tabela | Colunas e significado |
|---|---|
| `suppliers` | `id`; `name` nome do fornecedor; `doc` CNPJ/CPF só com letras e números ('' se lançado sem documento); `kind` `PJ` ou `PF`. Único por (`name`,`doc`). Filiais de uma empresa têm a mesma raiz de CNPJ (8 primeiros dígitos). |
| `purchases` | Uma compra. `source` origem: `NF-e` (nota) ou `Manual` (lançamento à mão, inclusive cupom de mercado); `ref` chave de acesso (44 caracteres; vazia em lançamento à mão sem nota), única quando existe; `day` data da compra; `supplier_id`; `total` em centavos (já com os abatimentos); `paid` sem uso; `status` `active` (conta nos gastos), `excluded` (tirada dos gastos pelo usuário) ou `canceled` (nota cancelada); `notes`; `xml` cópia do XML da NF-e. |
| `items` | Uma linha de compra. `purchase_id`; `product_id`; `description` texto original da nota; `code` código do fornecedor; `barcode` EAN; `ncm`, `cfop`; `unit` unidade comercial (UN, CX, KG...); `qty` quantidade; `price` preço unitário; `total` valor da linha em centavos (já descontado); `sem_custo` 1 = bonificação/remessa (entra com valor zero e conta na quantidade). |
| `products` | O "item" cadastrado (Itens). `name` + `unit` são únicos. `area` área de gasto (Cozinha, Churrasqueira, Bebidas, Balcão, Loja, Limpeza, Gastos fixos, Manutenções ou `A classificar`); `origem` de onde veio a área (`manual`, `aprendido`, `nome`, `ncm`, `fornecedor`, `pendente`); `sub` subgrupo dentro da área; `sub_origem` (`manual`, `aprendido`, `nome` ou vazio). |
| `item_area` | Área de **uma linha** de compra quando o usuário a trocou só naquela compra (`item_id` -> `area`). Sobrepõe `products.area`. |
| `aliases` | Memória de importação: (fornecedor, código, descrição, unidade) -> `product_id`. Evita criar item duplicado. |
| `product_names` | Nomes normalizados (sem acento, minúsculas) de cada item + unidade -> `product_id`. Usada para achar o item ao lançar à mão e para contar repetições de palavras na separação. |
| `documents` | Todo documento fiscal recebido, completo ou não. `hash` SHA-256 do XML (chave primária); `ref` chave; `kind` tipo (`completa`, `resumo`, `cancelamento`, `evento`, `completa duplicada`, `sem protocolo de autorização`, `outro`, ou os textos de conferência: `nota completa de lançamento manual`, `sem cobrança (bonificação/remessa)`, `possível lançamento repetido`...); `xml`; `day`; `supplier` nome; `total`; `reviewed` 1 = o usuário já conferiu; `recebido` momento da importação; `compra_id` compra ligada. |
| `canceled` | Chaves de notas canceladas (`ref`). |
| `anexos` | Comprovantes (foto/PDF) de uma compra: `nome`, `tipo`, `tamanho`, `dados` (bytes), `criado`. Também há cópia em arquivo. |
| `ajustes` | Devolução/abatimento: `purchase_id`, `item_id` (ou nulo = na compra toda), `qtd`, `valor` em centavos, `motivo`, `dia`, `criado`. O total da compra é sempre "soma dos itens menos os ajustes". |

### Preços e conversão (anteriores à 0.11, ainda em uso)

| Tabela | Significado |
|---|---|
| `preco_tributacao` | Por linha de compra: unidade tributável do XML (`unidade`) e o fator qTrib/qCom (`fator`). |
| `preco_regras` | Correção manual de conversão: vale para (fornecedor, código, descrição, unidade). Colunas `nome`, `base` (`UN` ou `KG`), `fator`, `tamanho`. |

### Separação (nova na v10)

| Tabela | Significado |
|---|---|
| `bases` | Os "produtos" de comparação (Leite, Açúcar refinado, Leite condensado). `nome`, `nome_norm` (único), `criado`. |
| `marcas` | Marcas conhecidas. `nome`, `nome_norm` (único), `origem`: `automatico`, `usuario`, `ean` (sugerida pelo código de barras) ou `fornecedor` (achada no nome do fornecedor). |
| `analise_item` | Resultado da separação, **uma linha por `products.id`**: `base_id` (produto), `tipo`, `marca_id`, `caracteristicas` (texto separado por ` · `), `medida` (`ml`, `g`, `un` ou vazio), `quantidade` (Decimal em texto, na medida: 1 L = 1000 ml), `tamanho` (rótulo, ex. `1 L`), `embalagem` (unidades por embalagem comprada), `presumido` (1 = tamanho veio do padrão do produto), `situacao` (`certo` ou `conferir`), `motivo` (por que conferir), `origem` (`automatico` ou `usuario`; **usuário nunca é sobrescrito**), `versao`, `atualizado`. |
| `vocabulario` | O que o usuário ensinou. Chave (`termo`, `produto`). `classe`: `produto`, `variante_nome`, `tipo`, `marca`, `caracteristica` ou `ignorar`; `valor` o texto mostrado; `produto` nome normalizado do produto em que vale ('' = todos); `origem`; `criado`. Tem prioridade sobre o vocabulário padrão (`moinho/cadastro/vocabulario.py`). |
| `correcoes` | Histórico das correções (`product_id`, `campo`, `antes`, `depois`, `quando`). |

O grupo de comparação da tela Preços é `(base_id, medida, quantidade)`: mesmo produto e mesmo tamanho, todas as
marcas juntas.

### Fila da SEFAZ (nova na v10)

`fila_sefaz`: `chave` (chave de acesso, primária); `adicionada`; `situacao` (`na_fila`, `consultando`, `lancada`,
`resumo`, `erro`, `ja_existia`); `tentativas` (só conta quando a SEFAZ devolve apenas o resumo); `proxima_tentativa`
(momento UTC a partir do qual pode consultar de novo); `mensagem` (texto para o usuário); `compra_id`; `atualizada`.

### Vendas (planilhas de caixa)

Gravadas só pela importação (`moinho/vendas/importar.py`); cada mês importado substitui o que havia entre
`inicio` e `fim` daquele mês. Não entram na conferência das migrações.

| Tabela | Significado |
|---|---|
| `vendas` | Uma linha por `dia` e `turno` (`cafe`, `almoco`, `tarde`, `janta`): `dinheiro`, `debito`, `credito`, `pix` em centavos. |
| `vendas_pessoas` | Uma linha por `dia`: `buffet`, `rodizio`, `marmita_almoco`, `chuleta`, `janta`, `marmita_janta`. |
| `vendas_importacao` | Um registro por mês da empresa (`periodo` AAAA-MM): planilha e aba de origem, dias, total, pessoas, `avisos` (JSON) e quando foi importado. |
| `vendas_eventos` | Lançamentos a mais da aba de eventos: `periodo`, `dia` (ou vazio), `descricao`, `valor` em centavos, `tipo` (`evento` soma nas vendas; `haver` = a receber, não soma), `arquivo`, `aba`. |
| `vendas_arquivos` | Tamanho e data de cada planilha na última importação; a tela compara para saber se precisa importar de novo. |

### Boletos

| Tabela | Significado |
|---|---|
| `boletos` | Um por parcela. `origem`: `nota` (parcela da NF-e, com `purchase_id` e `parcela`), `manual` (de uma despesa lançada no boleto, com `purchase_id`, ou de nota que veio sem parcela) ou `planilha` (linha da planilha do financeiro sem nota no programa; refeita a cada leitura). `valor` e `valor_pago` em centavos; `vencimento`; `situacao` (`pendente`, `pago`, `cancelado`); `pago_em`; `mes` (AAAA-MM do mês da empresa em que o pagamento conta); `pago_por` (`app` ou `planilha`: só o segundo é desfeito ao reler); `aba` de origem. |
| `boletos_notas` | Como cada compra é paga (despesa à mão sem registro aqui = à vista): `boleto`, `avista`, `sem_custo`, `sem_boleto` (gera aviso) ou `dispensada`. |
| `boletos_envio` | O que falta levar para a planilha: `acao` `lancar`, `gravar` ou `excluir`; `ok` = já está lá. `antes` (JSON) guarda como a linha está na planilha quando o boleto foi corrigido. |

Não somam nos gastos. Compra excluída ou cancelada tira o boleto pendente da lista.

### Pessoal e preferências

| Tabela | Significado |
|---|---|
| `pessoal` | Lançamentos de folha e extras: `tipo` (`funcionarios` ou `extras`), `dia`, `nome`, `funcao` (obrigatória para funcionários, vazia para extras), `valor` em centavos. Entram nos gastos do período, mas não geram produto, fornecedor nem nota. |
| `cadastro_pessoal` | Cadastro fixo usado para registrar o mês: `tipo`, `nome`, `funcao`, `valor`. |
| `regras_area` | Regras ensinadas de área: `termo` (palavra) -> `area`. |
| `regras_sub` | Regras ensinadas de subgrupo: `termo` -> (`area`, `sub`). |
| `preferencias` | Pares `chave`/`valor` (texto). Ver abaixo. |

## Preferências (`preferencias`)

Leitura/gravação: `banco.ler_preferencia(c, chave, padrao)` e `banco.gravar_preferencia(c, chave, valor)`.
A tela Configurações valida cada valor antes de gravar (`moinho/telas/configuracoes.py`).

| Chave | Valores | Padrão | Para que serve |
|---|---|---|---|
| `inicio_mes` | 1 a 28 | 1 | Dia em que o mês da empresa começa. |
| `media_meses` | `1`, `2`, `3`, `4`, `6`, `12`, `tudo`, `tela` | `3` | Janela da média de preços (Preços, Preços que subiram, setas de Itens). `tela` = o período escolhido no alto da tela. |
| `sefaz_combinado_rms` | `0` ou `1` | `0` | 1 = o usuário confirma que as consultas à SEFAZ foram combinadas com o RMS. Sem isso a fila não consulta. |
| `fila_resumo_tentativas` | 1 a 5 | `3` | Quantas vezes a fila tenta de novo quando a SEFAZ só entrega o resumo. |
| `fila_resumo_intervalo_horas` | 6 a 72 | `24` | Espera entre essas tentativas. |
| `backup_pasta_extra` | caminho completo ou vazio | vazio | Pasta onde cada backup também é copiado. |
| `vendas_pasta` | caminho de uma pasta que existe, ou vazio | vazio | Pasta das planilhas de caixa (tela Vendas). |
| `boletos_planilha` | caminho de um .xlsx/.xlsm que existe, ou vazio | vazio | Planilha do financeiro (tela Boletos). |
| `boletos_gravar` | `0` ou `1` | `1` | 1 = grava na planilha os boletos novos e os pagamentos feitos no programa. |
| `boletos_motivo` | texto | — | Por que a última gravação não aconteceu (vazio = deu certo). |
| `boletos_leitura` | JSON | — | Gravada pela leitura da planilha: abas, avisos e assinatura do arquivo. |
| `boletos_antiga` | JSON | — | Pagos trazidos de uma planilha antiga: arquivo, mês inicial, totais e assinatura. As linhas ficam em `boletos` com `pago_por='antiga'`. |
| `taxa_debito`, `taxa_credito` | 0 a 20 (com ponto) ou vazio | vazio | Taxa da maquininha em %, descontada na aba Lucro. Vazio = nada é descontado. |
| `lucro_conferido` | JSON | — | O que o dono marcou como conferido na aba Lucro: {"AAAA-MM": [itens]}; em `*` o que vale para todos os meses. |
| `vendas_ignorados` | JSON | — | Gravada pela importação: planilhas/abas não usadas e o motivo. |

## Migrações (v1 a v10)

`preparar()` faz um backup `antes-vNN`, roda as migrações pendentes numa transação, confere as contagens
(`purchases`, `items`, `documents`, `pessoal`, `anexos`, `regras_area`, `regras_sub`) e a soma em centavos de
`purchases.total` e `items.total`. Se algo divergir, restaura o backup e levanta `MigracaoErro`.

| Versão | O que fez |
|---|---|
| v1 | Esquema inicial (o código não guarda o detalhe das versões 1, 4 e 6: não têm migração própria). |
| v2 | Centros de custo e categorias da 0.3 viram a **área**; itens manuais mantêm a escolha. |
| v3 | Cada XML já guardado ganha também um arquivo em `dados/notas`. |
| v4 | Sem migração própria no código; a estrutura vem do esquema. |
| v5 | Recupera a proporção qTrib/qCom dos XMLs antigos (`preco_tributacao`). |
| v6 | Sem migração própria no código; a estrutura vem do esquema. |
| v7 | Cria o cadastro fixo de funcionários e extras a partir do que já foi lançado. |
| v8 | Nova área Bebidas: reclassifica o que o programa tinha classificado sozinho. |
| v9 | Subgrupos (`products.sub`, `products.sub_origem`) e sugestão para os itens existentes. |
| v10 | Separação: tabelas `bases`, `marcas`, `analise_item`, `vocabulario`, `correcoes`, `fila_sefaz`; `reanalisar_todos()` separa todos os itens. |

As colunas novas de bancos antigos (`products.area`/`origem`, `items.sem_custo`, `documents.reviewed`/`recebido`/
`compra_id`) são acrescentadas por `_estrutura()` a cada abertura, sem mexer nos dados.

Para criar a v11: aumente `VERSAO_BANCO`, coloque o novo `CREATE TABLE IF NOT EXISTS` no `ESQUEMA`, escreva
`_migrar_v11(c)`, chame-a em `_migrar`, e acrescente o teste em `moinho/test/test_migracoes.py`. Nenhuma
migração pode apagar dados do usuário.

## Arquivos em `dados/`

A pasta fica ao lado do programa (ou onde a variável `MOINHO_DADOS` indicar) e **nunca vai para o git nem para o
zip**. Cada item abaixo existe no computador do usuário; o programa cria o que faltar.

| Caminho | O que é |
|---|---|
| `gastos.sqlite3` (+ `-wal`, `-shm`) | O banco. Não copie com o programa aberto: use os backups. |
| `config.json` | Empresa, CNPJ, UF, certificado, porta (padrão 8765). Único lugar com CNPJ e impressão digital do certificado. Campo antigo `backups_guardados` sem efeito na retenção. |
| `backups/` | Cópias do banco: `auto-AAAAMMDD-HHMMSS` (após mudanças; passam pela rotação), `gastos-AAAA-MM-DD` (da 0.10; nunca apagadas), `manual-...` (botão; nunca apagadas), `antes-vNN-...` (antes de migrar; nunca apagadas). |
| `notas/AAAA-MM/` | Cópia em XML de cada documento recebido (`AAAA-MM-DD_chave_tipo.xml`). Segunda cópia, fácil de abrir sem o programa. |
| `comprovantes/AAAA-MM/` | Cópia dos comprovantes anexados (`compra-ID_nome.ext`). |
| `respostas-sefaz/` | Resposta bruta de cada consulta à SEFAZ por chave (`chave-CHAVE-AAAAMMDD-HHMMSS-mmm.xml`) e do coletor em lote. |
| `sefaz/` e `sefaz/importados/` | XMLs baixados pelo coletor em lote (`NSU.xml`) e, depois de importados, movidos para `importados`. |
| `sefaz-key-state.json` | Estado das consultas por chave: lista `attempts` (chave e momento UTC) e `blockUntil`. Base do limite de 10 consultas a cada 65 minutos, compartilhada com a fila e `Consultar-Chave.ps1`. **Não apague para burlar o bloqueio.** |
| `sefaz-state.json` | Estado do coletor em lote: `nsu`, `notBefore`, `review`. |
| `sefaz.lock` | Trava para dois scripts não consultarem ao mesmo tempo. |
| `programa.log` | Mensagens e erros do programa (quando roda sem janela preta). |
