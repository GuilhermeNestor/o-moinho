# Contratos da versão 0.11.0 (referência da 0.11)

Referência dos contratos entre as partes do programa, **atualizada para refletir o que foi implementado** na
0.11.0. Nasceu como combinado entre os agentes de implementação; hoje serve a quem mantém o código. Para o
quadro geral veja `ARQUITETURA.md`, para o banco `docs/BANCO.md` e para a separação `docs/SEPARACAO.md`.
Mudou um contrato? Atualize este arquivo, os testes de `moinho/test` e, se a tela usa, o JS.

## Regras gerais

- Python 3.11+ e biblioteca padrão apenas (o programa não instala nada além do pywebview).
- Dinheiro sempre em **centavos (int)**; quantidades em **texto Decimal**; datas `AAAA-MM-DD`.
- Cada módulo tem um dono claro (tabela histórica abaixo). Para usar algo de outro módulo, importe; não copie código.
- Toda função pública tem docstring em português. `pylint` nota ≥ 9 e `pytest` verde antes de cada commit
  (o pre-commit confere; não use `--no-verify`).
- **Testes só com dados fictícios.** Nunca use CNPJ real, chave real, certificado, nem `dados/` reais.
  CNPJs permitidos nos testes: `11222333000181`, `12345678000195` (e `76430438011297` do cupom de exemplo).
  Descrições de produtos do arquivo de exemplo (ex.: `LEITE ITALAC 1L INTEGRAL C/TAMPA`) podem ser usadas.
- SEFAZ: **somente consulta** (NFeDistribuicaoDFe). Nunca emitir, cancelar, manifestar. Limite local
  de 10 consultas a cada 65 min **não pode ser aumentado**.
- Rotas antigas da 0.10.0 continuam com o mesmo nome. **Rotas novas** seguem `/api/<tela>/<acao>`.
- Registro de rotas: `from moinho.rotas import get, post, especial, arquivo` (ver `moinho/rotas.py`).
  Toda tela nova precisa estar importada em `moinho/telas/__init__.py` (já estão).
- Preferências do usuário: `banco.ler_preferencia(c, chave, padrao)` / `banco.gravar_preferencia(c, chave, valor)`.

## Quem era dono de quê (divisão do trabalho da 0.11)

Histórico da divisão usada para construir a 0.11; não é regra para o futuro.

| Agente | Arquivos (só estes) | Itens da lista |
|---|---|---|
| 1 Núcleo | `moinho/nucleo/*`, `app.py`, `iniciar.py`, `Iniciar.bat`, `moinho/test/test_backup.py`, `test_config.py`, `test_banco.py`, `test_migracoes.py`, `test_valores.py`, `test_arquivos.py`, `test_app.py`, `test_servidor.py`, `test_rotas.py`, `moinho/servidor.py`, `moinho/rotas.py` | 4, 5, 15, 16, 17 |
| 2 Fiscal e fila | `moinho/fiscal/*`, `moinho/telas/fila.py`, `scripts/*.ps1`, `test_nfe.py`, `test_importar.py`, `test_sefaz.py`, `test_cupom.py`, `test_chave.py`, `test_fila_sefaz.py` | 13, 23 |
| 3 Separação | `moinho/cadastro/*`, `moinho/telas/comparacao.py`, `test_separacao.py`, `test_fornecedores.py`, `test_produtos.py`, `test_classificador.py`, `test_regras.py`, `test_embalagem.py`, `test_comparacao.py` | 6, 8, 9, 11, 14 |
| 4 Telas | `moinho/telas/*` (menos `fila.py` e `comparacao.py`), `test_compras.py`, `test_precos.py`, `test_itens.py`, `test_inicio.py`, `test_notas.py`, `test_consumo.py`, `test_pessoal.py`, `test_lancar.py`, `test_configuracoes.py` | 7, 10, 12, 20, back end do 18 |
| 5 Front end | `web/*` | 1, 3, 18 (tela) |

`moinho/test/apoio.py` e `conftest.py` são comuns a todos os testes.

## Banco de dados v10 (implementado em `moinho/nucleo/banco.py`; detalhes em `docs/BANCO.md`)

```
bases(id, nome, nome_norm UNIQUE, criado)        -- "produto" de comparação: Leite, Açúcar refinado
marcas(id, nome, nome_norm UNIQUE, origem)       -- origem: automatico | usuario | ean | fornecedor
analise_item(product_id PK -> products, base_id, tipo, marca_id, caracteristicas,  -- ' · ' entre elas
             medida ('ml'|'g'|'un'|''), quantidade (Decimal texto na medida), tamanho ('1 L'),
             embalagem INT, presumido 0/1, situacao ('certo'|'conferir'), motivo,
             origem ('automatico'|'usuario'), versao, atualizado)
vocabulario(termo, classe, valor, produto, origem, criado)  PK(termo, produto)
             -- classe: produto | variante_nome | tipo | marca | caracteristica | ignorar
             -- produto: nome_norm da base em que vale ('' = vale para todos)
correcoes(id, product_id, campo, antes, depois, quando)     -- histórico do que o usuário corrigiu
fila_sefaz(chave PK, adicionada, situacao, tentativas, proxima_tentativa, mensagem, compra_id, atualizada)
             -- situacao: na_fila | consultando | lancada | resumo | erro | ja_existia
```

Grupo de comparação de preço = `(base_id, medida, quantidade)`. Sem base (ou com tamanho/embalagem incerto, motivo
com o prefixo `Tamanho/embalagem:`) o item **não** entra no preço por unidade da análise: segue pela conversão
antiga (`moinho/cadastro/embalagem.py` e regras salvas) e aparece pelo nome do cadastro. Na análise de preço por
kg o grupo é `(base_id, 'kg', '')`. Refrigerante é comparado por sabor (o sabor faz parte do nome da base, ex.: `Refrigerante uva`).

### Preferências (tabela `preferencias`)

| chave | valores | padrão |
|---|---|---|
| `inicio_mes` | 1..28 | 1 |
| `media_meses` | `1`,`2`,`3`,`4`,`6`,`12`, `tudo`, `tela` | `3` |
| `sefaz_combinado_rms` | `0`/`1` | `0` |
| `fila_resumo_tentativas` | 1..5 | `3` |
| `fila_resumo_intervalo_horas` | 6..72 | `24` |
| `backup_pasta_extra` | caminho ou vazio | vazio |

## Separação (`moinho/cadastro/separacao.py`)

Interface (ver docstrings do arquivo): `Analise`, `analisar(c, descricao, unidade, ean, fornecedor)`,
`gravar(c, product_id, ean, fornecedor)`, `corrigir(c, product_id, mudancas, aplicar_semelhantes)`,
`reanalisar_todos(c)`, `aplicar_semelhantes(c, exceto)`, `ensinar(...)`, `ler_item(c, pid)` e
`tamanho_incerto(motivo)`. `produtos.produto()` chama `gravar` sempre que cria um item (NF-e, cupom e manual).
A migração v10 chama `reanalisar_todos`. Correções do usuário (`origem='usuario'`) nunca são sobrescritas.

## Rotas novas e formato das respostas

Item analisado (`ItemAnalise`), usado em várias respostas:
```json
{"id": 12, "descricao": "LEITE ITALAC 1L INTEGRAL C/TAMPA", "unidade": "UN",
 "produto": "Leite", "tipo": "Integral", "marca": "Italac", "caracteristicas": ["Com tampa"],
 "tamanho": "1 L", "medida": "ml", "quantidade": "1000", "embalagem": 1, "presumido": false,
 "situacao": "certo", "motivo": "", "origem": "automatico"}
```

### Comparação (`moinho/telas/comparacao.py`)
| Rota | Entrada | Saída |
|---|---|---|
| GET `/api/comparacao/item` | `id` | `ItemAnalise` |
| POST `/api/comparacao/corrigir` | `{id, produto?, tipo?, marca?, caracteristicas?, tamanho?, embalagem?, aplicar_semelhantes: true}` | `{"item": ItemAnalise, "atualizados": n}` |
| GET `/api/comparacao/conferir` | – | `[ItemAnalise + {"vezes": n, "ultimo_dia": "AAAA-MM-DD"}]` |
| GET `/api/comparacao/vocabulario` | `classe?`, `padrao=1` (inclui o vocabulário padrão, com `origem` `padrao`) | `[{"termo","classe","valor","produto","origem"}]` |
| POST `/api/comparacao/vocabulario` | `{termo, classe, valor, produto}` | `{"ok": true, "atualizados": n}` |
| POST `/api/comparacao/vocabulario-excluir` | `{termo, produto}` | `{"ok": true, "atualizados": n}` |
| GET `/api/comparacao/produtos` | `q?` | `[{"nome": "Leite", "itens": 3}]` |

### Preços (`moinho/telas/precos.py`) — rota antiga `/api/precos`, resposta ampliada
Cada linha da lista ganha (mantendo os campos atuais `id, nome, un, tamanho, dia, fornecedor, compras,
media, ultimo, minimo, maximo, variacao, area, sub`):
```json
{"produto": "Leite", "marcas": 2, "conferir": false,
 "media_rotulo": "Média · 3 meses", "media": 4.79,          // null se não houve compra na janela -> "—"
 "menor": {"valor": 4.29, "dia": "2026-10-02", "marca": "Italac", "fornecedor": "..."}}  // todo o histórico
```
O detalhe (`/api/precos?id=...`) ganha `por_marca` e `por_tipo`:
`[{"nome": "Italac", "media": 4.79, "ultimo": 4.89, "menor": 4.29, "compras": 3, "dia": "..."}]`
("Sem marca" e "Sem tipo" agrupam os itens sem esse dado; a lista fica vazia se ninguém tem marca/tipo).
A lista também devolve `pendentes` (itens fora das médias por conversão incerta) e, com `filtro=revisar`, esses itens.
Preço é por unidade/pacote ou por kg, **nunca por litro**.

### Configurações (`moinho/telas/configuracoes.py`)
| Rota | Entrada | Saída |
|---|---|---|
| GET `/api/configuracoes` | – | `{"empresa","cnpj_mascarado","uf_codigo","inicio_mes","media_meses","sefaz_combinado_rms","fila_resumo_tentativas","fila_resumo_intervalo_horas","sefaz_limite": "10 consultas a cada 65 min","backup": {"ultimo","pasta","pasta_extra","onedrive": bool,"retencao": "...","erro_pasta_extra": "..."},"pastas": {...},"versao"}` |
| POST `/api/configuracoes/salvar` | qualquer subconjunto de `inicio_mes, media_meses, sefaz_combinado_rms, fila_resumo_tentativas, fila_resumo_intervalo_horas, backup_pasta_extra` | mesmo formato do GET |

`/api/inicio-mes` e `/api/backup` antigos continuam funcionando (`/api/backup` é uma rota especial: devolve `{arquivo, quando}`).
A gravação é tudo ou nada: se um valor for inválido, nada é gravado. Valores válidos de cada preferência: `docs/BANCO.md`.

### Fila da SEFAZ (`moinho/telas/fila.py`, lógica em `moinho/fiscal/fila.py`)
| Rota | Entrada | Saída |
|---|---|---|
| POST `/api/fila/adicionar` | `{"texto": "várias chaves, uma por linha"}` | `{"adicionadas": n, "ja_lancadas": n, "repetidas": n, "invalidas": ["linha..."], "fila": Fila}` |
| GET `/api/fila` | – | `Fila` |
| POST `/api/fila/remover` | `{chave}` | `Fila` |
| POST `/api/fila/tentar-agora` | `{chave}` | `Fila` |
| GET `/api/vendas/leituras` (`moinho/telas/vendas.py`) | – | `{"importacao": {...}, "fechamentos": {...}, "dias_fechamentos": 90}` |
| GET `/api/conferir` (`moinho/telas/conferir.py`) | – | `{"compras": [{"id","day","fornecedor","nf","total","sem_boleto","sem_area"}], "notas": [...], "resumos": {chave: {...}}, "lancadas": {chave: compra_id}}` |

`Fila = {"itens": [{"chave","situacao","tentativas","proxima_tentativa","mensagem","compra_id","adicionada"}],
"pausada_ate": "..."|null, "motivo_pausa": "", "consultas_restantes": n, "combinado_rms": bool}`.
A fila roda numa thread do servidor (uma consulta por vez), começa sozinha ao abrir o programa e respeita o
mesmo limite e os mesmos arquivos de estado dos scripts (`dados/sefaz-key-state.json`, `dados/sefaz-state.json`).
O Início ganha a pendência `fila` (quantas chaves com situacao `na_fila` ou `resumo`) em `pendencias`.
A fila só consulta se `sefaz_combinado_rms` for `1`. Falha de rede ou do script não conta tentativa (nova tentativa em 15 min);
o erro 656 pausa tudo por 65 min; só o resumo é re-tentado conforme `fila_resumo_tentativas` e `fila_resumo_intervalo_horas`.
Na tela Lançar, `POST /api/chave` com `consultar` manda a chave para a fila quando o limite acabou.

## Backup (`moinho/nucleo/backup.py`)

`avisar_mudanca()` (chamado pelo servidor após cada POST e pela fila) agenda um backup `auto-...` depois de 5 s sem
gravações (no máximo 60 s). Rotação só dos automáticos: 20 últimos, 1 por dia por 30 dias, 1 por mês para sempre.
`manual-...` e `antes-vNN-...` nunca são apagados. `situacao()` alimenta a tela de Configurações.

## Comandos

```
.venv\Scripts\python -m pytest
.venv\Scripts\python -m pylint app.py iniciar.py moinho ferramentas
.venv\Scripts\python app.py --navegador      # abre no navegador em vez da janela
.venv\Scripts\python ferramentas/empacotar.py   # gera dist/O-Moinho-VERSAO.zip sem dados
```
