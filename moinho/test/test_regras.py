"""Testes de regras (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesRegras(Base):
    """regras"""

    def test_aprende_com_correcao(self):
        fiscal.importar_xml(self.c, nfe(chave(11), [('BISTECA SUINA KG', 1, 30, '')]))
        pid = self.c.execute("SELECT id FROM products WHERE name='BISTECA SUINA KG'").fetchone()[0]
        self.c.execute("UPDATE products SET area='Cozinha', origem='manual' WHERE id=?", (pid,))
        fiscal.importar_xml(self.c, nfe(chave(12), [('BISTECA SUINA PCT 1KG', 1, 30, '')]))
        r = self.c.execute("SELECT area, origem FROM products WHERE name='BISTECA SUINA PCT 1KG'").fetchone()
        self.assertEqual(tuple(r), ('Cozinha', 'aprendido'))

    def test_regra_atualiza_itens_ja_cadastrados(self):
        fiscal.importar_xml(self.c, nfe(chave(63), [('AGUA MINERAL INDAIA 500ML', 12, 2, '')]))
        self.c.execute("UPDATE products SET area='Cozinha', origem='nome'")  # sugestão automática errada
        out = fiscal.aprender_regra(self.c, {'termo': 'agua', 'area': 'Bebidas'})
        self.assertEqual(out['atualizados'], 1)
        self.assertEqual(self.c.execute('SELECT area, origem FROM products').fetchone()[:], ('Bebidas', 'aprendido'))
