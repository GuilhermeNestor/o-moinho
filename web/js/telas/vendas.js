/* Tela Vendas: vendas por turno e forma de pagamento, pessoas por tipo (buffet, rodízio, marmitas...) e
   comparação com os gastos, tudo importado das planilhas de caixa (pasta escolhida em Configurações).
   Quando uma planilha da pasta muda, a tela importa de novo sozinha ao abrir.
   Rotas: GET /api/vendas, POST /api/vendas/importar. */
const pct = v => v == null ? '—' : String(v).replace('.', ',') + '%';
const SEMANA = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];

async function importarVendas(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await api('vendas/importar', {});
    avisar(`Planilhas importadas: ${r.meses} ${r.meses === 1 ? 'mês' : 'meses'}, ${r.dias} dias.`);
    return true;
  } catch (e) { falha(e); return false; } finally { if (btn) btn.disabled = false; }
}

function painelImportacao(im) {
  if (!im.pasta) return `<div class="alerta">Escolha a pasta das planilhas de caixa em <button class="link" data-p="configuracoes">Configurações</button>. O programa lê todas as planilhas dela (e das subpastas) e não altera nenhuma.</div>`;
  const avisos = im.meses.filter(m => m.avisos.length);
  return `<section class="painel"><div class="entre"><h2>Planilhas de caixa</h2><button id="vimportar">Importar agora</button></div>
    <p class="nota">Pasta: <span class="chave">${esc(im.pasta)}</span>. Importar de novo substitui o mês inteiro (não duplica). As planilhas nunca são alteradas.</p>
    ${tabela(['Mês', 'Período', 'Planilha', '#Dias', '#Vendas', '#Pessoas', 'Avisos'], im.meses.map(m => `<tr>
      <td><b>${MESES[+m.periodo.slice(5) - 1]} ${m.periodo.slice(0, 4)}</b></td><td>${data(m.inicio)} a ${data(m.fim)}</td>
      <td>${esc(m.arquivo)}<br><small class="muted">${esc(m.aba)} · importada ${esc(quando(m.importado))}</small></td>
      <td class="n">${m.dias}</td><td class="n">${brl(m.total)}</td><td class="n">${num(m.pessoas)}</td>
      <td>${m.avisos.length ? `<span class="tag aberta">${m.avisos.length}</span>` : '<span class="tag paga">ok</span>'}</td></tr>`).join(''), 'Nenhuma planilha importada ainda.')}
    ${avisos.length ? `<details style="margin-top:10px"><summary><b>Avisos da leitura (confira na planilha)</b></summary>
      ${avisos.map(m => `<p><b>${MESES[+m.periodo.slice(5) - 1]} ${m.periodo.slice(0, 4)}</b> (${esc(m.arquivo)})</p><ul>${m.avisos.map(a => `<li><small>${esc(a)}</small></li>`).join('')}</ul>`).join('')}</details>` : ''}
    ${im.ignorados.length ? `<details style="margin-top:10px"><summary><b>Planilhas não usadas (${im.ignorados.length})</b></summary><ul>
      ${im.ignorados.map(x => `<li><small><b>${esc(x.arquivo)}${x.aba ? ' · ' + esc(x.aba) : ''}</b>: ${esc(x.motivo)}</small></li>`).join('')}</ul></details>` : ''}
  </section>`;
}

async function paginaVendas() {
  const p = periodoFin(), buscar = () => api('vendas?' + qs(p));
  let d = await buscar();
  if (d.importacao.pasta && d.importacao.pendente && !S.vendasImportando) {   // planilha nova ou alterada
    S.vendasImportando = true;
    try { if (await importarVendas()) d = await buscar(); } finally { S.vendasImportando = false; }
  }
  if (S.pagina !== 'vendas' || qs(p) !== qs(periodoFin())) return;   // trocou de aba ou de mês enquanto carregava
  const g = d.gastos, im = d.importacao;
  const maxTurno = Math.max(1, ...d.turnos.map(t => t.total)), maxPessoas = Math.max(1, ...d.pessoas.map(p => p.quantidade));
  const sem = !d.total && !d.total_pessoas && !d.eventos.length;
  conteudo.innerHTML = `
    ${sem ? `<p class="vazio">Nenhuma venda importada neste período.</p>` : `
    <div class="cards">
      <div class="card"><small>Vendas no período</small><strong>${brl(d.total)}</strong><small>${d.dias_venda} ${d.dias_venda === 1 ? 'dia' : 'dias'} com venda${d.total_eventos ? ` · ${brl(d.total_eventos)} de eventos` : ''}</small></div>
      <div class="card"><small>Pessoas atendidas</small><strong>${num(d.total_pessoas)}</strong><small>buffet, rodízio, chuleta, janta e marmitas</small></div>
      <div class="card"><small>Venda por pessoa</small><strong>${d.venda_por_pessoa == null ? '—' : brl(d.venda_por_pessoa)}</strong><small>vendas do almoço e da janta ÷ pessoas</small></div>
    </div>
    ${g.incompleto ? `<div class="alerta">As compras ${g.primeira_compra ? `só estão no programa a partir de ${data(g.primeira_compra)}` : 'ainda não estão no programa'}: neste período não dá para comparar gastos com vendas.</div>` : `<div class="cards">
      <div class="card"><small>Compras ÷ vendas</small><strong>${pct(g.compras_pct)}</strong><small>${brl(g.compras)} em compras lançadas no programa</small></div>
      <div class="card"><small>Pessoal ÷ vendas</small><strong>${pct(g.pessoal_pct)}</strong><small>${brl(g.pessoal)} em folha e extras</small></div>
      <div class="card"><small>Vendas − gastos lançados</small><strong class="${g.resultado < 0 ? 'sobe' : ''}">${brl(g.resultado)}</strong><small>não é o lucro: aqui contam as compras do mês, pagas ou não. Veja a aba Lucro</small></div>
    </div>`}
    ${d.fila ? `<div class="alerta">Ainda há ${d.fila} ${d.fila === 1 ? 'nota esperando' : 'notas esperando'} consulta na fila: as compras do período podem estar incompletas.</div>` : ''}
    <div class="duas">
      <section class="painel"><h2>Vendas por turno</h2>${d.turnos.map(t => `<div class="barra"><div class="entre"><span class="rot">${t.nome}</span><b>${brl(t.total)}</b></div>
        <div class="trilho"><span style="width:${t.total / maxTurno * 100}%"></span></div><small class="muted">${d.total_turnos ? Math.round(t.total / d.total_turnos * 100) : 0}% · dinheiro ${brl(t.dinheiro)} · débito ${brl(t.debito)} · crédito ${brl(t.credito)} · pix ${brl(t.pix)}</small></div>`).join('')}
        <p class="nota">Total por forma: dinheiro ${brl(d.formas.dinheiro)} · débito ${brl(d.formas.debito)} · crédito ${brl(d.formas.credito)} · pix ${brl(d.formas.pix)}</p></section>
      <section class="painel"><h2>Pessoas por tipo</h2>${d.pessoas.map(p => `<div class="barra"><div class="entre"><span class="rot">${p.nome}</span><b>${num(p.quantidade)}</b></div>
        <div class="trilho"><span style="width:${p.quantidade / maxPessoas * 100}%"></span></div><small class="muted">${d.total_pessoas ? Math.round(p.quantidade / d.total_pessoas * 100) : 0}%${d.dias_pessoas ? ` · média de ${num(Math.round(p.quantidade / d.dias_pessoas * 10) / 10)} por dia` : ''}</small></div>`).join('')}</section>
    </div>
    ${d.eventos.length ? `<section class="painel"><div class="entre"><h2>Eventos e lançamentos a mais</h2><b>${brl(d.total_eventos)}</b></div>
      <p class="nota">Vêm da aba a mais no fim de cada planilha de caixa. Eventos entram no total de vendas; linhas com HAVER são valores a receber e não entram.</p>
      ${tabela(['Mês', 'Dia', 'Descrição', '#Valor', ''], d.eventos.map(e => `<tr><td>${MESES[+e.periodo.slice(5) - 1]} ${e.periodo.slice(0, 4)}</td><td>${e.dia ? data(e.dia) : '—'}</td>
        <td>${esc(e.descricao)}<br><small class="muted">${esc(e.arquivo)} · ${esc(e.aba)}</small></td><td class="n">${brl(e.valor)}</td>
        <td>${e.tipo === 'haver' ? '<span class="tag aberta">a receber · não somado</span>' : '<span class="tag paga">evento</span>'}</td></tr>`).join(''))}
      ${d.a_receber ? `<p class="nota">A receber (HAVER): <b>${brl(d.a_receber)}</b></p>` : ''}</section>` : ''}
    <section class="painel"><h2>Por dia</h2>
      ${tabela(['Dia', '#Café', '#Almoço', '#Tarde', '#Janta', '#Total', '#Buffet', '#Rodízio', '#Marmitas', '#Chuleta', '#Janta (pessoas)'], d.dias.map(x => `<tr>
        <td>${data(x.dia)} <small class="muted">${SEMANA[new Date(x.dia + 'T12:00:00').getDay()]}</small></td>
        <td class="n">${brl(x.vendas.cafe)}</td><td class="n">${brl(x.vendas.almoco)}</td><td class="n">${brl(x.vendas.tarde)}</td><td class="n">${brl(x.vendas.janta)}</td><td class="n"><b>${brl(x.total)}</b></td>
        <td class="n">${x.pessoas.buffet}</td><td class="n">${x.pessoas.rodizio}</td><td class="n">${x.pessoas.marmita_almoco + x.pessoas.marmita_janta}</td><td class="n">${x.pessoas.chuleta}</td><td class="n">${x.pessoas.janta}</td></tr>`).join(''))}
    </section>`}
    ${painelImportacao(im)}`;
  const b = $('#vimportar');
  if (b) b.onclick = async () => { if (await importarVendas(b)) manterRolagem(paginaVendas); };
}

registrar('vendas', 'Vendas', paginaVendas);
