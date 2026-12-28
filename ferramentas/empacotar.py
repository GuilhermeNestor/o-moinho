"""Gera dist/O-Moinho-VERSAO.zip com o programa, SEM nenhum dado do usuário.

Fica de fora: a pasta dados/ (banco, backups, notas, config.json, certificado), .venv, .git, caches,
dist/ e qualquer arquivo .sqlite3, .pfx, .p12, .log ou config.json. Os testes entram no pacote.
Gera também dist/Ajudante-de-Impressao.zip, só com a pasta ajudante-impressao.
Uso: python ferramentas/empacotar.py [VERSAO]      (padrão: 0.11.0)
"""
from pathlib import Path
import sys
import zipfile

RAIZ = Path(__file__).resolve().parents[1]
VERSAO_PADRAO = '0.11.0'
PASTAS_FORA = {'dados', '.venv', 'venv', '.git', '__pycache__', 'dist', '.pytest_cache', '.claude',
               '.idea', '.vscode', '.mypy_cache', '.ruff_cache', 'node_modules'}
SUFIXOS_FORA = ('.sqlite3', '.sqlite3-wal', '.sqlite3-shm', '.db', '.pfx', '.p12', '.pem', '.key',
                '.log', '.pyc', '.tmp', '.zip')
NOMES_FORA = {'config.json', '.env', '.git'}


def incluir(relativo):
    """True se o arquivo (caminho relativo à raiz do programa) pode ir no pacote."""
    partes = relativo.parts
    if any(p in PASTAS_FORA for p in partes[:-1]):
        return False
    nome = partes[-1].lower()
    return nome not in NOMES_FORA and not nome.endswith(SUFIXOS_FORA)


def arquivos(raiz=RAIZ):
    """Caminhos relativos (em ordem) dos arquivos do programa que entram no pacote."""
    raiz = Path(raiz)
    return sorted(p.relative_to(raiz) for p in raiz.rglob('*') if p.is_file() and incluir(p.relative_to(raiz)))


def empacotar(versao=VERSAO_PADRAO, raiz=RAIZ, destino=None):
    """Cria o zip e devolve o caminho. O destino padrão é dist/O-Moinho-VERSAO.zip."""
    raiz = Path(raiz)
    destino = Path(destino or raiz / 'dist' / f'O-Moinho-{versao}.zip')
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, 'w', zipfile.ZIP_DEFLATED) as z:
        for rel in arquivos(raiz):
            z.write(raiz / rel, rel.as_posix())
    return destino


def empacotar_ajudante(raiz=RAIZ, destino=None):
    """Zip só com o ajudante de impressão, para levar ao computador do Gourmet."""
    pasta = Path(raiz) / 'ajudante-impressao'
    destino = Path(destino or Path(raiz) / 'dist' / 'Ajudante-de-Impressao.zip')
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, 'w', zipfile.ZIP_DEFLATED) as z:
        for rel in arquivos(pasta):
            z.write(pasta / rel, f'Ajudante de Impressao/{rel.as_posix()}')
    return destino


def main(argumentos=None):
    """Linha de comando."""
    argumentos = sys.argv[1:] if argumentos is None else argumentos
    if argumentos and argumentos[0].startswith('-'):
        print('Uso: python ferramentas/empacotar.py [versão]   (gera dist/O-Moinho-<versão>.zip sem a pasta dados)')
        return
    zip_gerado = empacotar(argumentos[0] if argumentos else VERSAO_PADRAO)
    print(f'Pacote criado: {zip_gerado}')
    print(f'Ajudante de impressão: {empacotar_ajudante()}')


if __name__ == '__main__':
    main()
