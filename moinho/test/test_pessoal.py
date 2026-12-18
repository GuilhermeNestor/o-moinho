"""Testes de pessoal (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesPessoal(Base):
    """pessoal"""

    def test_pessoal_painel_e_areas(self):
        fiscal.salvar_despesa(self.c, {'fornecedor':'Loja', 'day':'2026-12-05',
            'itens':[{'nome':'Arroz','area':'Cozinha','valor':'21,50'}]})
        folha = dict(tipo='funcionarios',mes='2026-12',nome='Ana',funcao='Caixa',valor='2.000,50')
        extra = dict(tipo='extras',mes='2026-12',nome='José',dia='2026-12-15',valor='120')
        for o in [folha,extra]:
            app.POST['/api/pessoal'](self.c,o)
        q = dict(inicio='2026-12-01',fim='2026-12-31')
        i = app.GET['/api/inicio'](self.c,q)
        self.assertEqual((i['total'],i['folha'],i['extras'],i['total_compras']),(214200,200050,12000,2150))
        self.assertEqual((i['compras'],),(1,))
        self.assertEqual(sum(x['total'] for x in i['areas']),i['total'])
        self.assertEqual(len(i['fornecedores']),1)
        for area,nome in [('Extras','José'),('Folha de pagamento','Ana')]:
            d = relatorios.consumo(self.c,dict(q,area=area))
            self.assertEqual(d['total_periodo'],i['total'])
            self.assertEqual(d['pessoal'][0]['nome'],nome)
            self.assertFalse(d['itens'])
        self.assertEqual(precos.consulta(self.c,q)['produtos'],1)
        self.assertEqual(len(relatorios.itens(self.c,q)),1)
        self.assertNotIn('José',relatorios.planilha(self.c,q).decode('utf-8-sig'))
        self.assertEqual(relatorios.inicio(self.c,dict(q,inicio='2026-12-15'))['total'],12000)
        self.assertEqual(relatorios.inicio(self.c,dict(q,fim='2026-12-01'))['total'],200050)
        vazio = relatorios.inicio(self.c,dict(inicio='2027-01-01'))
        self.assertEqual({x['label']:x['total'] for x in vazio['areas']},{'Folha de pagamento':0,'Extras':0})

    def test_folha_mensal_copiar_sem_duplicar(self):
        salvar = app.POST['/api/pessoal']
        copiar = app.POST['/api/folha-copiar']
        listar = app.GET['/api/pessoal']
        dez = dict(tipo='funcionarios',mes='2026-12')
        jan = dict(tipo='funcionarios',mes='2027-01')
        for nome in ['José','Maria']:
            salvar(self.c,dict(dez,nome=nome,funcao='Cozinha',valor='1.500'))
        salvar(self.c,dict(tipo='extras',mes='2026-12',dia='2026-12-24',nome='João',valor='100,00'))
        self.assertEqual(listar(self.c,jan)['quantidade_anterior'],2)
        self.assertEqual(listar(self.c,jan)['total'],0)
        self.assertEqual(copiar(self.c,jan)['copiados'],2)
        with self.assertRaises(ValueError):
            copiar(self.c,jan)
        with self.assertRaises(ValueError):
            copiar(self.c,dict(jan,tipo='extras'))
        self.assertEqual(listar(self.c,dict(jan,tipo='extras'))['total'],0)
        self.assertEqual(listar(self.c,jan)['total'],300000)
        pessoa = listar(self.c,jan)['lista'][0]
        salvar(self.c, dict(jan,id=pessoa['id'],nome='Novo nome',funcao='Caixa',valor='2000.25'))
        self.assertEqual(listar(self.c,jan)['total'],350025)
        self.assertEqual(listar(self.c,dez)['total'],300000)
        app.POST['/api/pessoal-excluir'](self.c,dict(jan,id=pessoa['id']))
        self.assertEqual(listar(self.c,jan)['total'],150000)
        self.assertEqual(listar(self.c,dez)['total'],300000)

    def test_pessoal_duplicados_e_limites(self):
        salvar = app.POST['/api/pessoal']
        base = dict(tipo='extras',mes='2026-12',dia='2026-12-14',nome='João',valor='120,50')
        r = salvar(self.c,base)
        self.assertIn('aviso',salvar(self.c,dict(base,nome=' joÃO ')))
        self.assertEqual(relatorios.inicio(self.c,{})['total'],12050)
        salvar(self.c,dict(base,confirmar=True))
        salvar(self.c,dict(base,dia='2026-12-15'))
        self.assertEqual(relatorios.inicio(self.c,{})['total'],36150)
        self.assertEqual(relatorios.inicio(self.c,{'inicio':'2026-12-15'})['extras'],12050)
        for chave,valor in [('tipo','outros'),('mes','2026-13'),('dia','2026-11-15'),('dia','2026-12-32'),
                            ('nome','  '),('valor','-1'),('valor','0'),('valor','1,009'),('valor','Infinity')]:
            with self.assertRaises(ValueError):
                salvar(self.c,{**base,chave:valor})
        with self.assertRaises(ValueError):
            salvar(self.c,dict(base,tipo='funcionarios'))
        with self.assertRaises(ValueError):
            app.POST['/api/pessoal-excluir'](self.c,dict(base,id=r['id'],tipo='funcionarios'))
        folha = dict(base,tipo='funcionarios',funcao='Atendente')
        salvar(self.c,folha)
        self.assertIn('aviso',salvar(self.c,dict(folha,valor=130)))
        self.assertEqual(relatorios.inicio(self.c,{})['folha'],12050)

    def test_pessoal_edicao_e_exclusao(self):
        dados = dict(tipo='extras',mes='2026-12',dia='2026-12-01',nome=' Maria ',valor='R$ 180,00')
        codigo = app.POST['/api/pessoal'](self.c,dados)['id']
        alterar = dict(dados,id=codigo,dia='2026-12-08',valor=200)
        app.POST['/api/pessoal'](self.c,alterar)
        lista = app.GET['/api/pessoal'](self.c,dados)['lista']
        self.assertEqual(len(lista),1)
        self.assertEqual((lista[0]['nome'],lista[0]['funcao'],lista[0]['valor']),('Maria','',20000))
        self.assertEqual(relatorios.inicio(self.c,{'fim':'2026-12-07'})['total'],0)
        app.POST['/api/pessoal-excluir'](self.c,alterar)
        self.assertEqual(relatorios.inicio(self.c,{})['total'],0)

    def test_cadastro_e_registro_dos_marcados(self):
        cad = app.POST['/api/cadastro']
        reg = app.POST['/api/pessoal-registrar']
        listar = app.GET['/api/pessoal']
        ana = cad(self.c,dict(tipo='funcionarios',nome='Ana',funcao='Caixa',valor='2.000'))['id']
        beto = cad(self.c,dict(tipo='funcionarios',nome='Beto',funcao='Cozinha',valor='1.800'))['id']
        with self.assertRaises(ValueError):
            cad(self.c,dict(tipo='funcionarios',nome=' ana ',funcao='X',valor='1'))
        jan = dict(tipo='funcionarios',mes='2027-01')
        self.assertEqual(len(listar(self.c,jan)['cadastro']),2)
        r = reg(self.c,dict(jan,itens=[{'id':ana},{'id':beto,'valor':'1.900,00'}]))
        self.assertEqual((r['registrados'],r['total']),(2,390000))
        self.assertIn('aviso',reg(self.c,dict(jan,itens=[{'id':ana}])))
        self.assertEqual(listar(self.c,jan)['total'],390000)
        self.assertEqual(listar(self.c,dict(jan,mes='2027-02'))['total'],0)
        self.assertEqual(listar(self.c,jan)['cadastro'][1]['valor'],180000)  # cadastro não muda
        app.POST['/api/cadastro-excluir'](self.c,dict(tipo='funcionarios',id=ana))
        self.assertEqual(listar(self.c,jan)['total'],390000)  # despesa já lançada continua
        x = cad(self.c,dict(tipo='extras',nome='Garçom sábado',valor='150'))['id']
        ext = dict(tipo='extras',mes='2027-01',dia='2027-01-09')
        reg(self.c,dict(ext,itens=[{'id':x}]))
        self.assertIn('aviso',reg(self.c,dict(ext,itens=[{'id':x}])))
        reg(self.c,dict(ext,dia='2027-01-16',itens=[{'id':x}]))
        self.assertEqual(listar(self.c,ext)['total'],30000)
        with self.assertRaises(ValueError):
            reg(self.c,dict(ext,itens=[]))

    def test_mes_comeca_em_dia_escolhido(self):
        app.POST['/api/inicio-mes'](self.c,{'dia':10})
        self.assertEqual(app.GET['/api/config'](self.c,{})['inicio_mes'],10)
        for dia in (0,29,'x'):
            with self.assertRaises(ValueError):
                app.POST['/api/inicio-mes'](self.c,{'dia':dia})
        salvar = app.POST['/api/pessoal']
        salvar(self.c,dict(tipo='funcionarios',mes='2027-01',nome='Ana',funcao='Caixa',valor='1000'))
        salvar(self.c,dict(tipo='extras',mes='2027-01',dia='2027-02-05',nome='Zé',valor='100'))
        with self.assertRaises(ValueError):
            salvar(self.c,dict(tipo='extras',mes='2027-01',dia='2027-01-05',nome='Zé',valor='100'))
        janeiro = dict(inicio='2027-01-10',fim='2027-02-09')
        i = relatorios.inicio(self.c,janeiro)
        self.assertEqual((i['folha'],i['extras']),(100000,10000))
        self.assertEqual(relatorios.inicio(self.c,dict(inicio='2026-12-10',fim='2027-01-09'))['total'],0)
        d = app.GET['/api/pessoal'](self.c,dict(tipo='extras',mes='2027-01'))
        self.assertEqual((d['inicio'],d['fim'],d['total']),('2027-01-10','2027-02-09',10000))
        from datetime import date
        self.assertEqual(relatorios.periodo_anterior('2027-01-10','2027-02-09',date(2027,1,20),10),
                         ('2026-12-10','2026-12-20','2027-01-20'))

    def test_entradas_invalidas(self):
        salvar, listar = app.POST['/api/pessoal'], app.GET['/api/pessoal']
        ok = dict(tipo='funcionarios', mes='2026-12', nome='Ana', funcao='Caixa', valor='1.000,00')
        for mudanca in ({'tipo': 'outro'}, {'mes': '2026-13'}, {'mes': '2026-1'}, {'mes': ''}, {'nome': ''},
                        {'nome': 'N' * 500}, {'funcao': ''}, {'funcao': 'F' * 500}, {'valor': '0'}, {'valor': '-5'},
                        {'valor': 'abc'}, {'valor': '9' * 40}, {'valor': '1e30'}, {'id': 999999}):
            with self.assertRaises(ValueError, msg=str(mudanca)):
                salvar(self.c, {**ok, **mudanca})
        for q in ({'tipo': 'extras'}, {'tipo': 'extras', 'mes': '2026-99'}, {'mes': '2026-12'}):
            with self.assertRaises(ValueError, msg=str(q)):
                listar(self.c, q)
        for dia in ('2026-02-31', 'ontem', '2027-01-15'):
            with self.assertRaises(ValueError, msg=dia):
                salvar(self.c, dict(tipo='extras', mes='2026-12', nome='José', dia=dia, valor='10'))
        for rota, o in (('/api/pessoal-excluir', {'tipo': 'extras', 'mes': '2026-12', 'id': 999999}),
                        ('/api/cadastro-excluir', {'tipo': 'extras', 'id': 999999}),
                        ('/api/pessoal-registrar', {'tipo': 'extras', 'mes': '2026-12', 'itens': []}),
                        ('/api/pessoal-registrar', {'tipo': 'extras', 'mes': '2026-12', 'itens': [{'id': 999999}]}),
                        ('/api/folha-copiar', {'tipo': 'extras', 'mes': '2026-12'})):
            with self.assertRaises(ValueError, msg=rota):
                app.POST[rota](self.c, o)
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM pessoal').fetchone()[0], 0)
