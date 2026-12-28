"""Tira o texto do que o Gourmet mandou para a impressora térmica (comandos ESC/POS, usados por quase todas: Elgin, Epson, Bematech...).

O ajudante de impressão guarda o trabalho como ele saiu. Aqui os comandos (negrito, corte, avanço, gaveta...)
são descartados e sobra o texto. Se o relatório foi mandado como desenho, não há texto: `imagem` vem True.
"""
MAX_ARQUIVO = 20 * 1024 * 1024
ESC, GS, FS, DLE = 0x1B, 0x1D, 0x1C, 0x10
# quantos bytes vêm depois de cada comando de tamanho fixo
FIXOS = {ESC: {'@': 0, '!': 1, ' ': 1, '$': 2, '%': 1, '-': 1, '2': 0, '3': 1, '=': 1, '?': 1, 'E': 1, 'G': 1, 'J': 1,
               'K': 1, 'L': 0, 'M': 1, 'R': 1, 'S': 0, 'T': 1, 'V': 1, 'W': 8, '\\': 2, 'a': 1, 'c': 2, 'd': 1, 'e': 1,
               'i': 0, 'm': 0, 'p': 3, 'r': 1, 't': 1, 'u': 1, 'v': 0, '{': 1},
         GS: {'!': 1, '$': 2, '/': 1, ':': 0, 'B': 1, 'H': 1, 'I': 1, 'L': 2, 'P': 2, 'W': 2, '\\': 2, '^': 3, 'a': 1,
              'b': 1, 'f': 1, 'h': 1, 'r': 1, 'w': 1},
         FS: {'.': 0, '&': 0, '!': 1, 'C': 1, '-': 1, 'S': 2, 'W': 1, 'p': 2},
         DLE: {'\x04': 1, '\x05': 1, '\x14': 3}}
LETRAS = ('cp860', 'cp850', 'cp1252', 'utf-8')
PALAVRAS = ('Código', 'Descrição', 'Usuário', 'Histórico', 'Saída', 'Cartão', 'Diferença', 'Médio', 'CRÉDITO', 'DÉBITO')


def _par(d, i):
    return d[i] + 256 * d[i + 1]


def _ate_zero(d, i):
    fim = d.find(b'\0', i)
    return len(d) if fim < 0 else fim + 1


def _variavel(d, i):
    """(onde termina o comando que começa em i, se ele é desenho) para os comandos de tamanho variável."""
    tipo, letra, p = d[i], chr(d[i + 1]), i + 2
    if letra == '(':                                      # ESC ( / GS ( / FS (: letra, tamanho e dados
        return p + 3 + _par(d, p + 1), tipo == GS and d[p] == 0x4C
    if tipo == ESC and letra == '*':                      # desenho por linhas
        return p + 3 + _par(d, p + 1) * (3 if d[p] in (32, 33) else 1), True
    if tipo == ESC and letra == 'D':                      # paradas de tabulação
        return _ate_zero(d, p), False
    if tipo == GS and letra == 'V':                       # corte do papel
        return p + (2 if d[p] in (65, 66, 97, 98, 103, 104) else 1), False
    if tipo == GS and letra == 'v':                       # desenho inteiro
        return p + 6 + _par(d, p + 2) * _par(d, p + 4), True
    if tipo == GS and letra == '8':
        return p + 5 + int.from_bytes(d[p + 1:p + 5], 'little'), True
    if tipo == GS and letra == '*':
        return p + 2 + d[p] * d[p + 1] * 8, False
    if tipo == GS and letra == 'k':                       # código de barras
        return (p + 2 + d[p + 1] if d[p] > 6 else _ate_zero(d, p + 1)), False
    return p, False


def _sem_comandos(d):
    saida, i, imagem = bytearray(), 0, False
    while i < len(d):
        b = d[i]
        if b in FIXOS and i + 1 < len(d):
            n = FIXOS[b].get(chr(d[i + 1]))
            try:
                fim, desenho = (i + 2 + n, False) if n is not None else _variavel(d, i)
            except IndexError:                            # o trabalho acabou no meio de um comando
                break
            if d[i + 1] in b'$\\' and b in (ESC, GS):      # andou para o lado: no texto é um espaço
                saida.append(0x20)
            i, imagem = max(fim, i + 1), imagem or desenho
            continue
        if b in (0x0A, 0x0C, 0x0D) or b >= 0x20:
            saida.append(0x0A if b == 0x0C else b)
        elif b == 0x09:
            saida.append(0x20)
        i += 1
    return bytes(saida), imagem


def _letras(b):
    """Escolhe a tabela de acentos em que as palavras do relatório aparecem certas."""
    if b[:2] == b'\xff\xfe':
        return b.decode('utf-16', 'replace')
    textos = [b.decode(t, 'replace') for t in LETRAS]
    return max(textos, key=lambda t: sum(p in t for p in PALAVRAS))


def texto(dados):
    """(texto do trabalho de impressão, True se veio algum desenho)."""
    if dados[:2] == b'\xff\xfe':
        return _letras(dados).replace('\r\n', '\n').replace('\r', '\n'), False
    limpo, imagem = _sem_comandos(dados)
    return _letras(limpo).replace('\r\n', '\n').replace('\r', '\n'), imagem
