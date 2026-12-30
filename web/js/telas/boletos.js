/* Tela Boletos: o que falta pagar, o que foi pago no mês da empresa (pela data do pagamento), notas que
   chegaram sem boleto, com calendário pelo vencimento.
   O pagamento se anota no quadro da direita, para um ou vários boletos, e dá para desfazer logo em seguida.
   Leitura da planilha e planilhas antigas: boletos-planilha.js. Usa os estilos e ajudantes de vendas.js e lucro.js.
   Rotas: GET /api/boletos, /api/boletos/fornecedor; POST /api/boletos/salvar, pagar, pagar-varios, desfazer,
   desfazer-varios, excluir, repetir, dispensar, levar. */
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

function janelaBoleto(b, d) {   // b vazio = conta nova; b.purchase_id sem id = boleto de uma nota que veio sem parcela
  const daNota = b.id && b.origem === 'nota';
  modal.innerHTML = `<div class="entre"><h2 style="margin:0">${b.id ? 'Editar boleto' : 'Lançar conta'}</h2><button onclick="modal.close()">Fechar ✕</button></div>
    <form class="eqmodal" id="blform" autocomplete="off">
      <label>Empresa<input name="empresa" required maxlength="120" value="${esc(b.empresa || '')}" ${daNota ? 'disabled' : ''} placeholder="Ex.: Copel"></label>
      ${daNota ? '' : `<label>Descrição (opcional)<input name="descricao" maxlength="120" value="${esc(b.descricao || '')}" placeholder="Ex.: luz"></label>`}
      <label>Valor (R$)<input name="valor" inputmode="decimal" required maxlength="18" value="${b.valor ? reais(b.valor) : ''}"></label>
      <label>Vencimento<input name="vencimento" type="date" required value="${esc(b.vencimento || '')}"></label>
      <div class="entre"><button class="primario">Salvar</button>${b.id ? '<button type="button" class="link eqexcluir" id="blexcluir">Tirar de Falta pagar</button>' : ''}</div></form>`;
  modal.showModal();
  $('#blform').onsubmit = e => {
    e.preventDefault();
    const o = {...Object.fromEntries(new FormData(e.target)), nf: b.nf || ''};
    if (b.id) o.id = b.id; else if (b.purchase_id) o.purchase_id = b.purchase_id;
    gravarBoleto('salvar', o, 'Boleto salvo.');
  };
  if (b.id) $('#blexcluir').onclick = () => { if (confirm(`Tirar ${b.empresa} · ${brl(b.valor)} da lista?`)) gravarBoleto('excluir', {id: b.id}, 'Boleto retirado.'); };
}

async function gravarBoleto(rota, dados, mensagem) {
  try {
    const r = await api('boletos/' + rota, dados);
    if (modal.open) modal.close();
    avisar(typeof mensagem === 'function' ? mensagem(r) : mensagem);
    if (S.pagina === 'boletos') await render();
    else if (S.pagina === 'lancar') await carregarConferir();
    else if (S.pagina === 'configuracoes') await carregarPlanilhasBoletos();
  } catch (e) { falha(e); }
}

// ---------- a tela: calendário pelo vencimento, lista do que falta pagar e o quadro de detalhe à direita
const BL_ATUALIZA = 10000;                 // confere sozinha se algo mudou (ex.: o financeiro marcou na planilha)
const semTraco = t => String(t || '').replace(/[-\s]+$/, '');
const blQtd = n => `${n} ${n === 1 ? 'boleto' : 'boletos'}`;
const blSoma = l => somaDe(l, b => b.situacao === 'pago' ? b.valor_pago : b.valor);
const diasEntre = (a, b) => Math.round((new Date(a + 'T12:00:00') - new Date(b + 'T12:00:00')) / 864e5);
const blMarcados = () => (S.blMarcados ||= new Set());
const blSel = d => S.blSel?.mes === d.mes ? S.blSel.chave : '';
const blAlvo = (d, chave) => `data-bl="${esc(chave)}" ${blSel(d) === chave && !blMarcados().size ? 'aria-pressed="true"' : ''}`;
const blVencido = (b, d) => !!b.vencimento && b.vencimento < d.hoje;
const BL_DESFAZER = 180000;                // quanto tempo a faixa verde com "Desfazer" fica na tela
// Linha que só se muda na planilha do financeiro.
const daPlanilhaBl = (b, d) => (b.origem === 'planilha' && b.pago_por === 'antiga') ||
  (!!d.importacao.planilha && (b.origem === 'planilha' || (b.pago_por === 'planilha' && !d.importacao.grava)));
const buscaBl = b => esc(semAcento(`${b.empresa} ${b.nf} ${reais(b.situacao === 'pago' ? b.valor_pago : b.valor)} ${brl(b.situacao === 'pago' ? b.valor_pago : b.valor)}`));

function quandoVence(b, d) {
  if (!b.vencimento) return 'sem vencimento';
  const n = diasEntre(b.vencimento, d.hoje);
  return n < 0 ? `venceu há ${-n} ${n === -1 ? 'dia' : 'dias'}` : n === 0 ? 'vence hoje' : n === 1 ? 'vence amanhã'
    : n < 7 ? 'vence ' + DIA_SEMANA[diaDaSemana(b.vencimento)].toLowerCase() : `vence em ${n} dias`;
}
function proximaSegunda(hoje) { let s = outroDia(hoje, 1); while (diaDaSemana(s) !== 1) s = outroDia(s, 1); return s; }
const maiuscula = t => t.charAt(0).toUpperCase() + t.slice(1);
const nomesBl = l => { const n = [...new Set(l.map(b => semTraco(b.empresa)))]; return n.slice(0, 3).map(esc).join(', ') + (n.length > 3 ? ` e mais ${n.length - 3}` : ''); };
const fornecedoresBl = l => { const g = new Map(); l.forEach(b => g.set(b.empresa, (g.get(b.empresa) || 0) + blSoma([b]))); return [...g].sort((a, b) => b[1] - a[1]); };

function topoBoletos(d) {
  const passado = d.mes < d.mes_atual, nomeM = nomeDoMes(d.mes).toLowerCase(), aberto = d.a_pagar, vencidos = aberto.filter(b => blVencido(b, d));
  const depois = aberto.filter(b => b.vencimento && !blVencido(b, d)), dia1 = depois[0]?.vencimento, lote = depois.filter(b => b.vencimento === dia1);
  const segunda = proximaSegunda(d.hoje), separar = aberto.filter(b => b.vencimento && b.vencimento <= segunda), ultimo = [...aberto].reverse().find(b => b.vencimento)?.vencimento;
  const heroi = (classe, titulo, selo, valor, frase) => `<button type="button" class="painel lheroi ${classe}" ${blAlvo(d, '')}><span class="entre"><span>${titulo}</span><span class="lselo ${classe === 'ganho' ? '' : 'falta'}">${selo}</span></span><strong>${valor}</strong><span>${frase}</span></button>`;
  const cartao = (atributo, nome, valor, nota, classe = '') => `<button type="button" class="painel lcartao" ${atributo}><small>${nome}</small><strong class="${classe}">${valor}</strong><small>${nota}</small></button>`;
  const h = passado ? heroi('ganho', `Pago em ${nomeM}`, 'Mês encerrado', reaisInteiros(blSoma(d.pagos)), blQtd(d.pagos.length))
    : vencidos.length ? heroi('perda', '! Vencido', 'Resolver primeiro', reaisInteiros(blSoma(vencidos)), `${blQtd(vencidos.length)}: ${nomesBl(vencidos)}`)
      : lote.length ? heroi(d.vencendo.length ? 'perto' : 'ganho', `${d.vencendo.length ? maiuscula(quandoVence(lote[0], d)) + ', ' + diaMes(dia1) : 'Próximo vencimento, ' + DIA_SEMANA[diaDaSemana(dia1)].toLowerCase() + ' ' + diaMes(dia1)}`, '✓ Nada vencido', reaisInteiros(blSoma(lote)), `${blQtd(lote.length)}: ${nomesBl(lote)}`)
        : heroi('ganho', 'Tudo em dia', '✓ Nada vencido', aberto.length ? reaisInteiros(blSoma(aberto)) : 'Nada a pagar', aberto.length ? `${blQtd(aberto.length)} sem vencimento` : 'Nenhum boleto em aberto');
  const forn = fornecedoresBl(d.pagos);
  return `<div class="ltopo">${h}
    ${passado ? cartao(forn[0] ? blAlvo(d, 'forn|' + forn[0][0]) : 'disabled', 'Maior fornecedor', forn[0] ? reaisInteiros(forn[0][1]) : '—', forn[0] ? esc(semTraco(forn[0][0])) : 'nenhum pagamento')
    : cartao(blAlvo(d, 'separar'), `Separar até segunda, ${diaMes(segunda)}`, reaisInteiros(blSoma(separar)), blQtd(separar.length))}
    ${cartao(passado ? 'data-blatual' : 'data-blrolar="blabertos"', passado ? 'Falta pagar hoje' : 'Falta pagar no total', reaisInteiros(blSoma(aberto)), !aberto.length ? 'nenhum em aberto' : passado && vencidos.length ? `<b class="perigo">${vencidos.length} ${vencidos.length === 1 ? 'vencido' : 'vencidos'}</b>` : blQtd(aberto.length) + (ultimo ? `, até ${diaMes(ultimo)}` : ''))}
    ${passado ? cartao('data-blrolar="blquem"', 'Fornecedores pagos', forn.length, 'ver para quem foi') : cartao('data-blrolar="blpagos"', `Pago em ${nomeM}`, reaisInteiros(blSoma(d.pagos)), d.pagos.length ? blQtd(d.pagos.length) : 'nenhum ainda', 'lverde')}</div>`;
}

function calendarioBoletos(d) {
  const futuro = d.mes > d.mes_atual, vence = {}, quitado = {};
  d.a_pagar.forEach(b => { if (b.vencimento) (vence[b.vencimento] ||= []).push(b); });
  d.quitados.forEach(b => { (quitado[b.vencimento] ||= []).push(b); });
  const dias = Object.keys(vence).sort(), ultimo = dias[dias.length - 1] || '', pesado = dias.length > 2 ? blSoma(d.a_pagar.filter(b => b.vencimento)) / dias.length * 1.5 : Infinity;
  const limite = outroDia(d.fim, 62), ate = d.mes === d.mes_atual && ultimo > d.fim ? (x => outroDia(x, (7 - diaDaSemana(x)) % 7))(ultimo < limite ? ultimo : limite) : d.fim;
  let cel = '<span></span>'.repeat((diaDaSemana(d.inicio) + 6) % 7);
  for (let s = d.inicio; s <= ate; s = outroDia(s, 1)) {
    if (s === outroDia(d.fim, 1)) cel += `<div class="blvira"><span>Daqui em diante é o mês de ${nomeDoMes(mesDoDia(s)).toLowerCase()}</span><b>${reaisInteiros(blSoma(d.a_pagar.filter(b => b.vencimento > d.fim)))} já lançados</b></div>` + '<span></span>'.repeat((diaDaSemana(s) + 6) % 7);
    const a = vence[s], q = quitado[s], v = a ? blSoma(a) : 0, hojeE = s === d.hoje, classe = a ? s < d.hoje ? 'atraso' : v >= pesado ? 'pesado' : 'vai' : q ? 'quitado' : '';
    const alto = `<small>${s.slice(8)}${hojeE ? ' · HOJE' : ''}${classe === 'atraso' ? ' !' : classe === 'pesado' ? ' ▲' : ''}${a && q ? ` · ✓${q.length}` : ''}</small>`;
    cel += a || q ? `<button type="button" class="ldia ${classe} ${hojeE ? 'hoje' : ''}" ${blAlvo(d, 'dia|' + s)} aria-label="${diaMes(s)}: ${a ? `${classe === 'atraso' ? 'vencido' : 'vence'} ${brl(v)}` : ''}${a && q ? ', ' : ''}${q ? `pago ${brl(blSoma(q))}` : ''}">${alto}<strong>${a ? milhar(v) : '✓ ' + milhar(blSoma(q))}</strong></button>`
      : `<div class="ldia ${hojeE ? 'hoje' : ''}">${alto}</div>`;
  }
  return `<section class="painel blcal"><div class="entre vcab"><h2>Vencimentos</h2><span class="nota bllegenda"><span><i class="vai"></i>vence</span><span><i class="pesado"></i>▲ dia pesado</span><span><i class="atraso"></i>! vencido</span><span><i class="quitado"></i>✓ pago</span></span></div>
    <div class="lcal">${ORDEM_SEMANA.map(w => `<b>${SEMANA[w]}</b>`).join('')}${cel}</div>${futuro ? '<p class="nota">Só o que já foi lançado. Notas novas vão aumentar.</p>' : ''}</section>`;
}

function linhaAberto(b, d) {
  const lePlanilha = daPlanilhaBl(b, d), marcado = blMarcados().has(b.id), detalhe = [quandoVence(b, d), b.nf && 'nota ' + b.nf, b.saldo && 'saldo do que foi pago a menos', lePlanilha && 'só na planilha',
    d.importacao.grava && !lePlanilha && b.envio && b.envio !== 'ok' && 'esperando para ir à planilha'].filter(Boolean).join(' · ');
  return `<div class="bllinha ${marcado ? 'marcado' : ''}" data-busca="${buscaBl(b)}"><input type="checkbox" data-marca="${b.id}" ${marcado ? 'checked' : ''} ${lePlanilha ? 'disabled title="Esta conta se paga na planilha do financeiro"' : ''} aria-label="Marcar ${esc(b.empresa)}, ${brl(b.valor)}">
    <small>${b.vencimento ? `${diaMes(b.vencimento)} · ${SEMANA[diaDaSemana(b.vencimento)]}` : '—'}</small><button type="button" class="blnome" ${blAlvo(d, 'aberto|' + b.id)}>${esc(semTraco(b.empresa))}<small class="${blVencido(b, d) ? 'perigo' : ''}">${esc(detalhe)}</small></button>
    <b>${brl(b.valor)}</b><button type="button" data-bl="aberto|${b.id}">${lePlanilha ? 'Ver' : 'Paguei'}</button></div>`;
}

function abertosBoletos(d) {
  const segunda = proximaSegunda(d.hoje), fim = outroDia(segunda, 7), l = d.a_pagar, com = l.filter(b => b.vencimento && !blVencido(b, d));
  const grupos = [['Vencidos', l.filter(b => blVencido(b, d)), 'perigo'], [`Até segunda, ${diaMes(segunda)}`, com.filter(b => b.vencimento <= segunda)],
    [`De ${diaMes(outroDia(segunda, 1))} a ${diaMes(fim)}`, com.filter(b => b.vencimento > segunda && b.vencimento <= fim)], ['Depois', com.filter(b => b.vencimento > fim)], ['Sem vencimento', l.filter(b => !b.vencimento)]].filter(g => g[1].length);
  return `<section class="painel" id="blabertos"><div class="entre vcab"><h2>Falta pagar · ${reaisInteiros(blSoma(l))}</h2><span class="nota">Marque vários para anotar de uma vez</span></div>
    ${grupos.map(([nome, lista, classe]) => `<div class="blgrupo"><div class="entre bltit ${classe || ''}"><span>${nome}</span><span>${brl(blSoma(lista))}</span></div>${lista.map(b => linhaAberto(b, d)).join('')}</div>`).join('') || '<p class="nota">✓ Nada a pagar.</p>'}</section>`;
}

function semBoletoPainel(d) {
  if (!d.sem_boleto.length) return '';
  return `<section class="painel" id="blsem"><div class="entre vcab"><h2>Notas que chegaram sem boleto</h2><span class="nota">${reaisInteiros(somaDe(d.sem_boleto, x => x.total))} fora da conta de cima</span></div>
    ${d.sem_boleto.map(x => `<div class="bllinha simples" data-busca="${esc(semAcento(`${x.fornecedor} ${x.nf} ${reais(x.total)} ${brl(x.total)}`))}"><small>${diaMes(x.day)}</small><button type="button" class="blnome" ${blAlvo(d, 'nota|' + x.id)}>${esc(semTraco(x.fornecedor))}<small>nota ${esc(x.nf)}</small></button><b>${brl(x.total)}</b><button type="button" data-bl="nota|${x.id}">Resolver</button></div>`).join('')}</section>`;
}

function quemBoletos(d) {
  const passado = d.mes < d.mes_atual || !d.a_pagar.length, g = fornecedoresBl(passado ? d.pagos : d.a_pagar), resto = g.slice(8);
  if (!g.length) return '';
  return `<section class="painel" id="blquem"><div class="entre vcab"><h2>${passado ? 'Para quem foi' : 'Para quem falta pagar'}</h2><span class="nota">Clique para ver o histórico</span></div>
    ${g.slice(0, 8).map(([n, v]) => `<button type="button" class="llinha" ${blAlvo(d, 'forn|' + n)}><span>${esc(semTraco(n))}</span>${barraLucro(v, g[0][1], 'sai')}<b>${reaisInteiros(v)}</b></button>`).join('')}
    ${resto.length ? `<div class="entre bltit"><span>Outros ${resto.length}</span><span>${reaisInteiros(somaDe(resto, x => x[1]))}</span></div>` : ''}</section>`;
}

function pagosBoletos(d) {
  return `<section class="painel" id="blpagos"><div class="entre vcab"><h2>Pagos em ${nomeDoMes(d.mes).toLowerCase()} · ${reaisInteiros(blSoma(d.pagos))}</h2><span class="nota">Pela data do pagamento, não do vencimento</span></div>
    ${d.pagos.length ? `<div class="blrola">${d.pagos.map(b => `<div class="bllinha pago" data-busca="${buscaBl(b)}"><small>${b.vencimento ? 'venc. ' + diaMes(b.vencimento) : ''}</small><button type="button" class="blnome" ${blAlvo(d, 'pago|' + b.id)}>${esc(semTraco(b.empresa))}<small>✓ pago em ${diaMes(b.pago_em)}${b.nf ? ' · nota ' + esc(b.nf) : ''}</small></button><b>${brl(b.valor_pago)}</b></div>`).join('')}</div>` : '<p class="nota">Nenhum pagamento ainda.</p>'}</section>`;
}

// Formulário de pagamento no quadro da direita, para um boleto ou para vários (valor cheio de cada um).
function formPagarBl(lista, d) {
  const um = lista.length === 1 && !blMarcados().size, b = lista[0], velho = lista.some(x => x.vencimento && diasEntre(d.hoje, x.vencimento) > 7);   // pode ter sido pago na época: a data não vem pronta
  return `<form id="blpagar" autocomplete="off">
    ${velho ? `<p class="nota">Venceu faz mais de 7 dias. Quando foi pago? <button type="button" data-dia="${d.hoje}">Hoje</button>${um ? ` <button type="button" data-dia="${esc(b.vencimento)}">No vencimento</button>` : ''}</p>` : ''}
    <label>Pago em<input name="dia" type="date" required value="${velho ? '' : d.hoje}" max="${d.hoje}"></label>
    ${um ? `<label>Valor pago (R$)<input name="valor" inputmode="decimal" required maxlength="18" value="${reais(b.valor)}"></label>
      <fieldset class="hidden" id="blresto"><legend></legend>
        <label class="check"><input type="radio" name="resto" value="desconto"> Foi desconto: a conta está quitada</label>
        <label class="check"><input type="radio" name="resto" value="saldo"> Falta pagar o restante: deixar o saldo a pagar</label></fieldset>` : ''}
    <label class="check hidden" id="blant"><input type="checkbox" name="mes_anterior"> <span></span></label>
    <p class="nota" id="blmes"></p>
    <button class="primario bllargo">${um ? 'Confirmar pagamento' : `Sim, marcar ${lista.length === 1 ? 'este' : 'estes ' + lista.length} como ${lista.length === 1 ? 'pago' : 'pagos'}`}</button></form>`;
}

function ligarPagarBl(lista, d) {
  const f = $('#blpagar'); if (!f) return;
  const um = !!f.valor, b = lista[0];
  const centavos = t => { const s = t.replace(/[^\d,.]/g, ''); return Math.round(Number(s.includes(',') ? s.replace(/\./g, '').replace(',', '.') : s) * 100); };
  const mostrar = () => {
    if (um) {
      const pago = centavos(f.valor.value), menor = pago > 0 && pago < b.valor;
      $('#blresto').classList.toggle('hidden', !menor);
      $('#blresto legend').textContent = menor ? `Pagou ${brl(b.valor - pago)} a menos` : '';
      f.querySelectorAll('[name=resto]').forEach(x => { x.required = menor; });
    }
    if (!f.dia.value) { $('#blmes').textContent = ''; return; }
    const quandoFoi = new Date(f.dia.value + 'T12:00:00'), [y, m] = mesDe(quandoFoi), dias = (quandoFoi - faixaMes(y, m)[0]) / 864e5;
    const virada = dias < d.dias_virada, antes = mesIso(m ? [y, m - 1] : [y - 1, 11]);
    $('#blant').classList.toggle('hidden', !virada);
    if (!virada) f.mes_anterior.checked = false;
    $('#blant span').textContent = `Ainda é do fechamento de ${nomeMes(antes)}`;
    $('#blmes').innerHTML = `Entra em <b>${nomeMes(f.mes_anterior.checked ? antes : mesIso([y, m]))}</b>.`;
  };
  f.oninput = () => { S.blDigitando = true; mostrar(); }; mostrar();
  f.querySelectorAll('[data-dia]').forEach(x => { x.onclick = () => { f.dia.value = x.dataset.dia; S.blDigitando = true; mostrar(); }; });
  f.onsubmit = async e => {
    e.preventDefault();
    const botao = f.querySelector('.primario'), dia = f.dia.value, mes_anterior = f.mes_anterior.checked;
    const resto = um && !$('#blresto').classList.contains('hidden') ? f.resto.value : '';
    botao.disabled = true;
    try {
      if (um) await api('boletos/pagar', {id: b.id, dia, valor: f.valor.value, mes_anterior, resto});
      else await api('boletos/pagar-varios', {ids: lista.map(x => x.id), dia, mes_anterior});
      S.blFeito = {hora: Date.now(), ids: lista.map(x => x.id), total: um ? centavos(f.valor.value) : blSoma(lista), saldo: resto === 'saldo'};
      blMarcados().clear(); S.blSel = null; S.blDigitando = false;
      await render();
    } catch (x) { falha(x); botao.disabled = false; }
  };
}

const linhaDetBl = (b, d, nome = semTraco(b.empresa)) => `<div class="entre lpago"><span><button type="button" class="link" data-bl="aberto|${b.id}">${esc(nome)}</button><small class="${blVencido(b, d) ? 'perigo' : ''}">${quandoVence(b, d)}</small></span><b>${brl(b.valor)}</b></div>`;
const historicoBl = (empresa, d, fora) => {
  const l = d.a_pagar.filter(b => b.empresa === empresa && b.id !== fora);
  return (l.length ? `<div class="entre bltit"><span>${fora ? 'Também falta pagar' : 'Falta pagar'}</span><span>${brl(blSoma(l))}</span></div>${l.map(b => linhaDetBl(b, d, b.vencimento ? 'venc. ' + diaMes(b.vencimento) : 'sem vencimento')).join('')}` : '') + `<div id="blhist" data-empresa="${esc(empresa)}"></div>`;
};
const marcarTodosBl = (l, d) => { const pode = l.filter(b => !daPlanilhaBl(b, d)); return pode.length > 1 ? `<button type="button" class="bllargo" data-marcar="${pode.map(b => b.id)}">Marcar os ${pode.length} como pagos</button>` : ''; };

function detalheBoletos(d) {
  const quadro = (titulo, valor, nota, corpo, voltar = 'Voltar') => `<section class="painel ldet"><div class="entre"><h2>${titulo}</h2>${voltar ? `<button type="button" class="link" data-bl="">${voltar}</button>` : ''}</div>${valor == null ? '' : `<strong class="vvalor">${brl(valor)}</strong>`}<p class="nota">${nota}</p>${corpo}</section>`;
  const marcados = d.a_pagar.filter(b => blMarcados().has(b.id));
  if (marcados.length) {
    const iguais = marcados.filter(b => b.parecido);
    return quadro('Conferir antes de anotar', blSoma(marcados), marcados.length === 1 ? '1 boleto, pelo valor cheio' : `${marcados.length} boletos, cada um pelo valor cheio`, marcados.map(b => `<div class="entre lpago"><span>${esc(semTraco(b.empresa))}<small class="${blVencido(b, d) ? 'perigo' : ''}">${quandoVence(b, d)}</small></span><b>${brl(b.valor)}</b></div>`).join('') +
      (iguais.length ? `<div class="alerta">${iguais.map(b => `${esc(semTraco(b.empresa))} já teve ${brl(b.valor)} pago em ${diaMes(b.parecido)}`).join('; ')}. Confira se não é em dobro.</div>` : '') + formPagarBl(marcados, d), 'Desmarcar');
  }
  const [tipo, ...partes] = blSel(d).split('|'), qual = partes.join('|');
  if (tipo === 'aberto' || tipo === 'pago') {
    const b = [...d.a_pagar, ...d.pagos, ...d.quitados].find(x => x.id === +qual && (tipo === 'pago') === (x.situacao === 'pago'));
    if (b) return quadro(esc(semTraco(b.empresa)), blSoma([b]), detalheTextoBl(b, d), acoesBl(b, d) + historicoBl(b.empresa, d, b.id));
  }
  if (tipo === 'dia') {
    const l = d.a_pagar.filter(b => b.vencimento === qual), q = d.quitados.filter(b => b.vencimento === qual);
    if (l.length || q.length) return quadro(`${DIA_SEMANA[diaDaSemana(qual)]}, ${diaMes(qual)}`, l.length ? blSoma(l) : blSoma(q), l.length ? `${blQtd(l.length)} ${blVencido(l[0], d) ? 'sem pagamento anotado' : 'para pagar'}` : `${blQtd(q.length)} ${q.length === 1 ? 'pago' : 'pagos'}`,
      l.map(b => linhaDetBl(b, d)).join('') + marcarTodosBl(l, d) + (q.length ? (l.length ? '<div class="entre bltit"><span>Já pagos deste vencimento</span></div>' : '') + q.map(b => `<div class="entre lpago"><span><button type="button" class="link" data-bl="pago|${b.id}">${esc(semTraco(b.empresa))}</button><small>✓ pago em ${diaMes(b.pago_em)}</small></span><b>${brl(b.valor_pago)}</b></div>`).join('') : ''));
  }
  if (tipo === 'forn') return quadro(esc(semTraco(qual)), null, '', historicoBl(qual, d));
  if (tipo === 'nota') {
    const x = d.sem_boleto.find(y => y.id === +qual);
    if (x) return quadro(esc(semTraco(x.fornecedor)), x.total, `Nota ${esc(x.nf)}, de ${diaMes(x.day)}. Chegou sem boleto. Lance o boleto ou diga que não tem.`, `<button type="button" class="primario bllargo" data-acao="lancar" data-id="${x.id}">Lançar boleto</button><button type="button" class="bllargo" data-acao="dispensar" data-id="${x.id}">Foi à vista / não tem boleto</button><button type="button" class="link" data-acao="nota" data-id="${x.id}">Ver a nota</button>`);
  }
  if (tipo === 'separar') {
    const s = proximaSegunda(d.hoje), l = d.a_pagar.filter(b => b.vencimento && b.vencimento <= s);
    return quadro(`Separar até segunda, ${diaMes(s)}`, blSoma(l), 'Tudo o que vence até lá, com os vencidos.', l.map(b => linhaDetBl(b, d)).join(''));
  }
  if (d.mes < d.mes_atual) return quadro('Mês encerrado', null, 'Clique em um dia, um fornecedor ou um pagamento para ver os detalhes.', d.a_pagar.length ? `<div class="alerta">Hoje faltam pagar ${brl(blSoma(d.a_pagar))}. <button type="button" class="link" data-blatual>Ver o mês atual</button></div>` : '', '');
  const vencidos = d.a_pagar.filter(b => blVencido(b, d)), prox = d.a_pagar.filter(b => b.vencimento && !blVencido(b, d)), lote = vencidos.length ? vencidos : prox.filter(b => b.vencimento === prox[0].vencimento);
  if (!lote.length) return quadro('✓ Tudo em dia', null, 'Nenhum boleto com vencimento para pagar.', '', '');
  return quadro(vencidos.length ? 'Vencidos: resolver primeiro' : d.vencendo.length ? 'Pagar agora' : 'Próximo a vencer', null, vencidos.length ? 'Confira se já não foram pagos.' : `${maiuscula(quandoVence(lote[0], d))}, ${diaMes(lote[0].vencimento)}`,
    lote.map(b => linhaDetBl(b, d)).join('') + marcarTodosBl(lote, d) + '<p class="nota">Nada é pago pelo banco aqui. O programa só anota o que você pagou e atualiza a planilha e o lucro.</p>', '');
}

function detalheTextoBl(b, d) {
  const pago = b.situacao === 'pago', extra = [b.descricao, b.nf && 'nota ' + b.nf, b.parcela && 'parcela ' + (/^\d+$/.test(b.parcela) ? +b.parcela : b.parcela), b.saldo && 'saldo do que foi pago a menos',
    d.importacao.grava && b.origem !== 'planilha' && (b.envio && b.envio !== 'ok' ? 'esperando para ir à planilha' : b.aba && 'na planilha: ' + b.aba), b.nota_status && b.nota_status !== 'active' && 'compra fora dos gastos'].filter(Boolean).map(esc).join(' · ');
  const venc = b.vencimento ? diaMes(b.vencimento) : 'não informado';
  return `${pago ? `✓ Pago em ${data(b.pago_em)}, conta em ${nomeMes(b.mes)}. Vencimento ${venc}.${b.valor_pago !== b.valor ? ` Na nota: ${brl(b.valor)}.` : ''}` : `<b class="${blVencido(b, d) ? 'perigo' : ''}">${maiuscula(quandoVence(b, d))}</b>${b.vencimento ? ', ' + data(b.vencimento) : ''}.`}${extra ? '<br>' + extra : ''}`;
}

function acoesBl(b, d) {
  const lePlanilha = daPlanilhaBl(b, d), pago = b.situacao === 'pago', botao = (acao, texto) => `<button type="button" data-acao="${acao}" data-id="${b.id}">${texto}</button>`, lista = [];
  if (lePlanilha) {
    if (b.origem === 'planilha' && b.pago_por !== 'antiga') lista.push(botao('gasto', 'Pôr nos gastos'));
  } else if (pago) lista.push(botao('desfazer', 'Desfazer pagamento'));
  else {
    lista.push(botao(daDespesa(b) ? 'despesa' : 'editar', 'Editar'));
    if (d.importacao.grava && !b.aba && (!b.envio || b.envio === 'ok')) lista.push(botao('levar', 'Pôr na planilha'));
  }
  if (b.origem === 'manual' && (daDespesa(b) || !b.purchase_id)) lista.push(botao(daDespesa(b) ? 'denovo' : 'repetir', 'Repetir no próximo mês'));
  if (b.purchase_id) lista.push(botao('compra', daDespesa(b) ? 'Ver a despesa' : 'Ver a nota'));
  return (lePlanilha ? `<div class="alerta">Esta conta vem ${b.pago_por === 'antiga' ? 'de uma planilha antiga' : 'da planilha do financeiro'}: altere nela e o programa atualiza sozinho.</div>`
    : !pago ? (b.parecido ? `<div class="alerta">Já há ${brl(b.valor)} pago a este fornecedor em ${diaMes(b.parecido)}. Confira se não é o mesmo.</div>` : '') + formPagarBl([b], d) : '') + `<div class="acoes blacoes">${lista.join('')}</div>`;
}

async function carregarHistoricoBl() {
  const alvo = $('#blhist'); if (!alvo) return;
  try {
    const h = await api('boletos/fornecedor?' + qs({empresa: alvo.dataset.empresa}));
    alvo.innerHTML = h.n ? `<div class="entre bltit"><span>Já pagos desde ${esc(nomeMes(mesDoDia(h.desde)).toLowerCase())} (${h.n})</span><span>${brl(h.total)}</span></div>${h.pagos.map(p => `<div class="entre lpago"><span>${p.vencimento ? 'venc. ' + diaMes(p.vencimento) : 'sem vencimento'}<small>✓ pago em ${diaMes(p.pago_em)}</small></span><b>${brl(p.valor)}</b></div>`).join('')}${h.n > h.pagos.length ? `<p class="nota">Mostrando os ${h.pagos.length} mais recentes.</p>` : ''}` : '<p class="nota">Nenhum pagamento anterior.</p>';
  } catch (e) { alvo.innerHTML = `<p class="nota">${esc(e.message)}</p>`; }
}

function avisosBoletos(d) {
  return (d.canceladas.length ? `<div class="alerta"><b>Nota cancelada com boleto:</b><ul>${d.canceladas.map(b => `<li>${esc(b.empresa)} · ${brl(b.valor)}${b.nf ? ` · nota ${esc(b.nf)}` : ''}: ${b.situacao === 'pago' ? `já foi pago em ${data(b.pago_em)}. Fale com o fornecedor.` : 'a linha continua na planilha do financeiro. Tire de lá e não pague.'}</li>`).join('')}</ul></div>` : '') +
    (d.importacao.velhos || []).map(v => `<div class="alerta"><b>${v.n} ${v.n === 1 ? 'boleto da aba' : 'boletos da aba'} ${esc(v.aba)} sem marcação de pago (${brl(v.total)}) ${v.n === 1 ? 'não está' : 'não estão'} em Falta pagar:</b> ${v.nomes.map(esc).join(', ')}${v.n > v.nomes.length ? '…' : ''}. Confira na planilha: marque o que foi pago ou passe o que falta para a aba do mês atual.</div>`).join('') +
    alertasPlanilha(d.importacao) + (d.antiga.some(a => a.mudou) ? '<div class="alerta entre"><span>Uma planilha antiga mudou depois da última leitura.</span><button type="button" data-blconfig>Abrir</button></div>' : '');
}

function acoesTelaBl(d) {
  const achar = id => [...d.a_pagar, ...d.pagos, ...d.quitados].find(b => b.id === id);
  return {
    editar: id => janelaBoleto(achar(id), d), compra: id => abrir(achar(id).purchase_id), nota: id => abrir(id),
    desfazer: id => { S.blSel = null; S.blFeito = null; gravarBoleto('desfazer', {id}, 'O boleto voltou para Falta pagar.'); },
    repetir: id => gravarBoleto('repetir', {id}, r => `Conta lançada para ${data(r.vencimento)}. Confira o valor.`),
    despesa: async id => { await abrir(achar(id).purchase_id); editar(true); },
    denovo: async id => {        // mesma conta no mês seguinte: abre o lançamento preenchido para conferir o valor
      const b = achar(id); await abrir(b.purchase_id); editar(false);
      S.edicao.day = mesSeguinte(S.compraAberta.day); S.edicao.parcelas = [{vencimento: mesSeguinte(b.vencimento)}]; render(); },
    gasto: id => { const b = achar(id); S.edicao = {day: b.pago_em || d.hoje, fornecedor: b.empresa, pagamento: 'boleto',
      parcelas: [{vencimento: b.vencimento || b.pago_em, valor: b.valor}], itens: [{nome: b.descricao || b.empresa, qtd: 1, valor: reais(b.valor).replace(',', '.')}]}; ir('lancar'); },
    lancar: id => { const x = d.sem_boleto.find(y => y.id === id); janelaBoleto({purchase_id: x.id, empresa: x.fornecedor, nf: x.nf, valor: x.total}, d); },
    levar: id => gravarBoleto('levar', {id}, 'Boleto enviado para a planilha.'),
    dispensar: id => gravarBoleto('dispensar', {purchase_id: id}, 'Aviso retirado.'),
  };
}

function desenharBoletos(d, y = scrollY) {
  const im = d.importacao, feito = S.blFeito && Date.now() - S.blFeito.hora < BL_DESFAZER ? S.blFeito : null, foco = document.activeElement?.dataset?.bl, rolado = $('.blrola')?.scrollTop || 0;
  const abertos = new Set(d.a_pagar.map(b => b.id));
  blMarcados().forEach(i => { if (!abertos.has(i)) blMarcados().delete(i); });
  S.blDigitando = false;
  conteudo.innerHTML = `
    <div class="entre blbarra"><span class="lvivo">${im.planilha ? `<i></i>Planilha do financeiro${im.quando ? (q => q.startsWith(data(d.hoje)) ? ' lida às ' + q.slice(11) : ' lida em ' + q)(esc(quando(im.quando))) : ''} <button class="link" id="blpla">Ler agora</button>` : 'Sem planilha do financeiro. <button class="link" data-blconfig>Escolher</button>'}</span>
      <span class="acoes"><input type="search" id="blbusca" aria-label="Procurar por empresa, nota ou valor" value="${esc(S.boletosBusca || '')}" placeholder="Procurar empresa ou valor"><button class="primario" id="blnovo">+ Lançar despesa</button></span></div>
    ${feito ? `<div class="blfeito entre" role="status"><span>✓ ${feito.ids.length === 1 ? '1 boleto anotado como pago' : `${feito.ids.length} boletos anotados como pagos`}: ${brl(feito.total)}${feito.saldo ? '. O restante ficou em Falta pagar' : ''}</span><button type="button" id="bldesfazer">Desfazer</button></div>` : ''}
    ${avisosBoletos(d)}${topoBoletos(d)}
    <div class="lduas"><div class="lcol">${calendarioBoletos(d)}${d.mes < d.mes_atual ? '' : abertosBoletos(d)}${semBoletoPainel(d)}${quemBoletos(d)}${pagosBoletos(d)}</div>${detalheBoletos(d)}</div>${blMarcados().size ? `<button type="button" class="primario blfixo" id="blconferir">Conferir ${blQtd(blMarcados().size)}</button>` : ''}`;
  const redesenhar = mostrarDetalhe => { desenharBoletos(d); if (mostrarDetalhe && matchMedia('(max-width:1080px)').matches) $('.ldet').scrollIntoView({block: 'nearest'}); };
  const ligar = (alvo, f) => conteudo.querySelectorAll(alvo).forEach(b => { b.onclick = () => f(b); });
  ligar('[data-bl]', b => { const chave = b.dataset.bl; blMarcados().clear(); S.blSel = !chave || blSel(d) === chave ? null : {mes: d.mes, chave}; redesenhar(true); });
  conteudo.querySelectorAll('[data-marca]').forEach(x => { x.onchange = () => { const i = +x.dataset.marca; if (x.checked) blMarcados().add(i); else blMarcados().delete(i); S.blSel = null; redesenhar(); $(`[data-marca="${i}"]`)?.focus({preventScroll: true}); }; });
  ligar('[data-marcar]', b => { b.dataset.marcar.split(',').forEach(i => blMarcados().add(+i)); S.blSel = null; redesenhar(true); });
  ligar('[data-blrolar]', b => $('#' + b.dataset.blrolar)?.scrollIntoView({behavior: 'smooth', block: 'start'}));
  ligar('[data-blatual]', () => { const [a, m] = d.mes_atual.split('-').map(Number); trocarMesFin(a, m - 1); });
  ligar('[data-blconfig]', () => ir('configuracoes', {verPlanilhas: true}));
  const acoes = acoesTelaBl(d);
  ligar('[data-acao]', b => acoes[b.dataset.acao]?.(Number(b.dataset.id)));
  ligarAlertasPlanilha(im);
  if (blMarcados().size) $('#blconferir').onclick = () => $('.ldet').scrollIntoView({block: 'start'});
  if (feito) setTimeout(() => { if (S.blFeito === feito) $('.blfeito')?.remove(); }, BL_DESFAZER - (Date.now() - feito.hora));
  if (feito) $('#bldesfazer').onclick = async e => {
    e.target.disabled = true;
    try { await api('boletos/desfazer-varios', {ids: feito.ids}); S.blFeito = null; S.blSel = null; avisar('Desfeito: voltou para Falta pagar.'); await render(); } catch (x) { falha(x); e.target.disabled = false; }
  };
  const marcados = d.a_pagar.filter(b => blMarcados().has(b.id)), [tipo, id] = blSel(d).split('|');
  ligarPagarBl(marcados.length ? marcados : tipo === 'aberto' ? d.a_pagar.filter(b => b.id === +id) : [], d);
  carregarHistoricoBl();
  const filtrar = () => {
    S.boletosBusca = $('#blbusca').value;
    const q = semAcento(S.boletosBusca).trim();
    conteudo.querySelectorAll('[data-busca]').forEach(x => x.classList.toggle('hidden', !x.dataset.busca.includes(q)));
    conteudo.querySelectorAll('.blgrupo').forEach(g => g.classList.toggle('hidden', !g.querySelector('[data-busca]:not(.hidden)')));
  };
  $('#blbusca').oninput = filtrar; filtrar();
  $('#blnovo').onclick = () => { S.edicao = {pagamento: 'boleto'}; ir('lancar'); };
  const ler = $('#blpla');
  if (ler) ler.onclick = async () => { if (await lerPlanilhaBoletos(ler)) render(); };
  if ($('.blrola')) $('.blrola').scrollTop = rolado;
  if (foco != null) [...conteudo.querySelectorAll('[data-bl]')].find(b => b.dataset.bl === foco)?.focus({preventScroll: true});
  scrollTo(0, y);
}

async function buscarBoletos(mes) {        // relê a planilha que mudou antes de mostrar
  const buscar = () => api('boletos?' + qs({mes}));
  let d = await buscar();
  if (d.importacao.planilha && d.importacao.pendente && !S.boletosLendo && Date.now() - (S.boletosRelido || 0) > 60000) {
    S.boletosLendo = true; S.boletosRelido = Date.now();
    try { if (await lerPlanilhaBoletos()) d = await buscar(); } finally { S.boletosLendo = false; }
  }
  return d;
}

async function paginaBoletos() {
  clearTimeout(S.blRelogio);
  const mes = mesFin(), d = await buscarBoletos(mes);
  if (S.pagina !== 'boletos' || mes !== mesFin()) return;
  if (S.blMes !== mes) { blMarcados().clear(); S.blMes = mes; }
  let texto = JSON.stringify(d);
  S.blDados = d;
  desenharBoletos(d);
  const seguir = () => { clearTimeout(S.blRelogio); S.blRelogio = setTimeout(async () => {
    if (S.pagina !== 'boletos' || mes !== mesFin()) return;
    const ocupado = () => document.hidden || modal.open || blMarcados().size || S.blDigitando || document.activeElement?.id === 'blbusca';   // não atrapalha quem está no meio de algo
    try {
      if (!ocupado()) {
        const novo = await buscarBoletos(mes), t = JSON.stringify(novo);
        if (S.pagina === 'boletos' && mes === mesFin() && t !== texto && !ocupado()) { texto = t; S.blDados = novo; desenharBoletos(novo); }
      }
    } catch { /* programa fechando ou ocupado: tenta de novo daqui a pouco */ }
    if (S.pagina === 'boletos' && mes === mesFin()) seguir();
  }, BL_ATUALIZA); };
  seguir();
}
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && S.pagina === 'boletos' && !modal.open && S.blDados && (S.blSel || blMarcados().size)) { S.blSel = null; blMarcados().clear(); desenharBoletos(S.blDados); }
});

registrar('boletos', 'Boletos', paginaBoletos, false);
