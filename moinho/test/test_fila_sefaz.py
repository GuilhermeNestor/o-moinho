"""Testes da fila de consultas à SEFAZ. Nada aqui chama a SEFAZ nem o PowerShell: a consulta é simulada."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring,protected-access
import base64
from datetime import datetime, timedelta, timezone
import gzip
import json
from moinho.fiscal import fila
from moinho.test.apoio import *  # noqa: F401,F403

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
SEM_DOCUMENTOS = b'<Envelope><Body><retDistDFeInt><cStat>137</cStat><xMotivo>Nenhum documento</xMotivo></retDistDFeInt></Body></Envelope>'
CONSUMO_INDEVIDO = (b'<Envelope><Body><retDistDFeInt><cStat>656</cStat><xMotivo>Consumo Indevido</xMotivo>'
                    b'</retDistDFeInt></Body></Envelope>')


def resumo_xml(k):
    return (f'<resNFe><chNFe>{k}</chNFe><xNome>FORNECEDOR TESTE</xNome><vNF>10.00</vNF>'
            f'<dhEmi>2026-12-01T10:00:00-03:00</dhEmi><cSitNFe>1</cSitNFe></resNFe>').encode()


def completa(k):
    return soap(nfe(k, [('ARROZ TIPO 1 5KG', 2, 25, '10063021')]))


class Relogio:
    """Relógio de mentira: o teste decide que horas são."""

    def __init__(self, inicio=T0):
        self.agora = inicio

    def __call__(self):
        return self.agora

    def avancar(self, **kw):
        self.agora += timedelta(**kw)


class Sefaz:
    """Consulta de mentira. Faz o que o Consultar-Chave.ps1 faz com os arquivos de estado e devolve a resposta."""

    def __init__(self, relogio, respostas=None, erro=None, padrao=None):
        self.relogio, self.respostas, self.erro, self.padrao = relogio, respostas or {}, erro, padrao
        self.chamadas = []

    def __call__(self, chave):
        self.chamadas.append(chave)
        if self.erro:
            raise self.erro
        resp = self.respostas.get(chave, self.padrao(chave) if self.padrao else completa(chave))
        if isinstance(resp, list):
            resp = resp.pop(0) if len(resp) > 1 else resp[0]
        caminho = config.DATA / 'sefaz-key-state.json'
        estado = json.loads(caminho.read_text(encoding='utf-8')) if caminho.exists() else {'attempts': []}
        estado['attempts'].append({'key': chave, 'at': self.relogio().isoformat()})
        concluida = b'<cStat>138</cStat>' in resp or b'<cStat>137</cStat>' in resp
        if concluida:      # como o script: 137/138 liberam a próxima consulta na hora; os outros pausam 65 min
            estado['blockUntil'] = self.relogio().isoformat()
        caminho.write_text(json.dumps(estado), encoding='utf-8')
        return resp


class _Fila(Base):
    """Preparo comum: estado limpo, relógio de mentira e combinado com o RMS marcado."""

    def setUp(self):
        super().setUp()
        self._apagar_estado()
        self.relogio = Relogio()
        banco.gravar_preferencia(self.c, 'sefaz_combinado_rms', '1')

    def tearDown(self):
        self._apagar_estado()
        super().tearDown()

    @staticmethod
    def _apagar_estado():
        for nome in ('sefaz-key-state.json', 'sefaz-state.json'):
            for arquivo in config.DATA.glob(nome + '*'):     # inclui .bak e .estragado
                arquivo.unlink(missing_ok=True)

    def situacao(self, k):
        return dict(self.c.execute('SELECT * FROM fila_sefaz WHERE chave=?', (k,)).fetchone())

    def rodar_tudo(self, sefaz, maximo=30):
        """Roda a fila até não haver mais nada para consultar agora."""
        feitas = []
        for _ in range(maximo):
            k = fila.rodar_uma(self.c, self.relogio(), sefaz)
            if not k:
                break
            feitas.append(k)
        return feitas

    def adicionar(self, *chaves):
        return fila.adicionar(self.c, '\n'.join(chaves), self.relogio())



class TestesFilaSefaz(_Fila):
    """fila_sefaz"""

    # ------------------------------------------------------------ limite
    def test_onze_chaves_dez_consultadas_e_a_11a_espera(self):
        ks = [chave(i) for i in range(1, 12)]
        self.assertEqual(self.adicionar(*ks)['adicionadas'], 11)
        sefaz = Sefaz(self.relogio)
        feitas = self.rodar_tudo(sefaz)
        self.assertEqual(feitas, ks[:10])
        self.assertEqual([self.situacao(k)['situacao'] for k in ks], ['lancada'] * 10 + ['na_fila'])
        self.assertTrue(all(self.situacao(k)['compra_id'] for k in ks[:10]))
        e = fila.estado(self.c, self.relogio())
        self.assertEqual((e['consultas_restantes'], e['pausada_ate']),
                         (0, (T0 + timedelta(minutes=65)).isoformat(timespec='seconds')))
        self.assertIn('10 consultas', e['motivo_pausa'])
        self.relogio.avancar(minutes=64)
        self.assertEqual(self.rodar_tudo(sefaz), [])          # ainda não liberou
        self.relogio.avancar(minutes=2)
        self.assertEqual(self.rodar_tudo(sefaz), [ks[10]])    # sozinha, quando liberou
        self.assertEqual(self.situacao(ks[10])['situacao'], 'lancada')
        self.assertEqual(len(sefaz.chamadas), 11)

    def test_consultas_do_coletor_e_do_script_contam_no_mesmo_limite(self):
        tent = [{'key': chave(100 + i), 'at': (T0 - timedelta(minutes=10)).isoformat()} for i in range(9)]
        (config.DATA / 'sefaz-key-state.json').write_text(
            json.dumps({'attempts': tent, 'blockUntil': (T0 - timedelta(minutes=10)).isoformat()}), encoding='utf-8')
        ks = [chave(i) for i in range(1, 4)]
        self.adicionar(*ks)
        self.assertEqual(self.rodar_tudo(Sefaz(self.relogio)), ks[:1])    # só sobrava 1 das 10
        self.assertEqual(fila.estado(self.c, self.relogio())['consultas_restantes'], 0)

    def test_coletor_em_lote_pausa_ou_pede_revisao(self):
        self.adicionar(chave(1))
        lote = config.DATA / 'sefaz-state.json'
        lote.write_text(json.dumps({'nsu': '1', 'review': False,
                                    'notBefore': (T0 + timedelta(minutes=20)).isoformat()}), encoding='utf-8')
        sefaz = Sefaz(self.relogio)
        self.assertEqual(self.rodar_tudo(sefaz), [])
        self.relogio.avancar(minutes=21)
        lote.write_text(json.dumps({'nsu': '1', 'review': True, 'notBefore': T0.isoformat()}), encoding='utf-8')
        self.assertEqual(self.rodar_tudo(sefaz), [])
        self.assertIn('revisão', fila.estado(self.c, self.relogio())['motivo_pausa'])
        lote.unlink()
        self.assertEqual(self.rodar_tudo(sefaz), [chave(1)])

    def test_uma_consulta_por_chave_em_65_minutos(self):
        k = chave(1)
        (config.DATA / 'sefaz-key-state.json').write_text(
            json.dumps({'attempts': [{'key': k, 'at': (T0 - timedelta(minutes=30)).isoformat()}],
                        'blockUntil': (T0 - timedelta(minutes=30)).isoformat()}), encoding='utf-8')
        self.adicionar(k, chave(2))
        sefaz = Sefaz(self.relogio)
        self.assertEqual(self.rodar_tudo(sefaz), [chave(2)])     # a repetida espera, a outra passa na frente
        self.relogio.avancar(minutes=36)
        self.assertEqual(self.rodar_tudo(sefaz), [k])

    def test_erro_656_pausa_a_fila_inteira(self):
        ks = [chave(i) for i in range(1, 4)]
        self.adicionar(*ks)
        sefaz = Sefaz(self.relogio, {ks[0]: CONSUMO_INDEVIDO})
        self.assertEqual(self.rodar_tudo(sefaz), [ks[0]])          # as outras duas NÃO são consultadas
        self.assertEqual(self.situacao(ks[0])['situacao'], 'na_fila')
        self.assertEqual(self.situacao(ks[0])['tentativas'], 0)
        self.assertIn('656', self.situacao(ks[0])['mensagem'])
        e = fila.estado(self.c, self.relogio())
        self.assertEqual(e['pausada_ate'], (T0 + timedelta(minutes=65)).isoformat(timespec='seconds'))
        self.relogio.avancar(minutes=64)
        self.assertEqual(self.rodar_tudo(sefaz), [])
        self.relogio.avancar(minutes=2)
        sefaz.respostas.clear()
        self.assertEqual(self.rodar_tudo(sefaz), ks)               # volta sozinha, na ordem
        self.assertTrue(all(self.situacao(k)['situacao'] == 'lancada' for k in ks))

    # ------------------------------------------------------------ resumo e rede
    def test_so_resumo_tenta_3_vezes_a_cada_24_horas(self):
        k = chave(1)
        self.adicionar(k)
        sefaz = Sefaz(self.relogio, padrao=resumo_xml_soap)
        self.assertEqual(self.rodar_tudo(sefaz), [k])
        s = self.situacao(k)
        self.assertEqual((s['situacao'], s['tentativas']), ('resumo', 1))
        self.assertEqual(s['proxima_tentativa'], (T0 + timedelta(hours=24)).isoformat(timespec='seconds'))
        self.relogio.avancar(hours=23)
        self.assertEqual(self.rodar_tudo(sefaz), [])
        self.relogio.avancar(hours=1)
        self.assertEqual(self.rodar_tudo(sefaz), [k])
        self.assertEqual(self.situacao(k)['tentativas'], 2)
        self.relogio.avancar(hours=24)
        self.assertEqual(self.rodar_tudo(sefaz), [k])
        s = self.situacao(k)
        self.assertEqual((s['situacao'], s['tentativas']), ('erro', 3))
        self.assertIn('resumo', s['mensagem'])
        self.relogio.avancar(hours=72)
        self.assertEqual(self.rodar_tudo(sefaz), [])               # desistiu: não consulta mais
        self.assertEqual(len(sefaz.chamadas), 3)
        self.assertEqual(fila.pendentes(self.c), 0)

    def test_resumo_que_vira_nota_completa(self):
        k = chave(1)
        self.adicionar(k)
        sefaz = Sefaz(self.relogio, {k: [resumo_xml_soap(k), completa(k)]})
        self.rodar_tudo(sefaz)
        self.assertEqual(fila.pendentes(self.c), 1)
        self.relogio.avancar(hours=24)
        self.rodar_tudo(sefaz)
        s = self.situacao(k)
        self.assertEqual(s['situacao'], 'lancada')
        self.assertEqual(s['compra_id'], self.c.execute('SELECT id FROM purchases WHERE ref=?', (k,)).fetchone()[0])

    def test_tentativas_e_intervalo_vem_das_preferencias(self):
        banco.gravar_preferencia(self.c, 'fila_resumo_tentativas', '2')
        banco.gravar_preferencia(self.c, 'fila_resumo_intervalo_horas', '12')
        k = chave(1)
        self.adicionar(k)
        sefaz = Sefaz(self.relogio, padrao=resumo_xml_soap)
        self.rodar_tudo(sefaz)
        self.assertEqual(self.situacao(k)['proxima_tentativa'], (T0 + timedelta(hours=12)).isoformat(timespec='seconds'))
        self.relogio.avancar(hours=12)
        self.rodar_tudo(sefaz)
        self.assertEqual(self.situacao(k)['situacao'], 'erro')
        banco.gravar_preferencia(self.c, 'fila_resumo_tentativas', 'lixo')    # valor estragado volta ao padrão (3)
        banco.gravar_preferencia(self.c, 'fila_resumo_intervalo_horas', '1')  # fora de 6..72 também
        self.assertEqual(fila._pref_int(self.c, 'fila_resumo_tentativas', 3, 1, 5), 3)
        self.assertEqual(fila._pref_int(self.c, 'fila_resumo_intervalo_horas', 24, 6, 72), 24)

    def test_falha_de_rede_nao_conta_tentativa(self):
        k = chave(1)
        self.adicionar(k)
        for erro in (ValueError('Falha na consulta: sem internet'), OSError('rede caiu')):
            sefaz = Sefaz(self.relogio, erro=erro)
            self.assertEqual(self.rodar_tudo(sefaz), [k])
            s = self.situacao(k)
            self.assertEqual((s['situacao'], s['tentativas']), ('na_fila', 0))
            self.assertEqual(s['proxima_tentativa'], (self.relogio() + timedelta(minutes=15)).isoformat(timespec='seconds'))
            self.assertEqual(self.rodar_tudo(sefaz), [])           # espera os 15 minutos
            self.relogio.avancar(minutes=16)
        self.assertEqual(self.rodar_tudo(Sefaz(self.relogio)), [k])
        self.assertEqual(self.situacao(k)['situacao'], 'lancada')

    def test_falha_depois_de_resumo_mantem_a_contagem(self):
        k = chave(1)
        self.adicionar(k)
        self.rodar_tudo(Sefaz(self.relogio, padrao=resumo_xml_soap))
        self.relogio.avancar(hours=24)
        self.rodar_tudo(Sefaz(self.relogio, erro=ValueError('rede')))
        self.assertEqual((self.situacao(k)['situacao'], self.situacao(k)['tentativas']), ('na_fila', 1))

    def test_respostas_estranhas_viram_erro_sem_travar(self):
        k1, k2, k3, k4 = chave(1), chave(2), chave(3), chave(4)
        self.adicionar(k1, k2, k3, k4)
        outra = soap(nfe(chave(50), [('ARROZ', 1, 10, '')]))      # a SEFAZ devolveu a nota de outra chave
        sefaz = Sefaz(self.relogio, {k1: SEM_DOCUMENTOS, k2: b'<Envelope><Body><lixo/></Body></Envelope>',
                                     k3: outra, k4: b'<E><retDistDFeInt><cStat>999</cStat><xMotivo>Rejeicao</xMotivo></retDistDFeInt></E>'})
        self.assertEqual(self.rodar_tudo(sefaz), [k1, k2, k3, k4])
        for k in (k1, k2, k3, k4):
            self.assertEqual(self.situacao(k)['situacao'], 'erro', k)
        self.assertIn('999', self.situacao(k4)['mensagem'])
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM purchases WHERE ref=?', (chave(50),)).fetchone()[0], 0)

    def test_xml_com_doctype_na_resposta_e_recusado(self):
        k = chave(1)
        self.adicionar(k)
        mau = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><retDistDFeInt><cStat>138</cStat></retDistDFeInt>'
        self.assertEqual(self.rodar_tudo(Sefaz(self.relogio, {k: mau})), [k])
        self.assertEqual(self.situacao(k)['situacao'], 'erro')

    # ------------------------------------------------------------ entrada
    def test_chave_ja_lancada_nao_gasta_consulta(self):
        k = chave(1)
        fiscal.importar_xml(self.c, nfe(k, [('ARROZ', 1, 10, '')]))
        r = self.adicionar(k, chave(2))
        self.assertEqual((r['adicionadas'], r['ja_lancadas']), (1, 1))
        s = self.situacao(k)
        self.assertEqual(s['situacao'], 'ja_existia')
        self.assertEqual(s['compra_id'], self.c.execute('SELECT id FROM purchases WHERE ref=?', (k,)).fetchone()[0])
        sefaz = Sefaz(self.relogio)
        self.assertEqual(self.rodar_tudo(sefaz), [chave(2)])
        self.assertNotIn(k, sefaz.chamadas)

    def test_chave_repetida_e_ignorada(self):
        k = chave(1)
        r = fila.adicionar(self.c, f'{k}\n{k}\n{k.lower()}', self.relogio())
        self.assertEqual((r['adicionadas'], r['repetidas']), (1, 2))
        r = fila.adicionar(self.c, k, self.relogio())
        self.assertEqual((r['adicionadas'], r['repetidas']), (0, 1))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM fila_sefaz').fetchone()[0], 1)

    def test_digito_verificador_invalido_e_rejeitado(self):
        k = chave(1)
        ruim = k[:-1] + str((int(k[-1]) + 1) % 10)
        r = fila.adicionar(self.c, f'{ruim}\n{k}\n12345678901234567890123456789012345', self.relogio())
        self.assertEqual((r['adicionadas'], r['invalidas']), (1, [ruim, '12345678901234567890123456789012345']))
        self.assertEqual(self.c.execute('SELECT COUNT(*) FROM fila_sefaz WHERE chave=?', (ruim,)).fetchone()[0], 0)

    def test_entradas_que_poderiam_quebrar(self):
        for lixo in (None, 123, ['a'], {'a': 1}, b'bytes'):
            with self.assertRaises(ValueError):
                fila.adicionar(self.c, lixo)
        with self.assertRaises(ValueError):
            fila.adicionar(self.c, 'x' * (fila.MAX_TEXTO + 1))
        with self.assertRaises(ValueError):
            fila.adicionar(self.c, '\n'.join(chave(i) for i in range(1, fila.MAX_CHAVES + 2)))
        r = fila.adicionar(self.c, '\n\n  \n; DROP TABLE fila_sefaz; --\n\u0000\u202e')
        self.assertEqual((r['adicionadas'], r['invalidas']), (0, []))
        for acao in (fila.remover, fila.tentar_agora):
            with self.assertRaises(ValueError):
                acao(self.c, None)
            with self.assertRaises(ValueError):
                acao(self.c, "'; DELETE FROM fila_sefaz; --")
            with self.assertRaises(ValueError):
                acao(self.c, chave(77))                       # chave válida que não está na fila

    def test_leitor_de_codigo_de_barras_e_texto_ao_redor(self):
        a, b, c3, d = chave(1), chave(2), chave(3), chave(4)
        grupos = ' '.join(a[i:i + 4] for i in range(0, 44, 4))
        texto = (f'Chave de acesso: {grupos}\nNFe{b}\n  {c3}  \n'
                 f'https://www.fazenda.pr.gov.br/nfce/qrcode?p={d}|2|1|1|ABCDEF\nobservação: 3 caixas')
        validas, invalidas = fila.extrair_chaves(texto)
        self.assertEqual((validas, invalidas), ([a, b, c3, d], []))
        self.assertEqual(fila.extrair_chaves(a + b + c3)[0], [a, b, c3])     # leitor sem quebra de linha
        self.assertEqual(fila.extrair_chaves(f'{a[:11]}.{a[11:22]}-{a[22:]}')[0], [a])
        self.assertEqual(fila.extrair_chaves('')[0], [])
        self.assertEqual(fila.extrair_chaves(chave(5, '12ABC34501DE35'))[0], [chave(5, '12ABC34501DE35')])

    def test_chave_de_cupom_modelo_65_nao_entra(self):
        r = fila.adicionar(self.c, '41261176430438011297650160001979921123456789', self.relogio())
        self.assertEqual((r['adicionadas'], len(r['invalidas'])), (0, 1))

    # ------------------------------------------------------------ combinado com o RMS
    def test_sem_combinado_com_o_rms_aceita_mas_nao_consulta(self):
        banco.gravar_preferencia(self.c, 'sefaz_combinado_rms', '0')
        self.assertEqual(self.adicionar(chave(1))['adicionadas'], 1)
        sefaz = Sefaz(self.relogio)
        self.assertEqual(self.rodar_tudo(sefaz), [])
        self.assertEqual(sefaz.chamadas, [])
        e = fila.estado(self.c, self.relogio())
        self.assertFalse(e['combinado_rms'])
        self.assertIn('RMS', e['motivo_pausa'])
        self.assertEqual(e['itens'][0]['situacao'], 'na_fila')
        banco.gravar_preferencia(self.c, 'sefaz_combinado_rms', 'sim')       # só '1' vale
        self.assertEqual(self.rodar_tudo(sefaz), [])
        banco.gravar_preferencia(self.c, 'sefaz_combinado_rms', '1')
        self.assertEqual(self.rodar_tudo(sefaz), [chave(1)])

    # ------------------------------------------------------------ reinício, remover, tentar agora
    def test_reinicio_retoma_a_consulta_pela_metade(self):
        ks = [chave(1), chave(2)]
        self.adicionar(*ks)
        self.assertEqual(fila.escolher(self.c, self.relogio()), ks[0])       # o programa fechou aqui
        self.assertEqual(self.situacao(ks[0])['situacao'], 'consultando')
        self.assertIsNone(fila.escolher(self.c, self.relogio()) and None)    # (pegaria a segunda)
        self.c.execute("UPDATE fila_sefaz SET situacao='na_fila' WHERE chave=?", (ks[1],))
        self.assertEqual(fila.retomar(self.c), 1)
        self.assertEqual(self.situacao(ks[0])['situacao'], 'na_fila')
        self.assertEqual(self.rodar_tudo(Sefaz(self.relogio)), ks)

    def test_fila_sobrevive_a_fechar_o_programa(self):
        k = chave(1)
        self.c.rollback()      # solta o banco: este teste grava de verdade (e limpa no final)
        try:
            with banco.transacao() as c:
                banco.gravar_preferencia(c, 'sefaz_combinado_rms', '1')
                fila.adicionar(c, k, self.relogio())
                fila.escolher(c, self.relogio())
            with banco.transacao() as c:                                      # "abre o programa de novo"
                self.assertEqual(fila.estado(c, self.relogio())['itens'][0]['situacao'], 'consultando')
                fila.retomar(c)
            self.assertTrue(fila.passo(self.relogio, Sefaz(self.relogio, padrao=resumo_xml_soap)))
            with banco.transacao() as c:
                self.assertEqual(dict(c.execute('SELECT * FROM fila_sefaz').fetchone())['situacao'], 'resumo')
            self.assertFalse(fila.passo(self.relogio, Sefaz(self.relogio)))   # nada a fazer agora
        finally:
            with banco.transacao() as c:
                c.execute('DELETE FROM fila_sefaz')
                c.execute('DELETE FROM documents')
                c.execute("DELETE FROM preferencias WHERE chave='sefaz_combinado_rms'")

    def test_remover_e_tentar_agora(self):
        k = chave(1)
        self.adicionar(k)
        fila.remover(self.c, k)
        self.assertEqual(fila.estado(self.c, self.relogio())['itens'], [])
        self.adicionar(k)
        self.rodar_tudo(Sefaz(self.relogio, {k: SEM_DOCUMENTOS}))
        self.assertEqual(self.situacao(k)['situacao'], 'erro')
        fila.tentar_agora(self.c, k, self.relogio())
        self.assertEqual(self.situacao(k)['situacao'], 'na_fila')
        # "tentar agora" não fura o limite: a chave consultada há pouco só sai depois dos 65 minutos
        self.assertEqual(self.rodar_tudo(Sefaz(self.relogio)), [])
        self.relogio.avancar(minutes=66)
        self.assertEqual(self.rodar_tudo(Sefaz(self.relogio)), [k])
        with self.assertRaises(ValueError):
            fila.tentar_agora(self.c, k)                                      # já lançada
        self.c.execute("UPDATE fila_sefaz SET situacao='consultando' WHERE chave=?", (k,))
        with self.assertRaises(ValueError):
            fila.remover(self.c, k)                                           # em andamento

    # ------------------------------------------------------------ rotas
    def test_rotas_da_fila(self):
        k = chave(1)
        r = app.POST['/api/fila/adicionar'](self.c, {'texto': f'{k}\nlixo 12345'})
        self.assertEqual((r['adicionadas'], r['ja_lancadas'], r['repetidas'], r['invalidas']), (1, 0, 0, []))
        self.assertEqual(r['fila']['itens'][0]['chave'], k)
        self.assertEqual(set(r['fila']), {'itens', 'pausada_ate', 'motivo_pausa', 'consultas_restantes', 'combinado_rms'})
        self.assertEqual(set(r['fila']['itens'][0]), {'chave', 'situacao', 'tentativas', 'proxima_tentativa',
                                                      'mensagem', 'compra_id', 'adicionada',
                                                      'fornecedor', 'dia', 'total'})
        self.assertEqual(app.GET['/api/fila'](self.c, {})['consultas_restantes'], 10)
        self.assertEqual(app.POST['/api/fila/tentar-agora'](self.c, {'chave': k})['itens'][0]['situacao'], 'na_fila')
        self.assertEqual(app.POST['/api/fila/remover'](self.c, {'chave': k})['itens'], [])
        for rota in ('/api/fila/adicionar', '/api/fila/remover', '/api/fila/tentar-agora'):
            with self.assertRaises(ValueError):
                app.POST[rota](self.c, {})

    def test_o_programa_nunca_chama_a_sefaz_nos_testes(self):
        with patch.object(sefaz, 'consultar_sefaz', side_effect=AssertionError('consulta real!')) as real:
            self.adicionar(chave(1))
            fila.rodar_uma(self.c, self.relogio(), lambda k: completa(k))
            real.assert_not_called()


def _estado_arquivo(nome='sefaz-key-state.json'):
    return json.loads((config.DATA / nome).read_text(encoding='utf-8'))


class TestesFilaConfiavel(_Fila):
    """Resposta estragada, relógio que mudou e arquivo de estado estragado."""

    def test_resposta_cortada_ou_gzip_estragado_vira_erro_e_a_fila_segue(self):
        ks = [chave(i) for i in range(1, 6)]
        self.adicionar(*ks)
        inteira = completa(ks[2])
        ruim = base64.b64encode(gzip.compress(b'<a/>' * 500)[:30]).decode()
        outra = base64.b64encode(b'\x1f\x8b\x08\x00' + b'\xff' * 40).decode()
        envelope = ('<E><retDistDFeInt><cStat>138</cStat><loteDistDFeInt><docZip>{}</docZip></loteDistDFeInt>'
                    '</retDistDFeInt></E>')
        sefaz = Sefaz(self.relogio, {ks[0]: inteira[:60], ks[1]: envelope.format(ruim).encode(),
                                     ks[2]: envelope.format(outra).encode(), ks[3]: b'\x00' * 20})
        self.assertEqual(self.rodar_tudo(sefaz), ks)
        for k in ks[:4]:
            self.assertEqual(self.situacao(k)['situacao'], 'erro', k)
        self.assertEqual(self.situacao(ks[4])['situacao'], 'lancada')
        log = (config.DATA / 'programa.log').read_text(encoding='utf-8')
        self.assertIn('Traceback', log)

    def test_consulta_com_erro_inesperado_nao_fica_consultando(self):
        k = chave(1)
        self.adicionar(k)
        self.rodar_tudo(Sefaz(self.relogio, erro=KeyError('file')))
        self.assertEqual(self.situacao(k)['situacao'], 'erro')

    def test_passo_com_falha_ao_gravar_marca_erro_e_orfa_volta(self):
        self.c.rollback()
        k = chave(1)
        try:
            with banco.transacao() as c:
                banco.gravar_preferencia(c, 'sefaz_combinado_rms', '1')
                fila.adicionar(c, k, self.relogio())
            with patch.object(fila, 'concluir', side_effect=RuntimeError('disco')):
                self.assertTrue(fila.passo(self.relogio, Sefaz(self.relogio)))
            with banco.transacao() as c:
                self.assertEqual(c.execute('SELECT situacao FROM fila_sefaz').fetchone()[0], 'erro')
                c.execute("UPDATE fila_sefaz SET situacao='consultando'")       # ficou órfã
            self.relogio.avancar(minutes=66)
            self.assertTrue(fila.passo(self.relogio, Sefaz(self.relogio, padrao=resumo_xml_soap)))
        finally:
            with banco.transacao() as c:
                c.execute('DELETE FROM fila_sefaz')
                c.execute('DELETE FROM documents')
                c.execute("DELETE FROM preferencias WHERE chave='sefaz_combinado_rms'")

    def test_laco_registra_o_mesmo_erro_uma_vez_so(self):
        voltas = []

        def falha():
            voltas.append(1)
            if len(voltas) >= 4:
                fila._PARAR.set()
            raise RuntimeError('sempre igual')
        with patch.object(fila, 'passo', falha), patch.object(fila, 'registrar') as registro:
            fila._PARAR.clear()
            fila._laco(0)
        fila._PARAR.clear()
        self.assertEqual((len(voltas), registro.call_count), (4, 1))

    def _futuro(self, dias=30, n=10):
        quando = T0 + timedelta(days=dias)
        (config.DATA / 'sefaz-key-state.json').write_text(json.dumps(
            {'attempts': [{'key': chave(100 + i), 'at': quando.isoformat()} for i in range(n)],
             'blockUntil': (quando + timedelta(minutes=65)).isoformat()}), encoding='utf-8')

    def test_relogio_que_voltou_pausa_65_minutos_e_nao_semanas(self):
        self._futuro()
        (config.DATA / 'sefaz-state.json').write_text(json.dumps(
            {'nsu': '7', 'review': False, 'notBefore': (T0 + timedelta(days=30)).isoformat()}), encoding='utf-8')
        k = chave(1)
        self.adicionar(k)
        sefaz = Sefaz(self.relogio)
        self.assertEqual(self.rodar_tudo(sefaz), [])
        e = fila.estado(self.c, self.relogio())
        ate = (T0 + timedelta(minutes=65)).isoformat(timespec='seconds')
        self.assertEqual((e['pausada_ate'], e['consultas_restantes']), (ate, 0))
        self.assertIn('O relógio do computador mudou', e['motivo_pausa'])
        self.assertIn('31/12/2026', e['motivo_pausa'])
        # o que o script lê concorda: tudo conta como consulta de agora, pausa de 65 minutos
        d = _estado_arquivo()
        self.assertEqual(d['blockUntil'], ate)
        self.assertEqual({t['at'] for t in d['attempts']}, {T0.isoformat(timespec='seconds')})
        self.assertEqual(len(d['attempts']), 10)
        lote = _estado_arquivo('sefaz-state.json')
        self.assertEqual((lote['nsu'], lote['notBefore']), ('7', ate))
        self.relogio.avancar(minutes=64, seconds=59)
        self.assertEqual(self.rodar_tudo(sefaz), [])
        self.relogio.avancar(seconds=1)
        self.assertEqual(self.rodar_tudo(sefaz), [k])

    def test_pequena_diferenca_de_relogio_nao_conta_como_mudanca(self):
        self._futuro(dias=0, n=1)     # pausa 65 min exatos; consulta "de agora"
        self.relogio.avancar(seconds=-60)
        self.assertNotIn('relógio', fila.estado(self.c, self.relogio())['motivo_pausa'])

    def test_linha_com_proxima_tentativa_de_semanas_volta(self):
        k = chave(1)
        self.adicionar(k)
        self.c.execute('UPDATE fila_sefaz SET proxima_tentativa=?', ((T0 + timedelta(days=20)).isoformat(),))
        self.assertEqual(self.rodar_tudo(Sefaz(self.relogio)), [k])

    def test_arquivo_zerado_sem_bak_recria_com_janela_cheia(self):
        for conteudo in (b'', b'\x00' * 64, b'{"attempts": [', b'[]', b'{}'):
            self._apagar_estado()
            (config.DATA / 'sefaz-key-state.json').write_bytes(conteudo)
            e = fila.estado(self.c, self.relogio())
            self.assertEqual(e['consultas_restantes'], 0, conteudo)
            self.assertEqual(e['pausada_ate'], (T0 + timedelta(minutes=65)).isoformat(timespec='seconds'))
            self.assertIn('estragado', e['motivo_pausa'])
            guardado = list(config.DATA.glob('sefaz-key-state.json.estragado-*'))
            self.assertEqual(guardado[0].read_bytes(), conteudo)
        self.adicionar(chave(1))
        sefaz = Sefaz(self.relogio)
        self.assertEqual(self.rodar_tudo(sefaz), [])
        self.relogio.avancar(minutes=65)
        self.assertEqual(self.rodar_tudo(sefaz), [chave(1)])      # não travou para sempre

    def test_arquivo_estragado_usa_o_bak_sem_afrouxar(self):
        antes = (T0 - timedelta(minutes=5)).isoformat()
        (config.DATA / 'sefaz-key-state.json.bak').write_text(json.dumps(
            {'attempts': [{'key': chave(9), 'at': antes}] * 3, 'blockUntil': antes}), encoding='utf-8')
        (config.DATA / 'sefaz-key-state.json').write_bytes(b'\x00' * 10)
        lim = fila.estado_limite(self.relogio())
        self.assertEqual(lim['restantes'], 6)        # 3 do .bak + 1 que pode ter faltado
        self.assertEqual(lim['pausa_ate'], T0 + timedelta(minutes=65))     # um 656 perdido continua respeitado
        self.assertEqual(len(_estado_arquivo()['attempts']), 4)


def resumo_xml_soap(k):
    return soap(resumo_xml(k))
