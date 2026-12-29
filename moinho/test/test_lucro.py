"""Financeiro › Lucro: só o que foi pago no mês, crédito do mês anterior, nada contado duas vezes. Dados fictícios."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import
from datetime import date
from unittest import mock

from moinho.rotas import GET, POST
from moinho.telas import boletos, lucro
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.test.test_boletos import cobranca
from moinho.test.test_boletos_envio import Envio, modelo
from moinho.test.test_pagamento_despesa import despesa
from moinho.test.test_vendas import escrever_xlsx


class Lucro(Envio):
    """Janeiro de 2027 vai de 07/01 a 06/02; hoje é 20/01/2027."""

    def setUp(self):
        super().setUp()
        for t in ('boletos_envio', 'boletos', 'vendas_eventos', 'vendas_importacao', 'vendas', 'pessoal'):
            self.c.execute(f'DELETE FROM {t}')        # desfeito no fim do teste
        self.relogio = mock.patch.object(lucro, 'date', wraps=date)
        self.relogio.start().today.return_value = date(2027, 1, 20)

    def _venda(self, dia, dinheiro=0, debito=0, credito=0, pix=0):
        self.c.execute("INSERT INTO vendas(dia, turno, dinheiro, debito, credito, pix) VALUES(?,'almoco',?,?,?,?)",
                       (dia, dinheiro, debito, credito, pix))

    def _conta(self, mes='2027-01'):
        return GET['/api/lucro'](self.c, {'mes': mes})

    def _pagar(self, cid, dia, **k):
        return boletos.pagar(self.c, {'id': boletos.pagamento(self.c, cid)['parcelas'][0]['id'], 'dia': dia, **k})


class TestesConta(Lucro):
    """O que entra e o que sai."""

    def test_credito_e_do_mes_anterior(self):
        self._venda('2027-01-06', 1, 2, 5000, 4)          # ainda é dezembro
        self._venda('2027-01-07', 1000, 2000, 9900, 3000)
        self._venda('2027-02-06', 10, 20, 100, 30)
        self._venda('2027-02-07', 7, 7, 7, 7)             # já é fevereiro
        d = self._conta()
        self.assertEqual(d['entradas'], {'dinheiro': 1010, 'pix': 3030, 'debito': 2020, 'eventos': 0, 'credito': 5000})
        self.assertEqual((d['entrou'], d['credito_do_mes'], d['lucro']), (11060, 10000, 11060))

    def test_eventos_somam_e_haver_nao(self):
        self.c.execute("""INSERT INTO vendas_importacao
                          VALUES('2027-01','2027-01-07','2027-02-06','a.xlsx','JAN',1,1,1,'[]','x')""")
        for dia, valor, tipo in ((None, 100, 'evento'), ('2027-01-09', 20, 'evento'), ('2027-01-09', 5, 'haver')):
            self.c.execute("""INSERT INTO vendas_eventos(periodo,dia,descricao,valor,tipo,arquivo,aba)
                              VALUES('2027-01',?,'x',?,?,'a','b')""", (dia, valor, tipo))
        self.assertEqual(self._conta()['entradas']['eventos'], 120)

    def test_boleto_conta_no_mes_em_que_foi_pago(self):
        antiga = despesa(self.c, day='2026-12-20', parcelas=(('2026-12-28', '200.00'),))
        d = self._conta()
        self.assertEqual((d['saidas']['boletos'], d['falta_pagar']), (0, {'n': 1, 'total': 20000}))
        self._pagar(antiga, '2027-01-08')
        d = self._conta()
        self.assertEqual((d['boletos'], d['falta_pagar']['n']), ({'n': 1, 'total': 20000, 'outros_meses': 20000}, 0))
        self.assertEqual(self._conta('2026-12')['saiu'], 0)

    def test_despesa_conta_uma_vez_so(self):
        despesa(self.c, '50.00', 'avista', ())
        cid = despesa(self.c)
        self.assertEqual(self._conta()['saiu'], 5000)      # boleto em aberto fica fora
        self._pagar(cid, '2027-01-19')
        self.assertEqual(self._conta()['saiu'], 25000)

    def test_conta_so_da_planilha_e_folha(self):
        linha = ('LUZ', None, None, 300, date(2027, 1, 25), 'PAGO 18/01')
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [], [linha])})
        self.assertTrue(self._conta()['reler']['boletos'])
        self._levar()
        for tipo, dia, valor in (('funcionarios', '2027-01-01', 1000), ('extras', '2027-02-05', 200),
                                 ('extras', '2027-01-05', 9)):
            self.c.execute("INSERT INTO pessoal(tipo,dia,nome,funcao,valor) VALUES(?,?,'Ana',?,?)",
                           (tipo, dia, 'Caixa' if tipo == 'funcionarios' else '', valor))
        d = self._conta()
        self.assertEqual((d['saidas'], d['saiu'], d['lucro']),
                         ({'boletos': 30000, 'avista': 0, 'folha': 1000, 'extras': 200, 'taxas': 0}, 31200, -31200))
        self.assertFalse(d['reler']['boletos'])

    def test_fora_dos_gastos_nao_conta(self):
        paga, vista = despesa(self.c), despesa(self.c, '50.00', 'avista', ())
        self._pagar(paga, '2027-01-19')
        for cid in (paga, vista):
            POST['/api/excluir'](self.c, {'id': cid})
        self.assertEqual(self._conta()['saiu'], 0)

    def test_taxas(self):
        self._venda('2027-01-06', credito=100000)
        self._venda('2027-01-07', debito=100000)
        POST['/api/lucro/taxas'](self.c, {'debito': '1,99', 'credito': '3.5%'})
        self.assertEqual(self._conta()['saidas']['taxas'], 1990 + 3500)
        for ruim in ('x', '-1', '20,01', '1,999'):
            with self.assertRaises(ValueError):
                POST['/api/lucro/taxas'](self.c, {'debito': ruim})
        POST['/api/lucro/taxas'](self.c, {})
        self.assertEqual(self._conta()['saidas']['taxas'], 0)


class TestesDetalhe(Lucro):
    """Pagamentos por dia e área e desempenho."""

    def test_pagamentos_somam_a_conta_e_dividem_por_area(self):
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Loja X', 'day': '2027-01-10', 'itens': [
            {'nome': 'Arroz', 'area': 'Cozinha', 'valor': '10'}, {'nome': 'Copo', 'area': 'Loja', 'valor': '20'}]})
        self._pagar(despesa(self.c), '2027-01-19')
        d = self._conta()
        self.assertEqual(sum(p['valor'] for p in d['pagamentos']), d['saiu'])
        self.assertEqual(sum(sum(p['areas'].values()) for p in d['pagamentos']), d['saiu'])
        vista = next(p for p in d['pagamentos'] if p['tipo'] == 'avista')
        self.assertEqual((vista['dia'], vista['areas']), ('2027-01-10', {'Cozinha': 1000, 'Loja': 2000}))

    def test_rateio_nao_perde_centavo(self):
        self.assertEqual(lucro._ratear(100, {'A': 1, 'B': 1, 'C': 1}), {'A': 34, 'B': 33, 'C': 33})  # pylint: disable=protected-access
        self.assertEqual(lucro._ratear(50, {}), {lucro.PENDENTE: 50})  # pylint: disable=protected-access

    def test_vendas_acima_do_comum(self):
        for dia in ('2026-12-14', '2026-12-21', '2026-12-28', '2027-01-04'):
            self._venda(dia, 1000)
        self._venda('2027-01-11', 1200)
        self.assertEqual(self._conta()['desempenho']['vendas'], {'dias': 1, 'total': 1200, 'comum': 1000, 'pct': 20})

    def test_lucro_so_compara_com_mes_fechado(self):
        self.assertEqual(self._conta()['desempenho']['lucro'], {'meses': 0, 'media': None, 'fechado': False, 'pct': None})
        with mock.patch.object(lucro, '_fechado', side_effect=lambda d, i, h: d['mes'] in ('2026-12', '2027-01')):
            self._venda('2026-12-10', 1000)
            self._venda('2027-01-10', 1500)
            self.assertEqual(self._conta()['desempenho']['lucro'], {'meses': 1, 'media': 1000, 'fechado': True, 'pct': 50})


class TestesAvisos(Lucro):
    """O que falta para o número ser confiável."""

    def _textos(self, mes='2027-01'):
        return ' '.join(a['texto'] for a in self._conta(mes)['itens'])

    def test_mes_sem_nada(self):
        textos = self._textos()
        for parte in ('ainda não foram importadas', 'mês anterior', 'folha de pagamento'):
            self.assertIn(parte, textos)
        self.assertIsNone(self._conta()['margem'])
        self.assertTrue(self._conta()['andamento'] and self._conta()['sem_compras'])

    def test_vendas_pela_metade_e_mes_completo(self):
        self._venda('2027-01-12')
        self.assertIn('só até 12/01/2027', self._textos())
        self._venda('2027-01-20')
        self.assertNotIn('importadas', self._textos())

    def test_planilha_sem_a_aba_do_mes(self):
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [('X', None, None, 1, date(2027, 1, 25), 'PENDENTE')])})
        self._levar()
        self.assertNotIn('não tem a aba', self._textos())
        self.assertIn('não tem a aba', self._textos('2026-12'))

    def test_nota_sem_forma_de_pagamento(self):
        fiscal.importar_xml(self.c, nfe(chave(68400), [('ARROZ', 1, 80, '')], extra=cobranca()))
        self.c.execute("UPDATE purchases SET day='2027-01-10' WHERE ref=?", (chave(68400),))
        d = self._conta()
        self.assertEqual((d['sem_pagamento'], d['saiu']), ({'n': 1, 'total': 8000}, 0))
        self.assertIn('1 compra do mês sem forma de pagamento', self._textos())

    def _por_id(self, mes='2027-01'):
        return {i['id']: i for i in self._conta(mes)['itens']}

    def test_impostos_e_contas_somem_quando_lancados_ou_conferidos(self):
        self.assertEqual((self._por_id()['impostos']['pesa'], self._por_id()['contas']['texto']), (True, 'Luz, água, gás e contador'))
        for valor, nome in enumerate(('Simples Nacional', 'COPEL Distribuição', 'Água Mineral Fonte', 'Pão simples'), 1):
            fiscal.salvar_despesa(self.c, {
                'fornecedor': nome, 'day': '2027-01-10', 'itens': [{'nome': 'x', 'area': 'Loja', 'valor': str(valor * 100)}]})
        achados = self._por_id()
        self.assertNotIn('impostos', achados)
        self.assertEqual(achados['contas']['texto'], 'Água, gás e contador')
        POST['/api/lucro/conferir'](self.c, {'mes': '2027-01', 'item': 'contas'})
        self.assertTrue(self._por_id()['contas']['conferido'])
        self.assertFalse(self._por_id('2027-02')['contas']['conferido'])
        POST['/api/lucro/conferir'](self.c, {'mes': '2027-01', 'item': 'contas', 'ok': False})
        self.assertFalse(self._por_id()['contas']['conferido'])

    def test_taxa_conferida_vale_para_todos_os_meses_e_vendas_nao_se_confere(self):
        for item in ('taxas', 'vendas'):
            POST['/api/lucro/conferir'](self.c, {'mes': '2027-01', 'item': item})
        self.assertTrue(self._por_id('2027-02')['taxas']['conferido'])
        self.assertFalse(self._por_id()['vendas']['conferido'])
        with self.assertRaises(ValueError):
            POST['/api/lucro/conferir'](self.c, {'mes': '2027-01', 'item': '../x'})

    def test_mes_invalido(self):
        with self.assertRaises(ValueError):
            self._conta('2027-13')


if __name__ == '__main__':
    unittest.main()
