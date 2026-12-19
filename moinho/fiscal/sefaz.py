"""Consulta por chave na SEFAZ (somente leitura, via script PowerShell)."""
from pathlib import Path
import json
import os
import re
import subprocess
import threading
from moinho.nucleo.banco import desbloquear
from moinho.nucleo.config import DATA, SCRIPTS


# ---------------------------------------------------------------- SEFAZ
def situacao_chave(c, chave):
    p = c.execute('SELECT id, source, status FROM purchases WHERE ref=?', (chave,)).fetchone()
    docs = [dict(r) for r in c.execute(
        'SELECT kind, day, supplier, total FROM documents WHERE ref=? ORDER BY rowid DESC', (chave,))]
    return {'key': chave, 'purchase': dict(p) if p else None, 'documents': docs}


_TRAVA_SEFAZ = threading.Lock()


def conferir_script(caminho):
    """Recusa script de versão antiga (ex.: copiado da 0.10 por cima). O antigo grava em scripts\\dados:
    a resposta some e a consulta não entra na conta do limite de 10 a cada 65 minutos."""
    try:
        texto = Path(caminho).read_text(encoding='utf-8-sig', errors='replace')
    except OSError as e:
        raise ValueError(f'Não achei o script {Path(caminho).name}: {e}') from e
    if 'MOINHO_DADOS' not in texto:
        raise ValueError(f'O script {Path(caminho).name} na pasta scripts é de uma versão antiga do programa. '
                         'Nenhuma consulta foi feita. Use os scripts que vêm com esta versão.')


def consultar_sefaz(chave):
    if os.name != 'nt':
        raise ValueError('A consulta à SEFAZ só funciona no Windows com o certificado instalado.')
    exe = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    if not _TRAVA_SEFAZ.acquire(blocking=False):
        raise ValueError('Já existe uma consulta em andamento. Aguarde.')
    try:
        conferir_script(SCRIPTS / 'Consultar-Chave.ps1')
        desbloquear(SCRIPTS / 'Consultar-Chave.ps1')   # zip baixado vem "bloqueado" pelo Windows
        try:
            out = subprocess.run(
                [str(exe), '-NoProfile', '-NonInteractive', '-File', str(SCRIPTS / 'Consultar-Chave.ps1'),
                 '-Chave', chave], capture_output=True, timeout=180, env={**os.environ, 'MOINHO_DADOS': str(DATA)},
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired:
            raise ValueError('A consulta demorou demais. Não repita agora; tente mais tarde.')
        if out.returncode:
            erro = out.stderr.decode('utf-8', 'replace').strip() or out.stdout.decode('utf-8', 'replace').strip()
            raise ValueError('Falha na consulta: ' + erro[:1500])
        meta = json.loads(out.stdout.decode('utf-8-sig').strip())
        nome = meta['file']
        if not re.fullmatch(r'chave-' + chave + r'-[0-9-]+\.xml', nome):
            raise ValueError('Resposta do script inválida')
        arquivo = DATA / 'respostas-sefaz' / nome
        if not arquivo.exists():
            raise ValueError('A SEFAZ respondeu, mas a resposta não ficou na pasta dados\\respostas-sefaz. '
                             'Não repita a consulta; confira a pasta scripts.')
        return arquivo.read_bytes()
    finally:
        _TRAVA_SEFAZ.release()


def resposta_salva(chave):
    pasta = DATA / 'respostas-sefaz'
    candidatos = sorted((p for p in pasta.glob('chave-' + chave + '-*.xml')
                         if re.fullmatch(r'chave-' + chave + r'-[0-9-]+\.xml', p.name)), reverse=True)
    if not candidatos:
        raise ValueError('Não há resposta salva para esta chave. Nenhuma consulta nova foi feita.')
    with candidatos[0].open('rb') as f:
        bruto = f.read(30_000_001)
    if len(bruto) > 30_000_000:
        raise ValueError('Resposta salva grande demais')
    return bruto
