# Histórico de versões

## 0.11.0 (em relação à 0.10.0)

O programa continua só consultando notas (a SEFAZ nunca recebe emissão, cancelamento ou manifestação) e
continua guardando tudo no computador, na pasta `dados`. As telas antigas funcionam como antes; o que muda
está abaixo.

### Para quem usa o programa

- **Atualização sem perder o histórico.** Ao abrir a 0.11.0 sobre dados da 0.10.0, o programa faz antes uma
  cópia do banco (`dados\backups\antes-v10-AAAAMMDD-HHMMSS.sqlite3`), atualiza, e conferem-se as contagens de
  compras, itens, notas, anexos, folha e regras e a soma em centavos das compras e dos itens. Se qualquer número
  divergir, o banco volta sozinho ao que era e o programa mostra o erro (o detalhe fica em `dados\programa.log`).
  Essa cópia nunca é apagada.
- **Backup automático depois de cada mudança.** Alguns segundos depois da última gravação (várias seguidas geram
  um só backup; no máximo 60 s de espera) o programa copia o banco para `dados\backups`. Retenção: as 20 mais
  recentes, 1 por dia nos últimos 30 dias e 1 por mês para sempre. Cópias manuais (botão "Fazer backup agora") e
  `antes-vNN` nunca são apagadas. Há também uma cópia diária garantida (conferida a cada hora) e, ao fechar o programa, a cópia que ainda estava esperando. Em
  Configurações é possível indicar uma **pasta extra** (outro disco, pendrive) que recebe cada cópia.
  Se a pasta de dados estiver dentro do **OneDrive**, o programa avisa (a sincronização pode corromper o banco).
- **Separação automática de cada item** em produto, tipo, marca, características, tamanho e embalagem
  (ex.: `LEITE ITALAC 1L INTEGRAL C/TAMPA` vira Leite, Integral, Italac, "Com tampa", 1 L). O programa
  **aprende com as correções**: quando você corrige um item, ele memoriza a palavra e aplica nos itens parecidos
  (de qualquer fornecedor). A marca ensinada fica ligada ao produto em que foi ensinada. O resultado não depende
  da ordem em que os itens foram cadastrados. **Refrigerante é comparado por sabor** (cola, limão, laranja, uva,
  guaraná, citrus, tutti-frutti): "Refrigerante uva 350 ml" junta Fanta Uva e Sukita Uva; marca que já diz o sabor
  completa quando a descrição não traz; sem sabor reconhecível vai para conferir; Diet/Zero/Light continuam tipo. Detalhes em `docs/SEPARACAO.md`.
- **Preços por produto + tamanho.** Todas as marcas do mesmo produto e tamanho ficam juntas (Leite 1 L e Leite
  500 ml são linhas diferentes). O detalhe tem os painéis **Por marca** e **Por tipo**. O preço é por
  unidade/pacote ou por kg, **nunca por litro**. Item com tamanho ou embalagem incerto **não** vira preço por
  unidade: vai para conferir.
- **Menor valor registrado** em Preços: o menor preço de todo o histórico, com data, marca e fornecedor.
- **Período da média configurável** (padrão: 3 meses; 1, 2, 3, 4, 6, 12 meses, todo o histórico ou o período da
  tela). Vale para a coluna Média de Preços, para "Preços que subiram" no Início e para as setas de variação em
  Itens.
- **Configurações na engrenagem (⚙)**, no rodapé da barra lateral: empresa (somente leitura), mês da empresa,
  período da média, backup e pasta extra, vocabulário e regras aprendidas, consultas à SEFAZ, pastas e versão.
- **Fechamentos de caixa do Gourmet.** O programa lê o "Demonstrativo de Fechamento de Caixa" exportado em XLS (na pasta
  dos caixas) ou capturado na impressão pelo novo **ajudante de impressão** (`Instalar.bat`: guarda a cópia e manda o papel para a
  impressora de sempre). **Vários computadores no caixa, um pacote só:** o PC 1 tem O Moinho, os outros (até o PC 9) enviam os deles pela rede
  (IP + código de ligação; se o PC 1 estiver desligado, vai depois), e cada um imprime na sua impressora. Mostra por caixa: turno, formas
  de pagamento, pessoas, diferença, descontos e produtos vendidos. Cada caixa entra uma vez só. **Serve só
  para conferir:** as vendas, as pessoas e o lucro continuam vindo da planilha de caixa.
- **Um só seletor de mês no Financeiro**, no alto da tela, igual nas cinco abas: mês, ano (até o ano que vem) e setas
  para andar. O mês escolhido continua ao trocar de aba. Vendas tem também "Ano todo".
- **Nota fiscal ou cupom numa caixa só** (em Lançar despesa): junta cupom, chave, XML e fila. O programa reconhece
  o que foi colado, mostra quantas das 10 consultas já foram usadas e avisa quantas notas vão esperar na fila.
- **Fila de consultas à SEFAZ** (em Lançar despesa): cole várias chaves; o programa consulta uma por vez, sozinho,
  respeitando o limite fixo de 10 consultas a cada 65 minutos junto com o coletor em lote (os dois leem os mesmos
  arquivos de estado). Erro 656 pausa tudo por 65 minutos. Nota que veio só em resumo é re-tentada (padrão: 3
  vezes, a cada 24 horas). A fila só consulta se você marcou em Configurações que **combinou com o RMS**.
  Chave que já está lançada não gasta consulta. A fila retoma sozinha ao abrir o programa.
- **Fornecedores com filiais pela raiz do CNPJ** (8 primeiros dígitos): ao lançar à mão, sem CNPJ, um fornecedor
  cujas filiais já estão cadastradas (todas da mesma empresa), o programa reaproveita o cadastro em vez de criar
  outro. (A função que agrupa filiais para busca, `agrupar_por_raiz`, existe no código, mas nenhuma tela a usa ainda.)
- **Correção do bug do desconto:** corrigir uma compra manual ou trocar os itens pela NF-e não apaga mais um
  abatimento (devolução/desconto) já registrado; o total sempre desconta os abatimentos que continuam valendo.
- A planilha de Compras é protegida contra fórmulas do Excel (texto que começa com `=`, `+`, `-`, `@`).
- Chaves de acesso de **resumos e eventos** passam a ser validadas (tamanho, modelo e dígito verificador).
- O **CNPJ e o certificado** ficam somente em `dados\config.json` (nunca no código).
- Os scripts do coletor passaram para a pasta `scripts\`.

- **Tela Vendas (planilhas de caixa).** Em Configurações escolhe-se a pasta das planilhas de caixa; o programa
  lê todas (.xlsx, também nas subpastas) sem alterá-las e grava vendas por dia, turno e forma de pagamento e
  pessoas por tipo (buffet, rodízio, chuleta, janta, marmita do almoço e da janta). Datas digitadas com o mês
  trocado valem pelo número do dia (com aviso); colunas de pessoas são lidas pelo nome; "168+9" soma; texto no
  lugar de número vira aviso. Importar de novo substitui o mês, sem duplicar. A tela mostra vendas por turno,
  pessoas por tipo, venda por pessoa e compras/pessoal ÷ vendas. A aba a mais no fim da planilha vira **eventos**
  do mês (somam nas vendas); linhas com HAVER aparecem como valor a receber, sem somar.
- **Vendas em calendário.** Cada dia do mês pintado de forte, normal ou fraco em relação ao comum daquele dia da semana,
  com o detalhe do dia clicado (horários, pagamento e pessoas), média de semana, sábado e domingo, quanta gente esperar e
  as próximas datas fortes. "Ano todo" mostra um quadro de meses. Planilhas lidas e fechamentos do Gourmet foram para
  Configurações. As porcentagens de compras e pessoal e os cancelamentos saíram da tela.
  Mês ainda sem vendas lidas mostra a mesma tela com o esperado de cada dia, tracejado e fora dos totais.
- **Boletos em painel.** O quadro colorido mostra o que resolver primeiro (vencido, vence logo ou tudo em dia); um calendário
  mostra quanto vence em cada dia e os dias pesados. O pagamento se anota no quadro da direita, para um ou **vários boletos
  de uma vez**, com "Desfazer" logo em seguida. Avisa pagamento parecido ao mesmo fornecedor e mostra o histórico dele.
  Os detalhes da planilha e as planilhas antigas passaram para Configurações.
- **Lucro em painel e em tempo real.** Resultado em verde (sobrou) ou vermelho (faltou), com um selo que diz se dá para
  confiar; a conta em barras, o gasto por área e os pagamentos por dia, com o detalhe do que foi clicado. A lista **O que
  falta para fechar a conta** substitui o quadro amarelo e aceita "Já conferi" e "Não teve". A conta se refaz a cada 5
  segundos. O desempenho compara as vendas com o comum dos mesmos dias da semana e o lucro com a média dos meses
  completos. As taxas da maquininha foram para Configurações.
- **Lançar despesa em etapas.** Primeiro ler: notas e cupons um atrás do outro, sem parar. Logo abaixo, **Para conferir**
  junta numa lista só o que depende da pessoa (cupom para salvar, nota sem boleto, item sem área, chave recusada pela
  SEFAZ), com o botão para resolver ali mesmo. As notas esperando a SEFAZ ficam à parte e as já lançadas, recolhidas.
  O formulário só aparece em **Lançar sem nota**, ao conferir um cupom ou ao corrigir.
- **Leitor de código de barras em Lançar despesa.** O Enter já lança o que está na caixa e deixa ela pronta para a
  próxima nota, sem clique; ao salvar um cupom, o cursor volta para a caixa. O link do cupom é reconhecido mesmo quando
  o leitor, configurado para outro teclado, troca ou perde os sinais do endereço.
- **Financeiro.** Um botão só no menu, com as abas Lucro, Boletos, Vendas, Funcionários e Extras. A aba nova
  **Lucro** faz a conta do mês pelo caixa: dinheiro, Pix, débito e eventos do mês e o crédito do mês anterior, menos
  os boletos **pagos** no mês (mesmo de compras de outro mês), as despesas à vista, a folha, os extras e as taxas do
  cartão (opcionais). Em Boletos, **Planilha antiga** traz os pagos de outra planilha do financeiro (ex.: a de 2026)
  a partir do mês escolhido, só lendo. O que foi pago em dezembro conta em dezembro,
  mesmo quando o boleto está na aba JANEIRO da planilha nova. Boleto em aberto aparece à parte, e um quadro avisa o que falta para o número ser confiável.
- **Boletos.** Cada parcela da NF-e vira um boleto a pagar (também nas notas já importadas). O pago entra no
  mês da empresa pela **data do pagamento**; logo depois da virada dá para contar no mês anterior. Contas sem nota
  (luz, internet, contador) entram em **Lançar despesa**, que agora pergunta se é à vista ou boleto (com parcelas):
  um lançamento só vale para os gastos, para os boletos e para a planilha. Nota que chega **sem boleto**
  gera aviso, menos se foi paga à vista ou é bonificação. O Início avisa os vencidos, os da semana e as notas sem
  boleto. Em Configurações pode-se indicar a **planilha do financeiro** (.xlsx/.xlsm): o programa casa
  cada linha com a nota pelo número, valor e vencimento, reler não duplica e, no modelo com a tabela de
  pagos ao lado, **grava nela** os boletos novos e os pagamentos feitos no programa (com cópia de segurança antes,
  e só com a planilha fechada). Boleto não soma nos gastos (a compra
  já está lá).
- **Leitura das notas.** A caixa "Nota fiscal ou cupom" fica no alto de Lançar despesa, já com o cursor. Passar o
  leitor com o cursor em outro campo não estraga o formulário: a leitura vai para a fila. Enter no formulário não
  salva; só o botão. O cupom lido não apaga o que está sendo digitado: espera, com um botão para abrir o próximo. O
  que foi começado e os cupons em espera continuam lá ao trocar de tela ou fechar o programa. A fila mostra
  fornecedor, data e valor e tem "Limpar lançadas".
- **Busca.** Compras, Itens e Notas ignoram acento e maiúsculas; Compras também acha pelo valor e oferece procurar em
  todo o histórico. Os atalhos de conta fixa preenchem o último fornecedor.
- **Boletos: conferência.** Só "pago", "pag" ou "pg" quitam; "pagar dia..." e "pagamento agendado" ficam em aberto e
  "pago parcial" avisa. Boletos iguais (um pago, outro não) não somem. Linha parecida com outra não é gravada na
  planilha sem você confirmar. Nota cancelada tira o boleto em aberto da planilha; se já foi pago, o programa avisa.
  Pagamento a menos pergunta se foi desconto ou se fica saldo. Conta vencida há mais de 7 dias pergunta a data do
  pagamento. Há busca por empresa ou valor e o quadro do que vence hoje e amanhã.
- **Virada do ano.** A planilha do ano seguinte não apaga os pagos do ano anterior, e dá para trazer várias planilhas
  antigas. O Lucro avisa conta que pode estar em dobro, vendas incompletas e notas ainda na fila da SEFAZ.
- **Preços por unidade.** Caixas, dúzias e displays usam a quantidade do XML ou a embalagem: a cerveja não aparece
  mais com o preço da caixa. "Preços que subiram" compara por produto e tamanho e mostra primeiro o que mais pesou
  em reais. Novo quadro "Carnes compradas no período". O item lançado à mão é separado como o da nota.
- **Segurança dos dados.** Dá para **restaurar um backup em Configurações**. Falha de backup e pouco espaço no disco
  aparecem na tela. Se o arquivo de dados sumir ou estragar, o programa oferece o último backup em vez de começar
  vazio. Resposta estragada da SEFAZ não prende mais a nota em "consultando", e relógio que voltou não trava a fila.
  Abrir duas vezes só traz a janela para a frente. Fechar espera a planilha de boletos terminar de gravar. Com o
  banco acima de 100 MB, os backups automáticos ficam mais espaçados.

### Para quem mantém o código

- Código separado em pastas: `moinho/nucleo` (banco, backup, config, valores), `moinho/fiscal` (NF-e, importação,
  SEFAZ, cupom, fila), `moinho/cadastro` (itens, fornecedores, separação), `moinho/telas` (uma rota por tela) e
  `web/` com um arquivo JS por tela (`web/js/telas`) e `web/css`. Ver `ARQUITETURA.md`.
- Banco passou para a versão **10**: tabelas `bases`, `marcas`, `analise_item`, `vocabulario`, `correcoes` e
  `fila_sefaz`. Ver `docs/BANCO.md`.
- Novas preferências: `media_meses`, `sefaz_combinado_rms`, `fila_resumo_tentativas`,
  `fila_resumo_intervalo_horas`, `backup_pasta_extra`, `boletos_planilha`, `boletos_gravar`.
- Rotas novas seguem `/api/<tela>/<acao>` e se registram com `@get`/`@post` (`moinho/rotas.py`).
- Proteções do servidor: corpo de pedido limitado a 30 MB (erro 413), tamanho e JSON inválidos recusados com
  mensagem, caminhos de arquivos estáticos presos à pasta `web`, valores monetários absurdos recusados
  (limite de 10^12), porta sem `SO_REUSEADDR` (duas cópias do programa não dividem a porta).
- Empacotador (`ferramentas/empacotar.py`) gera o zip **sem nenhum dado** (nada de `dados/`, banco, certificado,
  `config.json`, logs).
- Testes com **pytest** (um arquivo por módulo, em `moinho/test`), **pylint** (nota mínima 9) e **pre-commit**
  (bloqueia dados da empresa, CNPJ real e impressão digital de certificado). O antigo `test_gastos.py` saiu.
  Ver `DESENVOLVIMENTO.md`.

### Mudanças que quem atualiza deve saber

- Os testes agora rodam com `.venv\Scripts\python -m pytest`, não mais com `python test_gastos.py`.
- Os comandos do coletor mudaram de caminho: `.\scripts\Coletar-SEFAZ.ps1` e `.\scripts\Consultar-Chave.ps1`.
- O campo `backups_guardados` do `config.json` ainda é aceito, mas não controla mais a retenção dos backups
  (a retenção é a descrita acima).
- Para itens sem separação confiável, a Preços continua usando a conversão antiga (regras salvas e leitura de
  embalagem) até você corrigir a separação.

## 0.10.0

Ponto de partida desta documentação: sem controle de pagamentos (só o que foi gasto), preço por unidade/pacote
ou kg, área Bebidas, subgrupos, cupom de mercado (NFC-e), regras de área ensinadas pelo usuário. Ver o
`LEIA-ME.txt` para o resumo e `git log` para o detalhe.
