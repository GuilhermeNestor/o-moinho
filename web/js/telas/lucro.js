/* Financeiro › Lucro: o que entrou menos o que foi pago no mês da empresa.
   O mês escolhido é o mesmo da sub-tela Boletos (S.boletosMes).
   Rotas: GET /api/lucro, POST /api/lucro/taxas; relê as planilhas com as rotas de Vendas e Boletos. */
const nomeMesAno = mes => `${MESES[+mes.slice(5) - 1]} de ${mes.slice(0, 4)}`;

function linhaConta(nome, valor, nota = '', tela = '') {
  return `<tr><td><b>${nome}</b>${nota ? `<br><small class="muted">${nota}</small>` : ''}</td><td class="n">${brl(valor)}</td>
    <td class="n">${tela ? `<button class="link" data-ver="${tela}" aria-label="Ver ${nome}">Ver</button>` : ''}</td></tr>`;
}

async function paginaLucro() {
  const buscar = () => api('lucro?' + qs({mes: S.boletosMes || mesIso(mesDe())}));
  let d = await buscar();
  if ((d.reler.boletos || d.reler.vendas) && !S.lucroLendo) {   // alguma planilha mudou: lê antes de mostrar a conta
    S.lucroLendo = true;
    try {
      if (d.reler.vendas) await importarVendas();
      if (d.reler.boletos) await lerPlanilhaBoletos();
      d = await buscar();
    } finally { S.lucroLendo = false; }
  }
  if (S.pagina !== 'lucro') return;
  const e = d.entradas, s = d.saidas, b = d.boletos, anterior = MESES[+d.anterior.slice(5) - 1].toLowerCase();
  const boletos = `${b.n} ${b.n === 1 ? 'pago' : 'pagos'} no mês${b.outros_meses ? ` · ${brl(b.outros_meses)} de compras de meses anteriores` : ''}`;
  const semTaxa = !d.taxas.debito && !d.taxas.credito;
  conteudo.innerHTML = `
    <div class="entre" style="margin-bottom:14px"><h2 style="margin:0">Lucro de ${nomeMesAno(d.mes)}</h2>
      <label>Mês <input type="month" id="lumes" value="${d.mes}"> <small class="muted">${data(d.inicio)} a ${data(d.fim)}</small></label></div>
    <div class="cards">
      <div class="card"><small>Entrou</small><strong>${brl(d.entrou)}</strong></div>
      <div class="card"><small>Foi pago</small><strong>${brl(d.saiu)}</strong></div>
      <div class="card"><small>${d.lucro < 0 ? 'Prejuízo' : 'Lucro'}</small><strong class="${d.lucro < 0 ? 'perigo' : ''}" id="lutotal">${brl(d.lucro)}</strong>
        <small>${d.margem == null ? '' : num(d.margem) + '% do que entrou'}</small></div>
    </div>
    ${d.avisos.length ? `<div class="alerta" id="luavisos"><b>Confira antes de usar este número:</b><ul>${d.avisos.map(a =>
      `<li>${esc(a.texto)}${a.tela ? ` <button class="link" data-ver="${a.tela}">Abrir</button>` : ''}</li>`).join('')}</ul></div>` : ''}
    <div class="duas">
      <section class="painel"><h2>Entrou</h2>${tabela(['De onde', '#Valor', ''],
        linhaConta('Dinheiro', e.dinheiro, '', 'vendas') + linhaConta('Pix', e.pix) + linhaConta('Débito', e.debito) +
        linhaConta(`Crédito das vendas de ${anterior}`, e.credito, 'cai na conta um mês depois') + (e.eventos ? linhaConta('Eventos', e.eventos) : ''))}
        <p class="nota">O crédito vendido neste mês (${brl(d.credito_do_mes)}) entra no mês que vem.</p></section>
      <section class="painel"><h2>Foi pago</h2>${tabela(['O quê', '#Valor', ''],
        linhaConta('Boletos', s.boletos, boletos, 'boletos') +
        linhaConta('Despesas à vista', s.avista, `${d.avista.n} ${d.avista.n === 1 ? 'compra' : 'compras'}`, 'compras') +
        linhaConta('Folha de pagamento', s.folha, '', 'funcionarios') + linhaConta('Extras', s.extras, '', 'extras') +
        linhaConta('Taxas do cartão', s.taxas, semTaxa ? 'não informadas: nada foi descontado' : 'calculadas pelas taxas abaixo'))}
        <p class="nota">Impostos (Simples) e o que é pago por Pix ou com o dinheiro da gaveta só entram se forem lançados em <button class="link" data-p="lancar">Lançar despesa</button>.</p>
        <details><summary>Taxas do cartão</summary><p class="nota">Preencha só se o valor da planilha de caixa ainda não vem com a taxa descontada.</p>
          <form id="lutaxas" class="acoes"><label>Débito (%)<input name="debito" inputmode="decimal" size="6" value="${esc(d.taxas.debito.replace('.', ','))}"></label>
          <label>Crédito (%)<input name="credito" inputmode="decimal" size="6" value="${esc(d.taxas.credito.replace('.', ','))}"></label>
          <button>Salvar taxas</button></form></details></section>
    </div>
    <section class="painel"><div class="entre"><div><h2 style="margin-bottom:4px">Falta pagar · ${brl(d.falta_pagar.total)}</h2>
      <span class="nota">${d.falta_pagar.n} ${d.falta_pagar.n === 1 ? 'boleto em aberto que vence' : 'boletos em aberto que vencem'} até ${data(d.fim)}. Fora da conta: só entra no lucro no mês em que for pago.</span></div>
      <button data-ver="boletos">Abrir boletos</button></div></section>`;
  $('#lumes').onchange = ev => { if (ev.target.value) { S.boletosMes = ev.target.value; render(); } };
  conteudo.querySelectorAll('[data-ver]').forEach(x => { x.onclick = () => {
    if (['vendas', 'compras'].includes(x.dataset.ver)) escolherMes(d.mes);
    ir(x.dataset.ver, {diaEquipe: d.inicio});
  }; });
  $('#lutaxas').onsubmit = async ev => { ev.preventDefault();
    try { await api('lucro/taxas', Object.fromEntries(new FormData(ev.target))); avisar('Taxas salvas.'); render(); } catch (x) { falha(x); } };
}

registrar('lucro', 'Financeiro', paginaLucro, false);
