"""Busca sem acento e por valor, fornecedor do atalho e a lista da fila."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.fiscal import fila

DEZEMBRO = {'inicio': '2026-12-01', 'fim': '2026-12-31'}


class TestesBusca(Base):
    """busca em Compras, Itens e Notas"""

    def lancar(self, fornecedor, item, valor, dia='2026-12-03'):
        return lancar.salvar_despesa(self.c, {'fornecedor': fornecedor, 'day': dia, 'confirmar': True,
                                              'itens': [{'nome': item, 'valor': valor, 'area': 'Cozinha'}]})

    def achadas(self, texto, **q):
        return [x['id'] for x in compras.compras(self.c, {**DEZEMBRO, **q, 'q': texto})['compras']]

    def test_compras_ignora_acento_e_maiusculas(self):
        a = self.lancar('AÇOUGUE DO JOÃO', 'Picanha', 80)
        b = self.lancar('Feira', 'Maçã', 12)
        self.assertEqual(self.achadas('acougue do joao'), [a])
        self.assertEqual(self.achadas('Açougue'), [a])
        self.assertEqual(self.achadas('MACA'), [b])
        self.assertEqual(self.achadas('%'), [])           # caractere comum, não curinga

    def test_compras_busca_por_valor(self):
        a = self.lancar('Mercado', 'Arroz', '315,95')
        b = self.lancar('Frigorífico', 'Carne', '1250,90')
        self.assertEqual(self.achadas('315,95'), [a])
        self.assertEqual(self.achadas('315.95'), [a])
        self.assertEqual(self.achadas('1.250,90'), [b])
        self.assertEqual(self.achadas('R$ 1250,90'), [b])
        self.assertEqual(self.achadas('315,96'), [])
        self.assertEqual(self.achadas('9' * 44), [])      # chave não é valor

    def test_compras_avisa_o_que_esta_fora_do_periodo(self):
        self.lancar('Açougue', 'Picanha', 80, '2026-11-20')
        r = compras.compras(self.c, {**DEZEMBRO, 'q': 'acougue'})
        self.assertEqual((r['quantidade'], r['fora_do_periodo']), (0, 1))
        self.assertEqual(compras.compras(self.c, {**DEZEMBRO, 'q': 'nada disso'})['fora_do_periodo'], 0)
        self.assertEqual(compras.compras(self.c, {'q': 'acougue'})['fora_do_periodo'], 0)

    def test_itens_e_notas_ignoram_acento(self):
        self.lancar('Açougue São José', 'Linguiça', 30)
        self.assertEqual([x['name'] for x in itens.itens(self.c, {**DEZEMBRO, 'q': 'LINGUICA'})], ['Linguiça'])
        self.assertEqual(len(notas.notas(self.c, {**DEZEMBRO, 'q': 'sao jose'})), 1)
        fiscal.importar_xml(self.c, nfe(chave(61), [('CARVAO', 1, 40, '')], nome='Carvoaria Pinhão'))
        self.assertEqual([n['supplier'] for n in notas.notas(self.c, {**DEZEMBRO, 'q': 'PINHAO'})], ['Carvoaria Pinhão'])

    def test_atalho_traz_o_ultimo_fornecedor_da_conta(self):
        self.lancar('Copel antiga', 'Energia elétrica', 100, '2026-10-01')
        self.lancar('Copel', 'ENERGIA ELETRICA', 110, '2026-11-01')
        self.assertEqual(compras.fornecedor_da_conta(self.c, {'nome': 'Energia elétrica'}), {'fornecedor': 'Copel'})
        self.assertEqual(compras.fornecedor_da_conta(self.c, {'nome': 'Internet'}), {'fornecedor': ''})


class TestesListaDaFila(Base):
    """fila: o que aparece e o que o botão Limpar lançadas tira"""

    def test_mostra_a_compra_mais_recentes_primeiro_e_limpa_so_as_lancadas(self):
        cid = lancar.salvar_despesa(self.c, {'fornecedor': 'Horti', 'day': '2026-12-02', 'ref': chave(71),
                                             'itens': [{'nome': 'Alface', 'valor': 10, 'area': 'Cozinha'}]})
        fila.adicionar(self.c, chave(71))                     # já existia
        fila.adicionar(self.c, chave(72))                     # esperando consulta
        itens_fila = app.GET['/api/fila'](self.c, {})['itens']
        self.assertEqual([x['chave'] for x in itens_fila], [chave(72), chave(71)])
        antiga = itens_fila[1]
        self.assertEqual((antiga['fornecedor'], antiga['dia'], antiga['total']), ('Horti', '2026-12-02', 1000))
        self.assertIsNone(itens_fila[0]['fornecedor'])
        r = app.POST['/api/fila/limpar'](self.c, {})
        self.assertEqual([x['chave'] for x in r['itens']], [chave(72)])
        self.assertTrue(self.c.execute('SELECT 1 FROM purchases WHERE id=?', (cid,)).fetchone())
