"""Leitor mínimo de planilhas .xlsx (só a biblioteca padrão: zipfile + xml).

Devolve o valor guardado de cada célula (o resultado das fórmulas, como o Excel salvou).
Não executa fórmulas nem macros e não altera o arquivo.
"""
import re
import xml.etree.ElementTree as ET
import zipfile

N = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
MAX_ARQUIVO = 20 * 1024 * 1024        # planilha de caixa tem poucos KB; acima disto não é uma delas
MAX_PARTE = 50 * 1024 * 1024          # limite descompactado por parte (protege contra zip malformado)


class PlanilhaInvalida(ValueError):
    """O arquivo não é uma planilha .xlsx legível."""


def _ler_parte(z, nome):
    info = z.getinfo(nome)
    if info.file_size > MAX_PARTE:
        raise PlanilhaInvalida(f'parte grande demais dentro do arquivo ({nome})')
    return z.read(nome)


def _textos(z):
    if 'xl/sharedStrings.xml' not in z.namelist():
        return []
    raiz = ET.fromstring(_ler_parte(z, 'xl/sharedStrings.xml'))
    return [''.join(t.text or '' for t in si.iter(N + 't')) for si in raiz.iter(N + 'si')]


def _valor(c, textos):
    tipo, v = c.get('t'), c.find(N + 'v')
    if tipo == 'inlineStr':
        return ''.join(t.text or '' for t in c.iter(N + 't'))
    if v is None or v.text is None:
        return None
    if tipo == 's':
        i = int(v.text)
        return textos[i] if 0 <= i < len(textos) else None
    if tipo == 'e':      # erro do Excel (#REF!, #VALOR!...)
        return None
    return v.text


def ref(celula):
    """'AB12' -> ('AB', 12)."""
    m = re.fullmatch(r'([A-Z]{1,3})(\d+)', celula or '')
    return (m.group(1), int(m.group(2))) if m else (None, None)


def _abas(z):
    """[(nome da aba, parte do zip)] na ordem do livro."""
    livro = ET.fromstring(_ler_parte(z, 'xl/workbook.xml'))
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(_ler_parte(z, 'xl/_rels/workbook.xml.rels'))}
    for aba in livro.iter(N + 'sheet'):
        alvo = (rels.get(aba.get(R + 'id')) or '').lstrip('/')
        alvo = alvo if alvo.startswith('xl/') else 'xl/' + alvo
        if alvo in z.namelist():
            yield aba.get('name') or '', alvo


def partes(caminho):
    """{nome da aba: parte do zip em que ela está}."""
    with zipfile.ZipFile(caminho) as z:
        return dict(_abas(z))


def ler(caminho):
    """{nome da aba: {'A1': valor em texto, ...}} na ordem das abas."""
    try:
        with zipfile.ZipFile(caminho) as z:
            textos = _textos(z)
            abas = {}
            for nome, alvo in _abas(z):
                celulas = {}
                for c in ET.fromstring(_ler_parte(z, alvo)).iter(N + 'c'):
                    v = _valor(c, textos)
                    if v not in (None, ''):
                        celulas[c.get('r')] = v
                abas[nome] = celulas
            return abas
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError, OSError) as e:
        if isinstance(e, PlanilhaInvalida):
            raise
        raise PlanilhaInvalida(f'não foi possível ler a planilha ({e.__class__.__name__})') from None
