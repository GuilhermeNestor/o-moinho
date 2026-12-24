"""Altera a planilha de boletos (.xlsx/.xlsm) mexendo só nas células das duas tabelas de cada aba.

Só aceita o modelo com a tabela principal em A:F e a de pagos em J:O (cabeçalho na linha 2, boletos nas
linhas 3 a 300). Cores, fórmulas do topo, listas e macros ficam como estão: as outras partes do arquivo são
copiadas byte a byte. Aqui não se grava em disco; ``gerar`` devolve o arquivo novo.
"""
from datetime import date
import io
import re
from xml.sax.saxutils import escape
import zipfile

from moinho.vendas import xlsx
from moinho.vendas.caixa import norm

PRIMEIRA, ULTIMA = 3, 300
TABELAS = ('ABCDEF', 'JKLMNO')          # principal, pagos
CABECALHO = ('EMPRESA', 'PRODUTO', 'NOTA FISCAL', 'VALOR', 'VENCIMENTO', 'STATUS')
VAZIA = ('', '')
_LINHA = re.compile(r'<row\b([^>]*?)(?:/>|>(.*?)</row>)', re.S)
_CELULA = re.compile(r'<c\b([^>]*?)(?:/>|>(.*?)</c>)', re.S)


class ForaDoModelo(ValueError):
    """A aba não tem o formato que o programa sabe alterar."""


def texto(v):
    """Conteúdo de uma célula de texto (nunca vira fórmula)."""
    v = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(v or ''))
    return ('inlineStr', f'<is><t xml:space="preserve">{escape(v)}</t></is>') if v else VAZIA


def numero(v):
    """Conteúdo de uma célula numérica."""
    return '', f'<v>{v}</v>'


def data(d):
    """Data no número de série do Excel."""
    return numero((d - date(1899, 12, 30)).days)


def _atributo(attrs, nome):
    m = re.search(rf'(?:^|\s){nome}="([^"]*)"', attrs)
    return m.group(1) if m else ''


def _indice(col):
    n = 0
    for ch in col:
        n = n * 26 + ord(ch) - 64
    return n


class _Aba:
    """Uma aba aberta para alteração: ``tabelas[0]`` é a principal e ``tabelas[1]`` a de pagos.
    Cada linha é uma lista de seis conteúdos (tipo, xml); vazia quando os seis estão vazios."""

    def __init__(self, xml):
        ini, fim = xml.find('<sheetData>'), xml.find('</sheetData>')
        if ini < 0 or fim < 0:
            raise ForaDoModelo('a aba está vazia')
        self.antes, self.depois = xml[:ini + len('<sheetData>')], xml[fim:]
        self.linhas = {}
        for m in _LINHA.finditer(xml[ini + len('<sheetData>'):fim]):
            n = _atributo(m.group(1), 'r')
            if not n.isdigit():
                raise ForaDoModelo('as linhas da aba não têm número')
            self.linhas[int(n)] = (m.group(1), m.group(2) or '')
        self.celulas = {n: self._celulas(corpo) for n, (_, corpo) in self.linhas.items() if PRIMEIRA <= n <= ULTIMA}
        self.tabelas = [[self._conteudo(n, cols) for n in range(PRIMEIRA, ULTIMA + 1)] for cols in TABELAS]
        self.estilos = {col: _atributo(self.celulas.get(PRIMEIRA, {}).get(col, ('', ''))[0], 's')
                        for cols in TABELAS for col in cols}

    @staticmethod
    def _celulas(corpo):
        r = {}
        for m in _CELULA.finditer(corpo):
            col = xlsx.ref(_atributo(m.group(1), 'r'))[0]
            if not col:
                raise ForaDoModelo('há células sem endereço')
            r[col] = (m.group(1), m.group(2) or '')
        return r

    def _conteudo(self, n, cols):
        r = []
        for col in cols:
            attrs, corpo = self.celulas.get(n, {}).get(col, ('', ''))
            if '<f' in corpo:
                raise ForaDoModelo(f'há uma fórmula em {col}{n}, no lugar de um boleto')
            r.append((_atributo(attrs, 't'), corpo) if corpo else VAZIA)
        return r

    def linha(self, tabela, n):
        """O objeto da linha n (número do Excel) antes de qualquer mudança."""
        return self.tabelas[tabela][n - PRIMEIRA]

    def tirar(self, tabela, linha):
        """Remove a linha e sobe as de baixo, como a macro faz."""
        t = self.tabelas[tabela]
        t.pop(next(i for i, x in enumerate(t) if x is linha))
        t.append([VAZIA] * 6)

    def por(self, tabela, linha):
        """Coloca a linha no primeiro lugar vago."""
        t = self.tabelas[tabela]
        for i, x in enumerate(t):
            if all(v == VAZIA for v in x):
                t[i] = linha
                return
        raise ForaDoModelo('a tabela está cheia (300 linhas)')

    def xml(self):
        """O XML da aba com as tabelas atuais."""
        novo = []
        for n in sorted(set(self.linhas) | set(range(PRIMEIRA, ULTIMA + 1))):
            if not PRIMEIRA <= n <= ULTIMA:
                attrs, corpo = self.linhas[n]
                novo.append(f'<row{attrs}>{corpo}</row>')
                continue
            cel = dict(self.celulas.get(n, {}))
            for cols, tabela in zip(TABELAS, self.tabelas):
                for col, (tipo, corpo) in zip(cols, tabela[n - PRIMEIRA]):
                    estilo = _atributo(cel[col][0], 's') if col in cel else self.estilos[col]
                    extras = (f' s="{estilo}"' if estilo else '') + (f' t="{tipo}"' if tipo else '')
                    cel[col] = (f' r="{col}{n}"{extras}', corpo)
            attrs = re.sub(r'\s+spans="[^"]*"', '', self.linhas.get(n, (f' r="{n}"', ''))[0])
            novo.append(f'<row{attrs}>' + ''.join(
                f'<c{a}>{corpo}</c>' if corpo else f'<c{a}/>'
                for _, (a, corpo) in sorted(cel.items(), key=lambda x: _indice(x[0]))) + '</row>')
        return self.antes + ''.join(novo) + self.depois


class Livro:
    """A planilha em memória."""

    def __init__(self, bruto):
        self.bruto, self.abertas = bruto, {}
        self.valores = xlsx.ler(io.BytesIO(bruto))
        self.partes = xlsx.partes(io.BytesIO(bruto))

    def aba(self, nome):
        """A aba pronta para alterar; ForaDoModelo se ela não for do modelo."""
        if nome not in self.abertas:
            cel = self.valores.get(nome, {})
            for cols in TABELAS:
                if tuple(norm(cel.get(f'{c}2', '')) for c in cols) != CABECALHO:
                    raise ForaDoModelo(f'a aba "{nome}" não tem a tabela de pagos ao lado')
            with zipfile.ZipFile(io.BytesIO(self.bruto)) as z:
                self.abertas[nome] = _Aba(z.read(self.partes[nome]).decode('utf-8-sig'))
        return self.abertas[nome]

    def gerar(self):
        """Os bytes do arquivo novo, já conferidos."""
        trocas = {self.partes[n]: a.xml().encode() for n, a in self.abertas.items()}
        saida = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.bruto)) as z, zipfile.ZipFile(saida, 'w', zipfile.ZIP_DEFLATED) as novo:
            for info in z.infolist():
                corpo = trocas.get(info.filename)
                if corpo is None:
                    corpo = z.read(info)
                    if info.filename == 'xl/workbook.xml':
                        corpo = _recalcular(corpo.decode('utf-8-sig')).encode()
                novo.writestr(info, corpo)
        bruto = saida.getvalue()
        conferido = Livro(bruto)
        for nome, a in self.abertas.items():
            if conferido.aba(nome).tabelas != a.tabelas:
                raise ForaDoModelo('a conferência do arquivo novo falhou')
        if {n: v for n, v in conferido.valores.items() if n not in self.abertas} != {
                n: v for n, v in self.valores.items() if n not in self.abertas}:
            raise ForaDoModelo('a conferência das outras abas falhou')
        return bruto


def _recalcular(xml):
    """Pede ao Excel que refaça os totais ao abrir."""
    if 'fullCalcOnLoad=' in xml:
        return re.sub(r'fullCalcOnLoad="[^"]*"', 'fullCalcOnLoad="1"', xml)
    if '<calcPr' in xml:
        return xml.replace('<calcPr', '<calcPr fullCalcOnLoad="1"', 1)
    return re.sub(r'(</definedNames>|</sheets>)(?!.*</definedNames>)', r'\1<calcPr fullCalcOnLoad="1"/>', xml, count=1, flags=re.S)
