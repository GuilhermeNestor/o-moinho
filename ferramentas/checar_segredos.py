"""Bloqueia commits com dados da empresa (usado pelo pre-commit).

Recusa arquivos que contenham:
- o CNPJ ou a impressão digital do certificado de dados/config.json (se existir neste computador);
- qualquer CNPJ numérico válido fora da lista de CNPJs fictícios dos testes;
- qualquer sequência de 40 caracteres hexadecimais (formato de impressão digital de certificado).
Uso: python ferramentas/checar_segredos.py ARQUIVO...
"""
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
# CNPJs fictícios/públicos usados em testes e exemplos
PERMITIDOS = {'11222333000181', '11222333000262', '76430438011297', '12345678000195'}
CNPJ_RX = re.compile(r'(?<![0-9A-Za-z])(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})(?![0-9A-Za-z])')
DIGITAL_RX = re.compile(r'(?<![0-9A-Fa-f])[0-9A-Fa-f]{40}(?![0-9A-Fa-f])')


def cnpj_valido(numeros):
    """Confere os dois dígitos verificadores de um CNPJ só com números."""
    if len(numeros) != 14 or len(set(numeros)) == 1:
        return False
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        soma = sum(int(d) * p for d, p in zip(numeros[:tamanho], pesos))
        dv = 0 if soma % 11 < 2 else 11 - soma % 11
        if int(numeros[tamanho]) != dv:
            return False
    return True


def segredos_locais():
    """CNPJ e impressão digital do config.json deste computador (nunca vão para o repositório)."""
    cfg = RAIZ / 'dados' / 'config.json'
    if not cfg.exists():
        return set()
    try:
        d = json.loads(cfg.read_text(encoding='utf-8-sig'))
    except ValueError:
        return set()
    valores = {re.sub(r'[^0-9A-Za-z]', '', str(d.get('cnpj', ''))).upper(),
               re.sub(r'\s', '', str(d.get('certificado_impressao_digital', ''))).upper()}
    return {v for v in valores if len(v) >= 8}


def problemas(caminho, locais):
    """Lista de problemas encontrados num arquivo."""
    try:
        texto = Path(caminho).read_text(encoding='utf-8')
    except (UnicodeDecodeError, OSError):
        return []
    achados = []
    compacto = re.sub(r'[^0-9A-Za-z]', '', texto).upper()
    for s in locais:
        if s in compacto:
            achados.append('contém o CNPJ ou o certificado de dados/config.json')
    for m in CNPJ_RX.finditer(texto):
        n = re.sub(r'\D', '', m.group(1))
        if n not in PERMITIDOS and cnpj_valido(n):
            achados.append(f'CNPJ real? {m.group(1)} (use um CNPJ fictício da lista PERMITIDOS)')
    for m in DIGITAL_RX.finditer(texto):
        linha = texto[texto.rfind('\n', 0, m.start()) + 1:texto.find('\n', m.end())]
        if 'qrcode?p=' in linha:   # hash público do QR Code da NFC-e, não é certificado
            continue
        achados.append(f'possível impressão digital de certificado: {m.group(0)[:6]}...')
    return achados


def main(arquivos):
    """Devolve 1 (bloqueia o commit) se algum arquivo tiver dado sensível."""
    locais = segredos_locais()
    erro = 0
    for a in arquivos:
        if Path(a).resolve() == Path(__file__).resolve():
            continue
        for p in problemas(a, locais):
            print(f'{a}: {p}')
            erro = 1
    return erro


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
