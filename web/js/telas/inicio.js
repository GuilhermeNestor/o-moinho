/* Tela Início: cartões de gastos do período, pendências (itens sem área, notas para conferir,
   notas esperando consulta na fila), gastos por área, fornecedores, preços que subiram e últimas compras.
   Rotas: GET /api/inicio. */

// ---------- Início
// Aviso das cópias de segurança: falha e pouco espaço sempre; "só neste computador" até dizer que viu.
function avisoCopias(c) {
  if (!c) return '';
  const fortes = c.planilha_em_espera
    ? [...c.avisos, 'Um backup foi restaurado: a gravação na planilha de boletos está em espera. Confirme em Configurações.']
    : c.avisos;
  return fortes.map(a => `<div class="alerta">${esc(a)}</div>`).join('') +
    (c.sem_extra ? `<p class="nota">Todas as cópias de segurança estão neste computador. Em Configurações dá para indicar outro disco ou pendrive.
      <button class="link" onclick="copiasVistas(this)">Entendi</button></p>` : '');
}
async function copiasVistas(btn) {
  try { await api('backup/aviso-visto', {}); btn.parentElement.remove(); } catch (e) { falha(e); }
}
async function paginaInicio() {
  const d = await api('inicio?' + qs(periodo())), p = d.pendencias, pend = [];
  if (p.sem_area) pend.push(`<button class="pend" onclick="ir('itens',{iArea:S.pendente,ibusca:''})"><b>${p.sem_area}</b>${p.sem_area > 1 ? 'itens sem área' : 'item sem área'}<span>Escolher a área →</span></button>`);
  if (p.notas) pend.push(`<button class="pend" onclick="ir('notas',{tipoNota:'conferir',nbusca:''})"><b>${p.notas}</b>${p.notas > 1 ? 'notas para conferir' : 'nota para conferir'}<span>Ver notas →</span></button>`);
  if (p.duplicadas) pend.push(`<button class="pend urgente" onclick="ir('notas',{tipoNota:'conferir',nbusca:''})"><b>${p.duplicadas}</b>${p.duplicadas > 1 ? 'notas parecem repetir' : 'nota parece repetir'} lançamento manual<span>Decidir →</span></button>`);
  if (p.fila) pend.push(`<button class="pend" onclick="ir('lancar',{rolarFila:true, edicao:null})"><b>${p.fila}</b>${p.fila > 1 ? 'notas esperando consulta' : 'nota esperando consulta'}<span>Ver a fila →</span></button>`);
  if (p.boletos_vencidos) pend.push(`<button class="pend urgente" onclick="ir('boletos')"><b>${p.boletos_vencidos}</b>${p.boletos_vencidos > 1 ? 'boletos vencidos' : 'boleto vencido'} sem pagamento<span>Ver boletos →</span></button>`);
  if (p.canceladas) pend.push(`<button class="pend urgente" onclick="ir('boletos')"><b>${p.canceladas}</b>${p.canceladas > 1 ? 'boletos' : 'boleto'} de nota cancelada<span>Ver boletos →</span></button>`);
  if (p.boletos_semana) pend.push(`<button class="pend" onclick="ir('boletos')"><b>${p.boletos_semana}</b>${p.boletos_semana > 1 ? 'boletos vencem' : 'boleto vence'} nos próximos 7 dias<span>Ver boletos →</span></button>`);
  if (p.sem_boleto) pend.push(`<button class="pend" onclick="ir('boletos')"><b>${p.sem_boleto}</b>${p.sem_boleto > 1 ? 'notas chegaram' : 'nota chegou'} sem boleto<span>Resolver →</span></button>`);
  conteudo.innerHTML = `
    ${avisoCopias(d.copias)}
    <div class="cards">
      <div class="card"><small>Gastos no período</small><strong>${brl(d.total)}</strong><small>compras, folha e extras</small></div>
      <div class="card"><small>Compras e notas</small><strong>${brl(d.total_compras)}</strong><small>${d.compras} ${d.compras === 1 ? 'compra' : 'compras'} no período</small></div>
      <div class="card"><small>Pessoal (folha e extras)</small><strong>${brl(d.folha + d.extras)}</strong><small>funcionários ${brl(d.folha)} · extras ${brl(d.extras)}</small></div>
    </div>
    ${avisoVencendo(p.vencendo)}
    ${pend.length ? `<div class="pends">${pend.join('')}</div>` : ''}
    <div class="duas">
      <section class="painel"><h2>Gastos por área</h2>${barras(d.areas, true)}</section>
      <section class="painel"><h2>Principais fornecedores</h2>${barras(d.fornecedores)}</section>
    </div>
    ${d.precos.length ? `<section class="painel"><h2>Preços que subiram</h2><p class="nota">Última compra comparada com a média das compras anteriores ${
      d.precos_media === 'tudo' ? 'de todo o histórico' : d.precos_media === 'tela' ? 'do período da tela' : d.precos_media === '1' ? 'do último mês' : `dos últimos ${esc(d.precos_media)} meses`
      } (acima de 10%). Primeiro o que mais pesa: o aumento vezes a quantidade comprada no período.</p>
      ${tabela(['Item', 'Fornecedor', '#Antes', '#Agora', '#Alta', '#Pagou a mais'], d.precos.map(x => `<tr><td>${esc(x.nome)}</td><td>${esc(x.fornecedor)}<br><small class="muted">${data(x.dia)}</small></td>
        <td class="n">${brl(x.antes)}/${esc(x.unidade)}</td><td class="n">${brl(x.agora)}/${esc(x.unidade)}</td><td class="n sobe"><b>+${String(x.variacao).replace('.', ',')}%</b></td><td class="n">${brl(x.impacto)}</td></tr>`).join(''))}</section>` : ''}
    <section class="painel"><div class="entre"><h2>Últimas compras</h2><button onclick="ir('compras')">Ver todas</button></div>${tabelaCompras(d.recentes)}</section>`;
}

registrar('inicio', 'Início', paginaInicio, true);
