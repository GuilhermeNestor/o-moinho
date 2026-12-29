/* Tela Lançar despesa, de cima para baixo: a caixa única "Nota fiscal ou cupom" (fila.js), o formulário (só aparece
   em "Lançar sem nota", ao conferir um cupom ou ao corrigir), a lista "Para conferir" (conferir.js) e as notas
   esperando a SEFAZ ou já lançadas (fila.js). Rascunho e leitor de código de barras ficam em leitura.js.
   Rotas: GET /api/nomes, GET /api/sugerir, POST /api/despesa, POST /api/cupom-ler, POST /api/chave,
   POST /api/importar, POST /api/importar-pasta, GET /api/fornecedor-da-conta. */

const ATALHOS = [['Aluguel','Gastos fixos'],['Energia elétrica','Gastos fixos'],['Água','Gastos fixos'],
  ['Internet','Gastos fixos'],['Contador','Gastos fixos'],['Gás','Cozinha'],['Conserto','Manutenções']];
const NO_BOLETO = ['Energia elétrica', 'Água', 'Internet', 'Contador'];   // costumam vir em boleto: já marca, dá para trocar

// ---------- Lançar despesa
async function paginaLancar() {
  const n = await api('nomes'); S.nomes = n.itens; S.fornecedores = n.fornecedores;
  const rascunho = rascunhoGuardado();
  if (S.edicao && !S.edicao.id && rascunho &&   // "Lançar à mão" de uma nota com outra despesa começada
      !confirm('Há uma despesa começada e não salva. Apagar e usar os dados desta nota?')) S.edicao = null;
  const e = S.edicao || rascunho || {}, corrigindo = !!e.id, pg = e.pagamento || '';
  const aberto = !!S.edicao || !!rascunho || !!S.formAberto;
  conteudo.innerHTML = `
  <section class="painel" id="filapainel" aria-labelledby="filatitulo"></section>
  <section class="painel ${aberto ? '' : 'hidden'}" id="formpainel" aria-labelledby="formtitulo">
    <h2 id="formtitulo">${corrigindo ? 'Corrigir lançamento' : 'Nova despesa'}</h2>
    <div class="alerta hidden" id="cupomaviso" aria-live="polite"></div>
    ${corrigindo ? `<p class="nota">Corrigindo a compra${e.fornecedor ? ` de <b>${esc(e.fornecedor)}</b>` : ''} de ${data(e.day)}. <button class="link" onclick="S.edicao=null;render()">Cancelar correção</button></p>` : ''}
    <form id="form" autocomplete="off">
      <div class="campos">
        <label>Data<input type="date" name="day" required value="${esc(e.day || hoje())}"></label>
        <label>Fornecedor ou pessoa<input name="fornecedor" list="lfor" placeholder="Ex.: Açougue do João" value="${esc(e.fornecedor || '')}"></label>
      </div>
      <div class="atalhos">Atalhos: ${ATALHOS.map(([nome, area]) => `<button type="button" tabindex="-1" onclick="atalho('${nome}','${area}')">${nome}</button>`).join('')}</div>
      <div class="cab"><span>Item</span><span>Quantidade</span><span>Unidade</span><span>Preço unit. (R$)</span><span>Valor total (R$)</span><span>Área</span><span></span></div>
      <div id="linhas"></div>
      <button type="button" onclick="linha().querySelector('input').focus()">+ Adicionar item</button>
      <fieldset class="pagto"><legend>Como vai pagar?</legend>
        <label class="check"><input type="radio" name="pagamento" value="avista" required ${pg === 'avista' ? 'checked' : ''}> À vista (dinheiro, Pix ou cartão)</label>
        <label class="check"><input type="radio" name="pagamento" value="boleto" ${pg === 'boleto' ? 'checked' : ''}> Boleto</label>
        <div id="parcelas" class="hidden"><div id="plinhas"></div>
          <button type="button" class="link" id="pmais">+ Outra parcela</button>
          <p class="nota">O boleto vai sozinho para a tela Boletos. Não precisa lançar de novo lá.</p></div></fieldset>
      <details ${e.doc || e.ref || e.notes ? 'open' : ''}><summary>Mais detalhes (opcional)</summary>
        <div class="campos">
          <label>CPF ou CNPJ do fornecedor<input name="doc" value="${esc(e.doc || '')}"></label>
          <label>Chave da NF-e, se tiver nota<input name="ref" maxlength="60" value="${esc(e.ref || '')}" placeholder="44 caracteres"></label>
          <label class="larga">Observação<textarea name="notes" rows="2" placeholder="Ex.: recibo nº 123">${esc(e.notes || '')}</textarea></label>
        </div></details>
      <div class="entre"><span>Total: <span class="total" id="total">R$ 0,00</span></span>
        <span class="acoes">${corrigindo ? '' : '<button type="button" class="link" onclick="limparFormulario()">Limpar e fechar</button>'}
          <button class="primario">${corrigindo ? 'Salvar correção' : 'Salvar despesa'}</button></span></div>
    </form>
    <datalist id="lfor">${S.fornecedores.map(f => `<option value="${esc(f)}">`).join('')}</datalist>
    <datalist id="litens">${S.nomes.map(i => `<option value="${esc(i.nome)}">${esc(i.unit)} · ${esc(i.area)}</option>`).join('')}</datalist>
  </section>
  <section class="painel ${corrigindo ? 'hidden' : ''}" id="conferirpainel" aria-labelledby="conferirtitulo"></section>
  <section class="painel ${corrigindo ? 'hidden' : ''}" id="filalistapainel" aria-label="Notas esperando a SEFAZ e já lançadas"></section>`;
  $('#form').day.dataset.padrao = hoje();
  (e.itens && e.itens.length ? e.itens : [{}]).forEach(it => {
    const el = linha(it);
    if (it.manual === false) delete el.querySelector('[name=area]').dataset.manual;   // veio do rascunho, sem escolha
  });
  (e.parcelas && e.parcelas.length ? e.parcelas : [{}]).forEach(p => {
    const el = parcela(p);
    if (p.manual === false) delete el.dataset.manual;
  });
  $('#pmais').onclick = () => { parcela({}).querySelector('input').focus(); repartir(true); };
  document.querySelectorAll('[name=pagamento]').forEach(r => { r.onchange = mostrarParcelas; });
  mostrarParcelas();
  $('#form').onsubmit = ev => { ev.preventDefault(); salvar(); };
  ['input', 'change', 'click'].forEach(t => $('#form').addEventListener(t, guardarRascunho));
  if (e.cupom) mostrarCupom(e.cupom);
  const daNota = !corrigindo && !!S.edicao;
  if (!corrigindo) S.edicao = null;          // daqui em diante é um rascunho como outro qualquer
  montarFila();   // js/telas/fila.js: caixa única (nota, cupom, XML) e as listas
  guardarRascunho();
  if (daNota) $('.linha [name=nome]').focus({preventScroll: true});
  else if (!corrigindo && !S.rolarFila) $('#entrada').focus({preventScroll: true});
}
function abrirFormulario() {      // botão "Lançar sem nota"
  S.formAberto = true;
  $('#formpainel').classList.remove('hidden');
  $('#formpainel').scrollIntoView({block: 'nearest'});
  $('#form').fornecedor.focus();
}
function rascunhoGuardado() {   // parcelas voltam em centavos, como as de uma correção
  const r = lembrado('rascunho', null);
  if (!r || !Array.isArray(r.itens)) return null;
  r.parcelas = (r.parcelas || []).map(p => ({...p, valor: Math.round(Number(p.valor || 0) * 100)}));
  return r;
}
// ---------- à vista ou boleto (uma linha por parcela)
const totalDigitado = () => [...document.querySelectorAll('.linha [name=valor]')].reduce((t, i) => t + Math.round(Number(i.value || 0) * 100), 0);
function parcela(p = {}) {
  const el = document.createElement('div'); el.className = 'acoes parcela';
  el.innerHTML = `<label>Vencimento<input type="date" name="pvenc" value="${esc(p.vencimento || '')}"></label>
    <label>Valor (R$)<input type="number" name="pvalor" step="0.01" min="0.01" value="${p.valor ? (p.valor / 100).toFixed(2) : ''}"></label>
    <button type="button" class="x" title="Tirar parcela" aria-label="Tirar parcela">✕</button>`;
  if (p.valor) el.dataset.manual = '1';
  el.querySelector('[name=pvalor]').oninput = () => { el.dataset.manual = '1'; };
  el.querySelector('.x').onclick = () => { if (document.querySelectorAll('.parcela').length > 1) { el.remove(); repartir(true); } };
  $('#plinhas').append(el); return el;
}
function repartir(tudo = false) {   // divide o total entre as parcelas; as digitadas à mão só mudam ao pôr ou tirar parcela
  const ls = [...document.querySelectorAll('.parcela')], t = totalDigitado();
  if (!ls.length || (!tudo && ls.length > 1 && ls.some(l => l.dataset.manual))) return;
  const cada = Math.floor(t / ls.length);
  ls.forEach((l, i) => { l.querySelector('[name=pvalor]').value = t ? ((i ? cada : t - cada * (ls.length - 1)) / 100).toFixed(2) : ''; delete l.dataset.manual; });
}
function mostrarParcelas() {
  const boleto = $('#form').pagamento.value === 'boleto';
  $('#parcelas').classList.toggle('hidden', !boleto);
  document.querySelectorAll('.parcela input').forEach(i => { i.required = boleto; i.disabled = !boleto; });
}
function escolherPagamento(forma) { $(`[name=pagamento][value=${forma}]`).checked = true; mostrarParcelas(); }

// Cupom de mercado já lido (conferir.js): preenche o formulário, que precisa estar livre, para conferir e salvar.
function preencherCupom(d, texto) {
  const f = $('#form');
  if (d.day) f.day.value = d.day;
  f.fornecedor.value = d.mercado || '';
  f.doc.value = d.doc || ''; f.ref.value = d.chave || '';
  f.notes.value = `Cupom NFC-e${d.numero ? ' nº ' + d.numero : ''}${d.serie ? ' série ' + d.serie : ''}`;
  f.querySelector('details').open = true;
  escolherPagamento('avista');
  $('#linhas').innerHTML = '';
  for (const i of d.itens) { const el = linha({nome: i.nome, qtd: i.qtd, unidade: i.unidade, valor: i.valor}); sugerir(el); }
  mostrarCupom({mercado: d.mercado || '', itens: d.itens.length, total: d.total, aviso: d.aviso || '', texto});
  guardarRascunho();
  f.closest('section').scrollIntoView({behavior: 'smooth'});
}
function mostrarCupom(d) {
  $('#form').dataset.cupom = JSON.stringify(d);
  const aviso = $('#cupomaviso');
  aviso.innerHTML = `<b>Cupom de ${esc(d.mercado || 'mercado')}</b>: ${Number(d.itens)} itens, ${brl(Math.round(Number(d.total) * 100))}. Confira as áreas e salve.
    ${d.texto ? '<button type="button" class="link" onclick="cupomParaDepois()">Deixar para depois</button>' : ''}
    <button type="button" class="link" onclick="limparFormulario()">Descartar</button>` +
    (d.aviso ? `<br><span class="perigo">${esc(d.aviso)}</span>` : '');
  aviso.classList.remove('hidden');
  $('#formpainel').classList.remove('hidden');
}
function linha(it = {}) {
  const el = document.createElement('div'); el.className = 'linha';
  el.innerHTML = `<input name="nome" list="litens" placeholder="Ex.: Picanha, Detergente, Conta de luz" value="${esc(it.nome || '')}">
    <input name="qtd" type="number" step="any" min="0" value="${esc(it.qtd ?? 1)}" aria-label="Quantidade">
    <select name="unidade" aria-label="Unidade">${opcoesUnidade(it.unidade)}</select>
    <input name="unit" type="number" step="any" min="0" placeholder="por un./kg" value="${esc(it.valor && it.qtd ? +(Number(it.valor) / Number(it.qtd)).toFixed(4) : '')}" aria-label="Preço unitário">
    <input name="valor" type="number" step="0.01" min="0" placeholder="0,00" value="${esc(it.valor ?? '')}" aria-label="Valor total">
    <select name="area" class="area-sel" aria-label="Área">${opcoesArea(it.area || S.pendente)}</select>
    <button type="button" class="x" title="Remover item" onclick="this.parentNode.remove();somar()">✕</button>
    <small class="dica"></small>`;
  const sel = el.querySelector('[name=area]');
  const pintar = () => sel.style.setProperty('--cor', cor(sel.value));
  if (it.area) sel.dataset.manual = '1';
  sel.onchange = () => { sel.dataset.manual = '1'; el.querySelector('.dica').textContent = ''; pintar(); };
  el.querySelector('[name=nome]').addEventListener('change', () => { sugerir(el); sugerirUnidade(el); });
  const un = el.querySelector('[name=unidade]');
  if (it.unidade) un.dataset.manual = '1';
  un.onchange = () => { un.dataset.manual = '1'; };
  el.querySelector('[name=qtd]').addEventListener('change', () => sugerirUnidade(el));
  // preço unitário x quantidade = total; digitar o total recalcula o preço unitário
  const q = el.querySelector('[name=qtd]'), pu = el.querySelector('[name=unit]'), vt = el.querySelector('[name=valor]');
  let ultimo = 'valor';
  const deUnit = () => { if (pu.value !== '' && q.value !== '') vt.value = (Number(pu.value) * Number(q.value)).toFixed(2); };
  const deTotal = () => { pu.value = vt.value !== '' && Number(q.value) > 0 ? +(Number(vt.value) / Number(q.value)).toFixed(4) : ''; };
  pu.addEventListener('input', () => { ultimo = 'unit'; deUnit(); });
  vt.addEventListener('input', () => { ultimo = 'valor'; deTotal(); });
  q.addEventListener('input', () => ultimo === 'unit' ? deUnit() : deTotal());
  el.addEventListener('input', somar);
  pintar(); $('#linhas').append(el); somar(); return el;
}
// Item novo com quantidade quebrada (0,856) costuma ser peso: sugere KG, sem passar por cima de quem escolheu.
function sugerirUnidade(el) {
  const un = el.querySelector('[name=unidade]'), qtd = Number(el.querySelector('[name=qtd]').value);
  const nome = el.querySelector('[name=nome]').value.trim().toLowerCase();
  if (un.dataset.manual || S.nomes.some(i => i.nome.toLowerCase() === nome)) return;
  un.value = qtd > 0 && !Number.isInteger(qtd) ? 'KG' : 'UN';
}
async function sugerir(el) {
  const sel = el.querySelector('[name=area]'), nome = el.querySelector('[name=nome]').value.trim(), dica = el.querySelector('.dica');
  if (!nome) return;
  const sem = t => t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
  const conhecido = S.nomes.find(i => sem(i.nome) === sem(nome));
  if (conhecido) {   // ALFACE ou alface viram o nome já cadastrado (ex.: Alface)
    el.querySelector('[name=nome]').value = conhecido.nome;
    el.querySelector('[name=unidade]').value = conhecido.unit;
  }
  if (sel.dataset.manual) return;
  try {
    const r = await api('sugerir?' + qs({nome, fornecedor: $('#form').fornecedor.value}));
    if (sel.dataset.manual) return;
    sel.value = r.area; sel.style.setProperty('--cor', cor(r.area));
    dica.textContent = r.area === S.pendente ? 'Escolha a área deste item.' : `Área sugerida: ${r.area} (${r.motivo}). Pode trocar.`;
    guardarRascunho();
  } catch {}
}
async function atalho(nome, area) {
  const vazia = [...document.querySelectorAll('.linha')].find(l => !l.querySelector('[name=nome]').value);
  const el = vazia || linha();
  el.querySelector('[name=nome]').value = nome;
  const sel = el.querySelector('[name=area]'); sel.value = area; sel.dataset.manual = '1'; sel.style.setProperty('--cor', cor(area));
  if (NO_BOLETO.includes(nome) && !$('#form').pagamento.value) escolherPagamento('boleto');
  el.querySelector('[name=valor]').focus();
  const campo = $('#form').fornecedor;
  if (!campo.value) {   // o último fornecedor usado nesta conta; sem nenhum, a pessoa digita
    try { const r = await api('fornecedor-da-conta?' + qs({nome})); if (!campo.value) campo.value = r.fornecedor; } catch {}
    if (!campo.value) campo.focus();
  }
  guardarRascunho();
}
function somar() {
  let t = 0; document.querySelectorAll('.linha [name=valor]').forEach(i => t += Math.round(Number(i.value || 0) * 100));
  $('#total').textContent = brl(t);
  if ($('#plinhas')) repartir();
}
async function salvar(confirmar = false) {
  const f = $('#form'), o = Object.fromEntries(new FormData(f));
  o.itens = [...document.querySelectorAll('.linha')].map(l => ({nome: l.querySelector('[name=nome]').value,
    qtd: l.querySelector('[name=qtd]').value, unidade: l.querySelector('[name=unidade]').value, valor: l.querySelector('[name=valor]').value, area: l.querySelector('[name=area]').value,
    sugerida: !l.querySelector('[name=area]').dataset.manual}));
  if (o.itens.some(i => i.nome.trim() && i.area === S.pendente) && !confirmar &&
      !confirm('Há item sem área escolhida. Salvar assim mesmo? (dá para escolher depois na tela Itens)')) return;
  delete o.pvenc; delete o.pvalor;
  if (o.pagamento === 'boleto') o.parcelas = [...document.querySelectorAll('.parcela')].map(l => ({vencimento: l.querySelector('[name=pvenc]').value, valor: l.querySelector('[name=pvalor]').value}));
  if (S.edicao?.id) o.id = S.edicao.id;
  if (confirmar) o.confirmar = true;
  try {
    const r = await api('despesa', o);
    const corrigia = !!S.edicao?.id, eraCupom = cupomAberto();
    if (eraCupom) S.formAberto = false;
    esquecerFormulario();
    avisar(corrigia ? 'Correção salva.' : 'Despesa salva. Pode lançar a próxima.');
    if (corrigia) { ir('compras'); abrir(r.id); } else {
      await render();
      scrollTo(0, 0);                                  // a caixa fica à vista, pronta para a próxima leitura
      if (eraCupom) emOrdem(proximoCupom);
    }
  } catch (e) {
    if (e.dados?.duplicado) { if (confirm(e.message + '\n\nSalvar mesmo assim?')) salvar(true); return; }
    falha(e);
  }
}
// Resposta da SEFAZ já baixada (não gasta consulta): usa a chave que está na caixa.
async function usarBaixada(btn) {
  const info = $('#entradainfo');
  btn.disabled = true;
  try {
    const key = (await api('identificar', {texto: $('#entrada').value})).chaves[0];
    if (!key) { info.textContent = 'Cole na caixa a chave da nota (44 números).'; return; }
    const r = await api('chave', {key, recuperar: true});
    if (r.purchase) { info.textContent = 'Nota lançada com os itens. Confira as áreas.'; return abrir(r.purchase.id); }
    const resumo = (r.documents || []).find(d => d.kind === 'resumo');
    info.textContent = 'A nota completa ainda não veio. ';
    if (resumo) {
      const f = $('#form');
      if (!f.fornecedor.value) f.fornecedor.value = resumo.supplier || '';
      if (resumo.day) f.day.value = resumo.day;
      f.ref.value = key; f.querySelector('details').open = true;
      guardarRascunho();
      info.textContent += `Veio só o resumo (${resumo.supplier}, ${brl(resumo.total)}). Preenchi fornecedor e data no formulário: lance os itens à mão ou importe o XML quando tiver.`;
    } else info.textContent += 'Importe o XML do fornecedor ou lance à mão.';
  } catch (e) { info.textContent = e.message; }
  finally { btn.disabled = false; }
}
async function importarPasta(btn) {
  btn.disabled = true;
  try { const r = await api('importar-pasta', {}); $('#entradainfo').textContent = Object.keys(r).length ? resumoImportacao(r) : 'Nenhum XML novo na pasta do coletor.'; }
  catch (e) { falha(e); } finally { btn.disabled = false; }
}
function resumoImportacao(c) {
  const nomes = {completa: 'notas lançadas', duplicado: 'já importadas antes', resumo: 'só resumo (sem itens)', cancelamento: 'cancelamentos',
    evento: 'eventos', 'completa duplicada': 'já lançadas'};
  return Object.entries(c).map(([k, v]) => `${v} ${nomes[k] || k}`).join(' · ') + '. Todas ficam guardadas na aba Notas.';
}

registrar('lancar', 'Lançar despesa', paginaLancar, false);
