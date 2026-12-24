"""Testes de cupom (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesCupom(Base):
    """cupom"""

    def test_cupom_de_mercado_le_a_pagina_da_sefaz(self):
        d = cupom.ler(cupom_html())
        self.assertEqual((d['mercado'], d['doc'], d['day'], d['numero'], d['serie']),
                         ('IRMAOS MUFFATO E CIA LTDA', '76430438011297', '2026-11-03', '197992', '16'))
        self.assertEqual(d['chave'], '41261176430438011297650160001979921123456789')
        self.assertEqual((len(d['itens']), d['total'], d['pagar'], d['aviso'], d['identificado']), (6, '315.95', '315.95', '', False))
        self.assertEqual(d['itens'][0], {'nome': 'LIMAO', 'codigo': '959', 'qtd': '2.74', 'unidade': 'KG', 'valor': '35.59'})
        self.assertEqual([i['nome'] for i in d['itens']], ['LIMAO', 'MAMAO FORMOSA', 'KIWI FRUTITAS 600G', 'BROCOLIS NINJA', 'ALHO', 'CENOURA'])
        self.assertEqual(d['itens'][2]['unidade'], 'UN')
        # também funciona com o texto copiado da página (Ctrl+A, Ctrl+C)
        texto = cupom.texto_da_pagina(cupom_html())
        self.assertEqual(len(cupom.ler(texto)['itens']), 6)
        # soma diferente do valor a pagar: avisa
        self.assertIn('diferente', cupom.ler(cupom_html(pagar='300,00'))['aviso'])
        with self.assertRaises(ValueError):
            cupom.ler('texto qualquer sem itens')

    def test_cupom_vira_despesa_sem_cnpj_da_empresa_e_nao_duplica(self):
        d = app.POST['/api/cupom-ler'](self.c, {'texto': cupom_html()})
        self.assertIsNone(d['existente'])
        itens = [{'nome': i['nome'], 'qtd': i['qtd'], 'unidade': i['unidade'], 'valor': i['valor'],
                  'area': app.GET['/api/sugerir'](self.c, {'nome': i['nome'], 'fornecedor': d['mercado']})['area']} for i in d['itens']]
        cid = fiscal.salvar_despesa(self.c, {'fornecedor': d['mercado'], 'doc': d['doc'], 'day': d['day'], 'ref': d['chave'],
                                             'notes': 'Cupom NFC-e', 'itens': itens})
        compra = relatorios.compra(self.c, {'id': cid})
        self.assertEqual((compra['total'], compra['source'], len(compra['itens'])), (31595, 'Manual', 6))
        areas = {i['produto']: i['area'] for i in compra['itens']}
        self.assertEqual(areas['LIMAO'], 'Cozinha')
        self.assertEqual(areas['BROCOLIS NINJA'], 'Cozinha')
        subs = {r['name']: r['sub'] for r in self.c.execute('SELECT name, sub FROM products')}
        self.assertEqual(subs['LIMAO'], 'Hortifruti')
        self.assertEqual(app.POST['/api/cupom-ler'](self.c, {'texto': cupom_html()})['existente'], cid)
        with self.assertRaises(ValueError):
            fiscal.salvar_despesa(self.c, {'fornecedor': d['mercado'], 'day': d['day'], 'ref': d['chave'], 'itens': itens})

    def test_cupom_por_link_do_qrcode(self):
        link = 'http://www.fazenda.pr.gov.br/nfce/qrcode?p=41261176430438011297650160001979921123456789|2|1|1|AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
        self.assertEqual(cupom.achar_link('veja ' + link + ' ok'), link)
        for ruim in ('http://evil.example.com/nfce/qrcode?p=1', 'https://www.fazenda.pr.gov.br/outra?p=1',
                     'http://www.fazenda.pr.gov.br.evil.com/nfce/qrcode?p=1', 'sem link'):
            self.assertIsNone(cupom.achar_link(ruim), ruim)
        pedidos = []
        antigo = cupom._abrir
        cupom._abrir = lambda url: (pedidos.append(url), cupom_html().encode('utf-8'))[1]
        try:
            d = app.POST['/api/cupom-ler'](self.c, {'texto': link})
        finally:
            cupom._abrir = antigo
        self.assertEqual(len(pedidos), 1)
        self.assertTrue(pedidos[0].startswith('https://www.fazenda.pr.gov.br/nfce/qrcode?p='))
        self.assertEqual((len(d['itens']), d['mercado'], d['doc']), (6, 'IRMAOS MUFFATO E CIA LTDA', '76430438011297'))
        with self.assertRaises(ValueError):
            cupom.baixar('http://evil.example.com/nfce/qrcode?p=1')
        def falha(url):
            raise OSError('sem rede')
        cupom._abrir = falha
        try:
            with self.assertRaises(ValueError) as erro:
                cupom.baixar(link)
        finally:
            cupom._abrir = antigo
        self.assertIn('Ctrl+A', str(erro.exception))

    def test_link_fora_do_dominio_da_sefaz_pr_e_recusado(self):
        ruins = ['https://www.fazenda.pr.gov.br.malicioso.com/nfce/qrcode?p=1', 'https://exemplo.com/nfce/qrcode?p=1',
                 'http://localhost/nfce/qrcode?p=1', 'https://www.fazenda.pr.gov.br/outra/pagina?p=1',
                 'https://www.fazenda.pr.gov.br/nfce/qrcode', 'file:///c:/dados/config.json',
                 'https://usuario@exemplo.com/www.fazenda.pr.gov.br/nfce/qrcode?p=1']
        for u in ruins:
            self.assertIsNone(cupom.achar_link('veja ' + u))
            with patch.object(cupom, '_abrir') as abrir:
                with self.assertRaises(cupom.CupomInvalido):
                    cupom.baixar(u)
                abrir.assert_not_called()                        # nem chega a abrir a rede
        bom = 'https://www.fazenda.pr.gov.br/nfce/qrcode?p=4126|2|1|1|ABC'
        self.assertEqual(cupom.achar_link('texto ' + bom + ' fim'), bom)

    def test_pagina_enorme_ou_falha_de_rede_nao_quebra(self):
        bom = 'https://www.fazenda.pr.gov.br/nfce/qrcode?p=1'
        with patch.object(cupom, '_abrir', return_value=b'x' * (cupom.LIMITE + 1)):
            with self.assertRaises(cupom.CupomInvalido):
                cupom.baixar(bom)
        with patch.object(cupom, '_abrir', side_effect=OSError('sem rede')):
            with self.assertRaises(cupom.CupomInvalido):
                cupom.baixar(bom)
        for texto in ('', None, '<html></html>', 'Qtde.: sem valores'):
            with self.assertRaises(ValueError):
                cupom.ler(texto)
