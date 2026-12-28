"""Testes de app (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesApp(Base):
    """app"""

    def test_iniciador_prefere_python_com_janela(self):
        with patch.object(iniciar,'instalacoes',return_value=['atual','anterior']), \
             patch.object(iniciar,'funciona',side_effect=lambda e,t: t==iniciar.CHECAR or e=='anterior'), \
             patch.object(iniciar.subprocess,'run') as rodar:
            self.assertEqual(iniciar.escolher(),'anterior')
            rodar.assert_not_called()

    def test_janela_sucesso_e_falha_sem_abrir_navegador(self):
        webview = MagicMock()
        with patch.object(sys,'argv',['app.py']), patch.dict(sys.modules,{'webview':webview}), \
             patch.object(app,'criar_servidor') as servidor, patch.object(app.threading,'Thread'), \
             patch.object(banco,'preparar'), patch.object(app.webbrowser,'open') as abrir:
            app.main()
            webview.create_window.assert_called_once()
            self.assertIn('127.0.0.1', webview.create_window.call_args.args[1])
            webview.start.assert_called_once()
            self.assertFalse(webview.start.call_args.kwargs['private_mode'])   # guarda o rascunho ao fechar
            webview.start.side_effect = RuntimeError('componente indisponível')
            with self.assertRaises(RuntimeError):
                app.main()
            abrir.assert_not_called()
            self.assertEqual(servidor.return_value.server_close.call_count,2)
