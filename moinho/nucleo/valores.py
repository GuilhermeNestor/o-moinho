"""Conversões de valores: reais em centavos, números e datas."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


# ---------------------------------------------------------------- conversões
LIMITE_REAIS = Decimal(10) ** 12      # acima disto é erro de digitação


def dinheiro(v):
    """Reais -> centavos (inteiro). Aceita 12.5, '12.50' e '12,50'."""
    s = str(v if v not in (None, '') else 0).strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        d = Decimal(s)
        if not d.is_finite() or abs(d) > LIMITE_REAIS:
            raise ValueError
        return int((d * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        raise ValueError(f'Valor inválido: {v}') from None


def numero(v, nome='Valor'):
    """Número não negativo (Decimal). Aceita '1,5' e '1.5'; ValueError se for inválido."""
    s = str(v if v not in (None, '') else '').strip()
    if ',' in s:
        s = s.replace('.', '').replace(',', '.')
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(f'{nome} inválido: {v}') from None
    if not d.is_finite() or d < 0 or d > LIMITE_REAIS:
        raise ValueError(f'{nome} inválido: {v}')
    return d


def dia(v):
    """Data AAAA-MM-DD; ValueError('Data inválida') se não for uma data real."""
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ValueError('Data inválida') from None
