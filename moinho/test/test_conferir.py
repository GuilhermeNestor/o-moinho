"""Lista "Para conferir" de Lançar despesa: boleto, área, notas e chaves paradas numa lista só. Dados fictícios."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import
from moinho.telas import boletos
from moinho.telas.conferir import conferir
from moinho.test.apoio import *  # noqa: F401,F403


class TestesConferir(Base):
    """Uma linha por compra, com tudo o que falta nela."""

    def _nota(self, n, item='ARROZ', dia='2026-12-01'):
        fiscal.importar_xml(self.c, nfe(chave(n), [(item, 1, 100, '')], dia=dia))
        return self.c.execute('SELECT id FROM purchases WHERE ref=?', (chave(n),)).fetchone()[0]

    def _na_fila(self, n, situacao):
        self.c.execute('INSERT INTO fila_sefaz(chave, adicionada, situacao, atualizada) VALUES(?,?,?,?)',
                       (chave(n), '2026-12-01', situacao, '2026-12-01'))

    def _compras(self):
        return {x['id']: x for x in conferir(self.c, {})['compras']}

    def test_vazio(self):
        self.assertEqual(conferir(self.c, {}), {'compras': [], 'notas': [], 'resumos': {}, 'lancadas': {}})

    def test_boleto_e_area_na_mesma_linha_e_somem_quando_resolvidos(self):
        cid = self._nota(800, 'XPTO ZZZ', '2026-12-02')
        outra = self._nota(801, 'ARROZ', '2026-12-03')
        self.c.execute("UPDATE products SET area='Cozinha' WHERE name LIKE '%ARROZ%' COLLATE NOCASE")
        linha = self._compras()[cid]
        self.assertEqual((linha['sem_boleto'], linha['sem_area'], linha['total']), (True, 1, 10000))
        self.assertEqual(self._compras()[outra]['sem_area'], 0)
        self.assertEqual([x['id'] for x in conferir(self.c, {})['compras']], [outra, cid])   # a mais nova primeiro
        boletos.dispensar(self.c, {'purchase_id': cid})
        self.assertFalse(self._compras()[cid]['sem_boleto'])
        self.c.execute("UPDATE products SET area='Cozinha'")
        self.assertNotIn(cid, self._compras())

    def test_despesa_a_mao_sem_area_entra_e_area_so_da_compra_resolve(self):
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Feira', 'day': '2026-12-04', 'itens': [
            {'nome': 'Coisa nova', 'qtd': 1, 'valor': 10}]})
        self.assertEqual((self._compras()[cid]['sem_area'], self._compras()[cid]['nf']), (1, ''))
        item = self.c.execute('SELECT id FROM items WHERE purchase_id=?', (cid,)).fetchone()[0]
        self.c.execute('INSERT INTO item_area VALUES(?,?)', (item, 'Cozinha'))
        self.assertNotIn(cid, self._compras())

    def test_compra_fora_dos_gastos_nao_entra(self):
        cid = self._nota(802, 'XPTO ZZZ')
        self.c.execute("UPDATE purchases SET status='excluded' WHERE id=?", (cid,))
        self.assertNotIn(cid, self._compras())

    def test_chave_parada_mostra_o_resumo_uma_vez_e_sai_quando_lancada_a_mao(self):
        self._na_fila(803, 'erro')
        self._na_fila(804, 'na_fila')
        for n in (803, 805):
            self.c.execute('INSERT INTO documents(hash, ref, kind, day, supplier, total, xml, reviewed)'
                           ' VALUES(?,?,?,?,?,?,?,0)', (f'h{n}', chave(n), 'resumo', '2026-12-01', 'Forn', 5000, b''))
        r = conferir(self.c, {})
        self.assertEqual([n['ref'] for n in r['notas']], [chave(805)])          # a da fila não aparece duas vezes
        self.assertEqual(r['resumos'][chave(803)]['total'], 5000)
        self.assertEqual(r['lancadas'], {})
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': 'Forn', 'day': '2026-12-01', 'ref': chave(803), 'itens': [
            {'nome': 'Arroz', 'qtd': 1, 'valor': 50, 'area': 'Cozinha'}]})
        self.assertEqual(conferir(self.c, {})['lancadas'], {chave(803): cid})
