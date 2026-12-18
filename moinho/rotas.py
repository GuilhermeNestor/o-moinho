"""Registro único das rotas /api/... usadas pela tela.

Cada módulo de moinho/telas registra as próprias rotas com estes decoradores:

    @get('/api/compras')            fn(c, q)  -> dict/list (JSON). c = conexão em transação.
    @post('/api/compras/abater')    fn(c, o)  -> dict (JSON). Tudo numa transação só.
    @especial('/api/chave')         fn(o)     -> dict (JSON). Sem transação: a função abre as suas.
    @arquivo('/api/planilha')       fn(c, q)  -> (bytes, tipo, cabeçalhos extras). Para downloads e imagens.

Toda gravação (post e especial) passa pelo servidor, que exige o token da sessão.
"""
GET, POST, ESPECIAIS, ARQUIVOS = {}, {}, {}, {}


def _registrar(tabela, caminho):
    def registrar(fn):
        mesmas = (GET, ARQUIVOS) if tabela is GET or tabela is ARQUIVOS else (POST, ESPECIAIS)
        if any(caminho in t for t in mesmas):
            raise RuntimeError(f'Rota registrada duas vezes: {caminho}')
        tabela[caminho] = fn
        return fn
    return registrar


def get(caminho):
    """Rota de leitura: fn(conexão, parâmetros da URL)."""
    return _registrar(GET, caminho)


def post(caminho):
    """Rota de gravação: fn(conexão, JSON enviado)."""
    return _registrar(POST, caminho)


def especial(caminho):
    """Rota de gravação sem transação única: fn(JSON enviado)."""
    return _registrar(ESPECIAIS, caminho)


def arquivo(caminho):
    """Rota que devolve bytes (XML, imagem, PDF, planilha): fn(conexão, parâmetros)."""
    return _registrar(ARQUIVOS, caminho)
