"""Servidor HTTP local da tela.

Só aceita pedidos deste computador (cabeçalho Host) e exige o token da sessão em toda rota /api/.
A página (web/index.html) recebe o token na hora de ser entregue. Os arquivos de web/ (js, css,
ícones) são entregues em /static/ sem token: não têm dados.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse
import json
import secrets
import traceback

import moinho.telas  # noqa: F401  pylint: disable=unused-import # registra as rotas
from moinho.telas.lancar import Duplicado
from moinho.boletos import enviar
from moinho.cadastro.separacao import separar_pendentes
from moinho.nucleo import backup
from moinho.nucleo.banco import transacao
from moinho.nucleo.config import CFG, WEB
from moinho.rotas import ARQUIVOS, ESPECIAIS, GET, POST

PORTA = CFG['porta']
TOKEN = secrets.token_urlsafe(32)
HOSTS = {f'127.0.0.1:{PORTA}', f'localhost:{PORTA}'}
MAX_CORPO = 30_000_000
TIPOS_ESTATICOS = {'.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
                   '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon'}


def arquivo_estatico(caminho):
    """Arquivo de web/ pedido em /static/...; None se não existir ou sair da pasta."""
    try:
        alvo = (WEB / unquote(caminho.removeprefix('/static/'))).resolve()
        if WEB.resolve() not in alvo.parents or alvo.suffix not in TIPOS_ESTATICOS or not alvo.is_file():
            return None
    except (OSError, ValueError):   # nome com caracteres impossíveis (ex.: byte nulo)
        return None
    return alvo


class Corpo(Exception):
    """Corpo do pedido recusado (grande demais, tamanho inválido, JSON que não é objeto)."""

    def __init__(self, mensagem, status=400):
        super().__init__(mensagem)
        self.status = status


def ler_json(handler):
    """Lê o corpo do POST como objeto JSON; recusa tamanho inválido, corpo grande e JSON errado."""
    try:
        n = int(handler.headers.get('Content-Length') or 0)
    except ValueError as e:
        raise Corpo('Tamanho do pedido inválido') from e
    if n < 0:
        raise Corpo('Tamanho do pedido inválido')
    if n > MAX_CORPO:
        raise Corpo('Arquivo grande demais (limite de 30 MB): envie em partes menores', 413)
    try:
        handler.corpo_lido = True
        o = json.loads(handler.rfile.read(n) or b'{}')
    except ValueError as e:     # inclui JSON quebrado e texto que não é UTF-8
        raise Corpo('O pedido não é um JSON válido') from e
    if not isinstance(o, dict):
        raise Corpo('O pedido precisa ser um objeto JSON')
    return o


class Handler(BaseHTTPRequestHandler):
    """Atende a tela: página, arquivos estáticos e rotas /api/."""

    def log_message(self, *a):  # pylint: disable=arguments-differ
        pass

    def enviar(self, corpo, status=200, tipo='application/json; charset=utf-8', extra=None):
        """Responde com JSON (padrão) ou bytes."""
        b = json.dumps(corpo, ensure_ascii=False).encode() if tipo.startswith('application/json') else corpo
        self.send_response(status)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def verificar(self, token=True, alternativo=None):
        """Recusa pedidos de fora deste computador e sem o token da sessão."""
        if self.headers.get('Host') not in HOSTS:
            raise PermissionError('Acesso permitido somente neste computador')
        if token and TOKEN not in (self.headers.get('X-Local-Token'), alternativo):
            raise PermissionError('Sessão expirada: atualize a página (F5)')

    def descartar_corpo(self):
        """Lê (até 1 MB) o corpo que a rota não usou, para a resposta de erro chegar ao cliente."""
        try:
            n = int(self.headers.get('Content-Length') or 0)
            if 0 < n <= 1_000_000 and not getattr(self, 'corpo_lido', False):
                self.rfile.read(n)
        except (ValueError, OSError):
            pass
        self.corpo_lido = True

    def tratar(self, fn):
        """Transforma erros em respostas JSON sem derrubar o programa."""
        try:
            fn()
            self.descartar_corpo()
        except Corpo as e:
            self.descartar_corpo()
            self.close_connection = True    # o corpo não foi lido: não reaproveitar a conexão
            self.enviar({'error': str(e)}, e.status)
        except Duplicado as e:
            self.descartar_corpo()
            self.enviar({'error': str(e), 'duplicado': True}, 409)
        except PermissionError as e:
            self.descartar_corpo()
            self.enviar({'error': str(e)}, 403)
        except (ValueError, KeyError) as e:
            self.descartar_corpo()
            msg = str(e) if isinstance(e, ValueError) else f'Campo obrigatório faltando: {e}'
            self.enviar({'error': msg}, 400)
        except Exception as e:  # pylint: disable=broad-exception-caught
            self.descartar_corpo()
            traceback.print_exc()
            self.enviar({'error': f'Erro inesperado: {e}'}, 500)

    def do_GET(self):  # pylint: disable=invalid-name
        """Página, arquivos estáticos, downloads e rotas de leitura."""
        def go():
            u = urlparse(self.path)
            if u.path == '/':
                self.verificar(token=False)
                html = (WEB / 'index.html').read_text(encoding='utf-8').replace('__TOKEN__', TOKEN)
                return self.enviar(html.encode(), tipo='text/html; charset=utf-8')
            if u.path.startswith('/static/'):
                self.verificar(token=False)
                alvo = arquivo_estatico(u.path)
                if not alvo:
                    return self.enviar({'error': 'Não encontrado'}, 404)
                return self.enviar(alvo.read_bytes(), tipo=TIPOS_ESTATICOS[alvo.suffix])
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            self.verificar(alternativo=q.get('t'))  # imagens e PDFs não enviam cabeçalho: token na URL
            if u.path in ARQUIVOS:
                with transacao() as c:
                    corpo, tipo, extra = ARQUIVOS[u.path](c, q)
                return self.enviar(corpo, tipo=tipo, extra=extra)
            fn = GET.get(u.path)
            if not fn:
                return self.enviar({'error': 'Não encontrado'}, 404)
            with transacao() as c:
                r = fn(c, q)
            return self.enviar(r)
        self.tratar(go)

    def do_POST(self):  # pylint: disable=invalid-name
        """Rotas de gravação."""
        def go():
            self.verificar()
            caminho = urlparse(self.path).path
            if caminho not in ESPECIAIS and caminho not in POST:
                return self.enviar({'error': 'Não encontrado'}, 404)
            o = ler_json(self)
            if caminho in ESPECIAIS:
                r = ESPECIAIS[caminho](o)
            else:
                with transacao() as c:
                    r = POST[caminho](c, o)
            if caminho != '/api/backup':    # o botão de backup já é o próprio backup
                backup.avisar_mudanca()     # thread com espera: não atrasa a resposta
                enviar.acordar()            # boleto novo ou pago: a rotina de fundo leva para a planilha
            return self.enviar(r)
        self.tratar(go)


class Servidor(ThreadingHTTPServer):
    """Servidor da tela. No Windows, SO_REUSEADDR deixaria duas cópias do programa usarem a mesma porta."""

    allow_reuse_address = False
    daemon_threads = True


def criar_servidor():
    """Servidor pronto para serve_forever(); erro claro se a porta estiver ocupada."""
    try:
        servidor = Servidor(('127.0.0.1', PORTA), Handler)
    except OSError as e:
        raise RuntimeError(f'Não foi possível usar a porta local {PORTA}. O Moinho já pode estar aberto.') from e
    with transacao() as c:      # separa o que ficou sem análise (barato e não mexe nas correções)
        separar_pendentes(c)
    return servidor
