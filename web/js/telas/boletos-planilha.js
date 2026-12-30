/* Planilha de boletos do financeiro: leitura, avisos da gravação e planilhas antigas. Os quadros ficam em Configurações
   (#cfblplanilhas); os avisos aparecem também em Boletos. lerPlanilhaBoletos() é usada por Boletos, Lucro e Configurações.
   Rotas: GET /api/boletos, POST /api/boletos/importar, levar, trazer. */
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

function alertasPlanilha(im) {   // o que pede atenção: aparece em Boletos e em Configurações
  if (!im.planilha) return '';
  return `${im.esperando ? `<div class="alerta">${im.esperando} ${im.esperando === 1 ? 'boleto esperando' : 'boletos esperando'} para ir à planilha. ${esc(im.motivo)}</div>` : ''}
    ${im.fora ? `<div class="alerta entre"><span>${im.fora} ${im.fora === 1 ? 'boleto está' : 'boletos estão'} só no programa, fora da planilha.</span><button id="bltodos">Pôr ${im.fora === 1 ? 'na planilha' : 'todos na planilha'}</button></div>` : ''}
    ${im.erro ? `<div class="alerta">${esc(im.erro)}</div>` : ''}
    ${(im.repetidos || []).map(r => `<div class="alerta entre"><span>${esc(r.texto)}</span><button data-acao="mesmoassim" data-id="${r.id}">Gravar mesmo assim</button></div>`).join('')}`;
}

function painelPlanilhaBoletos(im) {
  if (!im.planilha) return `<section class="painel"><h2>Leitura da planilha de boletos</h2>
    <p class="nota">Nenhuma planilha escolhida: preencha o quadro acima para o programa ler o que o financeiro já marcou como pago.</p></section>`;
  return `<section class="painel"><div class="entre"><h2>Leitura da planilha de boletos</h2><button id="blpla">Ler agora</button></div>
    <p class="nota"><span class="chave">${esc(im.planilha)}</span>${im.quando ? ` · lida ${esc(quando(im.quando))}` : ''}. ${im.grava ? 'Boletos novos e pagamentos feitos aqui são gravados nela; o que o financeiro marcar lá aparece aqui.' : 'A gravação está desligada: o programa só lê.'} ${im.lidos ? `${im.lidos} boletos lidos, ${im.com_nota} ligados a notas do programa.` : ''}</p>
    ${alertasPlanilha(im)}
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

function ligarAlertasPlanilha(im) {
  const todos = $('#bltodos');
  if (todos) todos.onclick = () => { if (confirm(`Pôr ${im.fora} na planilha? Os pagos vão para a tabela de pagos e os outros ficam como pendentes.`)) gravarBoleto('levar', {todos: true}, 'Enviando para a planilha…'); };
  conteudo.querySelectorAll('[data-acao=mesmoassim]').forEach(b => { b.onclick = () => {
    if (confirm('Conferiu que é outra conta? Será gravada uma linha nova na planilha.')) gravarBoleto('levar', {id: +b.dataset.id, mesmo_assim: true}, 'Enviando para a planilha…'); }; });
}

async function carregarPlanilhasBoletos() {
  const alvo = $('#cfblplanilhas'); if (!alvo) return;
  let d; try { d = await api('boletos'); } catch (e) { alvo.innerHTML = `<div class="alerta">${esc(e.message)}</div>`; return; }
  alvo.innerHTML = painelPlanilhaBoletos(d.importacao) + painelPlanilhaAntiga(d.antiga);
  ligarAlertasPlanilha(d.importacao);
  const trazidas = r => `${r.n} contas pagas trazidas (${brl(r.total)}). ${r.ligados} já eram boletos do programa.`;
  alvo.querySelectorAll('[data-antiga]').forEach(x => { x.onclick = () => {
    const a = d.antiga[Number(x.dataset.i)];
    if (x.dataset.antiga === 'trazer') gravarBoleto('trazer', {arquivo: a.arquivo, desde: a.desde}, trazidas);
    else if (confirm(`Tirar do programa as contas trazidas de ${a.arquivo}? O arquivo não muda.`)) gravarBoleto('trazer', {tirar: true, arquivo: a.arquivo}, 'Contas da planilha antiga retiradas.');
  }; });
  $('#blantform').onsubmit = e => { e.preventDefault(); gravarBoleto('trazer', Object.fromEntries(new FormData(e.target)), trazidas); };
  const lerAgora = $('#blpla');
  if (lerAgora) lerAgora.onclick = async () => { if (await lerPlanilhaBoletos(lerAgora)) manterRolagem(carregarPlanilhasBoletos); };
}
