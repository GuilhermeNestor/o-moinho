"""Testes de notas (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesNotas(Base):
    """notas"""

    def test_resumo_e_evento_aparecem_nas_notas(self):
        k = chave(21)
        fiscal.importar_xml(self.c, f'<resNFe><chNFe>{k}</chNFe><xNome>Horti</xNome><dhEmi>2026-12-02T08:00:00</dhEmi><vNF>50.00</vNF><cSitNFe>1</cSitNFe></resNFe>'.encode())
        fiscal.importar_xml(self.c, f'<resEvento><chNFe>{k}</chNFe><tpEvento>110110</tpEvento><dhEvento>2026-12-03T09:00:00</dhEvento></resEvento>'.encode())
        self.assertEqual(len(relatorios.notas(self.c, {'tipo': 'resumos'})), 1)
        self.assertEqual(len(relatorios.notas(self.c, {'tipo': 'conferir'})), 1)
        ev = relatorios.notas(self.c, {'tipo': 'eventos'})[0]
        n = relatorios.nota(self.c, {'hash': ev['hash']})
        self.assertEqual(n['dados']['evento'], 'Carta de correção')
        self.assertEqual(len(n['historico']), 1)

    def test_notas_mostra_manuais_e_cupons_so_para_consulta(self):
        fiscal.importar_xml(self.c, nfe(chave(91), [('ARROZ', 1, 20, '')]))
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Feira', 'day': '2026-12-03', 'itens': [{'nome': 'Alface', 'valor': 10, 'area': 'Cozinha'}]})
        d = app.POST['/api/cupom-ler'](self.c, {'texto': cupom_html()})
        fiscal.salvar_despesa(self.c, {'fornecedor': d['mercado'], 'doc': d['doc'], 'day': '2026-12-04', 'ref': d['chave'],
                                       'itens': [{'nome': i['nome'], 'qtd': i['qtd'], 'valor': i['valor'], 'area': 'Cozinha'} for i in d['itens']]})
        q = {'inicio': '2026-12-01', 'fim': '2026-12-31'}
        todas = relatorios.notas(self.c, q)
        self.assertEqual(sorted(n['kind'] for n in todas), ['completa', 'cupom', 'manual'])
        self.assertEqual([n['supplier'] for n in relatorios.notas(self.c, dict(q, tipo='cupons'))], ['IRMAOS MUFFATO E CIA LTDA'])
        self.assertEqual([n['supplier'] for n in relatorios.notas(self.c, dict(q, tipo='manuais'))], ['Feira'])
        self.assertEqual(len(relatorios.notas(self.c, dict(q, tipo='completas'))), 1)
        self.assertEqual([n['supplier'] for n in relatorios.notas(self.c, dict(q, q='feira'))], ['Feira'])
        self.assertTrue(all(n['compra'] for n in todas))
        # listar não cria documento nenhum (nada vai para a SEFAZ)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM documents').fetchone()[0], 1)
