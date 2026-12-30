"""Boletos: parcelas das notas, notas sem boleto, pagamento por data (mês da empresa) e a planilha do
financeiro (datas e valores digitados errado, casamento com as notas, reler sem duplicar). Dados fictícios."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import
import shutil
import tempfile
from datetime import date, timedelta

from moinho.boletos import importar as imp, planilha
from moinho.boletos.notas import registrar_nota, sincronizar
from moinho.telas import boletos as tela, configuracoes
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.test.test_vendas import _serial, escrever_xlsx

HOJE = date(2026, 12, 23)


def cobranca(parcelas=(), forma='15', prazo='1'):
    dup = ''.join(f'<dup><nDup>{n}</nDup><dVenc>{v}</dVenc><vDup>{x}</vDup></dup>' for n, v, x in parcelas)
    return (f'<cobr>{dup}</cobr>' if dup else '') + (
        f'<pag><detPag><indPag>{prazo}</indPag><tPag>{forma}</tPag><vPag>1</vPag></detPag></pag>')


def aba(linhas, col='ABCDEF', cab=2, cel=None):
    """linhas = [(empresa, produto, nf, valor, vencimento, status)] no formato da planilha do financeiro."""
    cel = {} if cel is None else cel
    for c, t in zip(col, ('EMPRESA', None, 'NOTA FISCAL', 'VALOR', 'VENCIMETO', 'STATUS')):
        if t:
            cel[f'{c}{cab}'] = t
    for i, lin in enumerate(linhas, cab + 1):
        for c, v in zip(col, lin):
            if v is not None:
                cel[f'{c}{i}'] = _serial(v) if isinstance(v, date) else v
    return cel


def ler(abas, nome='boletos', hoje=HOJE, inicio=7):
    return planilha.interpretar({k: {c: str(v) for c, v in cel.items()} for k, cel in abas.items()}, nome, inicio, hoje)


class TestesNotas(Base):
    """Boletos criados a partir das NF-e."""

    def _nota(self, n, extra, valor=100, **k):
        fiscal.importar_xml(self.c, nfe(chave(n), [('ARROZ', 1, valor, '')], extra=extra, **k))
        return self.c.execute('SELECT id FROM purchases WHERE ref=?', (chave(n),)).fetchone()[0]

    def _boletos(self, cid):
        return [tuple(r) for r in self.c.execute(
            'SELECT parcela, vencimento, valor, situacao FROM boletos WHERE purchase_id=? ORDER BY parcela', (cid,))]

    def _situacao(self, cid):
        return self.c.execute('SELECT situacao FROM boletos_notas WHERE purchase_id=?', (cid,)).fetchone()[0]

    def test_cada_parcela_vira_um_boleto(self):
        cid = self._nota(700, cobranca([('001', '2027-01-05', '60.00'), ('002', '2027-02-05', '40.00')]))
        self.assertEqual(self._boletos(cid), [('001', '2027-01-05', 6000, 'pendente'), ('002', '2027-02-05', 4000, 'pendente')])
        self.assertEqual(self._situacao(cid), 'boleto')
        registrar_nota(self.c, cid)
        self.assertEqual(len(self._boletos(cid)), 2)

    def test_parcela_com_numero_repetido_nao_se_perde(self):
        cid = self._nota(701, cobranca([('1', '2027-01-05', '60.00'), ('1', '2027-02-05', '40.00')]))
        self.assertEqual(sum(b[2] for b in self._boletos(cid)), 10000)

    def test_sem_boleto_avisa_e_a_vista_nao(self):
        prazo = self._nota(702, cobranca(forma='15'))
        sem_forma = self._nota(703, '')
        dinheiro = self._nota(704, cobranca(forma='01', prazo='0'))
        pix = self._nota(705, cobranca(forma='17'))
        outros_a_vista = self._nota(706, cobranca(forma='99', prazo='0'))
        brinde = self._nota(707, '', cfop='5910')
        avisos = {n['id'] for n in tela.notas_sem_boleto(self.c)}
        self.assertTrue({prazo, sem_forma} <= avisos)
        self.assertFalse({dinheiro, pix, outros_a_vista, brinde} & avisos)

    def test_vencimento_escrito_no_texto_da_nota(self):
        def texto(*parcelas):
            t = ' '.join(f'FATURA: 0001 - 123-{i} VECTO: {d} VALOR: {v}' for i, (d, v) in enumerate(parcelas, 1))
            return cobranca(forma='90') + f'<infAdic><infAdFisco>VENDA: 100,00 / {t}   </infAdFisco></infAdic>'
        uma = self._nota(713, texto(('2026-12-02', '100.00')))
        duas = self._nota(714, texto(('2026-12-02', '60.00'), ('2027-01-02', '40.00')))
        nao_fecha = self._nota(715, texto(('2026-12-02', '99.00')))
        data_errada = self._nota(716, texto(('2026-13-02', '100.00')))
        self.assertEqual(self._boletos(uma), [('1', '2026-12-02', 10000, 'pendente')])
        self.assertEqual([b[1:3] for b in self._boletos(duas)], [('2026-12-02', 6000), ('2027-01-02', 4000)])
        self.assertEqual({n['id'] for n in tela.notas_sem_boleto(self.c)} & {uma, duas, nao_fecha, data_errada},
                         {nao_fecha, data_errada})

    def test_nota_que_estava_no_aviso_e_lida_de_novo_ao_abrir(self):
        extra = '<infAdic><infAdFisco>VECTO: 2026-12-02 VALOR: 100.00</infAdFisco></infAdic>'
        antiga, a_mao = self._nota(717, extra), self._nota(718, extra)
        self.c.execute('DELETE FROM boletos')
        self.c.execute("UPDATE boletos_notas SET situacao='sem_boleto'")
        tela.salvar(self.c, {'purchase_id': a_mao, 'empresa': 'Fornecedor', 'valor': '100,00', 'vencimento': '2026-12-05'})
        self.assertEqual(sincronizar(self.c), 1)
        self.assertEqual((len(self._boletos(antiga)), len(self._boletos(a_mao))), (1, 1))
        self.assertEqual(sincronizar(self.c), 0)

    def test_dispensar_ou_lancar_boleto_tira_o_aviso(self):
        a, b = self._nota(708, ''), self._nota(709, '')
        tela.dispensar(self.c, {'purchase_id': a})
        tela.salvar(self.c, {'purchase_id': b, 'empresa': 'Fornecedor', 'valor': '100,00', 'vencimento': '2027-01-10'})
        self.assertFalse({a, b} & {n['id'] for n in tela.notas_sem_boleto(self.c)})
        with self.assertRaises(ValueError):
            tela.dispensar(self.c, {'purchase_id': a})

    def test_compra_excluida_sai_de_a_pagar(self):
        cid = self._nota(710, cobranca([('1', '2027-01-05', '100.00')]))

        def ids():
            return {b['purchase_id'] for b in tela.boletos(self.c, {})['a_pagar']}
        self.assertIn(cid, ids())
        self.c.execute("UPDATE purchases SET status='excluded' WHERE id=?", (cid,))
        self.assertNotIn(cid, ids())

    def test_notas_antigas_ganham_boleto_ao_abrir_o_programa(self):
        cid = self._nota(711, cobranca([('1', '2027-01-05', '100.00')]))
        self.c.execute('DELETE FROM boletos')
        self.c.execute('DELETE FROM boletos_notas')
        self.assertGreaterEqual(sincronizar(self.c), 1)
        self.assertEqual(len(self._boletos(cid)), 1)
        self.assertEqual(sincronizar(self.c), 0)

    def test_boleto_nao_muda_o_total_de_gastos(self):
        antes = relatorios.inicio(self.c, {})['total']
        cid = self._nota(712, cobranca([('1', '2026-12-20', '100.00')]))
        bid = self.c.execute('SELECT id FROM boletos WHERE purchase_id=?', (cid,)).fetchone()[0]
        tela.pagar(self.c, {'id': bid, 'dia': '2026-12-20'})
        self.assertEqual(relatorios.inicio(self.c, {})['total'], antes + 10000)


class TestesPagamento(Base):
    """Pagar, desfazer e o mês da empresa (de 7 a 6)."""

    def setUp(self):
        super().setUp()
        banco.definir_inicio_mes(self.c, 7)

    def _conta(self, venc='2026-12-08', valor='250,00', empresa='Luz'):
        return tela.salvar(self.c, {'empresa': empresa, 'valor': valor, 'vencimento': venc})['id']

    def test_o_mes_e_o_da_data_do_pagamento(self):
        a, b = self._conta(), self._conta(empresa='Internet')
        self.assertEqual(tela.pagar(self.c, {'id': a, 'dia': '2026-12-03'})['mes'], '2026-11')
        self.assertEqual(tela.pagar(self.c, {'id': b, 'dia': '2026-12-09'})['mes'], '2026-12')
        nov = tela.boletos(self.c, {'mes': '2026-11'})
        self.assertEqual((nov['inicio'], nov['fim']), ('2026-11-07', '2026-12-06'))
        self.assertIn(a, [x['id'] for x in nov['pagos']])
        self.assertNotIn(b, [x['id'] for x in nov['pagos']])

    def test_logo_depois_da_virada_pode_contar_no_mes_anterior(self):
        a = self._conta()
        self.assertEqual(tela.pagar(self.c, {'id': a, 'dia': '2026-12-07', 'mes_anterior': True})['mes'], '2026-11')
        tela.desfazer(self.c, {'id': a})
        with self.assertRaises(ValueError):
            tela.pagar(self.c, {'id': a, 'dia': '2026-12-12', 'mes_anterior': True})

    def test_janeiro_antes_do_dia_7_e_dezembro(self):
        self.assertEqual(planilha.mes_do_dia(date(2027, 1, 6), 7), '2026-12')
        self.assertEqual(planilha.mes_do_dia(date(2027, 1, 7), 7), '2027-01')

    def test_valor_pago_diferente_e_desfazer(self):
        a = self._conta()
        tela.pagar(self.c, {'id': a, 'dia': '2026-12-03', 'valor': '255,50'})
        r = self.c.execute('SELECT valor, valor_pago FROM boletos WHERE id=?', (a,)).fetchone()
        self.assertEqual(tuple(r), (25000, 25550))
        tela.desfazer(self.c, {'id': a})
        r = self.c.execute('SELECT situacao, pago_em, mes, valor_pago FROM boletos WHERE id=?', (a,)).fetchone()
        self.assertEqual(tuple(r), ('pendente', None, None, None))

    def test_recusa_pagar_duas_vezes_e_no_futuro(self):
        a = self._conta()
        with self.assertRaises(ValueError):
            tela.pagar(self.c, {'id': a, 'dia': (date.today() + timedelta(days=1)).isoformat()})
        tela.pagar(self.c, {'id': a, 'dia': '2026-12-03'})
        with self.assertRaises(ValueError):
            tela.pagar(self.c, {'id': a, 'dia': '2026-12-03'})

    def test_pagar_varios_e_desfazer_varios(self):
        ids = [self._conta(empresa=e) for e in ('Luz', 'Internet', 'Gás')]
        r = tela.pagar_varios(self.c, {'ids': ids + ids[:1], 'dia': '2026-12-03'})
        self.assertEqual((r['n'], r['mes']), (3, '2026-11'))
        pagos = {b['id']: b['valor_pago'] for b in tela.boletos(self.c, {'mes': '2026-11'})['pagos']}
        self.assertEqual([pagos[i] for i in ids], [25000] * 3)
        self.assertEqual(tela.desfazer_varios(self.c, {'ids': ids})['n'], 3)
        abertos = [b['id'] for b in tela.boletos(self.c, {'mes': '2026-11'})['a_pagar']]
        self.assertTrue(set(ids) <= set(abertos))

    def test_pagar_varios_e_tudo_ou_nada(self):
        a, b = self._conta(), self._conta(empresa='Internet')
        tela.pagar(self.c, {'id': b, 'dia': '2026-12-03'})
        self.c.commit()
        with self.assertRaises(ValueError):
            with banco.transacao() as c:        # é assim que o servidor chama cada rota
                tela.pagar_varios(c, {'ids': [a, b], 'dia': '2026-12-03'})
        self.assertEqual(self.c.execute('SELECT situacao FROM boletos WHERE id=?', (a,)).fetchone()[0], 'pendente')
        for errado in ({'ids': [], 'dia': '2026-12-03'}, {'dia': '2026-12-03'}, {'ids': [a]}, {'ids': list(range(1, 102)), 'dia': '2026-12-03'}):
            with self.assertRaises(ValueError):
                tela.pagar_varios(self.c, errado)
        self.c.execute('DELETE FROM boletos WHERE id IN (?,?)', (a, b))      # foi confirmado no banco comum dos testes
        self.c.execute("DELETE FROM preferencias WHERE chave='inicio_mes'")
        self.c.commit()

    def test_calendario_mostra_pago_pelo_vencimento(self):
        a = self._conta(venc='2026-12-08')
        tela.pagar(self.c, {'id': a, 'dia': '2026-12-03'})
        dez = tela.boletos(self.c, {'mes': '2026-12'})
        self.assertIn(a, [b['id'] for b in dez['quitados']])
        self.assertNotIn(a, [b['id'] for b in dez['pagos']])

    def test_pagamento_parecido_avisa_e_historico(self):
        hoje = date.today()
        pago, igual = self._conta(venc=hoje.isoformat(), empresa='Gelo'), self._conta(venc=hoje.isoformat(), empresa='Gelo')
        outro, valor = self._conta(venc=hoje.isoformat(), empresa='Lenha'), self._conta(venc=hoje.isoformat(), empresa='Gelo', valor='90,00')
        tela.pagar(self.c, {'id': pago, 'dia': (hoje - timedelta(days=5)).isoformat()})
        parecido = {b['id']: b['parecido'] for b in tela.boletos(self.c, {})['a_pagar']}
        self.assertEqual((parecido[igual], parecido[outro], parecido[valor]), ((hoje - timedelta(days=5)).isoformat(), '', ''))
        h = tela.fornecedor(self.c, {'empresa': 'Gelo'})
        self.assertEqual((h['n'], h['total'], [b['id'] for b in h['pagos']]), (1, 25000, [pago]))

    def test_repetir_conta_no_mes_seguinte(self):
        a = self._conta(venc='2026-12-31')
        r = tela.repetir(self.c, {'id': a})
        self.assertEqual(r['vencimento'], '2027-01-31')
        self.assertEqual(tela.repetir(self.c, {'id': r['id']})['vencimento'], '2027-02-28')
        with self.assertRaises(ValueError):
            tela.repetir(self.c, {'id': a})

    def test_avisos_do_inicio(self):
        antes = tela.pendencias(self.c, HOJE)
        for venc in ('2026-12-22', '2026-12-23', '2026-12-30', '2026-12-31'):
            self._conta(venc=venc, empresa=venc)
        p = tela.pendencias(self.c, HOJE)
        self.assertEqual(p['boletos_vencidos'] - antes['boletos_vencidos'], 1)
        self.assertEqual(p['boletos_semana'] - antes['boletos_semana'], 2)


class TestesPlanilha(unittest.TestCase):
    """planilha.interpretar"""

    def test_aba_define_o_mes_e_nao_o_vencimento(self):
        r = ler({'NOVEMBRO': aba([('LUZ', None, None, 100, date(2026, 12, 8), 'pago 03/12'),
                                  ('GAS', None, None, 50, date(2026, 12, 9), 'PAG 07/12')])})
        self.assertEqual([(b['mes'], b['pago_em']) for b in r['boletos']],
                         [('2026-11', date(2026, 12, 3)), ('2026-11', date(2026, 12, 7))])
        self.assertEqual(r['avisos'], [])

    def test_status(self):
        linhas = [(f'E{i}', None, None, 10 + i, date(2026, 12, 20), s) for i, s in
                  enumerate(('pg 17/12', 'PAGO', 'pendente', None, 'cancelado', 'pago/agendado18/12'))]
        r = ler({'DEZEMBRO-26': aba(linhas)})
        self.assertEqual([b['pago'] for b in r['boletos']], [True, True, False, False, True])
        self.assertEqual(r['boletos'][1]['pago_em'], date(2026, 12, 20))
        self.assertTrue(any('sem a data do pagamento' in a for a in r['avisos']))

    def test_data_de_pagamento_impossivel_vale_o_dia(self):
        r = ler({'JULHO': aba([('JBS', None, None, 10, date(2026, 8, 3), 'pago 31/01')])})
        self.assertEqual(r['boletos'][0]['pago_em'], date(2026, 7, 31))
        self.assertEqual(len(r['avisos']), 1)

    def test_ano_do_vencimento_trocado_na_virada(self):
        r = ler({'DEZEMBRO-26': aba([('DOCES', None, 123, 10, date(2026, 1, 14), None)])})
        self.assertEqual(r['boletos'][0]['vencimento'], date(2027, 1, 14))

    def test_ano_segue_a_ordem_das_abas(self):
        def a(d):
            return aba([('X', None, None, 10, d, 'pago')])
        r = ler({'DEZEMBRO': a(date(2025, 12, 20)), 'JANEIRO': a(date(2026, 1, 20)),
                 'FEVEREIRO': a(date(2026, 2, 20)), 'DEZEMBRO-26': a(date(2026, 12, 20))})
        self.assertEqual([x['mes'] for x in r['abas']], ['2025-12', '2026-01', '2026-02', '2026-12'])
        r = ler({'JANEIRO': a(None)}, nome='boletos-2027')
        self.assertEqual(r['abas'][0]['mes'], '2027-01')

    def test_valores_digitados_como_texto(self):
        casos = {'1079.3': (107930, True), '1.079,30': (107930, True), '1,079,30': (107930, False), '360': (36000, True),
                 '1090,17 desconto de 215,00': (109017, False), '539.95000000000005': (53995, True), 'R$ 25,5': (2550, True),
                 '-': (None, False), '': (None, False)}
        for texto, esperado in casos.items():
            self.assertEqual(planilha.ler_valor(texto), esperado, texto)

    def test_colunas_mudam_de_lugar_e_lembretes_do_topo_ficam_fora(self):
        cel = {'A1': 'BOLETOS', **aba([('CHINELOS', None, None, 99, date(2026, 7, 24), None)])}
        aba([('SPAL', 'refri', 5899229, 20, date(2026, 7, 10), 'pago 10/07')], cab=6, cel=cel)
        r = ler({'JULHO': cel})
        self.assertEqual([(b['empresa'], b['descricao'], b['nf']) for b in r['boletos']], [('SPAL', 'refri', '5899229')])
        antiga = {'A2': 'EMPRESA', 'B2': 'VALOR', 'C2': 'VENCIMETO', 'D2': 'STATUS',
                  'A3': 'SPAL', 'B3': 5, 'C3': _serial(date(2026, 1, 12)), 'D3': 'pago08/01', 'B9': 5}
        self.assertEqual([b['valor'] for b in ler({'JANEIRO': antiga})['boletos']], [500])

    def test_em_aberto_repetido_conta_uma_vez_e_antigo_vira_aviso(self):
        aberto = ('AMBEV', None, 77, 30, date(2026, 12, 9), None)
        r = ler({'NOVEMBRO': aba([aberto]), 'DEZEMBRO': aba([aberto, ('GAS', None, None, 5, date(2026, 12, 28), None)])})
        self.assertEqual([(b['empresa'], b['mes']) for b in r['boletos']], [('AMBEV', '2026-12'), ('GAS', '2026-12')])
        r = ler({'JUNHO': aba([('VELHO', None, None, 5, date(2026, 6, 20), None)])})
        self.assertEqual(r['boletos'], [])
        self.assertIn('antigo', r['avisos'][0])

    def test_tabela_de_pagos_ao_lado(self):
        pago = ('LUZ', None, None, 100, date(2027, 1, 20), 'PAGO 18/01')
        aberto = ('GAS', None, None, 50, date(2027, 1, 25), 'PENDENTE')
        hoje = date(2027, 1, 22)
        movida = aba([aberto])
        aba([pago], col='JKLMNO', cel=movida)            # com macro: o pago só existe à direita
        copia = aba([pago, aberto])
        aba([pago], col='JKLMNO', cel=copia)             # com fórmula: a direita repete a esquerda
        for cel in (movida, copia):
            r = ler({'JANEIRO': cel}, nome='boletos-2027', hoje=hoje)
            self.assertEqual(sorted((b['empresa'], b['pago']) for b in r['boletos']), [('GAS', False), ('LUZ', True)])
        r = ler({'JANEIRO': aba([pago]), 'PAGOS JANEIRO': aba([pago])}, nome='boletos-2027', hoje=hoje)
        self.assertEqual(len(r['boletos']), 1)


class TestesImportarPlanilha(Base):
    """Casar com as notas e reler."""

    def setUp(self):
        super().setUp()
        self.pasta = Path(tempfile.mkdtemp(prefix='moinho-boletos-'))
        self.arq = self.pasta / 'boletos.xlsx'
        banco.definir_inicio_mes(self.c, 7)
        for n, venc, valor in ((720, '2026-12-08', 100), (721, '2026-12-10', 200), (722, '2026-12-28', 300)):
            fiscal.importar_xml(self.c, nfe(chave(n), [('ARROZ', 1, valor, '')], nome='CRBS COMERCIO',
                                            extra=cobranca([('1', venc, f'{valor}.00')])))
        self.linhas = [('AMBEV', None, 720, 100, date(2026, 12, 8), 'pago 03/12'),
                       ('CRBS', None, None, 200, date(2026, 12, 11), 'pago 04/12'),
                       ('LUZ', None, None, 1250.7, None, 'PAGO 3/12')]

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)
        super().tearDown()

    def _ler(self, linhas=None):
        escrever_xlsx(self.arq, {'NOVEMBRO': aba(linhas or self.linhas)})
        return imp.importar(self.c, str(self.arq), 7, HOJE)

    def _da_nota(self, n):
        return self.c.execute('''SELECT b.* FROM boletos b JOIN purchases p ON p.id=b.purchase_id WHERE p.ref=?''',
                              (chave(n),)).fetchone()

    def test_casa_com_a_nota_e_nao_duplica_ao_reler(self):
        r = self._ler()
        self.assertEqual((r['lidos'], r['com_nota']), (3, 2))
        self._ler()
        d = tela.boletos(self.c, {'mes': '2026-11'})
        self.assertEqual(d['totais']['pagos'], {'n': 3, 'total': 155070})
        self.assertEqual(d['totais']['pagos_com_nota'], 30000)
        self.assertEqual((self._da_nota(720)['situacao'], self._da_nota(720)['pago_em']), ('pago', '2026-12-03'))
        self.assertEqual(self._da_nota(722)['situacao'], 'pendente')

    def test_taxa_do_boleto_e_numero_abreviado(self):
        linhas = [('AMBEV', None, 720, 101.55, date(2026, 12, 8), 'pago 03/12')]
        self.assertEqual(self._ler(linhas)['com_nota'], 0)        # 720: número curto demais para aceitar valor diferente
        fiscal.importar_xml(self.c, nfe(chave(68169), [('ARROZ', 1, 1000, '')], nome='CRBS COMERCIO',
                                        extra=cobranca([('1', '2026-12-07', '1000.00')])))
        self.assertEqual(self._ler([('AMBEV', None, 68169, 1001.55, date(2026, 12, 7), 'pago 07/12')])['com_nota'], 1)
        self.assertEqual((self._da_nota(68169)['valor'], self._da_nota(68169)['valor_pago']), (100000, 100155))
        self.assertEqual(self._ler([('AMBEV', None, 169, 1000, date(2026, 12, 7), 'pago 07/12')])['com_nota'], 1)

    def test_deixou_de_ser_pago_na_planilha(self):
        self._ler()
        self._ler([self.linhas[0][:5] + (None,)])
        self.assertEqual(self._da_nota(720)['situacao'], 'pendente')
        self.assertEqual(self._da_nota(721)['situacao'], 'pendente')

    def test_pago_no_programa_nao_e_mexido_pela_planilha(self):
        tela.pagar(self.c, {'id': self._da_nota(720)['id'], 'dia': '2026-12-10'})
        self._ler()
        self.assertEqual((self._da_nota(720)['pago_em'], self._da_nota(720)['mes']), ('2026-12-10', '2026-12'))

    def test_o_que_vem_da_planilha_se_altera_na_planilha(self):
        self._ler()
        banco.gravar_preferencia(self.c, 'boletos_planilha', str(self.arq))
        banco.gravar_preferencia(self.c, 'boletos_gravar', '0')
        with self.assertRaises(ValueError):
            tela.desfazer(self.c, {'id': self._da_nota(720)['id']})
        banco.gravar_preferencia(self.c, 'boletos_planilha', '')
        tela.desfazer(self.c, {'id': self._da_nota(720)['id']})

    def test_planilha_errada_nao_apaga_o_que_ja_foi_lido(self):
        self._ler()
        escrever_xlsx(self.arq, {'Planilha1': {'A1': 'OUTRA COISA'}})
        with self.assertRaises(ValueError):
            imp.importar(self.c, str(self.arq), 7, HOJE)
        self.assertEqual(self._da_nota(720)['situacao'], 'pago')

    def test_planilha_em_branco_e_aceita_e_limpa_a_leitura_anterior(self):
        self._ler()
        escrever_xlsx(self.arq, {'JANEIRO': aba([]), 'FEVEREIRO': aba([])})
        r = imp.importar(self.c, str(self.arq), 7, HOJE)
        self.assertEqual((r['lidos'], r['abas']), (0, []))
        self.assertIn('em branco', r['avisos'][0])
        self.assertEqual(self._da_nota(720)['situacao'], 'pendente')
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM boletos WHERE origem='planilha'").fetchone()[0], 0)

    def test_nota_nova_pede_nova_leitura(self):
        self._ler()
        self.c.execute("UPDATE boletos SET criado='2999-01-01T00:00:00' WHERE id=?", (self._da_nota(722)['id'],))
        self.assertTrue(imp.leitura(self.c, str(self.arq))['pendente'])

    def test_pendente_quando_a_planilha_muda_ou_some(self):
        self._ler()
        self.assertFalse(imp.leitura(self.c, str(self.arq))['pendente'])
        self._ler(self.linhas[:2])
        escrever_xlsx(self.arq, {'NOVEMBRO': aba(self.linhas * 2)})
        self.assertTrue(imp.leitura(self.c, str(self.arq))['pendente'])
        self.arq.unlink()
        self.assertIn('não foi encontrada', imp.leitura(self.c, str(self.arq))['erro'])

    def test_configuracao_so_aceita_arquivo_do_excel(self):
        escrever_xlsx(self.arq, {'A': {}})
        self.assertEqual(configuracoes.salvar(self.c, {'boletos_planilha': f'"{self.arq}"'})['boletos_planilha'], str(self.arq))
        for ruim in ('https://1drv.ms/x/abc', str(self.pasta), str(self.pasta / 'nao-existe.xlsx'), 'boletos.xlsx'):
            with self.assertRaises(ValueError):
                configuracoes.salvar(self.c, {'boletos_planilha': ruim})
