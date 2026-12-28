/* Tela Compras: lista de compras do período (busca, situação, planilha) e a janela de detalhe de uma compra
   (itens, áreas, abatimentos, comprovantes, correção e exclusão).
   Rotas: GET /api/compras, GET /api/planilha, GET /api/compra, POST /api/item, POST /api/item-area,
   POST /api/abater, POST /api/abater-desfazer, POST /api/excluir, POST /api/restaurar,
   POST /api/anexar, POST /api/anexo-remover. */

// ---------- Compras
async function paginaCompras() {
  conteudo.innerHTML = `<section class="painel">
    <div class="acoes" style="margin-bottom:12px">
      <input id="busca" type="search" placeholder="Buscar por fornecedor, item, chave ou valor" value="${esc(S.busca)}">
      <select id="sit">${[['todas', 'Todas'], ['fora', 'Fora dos gastos']]
        .map(([v, t]) => `<option value="${v}" ${S.situacao === v ? 'selected' : ''}>${t}</option>`).join('')}</select>
      <button id="bplan">Baixar planilha</button>
    </div><div id="lista"></div></section>`;
  let t; $('#busca').oninput = e => { clearTimeout(t); t = setTimeout(() => { S.busca = e.target.value; S.pg = 0; lista(); }, 300); };
  $('#sit').onchange = e => { S.situacao = e.target.value; S.pg = 0; lista(); };
  $('#bplan').onclick = baixarPlanilha;
  await lista();
}
async function lista() {
  const d = await api('compras?' + qs({...periodo(), q: S.busca, situacao: S.situacao, pagina: S.pg}));
  const paginas = Math.max(1, Math.ceil(d.quantidade / d.por_pagina));
  $('#lista').innerHTML = `<p class="nota">${d.quantidade} ${d.quantidade === 1 ? 'compra' : 'compras'} · ${brl(d.total)} nos gastos</p>${tabelaCompras(d.compras)}
    ${d.fora_do_periodo ? `<p>Nada no período mostrado, mas há ${d.fora_do_periodo} ${d.fora_do_periodo === 1 ? 'compra' : 'compras'} em outras datas.
      <button type="button" onclick="verTodoHistorico()">Ver em todo o histórico</button></p>` : ''}
    ${paginas > 1 ? `<div class="acoes" style="margin-top:10px"><button ${S.pg ? '' : 'disabled'} onclick="S.pg--;lista()">Anterior</button>
    <span>Página ${S.pg + 1} de ${paginas}</span><button ${S.pg + 1 < paginas ? '' : 'disabled'} onclick="S.pg++;lista()">Próxima</button></div>` : ''}`;
}
function verTodoHistorico() { $('#per').value = 'tudo'; $('#per').onchange(); }
// ---------- Detalhe da compra
async function abrir(id) {
  try {
    const p = await api('compra?id=' + id), ativa = p.status === 'active', manual = p.source === 'Manual';
    S.compraAberta = p;
    modal.innerHTML = `<div class="entre"><h2 style="margin:0">${esc(p.supplier)} · ${data(p.day)}</h2><button onclick="modal.close()">Fechar ✕</button></div>
      <p class="nota">${manual ? 'Lançamento manual' : 'Nota fiscal'}${p.ref ? ' · chave ' + esc(p.ref) : ''}${situacao(p) ? ' · ' + situacao(p) : ''}</p>
      <div class="cards"><div class="card"><small>Valor</small><strong>${brl(p.total)}</strong></div>
        <div class="card"><small>Pagamento</small><strong>${{boleto: 'Boleto', avista: 'À vista', sem_boleto: 'Falta o boleto', sem_custo: 'Sem custo', dispensada: 'À vista'}[p.pagamento.forma] || ''}</strong>
          ${p.pagamento.parcelas.map(b => `<small>${b.vencimento ? 'vence ' + data(b.vencimento) : 'sem vencimento'} · ${brl(b.valor)} · ${b.situacao === 'pago' ? 'pago em ' + data(b.pago_em) : 'em aberto'}</small>`).join('<br>')}</div></div>
      ${tabela(['Item', '#Quantidade', '#Valor', 'Área', 'Subgrupo', ''], p.itens.map(i => `<tr>
        <td>${esc(i.description)}${i.produto !== i.description ? `<br><small class="muted">cadastro: ${esc(i.produto)}</small>` : ''}${i.sem_custo ? '<br><small class="muted">bonificação / sem custo</small>' : ''}</td>
        <td class="n">${num(i.qty)} ${esc(i.unit)}</td><td class="n">${brl(i.total)}</td>
        <td><select class="area-sel" style="--cor:${cor(i.area)}" onchange="areaItem(${p.id},${i.id},this.value)">${opcoesArea(i.area)}</select>
        ${i.area !== i.area_padrao ? `<br><small class="muted">só nesta compra · <button class="link" onclick="usarSempre(${p.id},${i.id})">usar sempre</button></small>` : ''}</td>
        <td>${i.area === i.area_padrao && S.subgrupos[i.area] ? `<select onchange="subCompra(${p.id},${i.id},this.value)" aria-label="Subgrupo">${opcoesSub(i.area, i.sub)}</select>` : '<small class="muted">—</small>'}</td>
        <td>${ativa && !i.sem_custo && i.total > 0 ? `<button class="link" onclick="abaterForm(${p.id},${i.id})">devolver / abater</button>` : ''}</td></tr>`).join(''))}
      ${p.ajustes.length ? '<h2 style="margin-top:14px">Devoluções e abatimentos</h2>' + tabela(['Data', 'O quê', 'Motivo', '#Valor', ''], p.ajustes.map(a => `<tr>
        <td>${data(a.dia)}</td><td>${a.item ? esc(a.item) + (Number(a.qtd) ? ` · ${num(a.qtd)} ${esc(a.unit)}` : '') : 'Valor da compra'}</td><td>${esc(a.motivo)}</td>
        <td class="n">− ${brl(a.valor)}</td><td><button class="link perigo" onclick="desfazerAbatimento(${p.id},${a.id})">desfazer</button></td></tr>`).join('')) : ''}
      ${p.ajuste ? `<p class="nota">Frete, impostos ou descontos da nota: <b>${brl(p.ajuste)}</b> (divididos entre as áreas na proporção dos itens).</p>` : ''}
      <p class="nota">Item ainda sem área: a escolha vira o padrão do item e o programa pergunta se deve aprender. Item que já tinha área: a troca vale só nesta compra (use “usar sempre” para mudar o padrão).</p>
      ${p.notes ? `<p><b>Observação:</b> ${esc(p.notes)}</p>` : ''}
      ${p.notas.length ? `<div class="acoes">${p.notas.map(x => `<button onclick="verNota('${x.hash}')">Ver nota fiscal${x.kind === 'completa' ? '' : ' (' + esc(x.kind) + ')'}</button>`).join('')}</div>` : ''}
      <h2 style="margin-top:16px">Comprovantes</h2>
      <div class="acoes">${p.anexos.map(a => (S.anexos[a.id] = {...a, compra: p.id}, `<span class="anexo"><button class="link" onclick="verAnexo(${a.id})">📎 ${esc(a.nome)}</button>
        <small class="muted">${tamanho(a.tamanho)}</small><button class="link perigo" title="Remover" onclick="removerAnexo(${p.id},${a.id})">✕</button></span>`)).join('')}
        <label class="botao">+ Anexar foto ou PDF<input type="file" accept="image/*,.pdf" multiple hidden onchange="anexar(${p.id},this)"></label></div>
      <div class="acoes" style="margin-top:14px">
        ${ativa && manual ? `<button onclick="editar(true)">Corrigir</button>` : ''}
        ${ativa && p.total > 0 ? `<button onclick="abaterForm(${p.id})">Abater valor (desconto/devolução)</button>` : ''}
        <button onclick="editar(false)">Lançar de novo (copiar)</button>
        ${ativa ? `<button class="perigo" onclick="excluir(${p.id})">Tirar dos gastos</button>` : ''}
        ${p.status === 'excluded' ? `<button onclick="restaurar(${p.id})">Voltar a contar nos gastos</button>` : ''}
      </div>`;
    if (!modal.open) modal.showModal();
  } catch (e) { falha(e); }
}
async function areaItem(cid, iid, area) {
  const it = (S.compraAberta?.itens || []).find(x => x.id === iid);
  try {
    if (it && it.area_padrao === S.pendente && area !== S.pendente) {   // item novo: vira o padrão e pode aprender
      const r = await api('item', {id: it.product_id, area});
      await api('item-area', {id: iid, area: ''});
      render();
      if (r.termo) return perguntarRegra(it.produto, area, r.termo, () => abrir(cid));
    } else await api('item-area', {id: iid, area});
    await abrir(cid); render();
  } catch (e) { falha(e); }
}
async function usarSempre(cid, iid) {
  const it = (S.compraAberta?.itens || []).find(x => x.id === iid); if (!it) return;
  try {
    const r = await api('item', {id: it.product_id, area: it.area});
    avisar(`Agora ${it.produto} fica sempre em ${it.area}.`); render();
    if (r.termo) return perguntarRegra(it.produto, it.area, r.termo, () => abrir(cid));
    await abrir(cid);
  } catch (e) { falha(e); }
}
async function subCompra(cid, iid, sub) {
  const it = (S.compraAberta?.itens || []).find(x => x.id === iid); if (!it) return;
  try {
    const r = await api('item', {id: it.product_id, sub});
    avisar('Subgrupo salvo.');
    if (r.termo_sub) return perguntarRegraSub(it.produto, it.area, sub, r.termo_sub, () => abrir(cid));
    await abrir(cid);
  } catch (e) { falha(e); }
}
function editar(corrigir) {
  const p = S.compraAberta;
  S.edicao = {id: corrigir ? p.id : null, day: corrigir ? p.day : hoje(), fornecedor: p.supplier === 'Não informado' ? '' : p.supplier,
    doc: p.doc || '', ref: corrigir ? (p.ref || '') : '', notes: corrigir ? p.notes : '',
    pagamento: p.pagamento.forma === 'boleto' ? 'boleto' : 'avista',
    parcelas: p.pagamento.parcelas.map(b => corrigir ? {vencimento: b.vencimento, valor: b.valor} : {}).slice(0, corrigir ? undefined : 1),
    itens: p.itens.filter(i => !i.sem_custo).map(i => ({nome: i.produto, qtd: Number(i.qty), unidade: i.unit, valor: (i.total / 100).toFixed(2), area: i.area}))};
  modal.close(); ir('lancar');
  if (!corrigir) avisar('Itens copiados. Ajuste a data e os valores e salve.');
}
function abaterForm(id, item) {
  const p = S.compraAberta, it = item ? p.itens.find(i => i.id === item) : null;
  modal.innerHTML = `<div class="entre"><h2 style="margin:0">${it ? 'Devolver ou abater item' : 'Abater valor da compra'}</h2><button onclick="abrir(${id})">Voltar</button></div>
    <p class="nota">${it ? `${esc(it.description)}: ${num(it.qty)} ${esc(it.unit)} por ${brl(it.total)}.` : `Valor da compra: ${brl(p.total)}.`}
      O valor sai dos gastos. Fica registrado e dá para desfazer.</p>
    <form id="fab" class="campos">
      ${it ? `<label>Quantidade devolvida (${esc(it.unit)})<input type="number" name="qtd" step="any" min="0" max="${Number(it.qty)}" value="0"></label>` : ''}
      <label>Valor a abater (R$)<input type="number" name="valor" step="0.01" min="0.01" required ${it ? '' : `max="${p.total / 100}"`}></label>
      <label>Data<input type="date" name="day" value="${hoje()}"></label>
      <label class="larga">Motivo<input name="motivo" placeholder="${it ? 'Ex.: peça com cheiro, devolvida ao frigorífico' : 'Ex.: desconto negociado'}"></label>
      <button class="primario">Abater</button></form>`;
  if (!modal.open) modal.showModal();
  const f = $('#fab');
  if (it) f.qtd.oninput = () => { const q = Number(f.qtd.value || 0); if (q > 0) f.valor.value = (it.total / 100 / Number(it.qty) * q).toFixed(2); };
  f.onsubmit = async e => { e.preventDefault();
    try { await api('abater', {id, item: item || null, ...Object.fromEntries(new FormData(f))}); avisar('Abatimento registrado.'); await abrir(id); render(); }
    catch (x) { falha(x); } };
}
async function desfazerAbatimento(cid, aid) {
  if (!confirm('Desfazer este abatimento? O valor volta para a compra.')) return;
  try { await api('abater-desfazer', {id: aid}); await abrir(cid); render(); } catch (e) { falha(e); }
}
async function excluir(id) {
  if (!confirm('Tirar esta compra dos gastos? (Use para lançamento repetido ou compra que não é do restaurante.)\nO registro fica guardado e dá para voltar. Isto NÃO cancela nota na SEFAZ.')) return;
  try { await api('excluir', {id}); avisar('Compra tirada dos gastos.'); await abrir(id); render(); } catch (e) { falha(e); }
}
async function restaurar(id) { try { await api('restaurar', {id}); avisar('A compra voltou a contar nos gastos.'); await abrir(id); render(); } catch (e) { falha(e); } }

registrar('compras', 'Compras', paginaCompras, true);
