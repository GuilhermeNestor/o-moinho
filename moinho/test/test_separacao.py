"""Testes da separação do item em produto, tipo, marca, características, tamanho e embalagem."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring,redefined-outer-name
import pytest
from moinho.cadastro import fornecedores, separacao
from moinho.cadastro.medidas import ler_medidas
from moinho.test.apoio import *  # noqa: F401,F403


# (descrição real, unidade, produto, tipo, marca, características, tamanho, embalagem, situação)
CASOS = [
    ('LEITE ITALAC 1L INTEGRAL C/TAMPA', 'UN', 'Leite', 'Integral', 'Italac', ('Com tampa',), '1 L', 1, 'certo'),
    ('LEITE TIROL UHT INT TR LT', 'UN', 'Leite', 'Integral', 'Tirol', ('UHT',), '1 L', 1, 'certo'),
    ('ACUCAR CRISTAL DELTA 5KG', 'UN', 'Açúcar cristal', '', 'Delta', (), '5 kg', 1, 'certo'),
    ('ACUCAR REFINADO ALTO ALEGRE 5KG', 'UN', 'Açúcar refinado', '', 'Alto Alegre', (), '5 kg', 1, 'certo'),
    ('ARROZ CALDO BOM 500G ARBORIO', 'UN', 'Arroz arbório', '', 'Caldo Bom', (), '500 g', 1, 'certo'),
    ('FEIJAO CALDO BOM 1KG PRETO', 'UN', 'Feijão preto', '', 'Caldo Bom', (), '1 kg', 1, 'certo'),
    ('FARINHA TRIGO T.1 FD5X5KG TRADICIONAL GAIVOTA', 'FDO', 'Farinha de trigo', 'Tipo 1', 'Gaivota', ('Tradicional',), '5 kg', 5, 'certo'),
    ('SAL GROSSO MOC GRILL 1KG', 'UN', 'Sal grosso', '', 'Moc Grill', (), '1 kg', 1, 'certo'),
    ('SAL REFINADO CRISTAL 01KG', 'UN', 'Sal refinado', '', '', ('Cristal',), '1 kg', 1, 'certo'),
    ('MUSSARELA ROHDEN', 'KG', 'Mussarela', '', 'Rohden', (), '1 kg', 1, 'certo'),
    ('QUEIJO MUSSARELA NEWBRAZ (6X4) CX 24KG', 'KG', 'Mussarela', '', 'Newbraz', (), '1 kg', 1, 'certo'),
    ('OLEO COAMO SOJA', 'UN', 'Óleo de soja', '', 'Coamo', (), '', 1, 'conferir'),
    ('VINAGRE HEINIG 5L ALCOOL CLARO', 'UN', 'Vinagre de álcool', '', 'Heinig', ('Claro',), '5 L', 1, 'certo'),
    ('MAIONESE HELLMANNS 2,8KG SACO PROFISSIONAL', 'UN', 'Maionese', '', "Hellmann's", ('Profissional',), '2,8 kg', 1, 'certo'),
    ('DONUTS CHOCOLATE AO LEITE 75G NEVASCA', 'PT', 'Donuts', '', 'Nevasca', ('Chocolate ao leite',), '75 g', 1, 'certo'),
    ('DONUTS CROCANTE DOCE LEITE 75G NEVASCA', 'PT', 'Donuts', '', 'Nevasca', ('Doce de leite', 'Crocante'), '75 g', 1, 'certo'),
    ('361450-BIS AO LEITE FLOWPACK MONDELEZ 05X100.8', 'DP5', 'Chocolate', '', 'Bis', ('Ao leite', 'Flowpack'), '100,8 g', 5, 'certo'),
    ('BATON Bastao Choc Leite 32(30x16g)XW', 'EXB', 'Chocolate', '', 'Baton', ('Bastão', 'Chocolate ao leite'), '16 g', 30, 'conferir'),
    ('LIMAO POLPA 1KG POLPANORTE', 'PT', 'Polpa', '', 'Polpanorte', ('Limão',), '1 kg', 1, 'certo'),
    ('LIMAO TAITI', 'KG', 'Limão', 'Taiti', '', (), '1 kg', 1, 'certo'),
    ('GELATINA APTI 24G S/SABOR INCOLOR', 'UN', 'Gelatina', '', 'Apti', ('Sem sabor', 'Incolor'), '24 g', 1, 'certo'),
    ('GELATINA APTI 1KG LIMAO', 'UN', 'Gelatina', '', 'Apti', ('Limão',), '1 kg', 1, 'certo'),
    ('ANTARCTICA PILSEN LATA 350ML SH C/12 NPAL', 'CX', 'Cerveja', 'Pilsen', 'Antarctica', ('Lata',), '350 ml', 12, 'certo'),
    ('BRAHMA CHOPP 600ML', 'DZ', 'Cerveja', 'Chopp', 'Brahma', (), '600 ml', 12, 'certo'),
    ('CC Light LT 310ml 6U FL', 'CX', 'Refrigerante cola', 'Light', 'Coca-Cola', ('Lata',), '310 ml', 6, 'certo'),
    ('CC Pet 600ml 6 Pack FL', 'CX', 'Refrigerante cola', '', 'Coca-Cola', ('Pet',), '600 ml', 6, 'certo'),
    ('CC ZERO 290ML ULTRA CX C/24', 'CX', 'Refrigerante cola', 'Zero', 'Coca-Cola', ('Ultra',), '290 ml', 24, 'certo'),
    ('CERV HEINEKEN PIL 0.60GFA RT 24UN', 'CX', 'Cerveja', 'Pilsen', 'Heineken', ('Garrafa', 'Retornável'), '600 ml', 24, 'certo'),
    ('COCA COLA LT12 350ML FL', 'CX', 'Refrigerante cola', '', 'Coca-Cola', (), '350 ml', 12, 'certo'),
    ('COCA-COLA ORIGINAL PET 2L (6) FL', 'CX', 'Refrigerante cola', 'Original', 'Coca-Cola', ('Pet',), '2 L', 6, 'certo'),
    ('CRYSTAL 500ML COM GAS 12UN CP', 'CX', 'Água mineral', '', 'Crystal', ('Com gás',), '500 ml', 12, 'certo'),
    ('Coca-Cola Zero PET 200ml 12U FI MAINLINE', 'CX', 'Refrigerante cola', 'Zero', 'Coca-Cola', ('Pet',), '200 ml', 12, 'certo'),
    ('FANTA LAR LATA 350ML CX C/06', 'CX', 'Refrigerante laranja', '', 'Fanta', ('Lata',), '350 ml', 6, 'certo'),
    ('FANTA UVA LT 350ML FL 06', 'CX', 'Refrigerante uva', '', 'Fanta', ('Lata',), '350 ml', 6, 'certo'),
    ('GATORADE LIMAO PET 500ML SIXPACK', 'CX', 'Isotônico', '', 'Gatorade', ('Limão', 'Pet'), '500 ml', 6, 'certo'),
    ('GUARANA CHP ANTARCTICA PET 600ML CX12 NPAL', 'CX', 'Refrigerante guaraná', 'Chopp', 'Antarctica', ('Pet',), '600 ml', 12, 'certo'),
    ('H2OH LIMAO C/GAS PET 500ML CAIXA C/12', 'CX', 'Água saborizada', '', 'H2OH', ('Limão', 'Com gás', 'Pet'), '500 ml', 12, 'certo'),
    ('MONSTER ULTR STRWBRY DREAM LT473 FL CP 6', 'CX', 'Energético', '', 'Monster', ('Lata', 'Ultra', 'Strawberry dream'), '473 ml', 6, 'certo'),
    ('Monster Mango Loco Lata 473ml 06UN CP', 'CX', 'Energético', '', 'Monster', ('Mango loco', 'Lata'), '473 ml', 6, 'certo'),
    ('RED BULL BR LATA 355ML FOUR PACK .', 'CX', 'Energético', '', 'Red Bull', ('Lata',), '355 ml', 4, 'certo'),
    ('SOL PREMIUM 0,0% LN 330ML 6UN CART', 'CX', 'Cerveja', '', 'Sol Premium', ('Zero álcool', 'Long neck'), '330 ml', 6, 'certo'),
    ('SKOL 600ML', 'DZ', 'Cerveja', '', 'Skol', (), '600 ml', 12, 'certo'),
    ('SUKITA LATA 350ML SH C/12 NPAL', 'CX', 'Refrigerante laranja', '', 'Sukita', ('Lata',), '350 ml', 12, 'certo'),
    ('TONICA ANTARCTICA DIET LATA 350ML SH C/12 NPAL', 'CX', 'Água tônica', 'Diet', 'Antarctica', ('Lata',), '350 ml', 12, 'certo'),
    ('BEB LACTEA YOPRO 15G 250MLX24 MORANGO EDGE', 'UN', 'Bebida láctea', '', 'YoPro', ('Morango', 'Edge'), '250 ml', 24, 'certo'),
    ('NESCAU Prontinho Blactea 27x180ml BR', 'UNI', 'Achocolatado', '', 'Nescau', ('Pronto para beber', 'Bebida láctea'), '180 ml', 27, 'certo'),
    ('TANG REFRESCO EM PO MARACUJA PCT 18G DP C/ 17,0100', 'CX018', 'Refresco em pó', '', 'Tang', ('Maracujá',), '18 g', 18, 'certo'),
    ('MALZBIER BRAHMA LONG NECK 355ML SIX-PACK BANDEJA C/4', 'CX', 'Cerveja', 'Malzbier', 'Brahma', ('Bandeja', 'Long neck'), '355 ml', 4, 'conferir'),
    ('HALLS UVA VERDE ENVELOPE 28G CX C/21 23,6500', 'CX021', 'Bala', '', 'Halls', ('Uva', 'Verde', 'Envelope'), '28 g', 21, 'certo'),
    ('TRIDENT X SENSES HORTELA 54G CX6 324G', 'CX', 'Goma de mascar', '', 'Trident', ('Senses', 'Hortelã'), '54 g', 6, 'certo'),
    ('TRENTO 16X29G CHOCOLATE', 'DP', 'Chocolate', '', 'Trento', (), '29 g', 16, 'certo'),
    ('KINDER JOY T1X16', 'DP', 'Chocolate', '', 'Kinder', ('Joy',), '', 16, 'conferir'),
    ('KINDER BUENO WHITE T2X15X4', 'DP', 'Chocolate', '', 'Kinder', ('Bueno', 'White'), '', 120, 'conferir'),
    ('BONO Biscoito Recheado Ddl 66x90g BR', 'UNI', 'Biscoito', '', 'Bono', ('Doce de leite', 'Recheado'), '90 g', 66, 'certo'),
    ('GAROTO Pastilha Hortela 24(40x17g) XW', 'EXB', 'Pastilha', '', 'Garoto', ('Hortelã',), '17 g', 40, 'conferir'),
    ('FRUITTELLA MELANCIA 10P CX16 640G', 'CX', 'Bala', '', 'Fruittella', ('Melancia',), '40 g', 16, 'conferir'),
    ('Picole LAKA - 68g - 20 unid.', 'CX', 'Picolé', '', '', ('Laka',), '68 g', 20, 'certo'),
    ('EMPADAO de FRANGO assado - 220g - 05unid. Massa Fina', 'PCT', 'Empadão', '', '', ('Frango', 'Assado', 'Massa fina'), '220 g', 5, 'certo'),
    ('2848 - CARNE CON. FRANGO S/O FILE DE PEITO S/P ENV.CX.20KG', 'KG', 'Frango filé de peito', '', '', ('Congelado', 'Sem osso', 'Sem pele', 'Envelopado'), '1 kg', 1, 'certo'),
    ('4925 - CARNE CON. DE FRANGO COXA E SOBRECOXA ENV. CX20KG', 'KG', 'Frango coxa e sobrecoxa', '', '', ('Congelado', 'Envelopado'), '1 kg', 1, 'certo'),
    ('PICANHA BOVINA RESFRIADA MATURATTA', 'KG', 'Picanha', '', 'Maturatta', ('Bovino', 'Resfriado'), '1 kg', 1, 'certo'),
    ('ALCATRA BOVINO CONGELADO (6 8KG UP) DO CHEF', 'KG', 'Alcatra', '', 'Do Chef', ('Bovino', 'Congelado'), '1 kg', 1, 'certo'),
    ('BATATA PALITO 9 MM 5X2KG DO CHEF FRIBOI', 'KG', 'Batata palito', '', 'Do Chef', ('9 mm',), '1 kg', 1, 'certo'),
    ('BATATA DOCE ROXA', 'KG', 'Batata doce', 'Roxa', '', (), '1 kg', 1, 'certo'),
    ('BATATA PALHA O SABOR DA BATATA 1KG TRADICIONAL', 'UN', 'Batata palha', '', 'O Sabor da Batata', ('Tradicional',), '1 kg', 1, 'certo'),
    ('ABOBORA MORANGA', 'KG', 'Abóbora moranga', '', '', (), '1 kg', 1, 'certo'),
    ('MAMAO PAPAIA', 'KG', 'Mamão papaia', '', '', (), '1 kg', 1, 'certo'),
    ('PIMENTAO AMAR B P', 'KG', 'Pimentão amarelo', '', '', (), '1 kg', 1, 'certo'),
    ('TOMATE', 'UN', 'Tomate', '', '', (), '1 un', 1, 'certo'),
    ('TOMATE SALADETE A', 'KG', 'Tomate', 'Saladete', '', (), '1 kg', 1, 'certo'),
    ('KIWI FRUTITAS 600G', 'UN', 'Kiwi', '', 'Frutitas', (), '600 g', 1, 'certo'),
    ('AGUA SANITARIA CX 4X5L', 'UN', 'Água sanitária', '', '', (), '5 L', 4, 'conferir'),
    ('REQUEIJAO PARMATO 1,8 KG CX 8UN', 'UN', 'Requeijão', '', 'Parmato', (), '1,8 kg', 8, 'conferir'),
    ('DETERG LIMPOL 500ML', 'UN', 'Detergente', '', 'Limpol', (), '500 ml', 1, 'certo'),
    ('PAPEL HIG. CAI CAI F. DUPLA 9CMX20,5CM 10.000FLS', 'UN', 'Papel higiênico', '', 'Cai Cai', ('Dupla',), '10000 folhas', 1, 'certo'),
    ('MIST MOOCA 395G', 'UN', '', '', '', (), '395 g', 1, 'conferir'),
    ('ORIGINAL 600ML', 'DZ', 'Cerveja', '', 'Original', (), '600 ml', 12, 'certo'),
    ('POLPA MORANGO', 'UN', 'Polpa', '', '', ('Morango',), '', 1, 'conferir'),
    ('SUCO CONCENTRADO MAGUARY 500ML MARACUJA', 'UN', 'Suco', '', 'Maguary', ('Maracujá', 'Concentrado'), '500 ml', 1, 'certo'),
    ('NESCAFE CAPPU CanelaBebGarr 4(6x270ml)BR', 'UNI', 'Cappuccino', '', 'Nescafé', (), '270 ml', 6, 'conferir'),]


@pytest.fixture
def conexao():
    c = banco.conectar()
    yield c
    c.rollback()
    c.close()


@pytest.mark.parametrize('descricao,unidade,produto,tipo,marca,caracteristicas,tamanho,embalagem,situacao', CASOS)
def test_descricoes_reais(conexao, descricao, unidade, produto, tipo, marca, caracteristicas, tamanho, embalagem,
                          situacao):
    a = separacao.analisar(conexao, descricao, unidade)
    assert (a.produto, a.tipo, a.marca, tuple(a.caracteristicas), a.tamanho, a.embalagem, a.situacao) == (
        produto, tipo, marca, caracteristicas, tamanho, embalagem, situacao)
    assert (a.situacao == 'certo') == (a.motivo == '')


def test_exemplo_do_usuario(conexao):
    a = separacao.analisar(conexao, 'LEITE ITALAC 1L INTEGRAL C/TAMPA', 'UN')
    assert (a.produto, a.tipo, a.marca, a.caracteristicas, a.medida, a.quantidade, a.tamanho, a.embalagem) == (
        'Leite', 'Integral', 'Italac', ['Com tampa'], 'ml', 1000, '1 L', 1)


def test_longa_vida_nao_e_marca(conexao):
    a = separacao.analisar(conexao, 'leite integral longa vida', 'UN')
    assert (a.produto, a.tipo, a.marca, a.caracteristicas) == ('Leite', 'Integral', '', ['Longa vida'])


def test_leite_uht_sem_tamanho_presume_1_litro(conexao):
    a = separacao.analisar(conexao, 'LEITE TIROL UHT INT TR LT', 'UN')
    assert (a.tamanho, a.presumido, a.situacao) == ('1 L', True, 'certo')
    b = separacao.analisar(conexao, 'LEITE ITALAC 500ML', 'UN')
    assert (b.tamanho, b.presumido) == ('500 ml', False)


def test_leite_sem_tamanho_nem_uht_vai_para_conferir(conexao):
    a = separacao.analisar(conexao, 'LEITE PIRACANJUBA', 'UN')
    assert a.situacao == 'conferir' and 'tamanho' in a.motivo.lower()


@pytest.mark.parametrize('descricao,esperado', [
    ('DONUTS CHOCOLATE AO LEITE 75G NEVASCA', 'Donuts'),
    ('361450-BIS AO LEITE FLOWPACK          MONDELEZ       05X100.8', 'Chocolate'),
    ('BATON Bastao Choc Leite 32(30x16g)XW', 'Chocolate'),
    ('LEITE CONDENSADO PIRACANJUBA 395G', 'Leite condensado'),
    ('CREME DE LEITE ITALAC 200G', 'Creme de leite'),
    ('DOCE DE LEITE 400G', 'Doce de leite'),
    ('LEITE DESNATADO ITALAC 1L', 'Leite'),
    ('ACUCAR REFINADO UNIAO 1KG', 'Açúcar refinado'),
    ('ACUCAR CRISTAL UNIAO 5KG', 'Açúcar cristal'),
])
def test_produto_nao_confunde_leite(conexao, descricao, esperado):
    assert separacao.analisar(conexao, descricao, 'UN').produto == esperado


def test_desnatado_e_so_tipo(conexao):
    a = separacao.analisar(conexao, 'LEITE DESNATADO ITALAC 1L', 'UN')
    i = separacao.analisar(conexao, 'LEITE INTEGRAL ITALAC 1L', 'UN')
    assert (a.produto, a.tipo) == (i.produto, 'Desnatado') and i.tipo == 'Integral'


def test_variante_desconhecida_vai_para_conferir(conexao):
    a = separacao.analisar(conexao, 'ACUCAR GRANULADO XYZ 1KG', 'UN')
    assert a.situacao == 'conferir' and 'variante' in a.motivo.lower()
    b = separacao.analisar(conexao, 'ACUCAR 1KG', 'UN')
    assert b.situacao == 'conferir' and 'variante' in b.motivo.lower()


def test_palavra_desconhecida_nao_e_chutada(conexao):
    a = separacao.analisar(conexao, 'MIST MOOCA 395G', 'UN')
    assert a.situacao == 'conferir' and 'mist' in a.motivo


@pytest.mark.parametrize('texto,unidade,embalagem,tamanho', [
    ('COCA COLA LT12 350ML FL', 'CX', 12, '350 ml'),
    ('Monster Energy LT 473ml 6P F. LISO CP', 'CX', 6, '473 ml'),
    ('Monster Ultra Watermelon LT 473ml 06 CP', 'CX', 6, '473 ml'),
    ('MONSTER ULTR STRWBRY DREAM LT473 FL CP 6', 'CX', 6, '473 ml'),
    ('FANTA LAR LATA 350ML CX C/06', 'CX', 6, '350 ml'),
    ('GUARANA CHP ANTARCTICA PET 600ML CX12 NPAL', 'CX', 12, '600 ml'),
    ('BEB LACTEA YOPRO 15G 250MLX24 MORANGO EDGE', 'UN', 24, '250 ml'),
    ('TRENTO 16X29G CHOCOLATE', 'DP', 16, '29 g'),
    ('H2OH LIMAO C/GAS PET 500ML CAIXA C/12', 'CX', 12, '500 ml'),
    ('CC Pet 600ml 6 Pack FL', 'CX', 6, '600 ml'),
    ('CC Light LT 310ml 6U FL', 'CX', 6, '310 ml'),
    ('GATORADE UVA PET 500ML SIXPACK', 'CX', 6, '500 ml'),
    ('RED BULL BR LATA 250ML FOUR PACK NPAL .', 'CX', 4, '250 ml'),
    ('CRYSTAL 500ML SEM GAS 12UN CP', 'CX', 12, '500 ml'),
    ('NESCAU Prontinho Blactea 27x180ml BR', 'UNI', 27, '180 ml'),
    ('FARINHA TRIGO T.1 FD5X5KG TRADICIONAL GAIVOTA', 'FDO', 5, '5 kg'),
    ('KINDER JOY T1X16', 'DP', 16, ''),
    ('HALLS MENTA ENVELOPE 28G CX C/21', 'CX021', 21, '28 g'),
    ('SKOL 600ML', 'DZ', 12, '600 ml'),
    ('FRUITTELLA MELANCIA 10P CX16 640G', 'CX', 16, '40 g'),
])
def test_embalagens(conexao, texto, unidade, embalagem, tamanho):
    a = separacao.analisar(conexao, texto, unidade)
    assert (a.embalagem, a.tamanho) == (embalagem, tamanho)


def test_leitura_de_medidas_direta():
    m = ler_medidas(' 250mlx24 ')
    assert (m.medida, m.quantidade, m.embalagem) == ('ml', 250, 24)
    m = ler_medidas(' 06 cp 350ml ')
    assert (m.embalagem, m.quantidade) == (6, 350)
    m = ler_medidas(' 12x26g ')
    assert (m.embalagem, m.quantidade, m.medida) == (12, 26, 'g')


def test_numeros_conflitantes_pedem_conferencia(conexao):
    a = separacao.analisar(conexao, 'MALZBIER BRAHMA LONG NECK 355ML SIX-PACK BANDEJA C/4', 'CX')
    assert a.situacao == 'conferir' and 'quantidades' in a.motivo


def test_unidade_em_un_com_caixa_pede_conferencia(conexao):
    a = separacao.analisar(conexao, 'REQUEIJAO PARMATO 1,8 KG CX 8UN', 'UN')
    assert a.situacao == 'conferir' and 'caixa' in a.motivo


def test_comparacao_leite_1_litro_agrupa_marcas_e_separa_500_ml(conexao):
    for nome in ('LEITE ITALAC 1L INTEGRAL C/TAMPA', 'LEITE PIRACANJUBA INTEGRAL 1L', 'LEITE ITALAC 500ML',
                 'LEITE TIROL UHT INT TR LT'):
        pid = produtos.produto(conexao, nome, 'UN')
        assert pid
    grupos = {}
    for r in conexao.execute('''SELECT pr.name, b.nome, a.medida, a.quantidade FROM analise_item a
                                JOIN products pr ON pr.id=a.product_id JOIN bases b ON b.id=a.base_id'''):
        grupos.setdefault((r['nome'], r['medida'], r['quantidade']), []).append(r['name'])
    assert len(grupos[('Leite', 'ml', '1000')]) == 3
    assert grupos[('Leite', 'ml', '500')] == ['LEITE ITALAC 500ML']


# ---------------------------------------------------------------- gravação e correção manual
class TestesGravacao(Base):
    """gravação, correção do usuário e aprendizado"""

    def novo(self, nome, unidade='UN', barcode='', sid=None):
        return produtos.produto(self.c, nome, unidade, barcode=barcode, sid=sid)

    def linha(self, pid):
        return separacao.ler_item(self.c, pid)

    def test_produto_novo_ja_nasce_analisado(self):
        pid = self.novo('LEITE ITALAC 1L INTEGRAL C/TAMPA')
        x = self.linha(pid)
        self.assertEqual((x['produto'], x['marca'], x['tamanho'], x['situacao'], x['origem']),
                         ('Leite', 'Italac', '1 L', 'certo', 'automatico'))
        self.assertEqual(x['caracteristicas'], ['Com tampa'])

    def test_lancamento_manual_tambem_e_analisado(self):
        r = app.POST['/api/lancar'](self.c, {'fornecedor': 'MERCADO', 'dia': '2026-12-01', 'itens': [
            {'nome': 'LIMAO', 'unidade': 'KG', 'qtd': '2', 'total': '8,00'}]}) if '/api/lancar' in app.POST else None
        pid = self.c.execute("SELECT id FROM products WHERE name='LIMAO'").fetchone()
        if r is None or pid is None:
            pid = self.novo('LIMAO', 'KG')
        else:
            pid = pid[0]
        self.assertEqual(self.linha(pid)['produto'], 'Limão')

    def test_correcao_manual_persiste_e_nao_e_sobrescrita(self):
        pid = self.novo('LEITE XPTO UHT 1L')
        self.assertEqual(self.linha(pid)['situacao'], 'conferir')
        n = separacao.corrigir(self.c, pid, {'marca': 'Xpto', 'tipo': 'Integral'})
        x = self.linha(pid)
        self.assertEqual((x['marca'], x['tipo'], x['situacao'], x['origem']), ('Xpto', 'Integral', 'certo', 'usuario'))
        self.assertGreaterEqual(n, 1)
        separacao.reanalisar_todos(self.c)           # a análise automática não toca no que o usuário corrigiu
        separacao.gravar(self.c, pid)
        x = self.linha(pid)
        self.assertEqual((x['marca'], x['tipo'], x['origem']), ('Xpto', 'Integral', 'usuario'))
        campos = [r['campo'] for r in self.c.execute('SELECT campo FROM correcoes WHERE product_id=?', (pid,))]
        self.assertIn('marca', campos)
        self.assertIn('tipo', campos)

    def test_correcao_e_reaplicada_nos_itens_parecidos(self):
        a = self.novo('LEITE XPTO UHT 1L')
        b = self.novo('LEITE XPTO UHT 500ML')
        c3 = self.novo('LEITE ITALAC 1L')
        self.assertEqual(self.linha(b)['situacao'], 'conferir')
        n = separacao.corrigir(self.c, a, {'marca': 'Xpto'})
        self.assertEqual((self.linha(b)['marca'], self.linha(b)['situacao'], self.linha(b)['origem']),
                         ('Xpto', 'certo', 'automatico'))
        self.assertEqual(self.linha(c3)['marca'], 'Italac')
        self.assertEqual(n, 2)
        v = self.c.execute("SELECT classe, valor FROM vocabulario WHERE termo='xpto'").fetchone()
        self.assertEqual(tuple(v), ('marca', 'Xpto'))
        # item novo, depois da correção, já nasce certo
        d = self.novo('LEITE XPTO 2L')
        self.assertEqual(self.linha(d)['marca'], 'Xpto')

    def test_sem_aplicar_semelhantes_so_muda_o_proprio_item(self):
        a = self.novo('LEITE XPTO UHT 1L')
        b = self.novo('LEITE XPTO UHT 500ML')
        n = separacao.corrigir(self.c, a, {'marca': 'Xpto'}, aplicar_semelhantes=False)
        self.assertEqual(n, 1)
        self.assertEqual(self.linha(b)['situacao'], 'conferir')

    def test_usuario_nunca_e_sobrescrito_pelo_vocabulario_novo(self):
        a = self.novo('LEITE XPTO UHT 1L')
        b = self.novo('LEITE XPTO UHT 500ML')
        separacao.corrigir(self.c, b, {'marca': 'Outra Marca', 'caracteristicas': ['UHT']}, aplicar_semelhantes=False)
        separacao.corrigir(self.c, a, {'marca': 'Xpto'})
        self.assertEqual(self.linha(b)['marca'], 'Outra Marca')
        self.assertEqual(self.linha(b)['origem'], 'usuario')

    def test_corrige_tamanho_embalagem_e_caracteristicas(self):
        pid = self.novo('MIST MOOCA 395G')
        separacao.corrigir(self.c, pid, {'produto': 'Mistura para bolo', 'marca': 'Mooca', 'tamanho': '2,5 kg',
                                         'embalagem': 3, 'caracteristicas': 'Sabor baunilha, Light'})
        x = self.linha(pid)
        self.assertEqual((x['produto'], x['marca'], x['tamanho'], x['medida'], x['quantidade'], x['embalagem']),
                         ('Mistura para bolo', 'Mooca', '2,5 kg', 'g', '2500', 3))
        self.assertEqual(x['caracteristicas'], ['Sabor baunilha', 'Light'])
        outro = self.novo('MIST MOOCA 400G')
        self.assertEqual((self.linha(outro)['produto'], self.linha(outro)['marca']), ('Mistura para bolo', 'Mooca'))

    def test_correcao_invalida(self):
        pid = self.novo('LEITE ITALAC 1L')
        with self.assertRaises(ValueError):
            separacao.corrigir(self.c, pid, {'tamanho': 'grande'})
        with self.assertRaises(ValueError):
            separacao.corrigir(self.c, pid, {'produto': '  '})
        with self.assertRaises(ValueError):
            separacao.corrigir(self.c, 999999, {'marca': 'X'})

    def test_vocabulario_do_usuario_tem_prioridade_e_pode_ser_apagado(self):
        pid = self.novo('LEITE ITALAC 1L')
        separacao.ensinar(self.c, 'italac', 'marca', 'Italac Premium')
        separacao.reanalisar_todos(self.c)
        self.assertEqual(self.linha(pid)['marca'], 'Italac Premium')
        self.c.execute("DELETE FROM vocabulario WHERE termo='italac'")
        separacao.reanalisar_todos(self.c)
        self.assertEqual(self.linha(pid)['marca'], 'Italac')

    def test_ensinar_validacoes(self):
        with self.assertRaises(ValueError):
            separacao.ensinar(self.c, 'x', 'inventada', 'Y')
        with self.assertRaises(ValueError):
            separacao.ensinar(self.c, '', 'marca', 'Y')

    def test_marca_pelo_nome_do_fornecedor(self):
        a = separacao.analisar(self.c, 'FRANGO CONGELADO ZETA 1KG', 'UN', fornecedor='ZETA ALIMENTOS LTDA')
        self.assertEqual(a.marca, 'Zeta')

    def test_marca_pela_repeticao_pede_conferencia(self):
        for n in ('BALA GEL QUIMERA 80G', 'PICOLE QUIMERA 50G', 'DOCE QUIMERA 50G'):
            self.novo(n)
        a = separacao.analisar(self.c, 'GOMA QUIMERA 100G', 'UN')
        self.assertEqual(a.marca, 'Quimera')
        self.assertEqual(a.situacao, 'conferir')

    def test_marca_pelo_prefixo_do_ean(self):
        sid = fornecedores.fornecedor(self.c, 'DISTRIBUIDORA TESTE', '11222333000181')
        cid = self.c.execute("INSERT INTO purchases(source, ref, day, supplier_id, total) VALUES('manual','t1','2026-12-01',?,0)",
                             (sid,)).lastrowid
        p1 = self.novo('LEITE ITALAC 1L')
        self.c.execute("INSERT INTO items(purchase_id, product_id, description, barcode, unit, qty, price, total) "
                       "VALUES(?,?,?,?,?,?,?,?)", (cid, p1, 'LEITE ITALAC 1L', '7898080640611', 'UN', '1', '5', 500))
        a = separacao.analisar(self.c, 'ACHOCOLATADO 400G', 'UN', ean='7898080640999')
        self.assertEqual(a.marca, 'Italac')
        self.assertEqual(a.situacao, 'conferir')

    def test_reanalisar_todos_conta_os_itens(self):
        self.novo('LEITE ITALAC 1L')
        self.novo('LIMAO', 'KG')
        total = self.c.execute('SELECT COUNT(*) FROM products').fetchone()[0]
        self.assertEqual(separacao.reanalisar_todos(self.c), total)

    def test_rotas(self):
        pid = self.novo('LEITE XPTO UHT 1L')
        r = app.GET['/api/comparacao/item'](self.c, {'id': str(pid)})
        self.assertEqual(r['situacao'], 'conferir')
        self.assertIn(pid, [x['id'] for x in app.GET['/api/comparacao/conferir'](self.c, {})])
        out = app.POST['/api/comparacao/corrigir'](self.c, {'id': pid, 'marca': 'Xpto', 'aplicar_semelhantes': True})
        self.assertEqual((out['item']['marca'], out['item']['origem']), ('Xpto', 'usuario'))
        self.assertNotIn(pid, [x['id'] for x in app.GET['/api/comparacao/conferir'](self.c, {})])
        voc = app.GET['/api/comparacao/vocabulario'](self.c, {'classe': 'marca'})
        self.assertIn('xpto', [x['termo'] for x in voc])
        r = app.POST['/api/comparacao/vocabulario'](self.c, {'termo': 'zeta', 'classe': 'marca', 'valor': 'Zeta', 'produto': ''})
        self.assertTrue(r['ok'])
        r = app.POST['/api/comparacao/vocabulario-excluir'](self.c, {'termo': 'zeta', 'produto': ''})
        self.assertTrue(r['ok'])
        self.assertEqual(app.GET['/api/comparacao/produtos'](self.c, {'q': 'leit'})[0]['nome'], 'Leite')
        self.assertTrue(app.GET['/api/comparacao/vocabulario'](self.c, {'padrao': '1'}))
        with self.assertRaises(ValueError):
            app.GET['/api/comparacao/item'](self.c, {'id': '999999'})

    def test_rota_aceita_caracteristicas_em_texto_ou_lista(self):
        pid = self.novo('LEITE ITALAC 1L')
        out = app.POST['/api/comparacao/corrigir'](self.c, {'id': pid, 'caracteristicas': ['A', 'B'], 'embalagem': 2})
        self.assertEqual((out['item']['caracteristicas'], out['item']['embalagem']), (['A', 'B'], 2))
        out = app.POST['/api/comparacao/corrigir'](self.c, {'id': pid, 'caracteristicas': 'C · D'})
        self.assertEqual(out['item']['caracteristicas'], ['C', 'D'])


class TestesMarcaEnsinadaNaoAtrapalha(Base):
    """Revisão 0.11 (visto nos dados reais): ensinar 'Original' como marca de cerveja não pode
    estragar 'Coca-Cola Original' nem 'Sprite Original', e deve reconhecer 'Original Lata' como cerveja."""

    def test_marca_ensinada_fica_no_produto(self):
        from moinho.cadastro import produtos as cad
        from moinho.cadastro import separacao as sep
        ids = {d: cad.produto(self.c, d, u) for d, u in [
            ('ORIGINAL 600ML', 'DZ'), ('ORIGINAL LATA 350ML CX CARTAO C/12 NPAL', 'CX'),
            ('COCA-COLA ORIGINAL PET 2L (6) FL', 'CX'), ('SPRITE ORIGINAL LT 350ml 6U FL', 'CX')]}
        antes = {d: sep.ler_item(self.c, i) for d, i in ids.items()}
        sep.corrigir(self.c, ids['ORIGINAL 600ML'], {'produto': 'Cerveja', 'tipo': '', 'marca': 'Original'})
        depois = {d: sep.ler_item(self.c, i) for d, i in ids.items()}
        self.assertEqual((depois['ORIGINAL 600ML']['produto'], depois['ORIGINAL 600ML']['marca']), ('Cerveja', 'Original'))
        lata = depois['ORIGINAL LATA 350ML CX CARTAO C/12 NPAL']
        self.assertEqual((lata['produto'], lata['marca'], lata['tamanho']), ('Cerveja', 'Original', '350 ml'))
        for d in ('COCA-COLA ORIGINAL PET 2L (6) FL', 'SPRITE ORIGINAL LT 350ml 6U FL'):
            self.assertEqual((depois[d]['produto'], depois[d]['marca'], depois[d]['situacao']),
                             (antes[d]['produto'], antes[d]['marca'], antes[d]['situacao']), d)


@pytest.mark.parametrize('descricao, unidade, produto, marca', [
    ('COCA COLA LT12 350ML FL', 'CX', 'Refrigerante cola', 'Coca-Cola'),
    ('SPRITE ORIGINAL LT 350ml 6U FL', 'CX', 'Refrigerante limão', 'Sprite'),
    ('FANTA UVA LT 350ML FL 06', 'CX', 'Refrigerante uva', 'Fanta'),
    ('SUKITA UVA LATA 350ML SH C/12 NPAL', 'CX', 'Refrigerante uva', 'Sukita'),
    ('SUKITA LATA 350ML SH C/12 NPAL', 'CX', 'Refrigerante laranja', 'Sukita'),
    ('GUARANA CHP ANTARCTICA LATA 350ML SH C/12 NPAL', 'CX', 'Refrigerante guaraná', 'Antarctica'),
    ('SCHW CITRUS ORIGINAL LT 350ML 6U FI', 'CX', 'Refrigerante citrus', 'Schweppes'),
])
def test_refrigerante_por_sabor(descricao, unidade, produto, marca):
    """Decisão do usuário (0.11): refrigerante é comparado por sabor; marca que já diz o sabor completa."""
    from moinho.cadastro import separacao as sep
    with banco.transacao() as c:
        a = sep.analisar(c, descricao, unidade)
    assert (a.produto, a.marca, a.situacao) == (produto, marca, 'certo')


def test_refrigerante_sem_sabor_vai_para_conferir():
    """Sem sabor e sem marca que diga o sabor: não junta com os outros refrigerantes."""
    from moinho.cadastro import separacao as sep
    with banco.transacao() as c:
        a = sep.analisar(c, 'REFRIGERANTE 2L', 'UN')
    assert (a.produto, a.situacao) == ('Refrigerante', 'conferir')
