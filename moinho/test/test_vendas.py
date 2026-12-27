"""Planilhas de caixa: leitor xlsx, interpretação (datas trocadas, colunas fora do lugar, "168+9"),
importação sem duplicar e tela Vendas. Só planilhas fictícias, criadas aqui."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import
import json
import os
import shutil
import tempfile
import zipfile
from datetime import date
from xml.sax.saxutils import escape

from moinho.test.apoio import *  # noqa: F401,F403
from moinho.telas import configuracoes, vendas as tela_vendas
from moinho.vendas import caixa, importar as imp, xlsx


def _serial(d):
    return (d - date(1899, 12, 30)).days


def escrever_xlsx(caminho, abas):
    """Cria um .xlsx mínimo: abas = {nome: {'A1': valor}}; texto vira inlineStr, número vira número."""
    with zipfile.ZipFile(caminho, 'w') as z:
        z.writestr('[Content_Types].xml',
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        folhas, rels = [], []
        for i, (nome, cel) in enumerate(abas.items(), 1):
            folhas.append(f'<sheet name="{escape(nome)}" sheetId="{i}" r:id="rId{i}"/>')
            rels.append(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml" Type="x"/>')
            linhas = {}
            for k, v in cel.items():
                linhas.setdefault(int(''.join(ch for ch in k if ch.isdigit())), []).append((k, v))
            corpo = ''
            for n in sorted(linhas):
                cs = ''.join(f'<c r="{k}"><v>{v}</v></c>' if isinstance(v, (int, float))
                             else f'<c r="{k}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for k, v in linhas[n])
                corpo += f'<row r="{n}">{cs}</row>'
            z.writestr(f'xl/worksheets/sheet{i}.xml',
                       '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       f'<sheetData>{corpo}</sheetData></worksheet>')
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + ''.join(folhas) + '</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + ''.join(rels) + '</Relationships>')


CAB_PESSOAS = ['DIA', 'BUFFET', 'RODIZIO', 'MAR', 'chuleta', 'JANTA ', 'MAR', 'CARTAO C+A']


def planilha(dias, pessoas=None, cab_pessoas=None):
    """dias = [(data digitada ou texto, {turno: (dinheiro, debito, credito, pix)})]; pessoas = {dia: [valores]}."""
    cel = {'A1': 'DATA', 'B1': 'TIPO', 'C1': 'QTDD',
           'D1': 'DINHEIRO', 'E1': 'DEBITO', 'F1': 'CREDITO', 'G1': 'PIX', 'H1': 'TOTAL'}
    lin = 3
    for digitada, turnos in dias:
        cel[f'A{lin}'] = _serial(digitada) if isinstance(digitada, date) else digitada
        for j, (rotulo, turno) in enumerate((('CAFÉ', 'cafe'), ('ALMOÇO', 'almoco'), ('TARDE ', 'tarde'), ('JANTA', 'janta'))):
            cel[f'B{lin + j}'] = rotulo
            for col, v in zip('DEFG', turnos.get(turno, (0, 0, 0, 0))):
                cel[f'{col}{lin + j}'] = v
            cel[f'H{lin + j}'] = round(sum(turnos.get(turno, (0, 0, 0, 0))), 2)
        cel[f'B{lin + 4}'] = 'TOTAL GERAL'
        lin += 6
    for col, nome in zip('KLMNOPQR', cab_pessoas or CAB_PESSOAS):
        cel[f'{col}2'] = nome
    for i, (dia, contagem) in enumerate((pessoas or {}).items()):
        cel[f'K{3 + i}'] = dia
        for col, v in zip('LMNOPQ', contagem):
            cel[f'{col}{3 + i}'] = v
    return cel


class TestesLeitor(unittest.TestCase):
    """xlsx.ler"""

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp(prefix='moinho-caixa-'))

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_le_texto_e_numero(self):
        escrever_xlsx(self.pasta / 'a.xlsx', {'Planilha1': {'A1': 'DATA', 'B2': 12.5, 'C3': '168+9'}})
        self.assertEqual(xlsx.ler(self.pasta / 'a.xlsx'), {'Planilha1': {'A1': 'DATA', 'B2': '12.5', 'C3': '168+9'}})

    def test_arquivo_que_nao_e_planilha(self):
        (self.pasta / 'b.xlsx').write_bytes(b'nao sou um zip')
        with self.assertRaises(xlsx.PlanilhaInvalida):
            xlsx.ler(self.pasta / 'b.xlsx')


class TestesInterpretar(unittest.TestCase):
    """caixa.interpretar"""

    def test_data_digitada_errada_vale_o_numero_do_dia(self):
        cel = planilha([(date(2026, 11, 7), {'almoco': (100, 50.5, 200, 10)}),
                        (date(2026, 10, 13), {'almoco': (1, 0, 0, 0)}),       # mês trocado na digitação
                        (date(2026, 12, 2), {'cafe': (5, 0, 0, 0)})])         # dia 2: já é dezembro
        r = caixa.interpretar('Planilha1', cel, 'CAIXA NOVEMBRO', 7)
        self.assertEqual(r['periodo'], '2026-11')
        self.assertEqual((r['inicio'], r['fim']), ('2026-11-07', '2026-12-06'))
        self.assertEqual(sorted(r['vendas']), ['2026-11-07', '2026-11-13', '2026-12-02'])
        self.assertEqual(r['vendas']['2026-11-07']['almoco'], {'dinheiro': 10000, 'debito': 5050, 'credito': 20000, 'pix': 1000})
        self.assertIn('13/10/2026 → 13/11/2026', r['avisos'][0])

    def test_mes_pelo_nome_mesmo_com_metade_das_datas_trocadas(self):
        dias = [(date(2026, 7, d), {'almoco': (1, 0, 0, 0)}) for d in range(7, 20)]
        dias += [(date(2026, 8, d), {'almoco': (1, 0, 0, 0)}) for d in range(20, 25)]
        r = caixa.interpretar('Planilha1', planilha(dias), 'CAIXA AGOSTO', 7)
        self.assertEqual(r['periodo'], '2026-08')
        self.assertIn('2026-08-10', r['vendas'])

    def test_mes_pela_aba_e_ano_pelas_datas(self):
        r = caixa.interpretar('DEZEMBRO', planilha([(date(2025, 12, 11), {'almoco': (1, 0, 0, 0)}),
                                                    (date(2026, 1, 2), {'almoco': (1, 0, 0, 0)})]), 'TABELA CAIXA', 7)
        self.assertEqual(r['periodo'], '2025-12')
        self.assertEqual(sorted(r['vendas']), ['2025-12-11', '2026-01-02'])

    def test_data_em_texto_e_bloco_sem_data(self):
        cel = planilha([(date(2026, 9, 30), {'almoco': (1, 0, 0, 0)}), ('02//10', {'almoco': (2, 0, 0, 0)}),
                        ('', {'almoco': (3, 0, 0, 0)})])
        del cel['A15']
        r = caixa.interpretar('Planilha1', cel, 'CAIXA SETEMBRO', 7)
        self.assertEqual(sorted(r['vendas']), ['2026-09-30', '2026-10-02', '2026-10-03'])
        self.assertTrue(any('sem data' in a for a in r['avisos']))

    def test_dia_que_nao_existe(self):
        r = caixa.interpretar('Planilha1', planilha([(date(2026, 2, 28), {'almoco': (1, 0, 0, 0)}),
                                                     (date(2026, 3, 1), {'almoco': (1, 0, 0, 0)})]), 'CAIXA FEVEREIRO', 7)
        self.assertEqual(sorted(r['vendas']), ['2026-02-28', '2026-03-01'])
        cel = planilha([(date(2026, 2, 28), {'almoco': (1, 0, 0, 0)}), ('30/02', {'almoco': (9, 0, 0, 0)})])
        r = caixa.interpretar('Planilha1', cel, 'CAIXA FEVEREIRO', 1)
        self.assertEqual(list(r['vendas']), ['2026-02-28'])
        self.assertTrue(any('não existe' in a for a in r['avisos']))

    def test_pessoas_por_nome_da_coluna_soma_e_marmitas(self):
        dias = [(date(2026, 11, 7), {'almoco': (1, 0, 0, 0)})]
        r = caixa.interpretar('Planilha1', planilha(dias, {7: [17, '168+9', 3, 2, 5, 1]}), 'CAIXA NOVEMBRO', 7)
        self.assertEqual(r['pessoas']['2026-11-07'], {'buffet': 17, 'rodizio': 177, 'marmita_almoco': 3, 'chuleta': 2,
                                                      'janta': 5, 'marmita_janta': 1})
        # formato antigo: sem chuleta, JANTA antes do segundo MAR, e CARTAO logo depois
        antigo = planilha(dias, {7: [10, 20, 4, 6, 2, 999]}, ['DIA', 'BUFFET', 'RODIZIO', 'MAR', 'JANTA', 'MAR', 'CARTAO C+A'])
        r = caixa.interpretar('Planilha1', antigo, 'CAIXA NOVEMBRO', 7)
        self.assertEqual(r['pessoas']['2026-11-07'], {'buffet': 10, 'rodizio': 20, 'marmita_almoco': 4, 'janta': 6,
                                                      'marmita_janta': 2})

    def test_texto_no_lugar_de_numero_vira_aviso(self):
        dias = [(date(2026, 11, 7), {'almoco': (1, 0, 0, 0)})]
        cel = planilha(dias, {7: ['hhy', 3, 0, 0, 0, 0]})
        cel['E4'] = 'começa uma tabela nova'
        r = caixa.interpretar('Planilha1', cel, 'CAIXA NOVEMBRO', 7)
        self.assertEqual(r['pessoas']['2026-11-07']['buffet'], 0)
        self.assertEqual(r['vendas']['2026-11-07']['almoco']['debito'], 0)
        self.assertEqual(sum('não' in a for a in r['avisos']), 2)

    def test_total_diferente_da_soma_vira_aviso(self):
        cel = planilha([(date(2026, 11, 7), {'almoco': (100, 0, 0, 0)})])
        cel['H4'] = 150
        r = caixa.interpretar('Planilha1', cel, 'CAIXA NOVEMBRO', 7)
        self.assertEqual(r['vendas']['2026-11-07']['almoco']['dinheiro'], 10000)
        self.assertTrue(any('TOTAL da planilha (R$ 150,00)' in a for a in r['avisos']))

    def test_outro_formato_nao_e_caixa(self):
        self.assertIsNone(caixa.interpretar('Planilha1', {'A1': 'SEMANA 1', 'B1': 'TOTAL GASTOS'}, 'AGOSTO', 7))

    def test_somas(self):
        self.assertEqual(caixa._soma('168+9'), 177)  # pylint: disable=protected-access
        self.assertEqual(caixa._soma('-'), 0)  # pylint: disable=protected-access
        self.assertIsNone(caixa._soma('9 comerc'))  # pylint: disable=protected-access


class TestesImportar(Base):
    """importação e tela"""

    def setUp(self):
        super().setUp()
        self.pasta = Path(tempfile.mkdtemp(prefix='moinho-caixa-'))
        self.c.execute("INSERT OR REPLACE INTO preferencias VALUES('inicio_mes','7')")

    def tearDown(self):
        super().tearDown()
        shutil.rmtree(self.pasta, ignore_errors=True)

    def _novembro(self, nome='CAIXA NOVEMBRO.xlsx', dias=2):
        lista = [(date(2026, 11, 7 + i), {'almoco': (100, 0, 0, 0), 'janta': (0, 0, 0, 50)}) for i in range(dias)]
        escrever_xlsx(self.pasta / nome, {'Planilha1': planilha(lista, {7 + i: [10, 5, 0, 0, 0, 0] for i in range(dias)})})

    def test_importar_duas_vezes_nao_duplica(self):
        self._novembro()
        escrever_xlsx(self.pasta / 'AGOSTO.xlsx', {'Planilha1': {'A1': 'SEMANA 1'}})
        r = imp.importar(self.c, self.pasta, 7)
        self.assertEqual((r['meses'], r['dias']), (1, 2))
        self.assertEqual([x['arquivo'] for x in r['ignorados']], ['AGOSTO.xlsx'])
        imp.importar(self.c, self.pasta, 7)
        self.assertEqual(self.c.execute('SELECT COUNT(*), SUM(dinheiro+pix) FROM vendas').fetchone()[:], (4, 30000))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM vendas_pessoas').fetchone()[0], 2)

    def test_mes_atualizado_substitui_e_outros_meses_ficam(self):
        self.c.execute("INSERT INTO vendas(dia, turno, dinheiro) VALUES('2026-10-10','almoco',777)")
        self._novembro(dias=3)
        imp.importar(self.c, self.pasta, 7)
        self._novembro(dias=1)     # a planilha foi corrigida: só um dia
        imp.importar(self.c, self.pasta, 7)
        dias = [r[0] for r in self.c.execute('SELECT DISTINCT dia FROM vendas ORDER BY dia')]
        self.assertEqual(dias, ['2026-10-10', '2026-11-07'])

    def test_mesmo_mes_em_duas_planilhas_fica_a_com_mais_dias(self):
        self._novembro('CAIXA NOVEMBRO.xlsx', dias=2)
        (self.pasta / 'Downloads').mkdir()
        self._novembro('Downloads/CAIXA NOVEMBRO.xlsx', dias=5)
        r = imp.importar(self.c, self.pasta, 7)
        self.assertEqual(r['dias'], 5)
        self.assertIn('mais dias', r['ignorados'][0]['motivo'])

    def test_pendente_quando_a_planilha_muda(self):
        self._novembro()
        self.assertTrue(imp.pendente(self.c, self.pasta))
        imp.importar(self.c, self.pasta, 7)
        self.assertFalse(imp.pendente(self.c, self.pasta))
        self._novembro(dias=3)
        os.utime(self.pasta / 'CAIXA NOVEMBRO.xlsx', ns=(1, 1))
        self.assertTrue(imp.pendente(self.c, self.pasta))

    def test_planilha_de_boletos_do_ano_na_mesma_pasta_nao_e_caixa(self):
        ano = self.pasta / '2027'
        ano.mkdir()
        (ano / 'boletos-2027.xlsx').write_bytes(b'nao e caixa')
        (ano / 'outra.xlsx').write_bytes(b'nao e caixa')
        self.assertEqual([p.name for p in imp._planilhas(self.pasta)[1] if p.parent == ano], ['outra.xlsx'])

    def test_sem_pasta(self):
        with self.assertRaises(ValueError):
            imp.importar(self.c, '', 7)
        with self.assertRaises(ValueError):
            configuracoes.salvar(self.c, {'vendas_pasta': str(self.pasta / 'nao-existe')})
        self.assertEqual(configuracoes.salvar(self.c, {'vendas_pasta': str(self.pasta)})['vendas_pasta'], str(self.pasta))

    def test_tela_vendas(self):
        self._novembro()
        configuracoes.salvar(self.c, {'vendas_pasta': str(self.pasta)})
        tela_vendas.importar(self.c, {})
        fiscal.salvar_despesa(self.c, {'fornecedor': 'Loja', 'day': '2026-11-07',
                                       'itens': [{'nome': 'Arroz', 'area': 'Cozinha', 'valor': '30'}]})
        d = tela_vendas.vendas(self.c, {'inicio': '2026-11-07', 'fim': '2026-12-06'})
        self.assertEqual(d['total'], 30000)
        self.assertEqual(d['total_pessoas'], 30)
        self.assertEqual(d['venda_por_pessoa'], 1000)
        self.assertEqual((d['gastos']['compras'], d['gastos']['compras_pct']), (3000, 10.0))
        self.assertEqual(d['dias'][0]['dia'], '2026-11-08')
        antes = tela_vendas.vendas(self.c, {'inicio': '2026-10-07', 'fim': '2026-11-06'})
        self.assertTrue(antes['gastos']['incompleto'])
        self.assertIsNone(antes['gastos']['compras_pct'])
        self.assertEqual(d['importacao']['meses'][0]['periodo'], '2026-11')
        self.assertFalse(d['importacao']['pendente'])
        self.assertEqual(json.loads(json.dumps(d))['formas']['pix'], 10000)


class TestesEventos(Base):
    """aba de eventos no fim da planilha"""

    def setUp(self):
        super().setUp()
        self.pasta = Path(tempfile.mkdtemp(prefix='moinho-caixa-'))

    def tearDown(self):
        super().tearDown()
        shutil.rmtree(self.pasta, ignore_errors=True)

    def test_le_texto_com_valor_e_valor_em_outra_celula(self):
        eventos, avisos = caixa.interpretar_eventos('Planilha2', {
            'A1': 'HAVER UPL 1759,20', 'A2': 'ALMOCO DIA 19/11  R$485,50', 'A3': 'bodas', 'B3': 9518,
            'A4': 'festa 20/11', 'A5': 'valor 1.200'}, '2026-11', 7)
        self.assertEqual([(e['descricao'], e['valor'], e['dia'], e['tipo']) for e in eventos], [
            ('HAVER UPL', 175920, None, 'haver'), ('ALMOCO DIA 19/11', 48550, '2026-11-19', 'evento'),
            ('bodas', 951800, None, 'evento'), ('valor', 120000, None, 'evento')])
        self.assertEqual(len(avisos), 1)        # "festa 20/11" não tem valor: não vira 11 reais

    def test_importa_e_soma_nas_vendas_sem_o_haver(self):
        cel = planilha([(date(2026, 11, 7), {'almoco': (100, 0, 0, 0)})])
        escrever_xlsx(self.pasta / 'CAIXA NOVEMBRO.xlsx', {'Planilha1': cel, 'Planilha2': {
            'A1': 'HAVER UPL 1759,20', 'A2': 'formatura', 'B2': 50}})
        r = imp.importar(self.c, self.pasta, 7)
        self.assertEqual(r['meses'], 1)
        d = tela_vendas.vendas(self.c, {'inicio': '2026-11-07', 'fim': '2026-12-06'})
        self.assertEqual((d['total_turnos'], d['total_eventos'], d['total'], d['a_receber']), (10000, 5000, 15000, 175920))
        self.assertEqual(len(d['eventos']), 2)
        self.assertEqual(tela_vendas.vendas(self.c, {'inicio': '2026-11-10', 'fim': '2026-11-20'})['eventos'], [])
        imp.importar(self.c, self.pasta, 7)      # de novo: não duplica
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM vendas_eventos').fetchone()[0], 2)
