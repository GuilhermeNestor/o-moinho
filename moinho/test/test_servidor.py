"""Testes do servidor HTTP: Host, token, tamanho do corpo, JSON, 404, erro interno e /static/."""
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import threading

import pytest

from moinho import rotas, servidor
from moinho.nucleo import backup


def _ok(c, q):
    return {'ok': True, 'q': q}


def _feio(c, q):
    raise RuntimeError('quebrou de propósito')


def _valor(c, q):
    raise ValueError('valor ruim')


def _grava(c, o):
    return {'recebido': o}


def _grava_falha(c, o):
    raise ValueError('não pode')


def _especial(o):
    return {'especial': o}


@pytest.fixture
def srv(tmp_path, monkeypatch):
    """Servidor de verdade numa porta livre, com rotas de teste e uma pasta web/ fictícia."""
    web = tmp_path / 'web'
    web.mkdir()
    (web / 'a.js').write_text('console.log(1)', encoding='utf-8')
    (web / 'index.html').write_text('<html>__TOKEN__</html>', encoding='utf-8')
    (tmp_path / 'segredo.js').write_text('segredo', encoding='utf-8')
    monkeypatch.setattr(servidor, 'WEB', web)
    http = ThreadingHTTPServer(('127.0.0.1', 0), servidor.Handler)
    porta = http.server_address[1]
    monkeypatch.setattr(servidor, 'HOSTS', {f'127.0.0.1:{porta}', f'localhost:{porta}'})
    chamadas = []
    monkeypatch.setattr(backup, 'avisar_mudanca', lambda: chamadas.append(1))
    tabelas = [(rotas.GET, {'/api/_t/ok': _ok, '/api/_t/feio': _feio, '/api/_t/valor': _valor}),
               (rotas.POST, {'/api/_t/grava': _grava, '/api/_t/falha': _grava_falha}),
               (rotas.ESPECIAIS, {'/api/_t/especial': _especial})]
    for tabela, itens in tabelas:
        tabela.update(itens)
    fio = threading.Thread(target=http.serve_forever, daemon=True)
    fio.start()
    yield porta, chamadas
    http.shutdown()
    http.server_close()
    for tabela, itens in tabelas:
        for caminho in itens:
            tabela.pop(caminho, None)


def pedir(porta, metodo, caminho, corpo=None, token=True, host=None, cabecalhos=None):
    """Faz um pedido e devolve (status, corpo texto)."""
    con = HTTPConnection('127.0.0.1', porta, timeout=10)
    h = {'Host': host or f'127.0.0.1:{porta}'}
    if token:
        h['X-Local-Token'] = servidor.TOKEN
    h.update(cabecalhos or {})
    dados = corpo if isinstance(corpo, (bytes, type(None))) else json.dumps(corpo).encode()
    con.request(metodo, caminho, body=dados, headers=h)
    r = con.getresponse()
    texto = r.read().decode('utf-8', 'replace')
    con.close()
    return r.status, texto


def test_pagina_inicial_recebe_o_token(srv):
    status, texto = pedir(srv[0], 'GET', '/', token=False)
    assert status == 200 and servidor.TOKEN in texto and '__TOKEN__' not in texto


def test_host_errado_da_403_em_tudo(srv):
    for caminho in ('/', '/static/a.js', '/api/_t/ok'):
        assert pedir(srv[0], 'GET', caminho, host='site-malicioso.com')[0] == 403
        assert pedir(srv[0], 'GET', caminho, host=f'127.0.0.1:{srv[0] + 1}')[0] == 403
    assert pedir(srv[0], 'POST', '/api/_t/grava', {}, host='outro.com')[0] == 403


def test_sem_token_ou_token_errado_da_403(srv):
    assert pedir(srv[0], 'GET', '/api/_t/ok', token=False)[0] == 403
    assert pedir(srv[0], 'GET', '/api/_t/ok', token=False, cabecalhos={'X-Local-Token': 'errado'})[0] == 403
    assert pedir(srv[0], 'POST', '/api/_t/grava', {}, token=False)[0] == 403
    assert pedir(srv[0], 'POST', '/api/_t/especial', {}, token=False)[0] == 403
    assert pedir(srv[0], 'GET', '/api/_t/ok?t=errado', token=False)[0] == 403


def test_token_na_url_vale_para_imagens_e_pdfs(srv):
    assert pedir(srv[0], 'GET', f'/api/_t/ok?t={servidor.TOKEN}', token=False)[0] == 200


@pytest.mark.parametrize('rota', ['/api/anexo?id=1', '/api/nota-xml?hash=abc', '/api/planilha'])
def test_downloads_exigem_o_token(srv, rota):
    assert pedir(srv[0], 'GET', rota, token=False)[0] == 403
    assert pedir(srv[0], 'GET', rota)[0] != 403            # com token a rota responde (200, 400 ou 404)


def test_get_e_post_funcionando(srv):
    status, texto = pedir(srv[0], 'GET', '/api/_t/ok?x=1')
    assert status == 200 and json.loads(texto) == {'ok': True, 'q': {'x': '1'}}
    status, texto = pedir(srv[0], 'POST', '/api/_t/grava', {'a': 1})
    assert status == 200 and json.loads(texto) == {'recebido': {'a': 1}}
    assert pedir(srv[0], 'POST', '/api/_t/especial', {'b': 2})[0] == 200


def test_rota_inexistente_da_404(srv):
    assert pedir(srv[0], 'GET', '/api/nao-existe')[0] == 404
    assert pedir(srv[0], 'POST', '/api/nao-existe', {})[0] == 404
    assert pedir(srv[0], 'GET', '/qualquer')[0] == 404


def test_json_invalido_da_400(srv):
    for lixo in (b'{quebrado', b'\xff\xfe\x00', b'[1,2]', b'"texto"', b'123', b'null'):
        status, texto = pedir(srv[0], 'POST', '/api/_t/grava', lixo)
        assert status == 400 and 'error' in json.loads(texto), lixo
    assert pedir(srv[0], 'POST', '/api/_t/grava', b'')[0] == 200      # corpo vazio = {}


def test_content_length_ruim_da_400(srv):
    assert pedir(srv[0], 'POST', '/api/_t/grava', None, cabecalhos={'Content-Length': '-5'})[0] == 400
    assert pedir(srv[0], 'POST', '/api/_t/grava', None, cabecalhos={'Content-Length': 'abc'})[0] == 400


def test_corpo_maior_que_30_mb_e_recusado_sem_ler(srv):
    con = HTTPConnection('127.0.0.1', srv[0], timeout=10)
    con.putrequest('POST', '/api/_t/grava', skip_host=True)
    con.putheader('Host', f'127.0.0.1:{srv[0]}')
    con.putheader('X-Local-Token', servidor.TOKEN)
    con.putheader('Content-Length', str(servidor.MAX_CORPO + 1))
    con.endheaders()                                   # nenhum byte do corpo é enviado
    r = con.getresponse()
    assert r.status == 413 and '30 MB' in r.read().decode()
    con.close()
    assert servidor.MAX_CORPO == 30_000_000
    assert pedir(srv[0], 'GET', '/api/_t/ok')[0] == 200


def test_erro_interno_da_500_sem_derrubar(srv):
    status, texto = pedir(srv[0], 'GET', '/api/_t/feio')
    assert status == 500 and 'quebrou de propósito' in json.loads(texto)['error']
    assert pedir(srv[0], 'GET', '/api/_t/ok')[0] == 200


def test_valueerror_da_400(srv):
    status, texto = pedir(srv[0], 'GET', '/api/_t/valor')
    assert status == 400 and json.loads(texto)['error'] == 'valor ruim'


def test_static_normal_e_bloqueios(srv, tmp_path):
    porta = srv[0]
    status, texto = pedir(porta, 'GET', '/static/a.js', token=False)
    assert status == 200 and texto == 'console.log(1)'
    for caminho in ('/static/../segredo.js', '/static/..%2fsegredo.js', '/static/..%5csegredo.js',
                    '/static/..\\segredo.js', '/static/%2e%2e/segredo.js', '/static/nao-existe.js',
                    '/static/index.html', '/static/', '/static/a.js%00.png', '/static//etc/passwd',
                    f'/static/{tmp_path.as_posix()}/segredo.js'):
        assert pedir(porta, 'GET', caminho, token=False)[0] == 404, caminho


def test_gravacao_com_sucesso_agenda_backup_e_com_erro_nao(srv):
    porta, chamadas = srv
    pedir(porta, 'POST', '/api/_t/grava', {})
    pedir(porta, 'POST', '/api/_t/especial', {})
    assert len(chamadas) == 2
    pedir(porta, 'POST', '/api/_t/falha', {})
    pedir(porta, 'POST', '/api/_t/grava', b'{quebrado')
    pedir(porta, 'GET', '/api/_t/ok')
    pedir(porta, 'POST', '/api/_t/grava', {}, token=False)
    assert len(chamadas) == 2


def test_arquivo_estatico_direto(tmp_path, monkeypatch):
    web = tmp_path / 'web'
    web.mkdir()
    (web / 'x.css').write_text('a{}', encoding='utf-8')
    monkeypatch.setattr(servidor, 'WEB', web)
    assert servidor.arquivo_estatico('/static/x.css') == (web / 'x.css').resolve()
    assert servidor.arquivo_estatico('/static/../x.css') is None
    assert servidor.arquivo_estatico('/static/x.py') is None
    assert servidor.arquivo_estatico('/static/\x00.css') is None


def test_porta_ocupada_da_mensagem_clara(monkeypatch):
    http = servidor.Servidor(('127.0.0.1', 0), servidor.Handler)
    try:
        monkeypatch.setattr(servidor, 'PORTA', http.server_address[1])
        with pytest.raises(RuntimeError, match='porta'):
            servidor.criar_servidor()
    finally:
        http.server_close()
