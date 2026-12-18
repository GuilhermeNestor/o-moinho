/* principal.js: arranque do programa (carregado por último, depois de todas as telas).
   Carrega a configuração básica, prepara o período do alto da tela e abre a primeira tela.
   Rotas: GET /api/config. */
(async () => {
  try {
    const c = await api('config');
    Object.assign(S, {areas: c.areas, pendente: c.pendente, windows: c.windows, inicioMes: c.inicio_mes || 1, subgrupos: c.subgrupos || {}});
    prepararMeses();
    $('#empresa').textContent = c.empresa + ' · v' + c.versao;
    $('#backupinfo').textContent = c.backup ? 'Último backup: ' + quando(c.backup) : 'Backup: ainda não feito';
    const p = periodo(); $('#ini').value = p.inicio; $('#fim').value = p.fim;
  } catch (e) { conteudo.innerHTML = `<p class="perigo">${esc(e.message)}</p>`; return; }
  render();
})();
