"""Cópias das notas e comprovantes em arquivos (dados/notas e dados/comprovantes)."""
from datetime import datetime
import re
from moinho.cadastro.classificador import nome_norm
from moinho.nucleo.config import COMPROVANTES, NOTAS


DIA = re.compile(r'^\d{4}-\d{2}-\d{2}$')


# ---------------------------------------------------------------- arquivos
def _seguro(texto, limite=60):
    return re.sub(r'[^A-Za-z0-9._-]+', '-', nome_norm(texto).replace(' ', '-'))[:limite].strip('-') or 'arquivo'


def _gravar(pasta, nome, dados):
    pasta.mkdir(parents=True, exist_ok=True)
    alvo = pasta / nome
    if alvo.exists():
        if alvo.read_bytes() == dados:
            return alvo
        alvo = pasta / f'{alvo.stem}-{datetime.now():%H%M%S%f}{alvo.suffix}'
    tmp = alvo.with_name(alvo.name + '.tmp')
    tmp.write_bytes(dados)
    tmp.replace(alvo)
    return alvo


def guardar_nota_arquivo(dia, ref, tipo, xml, digest):
    """Cópia do XML em dados/notas/AAAA-MM/, além da cópia dentro do banco."""
    if not xml:
        return None
    dia = str(dia or '')[:10]
    if not DIA.match(dia):      # nunca deixa o texto da nota virar caminho de pasta
        dia = 'sem-data'
    nome = f'{dia}_{_seguro(ref or digest[:16], 50)}_{_seguro(tipo, 30)}.xml'
    return _gravar(NOTAS / (dia[:7] if dia != 'sem-data' else dia), nome, bytes(xml))


def guardar_comprovante_arquivo(compra_id, nome, dados):
    """Cópia do comprovante em dados/comprovantes/AAAA-MM/ com nome seguro (nunca sai da pasta)."""
    base, _, ext = nome.rpartition('.')
    final = f'compra-{compra_id}_{_seguro(base or nome, 40)}.{_seguro(ext, 5) if base else "bin"}'
    return _gravar(COMPROVANTES / datetime.now().strftime('%Y-%m'), final, dados)
