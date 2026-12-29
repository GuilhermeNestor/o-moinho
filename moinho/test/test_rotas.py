"""Testes do registro de rotas: toda rota usada pela tela existe e rota repetida dá erro."""
# pylint: disable=missing-function-docstring,import-outside-toplevel,redefined-outer-name,unused-argument
import re

import pytest

import moinho.telas  # noqa: F401  pylint: disable=unused-import
from moinho import rotas
from moinho.nucleo.config import WEB

# Rotas do contrato (docs/CONTRATOS.md) que outros agentes registram: o revisor reconfere depois do merge.
TODAS = set(rotas.GET) | set(rotas.POST) | set(rotas.ESPECIAIS) | set(rotas.ARQUIVOS)
CHAMADA_API = re.compile(r"""\bapi\(\s*['"`]([A-Za-z0-9_/-]+)""")
CAMINHO_API = re.compile(r"""['"`]/api/([A-Za-z0-9_/-]+)""")


def rotas_da_tela():
    """Rotas (com /api/) chamadas em web/*.html e web/**/*.js."""
    achadas = {}
    for arquivo in list(WEB.rglob('*.html')) + list(WEB.rglob('*.js')):
        texto = arquivo.read_text(encoding='utf-8')
        for padrao in (CHAMADA_API, CAMINHO_API):
            for nome in padrao.findall(texto):
                achadas.setdefault('/api/' + nome, arquivo.name)
    return achadas


def test_a_tela_chama_alguma_rota():
    assert len(rotas_da_tela()) > 10


def test_toda_rota_chamada_pela_tela_existe():
    faltando = []
    for rota, arquivo in rotas_da_tela().items():
        if rota.endswith(('-', '/')):          # rota montada com variável ('nota-' + acao): confere o prefixo
            ok = any(r.startswith(rota) for r in TODAS)
        else:
            ok = rota in TODAS
        if not ok:
            faltando.append(f'{rota} (em {arquivo})')
    assert not faltando, 'Rotas chamadas pela tela e não registradas: ' + ', '.join(faltando)


def test_nenhuma_rota_fora_de_api():
    assert all(r.startswith('/api/') for r in TODAS)


@pytest.fixture
def limpar():
    antes = [dict(t) for t in (rotas.GET, rotas.POST, rotas.ESPECIAIS, rotas.ARQUIVOS)]
    yield
    for tabela, copia in zip((rotas.GET, rotas.POST, rotas.ESPECIAIS, rotas.ARQUIVOS), antes):
        tabela.clear()
        tabela.update(copia)


def test_rota_duplicada_da_erro(limpar):
    @rotas.get('/api/_teste/dup')
    def primeira(c, q):
        return {}
    with pytest.raises(RuntimeError, match='duas vezes'):
        rotas.get('/api/_teste/dup')(primeira)
    with pytest.raises(RuntimeError, match='duas vezes'):
        rotas.arquivo('/api/_teste/dup')(primeira)     # GET e arquivo dividem o mesmo espaço


def test_post_e_especial_dividem_o_mesmo_espaco(limpar):
    rotas.post('/api/_teste/p')(lambda c, o: {})
    with pytest.raises(RuntimeError):
        rotas.especial('/api/_teste/p')(lambda o: {})
    rotas.especial('/api/_teste/e')(lambda o: {})
    with pytest.raises(RuntimeError):
        rotas.post('/api/_teste/e')(lambda c, o: {})


def test_get_e_post_com_o_mesmo_nome_sao_permitidos(limpar):
    rotas.get('/api/_teste/g')(lambda c, q: {})
    rotas.post('/api/_teste/g')(lambda c, o: {})


def test_nenhuma_rota_registrada_duas_vezes_no_programa():
    assert not set(rotas.GET) & set(rotas.ARQUIVOS)
    assert not set(rotas.POST) & set(rotas.ESPECIAIS)


def test_nomes_do_topo_nao_se_repetem_entre_as_telas():
    """Os scripts dividem o mesmo espaço: um const repetido derruba a tela inteira que carrega depois."""
    donos = {}
    for arquivo in sorted((WEB / 'js').rglob('*.js')):
        for nome in re.findall(r'^(?:const|let|function|async function)\s+([A-Za-z_$][\w$]*)', arquivo.read_text('utf-8'), re.M):
            donos.setdefault(nome, []).append(arquivo.name)
    assert not {n: a for n, a in donos.items() if len(a) > 1}
