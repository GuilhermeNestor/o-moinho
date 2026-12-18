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


def consultar_sefaz(chave):
    if os.name != 'nt':
        raise ValueError('A consulta à SEFAZ só funciona no Windows com o certificado instalado.')
    exe = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    if not _TRAVA_SEFAZ.acquire(blocking=False):
        raise ValueError('Já existe uma consulta em andamento. Aguarde.')
    try:
        desbloquear(SCRIPTS / 'Consultar-Chave.ps1')   # zip baixado vem "bloqueado" pelo Windows
        try:
            out = subprocess.run(
                [str(exe), '-NoProfile', '-NonInteractive', '-File', str(SCRIPTS / 'Consultar-Chave.ps1'),
                 '-Chave', chave], capture_output=True, timeout=180,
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
        return (DATA / 'respostas-sefaz' / nome).read_bytes()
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
