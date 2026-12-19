"""Testes de fornecedores: agrupamento das filiais pela raiz do CNPJ."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403

MATRIZ, FILIAL = '11222333000181', '11222333000263'


class TestesFornecedores(Base):
    """fornecedores"""

    def test_raiz_do_cnpj(self):
        self.assertEqual(fornecedores.raiz_cnpj('11.222.333/0001-81'), '11222333')
        self.assertEqual(fornecedores.raiz_cnpj(FILIAL), '11222333')
        self.assertEqual(fornecedores.raiz_cnpj(''), '')
        self.assertEqual(fornecedores.raiz_cnpj('12345678901'), '')   # CPF não tem filial

    def test_filiais_ficam_no_mesmo_grupo_e_nada_e_apagado(self):
        a = fornecedores.fornecedor(self.c, 'EMPRESA TESTE COOPERATIVA', MATRIZ)
        b = fornecedores.fornecedor(self.c, 'EMPRESA TESTE COOPERATIVA', FILIAL)
        d = fornecedores.fornecedor(self.c, 'OUTRA EMPRESA LTDA', '12345678000195')
        self.assertEqual(len({a, b, d}), 3)
        grupos = fornecedores.agrupar_por_raiz(self.c, 'teste cooperativa')
        self.assertEqual(len(grupos), 1)
        self.assertEqual(sorted(grupos[0]['ids']), sorted([a, b]))
        self.assertEqual(grupos[0]['raiz'], '11222333')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM suppliers WHERE name LIKE ?',
                                        ('EMPRESA TESTE%',)).fetchone()[0], 2)

    def test_cadastro_sem_cnpj_entra_no_grupo_da_empresa(self):
        a = fornecedores.fornecedor(self.c, 'EMPRESA TESTE COOPERATIVA', MATRIZ)
        self.c.execute("INSERT INTO suppliers(name, doc, kind) VALUES('Empresa Teste Cooperativa', '', 'PJ')")
        sem = self.c.execute("SELECT id FROM suppliers WHERE doc=''  AND name='Empresa Teste Cooperativa'").fetchone()[0]
        grupos = fornecedores.agrupar_por_raiz(self.c, 'empresa teste')
        self.assertEqual(sorted(grupos[0]['ids']), sorted([a, sem]))

    def test_lancamento_manual_reutiliza_o_cadastro_da_empresa(self):
        a = fornecedores.fornecedor(self.c, 'EMPRESA TESTE COOPERATIVA', MATRIZ)
        fornecedores.fornecedor(self.c, 'EMPRESA TESTE COOPERATIVA', FILIAL)
        self.assertIn(fornecedores.fornecedor(self.c, 'empresa teste cooperativa'), (a, a + 1))
        antes = self.c.execute('SELECT COUNT(*) FROM suppliers').fetchone()[0]
        fornecedores.fornecedor(self.c, 'EMPRESA TESTE COOPERATIVA')
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM suppliers').fetchone()[0], antes)

    def test_mesmo_nome_com_empresas_diferentes_nao_junta(self):
        fornecedores.fornecedor(self.c, 'PADARIA CENTRAL', MATRIZ)
        fornecedores.fornecedor(self.c, 'PADARIA CENTRAL', '12345678000195')
        novo = fornecedores.fornecedor(self.c, 'PADARIA CENTRAL')
        self.assertEqual(self.c.execute('SELECT doc FROM suppliers WHERE id=?', (novo,)).fetchone()[0], '')
