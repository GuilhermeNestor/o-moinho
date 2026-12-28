"""O Moinho | Gestão de gastos — programa local.

Abre em janela própria (pywebview). Primeira vez: Iniciar.bat (instala e cria o atalho).
Depois: atalho "O Moinho" na área de trabalho. Plano B: python app.py --navegador
Este arquivo só abre a janela e liga o servidor; a lógica fica no pacote moinho/.
"""
import base64
import ctypes
import os
import re
import subprocess
import sys
import threading
import traceback
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

TITULO = 'O Moinho | Inicialização'


# Estas três funções só usam a biblioteca padrão: precisam funcionar quando o programa não carrega.
def caixa(mensagem, tipo=0x10):
    """Caixa de mensagem do Windows; devolve o botão escolhido (6 = Sim). Fora do Windows, só escreve."""
    if os.name == 'nt':
        return ctypes.windll.user32.MessageBoxW(None, mensagem, TITULO, tipo)
    print(mensagem, file=sys.stderr)
    return 0


def gravar_log(erro):
    """Grava o erro em dados/programa.log e devolve o caminho do log."""
    pasta = Path(os.environ.get('MOINHO_DADOS') or Path(__file__).resolve().parent / 'dados')
    log = pasta / 'programa.log'
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        with log.open('a', encoding='utf-8') as arquivo:
            print(f'{datetime.now():%Y-%m-%d %H:%M:%S} Erro ao abrir', file=arquivo)
            traceback.print_exception(erro, file=arquivo)
    except OSError:
        pass
    return log


def falha_na_importacao(erro):
    """config.json errado ou parte do programa faltando: com pythonw, sem isto não apareceria nada."""
    log = gravar_log(erro)
    if isinstance(erro, ImportError):
        texto = (f'Falta uma parte do programa ({erro}).\nExecute o Iniciar.bat na pasta do programa; se não '
                 'resolver, baixe o programa de novo. Os seus dados ficam na pasta dados.')
    else:
        texto = str(erro)
    caixa(f'Não foi possível abrir O Moinho.\n\n{texto}\n\nDetalhes em {log}')


try:
    from moinho import VERSAO
    from moinho.boletos import enviar
    from moinho.cadastro.separacao import separar_pendentes
    from moinho.fiscal import fila
    from moinho.nucleo import backup, banco, config
    from moinho.servidor import PORTA, criar_servidor
except (Exception, SystemExit) as erro_de_carga:  # pylint: disable=broad-exception-caught
    if __name__ != '__main__':
        raise
    falha_na_importacao(erro_de_carga)
    sys.exit(1)


class Janela:
    """Funções que a tela chama dentro da janela do programa (window.pywebview.api)."""

    def __init__(self):
        self._window = None

    def salvar(self, nome, conteudo_b64):
        """Pergunta onde salvar e grava o arquivo (conteúdo em base64); devolve o destino ou None."""
        import webview
        tipo = getattr(getattr(webview, 'FileDialog', None), 'SAVE', None) or webview.SAVE_DIALOG
        escolhido = self._window.create_file_dialog(tipo, save_filename=Path(str(nome)).name)
        if not escolhido:
            return None
        destino = escolhido if isinstance(escolhido, str) else escolhido[0]
        Path(destino).write_bytes(base64.b64decode(conteudo_b64))
        return destino


def tem_janela():
    """True se o componente de janela (pywebview) está instalado."""
    try:
        import webview  # noqa: F401  pylint: disable=unused-import
        return True
    except Exception:  # pylint: disable=broad-exception-caught
        return False


def abrir_janela(endereco):
    """Usa o componente de janela do aplicativo, sem iniciar o navegador do usuário."""
    import webview
    api = Janela()
    api._window = webview.create_window(  # pylint: disable=protected-access
        f'O Moinho | Gastos {VERSAO}', endereco, js_api=api,
                                       width=1360, height=880, min_size=(900, 600), text_select=True)
    # fora do modo privado: o rascunho e os cupons em espera (localStorage) ficam para a próxima abertura
    webview.start(private_mode=False, storage_path=str(config.DATA / 'janela'))


def erro_inicializacao(erro):
    """Grava o erro em dados/programa.log e mostra uma mensagem ao usuário."""
    log = gravar_log(erro)
    dica = '' if isinstance(erro, banco.BancoErro) else (
        '\n\nFeche outras instâncias do programa e execute Iniciar.bat na pasta atual. '
        'Se a janela continuar sem abrir, confira o Microsoft Edge WebView2 Runtime.')
    caixa(f'Não foi possível abrir O Moinho.\n\n{erro}{dica}\n\nDetalhes em {log}')


def ja_e_o_moinho():
    """Quem está na porta é o próprio O Moinho?"""
    try:
        sem_proxy = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with sem_proxy.open(f'http://127.0.0.1:{PORTA}/', timeout=3) as resposta:
            return b'<title>O Moinho' in resposta.read(2000)
    except OSError:
        return False


def trazer_para_frente():
    """Põe na frente a janela do programa que já está aberto; False se não achar."""
    if os.name != 'nt':
        return False
    usuario, achadas = ctypes.windll.user32, []
    tipo = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def ver(janela, _):
        buf = ctypes.create_unicode_buffer(200)
        usuario.GetWindowTextW(ctypes.c_void_p(janela), buf, 200)
        if re.fullmatch(r'O Moinho \| Gastos [\d.]+', buf.value):
            achadas.append(janela)
        return True
    usuario.EnumWindows(tipo(ver), None)
    if not achadas:
        return False
    janela = ctypes.c_void_p(achadas[0])
    if usuario.IsIconic(janela):
        usuario.ShowWindow(janela, 9)       # 9 = restaurar a janela minimizada
    usuario.SetForegroundWindow(janela)
    return True


def preparar_banco():
    """Prepara o banco. Sumido ou estragado com cópias guardadas: pergunta antes de restaurar.
    Devolve False se a pessoa preferir não abrir."""
    try:
        banco.preparar()
        return True
    except banco.BancoEstragado as e:
        gravar_log(e)
        if not e.copia:
            caixa(f'{e}\n\nNenhum backup está em condições de ser restaurado. Nada foi alterado. '
                  f'Peça ajuda e não apague a pasta {config.DATA}.')
            return False
        feito = datetime.fromtimestamp(e.copia.stat().st_mtime)
        sim = caixa(f'{e}\n\nRestaurar o último backup bom, de {feito:%d/%m/%Y às %H:%M}?\n'
                    'O que foi lançado depois dessa data não volta. O arquivo atual fica guardado.',
                    0x4 | 0x30 | 0x100) == 6        # Sim/Não, com "Não" já marcado
        if not sim:
            return False
        banco.recuperar_banco(e.copia)
        banco.preparar()
        with banco.transacao() as c:
            banco.acertar_depois_de_restaurar(c)
        return True


def registrar_em_arquivo():
    """Sem janela preta (pythonw), mensagens e erros vão para dados/programa.log."""
    if sys.stdout is None or sys.stderr is None:
        log = open(config.DATA / 'programa.log', 'a', encoding='utf-8', buffering=1)  # pylint: disable=consider-using-with
        sys.stdout = sys.stderr = log


def pythonw():
    """Python sem janela preta (pythonw.exe), se existir."""
    exe = Path(sys.executable)
    alt = exe.with_name('pythonw.exe')
    return alt if alt.exists() else exe


def criar_atalho():
    """Cria o atalho "O Moinho" na área de trabalho e no menu Iniciar (Windows)."""
    if os.name != 'nt':
        print('O atalho só é criado no Windows.')
        return
    if not tem_janela():
        print('Atalho não criado: o componente de janela não foi instalado. Use o Iniciar.bat.')
        return
    env = dict(os.environ, MOINHO_ALVO=str(pythonw()), MOINHO_ARGS=f'"{config.ROOT / "app.py"}"',
               MOINHO_PASTA=str(config.ROOT), MOINHO_ICONE=str(config.ROOT / 'moinho.ico'))
    script = (
        "$w=New-Object -ComObject WScript.Shell;"
        "foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){"
        "if(-not $d){continue};$l=Join-Path $d 'O Moinho.lnk';$s=$w.CreateShortcut($l);"
        "$s.TargetPath=$env:MOINHO_ALVO;$s.Arguments=$env:MOINHO_ARGS;$s.WorkingDirectory=$env:MOINHO_PASTA;"
        "$s.IconLocation=$env:MOINHO_ICONE;$s.Description='O Moinho - Gestao de gastos';$s.Save()}")
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], env=env,
                       capture_output=True, text=True, check=False)
    print('Atalho "O Moinho" criado na área de trabalho.' if r.returncode == 0
          else 'Não foi possível criar o atalho: ' + (r.stderr or r.stdout).strip()[:300])


def iniciar_sem_janela_preta():
    """Usado pelo Iniciar.bat: abre o programa em segundo plano e fecha a janela preta."""
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    subprocess.Popen([str(pythonw()), str(config.ROOT / 'app.py')], cwd=config.ROOT, close_fds=True,  # pylint: disable=consider-using-with
                     creationflags=flags)


def main():
    """Prepara o banco, liga o servidor e abre a janela (ou o navegador com --navegador)."""
    if '--atalho' in sys.argv:
        criar_atalho()
    if '--iniciar' in sys.argv and '--navegador' not in sys.argv and os.name == 'nt' and tem_janela():
        iniciar_sem_janela_preta()
        return
    if '--atalho' in sys.argv and '--iniciar' not in sys.argv:
        return
    registrar_em_arquivo()
    try:
        servidor = criar_servidor()     # a porta primeiro: a segunda cópia não mexe no banco
    except RuntimeError:
        if not ja_e_o_moinho():
            raise
        if not trazer_para_frente():
            caixa('O Moinho já está aberto.', 0x40)
        return
    try:
        abrir = preparar_banco()
    except BaseException:
        servidor.server_close()
        raise
    if not abrir:
        servidor.server_close()
        return
    with banco.transacao() as c:        # separa o que ficou sem análise (não mexe nas correções)
        separar_pendentes(c)
    banco.desbloquear_scripts()
    if config.dentro_do_onedrive():
        print('Aviso: a pasta de dados está dentro do OneDrive. A sincronização pode corromper o banco; '
              f'mova a pasta {config.DATA} para fora do OneDrive.')
    endereco = f'http://127.0.0.1:{PORTA}'
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    threading.Thread(target=backup.backup_periodico, daemon=True).start()
    threading.Thread(target=fila.iniciar, daemon=True).start()   # fila da SEFAZ retoma sozinha
    enviar.iniciar()            # leva boletos e pagamentos para a planilha do financeiro
    try:
        if '--navegador' in sys.argv:
            webbrowser.open(endereco)
            print(f'O Moinho | Gastos {VERSAO} rodando em {endereco}')
            print('Mantenha esta janela aberta enquanto usa o programa.')
            threading.Event().wait()
        else:
            abrir_janela(endereco)
    finally:
        fila.parar()
        enviar.parar()
        backup.finalizar()      # não perde a última mudança se o backup ainda estava esperando
        servidor.shutdown()
        servidor.server_close()


if __name__ == '__main__':
    try:
        main()
    except Exception as erro:  # pylint: disable=broad-exception-caught
        erro_inicializacao(erro)
        sys.exit(1)
