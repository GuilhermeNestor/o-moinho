"""Gravar boletos e pagamentos na planilha do financeiro: o que muda, o que não pode mudar, planilha em uso,
volta para o programa e planilhas fora do modelo. Dados fictícios."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import
import io
import shutil
import tempfile
import zipfile
from datetime import date
from unittest import mock

from moinho.boletos import enviar, escrever
from moinho.telas import boletos as tela
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.test.test_boletos import aba, cobranca
from moinho.test.test_vendas import escrever_xlsx
from moinho.vendas import xlsx

HOJE = date(2027, 1, 20)
CAB = dict(zip(escrever.TABELAS[0] + escrever.TABELAS[1], escrever.CABECALHO * 2))


def modelo(mes, linhas=(), pagos=()):
    """Aba no modelo de 2027: principal em A:F e pagos em J:O."""
    cel = {'A1': f'BOLETOS {mes} 2027', **{f'{c}2': t for c, t in CAB.items()}}
    aba(linhas, cel=cel)
    aba(pagos, 'JKLMNO', cel=cel)
    return {**cel, **{f'{c}2': t for c, t in CAB.items()}}


class Envio(Base):
    """Cada teste usa uma planilha nova com JANEIRO e FEVEREIRO de 2027."""

    def setUp(self):
        super().setUp()
        self.pasta = Path(tempfile.mkdtemp(prefix='moinho-envio-'))
        self.arq = self.pasta / 'controle.xlsx'
        banco.definir_inicio_mes(self.c, 7)
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO'), 'FEVEREIRO': modelo('FEVEREIRO')})
        banco.gravar_preferencia(self.c, 'boletos_planilha', str(self.arq))
        self.data = mock.patch.object(tela, 'date', wraps=date)
        self.data.start().today.return_value = HOJE
        self.janela = mock.patch.object(enviar, '_aberta_no_excel', return_value=False)
        self.janela.start()

    def tearDown(self):
        mock.patch.stopall()
        shutil.rmtree(self.pasta, ignore_errors=True)
        super().tearDown()

    def _nota(self, n, valor=100, venc='2027-01-25'):
        fiscal.importar_xml(self.c, nfe(chave(n), [('ARROZ', 1, valor, '')], nome='CRBS COMERCIO',
                                        extra=cobranca([('1', venc, f'{valor}.00')])))
        return self.c.execute('SELECT b.id FROM boletos b JOIN purchases p ON p.id=b.purchase_id WHERE p.ref=?',
                              (chave(n),)).fetchone()[0]

    def _levar(self, hoje=HOJE):
        return enviar.sincronizar(self.c, hoje)

    def _ver(self, nome='JANEIRO'):
        """({principal}, {pagos}) como listas de (empresa, nf, valor, status)."""
        cel = xlsx.ler(self.arq)[nome]
        return tuple([tuple(cel.get(f'{cols[i]}{n}') for i in (0, 2, 3, 5)) for n in range(3, 301) if cel.get(f'{cols[0]}{n}')]
                     for cols in escrever.TABELAS)

    def _b(self, bid):
        return self.c.execute('SELECT * FROM boletos WHERE id=?', (bid,)).fetchone()


class TestesGravar(Envio):
    """Do programa para a planilha."""

    def test_nota_nova_paga_e_desfeita(self):
        bid = self._nota(68170)
        self.assertEqual(self._levar()['gravados'], 1)
        self.assertEqual(self._ver(), ([('CRBS COMERCIO', '68170', '100.0', 'PENDENTE')], []))
        self.assertEqual((self._b(bid)['aba'], self._levar()['gravados']), ('JANEIRO', 0))
        tela.pagar(self.c, {'id': bid, 'dia': '2027-01-19'})
        self._levar()
        self.assertEqual(self._ver(), ([], [('CRBS COMERCIO', '68170', '100.0', 'PAGO 19/01')]))
        self.assertEqual((self._b(bid)['pago_por'], self._b(bid)['mes']), ('app', '2027-01'))
        tela.desfazer(self.c, {'id': bid})
        self._levar()
        self.assertEqual(self._ver(), ([('CRBS COMERCIO', '68170', '100.0', 'PENDENTE')], []))
        self.assertEqual(self._b(bid)['situacao'], 'pendente')

    def test_pago_antes_de_chegar_a_planilha_vai_direto_para_pagos(self):
        bid = self._nota(68171)
        tela.pagar(self.c, {'id': bid, 'dia': '2027-01-19'})
        self._levar()
        self.assertEqual(self._ver(), ([], [('CRBS COMERCIO', '68171', '100.0', 'PAGO 19/01')]))

    def test_valor_pago_com_juros_e_taxa_do_financeiro(self):
        bid = self._nota(68172, 1000)
        self._levar()
        tela.pagar(self.c, {'id': bid, 'dia': '2027-01-19', 'valor': '1050,00'})
        self._levar()
        self.assertEqual(self._ver()[1][0][2], '1050.0')
        tela.desfazer(self.c, {'id': bid})
        self._levar()
        self.assertEqual(self._ver()[0][0][2], '1000.0')
        linha = ('AMBEV CRBS', None, 68172, 1001.55, date(2027, 1, 25), 'PENDENTE')
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [linha])})
        tela.pagar(self.c, {'id': bid, 'dia': '2027-01-19'})
        self._levar()
        self.assertEqual(self._ver(), ([], [('AMBEV CRBS', '68172', '1001.55', 'PAGO 19/01')]))

    def test_conta_digitada_corrigida_e_excluida(self):
        bid = tela.salvar(self.c, {'empresa': 'Copel & <Cia>', 'descricao': '=luz', 'valor': '200,00',
                                   'vencimento': '2027-01-25'})['id']
        outra = tela.salvar(self.c, {'empresa': 'Internet', 'valor': '99,90', 'vencimento': '2027-01-26'})['id']
        self._levar()
        tela.salvar(self.c, {'id': bid, 'empresa': 'Copel', 'valor': '350,00', 'vencimento': '2027-02-20'})
        self.assertEqual(self._levar()['lidos'], 2)
        self.assertEqual({x[0]: x[2] for x in self._ver()[0]}, {'Copel': '350.0', 'Internet': '99.9'})
        tela.excluir(self.c, {'id': outra})
        self._levar()
        self.assertEqual([x[0] for x in self._ver()[0]], ['Copel'])
        self.assertIsNone(self._b(outra))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM boletos WHERE origem='planilha'").fetchone()[0], 0)

    def test_varios_de_uma_vez_nao_trocam_as_linhas(self):
        ids = [self._nota(68180 + i, 100 + i) for i in range(5)]
        self._levar()
        for i in (0, 1, 3):
            tela.pagar(self.c, {'id': ids[i], 'dia': '2027-01-19'})
        tela.excluir(self.c, {'id': ids[2]})
        self._levar()
        abertos, pagos = self._ver()
        self.assertEqual([x[1] for x in abertos], ['68184'])
        self.assertEqual(sorted(x[1] for x in pagos), ['68180', '68181', '68183'])

    def test_aba_do_mes(self):
        dez, fev, longe = self._nota(68190), self._nota(68191, 110), self._nota(68192, 120)
        self.c.execute("UPDATE boletos_envio SET acao='ok' WHERE boleto_id<>?", (dez,))
        self._levar(date(2026, 12, 24))                    # antes da primeira aba: vai para a primeira
        self.assertEqual([x[1] for x in self._ver()[0]], ['68190'])
        tela.levar(self.c, {'id': fev})
        self._levar(date(2027, 2, 7))
        self.assertEqual([x[1] for x in self._ver('FEVEREIRO')[0]], ['68191'])
        tela.levar(self.c, {'id': longe})
        r = self._levar(date(2027, 3, 7))
        self.assertIn('não tem a aba de 03/2027', r['avisos_gravacao'][0])
        with self.assertRaises(ValueError):
            tela.levar(self.c, {'id': dez})

    def test_pago_antes_da_primeira_aba_vai_para_a_primeira(self):
        bid = self._nota(68194)
        tela.pagar(self.c, {'id': bid, 'dia': '2026-12-23'})
        r = self._levar(date(2026, 12, 23))
        self.assertEqual((self._ver(), r['avisos']), (([], [('CRBS COMERCIO', '68194', '100.0', 'PAGO 23/12')]), []))
        self.assertEqual((self._b(bid)['pago_em'], self._b(bid)['mes']), ('2026-12-23', '2026-12'))

    def test_por_todos_os_que_estao_so_no_programa(self):
        ids = [self._nota(68195 + i, 100 + i) for i in range(3)]
        tela.pagar(self.c, {'id': ids[0], 'dia': '2027-01-19'})
        self.c.execute("UPDATE boletos_envio SET acao='ok'")
        self.assertEqual(tela.boletos(self.c, {})['importacao']['fora'], 3)
        self.assertEqual(tela.levar(self.c, {'todos': True}), {'n': 3})
        self.assertEqual(self._levar()['gravados'], 3)
        self.assertEqual([len(x) for x in self._ver()], [2, 1])
        self.assertEqual(tela.boletos(self.c, {})['importacao']['fora'], 0)

    def test_pago_depois_da_virada_vai_para_a_aba_do_pagamento(self):
        bid = self._nota(68193)
        self._levar()
        self.data.stop()
        with mock.patch.object(tela, 'date', wraps=date) as d:
            d.today.return_value = date(2027, 2, 9)
            tela.pagar(self.c, {'id': bid, 'dia': '2027-02-08'})
        self._levar(date(2027, 2, 9))
        self.data.start()
        self.assertEqual((self._ver(), self._ver('FEVEREIRO')[1][0][3]), (([], []), 'PAGO 08/02'))


class TestesFinanceiro(Envio):
    """O que o financeiro faz na planilha continua valendo."""

    def test_financeiro_paga_e_desfaz_o_que_o_programa_pagou(self):
        bid = self._nota(68200)
        self._levar()
        lin = ('CRBS COMERCIO', None, 68200, 100, date(2027, 1, 25))
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [], [lin + ('PAGO 18/01',)])})
        self._levar()
        self.assertEqual((self._b(bid)['pago_em'], self._b(bid)['pago_por']), ('2027-01-18', 'planilha'))
        tela.desfazer(self.c, {'id': bid})
        self._levar()
        self.assertEqual(self._ver()[0][0][3], 'PENDENTE')
        tela.pagar(self.c, {'id': bid, 'dia': '2027-01-19'})
        self._levar()
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [lin + ('PENDENTE',)])})
        self._levar()
        self.assertEqual(self._b(bid)['situacao'], 'pendente')

    def test_ja_digitado_pelo_financeiro_nao_repete(self):
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', [('CRBS', None, 68201, 100, date(2027, 1, 25), 'PENDENTE'),
                                                             ('LUZ', None, None, 50, date(2027, 1, 25), 'PENDENTE')])})
        self._nota(68201)
        r = self._levar()
        self.assertEqual((len(self._ver()[0]), r['com_nota'], r['lidos']), (2, 1, 2))


class TestesCuidados(Envio):
    """Não estragar o arquivo e não perder pedidos."""

    def test_em_uso_espera_e_depois_leva(self):
        self._nota(68210)
        antes = self.arq.read_bytes()
        with mock.patch.object(enviar, '_aberta_no_excel', return_value=True):
            r = self._levar()
        self.assertEqual((r['esperando'], self.arq.read_bytes()), (1, antes))
        self.assertIn('aberta no Excel', tela.boletos(self.c, {})['importacao']['motivo'])
        self.assertEqual(self._levar()['esperando'], 0)
        self.assertEqual(len(self._ver()[0]), 1)

    def test_mudou_no_meio_nao_grava_por_cima(self):
        with self.assertRaises(enviar.EmUso):
            enviar._trocar(self.arq, b'outro conteudo', b'novo')  # pylint: disable=protected-access

    def test_copia_de_seguranca_igual_ao_arquivo_anterior(self):
        antes = self.arq.read_bytes()
        self._nota(68211)
        self._levar()
        copias = [p.read_bytes() for p in (banco.DATA / 'planilha-boletos').glob('controle-*.xlsx')]
        self.assertIn(antes, copias)

    def test_resto_do_arquivo_fica_igual(self):
        with zipfile.ZipFile(self.arq, 'a') as z:
            z.writestr('xl/vbaProject.bin', b'\x00macro\xff')
        with zipfile.ZipFile(self.arq) as z:
            antes = {n: z.read(n) for n in z.namelist()}
        self._nota(68212)
        self._levar()
        with zipfile.ZipFile(self.arq) as z:
            depois = {n: z.read(n) for n in z.namelist()}
        self.assertEqual({n for n in antes if antes[n] != depois[n]}, {'xl/workbook.xml', 'xl/worksheets/sheet1.xml'})
        self.assertIn(b'fullCalcOnLoad="1"', depois['xl/workbook.xml'])

    def test_planilha_fora_do_modelo_so_e_lida(self):
        escrever_xlsx(self.arq, {'JANEIRO': aba([('LUZ', None, None, 50, date(2027, 1, 25), 'pago 18/01')])})
        antes = self.arq.read_bytes()
        self._nota(68213)
        banco.gravar_preferencia(self.c, 'boletos_planilha', str(self.arq.rename(self.pasta / 'antiga 2027.xlsx')))
        r = self._levar()
        self.assertEqual((r['lidos'], r['gravados']), (1, 0))
        self.assertIn('tabela de pagos ao lado', r['motivo'])
        self.assertEqual((self.pasta / 'antiga 2027.xlsx').read_bytes(), antes)

    def test_formula_no_lugar_do_boleto_e_tabela_cheia(self):
        cheia = [('X', None, None, 1 + i, date(2027, 1, 25), 'PENDENTE') for i in range(298)]
        escrever_xlsx(self.arq, {'JANEIRO': modelo('JANEIRO', cheia)})
        self._nota(68214, 5000)
        self.assertIn('cheia', self._levar()['motivo'])
        xml = '<worksheet><sheetData><row r="3"><c r="D3"><f>1+1</f><v>2</v></c></row></sheetData></worksheet>'
        with self.assertRaises(escrever.ForaDoModelo):
            escrever._Aba(xml)  # pylint: disable=protected-access

    def test_desligado_ou_sem_planilha_nao_grava(self):
        antes = self.arq.read_bytes()
        banco.gravar_preferencia(self.c, 'boletos_gravar', '0')
        bid = self._nota(68215)
        self._levar()
        self.assertEqual(self.arq.read_bytes(), antes)
        with self.assertRaises(ValueError):
            tela.levar(self.c, {'id': bid})

    def test_livro_gerado_abre_de_novo(self):
        livro = escrever.Livro(self.arq.read_bytes())
        livro.aba('FEVEREIRO').por(0, [escrever.texto('A')] + [escrever.VAZIA] * 5)
        self.assertEqual(xlsx.ler(io.BytesIO(livro.gerar()))['FEVEREIRO']['A3'], 'A')


if __name__ == '__main__':
    unittest.main()
