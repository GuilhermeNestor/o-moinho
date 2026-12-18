"""Testes de nfe (leitura do XML, sem banco)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.fiscal import nfe as leitor


class TestesNfe(Base):
    """nfe"""

    def test_xml_com_doctype_ou_entity_e_recusado(self):
        for xml in (b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>',
                    b'<!doctype a><a/>', b'<a><!ENTITY x "y"></a>', b'<!DocType a><a/>'):
            with self.assertRaises(ValueError):
                leitor.ler_xml(xml)

    def test_xml_malformado_ou_vazio_nao_passa(self):
        for xml in (b'', b'<a><b></a>', b'texto solto', b'<a>', b'\x00\x01\x02'):
            with self.assertRaises(Exception) as ctx:
                leitor.ler_xml(xml)
            self.assertIsInstance(ctx.exception, (ValueError, SyntaxError))   # ParseError é SyntaxError

    def test_xml_grande_demais_e_recusado(self):
        with self.assertRaises(ValueError):
            leitor.ler_xml(b'<a>' + b'x' * leitor.MAX_XML + b'</a>')

    def test_namespaces_sao_removidos_e_texto_e_aparado(self):
        raiz = leitor.ler_xml(b'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><a:b xmlns:a="urn:x"> 5 </a:b></nfeProc>')
        self.assertEqual(raiz.tag, 'nfeProc')
        self.assertEqual(leitor._t(raiz, 'b'), '5')
        self.assertEqual(leitor._t(None, 'b', 'padrao'), 'padrao')
        self.assertEqual(leitor._t(raiz, 'nao-existe'), '')

    def test_cfops_de_bonificacao_remessa_e_devolucao(self):
        def operacao(cfop, **kw):
            raiz = leitor.ler_xml(nfe(chave(40), [('ARROZ', 1, 10, '')], cfop=cfop, **kw))
            return leitor._avaliar_operacao(raiz.find('.//infNFe'))
        self.assertIsNone(operacao('5102'))
        self.assertIsNone(operacao('6102'))
        self.assertIsNone(operacao('5910'))                      # bonificação: entra com valor zero
        self.assertEqual(operacao('5920'), banco.SEM_COBRANCA)   # remessa de vasilhame
        self.assertEqual(operacao('5152'), banco.SEM_COBRANCA)   # transferência
        self.assertIn('CFOP 5949', operacao('5949'))
        self.assertIn('CFOP 6202', operacao('6202'))             # devolução
        self.assertIsNone(operacao('0000'))                      # CFOP desconhecido não quebra

    def test_nota_sem_itens_ou_modelo_errado(self):
        raiz = leitor.ler_xml(nfe(chave(41), [], vnf=0))
        self.assertIsNone(leitor._avaliar_operacao(raiz.find('.//infNFe')))
        sem_itens = leitor.ler_xml(nfe(chave(41), [('A', 1, 1, '')]).replace(b'<mod>55</mod>', b'<mod>65</mod>'))
        self.assertIn('modelo 55', leitor._avaliar_operacao(sem_itens.find('.//infNFe')))

    def test_ler_nota_resumo_e_evento(self):
        k = chave(42)
        d = leitor.ler_nota(nfe(k, [('ARROZ', 2, 5, '10063021')]))
        self.assertEqual((d['tipo'], d['chave'], d['itens'][0]['total'], d['totais']['nota']), ('nfe', k, 1000, 1000))
        r = leitor.ler_nota(f'<resNFe><chNFe>{k}</chNFe><vNF>10.00</vNF><cSitNFe>3</cSitNFe></resNFe>'.encode())
        self.assertEqual((r['tipo'], r['situacao'], r['valor']), ('resumo', 'Cancelada', 1000))
        e = leitor.ler_nota(f'<resEvento><chNFe>{k}</chNFe><tpEvento>110111</tpEvento></resEvento>'.encode())
        self.assertEqual((e['tipo'], e['evento']), ('evento', 'Cancelamento'))
        with self.assertRaises(ValueError):
            leitor.ler_nota(b'<!DOCTYPE a><a/>')
