"""O Moinho | Gestão de gastos — programa local.

Abre em janela própria (pywebview). Primeira vez: Iniciar.bat (instala e cria o atalho).
Depois: atalho "O Moinho" na área de trabalho. Plano B: python app.py --navegador
Este arquivo só abre a janela e liga o servidor; a lógica fica no pacote moinho/.
"""
import base64
import os
import subprocess
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

from moinho import VERSAO
from moinho.boletos import enviar
from moinho.fiscal import fila
from moinho.nucleo import backup, banco, config
from moinho.servidor import PORTA, criar_servidor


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
    log = config.DATA / 'programa.log'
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
    banco.preparar()
    banco.desbloquear_scripts()
    if config.dentro_do_onedrive():
        print('Aviso: a pasta de dados está dentro do OneDrive. A sincronização pode corromper o banco; '
              f'mova a pasta {config.DATA} para fora do OneDrive.')
    endereco = f'http://127.0.0.1:{PORTA}'
    servidor = criar_servidor()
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
