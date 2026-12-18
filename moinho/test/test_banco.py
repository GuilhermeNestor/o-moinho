"""Testes do banco: preferências, transação que desfaz em erro, conferência de contagens."""
# pylint: disable=missing-function-docstring
import pytest

from moinho.nucleo import banco


def test_preferencia_padrao_gravar_e_regravar():
    with banco.transacao() as c:
        assert banco.ler_preferencia(c, 'teste_banco_a', 'padrao') == 'padrao'
        assert banco.ler_preferencia(c, 'teste_banco_a') == ''
        banco.gravar_preferencia(c, 'teste_banco_a', 3)
        banco.gravar_preferencia(c, 'teste_banco_a', 'quatro')
        assert banco.ler_preferencia(c, 'teste_banco_a', 'padrao') == 'quatro'
        c.execute("DELETE FROM preferencias WHERE chave='teste_banco_a'")


def test_transacao_desfaz_tudo_quando_ha_erro():
    with pytest.raises(RuntimeError):
        with banco.transacao() as c:
            banco.gravar_preferencia(c, 'teste_banco_b', 'x')
            raise RuntimeError('falhou no meio')
    with banco.transacao() as c:
        assert banco.ler_preferencia(c, 'teste_banco_b', None) is None


def test_transacao_desfaz_quando_o_banco_recusa():
    with pytest.raises(Exception):
        with banco.transacao() as c:
            banco.gravar_preferencia(c, 'teste_banco_c', 'x')
            c.execute("INSERT INTO pessoal(tipo,dia,nome,funcao,valor) VALUES('extras','2026-12-01','Ana','',0)")  # valor>0
    with banco.transacao() as c:
        assert banco.ler_preferencia(c, 'teste_banco_c', None) is None


def test_transacao_confirma_quando_da_certo():
    with banco.transacao() as c:
        banco.gravar_preferencia(c, 'teste_banco_d', 'ok')
    with banco.transacao() as c:
        assert banco.ler_preferencia(c, 'teste_banco_d') == 'ok'
        c.execute("DELETE FROM preferencias WHERE chave='teste_banco_d'")


@pytest.mark.parametrize('dia', [0, 29, -1, 'abc', None, '', 1.5e9])
def test_inicio_do_mes_invalido(dia):
    with banco.transacao() as c:
        with pytest.raises(ValueError, match='entre 1 e 28'):
            banco.definir_inicio_mes(c, dia)


def test_inicio_do_mes_valido():
    with banco.transacao() as c:
        antes = banco.inicio_mes(c)
        assert banco.definir_inicio_mes(c, '15') == 15 and banco.inicio_mes(c) == 15
        banco.definir_inicio_mes(c, antes)


def test_banco_de_teste_esta_na_versao_atual_e_o_esquema_novo_existe():
    with banco.transacao() as c:
        assert c.execute('PRAGMA user_version').fetchone()[0] == banco.VERSAO_BANCO
        tabelas = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {'bases', 'marcas', 'analise_item', 'vocabulario', 'correcoes', 'fila_sefaz'} <= tabelas
        assert set(banco.contagens(c)) >= {'purchases', 'items', 'soma purchases.total', 'soma items.total'}


def test_preparar_de_novo_nao_estraga_nada():
    banco.preparar()
    banco.preparar()
    with banco.transacao() as c:
        assert c.execute('PRAGMA user_version').fetchone()[0] == banco.VERSAO_BANCO
