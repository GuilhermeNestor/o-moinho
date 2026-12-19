"""Testes de sefaz (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403
from datetime import datetime, timedelta, timezone
import json
from moinho.fiscal import fila


class TestesSefaz(Base):
    """sefaz"""

    def test_scripts_so_pesquisam(self):
        textos = [(config.SCRIPTS / f).read_text(encoding='utf-8') for f in ('Coletar-SEFAZ.ps1', 'Consultar-Chave.ps1')]
        proibidos = re.compile(r'NFeAutorizacao|NFeRetAutorizacao|RecepcaoEvento|nfeRecepcao|NFeInutilizacao|'
                               r'envEvento|enviNFe|inutNFe|210210|210200|210220|210240|110111', re.I)
        for t in textos:
            self.assertIsNone(proibidos.search(t), 'script não pode emitir, cancelar ou manifestar')
            urls = set(re.findall(r'https://[^\s\'"]+', t))
            self.assertEqual(urls, {'https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx'})
        for f in [config.ROOT / 'app.py', *(config.ROOT / 'moinho').rglob('*.py')]:
            if 'test' not in f.parts:
                self.assertNotIn('NFeAutorizacao', f.read_text(encoding='utf-8'))


class TestesLimiteSefaz(Base):
    """Limite local lido dos arquivos de estado (os mesmos dos scripts)."""

    def setUp(self):
        super().setUp()
        self._apagar()

    def tearDown(self):
        self._apagar()
        super().tearDown()

    @staticmethod
    def _apagar():
        for nome in ('sefaz-key-state.json', 'sefaz-state.json'):
            (config.DATA / nome).unlink(missing_ok=True)

    @staticmethod
    def _gravar(nome, dados):
        (config.DATA / nome).write_text(json.dumps(dados), encoding='utf-8')

    def test_sem_arquivos_tem_10_consultas(self):
        agora = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        lim = fila.estado_limite(agora)
        self.assertEqual((lim['restantes'], lim['pausa_ate'], lim['bloqueada']), (10, None, False))

    def test_limite_de_10_em_65_minutos(self):
        agora = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        tent = [{'key': chave(i), 'at': (agora - timedelta(minutes=60 - i)).isoformat()} for i in range(10)]
        self._gravar('sefaz-key-state.json', {'attempts': tent, 'blockUntil': (agora - timedelta(minutes=1)).isoformat()})
        lim = fila.estado_limite(agora)
        self.assertEqual(lim['restantes'], 0)
        self.assertEqual(lim['pausa_ate'], agora - timedelta(minutes=60) + timedelta(minutes=65))   # a mais antiga sai primeiro
        self.assertEqual(fila.estado_limite(agora + timedelta(minutes=5))['restantes'], 1)    # passou a primeira
        self.assertTrue(fila.limite_esgotado(agora))
        self.assertFalse(fila.limite_esgotado(agora + timedelta(minutes=5)))

    def test_formato_do_powershell_e_item_unico(self):
        agora = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        ps = (agora - timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M:%S.1234567+00:00')
        self._gravar('sefaz-key-state.json', {'attempts': {'key': chave(1), 'at': ps}, 'blockUntil': ps})
        self.assertEqual(fila.estado_limite(agora)['restantes'], 9)

    def test_pausa_do_erro_656_e_do_coletor_em_lote(self):
        agora = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        self._gravar('sefaz-key-state.json', {'attempts': [], 'blockUntil': (agora + timedelta(minutes=30)).isoformat()})
        self.assertEqual(fila.estado_limite(agora)['pausa_ate'], agora + timedelta(minutes=30))
        self._gravar('sefaz-state.json', {'nsu': '1', 'notBefore': (agora + timedelta(minutes=50)).isoformat(), 'review': False})
        self.assertEqual(fila.estado_limite(agora)['pausa_ate'], agora + timedelta(minutes=50))   # vale a mais longa
        self._gravar('sefaz-state.json', {'nsu': '1', 'notBefore': agora.isoformat(), 'review': True})
        self.assertTrue(fila.estado_limite(agora)['bloqueada'])

    def test_arquivo_estragado_pausa_em_vez_de_consultar(self):
        agora = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        for lixo in ('{ não é json', '[1, 2]', '"texto"'):
            (config.DATA / 'sefaz-key-state.json').write_text(lixo, encoding='utf-8')
            lim = fila.estado_limite(agora)
            self.assertEqual(lim['restantes'], 0)
            self.assertIsNotNone(lim['pausa_ate'])
        self._gravar('sefaz-key-state.json', {'attempts': [{'key': 'x', 'at': 'ontem'}, 7, None], 'blockUntil': 'amanhã'})
        self.assertEqual(fila.estado_limite(agora)['restantes'], 10)   # lixo dentro do JSON é ignorado

    def test_limites_do_programa_nao_foram_afrouxados(self):
        self.assertEqual((fila.LIMITE_CONSULTAS, fila.JANELA_MINUTOS), (10, 65))
        for f in ('Consultar-Chave.ps1', 'Coletar-SEFAZ.ps1'):
            texto = (config.SCRIPTS / f).read_text(encoding='utf-8')
            self.assertIn('AddMinutes(65)', texto)
        self.assertIn('-ge 10', (config.SCRIPTS / 'Consultar-Chave.ps1').read_text(encoding='utf-8'))

    def test_trava_impede_duas_consultas_ao_mesmo_tempo(self):
        falso_os = MagicMock(name='os')
        falso_os.name, falso_os.environ = 'nt', {}
        with patch.object(sefaz, 'os', falso_os), patch.object(sefaz.subprocess, 'run') as rodar:
            sefaz._TRAVA_SEFAZ.acquire()
            try:
                with self.assertRaises(ValueError):
                    sefaz.consultar_sefaz(chave(1))
            finally:
                sefaz._TRAVA_SEFAZ.release()
            rodar.assert_not_called()

    def test_falha_do_script_vira_erro_claro_e_solta_a_trava(self):
        falso_os = MagicMock(name='os')
        falso_os.name, falso_os.environ = 'nt', {}
        saida = MagicMock(returncode=1, stdout=b'', stderr=b'Limite preventivo local de 10 consultas')
        with patch.object(sefaz, 'os', falso_os), patch.object(sefaz, 'desbloquear'), \
                patch.object(sefaz.subprocess, 'run', return_value=saida):
            with self.assertRaises(ValueError) as e:
                sefaz.consultar_sefaz(chave(1))
            self.assertIn('Limite preventivo', str(e.exception))
        self.assertTrue(sefaz._TRAVA_SEFAZ.acquire(blocking=False))   # a trava foi solta
        sefaz._TRAVA_SEFAZ.release()

    def test_resposta_de_arquivo_com_nome_estranho_e_recusada(self):
        falso_os = MagicMock(name='os')
        falso_os.name, falso_os.environ = 'nt', {}
        with patch.object(sefaz, 'os', falso_os), \
                patch.object(sefaz, 'desbloquear'), \
                patch.object(sefaz.subprocess, 'run', return_value=MagicMock(
                    returncode=0, stdout=b'{"file":"..\\\\..\\\\config.json","status":"138"}', stderr=b'')):
            with self.assertRaises(ValueError):
                sefaz.consultar_sefaz(chave(1))
        with self.assertRaises(ValueError):
            sefaz.resposta_salva(chave(99))        # nenhuma resposta salva


class TestesScriptAntigo(Base):
    """Script da 0.10 copiado por cima grava em scripts\\dados: a consulta some da conta do limite."""

    def test_recusa_script_antigo(self):
        from moinho.fiscal.sefaz import conferir_script
        antigo = config.DATA / 'Consultar-Chave-antigo.ps1'
        antigo.write_text("$base=Join-Path $PSScriptRoot 'dados'\n", encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'versão antiga'):
            conferir_script(antigo)

    def test_scripts_desta_versao_passam(self):
        from moinho.fiscal.sefaz import conferir_script
        from moinho.nucleo.config import SCRIPTS
        for nome in ('Consultar-Chave.ps1', 'Coletar-SEFAZ.ps1'):
            conferir_script(SCRIPTS / nome)
