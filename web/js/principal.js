/* principal.js: arranque do programa (carregado por último, depois de todas as telas).
   Carrega a configuração básica, prepara o período do alto da tela e abre a primeira tela.
   O rodapé com o último backup e os avisos das cópias se atualiza sozinho.
   Rotas: GET /api/config, GET /api/backup/situacao. */
async function atualizarBackup() {
  try {
    const s = await api('backup/situacao');
    const avisos = s.planilha_em_espera ? [...s.avisos, 'Planilha de boletos em espera: confirme em Configurações.'] : s.avisos;
    $('#backupinfo').innerHTML = esc(s.ultimo ? 'Último backup: ' + quando(s.ultimo) : 'Backup: ainda não feito') +
      avisos.map(a => `<br><b style="color:#ffd27a">${esc(a)}</b>`).join('');
  } catch { /* programa fechando: fica o que estava */ }
}
(async () => {
  try {
    const c = await api('config');
    Object.assign(S, {areas: c.areas, pendente: c.pendente, windows: c.windows, inicioMes: c.inicio_mes || 1, subgrupos: c.subgrupos || {}});
    prepararMeses();
    $('#empresa').textContent = c.empresa + ' · v' + c.versao;
    atualizarBackup(); setInterval(atualizarBackup, 30000);
    const p = periodo(); $('#ini').value = p.inicio; $('#fim').value = p.fim;
  } catch (e) { conteudo.innerHTML = `<p class="perigo">${esc(e.message)}</p>`; return; }
  render();
})();
