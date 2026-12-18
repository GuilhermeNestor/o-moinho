"""Testes de sefaz (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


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
