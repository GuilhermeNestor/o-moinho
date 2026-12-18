"""Testes da configuração: config.json errado, sem CNPJ, pasta de dados e OneDrive."""
# pylint: disable=missing-function-docstring
import json

import pytest

from moinho.nucleo import config


def _gravar(pasta, conteudo):
    arquivo = pasta / 'config.json'
    arquivo.write_text(conteudo if isinstance(conteudo, str) else json.dumps(conteudo), encoding='utf-8')
    return arquivo


def test_erro_de_digitacao_da_mensagem_clara(tmp_path):
    arquivo = _gravar(tmp_path, '{"empresa": "X", "cnpj": "123",}')
    with pytest.raises(config.ConfigErro) as e:
        config.carregar_config(arquivo)
    assert 'erro de digitação' in str(e.value) and str(arquivo) in str(e.value)


def test_config_que_nao_e_objeto(tmp_path):
    with pytest.raises(config.ConfigErro, match='objeto'):
        config.carregar_config(_gravar(tmp_path, '[1, 2]'))


def test_arquivo_vazio_ou_lixo(tmp_path):
    for texto in ('', 'isso não é json', '\x00\x01'):
        with pytest.raises(config.ConfigErro):
            config.carregar_config(_gravar(tmp_path, texto))


@pytest.mark.parametrize('chave,valor', [('porta', 'abc'), ('porta', 80), ('porta', 70000), ('porta', None),
                                          ('backups_guardados', 0), ('backups_guardados', 'muitos')])
def test_numeros_invalidos(tmp_path, chave, valor):
    with pytest.raises(config.ConfigErro, match=chave):
        config.carregar_config(_gravar(tmp_path, {chave: valor}))


def test_porta_em_texto_vira_numero(tmp_path):
    assert config.carregar_config(_gravar(tmp_path, {'porta': '9000'}))['porta'] == 9000


def test_sem_cnpj_o_programa_abre_e_a_mensagem_e_clara(tmp_path):
    cfg = config.carregar_config(_gravar(tmp_path, {'empresa': 'EMPRESA TESTE'}))
    assert cfg['cnpj'] == '' and cfg['certificado_impressao_digital'] == ''
    with pytest.raises(ValueError, match='cnpj'):
        config.exigir_cnpj(cfg)
    with pytest.raises(ValueError, match='certificado_impressao_digital'):
        config.exigir_certificado(cfg)


def test_cnpj_e_limpo_e_valores_nulos_viram_vazio(tmp_path):
    cfg = config.carregar_config(_gravar(tmp_path, {'cnpj': '11.222.333/0001-81', 'empresa': None}))
    assert cfg['cnpj'] == '11222333000181' and cfg['empresa'] == ''
    assert config.exigir_cnpj(cfg) == '11222333000181'


def test_config_inexistente_e_criado_com_o_padrao(tmp_path):
    arquivo = tmp_path / 'novo' / 'config.json'
    cfg = config.carregar_config(arquivo)
    assert arquivo.exists() and cfg['porta'] == 8765 and cfg['cnpj'] == ''
    assert config.carregar_config(tmp_path / 'outro.json', criar=False)['porta'] == 8765
    assert not (tmp_path / 'outro.json').exists()


def test_codigo_nao_tem_cnpj_nem_certificado_fixo():
    assert config.PADRAO['cnpj'] == '' and config.PADRAO['certificado_impressao_digital'] == ''


def test_pasta_de_dados_vem_de_moinho_dados():
    """O conftest aponta MOINHO_DADOS para uma pasta temporária: nunca a pasta real."""
    assert config.DATA != config.ROOT / 'dados'
    assert config.DB.parent == config.DATA and config.CONFIG.parent == config.DATA


def test_onedrive_pelo_caminho(tmp_path):
    assert config.dentro_do_onedrive(tmp_path / 'Dados') is False
    assert config.dentro_do_onedrive(tmp_path / 'OneDrive - Empresa' / 'dados') is True
    assert config.dentro_do_onedrive(tmp_path / 'onedrive' / 'x') is True


def test_onedrive_pela_variavel_de_ambiente(tmp_path, monkeypatch):
    raiz = tmp_path / 'nuvem'
    monkeypatch.setenv('OneDrive', str(raiz))
    assert config.dentro_do_onedrive(raiz / 'dados') is True
    assert config.dentro_do_onedrive(tmp_path / 'fora') is False
