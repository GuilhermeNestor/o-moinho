/* Tela Gastos por área: cartões por área com comparação com o período anterior, subgrupos e itens comprados.
   Para Folha de pagamento e Extras mostra o resumo do pessoal (detalheEquipe, em pessoal.js).
   Rotas: GET /api/consumo. */

// ---------- Consumo por área
async function paginaConsumo() {
  const d = await api('consumo?' + qs({...periodo(), area: S.area || ''}));
  if (S.area !== d.area) S.subSel = '';
  S.area = d.area;
  const tot = Math.max(1, d.total_periodo), sel = d.areas.find(a => a.label === d.area);
  const cmp = d.comparacao, rotulo = cmp ? `${data(cmp.inicio).slice(0, 5)} a ${data(cmp.fim).slice(0, 5)}` : '';
  const variacao = a => {
    if (a.anterior === null) return '';
    if (!a.anterior) return a.atual_comparavel ? `<small>sem gastos de ${rotulo}</small>` : '';
    const v = Math.round((a.atual_comparavel - a.anterior) / a.anterior * 100);
    return `<small class="${v > 0 ? 'sobe' : v < 0 ? 'desce' : ''}">${v > 0 ? '▲' : v < 0 ? '▼' : '='} ${Math.abs(v)}% vs ${rotulo}</small>`;
  };
  const soma = d.itens.reduce((s, i) => s + i.total, 0);
  conteudo.innerHTML = `<p class="nota" style="margin-top:-8px">As compras entram pela data da compra, a folha pelo dia em que o mês começa (dia ${S.inicioMes}) e os extras pelo dia do lançamento.${cmp ? ` A comparação usa o mesmo número de dias: até ${data(cmp.ate).slice(0, 5)} contra ${rotulo}.` : ''}</p>
    <div class="areas">${d.areas.map(a => `<button class="area ${a.label === d.area ? 'sel' : ''}" style="--cor:${cor(a.label)}" onclick="S.area='${esc(a.label)}';S.subSel='';render()">
      <span><i class="ponto" style="background:${cor(a.label)}"></i>${esc(a.label)}</span><strong>${brl(a.total)}</strong>
      <small>${Math.round(a.total / tot * 100)}% do total</small><br>${variacao(a)}</button>`).join('')}</div>
    ${d.tipo_pessoal ? detalheEquipe(d,sel) : `<section class="painel"><div class="entre"><h2><i class="ponto" style="background:${cor(d.area)}"></i>${esc(d.area)}: o que foi comprado</h2><b>${brl(sel.total)}</b></div>
    ${d.subgrupos.length ? `<div class="subs"><button class="${S.subSel === '' ? 'sel' : ''}" onclick="S.subSel='';render()">Tudo<b>${brl(soma)}</b></button>${d.subgrupos.map(x => `<button class="${S.subSel === x.sub ? 'sel' : ''}" data-sub="${esc(x.sub)}"><span>${esc(x.sub || 'Sem subgrupo')}</span><b>${brl(x.total)}</b><small>${Math.round(x.total / Math.max(1, soma) * 100)}%</small></button>`).join('')}</div>` : ''}
    ${tabela(['Item', '#Quantidade', '#Valor', '#Preço médio pago', '#Compras', 'Última compra'], d.itens.filter(i => !d.subgrupos.length || S.subSel === '' || i.sub === S.subSel).map(i => `<tr>
      <td>${esc(i.name)}${i.sub && S.subSel === '' ? `<br><small class="muted">${esc(i.sub)}</small>` : ''}</td><td class="n">${num(i.qtd)} ${esc(i.unit)}${i.qtd > i.qtd_paga ? `<br><small class="muted">${num(i.qtd - i.qtd_paga)} de bonificação</small>` : ''}</td>
      <td class="n">${brl(i.total)}</td><td class="n">${i.qtd_paga ? brl(i.total / i.qtd_paga) + ' / ' + esc(i.unit) : '—'}</td><td class="n">${i.compras}</td><td>${data(i.ultima)}</td></tr>`).join(''), 'Nenhum item desta área no período.')}
    ${d.ajuste ? `<p class="nota">Soma dos itens: ${brl(soma)} · Frete, impostos e descontos das notas desta área: ${brl(d.ajuste)}</p>` : ''}
    </section>`}`;
  conteudo.querySelectorAll('.subs [data-sub]').forEach(b => b.onclick = () => { S.subSel = b.dataset.sub; render(); });
}

registrar('consumo', 'Gastos por área', paginaConsumo, true);
