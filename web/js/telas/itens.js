/* Tela Itens: cadastro de itens com filtros por área e subgrupo, edição, junção de duplicados, histórico
   de preços e o botão "Corrigir separação" (formulário em js/separacao.js).
   As regras aprendidas de área e subgrupo agora ficam em Configurações (js/telas/configuracoes.js).
   Rotas: GET /api/itens, POST /api/item, POST /api/juntar, GET /api/historico,
   POST /api/regra-area, POST /api/regra-sub. */

// ---------- Itens
let pedidoItens = 0, atrasoItens;
async function paginaItens() {
  clearTimeout(atrasoItens);
  // A estrutura da tela fica no index.html (<template id="tpl-itens">); aqui só preenchemos os filtros.
  conteudo.innerHTML = $('#tpl-itens').innerHTML;
  $('#ibusca').value = S.ibusca;
  $('#iarea').insertAdjacentHTML('beforeend', opcoesArea(S.iArea));
  $('#isub').classList.toggle('hidden', !S.subgrupos[S.iArea]);
  $('#isub').insertAdjacentHTML('beforeend', `<option value="-" ${S.iSub === '-' ? 'selected' : ''}>Sem subgrupo</option>` +
    (S.subgrupos[S.iArea] || []).map(x => `<option ${x === S.iSub ? 'selected' : ''}>${esc(x)}</option>`).join(''));
  $('#ibusca').oninput = e => {
    S.pg = 0; S.ibusca = e.target.value;
    pedidoItens++;
    clearTimeout(atrasoItens);
    atrasoItens = setTimeout(listaItens, 250);
  };
  $('#iarea').onchange = e => { S.pg = 0; S.iArea = e.target.value; S.iSub = ''; paginaItens(); };
  $('#isub').onchange = e => { S.pg = 0; S.iSub = e.target.value; listaItens(); };
  $('#ilimpar').onclick = () => {
    S.pg = 0; S.ibusca = S.iArea = S.iSub = ''; paginaItens();

  };
  await listaItens();
}
function perguntarRegra(nome, area, termo, depois) {
  modal.innerHTML = `<div class="entre"><h2 style="margin:0">Aprender esta correção?</h2><button id="rgnao">Agora não</button></div>
    <p class="nota" style="margin-top:10px">Você mudou <b>${esc(nome)}</b> para <b>${esc(area)}</b>. Quer que, nas próximas notas, todo item cuja descrição tenha a palavra abaixo vá para <b>${esc(area)}</b>, de qualquer marca?</p>
    <form id="frg" class="campos">
      <label class="larga">Palavra ou expressão<input name="termo" required minlength="2" maxlength="60" value="${esc(termo)}"></label>
      <label class="check larga"><input type="checkbox" name="existentes" checked> Também arrumar os itens já cadastrados com essa palavra (menos os que você mesmo definiu)</label>
      <div class="acoes"><button class="primario">Aprender</button></div></form>`;
  $('#rgnao').onclick = () => depois ? depois() : modal.close();
  $('#frg').onsubmit = async e => {
    e.preventDefault(); const f = e.target;
    try {
      const r = await api('regra-area', {termo: f.termo.value, area, existentes: f.existentes.checked});
      modal.close(); avisar(`Aprendido: "${r.termo}" → ${area}. ${r.atualizados} ${r.atualizados === 1 ? 'item atualizado' : 'itens atualizados'}.`);
      if (depois) depois(); else if (S.pagina === 'itens') { listaItens(); }
    } catch (x) { falha(x); }
  };
  modal.showModal();
}
async function listaItens() {
  clearTimeout(atrasoItens);
  const alvo = $('#ilista'), pedido = ++pedidoItens;
  if (!alvo || S.pagina !== 'itens') return;
  let itens;
  try {
    itens = await api('itens?' + qs({...periodo(), q: S.ibusca, area: S.iArea, sub: S.iSub}));
  } catch(e) {
    if (alvo.isConnected && pedido === pedidoItens) alvo.innerHTML = `<p class="perigo">${esc(e.message)}</p>`;
    return;
  }
  if (!alvo.isConnected || pedido !== pedidoItens) return;
  S.itens = itens;
  exibirItens(S.pg);
}
function exibirItens(pagina) {
  const alvo = $('#ilista'), total = S.itens.length, tamanho = 100;
  const paginas = Math.max(1, Math.ceil(total / tamanho));
  S.pg = Math.max(0, Math.min(pagina, paginas - 1));
  const itens = S.itens.slice(S.pg * tamanho, (S.pg + 1) * tamanho);
  alvo.innerHTML = `<div class="entre" style="margin-bottom:10px">
    <span class="nota">${num(total)} ${total===1?'item':'itens'}</span>
    ${paginas > 1 ? `<div class="acoes"><button onclick="exibirItens(S.pg-1)" ${S.pg===0?'disabled':''}>Anterior</button>
      <small>Página ${S.pg+1} de ${paginas}</small>
      <button onclick="exibirItens(S.pg+1)" ${S.pg+1===paginas?'disabled':''}>Próxima</button></div>` : ''}
    </div>` + tabela(['Item', '#Quantidade', '#Valor', 'Área', 'Subgrupo', ''], itens.map(i => `<tr>
    <td>${esc(i.name)}<br><small class="muted">área ${esc(i.origem_texto)}</small>${i.variacao > 10 ? `<br><small class="sobe">▲ última compra ${String(i.variacao).replace('.', ',')}% mais cara</small>` : i.variacao < -10 ? `<br><small class="desce">▼ última compra ${String(-i.variacao).replace('.', ',')}% mais barata</small>` : ''}</td>
    <td class="n">${i.qtd ? num(i.qtd) + ' ' + esc(i.unit) : '—'}</td><td class="n">${i.total ? brl(i.total) : '—'}</td>
    <td><select class="area-sel" style="--cor:${cor(i.area)}" onchange="mudarArea(${i.id},this)">${opcoesArea(i.area)}</select></td>
    <td>${S.subgrupos[i.area] ? `<select onchange="mudarSub(${i.id},this)" aria-label="Subgrupo">${opcoesSub(i.area, i.sub)}</select>` : '<small class="muted">—</small>'}</td>
    <td class="acoes"><button onclick="editarItem(${i.id})">Editar</button><button onclick="precos(${i.id})">Preços</button>
      <button onclick="corrigirSeparacao(${i.id}, listaItens)" title="Corrigir produto, tipo, marca e tamanho usados na comparação de preços">Corrigir separação</button></td></tr>`).join(''),
    S.iArea === S.pendente && !S.ibusca ? 'Todos os itens já têm área.' : 'Nenhum item encontrado com estes filtros.');
}
async function mudarSub(id, sel) {
  const item = S.itens.find(x => x.id === id), sub = sel.value;
  sel.disabled = true;
  try {
    const r = await api('item', {id, sub});
    avisar('Subgrupo salvo.');
    await listaItens();
    if (r.termo_sub && item) perguntarRegraSub(item.name, item.area, sub, r.termo_sub);
  } catch (e) { if (item) sel.value = item.sub; falha(e); }
  finally { sel.disabled = false; }
}
function perguntarRegraSub(nome, area, sub, termo, depois) {
  modal.innerHTML = `<div class="entre"><h2 style="margin:0">Aprender este subgrupo?</h2><button id="rsnao">Agora não</button></div>
    <p class="nota" style="margin-top:10px">Você colocou <b>${esc(nome)}</b> em <b>${esc(sub)}</b> (${esc(area)}). Quer que, nas próximas notas, todo item de ${esc(area)} com a palavra abaixo vá para <b>${esc(sub)}</b>, de qualquer marca?</p>
    <form id="frs" class="campos">
      <label class="larga">Palavra ou expressão<input name="termo" required minlength="2" maxlength="60" value="${esc(termo)}"></label>
      <label class="check larga"><input type="checkbox" name="existentes" checked> Também arrumar os itens já cadastrados com essa palavra (menos os que você mesmo definiu)</label>
      <div class="acoes"><button class="primario">Aprender</button></div></form>`;
  $('#rsnao').onclick = () => depois ? depois() : modal.close();
  $('#frs').onsubmit = async e => {
    e.preventDefault(); const f = e.target;
    try {
      const r = await api('regra-sub', {termo: f.termo.value, area, sub, existentes: f.existentes.checked});
      modal.close(); avisar(`Aprendido: "${r.termo}" → ${sub}. ${r.atualizados} ${r.atualizados === 1 ? 'item atualizado' : 'itens atualizados'}.`);
      if (depois) depois(); else if (S.pagina === 'itens') { listaItens(); }
    } catch (x) { falha(x); }
  };
  modal.showModal();
}
async function mudarArea(id, sel) {
  const item = S.itens.find(x => x.id === id), area = sel.value;
  sel.disabled = true;
  try {
    const r = await api('item', {id, area});
    avisar('Área salva.');
    if (item) item.area = area;
    if (r.termo) { await listaItens(); perguntarRegra(item ? item.name : 'O item', area, r.termo); return; }
    if (sel.isConnected) {
      const posicao = $('#ilista .tabela')?.scrollTop || 0;
      await listaItens();
      const tabelaAtual = $('#ilista .tabela');
      if (tabelaAtual) tabelaAtual.scrollTop = posicao;
    }
  } catch (e) {
    if (item) sel.value = item.area;
    falha(e);
  } finally {
    sel.disabled = false;
  }
}
function editarItem(id) {
  const i = S.itens.find(x => x.id === id);
  const iguais = S.itens.filter(x => x.id !== id && x.unit === i.unit);
  modal.innerHTML = `<div class="entre"><h2 style="margin:0">Editar item</h2><button onclick="modal.close()">Fechar ✕</button></div>
    <form id="fitem" class="campos" style="margin-top:14px">
      <label>Nome<input name="nome" required value="${esc(i.name)}"></label>
      <label>Área<select name="area">${opcoesArea(i.area)}</select></label>
      <label>Unidade<select name="unidade">${opcoesUnidade(i.unit)}</select></label>
      <label class="larga">É o mesmo produto que outro item? (junta o histórico dos dois)
        <select name="para"><option value="">Não, é um item diferente</option>${iguais.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('')}</select></label>
      <button class="primario">Salvar</button></form>`;
  $('#fitem').onsubmit = async e => {
    e.preventDefault(); const o = Object.fromEntries(new FormData(e.target));
    try {
      if (o.para) {
        const destino = S.itens.find(x => x.id == o.para);
        if (!confirm(`Juntar "${i.name}" com "${destino.name}"? As compras dos dois ficam no item "${destino.name}".`)) return;
        await api('juntar', {de: id, para: Number(o.para)});
      } else {
        const r = await api('item', {id, nome: o.nome, area: o.area, unidade: o.unidade});
        modal.close(); avisar('Item salvo.'); await listaItens();
        if (r.termo) perguntarRegra(o.nome, o.area, r.termo);
        return;
      }
      modal.close(); avisar('Item salvo.'); listaItens();
    } catch (x) { falha(x); }
  };
  modal.showModal();
}
async function precos(id) {
  try {
    const i = S.itens.find(x => x.id === id), h = await api('historico?id=' + id);
    modal.innerHTML = `<div class="entre"><h2 style="margin:0">${esc(i.name)}: preços pagos</h2><button onclick="modal.close()">Fechar ✕</button></div>
      <p class="nota">Preço por ${esc(i.unit)} em cada compra. Compare só embalagens iguais.</p>
      ${tabela(['Data', 'Fornecedor', '#Quantidade', '#Preço unitário', '#Valor'], h.map(x => `<tr class="clic" onclick="abrir(${x.compra})"><td>${data(x.day)}</td>
        <td>${esc(x.fornecedor)}</td><td class="n">${num(x.qty)} ${esc(x.unit)}</td><td class="n">${Number(x.price).toLocaleString('pt-BR', {style: 'currency', currency: 'BRL', maximumFractionDigits: 4})}</td>
        <td class="n">${brl(x.total)}</td></tr>`).join(''), 'Sem compras deste item.')}`;
    modal.showModal();
  } catch (e) { falha(e); }
}

registrar('itens', 'Itens', paginaItens, true);
