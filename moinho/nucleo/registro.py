"""Registro de problemas em dados/programa.log (o programa roda sem janela preta)."""
from datetime import datetime
import traceback

from moinho.nucleo import config


def registrar(texto, erro=None):
    """Acrescenta uma linha (e o traceback do erro) ao log. Nunca levanta exceção."""
    try:
        config.DATA.mkdir(parents=True, exist_ok=True)
        with (config.DATA / 'programa.log').open('a', encoding='utf-8') as arquivo:
            print(f'{datetime.now():%Y-%m-%d %H:%M:%S} {texto}', file=arquivo)
            if erro is not None:
                traceback.print_exception(erro, file=arquivo)
    except OSError:
        pass
