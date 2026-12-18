"""Testes das configurações (rotas /api/configuracoes e /api/configuracoes/salvar)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403

LER = app.GET['/api/configuracoes']
SALVAR = app.POST['/api/configuracoes/salvar']


class TestesConfiguracoes(Base):
    """configuracoes"""

    def test_padroes_e_formato(self):
        r = LER(self.c, {})
        for chave in ('empresa', 'cnpj_mascarado', 'uf_codigo', 'inicio_mes', 'media_meses', 'sefaz_combinado_rms',
                      'fila_resumo_tentativas', 'fila_resumo_intervalo_horas', 'sefaz_limite', 'backup', 'pastas',
                      'versao'):
            self.assertIn(chave, r)
        self.assertEqual((r['inicio_mes'], r['media_meses'], r['sefaz_combinado_rms'], r['fila_resumo_tentativas'],
                          r['fila_resumo_intervalo_horas']), (1, '3', False, 3, 24))
        self.assertEqual(r['sefaz_limite'], '10 consultas a cada 65 min')
        for chave in ('ultimo', 'pasta', 'pasta_extra', 'onedrive', 'retencao'):
            self.assertIn(chave, r['backup'])
        self.assertEqual(set(r['pastas']), {'notas', 'comprovantes', 'backups'})

    def test_cnpj_mascarado(self):
        r = LER(self.c, {})
        self.assertEqual(r['cnpj_mascarado'], '11.***.***/0001-81')   # CNPJ fictício dos testes: 11222333000181
        self.assertNotIn('222', r['cnpj_mascarado'])
        self.assertNotIn(CFG['cnpj'], str(r))
        self.assertEqual(self._mascara('59123456000110'), '59.***.***/0001-10')
        self.assertEqual(self._mascara(''), '')
        self.assertEqual(self._mascara('123'), '')

    @staticmethod
    def _mascara(cnpj):
        from moinho.telas import configuracoes
        return configuracoes._cnpj_mascarado(cnpj)  # pylint: disable=protected-access

    def test_salvar_um_subconjunto_e_ler_de_volta(self):
        r = SALVAR(self.c, {'media_meses': 'tudo', 'inicio_mes': 5})
        self.assertEqual((r['media_meses'], r['inicio_mes']), ('tudo', 5))
        self.assertEqual(r['fila_resumo_tentativas'], 3)   # o que não veio não muda
        r = SALVAR(self.c, {'sefaz_combinado_rms': True, 'fila_resumo_tentativas': '5',
                            'fila_resumo_intervalo_horas': 72, 'media_meses': 12})
        self.assertEqual((r['sefaz_combinado_rms'], r['fila_resumo_tentativas'], r['fila_resumo_intervalo_horas'],
                          r['media_meses']), (True, 5, 72, '12'))
        self.assertEqual(banco.ler_preferencia(self.c, 'media_meses'), '12')
        self.assertEqual(banco.inicio_mes(self.c), 5)
        self.assertEqual(LER(self.c, {}), r)
        self.assertFalse(SALVAR(self.c, {'sefaz_combinado_rms': 0})['sefaz_combinado_rms'])
        self.assertEqual(SALVAR(self.c, {}), LER(self.c, {}))

    def test_todas_as_opcoes_de_media(self):
        for valor in ('1', '2', '3', '4', '6', '12', 'tudo', 'tela', 4, ' TUDO '):
            self.assertEqual(SALVAR(self.c, {'media_meses': valor})['media_meses'], str(valor).strip().lower())

    def test_valores_invalidos_nao_gravam_nada(self):
        for o in ({'inicio_mes': 0}, {'inicio_mes': 29}, {'inicio_mes': -1}, {'inicio_mes': 'abc'}, {'inicio_mes': 1.5},
                  {'inicio_mes': True}, {'inicio_mes': None}, {'inicio_mes': 10 ** 30},
                  {'media_meses': 5}, {'media_meses': '0'}, {'media_meses': 'sempre'}, {'media_meses': None},
                  {'media_meses': True}, {'media_meses': ['3']},
                  {'sefaz_combinado_rms': 'talvez'}, {'sefaz_combinado_rms': 2}, {'sefaz_combinado_rms': None},
                  {'fila_resumo_tentativas': 0}, {'fila_resumo_tentativas': 6}, {'fila_resumo_tentativas': 'x'},
                  {'fila_resumo_intervalo_horas': 5}, {'fila_resumo_intervalo_horas': 73},
                  {'fila_resumo_intervalo_horas': '2,5'}, {'fila_resumo_intervalo_horas': -24},
                  {'backup_pasta_extra': 'pasta/relativa'}, {'backup_pasta_extra': 'C:\\' + 'a' * 400},
                  {'backup_pasta_extra': 'C:\\bac<kup'}, {'backup_pasta_extra': 'C:\\x\0y'},
                  {'sefaz_limite': '999 consultas'}, {'cnpj': '1'}, {'empresa': 'X'}):
            with self.assertRaises(ValueError, msg=str(o)):
                SALVAR(self.c, o)
        with self.assertRaises(ValueError):
            SALVAR(self.c, {'media_meses': '6', 'inicio_mes': 99})     # um valor ruim recusa o pedido todo
        self.assertEqual(banco.ler_preferencia(self.c, 'media_meses', 'nada'), 'nada')
        with self.assertRaises(ValueError):
            SALVAR(self.c, ['media_meses'])
        self.assertEqual(LER(self.c, {})['inicio_mes'], 1)

    def test_pasta_extra_de_backup(self):
        r = SALVAR(self.c, {'backup_pasta_extra': 'D:\\Backups\\Moinho'})
        self.assertEqual(r['backup']['pasta_extra'], 'D:\\Backups\\Moinho')
        self.assertEqual(SALVAR(self.c, {'backup_pasta_extra': ''})['backup']['pasta_extra'], '')
        self.assertEqual(SALVAR(self.c, {'backup_pasta_extra': None})['backup']['pasta_extra'], '')
        arquivo = config.DATA / 'config.json'
        with self.assertRaises(ValueError):
            SALVAR(self.c, {'backup_pasta_extra': str(arquivo)})   # é um arquivo, não uma pasta

    def test_backup_usa_situacao_do_nucleo_se_existir(self):
        with patch.object(backup, 'situacao', create=True,
                          return_value={'ultimo': '2026-12-01 10:00', 'onedrive': True, 'retencao': '30 cópias'}):
            b = LER(self.c, {})['backup']
        self.assertEqual((b['ultimo'], b['onedrive'], b['retencao']), ('2026-12-01 10:00', True, '30 cópias'))
        self.assertIn('pasta', b)

    def test_estado_estragado_no_banco_volta_ao_padrao(self):
        for chave in ('inicio_mes', 'media_meses', 'fila_resumo_tentativas', 'fila_resumo_intervalo_horas'):
            banco.gravar_preferencia(self.c, chave, 'lixo')
        r = LER(self.c, {})
        self.assertEqual((r['inicio_mes'], r['media_meses'], r['fila_resumo_tentativas']), (1, '3', 3))

    def test_rotas_antigas_continuam(self):
        self.assertEqual(app.POST['/api/inicio-mes'](self.c, {'dia': 7}), {'inicio_mes': 7})
        self.assertEqual(LER(self.c, {})['inicio_mes'], 7)
        with self.assertRaises(ValueError):
            app.POST['/api/inicio-mes'](self.c, {'dia': 40})
        self.assertIn('inicio_mes', app.GET['/api/config'](self.c, {}))
