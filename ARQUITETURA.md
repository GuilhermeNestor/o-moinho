# Arquitetura do O Moinho (0.11.0)

Programa local para um usuário: Python (só biblioteca padrão, mais o `pywebview` para a janela), SQLite e uma
tela em HTML/JS servida por um servidor HTTP que só atende o próprio computador.

## Camadas

```
 Janela (pywebview) ou navegador (--navegador)
        |
        v   HTTP em 127.0.0.1:8765, cabeçalho Host conferido, token da sessão
 web/            index.html + css/estilo.css + js/comum.js + js/telas/*.js + js/separacao.js + js/principal.js
        |
        v   fetch('/api/...')
 moinho/servidor.py   Handler HTTP: Host, token, limite de corpo, estáticos, erros -> JSON, backup após gravação
        |
        v   tabelas GET / POST / ESPECIAIS / ARQUIVOS
 moinho/rotas.py      registro das rotas (@get, @post, @especial, @arquivo)
        |
        v
 moinho/telas/*       uma tela = um módulo: lê parâmetros, valida, monta a resposta
        |
        +--> moinho/cadastro/*   itens, fornecedores, área/subgrupo, SEPARAÇÃO (vocabulário, medidas)
        +--> moinho/fiscal/*     NF-e, importação, cupom (NFC-e), consulta SEFAZ, fila
        |
        v
 moinho/nucleo/*      banco (esquema, migrações, transação), backup, config, valores, chave, arquivos
        |
        v
 dados/               banco SQLite, backups, notas, comprovantes, config.json (fora do repositório)
```

Regra de dependência: cada camada só importa as de baixo. `nucleo` não conhece telas. (Há três exceções
conhecidas e pequenas: `banco.py` importa `classificador` e, dentro das migrações, `importar`/`separacao`;
`nucleo/arquivos.py` importa `classificador` para normalizar nomes.)

Arquivos de entrada na raiz: `Iniciar.bat` (escolhe o Python) -> `iniciar.py` (acha Python 3.11+ com pywebview,
instala se faltar, cria atalhos) -> `app.py` (prepara o banco, liga o servidor e as threads, abre a janela).

Diagrama (Mermaid):

```mermaid
flowchart TD
  W[web: HTML/JS] -->|fetch /api| S[servidor.py]
  S --> R[rotas.py]
  R --> T[telas/*]
  T --> C[cadastro/*]
  T --> F[fiscal/*]
  C --> N[nucleo/*]
  F --> N
  T --> N
  N --> D[(dados/ gastos.sqlite3)]
  F -. fila e coletor .-> E[SEFAZ: só consulta]
```

## Tela -> arquivo JS -> módulo Python -> rotas

| Tela (menu) | JS (`web/js/telas`) | Python (`moinho/telas`) | Rotas principais |
|---|---|---|---|
| Início | `inicio.js` | `inicio.py` (+ `base.py`) | GET `/api/inicio` |
| Lançar despesa | `lancar.js` (+ `leitura.js`: leitor, rascunho e cupons em espera) | `lancar.py` | GET `/api/nomes`, `/api/sugerir`; POST `/api/despesa`, `/api/importar`, `/api/cupom-ler`; especiais `/api/chave`, `/api/importar-pasta` |
| Nota fiscal ou cupom e fila (dentro de Lançar) | `fila.js` | `fila.py` (+ `fiscal/fila.py`, `fiscal/identificar.py`) | GET `/api/fila`; POST `/api/identificar`, `/api/fila/adicionar`, `/api/fila/remover`, `/api/fila/limpar`, `/api/fila/tentar-agora` |
| Compras | `compras.js` | `compras.py` | GET `/api/compras`, `/api/compra`, `/api/fornecedor-da-conta`; POST `/api/item`, `/api/item-area`, `/api/abater`, `/api/abater-desfazer`, `/api/excluir`, `/api/restaurar`, `/api/anexar`, `/api/anexo-remover`; arquivos `/api/anexo`, `/api/planilha` |
| Notas | `notas.js` | `notas.py` | GET `/api/notas`, `/api/nota`, `/api/comprovantes`; POST `/api/nota-vista`, `/api/nota-nova`, `/api/nota-substituir`; arquivo `/api/nota-xml` |
| Gastos por área | `consumo.js` | `consumo.py` | GET `/api/consumo` |
| Preços | `precos.js` (+ `separacao.js`) | `precos.py`, `comparacao.py` | GET `/api/precos`, `/api/comparacao/conferir`, `/api/comparacao/item`, `/api/comparacao/produtos`; POST `/api/preco-regra`, `/api/comparacao/corrigir` |
| Itens | `itens.js` (+ `separacao.js`) | `itens.py` | GET `/api/itens`, `/api/historico`; POST `/api/item`, `/api/juntar`, `/api/regra-area`, `/api/regra-sub` |
| Financeiro › Funcionários e Extras | `pessoal.js` | `pessoal.py` | GET `/api/pessoal`; POST `/api/pessoal`, `/api/pessoal-registrar`, `/api/pessoal-excluir`, `/api/cadastro`, `/api/cadastro-excluir`, `/api/folha-copiar` |
| Financeiro › Lucro | `lucro.js` | `lucro.py` | GET `/api/lucro`, `/api/lucro/taxas`; POST `/api/lucro/taxas`, `/api/lucro/conferir` |
| Financeiro › Vendas | `vendas.js`, `leituras.js` (em Configurações) | `vendas.py` (+ `moinho/vendas/comum_do_dia.py`, `datas.py`, `xlsx.py`, `caixa.py`, `importar.py`; fechamentos do Gourmet: `xls.py`, `impressora.py`, `fechamento.py`, `fechamentos.py` e o `ajudante-impressao/`, em C#, que roda nos dois computadores do caixa e fala entre eles pela porta 9178) | GET `/api/vendas`; POST `/api/vendas/importar`, `/api/vendas/turno` |
| Financeiro › Boletos | `boletos.js`, `boletos-planilha.js` (quadros da planilha, em Configurações) | `boletos.py` (+ `moinho/boletos/notas.py`, `planilha.py`, `importar.py`, `escrever.py`, `enviar.py`, `antiga.py`) | GET `/api/boletos`, `/api/boletos/fornecedor`; POST `/api/boletos/salvar`, `/pagar`, `/desfazer`, `/pagar-varios`, `/desfazer-varios`, `/excluir`, `/repetir`, `/dispensar`, `/importar`, `/levar`, `/trazer` |
| Configurações (engrenagem) | `configuracoes.js` | `configuracoes.py`, `copias.py` (restaurar e avisos de backup) | GET `/api/configuracoes`, `/api/backups`, `/api/backup/situacao`; POST `/api/configuracoes/salvar`, `/api/inicio-mes`; especiais `/api/backup`, `/api/backup/restaurar`, `/api/backup/liberar-planilha`, `/api/abrir-pasta`; usa também GET `/api/regras`, `/api/regras-sub`, POST `/api/regra-area-excluir`, `/api/regra-sub-excluir` (de `itens.py`) e as rotas de vocabulário `/api/comparacao/vocabulario*` |
| (arranque) | `principal.js`, `comum.js` | `configuracoes.py` | GET `/api/config` (áreas, versão, mês da empresa, último backup) |

Financeiro é um botão só no menu; as abas dele estão na lista `FINANCEIRO` de `comum.js`.
O mês do alto da tela é um só para todas as abas (`S.mesFin`, `mesFin()` e `periodoFin()` em `comum.js`).

`index.html` carrega os scripts nesta ordem: `comum.js` (token, `api()`, formatação, período, navegação,
`registrar()`), `separacao.js`, as telas e por último `principal.js`. Cada tela se registra com
`registrar(id, titulo, funcao, mostrarPeriodo)`. Os arquivos de `web/` são entregues em `/static/` sem token
(não têm dados); só `index.html` recebe o token da sessão (`__TOKEN__`).

Os módulos de `moinho/telas` são importados em `moinho/telas/__init__.py`; é a importação que registra as rotas.

## Fluxo de uma nota

```
 chave de acesso ─┬─> (Lançar > Buscar por chave) ─> notas já guardadas? ─ sim ─> mostra
 XML (arquivo)    │                                     não + "combinado com o RMS" ─> consulta SEFAZ
 coletor (pasta)  │                                         (limite esgotado? ─> entra na fila)
 cupom (QR code)  │
        │         v
        └──> fiscal/importar.py  importar_xml / importar_resposta
                │  valida a chave (resumos e eventos também), confere dest = CNPJ da empresa
                │  grava documents (hash do XML) + cópia em dados/notas
                │  decide o tipo: completa, resumo, cancelamento, evento, bonificação, duplicata manual...
                v
          compra (purchases) + fornecedor (cadastro/fornecedores.fornecedor: CNPJ, filiais)
                v
          cada item: cadastro/produtos.produto  (acha ou cria o item, sugere área e subgrupo)
                v
          cadastro/separacao.gravar  (produto, tipo, marca, características, tamanho, embalagem -> analise_item)
                v
          telas/precos.py  analise_item + items -> grupos (produto + tamanho) -> médias, menor valor, por marca/tipo
```

Cupom de mercado (NFC-e): `fiscal/cupom.py` só lê a página pública do link do QR code (host único
`www.fazenda.pr.gov.br`) e devolve os dados para o usuário conferir; quem grava é `/api/despesa` (origem
Manual). Lançamento manual passa pelo mesmo `produtos.produto`, então a separação vale para os três caminhos.

## Threads em segundo plano

| Thread | Onde nasce | O que faz |
|---|---|---|
| Servidor | `app.main` | `serve_forever`; `ThreadingHTTPServer` atende cada pedido numa thread. |
| Backup periódico | `app.main` -> `backup.backup_periodico` | A cada hora garante que existe um backup automático do dia. |
| Backup com espera | `backup.avisar_mudanca` (chamado pelo servidor após cada POST, exceto `/api/backup`, e pela fila) | `threading.Timer` de 5 s a cada nova gravação (máximo de 60 s seguidos); várias gravações = um backup. Ao fechar o programa, `backup.finalizar` faz o backup que estava esperando. |
| Fila SEFAZ | `app.main` -> `fila.iniciar` (thread `fila-sefaz`) | A cada 30 s (ou ao ser acordada) faz **uma** consulta por vez se o limite permitir, sem segurar o banco durante a chamada de rede. |

A janela do pywebview ocupa a thread principal. As gravações do servidor usam `banco.transacao()`, uma conexão por
pedido; o SQLite está em modo WAL.

## Segurança

- **Só este computador:** o servidor escuta em `127.0.0.1` e recusa qualquer cabeçalho `Host` fora de
  `127.0.0.1:PORTA`/`localhost:PORTA`. Duas cópias do programa não dividem a porta.
- **Token por sessão:** gerado a cada abertura; toda rota `/api/` exige `X-Local-Token` (imagens e PDFs aceitam
  `?t=` na URL). Sessão antiga recebe "atualize a página".
- **Entradas:** corpo limitado a 30 MB, JSON obrigatoriamente objeto, caminhos de `/static/` presos a `web/`,
  valores monetários e quantidades absurdos recusados, nomes de arquivos sanitizados.
- **SEFAZ só consulta:** o único serviço usado é `NFeDistribuicaoDFe` (distribuição de documentos já emitidos
  para o CNPJ da empresa). O programa não emite, cancela nem manifesta, e testes verificam isso. Não faz a
  "ciência da operação".
- **Limite fixo:** 10 consultas a cada 65 minutos, 1 por chave nesse período, pausa de 65 minutos no erro 656.
  Está nas constantes de `fiscal/fila.py` e nos scripts `scripts/*.ps1`, que compartilham os arquivos
  `sefaz-key-state.json` e `sefaz-state.json`. A tela só mostra o limite; ele não é configurável.
- **Dados fora do repositório:** `dados/`, banco, certificado e `config.json` são ignorados pelo git, barrados
  pelo pre-commit e excluídos do zip. CNPJ e impressão digital do certificado existem **só** em `dados/config.json`;
  o certificado A1 fica no repositório de certificados do Windows e nunca é copiado.
- **Cupom:** só aceita links da consulta pública de NFC-e (`www.fazenda.pr.gov.br/nfce/qrcode?p=...`).
- **Scripts do Windows:** o programa remove a marca "baixado da internet" dos próprios `.ps1` (sem alterar a
  política de execução do Windows).
- **Planilha:** células que começam com `=`, `+`, `-` ou `@` são neutralizadas.
