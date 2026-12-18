"""Testes de classificador (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesClassificador(Base):
    """classificador"""

    def test_classificacao(self):
        casos = {'SUCO DE LARANJA 1L': 'Bebidas', 'MOLHO DE TOMATE': 'Cozinha', 'REFRIG COLA 2L': 'Bebidas',
                 'AGUA MINERAL SEM GAS 500ML': 'Bebidas', 'CAFE EM PO 500G': 'Balcão',
                 'MUSS PECA KG': 'Cozinha', 'FILE MIGNON': 'Churrasqueira', 'AGUA SANITARIA': 'Limpeza',
                 'LAMPADA LED': 'Manutenções', 'CONTA DE LUZ': 'Gastos fixos', 'BALA FINI': 'Loja'}
        for nome, area in casos.items():
            self.assertEqual(classificar(nome)[0], area, nome)
        self.assertEqual(classificar('PRODUTO X', '02013000'), ('Churrasqueira', 'ncm'))

    def test_nomes_de_carne(self):
        for n in ('PIC BOV RESF', 'CX BOV RESF', 'JAVALI', 'COST SUINA'):
            self.assertEqual(classificar(n)[0], 'Churrasqueira', n)

    def test_area_bebidas_e_aprendizado(self):
        from moinho.cadastro.classificador import AREAS
        self.assertIn('Bebidas',AREAS)
        # a NF traz água sem a palavra "água": a regra ensinada vale para qualquer marca
        fiscal.importar_xml(self.c, nfe(chave(61), [('CRYSTAL SEM GAS 500ML', 12, 2, ''), ('PRODUTO QUALQUER', 1, 5, '')]))
        pid = self.c.execute("SELECT id FROM products WHERE name LIKE 'CRYSTAL%'").fetchone()[0]
        r = app.POST['/api/item'](self.c, {'id': pid, 'area': 'Cozinha'})   # o usuário corrige
        self.assertEqual(r['termo'], 'crystal')
        fiscal.aprender_regra(self.c, {'termo': 'Água mineral', 'area': 'Bebidas'})
        out = fiscal.aprender_regra(self.c, {'termo': 'crystal', 'area': 'Bebidas'})
        self.assertEqual(out['atualizados'], 0)                              # origem manual não é sobrescrita
        self.assertEqual(self.c.execute('SELECT area FROM products WHERE id=?', (pid,)).fetchone()[0], 'Cozinha')
        # próxima nota: marcas diferentes, mesma regra
        fiscal.importar_xml(self.c, nfe(chave(62), [('AGUA MINERAL SAO LOURENCO 1,5L', 6, 3, ''), ('CRYSTAL COM GAS CP', 6, 2, '')],
                                        emit='22222222000222'))
        areas = {r['name']: r['area'] for r in self.c.execute('SELECT name, area FROM products')}
        self.assertEqual(areas['AGUA MINERAL SAO LOURENCO 1,5L'], 'Bebidas')
        self.assertEqual(areas['CRYSTAL COM GAS CP'], 'Bebidas')
        self.assertEqual(len(app.GET['/api/regras'](self.c, {})), 2)
        app.POST['/api/regra-area-excluir'](self.c, {'termo': 'crystal'})
        self.assertEqual(len(app.GET['/api/regras'](self.c, {})), 1)
        with self.assertRaises(ValueError):
            fiscal.aprender_regra(self.c, {'termo': 'x', 'area': 'Bebidas'})
        with self.assertRaises(ValueError):
            fiscal.aprender_regra(self.c, {'termo': 'suco', 'area': 'Inexistente'})

    def test_subgrupos_reconhecidos_e_aprendidos(self):
        from moinho.cadastro.classificador import classificar_sub, SUBGRUPOS
        casos = [('ALFACE CREPE KG', 'Cozinha', 'Hortifruti'), ('MILHO VERDE LATA 200G', 'Cozinha', 'Conservas'),
                 ('TEMPERO COMPLETO 1KG', 'Cozinha', 'Temperos'), ('PEITO DE FRANGO', 'Cozinha', 'Proteínas'),
                 ('QUEIJO MUSSARELA', 'Cozinha', 'Laticínios e frios'), ('ARROZ TIPO 1', 'Cozinha', 'Mercearia'),
                 ('PICANHA BOVINA', 'Churrasqueira', 'Bovinos'), ('CARVAO VEGETAL 10KG', 'Churrasqueira', 'Carvão e lenha'),
                 ('POLPA DE ACEROLA', 'Bebidas', 'Polpas'), ('SUCO DEL VALLE UVA', 'Bebidas', 'Polpas'),
                 ('RED BULL 250ML', 'Bebidas', 'Refrigerantes e energéticos'), ('AGUA MINERAL 500ML', 'Bebidas', 'Água'),
                 ('ACUCAR SACHE 5G', 'Balcão', 'Sachês'), ('ADOCANTE SACHE', 'Balcão', 'Sachês'),
                 ('GELO EM CUBOS', 'Balcão', 'Descartáveis e apoio'), ('DETERGENTE NEUTRO', 'Limpeza', 'Químicos'),
                 ('BALA FINI', 'Loja', ''), ('ALUGUEL', 'Gastos fixos', ''), ('LAMPADA LED', 'Manutenções', '')]
        for nome, area, esperado in casos:
            self.assertEqual(classificar_sub(nome, area)[0], esperado, nome)
        for area in ('Loja', 'Gastos fixos', 'Manutenções'):
            self.assertNotIn(area, SUBGRUPOS)
        # item novo da NF já entra com subgrupo; área sem subgrupos fica vazia
        fiscal.importar_xml(self.c, nfe(chave(71), [('ALFACE AMERICANA', 1, 5, ''), ('BALA FINI', 1, 3, '')]))
        subs = {r['name']: (r['area'], r['sub'], r['sub_origem']) for r in self.c.execute('SELECT * FROM products')}
        self.assertEqual(subs['ALFACE AMERICANA'], ('Cozinha', 'Hortifruti', 'nome'))
        self.assertEqual(subs['BALA FINI'][1], '')
        # usuário corrige e ensina: "americana" passa a ser Mercearia (qualquer marca)
        pid = self.c.execute("SELECT id FROM products WHERE name='ALFACE AMERICANA'").fetchone()[0]
        r = app.POST['/api/item'](self.c, {'id': pid, 'sub': 'Mercearia'})
        self.assertTrue(r['termo_sub'])
        with self.assertRaises(ValueError):
            app.POST['/api/item'](self.c, {'id': pid, 'sub': 'Bovinos'})   # subgrupo de outra área
        fiscal.aprender_regra_sub(self.c, {'termo': 'cenoura', 'area': 'Cozinha', 'sub': 'Conservas'})
        fiscal.importar_xml(self.c, nfe(chave(72), [('CENOURA RALADA', 1, 5, '')], emit='22222222000222'))
        self.assertEqual(self.c.execute("SELECT sub FROM products WHERE name='CENOURA RALADA'").fetchone()[0], 'Conservas')
        self.assertEqual(len(app.GET['/api/regras-sub'](self.c, {})), 1)
        # definido à mão não é sobrescrito pela regra
        out = fiscal.aprender_regra_sub(self.c, {'termo': 'alface', 'area': 'Cozinha', 'sub': 'Hortifruti'})
        self.assertEqual(self.c.execute('SELECT sub FROM products WHERE id=?', (pid,)).fetchone()[0], 'Mercearia')
        # mudar a área do item refaz o subgrupo (Mercearia não existe em Bebidas)
        app.POST['/api/item'](self.c, {'id': pid, 'area': 'Bebidas'})
        self.assertEqual(self.c.execute('SELECT sub FROM products WHERE id=?', (pid,)).fetchone()[0], '')
        app.POST['/api/regra-sub-excluir'](self.c, {'termo': 'cenoura'})
        self.assertEqual([r['termo'] for r in app.GET['/api/regras-sub'](self.c, {})], ['alface'])
