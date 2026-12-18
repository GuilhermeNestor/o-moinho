"""Servidor HTTP local da tela.

Só aceita pedidos deste computador (cabeçalho Host) e exige o token da sessão em toda rota /api/.
A página (web/index.html) recebe o token na hora de ser entregue. Os arquivos de web/ (js, css,
ícones) são entregues em /static/ sem token: não têm dados.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
import json
import secrets
import traceback

import moinho.telas  # noqa: F401  (registra as rotas)
from moinho.telas.lancar import Duplicado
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
    alvo = (WEB / caminho.removeprefix('/static/')).resolve()
    if WEB.resolve() not in alvo.parents or alvo.suffix not in TIPOS_ESTATICOS or not alvo.is_file():
        return None
    return alvo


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

    def tratar(self, fn):
        """Transforma erros em respostas JSON sem derrubar o programa."""
        try:
            fn()
        except Duplicado as e:
            self.enviar({'error': str(e), 'duplicado': True}, 409)
        except PermissionError as e:
            self.enviar({'error': str(e)}, 403)
        except (ValueError, KeyError) as e:
            msg = str(e) if isinstance(e, ValueError) else f'Campo obrigatório faltando: {e}'
            self.enviar({'error': msg}, 400)
        except Exception as e:  # pylint: disable=broad-exception-caught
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
            n = int(self.headers.get('Content-Length', '0'))
            if n > MAX_CORPO:
                raise ValueError('Arquivo grande demais: envie em partes menores')
            o = json.loads(self.rfile.read(n) or b'{}')
            caminho = urlparse(self.path).path
            if caminho in ESPECIAIS:
                return self.enviar(ESPECIAIS[caminho](o))
            fn = POST.get(caminho)
            if not fn:
                return self.enviar({'error': 'Não encontrado'}, 404)
            with transacao() as c:
                r = fn(c, o)
            return self.enviar(r)
        self.tratar(go)


def criar_servidor():
    """Servidor pronto para serve_forever(); erro claro se a porta estiver ocupada."""
    try:
        return ThreadingHTTPServer(('127.0.0.1', PORTA), Handler)
    except OSError as e:
        raise RuntimeError(f'Não foi possível usar a porta local {PORTA}. O Moinho já pode estar aberto.') from e
