/* Tela Lançar despesa: formulário manual, leitura de cupom (NFC-e), busca de NF-e por chave, importação de XML
   e o painel "Fila de consultas" (js/telas/fila.js).
   Rotas: GET /api/nomes, GET /api/sugerir, POST /api/despesa, POST /api/cupom-ler, POST /api/chave,
   POST /api/importar, POST /api/importar-pasta. */

const ATALHOS = [['Aluguel','Gastos fixos'],['Energia elétrica','Gastos fixos'],['Água','Gastos fixos'],
  ['Internet','Gastos fixos'],['Contador','Gastos fixos'],['Gás','Cozinha'],['Conserto','Manutenções']];
const NO_BOLETO = ['Energia elétrica', 'Água', 'Internet', 'Contador'];   // costumam vir em boleto: já marca, dá para trocar

// ---------- Lançar despesa
async function paginaLancar() {
  const n = await api('nomes'); S.nomes = n.itens; S.fornecedores = n.fornecedores;
  const e = S.edicao || {}, corrigindo = !!e.id, pg = e.pagamento || '';
  conteudo.innerHTML = `
  <section class="painel">
    <h2>${corrigindo ? 'Corrigir lançamento' : 'Nova despesa'}</h2>
    ${corrigindo ? `<p class="nota">Corrigindo a compra${e.fornecedor ? ` de <b>${esc(e.fornecedor)}</b>` : ''} de ${data(e.day)}. <button class="link" onclick="S.edicao=null;render()">Cancelar correção</button></p>` : ''}
    <form id="form" autocomplete="off">
      <div class="campos">
        <label>Data<input type="date" name="day" required value="${esc(e.day || hoje())}"></label>
        <label>Fornecedor ou pessoa<input name="fornecedor" list="lfor" placeholder="Ex.: Açougue do João" value="${esc(e.fornecedor || '')}"></label>
      </div>
      <div class="atalhos">Atalhos: ${ATALHOS.map(([nome, area]) => `<button type="button" onclick="atalho('${nome}','${area}')">${nome}</button>`).join('')}</div>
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
        <button class="primario">${corrigindo ? 'Salvar correção' : 'Salvar despesa'}</button></div>
    </form>
    <datalist id="lfor">${S.fornecedores.map(f => `<option value="${esc(f)}">`).join('')}</datalist>
    <datalist id="litens">${S.nomes.map(i => `<option value="${esc(i.nome)}">${esc(i.unit)} · ${esc(i.area)}</option>`).join('')}</datalist>
  </section>
  ${corrigindo ? '' : `<section class="painel">
    <h2>Cupom de mercado (NFC-e)</h2>
    <p class="nota">Para a notinha do mercado, com ou sem CPF na nota. Leia o <b>QR code</b> do cupom com a câmera do celular, copie o link
      (fazenda.pr.gov.br/nfce/qrcode?p=…) e cole abaixo. Os itens entram no formulário acima para você conferir.
      Se o programa não conseguir abrir o link, abra no navegador, aperte <b>Ctrl+A</b> e <b>Ctrl+C</b> e cole o texto da página aqui.
      O programa só lê a página pública do cupom: não registra nada na SEFAZ e não vincula nada ao seu CNPJ.</p>
    <textarea id="cupomtxt" rows="3" style="width:100%" placeholder="Cole aqui o link do QR code (ou o texto da página do cupom)"></textarea>
    <div class="acoes" style="margin-top:8px"><input type="file" id="cupomarq" accept=".html,.htm,.txt">
      <button class="primario" onclick="lerCupom(this)">Ler cupom</button></div>
    <p class="nota" id="cupominfo"></p>
  </section>
  <section class="painel">
    <h2>Tenho a nota fiscal (NF-e)</h2>
    <p class="nota">Com a chave de acesso ou o arquivo XML, os itens entram sozinhos e já com a área sugerida.</p>
    <div class="acoes">
      <input id="chave" placeholder="Chave de acesso (44 caracteres do DANFE)" inputmode="text"
        oninput="this.value=this.value.toUpperCase().replace(/[^0-9A-Z]/g,'');$('#chaveinfo').textContent=this.value.length+' de 44'">
      <button class="primario" onclick="buscarChave(this)">Buscar nota</button>
    </div>
    <label class="check" style="margin-top:10px"><input type="checkbox" id="combinado"> Se não estiver aqui, pode pesquisar na SEFAZ (combinado com o RMS)</label>
    <p class="nota" id="chaveinfo">Primeiro o programa procura nas notas já guardadas. Só pesquisa na SEFAZ se a opção acima estiver marcada.</p>
    <button class="link" onclick="buscarChave(this,true)">Usar a última resposta da SEFAZ já baixada</button>
    <hr style="border:0;border-top:1px solid var(--linha);margin:16px 0">
    <p class="nota">Ou importe arquivos XML (do RMS, do contador ou do fornecedor):</p>
    <div class="acoes"><input type="file" id="xmls" accept=".xml" multiple><button onclick="importarXML(this)">Importar XML</button>
      <button onclick="importarPasta(this)">Importar do coletor SEFAZ</button></div>
    <p class="nota" id="impinfo"></p>
    <p class="nota">O programa só <b>pesquisa</b> notas: não emite, não cancela e não manifesta. A SEFAZ só entrega a nota completa (com os itens)
      depois que o RMS ou o contador fizer a “ciência da operação”. Antes disso vem só um resumo, sem itens.</p>
  </section>
  <section class="painel" id="filapainel" aria-labelledby="filatitulo"></section>`}`;
  (e.itens && e.itens.length ? e.itens : [{}]).forEach(linha);
  (e.parcelas && e.parcelas.length ? e.parcelas : [{}]).forEach(parcela);
  $('#pmais').onclick = () => { parcela({}).querySelector('input').focus(); repartir(true); };
  document.querySelectorAll('[name=pagamento]').forEach(r => { r.onchange = mostrarParcelas; });
  mostrarParcelas();
  $('#form').onsubmit = ev => { ev.preventDefault(); salvar(); };
  if (!corrigindo) {
    montarFila();   // js/telas/fila.js
    if (S.rolarFila) { S.rolarFila = false; $('#filapainel').scrollIntoView({block: 'start'}); }
  } else pararFila();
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

async function lerCupom(btn) {
  const info = $('#cupominfo'); info.textContent = '';
  try {
    btn.disabled = true;
    const arq = $('#cupomarq').files[0];
    const texto = arq ? await arq.text() : $('#cupomtxt').value;
    const d = await api('cupom-ler', {texto});
    if (d.existente && !confirm('Este cupom já foi lançado antes (mesma chave). Ler de novo mesmo assim? Para salvar, será preciso apagar ou abrir o lançamento existente.')) return;
    const f = $('#form');
    if (d.day) f.day.value = d.day;
    f.fornecedor.value = d.mercado || '';
    f.doc.value = d.doc || ''; f.ref.value = d.chave || '';
    f.notes.value = `Cupom NFC-e${d.numero ? ' nº ' + d.numero : ''}${d.serie ? ' série ' + d.serie : ''}`;
    f.querySelector('details').open = true;
    escolherPagamento('avista');
    $('#linhas').innerHTML = '';
    for (const i of d.itens) { const el = linha({nome: i.nome, qtd: i.qtd, unidade: i.unidade, valor: i.valor}); sugerir(el); }
    info.innerHTML = `${d.itens.length} itens de <b>${esc(d.mercado || 'mercado')}</b>, total ${brl(Math.round(Number(d.total) * 100))}. Confira as áreas no formulário acima e salve.` +
      (d.aviso ? `<br><span class="perigo">${esc(d.aviso)}</span>` : '');
    $('#form').scrollIntoView({behavior: 'smooth'});
  } catch (e) { info.innerHTML = `<span class="perigo">${esc(e.message)}</span>`; }
  finally { btn.disabled = false; }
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
  el.querySelector('[name=nome]').addEventListener('change', () => sugerir(el));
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
  } catch {}
}
function atalho(nome, area) {
  const vazia = [...document.querySelectorAll('.linha')].find(l => !l.querySelector('[name=nome]').value);
  const el = vazia || linha();
  el.querySelector('[name=nome]').value = nome;
  const sel = el.querySelector('[name=area]'); sel.value = area; sel.dataset.manual = '1'; sel.style.setProperty('--cor', cor(area));
  if (NO_BOLETO.includes(nome) && !$('#form').pagamento.value) escolherPagamento('boleto');
  el.querySelector('[name=valor]').focus();
}
function somar() {
  let t = 0; document.querySelectorAll('.linha [name=valor]').forEach(i => t += Math.round(Number(i.value || 0) * 100));
  $('#total').textContent = brl(t);
  if ($('#plinhas')) repartir();
}
async function salvar(confirmar = false) {
  const f = $('#form'), o = Object.fromEntries(new FormData(f));
  o.itens = [...document.querySelectorAll('.linha')].map(l => ({nome: l.querySelector('[name=nome]').value,
    qtd: l.querySelector('[name=qtd]').value, unidade: l.querySelector('[name=unidade]').value, valor: l.querySelector('[name=valor]').value, area: l.querySelector('[name=area]').value}));
  if (o.itens.some(i => i.nome.trim() && i.area === S.pendente) && !confirmar &&
      !confirm('Há item sem área escolhida. Salvar assim mesmo? (dá para escolher depois na tela Itens)')) return;
  delete o.pvenc; delete o.pvalor;
  if (o.pagamento === 'boleto') o.parcelas = [...document.querySelectorAll('.parcela')].map(l => ({vencimento: l.querySelector('[name=pvenc]').value, valor: l.querySelector('[name=pvalor]').value}));
  if (S.edicao?.id) o.id = S.edicao.id;
  if (confirmar) o.confirmar = true;
  try {
    const r = await api('despesa', o);
    const corrigia = !!S.edicao?.id; S.edicao = null;
    avisar(corrigia ? 'Correção salva.' : 'Despesa salva. Pode lançar a próxima.');
    if (corrigia) { ir('compras'); abrir(r.id); } else render();
  } catch (e) {
    if (e.dados?.duplicado) { if (confirm(e.message + '\n\nSalvar mesmo assim?')) salvar(true); return; }
    falha(e);
  }
}
async function buscarChave(btn, recuperar = false) {
  const campo = $('#chave'), info = $('#chaveinfo'), key = campo.value;
  if (key.length !== 44) { info.textContent = 'A chave tem 44 caracteres. Faltam ' + (44 - key.length) + '.'; return; }
  btn.disabled = true;
  try {
    info.textContent = 'Procurando nas notas já guardadas…';
    let r = await api('chave', {key});
    if (r.purchase) { info.textContent = 'Essa nota já está lançada. Abrindo…'; return abrir(r.purchase.id); }
    if (!recuperar && !$('#combinado').checked) {
      info.textContent = 'Essa nota ainda não está aqui. Para pesquisar na SEFAZ, marque a opção acima e clique em Buscar nota de novo.'; return; }
    info.textContent = recuperar ? 'Lendo a resposta já baixada (sem acessar a SEFAZ)…' : 'Pesquisando na SEFAZ com o certificado…';
    r = await api('chave', recuperar ? {key, recuperar: true} : {key, consultar: true, combinado: true});
    if (r.purchase) { info.textContent = 'Nota encontrada e lançada com os itens. Confira as áreas.'; return abrir(r.purchase.id); }
    const resumo = r.documents.find(d => d.kind === 'resumo');
    info.textContent = `SEFAZ: ${r.status || ''} ${r.reason || ''}. A nota completa não veio. `;
    if (resumo) {
      const f = $('#form');
      if (!f.fornecedor.value) f.fornecedor.value = resumo.supplier || '';
      if (resumo.day) f.day.value = resumo.day;
      f.ref.value = key; f.querySelector('details').open = true;
      info.textContent += `Veio só o resumo (${resumo.supplier}, ${brl(resumo.total)}). Preenchi fornecedor e data acima: lance os itens à mão ou importe o XML quando tiver.`;
    } else info.textContent += 'Importe o XML do fornecedor ou lance à mão.';
  } catch (e) { info.textContent = e.message; }
  finally { btn.disabled = false; }
}
async function importarXML(btn) {
  const arquivos = [...$('#xmls').files]; if (!arquivos.length) return avisar('Escolha um ou mais arquivos XML.', true);
  btn.disabled = true; const cont = {};
  for (let i = 0; i < arquivos.length; i++) {
    $('#impinfo').textContent = `Importando ${i + 1} de ${arquivos.length}…`;
    try {
      const r = await api('importar', {data: await blobB64(arquivos[i])}); cont[r.resultado] = (cont[r.resultado] || 0) + 1;
    } catch (e) { const k = 'erro: ' + e.message; cont[k] = (cont[k] || 0) + 1; }
  }
  btn.disabled = false; $('#impinfo').textContent = resumoImportacao(cont);
}
async function importarPasta(btn) {
  btn.disabled = true;
  try { const r = await api('importar-pasta', {}); $('#impinfo').textContent = Object.keys(r).length ? resumoImportacao(r) : 'Nenhum XML novo na pasta do coletor.'; }
  catch (e) { falha(e); } finally { btn.disabled = false; }
}
function resumoImportacao(c) {
  const nomes = {completa: 'notas lançadas', duplicado: 'já importadas antes', resumo: 'só resumo (sem itens)', cancelamento: 'cancelamentos',
    evento: 'eventos', 'completa duplicada': 'já lançadas'};
  return Object.entries(c).map(([k, v]) => `${v} ${nomes[k] || k}`).join(' · ') + '. Todas ficam guardadas na aba Notas.';
}

registrar('lancar', 'Lançar despesa', paginaLancar, false);
