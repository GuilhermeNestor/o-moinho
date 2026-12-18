"""Testes de inicio (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesInicio(Base):
    """inicio"""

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
        self.assertEqual(set(relatorios.inicio(self.c,{})['pendencias']),{'sem_area','notas','duplicadas'})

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
