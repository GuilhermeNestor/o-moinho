"""Testes de inicio (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from datetime import date, timedelta
from moinho.test.apoio import *  # noqa: F401,F403

HOJE = date(2026, 12, 18)


def atras(dias):
    """Data (AAAA-MM-DD) alguns dias antes do 'hoje' fixo dos testes."""
    return (HOJE - timedelta(days=dias)).isoformat()


class TestesInicio(Base):
    """inicio"""

    def setUp(self):
        super().setUp()
        patcher = patch('moinho.telas.base.hoje', return_value=HOJE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def picanha(self, dias_precos):
        for n, (dias, v) in enumerate(dias_precos):
            fiscal.salvar_despesa(self.c, {'fornecedor': f'F{n}', 'day': atras(dias), 'itens': [
                {'nome': 'Picanha', 'qtd': 10, 'unidade': 'KG', 'valor': v * 10, 'area': 'Churrasqueira'}]})

    def test_precos_que_subiram_usam_a_janela_da_media(self):
        self.picanha([(150, 50), (40, 70), (2, 82)])
        periodo = (atras(10), atras(0))
        def alertas():
            return relatorios.precos_subindo(self.c, *periodo)
        self.assertEqual([a['antes'] for a in alertas()], [7000])             # padrão: 3 meses -> só a de 40 dias
        banco.gravar_preferencia(self.c, 'media_meses', '6')
        self.assertEqual([a['antes'] for a in alertas()], [6000])             # 6 meses -> média de 50 e 70
        self.assertAlmostEqual(alertas()[0]['variacao'], 36.7)
        banco.gravar_preferencia(self.c, 'media_meses', 'tudo')
        self.assertEqual([a['antes'] for a in alertas()], [6000])
        banco.gravar_preferencia(self.c, 'media_meses', '1')
        self.assertEqual(alertas(), [])                                       # sem compra na janela: sem alerta
        banco.gravar_preferencia(self.c, 'media_meses', 'tela')
        self.assertEqual(alertas(), [])                                       # a tela só tem a última compra
        self.assertEqual([a['antes'] for a in relatorios.precos_subindo(self.c, atras(60), atras(0))], [7000])
        banco.gravar_preferencia(self.c, 'media_meses', '6')
        self.assertEqual(len(relatorios.inicio(self.c, {'inicio': periodo[0], 'fim': periodo[1]})['precos']), 1)

    def test_pendencia_fila_conta_so_na_fila_e_resumo(self):
        self.assertEqual(relatorios.inicio(self.c, {})['pendencias']['fila'], 0)
        for n, situacao in enumerate(['na_fila', 'na_fila', 'resumo', 'erro', 'lancada', 'ja_existia', 'consultando']):
            self.c.execute('INSERT INTO fila_sefaz(chave, adicionada, situacao, atualizada) VALUES(?,?,?,?)',
                           (f'{n:044d}', '2026-12-01', situacao, '2026-12-01'))
        self.assertEqual(relatorios.inicio(self.c, {})['pendencias']['fila'], 3)

    def test_entradas_invalidas(self):
        for q in ({'inicio': '2026-02-31'}, {'fim': 'abc'}, {'inicio': '31/12/2026'}):
            with self.assertRaises(ValueError, msg=str(q)):
                relatorios.inicio(self.c, q)
        r = relatorios.inicio(self.c, {'inicio': '2026-12-31', 'fim': '2026-12-01'})   # período invertido: vazio
        self.assertEqual((r['compras'], r['total']), (0, 0))
        self.assertEqual(relatorios.inicio(self.c, {})['precos'], [])

    def test_g8_preco_subiu(self):
        for n, (d, v) in enumerate([('2026-11-05', 70), ('2026-11-20', 72), ('2026-12-05', 82)]):
            fiscal.salvar_despesa(self.c, {'fornecedor': f'F{n}', 'day': d, 'itens': [{'nome': 'Picanha', 'qtd': 10, 'unidade': 'KG', 'valor': v * 10, 'area': 'Churrasqueira'}]})
        alertas = relatorios.precos_subindo(self.c, '2026-12-01', '2026-12-31')
        self.assertEqual((alertas[0]['nome'], alertas[0]['antes'], alertas[0]['agora']), ('Picanha', 7100, 8200))
        self.assertAlmostEqual(alertas[0]['variacao'], 15.5)

    def test_g10_comparacao_com_mesmos_dias(self):
        from datetime import date
        h = date(2026, 12, 13)
        self.assertEqual(relatorios.periodo_anterior('2026-12-01', '2026-12-31', h), ('2026-11-01', '2026-11-13', '2026-12-13'))
        self.assertEqual(relatorios.periodo_anterior('2026-01-01', '2026-12-31', h), ('2025-01-01', '2025-12-13', '2026-12-13'))
        self.assertEqual(relatorios.periodo_anterior('2026-11-01', '2026-11-30', h), ('2026-10-01', '2026-10-30', '2026-11-30'))
        self.assertEqual(relatorios.periodo_anterior('2026-12-04', '2026-12-10', h), ('2026-11-27', '2026-12-03', '2026-12-10'))
        self.assertEqual(relatorios.periodo_anterior('2026-03-01', '2026-03-31', date(2026, 3, 31)), ('2026-02-01', '2026-02-28', '2026-03-31'))

    def test_sem_aba_financeira(self):
        html = (config.WEB/'index.html').read_text(encoding='utf-8')
        self.assertNotIn('/api/agenda',app.GET)
        for texto in ('Contas a pagar','paginaPagar',"ir('pagar')",'data-p="pagar"'):
            self.assertNotIn(texto,html)
        self.assertIn('data-p="precos"',html)
        self.assertIn('id="iarea"',html)
        self.assertEqual(set(relatorios.inicio(self.c,{})['pendencias']),{'sem_area','notas','duplicadas','fila',
                         'boletos_vencidos','boletos_semana','sem_boleto',
                         'vencendo','canceladas'})

    def test_sem_pagamento_no_sistema(self):
        html = (config.WEB/'index.html').read_text(encoding='utf-8')
        for texto in ('Registrar pagamento','Falta pagar','Vencimentos','pagamento-remover','Pago em compras','Em aberto nas compras'):
            self.assertNotIn(texto,html)
        for rota in ('/api/pagamento','/api/vencimentos','/api/pagamento-remover'):
            self.assertNotIn(rota,app.POST)
        self.assertFalse(hasattr(fiscal,'pagar'))
        i = relatorios.inicio(self.c,{})
        for chave_ in ('pago','aberto','juros','descontos'):
            self.assertNotIn(chave_,i)
        self.assertNotIn('payments',{r[0] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table'")})
