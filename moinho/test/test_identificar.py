"""Caixa única de Lançar despesa: reconhecer nota, cupom e página, e prever o que passa do limite. Dados fictícios."""
# pylint: disable=missing-function-docstring,wildcard-import,unused-wildcard-import,protected-access
import json

from moinho.fiscal import fila
from moinho.fiscal.identificar import identificar, prever
from moinho.rotas import POST
from moinho.test.apoio import *  # noqa: F401,F403
from moinho.test.test_fila_sefaz import Sefaz, TestesFilaSefaz

CUPOM = '41261176430438011297650160001979921123456789'
LINK = f'http://www.fazenda.pr.gov.br/nfce/qrcode?p={CUPOM}|2|1|1|AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'


class TestesIdentificar(unittest.TestCase):
    """O que foi colado."""

    def test_tudo_misturado(self):
        a, b = chave(69001), chave(69002)
        bonita = ' '.join(a[i:i + 4] for i in range(0, 44, 4))
        r = identificar(f'{bonita}\n{LINK}\nNFe{b}\n{a}\n{LINK}\n')
        self.assertEqual(r, {'pagina': False, 'chaves': [a, b], 'cupons': [LINK], 'sem_link': [], 'invalidas': []})

    def test_leitor_de_codigo_de_barras_com_chaves_coladas(self):
        a, b = chave(69003), chave(69004)
        self.assertEqual(identificar(a + b)['chaves'], [a, b])

    def test_chave_de_cupom_sem_o_link(self):
        r = identificar(CUPOM)
        self.assertEqual((r['chaves'], r['cupons'], r['sem_link'], r['invalidas']), ([], [], [CUPOM], []))

    def test_link_do_cupom_estragado_pelo_leitor(self):
        codigo = LINK.split('p=')[1]
        for lido in (f'http?www.fazenda.pr.gov.brnfceqrcodep={codigo}', f'httpÇ;;www.fazenda.pr.gov.br;nfce;qrcode:p={codigo}',
                     codigo, f'http?www.fazenda.pr.gov.brnfceqrcodep={codigo.replace("|", "}")}'):
            r = identificar(f'{lido}\n{chave(69006)}')
            self.assertEqual((r['cupons'], r['chaves'], r['sem_link'], r['invalidas']), ([LINK], [chave(69006)], [], []), lido)
        ruim = codigo.replace(CUPOM, CUPOM[:43] + str((int(CUPOM[43]) + 1) % 10))
        self.assertEqual(identificar('http?www.fazenda.pr.gov.brnfceqrcodep=' + ruim)['cupons'], [])

    def test_pagina_do_cupom(self):
        for texto in (cupom_html(), cupom.texto_da_pagina(cupom_html())):
            r = identificar(texto)
            self.assertEqual((r['pagina'], r['chaves'], r['sem_link']), (True, [], []))

    def test_o_que_nao_serve(self):
        a = chave(69005)
        errada = a[:43] + str((int(a[43]) + 1) % 10)
        outro = f'https://nfce.exemplo.com/qrcode?p={CUPOM}|2|1'
        r = identificar(f'{errada}\n{outro}\nbom dia')
        self.assertEqual((r['chaves'], r['cupons'], r['sem_link'], sorted(r['invalidas'])), ([], [], [], sorted([errada, outro])))
        self.assertFalse(any(identificar('   ').values()))
        for ruim in (None, 5, 'x' * (cupom.LIMITE + 1)):
            with self.assertRaises(ValueError):
                identificar(ruim)


class TestesPrevisao(TestesFilaSefaz):
    """Quantas notas são consultadas agora e quantas ficam na fila."""

    def test_passou_de_dez_o_resto_espera_e_bate_com_a_fila(self):
        chaves = [chave(69100 + i) for i in range(13)]
        self.assertEqual(prever(self.c, chaves, self.relogio()), {'novas': 13, 'conhecidas': 0, 'agora': 10, 'depois': 3})
        self.adicionar(*chaves)
        self.assertEqual(len(self.rodar_tudo(Sefaz(self.relogio))), 10)      # a fila faz o que foi previsto
        outras = [chave(69200), chaves[0], chaves[12]]
        self.assertEqual(prever(self.c, outras, self.relogio()), {'novas': 1, 'conhecidas': 2, 'agora': 0, 'depois': 1})

    def test_desconta_quem_ja_esta_esperando(self):
        self.adicionar(*[chave(69300 + i) for i in range(8)])
        self.assertEqual(prever(self.c, [chave(69400 + i) for i in range(5)], self.relogio())['agora'], 2)

    def test_sem_combinado_ou_em_pausa_tudo_espera(self):
        banco.gravar_preferencia(self.c, 'sefaz_combinado_rms', '0')
        self.assertEqual(prever(self.c, [chave(69500)], self.relogio())['agora'], 0)
        banco.gravar_preferencia(self.c, 'sefaz_combinado_rms', '1')
        (config.DATA / fila.ARQ_CHAVES).write_text(json.dumps(
            {'attempts': [], 'blockUntil': '2026-12-01T13:00:00+00:00'}), encoding='utf-8')
        self.assertEqual(prever(self.c, [chave(69500)], self.relogio()), {'novas': 1, 'conhecidas': 0, 'agora': 0, 'depois': 1})

    def test_rota_nao_grava_nem_consulta(self):
        antes = self.c.total_changes
        r = POST['/api/identificar'](self.c, {'texto': f'{chave(69600)}\n{LINK}'})
        self.assertEqual((len(r['chaves']), len(r['cupons']), r['previsao']['agora'], self.c.total_changes), (1, 1, 1, antes))


del TestesFilaSefaz     # só a base interessa aqui: os testes dela já rodam no arquivo dela

if __name__ == '__main__':
    unittest.main()
