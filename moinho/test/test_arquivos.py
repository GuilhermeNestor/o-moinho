"""Testes das cópias de notas e comprovantes: nomes maliciosos e caminhos fora da pasta."""
# pylint: disable=missing-function-docstring,redefined-outer-name
from pathlib import Path

import pytest

from moinho.nucleo import arquivos


@pytest.fixture
def pastas(tmp_path, monkeypatch):
    monkeypatch.setattr(arquivos, 'NOTAS', tmp_path / 'notas')
    monkeypatch.setattr(arquivos, 'COMPROVANTES', tmp_path / 'comprovantes')
    return tmp_path


def _dentro(arquivo, pasta):
    return Path(pasta).resolve() in Path(arquivo).resolve().parents


@pytest.mark.parametrize('nome', ['../../../Windows/system32/x.exe', '..\\..\\evil.pdf', '/etc/passwd', 'C:\\x\\y.jpg',
                                  'a/b/c.png', 'nul', 'con.txt', '', '.', '...', 'foto\x00.jpg', 'é ç ã.pdf', 'a' * 500 + '.pdf'])
def test_comprovante_sempre_fica_dentro_da_pasta(pastas, nome):
    alvo = arquivos.guardar_comprovante_arquivo(7, nome, b'dados')
    assert _dentro(alvo, pastas / 'comprovantes') and alvo.read_bytes() == b'dados'
    assert alvo.name.startswith('compra-7_') and len(alvo.name) < 80


def test_comprovante_repetido_nao_duplica_e_diferente_nao_sobrescreve(pastas):
    a = arquivos.guardar_comprovante_arquivo(1, 'nota.pdf', b'um')
    assert arquivos.guardar_comprovante_arquivo(1, 'nota.pdf', b'um') == a
    b = arquivos.guardar_comprovante_arquivo(1, 'nota.pdf', b'dois')
    assert b != a and a.read_bytes() == b'um' and b.read_bytes() == b'dois'
    assert not list((pastas / 'comprovantes').rglob('*.tmp'))


@pytest.mark.parametrize('dia', ['../../x', '..\\..\\y', '/abs', 'C:\\w', '2026-12-0', None, ''])
def test_nota_com_dia_malicioso_vai_para_sem_data(pastas, dia):
    alvo = arquivos.guardar_nota_arquivo(dia, 'ref/../..\\x', 'tipo/../a', b'<xml/>', 'abcdef' * 10)
    assert _dentro(alvo, pastas / 'notas') and alvo.parent.name == 'sem-data'


def test_nota_normal_vai_para_a_pasta_do_mes(pastas):
    alvo = arquivos.guardar_nota_arquivo('2026-12-01', '4126' * 11, 'nota fiscal', b'<xml/>', 'abc')
    assert alvo.parent.name == '2026-12' and alvo.name.startswith('2026-12-01_') and alvo.suffix == '.xml'


def test_nota_sem_xml_nao_grava(pastas):
    assert arquivos.guardar_nota_arquivo('2026-12-01', 'x', 'y', b'', 'abc') is None
    assert arquivos.guardar_nota_arquivo('2026-12-01', 'x', 'y', None, 'abc') is None
    assert not (pastas / 'notas').exists()
