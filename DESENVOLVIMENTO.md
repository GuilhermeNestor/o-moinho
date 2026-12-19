# Guia de desenvolvimento

Para quem mantém o código do O Moinho. O manual de quem usa o programa é o `LEIA-ME.txt`; o mapa do sistema
está em `ARQUITETURA.md`; o banco em `docs/BANCO.md`; a separação de itens em `docs/SEPARACAO.md`; e os
contratos da 0.11 em `docs/CONTRATOS.md`.

## Preparar o ambiente (Windows, PowerShell, na pasta do programa)

```
py -3 -m venv .venv
.venv\Scripts\pip install pytest pylint pre-commit pywebview
.venv\Scripts\pre-commit install
```

Python 3.11 ou mais novo. O programa em si só precisa do `pywebview` (para abrir a janela); o resto é biblioteca
padrão. Não acrescente outras dependências sem combinar.

## Rodar os testes e o pylint

```
.venv\Scripts\python -m pytest              # todos os testes (moinho/test); "-q" já é o padrão
.venv\Scripts\python -m pytest moinho/test/test_precos.py -k media
.venv\Scripts\python -m pylint app.py iniciar.py moinho ferramentas    # nota mínima 9 (pyproject.toml)
```

Os testes **nunca** usam seus dados reais: `moinho/test/conftest.py` aponta `MOINHO_DADOS` para uma pasta
temporária (com um `config.json` fictício) antes de importar o programa.

O pre-commit (`.pre-commit-config.yaml`) roda a cada `git commit`: bloqueio de `dados/`, banco, certificado e
`config.json`; bloqueio de CNPJ real e de sequência de 40 caracteres hexadecimais
(`ferramentas/checar_segredos.py`); JSON válido; arquivos acima de 1 MB; pytest; pylint. **Não use
`--no-verify`.** Se uma verificação falhar, conserte a causa.

## Abrir o programa para testar

```
$env:MOINHO_DADOS = "$env:TEMP\moinho-dados"      # pasta de dados temporária (não mexe nos seus dados)
.venv\Scripts\python app.py --navegador           # abre no navegador, em http://127.0.0.1:8765
```

Sem `--navegador` abre a janela do pywebview. Com `MOINHO_DADOS` o banco, os backups e o `config.json` ficam
nessa pasta; apague-a para recomeçar. Para ver uma atualização, copie para lá dados fictícios de uma versão
anterior e abra o programa. Erros de inicialização vão para `programa.log` na pasta de dados.

## Regras do projeto

- **Dinheiro em centavos** (inteiro) em todo o código e no banco; quantidades e preços unitários em texto
  Decimal; datas `AAAA-MM-DD`. Converta com `moinho/nucleo/valores.py` (`dinheiro`, `numero`, `dia`).
- **Docstring em português** em toda função, classe e módulo públicos; comentários curtos, em português.
- **Mensagens ao usuário em linguagem simples** (dizem o que fazer, não o que quebrou).
- **Testes só com dados fictícios.** Nunca CNPJ real, chave de acesso real, certificado ou conteúdo de `dados/`.
  CNPJs permitidos: `11222333000181`, `11222333000262`, `12345678000195` e `76430438011297` (cupom de exemplo);
  ver `PERMITIDOS` em `ferramentas/checar_segredos.py`. Descrições de produtos de exemplo (ex.:
  `LEITE ITALAC 1L INTEGRAL C/TAMPA`) podem ser usadas.
- **Nada de `dados/` no git.** O `.gitignore` e o pre-commit barram; o empacotador também deixa de fora.
- **SEFAZ só consulta.** O único serviço permitido é `NFeDistribuicaoDFe`. Nunca emitir, cancelar nem
  manifestar. O limite de **10 consultas a cada 65 minutos** é fixo: não aumente nem torne configurável. Todo
  código novo que consulte a SEFAZ precisa passar pelo mesmo estado (`sefaz-key-state.json`).
- **Rotas novas** seguem `/api/<tela>/<acao>` e se registram com os decoradores de `moinho/rotas.py`:
  `@get` (leitura: `fn(c, q)`), `@post` (gravação numa transação: `fn(c, o)`), `@especial` (gravação que abre as
  próprias transações: `fn(o)`) e `@arquivo` (devolve bytes). Rota duplicada dá erro ao iniciar. As rotas
  antigas da 0.10 (`/api/compras`, `/api/item`...) mantêm o nome.
- **Validar tudo que vem da tela**: `ValueError` com mensagem clara vira resposta 400; `KeyError` vira "campo
  obrigatório faltando". O servidor recusa corpo maior que 30 MB.
- **Migração do banco**: nunca apague dados do usuário; ver "Para criar a v11" em `docs/BANCO.md`.
- Commits em português, descrevendo o que mudou para quem usa.

## Criar uma tela nova

Exemplo: tela "Relatórios".

1. **Python**: crie `moinho/telas/relatorios.py` com docstring de módulo e a(s) rota(s):
   ```python
   """Tela Relatórios: ..."""
   from moinho.rotas import get

   @get('/api/relatorios')
   def relatorios(c, q):
       """Resumo do período (q['inicio'], q['fim'])."""
       return {...}
   ```
   Use `moinho.telas.base` (`periodo`, `rows`, `janela_media`...) e as funções de `moinho/cadastro` e
   `moinho/fiscal`.
2. **Registro**: acrescente `relatorios` ao `import` de `moinho/telas/__init__.py`. Sem isso a rota não existe.
3. **JS**: crie `web/js/telas/relatorios.js` com o cabeçalho (o que a tela faz e quais rotas usa) e, no fim,
   `registrar('relatorios', 'Relatórios', paginaRelatorios, true);` (o último parâmetro mostra ou esconde o
   seletor de período). Use `api('relatorios?...')` (o prefixo `/api/` é automático), `esc()` para todo texto
   vindo do banco, `brl()` para dinheiro e `avisar()`/`falha` para mensagens.
4. **HTML**: em `web/index.html` acrescente `<button data-p="relatorios">Relatórios</button>` no `<nav>` e a
   linha `<script src="/static/js/telas/relatorios.js"></script>` antes de `principal.js`.
5. **Teste**: crie `moinho/test/test_relatorios.py` (um arquivo por módulo). `test_rotas.py` confere sozinho que
   toda rota chamada por `web/` está registrada.
6. Rode pytest e pylint. Documente a tela no `LEIA-ME.txt` e na tabela de `ARQUITETURA.md`.

## Estrutura dos testes

- Um arquivo por módulo em `moinho/test/` (`test_precos.py` testa `moinho/telas/precos.py`, e assim por diante).
- `conftest.py`: prepara a pasta de dados temporária e o banco antes de qualquer import do programa.
- `apoio.py`: notas fictícias (`chave()`, `nfe()`, `soap()`, `cupom_html()`), a classe `Base` (cada teste ganha
  uma conexão `self.c`, desfeita com `rollback` no final) e nomes de compatibilidade herdados da 0.10.0
  (`fiscal`, `relatorios`, `precos`). Testes novos devem importar os módulos diretamente.
- Estilo: `unittest.TestCase` (herdando de `Base`) nos testes herdados e funções simples do pytest nos novos.
- Para fixar o dia, troque `moinho.telas.base.hoje` (`patch('moinho.telas.base.hoje', ...)`). A fila da SEFAZ
  aceita relógio e função de consulta por parâmetro (`agora`, `consultar`): os testes nunca vão à rede.

## Gerar o zip para entregar

```
.venv\Scripts\python ferramentas/empacotar.py          # versão padrão (0.11.0)
.venv\Scripts\python ferramentas/empacotar.py 0.11.1   # ou informe a versão
```

Cria `dist/O-Moinho-VERSAO.zip` com o programa e os testes e **sem nenhum dado** (nada de `dados/`, banco,
backups, `config.json`, certificado, logs, `.venv`, `.git`). Antes de entregar: pytest verde, pylint com a nota
mínima, versão atualizada em `moinho/__init__.py`, `pyproject.toml`, `CHANGELOG.md` e `LEIA-ME.txt`, e uma
conferência do zip (abrir e procurar `dados`).

## Mapa rápido

| Onde | O que |
|---|---|
| `app.py`, `iniciar.py`, `Iniciar.bat` | Abertura: Python certo, janela, atalhos, threads. |
| `moinho/nucleo/` | Banco e migrações, backup, config, valores, chave de NF-e, cópia de arquivos. |
| `moinho/fiscal/` | NF-e, importação, cupom, SEFAZ, fila de consultas. |
| `moinho/cadastro/` | Itens, fornecedores, área e subgrupo, separação (vocabulário, medidas). |
| `moinho/telas/` | Uma rota por tela. |
| `web/` | Página, estilo e um JS por tela. |
| `scripts/` | `Consultar-Chave.ps1` e `Coletar-SEFAZ.ps1` (somente consulta, Windows PowerShell 5.1). |
| `ferramentas/` | `empacotar.py`, `checar_segredos.py`. |
