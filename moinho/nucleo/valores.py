"""Conversões de valores: reais em centavos, números e datas."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


# ---------------------------------------------------------------- conversões
def dinheiro(v):
    """Reais -> centavos (inteiro). Aceita 12.5, '12.50' e '12,50'."""
    s = str(v if v not in (None, '') else 0).strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        return int((Decimal(s) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise ValueError(f'Valor inválido: {v}')


def numero(v, nome='Valor'):
    s = str(v if v not in (None, '') else '').strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(f'{nome} inválido: {v}')
    if not d.is_finite() or d < 0:
        raise ValueError(f'{nome} inválido: {v}')
    return d


def dia(v):
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ValueError('Data inválida')
