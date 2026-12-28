"""Leitor mínimo de planilhas .xls (Excel 97-2003), o formato em que o Gourmet exporta o fechamento.

Só a biblioteca padrão. Devolve as linhas da primeira aba, com os valores guardados; não altera o arquivo.
O .xls é um arquivo com pastas dentro (OLE2); a parte "Workbook" traz registros: tipo, tamanho e dados.
"""
import struct

MAX_ARQUIVO = 20 * 1024 * 1024
ASSINATURA = bytes.fromhex('d0cf11e0a1b11ae1')
FIM = 0xFFFFFFF0          # daqui para cima são marcas de fim de corrente ou setor livre
SST, CONTINUE, BOF, EOF = 0x00FC, 0x003C, 0x0809, 0x000A
LABELSST, NUMBER, RK, MULRK, LABEL, FORMULA, STRING = 0x00FD, 0x0203, 0x027E, 0x00BD, 0x0204, 0x0006, 0x0207


class XlsInvalido(ValueError):
    """O arquivo não é um .xls legível."""


def _corrente(fat, inicio):
    """Números dos setores de uma corrente; recusa corrente em círculo."""
    lista, s = [], inicio
    while s < FIM:
        if s >= len(fat) or len(lista) > len(fat):
            raise XlsInvalido('arquivo estragado')
        lista.append(s)
        s = fat[s]
    return lista


def _workbook(d):
    """Conteúdo da parte Workbook."""
    if d[:8] != ASSINATURA or len(d) < 512:
        raise XlsInvalido('não é uma planilha .xls')
    setor, mini = 1 << struct.unpack_from('<H', d, 30)[0], 1 << struct.unpack_from('<H', d, 32)[0]
    if setor not in (512, 4096) or mini != 64:
        raise XlsInvalido('arquivo estragado')

    def ler(numeros):
        return b''.join(d[(s + 1) * setor:(s + 2) * setor] for s in numeros)
    difat, prox = list(struct.unpack_from('<109I', d, 76)), struct.unpack_from('<I', d, 68)[0]
    while prox < FIM and len(difat) < 100000:
        bloco = struct.unpack(f'<{setor // 4}I', ler([prox]))
        difat += bloco[:-1]
        prox = bloco[-1]
    fat = []
    for s in difat:
        if s < FIM:
            fat += struct.unpack(f'<{setor // 4}I', ler([s]))
    diretorio, partes = ler(_corrente(fat, struct.unpack_from('<I', d, 48)[0])), {}
    for i in range(0, len(diretorio) - 127, 128):
        e = diretorio[i:i + 128]
        nome = e[:max(0, struct.unpack_from('<H', e, 64)[0] - 2)].decode('utf-16le', 'replace')
        partes.setdefault('raiz' if e[66] == 5 else nome, struct.unpack_from('<II', e, 116))
    inicio, tamanho = partes.get('Workbook') or (None, None)
    if inicio is None:
        raise XlsInvalido('não é uma planilha do Excel 97 ou mais novo')
    if tamanho >= struct.unpack_from('<I', d, 56)[0]:
        return ler(_corrente(fat, inicio))[:tamanho]
    # planilha pequena: fica guardada em pedaços de 64 bytes dentro da parte raiz
    bruto = ler(_corrente(fat, struct.unpack_from('<I', d, 60)[0]))
    minifat = struct.unpack(f'<{len(bruto) // 4}I', bruto)
    pequenos = ler(_corrente(fat, partes['raiz'][0]))
    return b''.join(pequenos[s * mini:(s + 1) * mini] for s in _corrente(minifat, inicio))[:tamanho]


def _registros(w):
    p = 0
    while p + 4 <= len(w):
        tipo, n = struct.unpack_from('<HH', w, p)
        yield tipo, w[p + 4:p + 4 + n]
        p += 4 + n


class _Pedacos:
    """Lê a tabela de textos, que pode estar partida em vários registros. Quando o corte cai no meio das
    letras de um texto, o pedaço seguinte começa com 1 byte que diz de novo se cada letra ocupa 1 ou 2 bytes."""

    def __init__(self, pedacos):
        self.pedacos, self.i, self.p = pedacos, 0, 0

    def _proximo(self):
        self.i, self.p = self.i + 1, 0
        if self.i >= len(self.pedacos):
            raise XlsInvalido('arquivo estragado')

    def bytes(self, n):
        """n bytes seguidos, passando de um pedaço para o outro."""
        r = b''
        while len(r) < n:
            if self.p >= len(self.pedacos[self.i]):
                self._proximo()
            parte = self.pedacos[self.i][self.p:self.p + n - len(r)]
            self.p += len(parte)
            r += parte
        return r

    def letras(self, n, larga):
        """n letras (1 ou 2 bytes cada uma)."""
        r = ''
        while n:
            if self.p >= len(self.pedacos[self.i]):
                self._proximo()
                larga = self.bytes(1)[0] & 1
            cabem = min(n, (len(self.pedacos[self.i]) - self.p) // (2 if larga else 1))
            if not cabem:
                raise XlsInvalido('arquivo estragado')
            r += self.bytes(cabem * (2 if larga else 1)).decode('utf-16le' if larga else 'latin-1', 'replace')
            n -= cabem
        return r

    def texto(self):
        """Um texto da tabela, sem as formatações."""
        n, marcas = struct.unpack('<HB', self.bytes(3))
        formatos = struct.unpack('<H', self.bytes(2))[0] if marcas & 8 else 0
        extra = struct.unpack('<I', self.bytes(4))[0] if marcas & 4 else 0
        r = self.letras(n, marcas & 1)
        self.bytes(formatos * 4 + extra)
        return r


def _rk(n):
    """Número guardado em 4 bytes."""
    v = float(struct.unpack('<i', struct.pack('<I', n))[0] >> 2) if n & 2 else \
        struct.unpack('<d', b'\0\0\0\0' + struct.pack('<I', n & 0xFFFFFFFC))[0]
    return v / 100 if n & 1 else v


def _texto_curto(b):
    n, marcas = struct.unpack_from('<HB', b)
    return b[3:3 + n * 2].decode('utf-16le', 'replace') if marcas & 1 else b[3:3 + n].decode('latin-1')


def _textos(registros):
    """Tabela de textos do livro (registro SST e as suas continuações)."""
    for i, (tipo, b) in enumerate(registros):
        if tipo != SST:
            continue
        pedacos = [b]
        for t, mais in registros[i + 1:]:
            if t != CONTINUE:
                break
            pedacos.append(mais)
        leitor = _Pedacos(pedacos)
        total = struct.unpack('<II', leitor.bytes(8))[1]
        return [leitor.texto() for _ in range(total)]
    return []


def _celulas(registros, textos):
    """{(linha, coluna): valor} da primeira aba (o primeiro BOF é o do livro)."""
    cel, abas, formula = {}, 0, None
    for tipo, b in registros:
        if tipo == BOF:
            abas += 1
        elif tipo == EOF and abas > 1:
            break
        elif abas > 1 and tipo == STRING and formula:
            cel[formula] = _texto_curto(b)
        elif abas > 1 and tipo in (LABELSST, NUMBER, RK, MULRK, LABEL, FORMULA):
            lin, col = struct.unpack_from('<HH', b)
            formula = None
            if tipo == LABELSST:
                i = struct.unpack_from('<I', b, 6)[0]
                cel[lin, col] = textos[i] if i < len(textos) else ''
            elif tipo == NUMBER:
                cel[lin, col] = struct.unpack_from('<d', b, 6)[0]
            elif tipo == RK:
                cel[lin, col] = _rk(struct.unpack_from('<I', b, 6)[0])
            elif tipo == MULRK:
                for j in range((len(b) - 6) // 6):
                    cel[lin, col + j] = _rk(struct.unpack_from('<I', b, 6 + j * 6)[0])
            elif tipo == LABEL:
                cel[lin, col] = _texto_curto(b[6:])
            elif b[12:14] == b'\xff\xff':          # fórmula com resultado em texto: vem no registro seguinte
                formula = (lin, col)
            else:
                cel[lin, col] = struct.unpack_from('<d', b, 6)[0]
    return cel


def linhas(dados):
    """[[valores da linha 1], [valores da linha 2], ...]: textos e números, sem as células vazias."""
    if len(dados) > MAX_ARQUIVO:
        raise XlsInvalido('arquivo grande demais')
    try:
        registros = list(_registros(_workbook(dados)))
        cel = _celulas(registros, _textos(registros))
    except (struct.error, IndexError, MemoryError):
        raise XlsInvalido('arquivo estragado') from None
    r = {}
    for lin, col in sorted(cel):
        if cel[lin, col] != '':
            r.setdefault(lin, []).append(cel[lin, col])
    return [r.get(i, []) for i in range(max(r, default=-1) + 1)]
