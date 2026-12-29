/* Tela Boletos: o que falta pagar, o que foi pago no mês da empresa (pela data do pagamento), notas que
   chegaram sem boleto e a leitura da planilha do financeiro (caminho escolhido em Configurações).
   Quando a planilha muda, a tela lê de novo sozinha ao abrir.
   Rotas: GET /api/boletos, POST /api/boletos/salvar, pagar, desfazer, excluir, repetir, dispensar, importar, levar. */
async function lerPlanilhaBoletos(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await api('boletos/importar', {});
    if (r.motivo) avisar(r.motivo);
    else if (r.avisos_gravacao && r.avisos_gravacao.length) avisar(r.avisos_gravacao.join(' '));
    else if (r.gravados) avisar(`${r.gravados} ${r.gravados === 1 ? 'boleto gravado' : 'boletos gravados'} na planilha.`);
    else avisar(r.lidos ? `Planilha lida: ${r.lidos} boletos, ${r.com_nota} ligados a notas do programa.` : 'Planilha lida: ainda não há boletos nela.');
    return true;
  } catch (e) { falha(e); return false; } finally { if (btn) btn.disabled = false; }
}
const reais = v => (v / 100).toFixed(2).replace('.', ',');
const mesSeguinte = iso => {   // 31/01 vira 28/02
  const [a, m, dd] = iso.split('-').map(Number), ultimo = new Date(a, m + 1, 0).getDate(), x = new Date(a, m, Math.min(dd, ultimo), 12);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`;
};
const nomeMes = m => `${MESES[+m.slice(5) - 1]} ${m.slice(0, 4)}`;

const daDespesa = b => b.compra_origem === 'Manual';
const semAcento = t => String(t ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

// "Vence hoje" e "vence amanhã" (na sexta e no sábado, até segunda), com a soma. Usado também no Início.
function avisoVencendo(lista) {
  if (!lista.length) return '';
  const grupos = [...new Set(lista.map(b => b.quando))];
  return `<div class="alerta" id="blvence">${grupos.map(q => {
    const g = lista.filter(b => b.quando === q), soma = g.reduce((t, b) => t + b.valor, 0);
    return `<div><b>${g.length > 1 ? 'Vencem' : 'Vence'} ${esc(q)}${g.length > 1 ? ` · ${brl(soma)}` : ''}:</b> ${g.map(b => `${esc(b.empresa)} ${brl(b.valor)}`).join(', ')}</div>`;
  }).join('')}${grupos.length > 1 ? `<div><b>Total: ${brl(lista.reduce((t, b) => t + b.valor, 0))}</b></div>` : ''}</div>`;
}

function linhaBoleto(b, d) {
  const daPlanilha = d.importacao.planilha && (b.origem === 'planilha' || (b.pago_por === 'planilha' && !d.importacao.grava));
  const pago = b.situacao === 'pago', vencido = !pago && b.vencimento && b.vencimento < d.hoje;
  const detalhe = [b.descricao, b.nf && 'nota ' + b.nf, b.parcela && 'parcela ' + b.parcela,
    !b.purchase_id && b.origem === 'planilha' && 'só na planilha', daDespesa(b) && 'despesa lançada',
    b.saldo && 'saldo do que foi pago a menos',
    d.importacao.grava && b.origem !== 'planilha' && (b.envio && b.envio !== 'ok' ? 'esperando para ir à planilha' : b.aba && 'na planilha: ' + b.aba),
    b.nota_status && b.nota_status !== 'active' && 'compra fora dos gastos'].filter(Boolean).join(' · ');
  const acoes = b.origem === 'planilha' && b.pago_por === 'antiga' ? '<small class="muted">planilha antiga</small>' : daPlanilha ? `<small class="muted">${b.aba ? 'planilha · ' + esc(b.aba) : 'planilha anterior'}</small>${b.origem === 'planilha' ? `<br><button class="link" data-acao="gasto" data-id="${b.id}">Pôr nos gastos</button>` : ''}` : pago
    ? `<button class="link" data-acao="desfazer" data-id="${b.id}">Desfazer</button>`
    : `<button class="primario" data-acao="pagar" data-id="${b.id}">Pago</button>
       <button class="link" data-acao="${daDespesa(b) ? 'despesa' : 'editar'}" data-id="${b.id}">Editar</button>${d.importacao.grava && !b.aba && (!b.envio || b.envio === 'ok') ? ` <button class="link" data-acao="levar" data-id="${b.id}">Pôr na planilha</button>` : ''}`;
  const repetir = b.origem === 'manual' && (daDespesa(b) || !b.purchase_id) ? ` <button class="link" data-acao="${daDespesa(b) ? 'denovo' : 'repetir'}" data-id="${b.id}">Repetir no próximo mês</button>` : '';
  const valor = pago ? b.valor_pago : b.valor;
  return `<tr data-busca="${esc(semAcento(`${b.empresa} ${reais(valor)} ${brl(valor)}`))}">
    <td>${b.vencimento ? data(b.vencimento) : '—'}${vencido ? '<br><span class="tag aberta">vencido</span>' : ''}</td>
    <td>${b.purchase_id ? `<button class="link" style="text-align:left" onclick="abrir(${b.purchase_id})">${esc(b.empresa)}</button>` : `<b>${esc(b.empresa)}</b>`}${detalhe ? `<br><small class="muted">${esc(detalhe)}</small>` : ''}</td>
    ${pago ? `<td>${data(b.pago_em)}</td>` : ''}
    <td class="n"><b>${brl(pago ? b.valor_pago : b.valor)}</b>${pago && b.valor_pago !== b.valor ? `<br><small class="muted">na nota ${brl(b.valor)}</small>` : ''}</td>
    <td class="n">${acoes}${repetir}</td></tr>`;
}

function painelPlanilhaBoletos(im) {
  if (!im.planilha) return `<section class="painel"><h2>Planilha do financeiro</h2>
    <p class="nota">Para o programa ler o que o financeiro já marcou como pago, escolha a planilha em <button class="link" data-p="configuracoes">Configurações</button>. Sem ela, marque os pagamentos aqui.</p></section>`;
  return `<section class="painel"><div class="entre"><h2>Planilha do financeiro</h2><button id="blpla">Ler agora</button></div>
    <p class="nota"><span class="chave">${esc(im.planilha)}</span>${im.quando ? ` · lida ${esc(quando(im.quando))}` : ''}. ${im.grava ? 'Boletos novos e pagamentos feitos aqui são gravados nela; o que o financeiro marcar lá aparece aqui.' : 'A gravação está desligada: o programa só lê.'} ${im.lidos ? `${im.lidos} boletos lidos, ${im.com_nota} ligados a notas do programa.` : ''}</p>
    ${im.esperando ? `<div class="alerta">${im.esperando} ${im.esperando === 1 ? 'boleto esperando' : 'boletos esperando'} para ir à planilha. ${esc(im.motivo)}</div>` : ''}
    ${im.fora ? `<div class="alerta entre"><span>${im.fora} ${im.fora === 1 ? 'boleto está' : 'boletos estão'} só no programa, fora da planilha.</span><button id="bltodos">Pôr ${im.fora === 1 ? 'na planilha' : 'todos na planilha'}</button></div>` : ''}
    ${im.erro ? `<div class="alerta">${esc(im.erro)}</div>` : ''}
    ${(im.repetidos || []).map(r => `<div class="alerta entre"><span>${esc(r.texto)}</span><button data-acao="mesmoassim" data-id="${r.id}">Gravar mesmo assim</button></div>`).join('')}
    ${im.abas.length ? `<details><summary><b>Abas lidas (${im.abas.length})</b></summary>${tabela(['Aba', 'Mês', '#Pagos', '#Total pago', '#Em aberto'], im.abas.map(a => `<tr>
      <td>${esc(a.aba)}</td><td>${nomeMes(a.mes)}</td><td class="n">${a.pagos}</td><td class="n">${brl(a.total_pago)}</td><td class="n">${a.abertos}</td></tr>`).join(''))}</details>` : ''}
    ${im.avisos.length ? `<details style="margin-top:10px"><summary><b>Avisos da leitura (${im.avisos.length}): confira na planilha</b></summary><ul>${im.avisos.map(a => `<li><small>${esc(a)}</small></li>`).join('')}</ul></details>` : ''}
  </section>`;
}

function painelPlanilhaAntiga(lista) {   // pagos de planilhas que o financeiro usava antes (ex.: a de 2026, a de 2027)
  const contas = lista.reduce((t, a) => t + a.n, 0), total = lista.reduce((t, a) => t + a.total, 0);
  const mudou = lista.some(a => a.mudou);
  const item = (a, i) => `<div style="border-top:1px solid;padding:8px 0">
    <div class="entre"><span><span class="chave">${esc(a.arquivo)}</span><br><small class="muted">a partir de ${esc(nomeMes(a.desde))} · ${a.n} contas, ${brl(a.total)} · ${a.ligados} já eram boletos do programa${a.quando ? ` · trazida ${esc(quando(a.quando))}` : ''}</small></span>
      <span><button data-antiga="trazer" data-i="${i}">Trazer de novo</button> <button class="link eqexcluir" data-antiga="tirar" data-i="${i}">Tirar</button></span></div>
    ${a.mudou ? '<div class="alerta">Esta planilha mudou depois da última leitura.</div>' : ''}
    ${a.conferir && a.conferir.length ? `<div class="alerta"><b>Confira</b> (ligados só pelo valor e vencimento):<ul>${a.conferir.map(t => `<li>${esc(t)}</li>`).join('')}</ul></div>` : ''}
    ${a.repetidas && a.repetidas.length ? `<div class="alerta"><b>Podem estar em dobro</b> (também lançadas à mão como à vista). Se for a mesma conta, tire o lançamento em Compras:<ul>${a.repetidas.map(r => `<li>${esc(r.empresa)} · ${brl(r.valor)} · paga em ${data(r.pago_em)}</li>`).join('')}</ul></div>` : ''}</div>`;
  return `<section class="painel"><details id="blantiga" ${mudou ? 'open' : ''}><summary><b>Planilhas antigas</b>${lista.length ? ` · ${contas} contas trazidas, ${brl(total)}` : ''}</summary>
    <p class="nota">Para o lucro dos meses em que o financeiro usava outra planilha. O programa só lê o arquivo e traz os <b>pagos</b>; o que já está ligado a uma nota ou está na planilha em uso não entra de novo.</p>
    ${lista.map(item).join('')}
    <form id="blantform" class="acoes"><label style="flex:1;min-width:260px">${lista.length ? 'Outra planilha' : 'Arquivo do Excel'} (caminho completo)<input name="arquivo" style="width:100%" required placeholder="C:\\Users\\...\\boletos.xlsx"></label>
      <label>A partir de<input type="month" name="desde" required value="${esc(mesIso(mesDe()))}"></label>
      <button class="primario">Trazer pagos</button></form></details></section>`;
}

function janelaBoleto(b, d) {   // b vazio = conta nova; b.purchase_id sem id = boleto de uma nota que veio sem parcela
  const daNota = b.id && b.origem === 'nota';
  modal.innerHTML = `<div class="entre"><h2 style="margin:0">${b.id ? 'Editar boleto' : 'Lançar conta'}</h2><button onclick="modal.close()">Fechar ✕</button></div>
    <form class="eqmodal" id="blform" autocomplete="off">
      <label>Empresa<input name="empresa" required maxlength="120" value="${esc(b.empresa || '')}" ${daNota ? 'disabled' : ''} placeholder="Ex.: Copel"></label>
      ${daNota ? '' : `<label>Descrição (opcional)<input name="descricao" maxlength="120" value="${esc(b.descricao || '')}" placeholder="Ex.: luz"></label>`}
      <label>Valor (R$)<input name="valor" inputmode="decimal" required maxlength="18" value="${b.valor ? reais(b.valor) : ''}"></label>
      <label>Vencimento<input name="vencimento" type="date" required value="${esc(b.vencimento || '')}"></label>
      <div class="entre"><button class="primario">Salvar</button>${b.id ? '<button type="button" class="link eqexcluir" id="blexcluir">Tirar de A pagar</button>' : ''}</div></form>`;
  modal.showModal();
  $('#blform').onsubmit = e => {
    e.preventDefault();
    const o = {...Object.fromEntries(new FormData(e.target)), nf: b.nf || ''};
    if (b.id) o.id = b.id; else if (b.purchase_id) o.purchase_id = b.purchase_id;
    gravarBoleto('salvar', o, 'Boleto salvo.');
  };
  if (b.id) $('#blexcluir').onclick = () => { if (confirm(`Tirar ${b.empresa} · ${brl(b.valor)} da lista?`)) gravarBoleto('excluir', {id: b.id}, 'Boleto retirado.'); };
}

function janelaPagar(b, d) {
  // Vencido há mais de 7 dias: o pagamento pode ter sido na época, então a data não vem preenchida.
  const atrasado = b.vencimento && (new Date(d.hoje + 'T12:00:00') - new Date(b.vencimento + 'T12:00:00')) / 864e5 > 7;
  modal.innerHTML = `<div class="entre"><h2 style="margin:0">Pagar · ${esc(b.empresa)}</h2><button onclick="modal.close()">Fechar ✕</button></div>
    <form class="eqmodal" id="blpagar" autocomplete="off">
      ${atrasado ? `<p class="nota">Venceu em ${data(b.vencimento)}. Quando foi pago?
        <button type="button" data-dia="${d.hoje}">Hoje</button> <button type="button" data-dia="${esc(b.vencimento)}">No vencimento</button></p>` : ''}
      <label>Data do pagamento<input name="dia" type="date" required value="${atrasado ? '' : d.hoje}" max="${d.hoje}"></label>
      <label>Valor pago (R$)<input name="valor" inputmode="decimal" required maxlength="18" value="${reais(b.valor)}"></label>
      <fieldset class="hidden" id="blresto"><legend></legend>
        <label class="check"><input type="radio" name="resto" value="desconto"> Foi desconto: a conta está quitada</label>
        <label class="check"><input type="radio" name="resto" value="saldo"> Falta pagar o restante: deixar o saldo em A pagar</label></fieldset>
      <p class="nota" id="blmes"></p>
      <label class="check hidden" id="blant"><input type="checkbox" name="mes_anterior"> <span></span></label>
      <div><button class="primario">Confirmar pagamento</button></div></form>`;
  const f = $('#blpagar');
  const centavos = t => { const s = t.replace(/[^\d,.]/g, ''); return Math.round(Number(s.includes(',') ? s.replace(/\./g, '').replace(',', '.') : s) * 100); };
  const mostrar = () => {
    const pago = centavos(f.valor.value), menor = pago > 0 && pago < b.valor;
    $('#blresto').classList.toggle('hidden', !menor);
    $('#blresto legend').textContent = menor ? `Pagou ${brl(b.valor - pago)} a menos` : '';
    f.querySelectorAll('[name=resto]').forEach(x => { x.required = menor; });
    if (!f.dia.value) return;
    const [y, m] = mesDe(new Date(f.dia.value + 'T12:00:00')), dias = (new Date(f.dia.value + 'T12:00:00') - faixaMes(y, m)[0]) / 864e5;
    const virada = dias < d.dias_virada, antes = mesIso(m ? [y, m - 1] : [y - 1, 11]);
    $('#blant').classList.toggle('hidden', !virada);
    if (!virada) f.mes_anterior.checked = false;
    $('#blant span').textContent = `Ainda é do fechamento de ${nomeMes(antes)}`;
    $('#blmes').innerHTML = `Entra em <b>${nomeMes(f.mes_anterior.checked ? antes : mesIso([y, m]))}</b>.`;
  };
  f.oninput = mostrar; mostrar();
  f.querySelectorAll('[data-dia]').forEach(x => { x.onclick = () => { f.dia.value = x.dataset.dia; mostrar(); }; });
  modal.showModal();
  f.onsubmit = e => {
    e.preventDefault();
    const resto = $('#blresto').classList.contains('hidden') ? '' : f.resto.value;
    gravarBoleto('pagar', {id: b.id, dia: f.dia.value, valor: f.valor.value, mes_anterior: f.mes_anterior.checked, resto},
      resto === 'saldo' ? 'Pagamento registrado; o saldo ficou em A pagar.' : 'Pagamento registrado.');
  };
}

async function gravarBoleto(rota, dados, mensagem) {
  try {
    const r = await api('boletos/' + rota, dados);
    if (modal.open) modal.close();
    avisar(typeof mensagem === 'function' ? mensagem(r) : mensagem);
    if (S.pagina === 'boletos') await render();
    else if (S.pagina === 'lancar') await carregarConferir();
  } catch (e) { falha(e); }
}

async function paginaBoletos() {
  const mes = mesFin(), buscar = () => api('boletos?' + qs({mes}));
  let d = await buscar();
  if (d.importacao.planilha && d.importacao.pendente && !S.boletosLendo) {
    S.boletosLendo = true;
    try { if (await lerPlanilhaBoletos()) d = await buscar(); } finally { S.boletosLendo = false; }
  }
  if (S.pagina !== 'boletos' || mes !== mesFin()) return;
  const t = d.totais, n = (x, um, varios) => `${x.n} ${x.n === 1 ? um : varios}`;
  conteudo.innerHTML = `
    <div class="cards">
      <div class="card"><small>A pagar</small><strong>${brl(t.a_pagar.total)}</strong><small>${n(t.a_pagar, 'boleto', 'boletos')} em aberto</small></div>
      <div class="card"><small>Vencidos</small><strong class="${t.vencidos.n ? 'sobe' : ''}">${brl(t.vencidos.total)}</strong><small>${n(t.vencidos, 'boleto', 'boletos')}</small></div>
      <div class="card"><small>Vencem em 7 dias</small><strong>${brl(t.semana.total)}</strong><small>${n(t.semana, 'boleto', 'boletos')}</small></div>
      <div class="card"><small>Pagos em ${nomeMes(d.mes)}</small><strong>${brl(t.pagos.total)}</strong><small>${n(t.pagos, 'boleto', 'boletos')} · ${brl(t.pagos_com_nota)} de notas do programa</small></div>
    </div>
    ${avisoVencendo(d.vencendo)}
    ${d.canceladas.length ? `<div class="alerta"><b>Nota cancelada com boleto:</b><ul>${d.canceladas.map(b => `<li>${esc(b.empresa)} · ${brl(b.valor)}${b.nf ? ` · nota ${esc(b.nf)}` : ''}: ${b.situacao === 'pago' ? `já foi pago em ${data(b.pago_em)}. Fale com o fornecedor.` : 'a linha continua na planilha do financeiro. Tire de lá e não pague.'}</li>`).join('')}</ul></div>` : ''}
    ${(d.importacao.velhos || []).map(v => `<div class="alerta"><b>${v.n} ${v.n === 1 ? 'boleto da aba' : 'boletos da aba'} ${esc(v.aba)} sem marcação de pago (${brl(v.total)}) ${v.n === 1 ? 'não está' : 'não estão'} em A pagar:</b> ${v.nomes.map(esc).join(', ')}${v.n > v.nomes.length ? '…' : ''}. Confira na planilha: marque o que foi pago ou passe o que falta para a aba do mês atual.</div>`).join('')}
    ${d.sem_boleto.length ? `<section class="painel"><h2>Notas que chegaram sem boleto</h2>
      <p class="nota">Estas notas não trazem parcela e não parecem ter sido pagas à vista. Lance o boleto ou diga que não tem.</p>
      ${tabela(['Data', 'Fornecedor', '#Valor', ''], d.sem_boleto.map(x => `<tr><td>${data(x.day)}</td>
        <td><button class="link" style="text-align:left" onclick="abrir(${x.id})">${esc(x.fornecedor)}</button><br><small class="muted">nota ${esc(x.nf)}</small></td><td class="n">${brl(x.total)}</td>
        <td class="n"><button data-acao="lancar" data-id="${x.id}">Lançar boleto</button> <button class="link" data-acao="dispensar" data-id="${x.id}">Foi à vista / não tem boleto</button></td></tr>`).join(''))}</section>` : ''}
    <label style="display:block;margin-bottom:10px">Procurar por empresa ou valor
      <input type="search" id="blbusca" value="${esc(S.boletosBusca || '')}" placeholder="Ex.: copel ou 250,00"></label>
    <section class="painel" id="blabertos"><div class="entre"><h2>A pagar</h2><button id="blnovo">Lançar despesa</button></div>
      <p class="nota">Todos os boletos em aberto, pelo vencimento. Os das notas entram sozinhos; luz, internet e outras contas se lançam em Lançar despesa, escolhendo Boleto.</p>
      ${tabela(['Vencimento', 'Empresa', '#Valor', ''], d.a_pagar.map(b => linhaBoleto(b, d)).join(''), 'Nada a pagar.')}</section>
    <section class="painel" id="blpagos"><div class="entre"><div><h2>Pagos em ${nomeMes(d.mes)} · ${brl(t.pagos.total)}</h2><span class="nota">O mês é o da data do pagamento, não o do vencimento.</span></div></div>
      ${tabela(['Vencimento', 'Empresa', 'Pago em', '#Valor pago', ''], d.pagos.map(b => linhaBoleto(b, d)).join(''), 'Nenhum boleto pago neste mês.')}</section>
    ${painelPlanilhaBoletos(d.importacao)}
    ${painelPlanilhaAntiga(d.antiga)}`;
  const achar = id => [...d.a_pagar, ...d.pagos].find(b => b.id === id);
  const acoes = {
    pagar: id => janelaPagar(achar(id), d), editar: id => janelaBoleto(achar(id), d),
    desfazer: id => gravarBoleto('desfazer', {id}, 'O boleto voltou para A pagar.'),
    repetir: id => gravarBoleto('repetir', {id}, r => `Conta lançada para ${data(r.vencimento)}. Confira o valor.`),
    despesa: async id => { await abrir(achar(id).purchase_id); editar(true); },
    denovo: async id => {        // mesma conta no mês seguinte: abre o lançamento preenchido para conferir o valor
      const b = achar(id); await abrir(b.purchase_id); editar(false);
      S.edicao.day = mesSeguinte(S.compraAberta.day); S.edicao.parcelas = [{vencimento: mesSeguinte(b.vencimento)}]; render(); },
    gasto: id => { const b = achar(id); S.edicao = {day: b.pago_em || d.hoje, fornecedor: b.empresa, pagamento: 'boleto',
      parcelas: [{vencimento: b.vencimento || b.pago_em, valor: b.valor}], itens: [{nome: b.descricao || b.empresa, qtd: 1, valor: reais(b.valor).replace(',', '.')}]}; ir('lancar'); },
    lancar: id => { const x = d.sem_boleto.find(y => y.id === id); janelaBoleto({purchase_id: x.id, empresa: x.fornecedor, nf: x.nf, valor: x.total}, d); },
    levar: id => gravarBoleto('levar', {id}, 'Boleto enviado para a planilha.'),
    mesmoassim: id => { if (confirm('Conferiu que é outra conta? Será gravada uma linha nova na planilha.')) gravarBoleto('levar', {id, mesmo_assim: true}, 'Enviando para a planilha…'); },
    dispensar: id => gravarBoleto('dispensar', {purchase_id: id}, 'Aviso retirado.'),
  };
  const filtrar = () => {
    S.boletosBusca = $('#blbusca').value;
    const q = semAcento(S.boletosBusca).trim();
    conteudo.querySelectorAll('tr[data-busca]').forEach(tr => tr.classList.toggle('hidden', !tr.dataset.busca.includes(q)));
  };
  $('#blbusca').oninput = filtrar; filtrar();
  conteudo.querySelectorAll('[data-antiga]').forEach(x => { x.onclick = () => {
    const a = d.antiga[Number(x.dataset.i)];
    if (x.dataset.antiga === 'trazer') gravarBoleto('trazer', {arquivo: a.arquivo, desde: a.desde}, r => `${r.n} contas pagas trazidas (${brl(r.total)}). ${r.ligados} já eram boletos do programa.`);
    else if (confirm(`Tirar do programa as contas trazidas de ${a.arquivo}? O arquivo não muda.`)) gravarBoleto('trazer', {tirar: true, arquivo: a.arquivo}, 'Contas da planilha antiga retiradas.');
  }; });
  conteudo.querySelectorAll('[data-acao]').forEach(b => { b.onclick = () => acoes[b.dataset.acao](Number(b.dataset.id)); });
  $('#blnovo').onclick = () => { S.edicao = {pagamento: 'boleto'}; ir('lancar'); };
  $('#blantform').onsubmit = e => { e.preventDefault();
    gravarBoleto('trazer', Object.fromEntries(new FormData(e.target)), r => `${r.n} contas pagas trazidas (${brl(r.total)}). ${r.ligados} já eram boletos do programa.`); };
  const todos = $('#bltodos');
  if (todos) todos.onclick = () => { if (confirm(`Pôr ${d.importacao.fora} na planilha? Os pagos vão para a tabela de pagos e os outros ficam como pendentes.`)) gravarBoleto('levar', {todos: true}, 'Enviando para a planilha…'); };
  const ler = $('#blpla');
  if (ler) ler.onclick = async () => { if (await lerPlanilhaBoletos(ler)) manterRolagem(paginaBoletos); };
}

registrar('boletos', 'Boletos', paginaBoletos, false);
