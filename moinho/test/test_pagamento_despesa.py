"""Despesa lançada à mão: à vista ou boleto, um registro só (a compra) ligado aos seus boletos e à planilha.
Dados fictícios."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import
from datetime import date

from moinho.boletos.notas import registrar_nota
from moinho.rotas import POST
from moinho.telas import boletos as tela, compras, lancar
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.test.test_boletos import cobranca
from moinho.test.test_boletos_envio import Envio, modelo
from moinho.test.test_vendas import escrever_xlsx


def despesa(c, valor='200.00', pagamento='boleto', parcelas=(('2027-01-25', '200.00'),), **k):
    return lancar.salvar_despesa(c, {
        'day': '2027-01-10', 'fornecedor': 'Copel', 'confirmar': True, 'pagamento': pagamento,
        'parcelas': [{'vencimento': v, 'valor': x} for v, x in parcelas],
        'itens': [{'nome': 'Energia elétrica', 'qtd': 1, 'valor': valor, 'area': 'Gastos fixos'}], **k})


class Pagamento(Envio):
    """Funções comuns."""

    def _boletos(self, cid):
        return [(b['vencimento'], b['valor'], b['situacao']) for b in tela.pagamento(self.c, cid)['parcelas']]


class TestesDespesa(Pagamento):
    """Lançar e corrigir."""

    def test_boleto_vai_para_a_pagar_e_conta_uma_vez_nos_gastos(self):
        antes = relatorios.inicio(self.c, {'ini': '2027-01-07', 'fim': '2027-02-06'})['total']
        cid = despesa(self.c)
        self.assertEqual(self._boletos(cid), [('2027-01-25', 20000, 'pendente')])
        b = tela.boletos(self.c, {})['a_pagar'][0]
        self.assertEqual((b['empresa'], b['descricao'], b['compra_origem']), ('Copel', 'Energia elétrica', 'Manual'))
        self.assertEqual(relatorios.inicio(self.c, {'ini': '2027-01-07', 'fim': '2027-02-06'})['total'], antes + 20000)
        self._levar()
        self.assertEqual(self._ver()[0], [('Copel', None, '200.0', 'PENDENTE')])

    def test_a_vista_e_o_padrao_e_nao_cria_boleto(self):
        for forma in ('avista', None):
            cid = despesa(self.c, pagamento=forma, parcelas=())
            self.assertEqual(compras.compra(self.c, {'id': cid})['pagamento'], {'forma': 'avista', 'parcelas': []})

    def test_parcelas(self):
        cid = despesa(self.c, '100.00', parcelas=(('2027-01-25', '33.34'), ('2027-02-25', '33.33'), ('2027-03-25', '33.33')))
        self.assertEqual([b[1] for b in self._boletos(cid)], [3334, 3333, 3333])
        for ruins in ((), (('2027-01-25', '99.00'),), (('', '100.00'),), (('2027-01-25', '0'), ('2027-01-26', '100'))):
            with self.assertRaises(ValueError):
                despesa(self.c, '100.00', parcelas=ruins)
        with self.assertRaises(ValueError):
            despesa(self.c, pagamento='fiado')
        with self.assertRaises(ValueError):
            despesa(self.c, fornecedor='')

    def test_corrigir_muda_o_mesmo_boleto_e_a_planilha(self):
        cid = despesa(self.c)
        self._levar()
        despesa(self.c, '350.00', parcelas=(('2027-02-20', '350.00'),), id=cid)
        self._levar()
        self.assertEqual(self._ver(), ([('Copel', None, '350.0', 'PENDENTE')], []))
        self.assertEqual(self._boletos(cid), [('2027-02-20', 35000, 'pendente')])
        despesa(self.c, '350.00', 'avista', (), id=cid)
        self._levar()
        self.assertEqual((self._ver(), self._boletos(cid)), (([], []), []))

    def test_corrigir_sem_dizer_o_pagamento_mantem(self):
        cid = despesa(self.c)
        despesa(self.c, pagamento=None, parcelas=(), id=cid, notes='conta de janeiro')
        self.assertEqual(self._boletos(cid), [('2027-01-25', 20000, 'pendente')])

    def test_boleto_pago_nao_muda(self):
        cid = despesa(self.c)
        bid = tela.pagamento(self.c, cid)['parcelas'][0]['id']
        tela.pagar(self.c, {'id': bid, 'dia': '2027-01-19'})
        despesa(self.c, id=cid, notes='só a observação')
        for k in ({'pagamento': 'avista'}, {'valor': '210.00', 'parcelas': (('2027-01-25', '210.00'),)}):
            with self.assertRaises(ValueError):
                despesa(self.c, id=cid, **k)
        self.assertEqual(self._boletos(cid), [('2027-01-25', 20000, 'pago')])


class TestesLigacao(Pagamento):
    """Boleto, compra, nota e planilha andam juntos."""

    def test_na_tela_boletos_so_o_vencimento_muda(self):
        cid = despesa(self.c)
        o = {'id': tela.pagamento(self.c, cid)['parcelas'][0]['id'], 'empresa': 'Copel', 'valor': '200,00',
             'vencimento': '2027-01-28'}
        tela.salvar(self.c, o)
        self.assertEqual(self._boletos(cid)[0][0], '2027-01-28')
        for fn, dados in ((tela.salvar, {**o, 'valor': '90,00'}), (tela.excluir, o), (tela.repetir, o)):
            with self.assertRaises(ValueError):
                fn(self.c, dados)

    def test_tirar_dos_gastos_e_voltar(self):
        cid = despesa(self.c)
        self._levar()
        POST['/api/excluir'](self.c, {'id': cid})
        self._levar()
        self.assertEqual((self._ver()[0], tela.boletos(self.c, {})['a_pagar']), ([], []))
        POST['/api/restaurar'](self.c, {'id': cid})
        self._levar()
        self.assertEqual((len(self._ver()[0]), len(tela.boletos(self.c, {})['a_pagar'])), (1, 1))

    def test_nota_que_chega_depois_nao_repete_o_boleto(self):
        cid = despesa(self.c, '100.00', parcelas=(('2027-01-25', '100.00'),))
        xml = nfe(chave(68300), [('ENERGIA', 1, 100, '')], extra=cobranca([('1', '2027-01-25', '100.00')]))
        self.c.execute("UPDATE purchases SET source='NF-e', ref=?, xml=? WHERE id=?", (chave(68300), xml, cid))
        self.assertEqual(registrar_nota(self.c, cid), 'boleto')
        self.assertEqual(len(self._boletos(cid)), 1)

    def test_conta_que_o_financeiro_digitou_entra_nos_gastos_sem_repetir(self):
        linha = ('COPEL LUZ', None, None, 200, date(2027, 1, 25), 'PAGO 18/01')
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [], [linha])})
        self._levar()
        cid = despesa(self.c)
        r = self._levar()
        self.assertEqual((r['lidos'], r['com_nota'], len(self._ver()[1])), (1, 1, 1))
        self.assertEqual(self._boletos(cid), [('2027-01-25', 20000, 'pago')])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM boletos WHERE origem='planilha'").fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
