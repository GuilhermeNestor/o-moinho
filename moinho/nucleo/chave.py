"""Chave de acesso da NF-e: formato e dígito verificador."""
import re


CHAVE_RX = re.compile(r'[0-9]{6}[A-Z0-9]{12}[0-9]{26}')  # aceita CNPJ com letras (NT 2025.001)


# ---------------------------------------------------------------- chave de acesso
def dv_chave(base43):
    """Dígito verificador (módulo 11) dos 43 primeiros caracteres da chave."""
    soma = sum((ord(ch) - 48) * (2 + i % 8) for i, ch in enumerate(reversed(base43)))
    r = 11 - soma % 11
    return 0 if r >= 10 else r


def chave_nfe(valor, modelos=('55',)):
    """Chave de 44 caracteres limpa e conferida; ValueError com explicação se estiver errada."""
    chave = re.sub(r'[\s./-]', '', str(valor or '')).upper()
    if not CHAVE_RX.fullmatch(chave) or chave[20:22] not in modelos:
        raise ValueError('Chave inválida: são 44 caracteres de uma NF-e (modelo 55). Confira no DANFE.')
    if dv_chave(chave[:43]) != int(chave[43]):
        raise ValueError('O último dígito da chave não confere. Confira se digitou certo.')
    return chave
