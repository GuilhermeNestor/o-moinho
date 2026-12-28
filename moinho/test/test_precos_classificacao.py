"""Correções de preços e classificação: embalagem, preços que subiram, separação do manual, regras e carnes."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from datetime import date
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.cadastro import separacao
from moinho.cadastro.classificador import por_regras

EMITENTE = '12345678000195'
HOJE = date(2026, 12, 18)


class ComNotas(Base):
    def setUp(self):
        super().setUp()
        for alvo in ('moinho.telas.base.hoje', 'moinho.telas.precos.hoje'):
            p = patch(alvo, return_value=HOJE)
            p.start()
            self.addCleanup(p.stop)
        self.n = 500

    def nota(self, nome, qtd, valor, un='UN', trib=None, dia='2026-12-05'):
        """Nota com um item; `trib` = (quantidade tributável, unidade)."""
        self.n += 1
        xml = nfe(chave(self.n, EMITENTE), [(nome, qtd, valor, '')], dia=dia, emit=EMITENTE)
        extra = f'<qTrib>{trib[0]}</qTrib><uTrib>{trib[1]}</uTrib>' if trib else ''
        xml = xml.replace(b'<uCom>UN', f'<uCom>{un}'.encode()).replace(b'</prod>', (extra + '</prod>').encode())
        self.assertEqual(fiscal.importar_xml(self.c, xml), 'completa')

    def linha(self, nome):
        r = self.c.execute(tela_precos._SQL + ' AND i.description=? ORDER BY i.id DESC', (nome,)).fetchone()
        conv, _ = tela_precos._agrupar(r)
        return conv

    def unidades(self, nome):
        conv = self.linha(nome)
        return float(conv[6]), conv[5]

    def lancar(self, nome, valor, area='A classificar', **item):
        lancar.salvar_despesa(self.c, {'day': '2026-12-10', 'fornecedor': 'Mercado Teste', 'confirmar': True,
                                       'itens': [{'nome': nome, 'valor': valor, 'area': area, **item}]})
        return dict(self.c.execute('SELECT * FROM products WHERE name=?', (nome,)).fetchone())


class TestesEmbalagem(ComNotas):
    def test_duzia_caixa_e_display_usam_o_xml_ou_a_embalagem(self):
        self.nota('CERVEJA SKOL 600ML', 2, 40, 'DZ', (24, 'UN'))
        self.nota('CERVEJA BRAHMA 600ML', 2, 40, 'DZ')                       # dúzia sem outra informação
        self.nota('CERV HEINEKEN 0.330GFA 4X6UN', 1, 150, 'EB', (24, 'UN'))
        self.nota('CERVEJA STELLA ARTOIS LONG NECK 330ML SIX PACK', 1, 108, 'CX', (24, 'UN'))
        self.nota('BALA HALLS 28G C/21', 1, 21, 'CX021')
        for nome, n in (('CERVEJA SKOL 600ML', 24), ('CERVEJA BRAHMA 600ML', 24), ('CERV HEINEKEN 0.330GFA 4X6UN', 24),
                        ('CERVEJA STELLA ARTOIS LONG NECK 330ML SIX PACK', 24), ('BALA HALLS 28G C/21', 21)):
            self.assertEqual(self.unidades(nome), (n, ''), nome)

    def test_duvida_real_pacote_e_peso(self):
        self.nota('CERVEJA SKOL LATA 350ML C/12', 1, 40, 'CX', (10, 'UN'))     # 10 não é múltiplo de 12
        self.assertIn('divergem', self.unidades('CERVEJA SKOL LATA 350ML C/12')[1])
        self.nota('POLPA DE LIMAO 1KG', 1, 12, 'PT', (10, 'UN'))              # 10 sachês: o pacote é a unidade
        self.assertEqual(self.unidades('POLPA DE LIMAO 1KG'), (1, ''))
        self.nota('PICANHA BOVINA', 3, 70, 'KG', (30, 'UN'))
        self.assertEqual(self.unidades('PICANHA BOVINA'), (3, ''))

    def test_regra_salva_vence_o_xml(self):
        self.nota('CERVEJA SKOL 600ML', 2, 40, 'DZ', (24, 'UN'))
        iid = self.c.execute('SELECT id FROM items').fetchone()[0]
        precos.regra(self.c, {'id': iid, 'nome': 'Cerveja', 'base': 'UN', 'tamanho': '600 ml', 'fator': '6'})
        self.assertEqual(self.unidades('CERVEJA SKOL 600ML'), (12, ''))


class TestesAltas(ComNotas):
    def test_compara_o_grupo_ordena_por_reais_e_ignora_generico(self):
        for dia_, leite, carne in (('2026-11-20', 5, 70), ('2026-12-05', 8, 80)):
            self.nota('LEITE ITALAC 1L' if dia_ < '2026-12' else 'LEITE LIDER 1L', 2, leite, dia=dia_)
            self.nota('PICANHA BOVINA', 30, carne, 'KG', dia=dia_)
            self.lancar('nao sei', str(leite * 100), dia=dia_)
        x = tela_inicio.inicio(self.c, {'inicio': '2026-12-01', 'fim': '2026-12-31'})
        self.assertEqual([a['nome'] for a in x['precos']], ['Picanha', 'Leite · 1 L'])
        self.assertEqual([a['impacto'] for a in x['precos']], [30000, 600])   # marcas diferentes, mesmo grupo
        self.assertEqual(x['precos_media'], '3')

    def test_ignora_tamanho_em_duvida_e_unidades_misturadas(self):
        for dia_, valor in (('2026-11-20', 5), ('2026-12-05', 50)):
            self.nota('BISCOITO MAIZENA', 2, valor, dia=dia_)                  # sem tamanho
        self.nota('ALFACE CRESPA', 2, 3, 'PCT', dia='2026-11-20')
        self.nota('ALFACE CRESPA', 2, 9, 'UN', dia='2026-12-05')
        self.assertEqual(tela_precos.altas(self.c, '2026-12-01', '2026-12-31'), [])


class TestesManualEPendentes(ComNotas):
    def test_item_lancado_a_mao_e_separado_e_a_sugestao_nao_vira_manual(self):
        pr = self.lancar('Leite Italac 1L', '10', 'Cozinha', sugerida=True)
        self.assertEqual(pr['origem'], 'nome')
        self.assertEqual(separacao.ler_item(self.c, pr['id'])['produto'], 'Leite')
        self.assertEqual(self.lancar('Arroz 5kg', '30', 'Cozinha')['origem'], 'manual')      # escolhida pela pessoa
        pid = self.lancar('varias notinhas', '30')['id']
        self.assertIsNone(self.c.execute('SELECT 1 FROM analise_item WHERE product_id=?', (pid,)).fetchone())

    def test_pendentes_ao_abrir_sao_idempotentes_e_nao_mexem_na_correcao(self):
        a = self.lancar('Leite Italac 1L', '10')['id']
        b = self.lancar('Coisa Estranha', '10')['id']
        separacao.corrigir(self.c, b, {'produto': 'Molho'}, aplicar_semelhantes=False)
        self.c.execute('DELETE FROM analise_item WHERE product_id=?', (a,))
        self.assertEqual(separacao.separar_pendentes(self.c), 1)
        self.assertEqual(separacao.separar_pendentes(self.c), 0)
        self.assertEqual(separacao.ler_item(self.c, b)['origem'], 'usuario')

    def test_quantidade_quebrada_de_item_novo_vira_kg(self):
        self.assertEqual(self.lancar('Carne de sol', '30', qtd='0.856')['unit'], 'KG')
        self.assertEqual(self.lancar('Rodo', '30', qtd='2')['unit'], 'UN')
        self.assertEqual(self.lancar('Queijo', '30', qtd='0.5', unidade='UN')['unit'], 'UN')


class TestesRegraDePalavra(Base):
    def test_sabor_so_vale_na_primeira_palavra(self):
        regras_ = [('leite', 'Cozinha'), ('ouro', 'Loja'), ('uva', 'Bebidas'), ('crystal', 'Bebidas'),
                   ('carne', 'Churrasqueira')]
        for nome in ('BALA AO LEITE', 'FRALDAO GRILL OURO', 'GOMA DE UVA', 'MOLHO DE CARNE'):
            self.assertIsNone(por_regras(nome, regras_), nome)
        self.assertEqual(por_regras('UVA THOMPSON', regras_), 'Bebidas')
        self.assertEqual(por_regras('LEITE INTEGRAL', regras_), 'Cozinha')
        self.assertEqual(por_regras('AGUA CRYSTAL', regras_ + [('agua', 'Bebidas')]), 'Bebidas')
        self.assertEqual(por_regras('BALA AO LEITE', regras_ + [('bala ao leite', 'Balcão')]), 'Balcão')


class TestesVocabulario(Base):
    def test_cervejas_vazio_e_embalagens(self):
        casos = [('ORIGINAL 600ML', 'DZ', 'Cerveja'), ('STELLA LONG NECK 330ML', 'CX', 'Cerveja'),
                 ('SPATEN LATA 350ML', 'CX', 'Cerveja'), ('EISENBAHN 355ML', 'UN', 'Cerveja'),
                 ('BIFE DO VAZIO BOVINO', 'KG', 'Vazio'), ('MARMITEX ISOPOR 750ML', 'UN', 'Marmitex'),
                 ('COPO 180ML ISOP', 'CX', 'Copo isopor'), ('COPO DESCARTAVEL 200ML', 'PCT', 'Copo descartável')]
        for descricao, un, produto in casos:
            self.assertEqual(separacao.analisar(self.c, descricao, un).produto, produto, descricao)
        for descricao in ('SHOYU ORIGINAL 500ML', 'ORIGINAL 90G', "STELLA D'ORO 500ML"):
            self.assertNotEqual(separacao.analisar(self.c, descricao, 'UN').produto, 'Cerveja', descricao)


class TestesCarnes(ComNotas):
    def test_kg_por_corte_variacao_e_por_pessoa(self):
        self.nota('PICANHA BOVINA', 10, 70, 'KG', dia='2026-11-10')
        self.nota('PICANHA BOVINA', 20, 77, 'KG', dia='2026-12-05')
        self.nota('BISTECA SUINA', 5, 20, 'KG', dia='2026-12-05')
        self.nota('SAL GROSSO', 5, 3, 'KG', dia='2026-12-05')
        q = {'inicio': '2026-12-01', 'fim': '2026-12-31'}
        r = precos.carnes(self.c, q)
        self.assertEqual([(x['nome'], x['kg'], x['preco'], x['variacao']) for x in r['lista']],
                         [('Picanha', 20, 7700, 10.0), ('Bisteca suína', 5, 2000, None)])
        self.assertEqual((r['kg'], r['kg_pessoa']), (25, None))
        for d in range(1, 19):
            self.c.execute('INSERT OR REPLACE INTO vendas_pessoas(dia, buffet) VALUES(?, ?)', (f'2026-12-{d:02d}', 10))
        self.assertEqual(precos.carnes(self.c, q)['kg_pessoa'], round(25 / 180, 3))
