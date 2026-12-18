"""O Moinho | Gestão de gastos — programa local.

Abre em janela própria (pywebview). Primeira vez: Iniciar.bat (instala e cria o atalho).
Depois: atalho "O Moinho" na área de trabalho. Plano B: python app.py --navegador
"""
import base64
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import banco
import fiscal
import relatorios
import precos
import pessoal
import cupom
from classificador import AREAS, PENDENTE, subgrupos_de, termo_sugerido

VERSAO = '0.10.0'
CFG = banco.CFG
PORTA = CFG['porta']
TOKEN = secrets.token_urlsafe(32)
HOSTS = {f'127.0.0.1:{PORTA}', f'localhost:{PORTA}'}

GET, POST = {}, {}


def rota(tabela, caminho):
    def registrar(fn):
        tabela[caminho] = fn
        return fn
    return registrar


# ---------------------------------------------------------------- leitura
@rota(GET, '/api/config')
def _config(c, q):
    return {'versao': VERSAO, 'empresa': CFG['empresa'], 'areas': AREAS, 'pendente': PENDENTE,
            'backup': banco.ultimo_backup(), 'windows': os.name == 'nt',
            'inicio_mes': banco.inicio_mes(c), 'subgrupos': {a: subgrupos_de(a) for a in AREAS if subgrupos_de(a)}}


@rota(POST, '/api/inicio-mes')
def _inicio_mes(c, o):
    return {'inicio_mes': banco.definir_inicio_mes(c, o.get('dia'))}


GET['/api/inicio'] = relatorios.inicio
GET['/api/compras'] = relatorios.compras
GET['/api/compra'] = relatorios.compra
GET['/api/consumo'] = relatorios.consumo
GET['/api/itens'] = relatorios.itens
GET['/api/historico'] = relatorios.historico
GET['/api/nomes'] = relatorios.nomes
GET['/api/notas'] = relatorios.notas
GET['/api/nota'] = relatorios.nota
GET['/api/comprovantes'] = relatorios.comprovantes
GET['/api/pessoal'] = pessoal.listar
POST['/api/pessoal'] = pessoal.salvar
POST['/api/pessoal-excluir'] = pessoal.excluir
POST['/api/folha-copiar'] = pessoal.copiar_folha
POST['/api/cadastro'] = pessoal.cadastro_salvar
POST['/api/cadastro-excluir'] = pessoal.cadastro_excluir
POST['/api/pessoal-registrar'] = pessoal.registrar
GET['/api/precos'] = precos.consulta
POST['/api/preco-regra'] = precos.regra


@rota(GET, '/api/sugerir')
def _sugerir(c, q):
    nome = (q.get('nome') or '').strip()
    existente = fiscal.produto_por_nome(c, nome) if nome else None
    if existente and existente['area'] != PENDENTE:
        return {'area': existente['area'], 'motivo': 'como nas compras anteriores'}
    sid = None
    if q.get('fornecedor'):
        r = c.execute('SELECT id FROM suppliers WHERE name=? COLLATE NOCASE LIMIT 1', (q['fornecedor'],)).fetchone()
        sid = r[0] if r else None
    area, origem = fiscal.sugerir_area(c, nome, '', sid)
    motivos = {'aprendido': 'parecido com item que você classificou', 'nome': 'pelo nome',
               'fornecedor': 'pelo que esse fornecedor costuma vender'}
    return {'area': area, 'motivo': motivos.get(origem, '')}


# ---------------------------------------------------------------- gravação
@rota(POST, '/api/despesa')
def _despesa(c, o):
    return {'id': fiscal.salvar_despesa(c, o)}


@rota(POST, '/api/importar')
def _importar(c, o):
    return {'resultado': fiscal.importar_xml(c, base64.b64decode(o['data'], validate=True))}


@rota(POST, '/api/item')
def _item(c, o):
    """Renomear e/ou mudar a área padrão do item (vale para todas as compras sem exceção)."""
    pid = int(o['id'])
    pr = c.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
    if not pr:
        raise ValueError('Item não encontrado')
    if 'area' in o:
        if o['area'] not in banco.areas_validas():
            raise ValueError('Área inválida')
        origem = 'manual' if o['area'] != PENDENTE else 'pendente'
        mudou = o['area'] != pr['area']
        c.execute('UPDATE products SET area=?, origem=? WHERE id=?', (o['area'], origem, pid))
        if mudou:
            fiscal.recalcular_sub(c, pid)
        # exceções iguais ao novo padrão deixam de ser exceções
        c.execute('DELETE FROM item_area WHERE area=? AND item_id IN (SELECT id FROM items WHERE product_id=?)',
                  (o['area'], pid))
    termo_sub = None
    if 'sub' in o and o['sub'] != pr['sub']:
        fiscal.definir_sub(c, pid, o['sub'])
        if o['sub']:
            termo_sub = termo_sugerido(pr['name'])
    unidade = str(o.get('unidade') or '').strip().upper()
    if unidade and unidade != pr['unit']:
        if c.execute("SELECT 1 FROM items i JOIN purchases p ON p.id=i.purchase_id WHERE i.product_id=? AND p.source<>'Manual'",
                     (pid,)).fetchone():
            raise ValueError('A unidade deste item vem da nota fiscal e não pode ser trocada.')
        if c.execute('SELECT 1 FROM products WHERE name=? AND unit=? AND id<>?', (pr['name'], unidade, pid)).fetchone():
            raise ValueError(f'Já existe "{pr["name"]}" em {unidade}. Use "Juntar com outro item".')
        c.execute('UPDATE products SET unit=? WHERE id=?', (unidade, pid))
        c.execute('UPDATE items SET unit=? WHERE product_id=?', (unidade, pid))
        c.execute('UPDATE product_names SET unit=? WHERE product_id=?', (unidade, pid))
        pr = c.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone()
    if o.get('nome') and o['nome'].strip() != pr['name']:
        nome = o['nome'].strip()
        if c.execute('SELECT 1 FROM products WHERE name=? AND unit=? AND id<>?', (nome, pr['unit'], pid)).fetchone():
            raise ValueError('Já existe um item com esse nome. Use "Juntar com outro item".')
        c.execute('UPDATE products SET name=? WHERE id=?', (nome, pid))
        c.execute('INSERT OR IGNORE INTO product_names VALUES(?, ?, ?)', (fiscal.nome_norm(nome), pr['unit'], pid))
    r = {'ok': True}
    if 'area' in o and o['area'] != PENDENTE and mudou:
        r['termo'] = termo_sugerido(pr['name'])  # a tela oferece ensinar a regra ao programa
    if termo_sub:
        r['termo_sub'] = termo_sub
    return r


@rota(POST, '/api/regra-area')
def _regra_area(c, o):
    return fiscal.aprender_regra(c, o)


@rota(POST, '/api/cupom-ler')
def _cupom_ler(c, o):
    """Lê a página de um cupom de mercado (NFC-e). Não grava nada: só devolve os dados para conferência."""
    texto = o.get('texto')
    link = cupom.achar_link(texto)
    if link and 'Qtde' not in str(texto):   # colou só o link do QR code: lê a página
        texto = cupom.baixar(link)
    d = cupom.ler(texto)
    r = c.execute('SELECT id FROM purchases WHERE ref=?', (d['chave'],)).fetchone() if d['chave'] else None
    d['existente'] = r['id'] if r else None
    return d


@rota(POST, '/api/regra-sub')
def _regra_sub(c, o):
    return fiscal.aprender_regra_sub(c, o)


@rota(POST, '/api/regra-sub-excluir')
def _regra_sub_excluir(c, o):
    c.execute('DELETE FROM regras_sub WHERE termo=?', (str(o.get('termo') or ''),))


@rota(GET, '/api/regras-sub')
def _regras_sub(c, q):
    return [dict(r) for r in c.execute('SELECT termo, area, sub FROM regras_sub ORDER BY area, sub, termo')]


@rota(POST, '/api/regra-area-excluir')
def _regra_area_excluir(c, o):
    c.execute('DELETE FROM regras_area WHERE termo=?', (str(o.get('termo') or ''),))
    return {'ok': True}


@rota(GET, '/api/regras')
def _regras(c, q):
    return [dict(r) for r in c.execute('SELECT termo, area FROM regras_area ORDER BY area, termo')]


@rota(POST, '/api/juntar')
def _juntar(c, o):
    de, para = int(o['de']), int(o['para'])
    a = c.execute('SELECT * FROM products WHERE id=?', (de,)).fetchone()
    b = c.execute('SELECT * FROM products WHERE id=?', (para,)).fetchone()
    if not a or not b or de == para:
        raise ValueError('Escolha dois itens diferentes')
    if a['unit'] != b['unit']:
        raise ValueError(f'Unidades diferentes ({a["unit"]} e {b["unit"]}): as quantidades não podem ser somadas.')
    c.execute('''INSERT OR REPLACE INTO aliases SELECT DISTINCT p.supplier_id, i.code, i.description, i.unit, ?
                 FROM items i JOIN purchases p ON p.id=i.purchase_id WHERE i.product_id=?''', (para, de))
    c.execute('UPDATE aliases SET product_id=? WHERE product_id=?', (para, de))
    c.execute('UPDATE items SET product_id=? WHERE product_id=?', (para, de))
    c.execute('INSERT OR IGNORE INTO product_names SELECT norm, unit, ? FROM product_names WHERE product_id=?',
              (para, de))
    c.execute('DELETE FROM product_names WHERE product_id=?', (de,))
    c.execute('DELETE FROM products WHERE id=?', (de,))
    return {'ok': True}


@rota(POST, '/api/item-area')
def _item_area(c, o):
    fiscal.definir_area_item(c, int(o['id']), o.get('area'))
    return {'ok': True}


@rota(POST, '/api/abater')
def _abater(c, o):
    fiscal.abater(c, int(o['id']), int(o['item']) if o.get('item') else None, o.get('qtd'), o.get('valor'),
                  o.get('motivo'), o.get('day'))
    return {'ok': True}


@rota(POST, '/api/abater-desfazer')
def _abater_desfazer(c, o):
    fiscal.desfazer_abatimento(c, int(o['id']))
    return {'ok': True}


@rota(POST, '/api/nota-nova')
def _nota_nova(c, o):
    return {'id': fiscal.importar_como_nova(c, o['hash'])}


@rota(POST, '/api/excluir')
def _excluir(c, o):
    c.execute("UPDATE purchases SET status='excluded' WHERE id=? AND status='active'", (int(o['id']),))
    return {'ok': True}


@rota(POST, '/api/restaurar')
def _restaurar(c, o):
    c.execute("UPDATE purchases SET status='active' WHERE id=? AND status='excluded'", (int(o['id']),))
    return {'ok': True}


@rota(POST, '/api/nota-vista')
def _nota_vista(c, o):
    c.execute('UPDATE documents SET reviewed=1 WHERE hash=?', (o['hash'],))
    return {'ok': True}


@rota(POST, '/api/nota-substituir')
def _nota_substituir(c, o):
    return {'id': fiscal.substituir_manual(c, o['hash'])}


@rota(POST, '/api/anexar')
def _anexar(c, o):
    return {'id': fiscal.anexar(c, int(o['id']), o.get('nome'), base64.b64decode(o['data'], validate=True))}


@rota(POST, '/api/anexo-remover')
def _anexo_remover(c, o):
    c.execute('DELETE FROM anexos WHERE id=?', (int(o['id']),))
    return {'ok': True}


def abrir_pasta(o):
    pastas = {'notas': banco.NOTAS, 'comprovantes': banco.COMPROVANTES, 'backups': banco.BACKUPS}
    pasta = pastas.get(o.get('qual'))
    if not pasta:
        raise ValueError('Pasta inválida')
    if os.name != 'nt':
        raise ValueError(f'Abra a pasta manualmente: {pasta}')
    pasta.mkdir(parents=True, exist_ok=True)
    os.startfile(pasta)
    return {'ok': True}


# ---------------------------------------------------------------- rotas especiais (sem transação única)
def chave(o):
    k = fiscal.chave_nfe(o.get('key'))
    with banco.transacao() as c:
        r = fiscal.situacao_chave(c, k)
    if r['purchase'] or not (o.get('recuperar') or o.get('consultar')):
        return r
    if o.get('recuperar'):
        bruto = fiscal.resposta_salva(k)
    else:
        if o.get('combinado') is not True:
            raise ValueError('Marque que a consulta foi combinada com o RMS.')
        bruto = fiscal.consultar_sefaz(k)
    with banco.transacao() as c:
        return fiscal.importar_resposta(c, k, bruto)


ESPECIAIS = {
    '/api/chave': chave,
    '/api/importar-pasta': lambda o: fiscal.importar_pasta(),
    '/api/abrir-pasta': abrir_pasta,
    '/api/backup': lambda o: {'arquivo': banco.fazer_backup(agora_mesmo=True).name, 'quando': banco.ultimo_backup()},
}


# ---------------------------------------------------------------- servidor
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def enviar(self, corpo, status=200, tipo='application/json; charset=utf-8', extra=None):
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
        if self.headers.get('Host') not in HOSTS:
            raise PermissionError('Acesso permitido somente neste computador')
        if token and TOKEN not in (self.headers.get('X-Local-Token'), alternativo):
            raise PermissionError('Sessão expirada: atualize a página (F5)')

    def tratar(self, fn):
        try:
            fn()
        except fiscal.Duplicado as e:
            self.enviar({'error': str(e), 'duplicado': True}, 409)
        except PermissionError as e:
            self.enviar({'error': str(e)}, 403)
        except (ValueError, KeyError) as e:
            msg = str(e) if isinstance(e, ValueError) else f'Campo obrigatório faltando: {e}'
            self.enviar({'error': msg}, 400)
        except Exception as e:
            traceback.print_exc()
            self.enviar({'error': f'Erro inesperado: {e}'}, 500)

    def do_GET(self):
        def go():
            u = urlparse(self.path)
            if u.path == '/':
                self.verificar(token=False)
                html = (banco.ROOT / 'index.html').read_text(encoding='utf-8').replace('__TOKEN__', TOKEN)
                return self.enviar(html.encode(), tipo='text/html; charset=utf-8')
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            self.verificar(alternativo=q.get('t'))  # imagens e PDFs não enviam cabeçalho: token na URL
            if u.path == '/api/nota-xml':
                with banco.transacao() as c:
                    d = c.execute('SELECT ref, kind, xml FROM documents WHERE hash=?', (q.get('hash'),)).fetchone()
                if not d:
                    raise ValueError('Nota não encontrada')
                return self.enviar(bytes(d['xml']), tipo='application/xml; charset=utf-8')
            if u.path == '/api/anexo':
                with banco.transacao() as c:
                    a = c.execute('SELECT tipo, dados FROM anexos WHERE id=?', (int(q.get('id', 0)),)).fetchone()
                if not a:
                    raise ValueError('Comprovante não encontrado')
                return self.enviar(bytes(a['dados']), tipo=a['tipo'])
            if u.path == '/api/planilha':
                with banco.transacao() as c:
                    corpo = relatorios.planilha(c, q)
                return self.enviar(corpo, tipo='text/csv; charset=utf-8',
                                   extra={'Content-Disposition': 'attachment; filename="moinho-gastos.csv"'})
            fn = GET.get(u.path)
            if not fn:
                return self.enviar({'error': 'Não encontrado'}, 404)
            with banco.transacao() as c:
                r = fn(c, q)
            self.enviar(r)
        self.tratar(go)

    def do_POST(self):
        def go():
            self.verificar()
            n = int(self.headers.get('Content-Length', '0'))
            if n > 30_000_000:
                raise ValueError('Arquivo grande demais: envie em partes menores')
            o = json.loads(self.rfile.read(n) or b'{}')
            caminho = urlparse(self.path).path
            if caminho in ESPECIAIS:
                return self.enviar(ESPECIAIS[caminho](o))
            fn = POST.get(caminho)
            if not fn:
                return self.enviar({'error': 'Não encontrado'}, 404)
            with banco.transacao() as c:
                r = fn(c, o)
            self.enviar(r)
        self.tratar(go)


def backup_periodico():
    while True:
        try:
            banco.fazer_backup()
        except Exception as e:
            print('Aviso: backup automático falhou:', e)
        time.sleep(3600)


class Janela:
    """Funções que a tela chama dentro da janela do programa (window.pywebview.api)."""

    def __init__(self):
        self._window = None

    def salvar(self, nome, conteudo_b64):
        import webview
        tipo = getattr(getattr(webview, 'FileDialog', None), 'SAVE', None) or webview.SAVE_DIALOG
        escolhido = self._window.create_file_dialog(tipo, save_filename=Path(str(nome)).name)
        if not escolhido:
            return None
        destino = escolhido if isinstance(escolhido, str) else escolhido[0]
        Path(destino).write_bytes(base64.b64decode(conteudo_b64))
        return destino


def tem_janela():
    try:
        import webview  # noqa: F401
        return True
    except Exception:
        return False


def abrir_janela(endereco):
    """Usa o componente de janela do aplicativo, sem iniciar o navegador do usuário."""
    import webview
    api = Janela()
    api._window = webview.create_window(f'O Moinho | Gastos {VERSAO}', endereco, js_api=api,
                                       width=1360, height=880, min_size=(900, 600), text_select=True)
    webview.start()


def erro_inicializacao(erro):
    log = banco.DATA / 'programa.log'
    try:
        with log.open('a', encoding='utf-8') as arquivo:
            traceback.print_exception(erro, file=arquivo)
    except OSError:
        pass
    mensagem = (f'Não foi possível abrir O Moinho.\n\n{erro}\n\n'
                'Feche outras instâncias do programa e execute Iniciar.bat na pasta atual. '
                'Se a janela continuar sem abrir, confira o Microsoft Edge WebView2 Runtime.\n\n'
                f'Detalhes em {log}')
    if os.name == 'nt':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, mensagem, 'O Moinho | Inicialização', 0x10)
    else:
        print(mensagem, file=sys.stderr)


def registrar_em_arquivo():
    """Sem janela preta (pythonw), mensagens e erros vão para dados/programa.log."""
    if sys.stdout is None or sys.stderr is None:
        log = open(banco.DATA / 'programa.log', 'a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stderr = log


def pythonw():
    exe = Path(sys.executable)
    alt = exe.with_name('pythonw.exe')
    return alt if alt.exists() else exe


def criar_atalho():
    """Cria o atalho "O Moinho" na área de trabalho e no menu Iniciar (Windows)."""
    if os.name != 'nt':
        return print('O atalho só é criado no Windows.')
    if not tem_janela():
        return print('Atalho não criado: o componente de janela não foi instalado. Use o Iniciar.bat.')
    env = dict(os.environ, MOINHO_ALVO=str(pythonw()), MOINHO_ARGS=f'"{banco.ROOT / "app.py"}"',
               MOINHO_PASTA=str(banco.ROOT), MOINHO_ICONE=str(banco.ROOT / 'moinho.ico'))
    script = (
        "$w=New-Object -ComObject WScript.Shell;"
        "foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){"
        "if(-not $d){continue};$l=Join-Path $d 'O Moinho.lnk';$s=$w.CreateShortcut($l);"
        "$s.TargetPath=$env:MOINHO_ALVO;$s.Arguments=$env:MOINHO_ARGS;$s.WorkingDirectory=$env:MOINHO_PASTA;"
        "$s.IconLocation=$env:MOINHO_ICONE;$s.Description='O Moinho - Gestao de gastos';$s.Save()}")
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], env=env,
                       capture_output=True, text=True)
    print('Atalho "O Moinho" criado na área de trabalho.' if r.returncode == 0
          else 'Não foi possível criar o atalho: ' + (r.stderr or r.stdout).strip()[:300])


def iniciar_sem_janela_preta():
    """Usado pelo Iniciar.bat: abre o programa em segundo plano e fecha a janela preta."""
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    subprocess.Popen([str(pythonw()), str(banco.ROOT / 'app.py')], cwd=banco.ROOT, close_fds=True,
                     creationflags=flags)


def main():
    if '--atalho' in sys.argv:
        criar_atalho()
    if '--iniciar' in sys.argv and '--navegador' not in sys.argv and os.name == 'nt' and tem_janela():
        return iniciar_sem_janela_preta()
    if '--atalho' in sys.argv and '--iniciar' not in sys.argv:
        return
    registrar_em_arquivo()
    banco.preparar()
    banco.desbloquear_scripts()
    endereco = f'http://127.0.0.1:{PORTA}'
    try:
        servidor = ThreadingHTTPServer(('127.0.0.1', PORTA), Handler)
    except OSError as e:
        raise RuntimeError(f'Não foi possível usar a porta local {PORTA}. O Moinho já pode estar aberto.') from e
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    threading.Thread(target=backup_periodico, daemon=True).start()
    try:
        if '--navegador' in sys.argv:
            webbrowser.open(endereco)
            print(f'O Moinho | Gastos {VERSAO} rodando em {endereco}')
            print('Mantenha esta janela aberta enquanto usa o programa.')
            threading.Event().wait()
        else:
            abrir_janela(endereco)
    finally:
        servidor.shutdown()
        servidor.server_close()


if __name__ == '__main__':
    try:
        main()
    except Exception as erro:
        erro_inicializacao(erro)
        sys.exit(1)
