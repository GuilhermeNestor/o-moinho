"""Correções do financeiro: situação do pagamento, boletos iguais, casamento com as notas, nota cancelada, troca de
ano, pagamento em parte, contas em dobro, ano da pasta do caixa e avisos. Dados fictícios."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import,protected-access
import json
import shutil
import tempfile
from datetime import date

from moinho.boletos import antiga, importar as imp
from moinho.rotas import GET
from moinho.telas import boletos as tela
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.test.test_boletos import aba, ler
from moinho.test.test_boletos_envio import HOJE, Envio, modelo
from moinho.test.test_lucro import Lucro
from moinho.test.test_pagamento_despesa import despesa
from moinho.test.test_vendas import escrever_xlsx, planilha as caixa_xlsx
from moinho.vendas import importar as vendas

DEZ = date(2026, 12, 20)


def linha(empresa, valor, venc, status, nf=None):
    return (empresa, None, nf, valor, venc, status)


class TestesLeitura(unittest.TestCase):
    """planilha.interpretar e o casamento de nomes."""

    def test_so_a_palavra_pago_quita(self):
        status = ('PAGAR DIA 25', 'PAGAMENTO AGENDADO', 'pago18/12', 'pg18/12', 'PAGA', 'PAGOS 18/12',
                  'PAGO PARCIAL 50')
        r = ler({'DEZEMBRO-26': aba([linha(f'E{i}', 10 + i, DEZ, s) for i, s in enumerate(status)])})
        self.assertEqual([b['pago'] for b in r['boletos']], [False, False, True, True, True, True, False])
        self.assertTrue(any('pagamento parcial' in a for a in r['avisos']))

    def _abertos(self, abas):
        return [(b['aba'], b['nf']) for b in ler(abas)['boletos'] if not b['pago']]

    def test_boletos_iguais_um_pago_outro_nao(self):
        venc = date(2026, 12, 28)
        pago, aberto = linha('AMBEV', 30, venc, 'pago 18/12'), linha('AMBEV', 30, venc, None)
        self.assertEqual(self._abertos({'DEZEMBRO': aba([pago, aberto])}), [('DEZEMBRO', '')])
        com_nota = aba([linha('AMBEV', 30, venc, 'pago 01/12', 111), linha('AMBEV', 30, venc, None, 222)])
        self.assertEqual(self._abertos({'DEZEMBRO': com_nota}), [('DEZEMBRO', '222')])
        # dois iguais em novembro, um pago e levado para dezembro: sobra um
        self.assertEqual(len(self._abertos({'NOVEMBRO': aba([aberto, aberto]), 'DEZEMBRO': aba([pago])})), 1)

    def test_pendente_que_passou_de_aba_nao_dobra(self):
        aberto = linha('AMBEV', 30, date(2026, 12, 9), None)
        self.assertEqual(len(self._abertos({'NOVEMBRO': aba([aberto]), 'DEZEMBRO': aba([aberto])})), 1)
        pago = linha('AMBEV', 30, date(2026, 12, 9), 'pago 09/12')
        self.assertEqual(self._abertos({'NOVEMBRO': aba([aberto]), 'DEZEMBRO': aba([pago])}), [])

    def test_palavras_genericas_nao_parecem(self):
        self.assertFalse(imp._nomes_parecidos('ALFA COMERCIO LTDA', 'BETA COMERCIO LTDA'))
        self.assertTrue(imp._nomes_parecidos('ALFA', 'ALFA DISTRIBUIDORA DE BEBIDAS SA'))

    def test_sem_nome_parecido_so_o_candidato_unico(self):
        def l(nome, nf=''):
            return {'empresa': nome, 'nf': nf, 'valor': 50000, 'vencimento': DEZ, 'pago_em': None}

        def b(i, nome, nf=''):
            return {'id': i, 'empresa': nome, 'nf': nf, 'valor': 50000, 'vencimento': '2026-12-20'}
        fracos = []
        self.assertEqual(imp.casar([l('COPEL'), l('CRBS')], [b(1, 'CRBS')], fracos), {1: b(1, 'CRBS')})
        self.assertEqual((imp.casar([l('COPEL'), l('SANEPAR')], [b(1, 'CRBS')], fracos), fracos), ({}, []))
        self.assertEqual(imp.casar([l('SKOL', '111')], [b(1, 'CRBS', '222')], fracos), {})
        self.assertEqual((list(imp.casar([l('SKOL')], [b(1, 'CRBS')], fracos)), fracos), ([0], [0]))


class TestesPlanilhaEmUso(Envio):
    """Gravar, cancelar, trocar de ano e pagar em parte."""

    def _abertas(self):
        return [x[0] for x in self._ver()[0]]

    def test_nao_grava_linha_repetida(self):
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [linha('SKOL', 100, date(2027, 1, 29), 'PENDENTE')])})
        bid = self._nota(68500)
        r = self._levar()
        self.assertEqual((self._abertas(), r['gravados']), (['SKOL'], 0))
        self.assertIn('não gravei', r['avisos_gravacao'][0])
        self.assertEqual([x['id'] for x in tela.boletos(self.c, {})['importacao']['repetidos']], [bid])
        tela.levar(self.c, {'id': bid, 'mesmo_assim': True})
        self._levar()
        self.assertEqual(self._abertas(), ['SKOL', 'CRBS COMERCIO'])
        self.assertEqual(tela.boletos(self.c, {})['importacao']['repetidos'], [])

    def test_nome_fantasia_liga_e_avisa(self):
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [linha('SKOL', 100, date(2027, 1, 25), 'PENDENTE')])})
        self._nota(68501)
        r = self._levar()
        self.assertEqual((r['com_nota'], self._abertas()), (1, ['SKOL']))
        self.assertIn('só pelo valor e vencimento. Confira', r['avisos'][-1])

    def _cancelar(self, n):
        fiscal.importar_xml(self.c, (f'<resEvento xmlns="http://www.portalfiscal.inf.br/nfe"><chNFe>{chave(n)}</chNFe>'
                                     '<tpEvento>110111</tpEvento></resEvento>').encode())

    def test_nota_cancelada_sai_da_planilha_e_o_pago_fica(self):
        aberta, paga = self._nota(68502), self._nota(68503, 110)
        self._levar()
        tela.pagar(self.c, {'id': paga, 'dia': '2027-01-19'})
        self._levar()
        self._cancelar(68502)
        self._cancelar(68503)
        self._levar()
        self.assertEqual((self._ver()[0], len(self._ver()[1])), ([], 1))
        self.assertEqual(self._b(paga)['situacao'], 'pago')
        self.assertEqual([b['id'] for b in tela.canceladas(self.c, HOJE)], [paga])
        self.assertNotIn(aberta, [b['id'] for b in tela.boletos(self.c, {})['a_pagar']])

    def test_planilha_do_ano_seguinte_nao_apaga_os_pagos(self):
        bid = self._nota(68504, venc='2026-12-20')
        velha = self.pasta / 'controle 2026.xlsx'
        escrever_xlsx(velha, {'DEZEMBRO-26': aba([linha('CRBS', 100, DEZ, 'PAGO 18/12', 68504),
                                                  linha('LUZ', 40, DEZ, 'PAGO 17/12')])})
        imp.importar(self.c, str(velha), 7, HOJE)
        for _ in range(2):
            self._levar()                     # agora a planilha em uso é a de 2027
        self.assertEqual((self._b(bid)['situacao'], self._b(bid)['mes']), ('pago', '2026-12'))
        total = self.c.execute("SELECT SUM(valor_pago) FROM boletos WHERE mes='2026-12'").fetchone()[0]
        self.assertEqual(total, 14000)

    def test_pago_a_menos_com_saldo_e_desfazer(self):
        bid = self._nota(68505, 250)
        self._levar()
        saldo = tela.pagar(self.c, {'id': bid, 'dia': '2027-01-19', 'valor': '100,00', 'resto': 'saldo'})['saldo']
        self._levar()
        self.assertEqual([x[2] for x in self._ver()[1]], ['100.0'])
        self.assertEqual([x[2] for x in self._ver()[0]], ['150.0'])
        d = tela.boletos(self.c, {'mes': '2027-01'})
        self.assertEqual((d['totais']['a_pagar']['total'], d['totais']['pagos']['total']), (15000, 10000))
        cid = self._b(bid)['purchase_id']
        self.assertEqual(sum(p['valor'] for p in tela.pagamento(self.c, cid)['parcelas']), 25000)
        tela.desfazer(self.c, {'id': bid})
        self._levar()
        self.assertEqual(([x[2] for x in self._ver()[0]], self._ver()[1]), (['250.0'], []))
        self.assertIsNone(self._b(saldo))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM boletos WHERE purchase_id=?', (cid,)).fetchone()[0], 1)

    def test_saldo_pago_desfaz_primeiro_e_desconto_quita(self):
        bid = tela.salvar(self.c, {'empresa': 'Gas', 'valor': '90,00', 'vencimento': '2027-01-25'})['id']
        saldo = tela.pagar(self.c, {'id': bid, 'dia': '2027-01-19', 'valor': '50,00', 'resto': 'saldo'})['saldo']
        tela.pagar(self.c, {'id': saldo, 'dia': '2027-01-20'})
        with self.assertRaises(ValueError):
            tela.desfazer(self.c, {'id': bid})
        outro = tela.salvar(self.c, {'empresa': 'Luz', 'valor': '80,00', 'vencimento': '2027-01-25'})['id']
        self.assertIsNone(tela.pagar(self.c, {'id': outro, 'dia': '2027-01-19', 'valor': '75,00'})['saldo'])

    def test_antigo_sem_marcacao_fica_a_vista(self):
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [linha('GAS', 5, date(2027, 1, 20), 'PENDENTE')])})
        imp.importar(self.c, str(self.arq), 7, date(2027, 5, 1))
        v = imp.leitura(self.c, str(self.arq))['velhos']
        self.assertEqual((v[0]['n'], v[0]['total'], v[0]['nomes']), (1, 500, ['GAS']))


class TestesContas(Lucro):
    """Planilhas antigas e avisos do lucro."""

    def _velha(self, nome, *linhas, aba_='DEZEMBRO-26'):
        p = self.pasta / nome
        escrever_xlsx(p, {aba_: aba(list(linhas))})
        antiga.trazer(self.c, str(p), '2026-01', HOJE)
        return str(p)

    def _pagos(self, mes='2026-12'):
        return self._conta(mes)['saidas']['boletos']

    def test_marcada_na_atual_depois_de_trazer_conta_uma_vez(self):
        self._velha('velha.xlsx', linha('INTERNET', 100, DEZ, 'PAGO 18/12'))

        def atual(status):
            escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [linha('INTERNET', 100, DEZ, status)])})
            imp.importar(self.c, str(self.arq), 7, HOJE)
            return self._pagos('2026-12') + self._pagos('2027-01')
        self.assertEqual(atual('PAGO 08/01'), 10000)
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO')})
        imp.importar(self.c, str(self.arq), 7, HOJE)
        self.assertEqual((self._pagos(), antiga.situacao(self.c)[0]['n']), (10000, 1))     # a conta volta

    def test_duas_planilhas_antigas(self):
        a = self._velha('a.xlsx', linha('LUZ', 100, DEZ, 'PAGO 18/12'))
        self._velha('b.xlsx', linha('GAS', 30, date(2027, 1, 12), 'PAGO 11/01'), aba_='JANEIRO-27')
        self.assertEqual((self._pagos(), self._pagos('2027-01'), len(antiga.situacao(self.c))), (10000, 3000, 2))
        antiga.tirar(self.c, a)
        self.assertEqual((self._pagos(), self._pagos('2027-01'), len(antiga.situacao(self.c))), (0, 3000, 1))

    def test_preferencia_no_formato_anterior(self):
        a = self._velha('a.xlsx', linha('LUZ', 100, DEZ, 'PAGO 18/12'))
        e = json.loads(banco.ler_preferencia(self.c, antiga.CHAVE))['arquivos'][0]
        del e['ids']
        banco.gravar_preferencia(self.c, antiga.CHAVE, json.dumps(e))
        self.assertEqual(antiga.situacao(self.c)[0]['n'], 1)
        self._velha('b.xlsx', linha('GAS', 30, DEZ, 'PAGO 11/12'))
        antiga.tirar(self.c, a)
        self.assertEqual(self._pagos(), 3000)

    def test_avisa_conta_da_planilha_igual_a_despesa_a_vista(self):
        despesa(self.c, '100.00', 'avista', (), day='2027-01-10', fornecedor='Internet Sul')
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [], [linha('INTERNET', 100, DEZ, 'PAGO 18/01')])})
        imp.importar(self.c, str(self.arq), 7, HOJE)
        d = self._conta()
        self.assertIn('Pode estar em dobro: INTERNET, R$ 100,00', ' '.join(a['texto'] for a in d['avisos']))
        self.assertEqual(d['saiu'], 20000)

    def test_avisa_mes_anterior_incompleto_e_notas_na_fila(self):
        self._venda('2026-12-07', credito=1)
        self._venda('2026-12-20', credito=1)
        na_fila = '412701' + '1' * 38
        self.c.execute("INSERT INTO fila_sefaz(chave, adicionada, atualizada) VALUES(?, 'x', 'x')", (na_fila,))
        textos = ' '.join(a['texto'] for a in GET['/api/lucro'](self.c, {'mes': '2027-01'})['avisos'])
        self.assertIn('mês anterior estão incompletas', textos)
        self.assertIn('1 nota deste mês ainda espera', textos)


class TestesVencendo(Base):
    """Hoje e amanhã; na sexta e no sábado, até segunda."""

    def test_fim_de_semana(self):
        self.c.execute('DELETE FROM boletos_envio')
        self.c.execute('DELETE FROM boletos')
        for d in (25, 26, 27, 28, 29):       # sexta 25/12/2026 a terça
            tela.salvar(self.c, {'empresa': f'E{d}', 'valor': '1,00', 'vencimento': f'2026-12-{d}'})

        def quando(d):
            return [(b['empresa'], b['quando']) for b in tela.vencendo(self.c, date(2026, 12, d))]
        self.assertEqual(quando(25), [('E25', 'hoje'), ('E26', 'amanhã'), ('E27', 'domingo'), ('E28', 'segunda')])
        self.assertEqual([x[0] for x in quando(26)], ['E26', 'E27', 'E28'])
        self.assertEqual([x[0] for x in quando(28)], ['E28', 'E29'])


class TestesPasta(unittest.TestCase):
    """Caixa sem ano no nome, em pasta com ano."""

    def setUp(self):
        self.raiz = Path(tempfile.mkdtemp(prefix='moinho-caixa-'))

    def tearDown(self):
        shutil.rmtree(self.raiz, ignore_errors=True)

    def _meses(self, pasta, dia, nome='CAIXA JANEIRO'):
        p = self.raiz / pasta
        p.mkdir(parents=True, exist_ok=True)
        escrever_xlsx(p / f'{nome}.xlsx', {'Planilha1': caixa_xlsx([(dia, {'almoco': (1, 0, 0, 0)})])})
        meses = vendas.ler_pasta(str(self.raiz), 7)[0]
        shutil.rmtree(p)
        return [(m, any('pasta de' in a for a in r['avisos'])) for m, r in meses.items()]

    def test_ano_da_pasta(self):
        self.assertEqual(self._meses('CAIXA 2025', date(2024, 1, 10)), [('2025-01', True)])
        self.assertEqual(self._meses('2025/Caixas', date(2024, 1, 10)), [('2025-01', True)])
        self.assertEqual(self._meses('CAIXA 2025', date(2025, 1, 10)), [('2025-01', False)])
        # coerentes: dezembro que passa do ano, e o ano escrito no nome
        self.assertEqual(self._meses('CAIXA 2024', date(2025, 1, 3), 'CAIXA DEZEMBRO'), [('2024-12', False)])
        self.assertEqual(self._meses('CAIXA 2025', date(2024, 1, 10), 'CAIXA JANEIRO 2024'), [('2024-01', False)])


if __name__ == '__main__':
    unittest.main()
