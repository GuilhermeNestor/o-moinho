"""Pagos trazidos de uma planilha antiga: só leitura, sem repetir, sem sumir quando a planilha em uso é relida.
Dados fictícios."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import
from datetime import date

from moinho.boletos import antiga, importar as leitor
from moinho.rotas import GET, POST
from moinho.telas import boletos as tela
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.test.test_boletos import aba
from moinho.test.test_boletos_envio import HOJE, modelo
from moinho.test.test_lucro import Lucro
from moinho.test.test_pagamento_despesa import despesa
from moinho.test.test_vendas import escrever_xlsx

LINHAS = {
    'OUTUBRO-26': [('LUZ', None, None, 90, date(2026, 10, 20), 'PAGO 19/10')],
    'NOVEMBRO-26': [('LUZ', None, None, 300, date(2026, 11, 20), 'PAGO 18/11'),
                    ('CONTADOR', None, None, 500, date(2026, 11, 25), 'PAGO 24/11')],
    'DEZEMBRO-26': [('INTERNET', None, None, 100, date(2026, 12, 20), 'PAGO 18/12'),
                    ('GAS', None, None, 70, date(2026, 12, 28), 'PENDENTE')]}


class TestesAntiga(Lucro):
    """A planilha em uso (2027) continua sendo a do programa."""

    def setUp(self):
        super().setUp()
        self.velha = self.pasta / 'velha.xlsx'
        self._escrever()

    def _escrever(self, **mais):
        escrever_xlsx(self.velha, {n: aba([*linhas, *mais.get(n[:3], [])]) for n, linhas in LINHAS.items()})

    def _trazer(self, desde='2026-11'):
        return antiga.trazer(self.c, str(self.velha), desde, HOJE)

    def _pagos(self, mes):
        return self._conta(mes)['saidas']['boletos']

    def test_traz_so_os_pagos_do_mes_em_diante_e_nao_duplica(self):
        antes = self.velha.read_bytes()
        for _ in range(2):
            r = self._trazer()
            self.assertEqual((r['n'], r['total'], r['meses']), (3, 90000, ['2026-11', '2026-12']))
        self.assertEqual([self._pagos(m) for m in ('2026-10', '2026-11', '2026-12')], [0, 80000, 10000])
        self.assertEqual(self.velha.read_bytes(), antes)
        self.assertEqual(tela.boletos(self.c, {})['a_pagar'], [])

    def test_continua_quando_a_planilha_em_uso_e_relida(self):
        self._trazer()
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [], [('AGUA', None, None, 40, date(2027, 1, 25), 'PAGO 18/01')])})
        leitor.importar(self.c, str(self.arq), 7, HOJE)
        self.assertEqual((self._pagos('2026-11'), self._pagos('2027-01')), (80000, 4000))
        self._levar()
        self.assertEqual((len(self._ver()[1]), self._pagos('2026-11')), (1, 80000))

    def test_boleto_do_programa_fica_pago_e_nao_conta_duas_vezes(self):
        cid = despesa(self.c, '300.00', day='2026-11-10', fornecedor='Luz', parcelas=(('2026-11-20', '300.00'),))
        r = self._trazer()
        self.assertEqual((r['n'], r['ligados'], self._pagos('2026-11')), (2, 1, 80000))
        self.assertEqual(tela.pagamento(self.c, cid)['parcelas'][0]['situacao'], 'pago')
        POST['/api/boletos/trazer'](self.c, {'tirar': True})
        self.assertEqual((self._pagos('2026-11'), antiga.situacao(self.c)), (0, []))
        self.assertEqual(tela.pagamento(self.c, cid)['parcelas'][0]['situacao'], 'pendente')

    def test_boleto_de_dezembro_nao_vai_para_janeiro(self):
        despesa(self.c, '100.00', day='2026-12-10', fornecedor='Internet', parcelas=(('2026-12-20', '100.00'),))
        self._levar()
        self._trazer()
        for _ in range(2):
            self._levar()
            self.assertEqual((self._pagos('2026-12'), self._pagos('2027-01')), (10000, 0))
        self.assertEqual(len(self._ver()[1]), 1)

    def test_pago_em_dezembro_na_aba_janeiro(self):
        def mes(status, nome='JANEIRO'):
            abas = {n: modelo(n, [], [('AGUA', None, None, 40, date(2027, 1, 5), status)] if n == nome else [])
                    for n in ('JANEIRO', 'FEVEREIRO')}
            escrever_xlsx(self.arq, abas)
            leitor.importar(self.c, str(self.arq), 7, HOJE)
            return tuple(self.c.execute("SELECT mes, pago_em FROM boletos WHERE origem='planilha'").fetchone())
        self.assertEqual(mes('PAGO 28/12'), ('2026-12', '2026-12-28'))
        self.assertEqual(mes('PAGO 07/12'), ('2026-12', '2026-12-07'))
        self.assertEqual(mes('PAGO 06/01'), ('2026-12', '2027-01-06'))
        self.assertEqual(mes('PAGO 07/01'), ('2027-01', '2027-01-07'))
        self.assertEqual(mes('PAGO 06/12'), ('2027-01', '2027-02-06'))
        self.assertEqual(mes('PAGO 05/02', 'FEVEREIRO'), ('2027-02', '2027-02-05'))

    def test_conta_digitada_nas_duas_planilhas(self):
        linha = ('INTERNET', None, None, 100, date(2026, 12, 20), 'PAGO 08/01')
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [], [linha])})
        leitor.importar(self.c, str(self.arq), 7, HOJE)
        self.assertEqual(self._trazer()['n'], 2)

    def test_avisa_o_que_tambem_foi_lancado_a_vista(self):
        despesa(self.c, '500.00', 'avista', (), day='2026-11-24', fornecedor='Contador Silva')
        self.assertEqual([(x['empresa'], x['valor']) for x in self._trazer()['repetidas']], [('CONTADOR', 50000)])

    def test_avisos_do_lucro(self):
        leitor.importar(self.c, str(self.arq), 7, HOJE)

        def textos():
            return ' '.join(a['texto'] for a in GET['/api/lucro'](self.c, {'mes': '2026-11'})['avisos'])
        self.assertIn('Planilhas antigas', textos())
        self._trazer()
        self.assertNotIn('planilha', textos().lower())
        self._escrever(DEZ=[('AGUA', None, None, 10, date(2026, 12, 20), 'PAGO 18/12')])
        self.assertIn('Trazer de novo', textos())

    def test_recusas(self):
        self._trazer()
        bid = self.c.execute("SELECT id FROM boletos WHERE pago_por='antiga'").fetchone()[0]
        with self.assertRaises(ValueError):
            tela.desfazer(self.c, {'id': bid})
        for arquivo, desde in ((self.velha, ''), (self.velha, '2027-01'), (self.arq, '2026-11'), ('', '2026-11'),
                               (self.pasta / 'nada.xlsx', '2026-11')):
            with self.assertRaises(ValueError):
                antiga.trazer(self.c, str(arquivo), desde, HOJE)
        self.assertEqual(self._pagos('2026-11'), 80000)     # recusa não apaga o que já veio


if __name__ == '__main__':
    unittest.main()
