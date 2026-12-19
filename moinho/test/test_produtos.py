"""Testes de produtos: cadastro de itens e separação automática ao criar."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesProdutos(Base):
    """produtos"""

    def test_item_novo_e_analisado_com_o_fornecedor(self):
        sid = fornecedores.fornecedor(self.c, 'ZETA ALIMENTOS LTDA', '11222333000181')
        pid = produtos.produto(self.c, 'FRANGO CONGELADO ZETA 1KG', 'UN', sid=sid)
        r = self.c.execute('''SELECT b.nome, m.nome marca FROM analise_item a JOIN bases b ON b.id=a.base_id
                              JOIN marcas m ON m.id=a.marca_id WHERE a.product_id=?''', (pid,)).fetchone()
        self.assertEqual(tuple(r), ('Frango', 'Zeta'))

    def test_item_existente_nao_e_reanalisado(self):
        pid = produtos.produto(self.c, 'LEITE ITALAC 1L', 'UN')
        self.c.execute('UPDATE analise_item SET motivo=? WHERE product_id=?', ('marca', pid))
        self.assertEqual(produtos.produto(self.c, 'LEITE ITALAC 1L', 'UN'), pid)
        self.assertEqual(self.c.execute('SELECT motivo FROM analise_item WHERE product_id=?', (pid,)).fetchone()[0], 'marca')

    def test_importacao_de_nota_separa_os_itens(self):
        fiscal.importar_xml(self.c, nfe(chave(21), [('LEITE ITALAC 1L INTEGRAL C/TAMPA', 6, 5, '04012010')]))
        r = self.c.execute('''SELECT b.nome, a.tamanho FROM analise_item a JOIN products p ON p.id=a.product_id
                              JOIN bases b ON b.id=a.base_id WHERE p.name LIKE 'LEITE ITALAC%' ''').fetchone()
        self.assertEqual(tuple(r), ('Leite', '1 L'))

    def test_migracao_v10_analisa_o_que_ja_existia(self):
        pid = produtos.produto(self.c, 'ACUCAR REFINADO ALTO ALEGRE 5KG', 'UN')
        self.c.execute('DELETE FROM analise_item WHERE product_id=?', (pid,))
        banco._migrar_v10(self.c)   # pylint: disable=protected-access
        self.assertEqual(self.c.execute('SELECT situacao FROM analise_item WHERE product_id=?', (pid,)).fetchone()[0], 'certo')
