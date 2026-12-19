/* separacao.js: formulário "Corrigir separação", usado pelas telas Preços e Itens.
   O programa separa cada item em produto, tipo, marca, características, tamanho e embalagem para comparar preços.
   Quando ele erra, o usuário corrige aqui e o programa grava (e aprende para os itens parecidos).
   Rotas: GET /api/comparacao/item, GET /api/comparacao/produtos, POST /api/comparacao/corrigir. */

// Abre a janela de correção do item (id do cadastro). `depois` roda após salvar; `voltar` (opcional) mostra o botão Voltar.
async function corrigirSeparacao(id, depois, voltar) {
  const topo = (titulo, fechar) => `<div class="entre"><h2 class="ptitulo">${titulo}</h2>
    <button type="button" id="csfechar">${fechar}</button></div>`;
  const sair = () => voltar ? voltar() : modal.close();
  let it;
  try { it = await api('comparacao/item?' + qs({id})); }
  catch (e) {
    modal.innerHTML = topo('Corrigir separação', 'Fechar ✕') +
      `<p class="nota">Não consegui abrir a separação deste item agora. ${esc(e.message)}</p>`;
    if (!modal.open) modal.showModal();
    $('#csfechar').addEventListener('click', () => modal.close());
    return;
  }
  const lista = Array.isArray(it.caracteristicas) ? it.caracteristicas : [];
  modal.innerHTML = topo('Corrigir separação', voltar ? 'Voltar' : 'Fechar ✕') +
    `<p><b>${esc(it.descricao)}</b>${it.unidade ? ` · ${esc(it.unidade)}` : ''}</p>
    ${it.situacao === 'conferir' ? `<div class="alerta">O programa não teve certeza${it.motivo ? ': ' + esc(it.motivo.replace(/\.\s*$/, '')) : ''}. Confira os campos abaixo.</div>` : ''}
    ${it.presumido ? '<p class="nota">O tamanho foi presumido a partir da descrição.</p>' : ''}
    <form id="fsep">
      <div class="campos">
        <label>Produto (o que se compara, sem marca)<input name="produto" list="csprodutos" required maxlength="80" value="${esc(it.produto || '')}" placeholder="Ex.: Leite" autocomplete="off"></label>
        <label>Tipo<input name="tipo" maxlength="60" value="${esc(it.tipo || '')}" placeholder="Ex.: Integral"></label>
        <label>Marca<input name="marca" maxlength="60" value="${esc(it.marca || '')}" placeholder="Ex.: Italac"></label>
        <label class="larga">Características (separe por vírgula)<input name="caracteristicas" maxlength="160" value="${esc(lista.join(', '))}" placeholder="Ex.: Com tampa, Sem lactose"></label>
        <label>Tamanho de cada unidade<input name="tamanho" maxlength="30" value="${esc(it.tamanho || '')}" placeholder="Ex.: 1 L ou 500 g"></label>
        <label>Unidades por embalagem<input name="embalagem" type="number" min="1" step="1" value="${esc(it.embalagem || 1)}"></label>
      </div>
      <datalist id="csprodutos"></datalist>
      <label class="check"><input type="checkbox" name="aplicar" checked> Aplicar aos itens parecidos (os que o programa separou sozinho)</label>
      <p class="nota">Itens que você mesmo corrigiu antes não mudam. O programa guarda esta correção e usa nas próximas notas.</p>
      <p id="cserro" class="perigo" role="alert"></p>
      <div class="acoes"><button class="primario">Salvar correção</button></div>
    </form>`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  $('#csfechar').addEventListener('click', sair);
  const form = $('#fsep');
  // sugestões de produtos já conhecidos (digitar atualiza a lista)
  let espera;
  const sugestoes = async q => {
    try {
      const r = await api('comparacao/produtos?' + qs({q}));
      const alvo = $('#csprodutos'); if (!alvo) return;
      alvo.innerHTML = (Array.isArray(r) ? r : []).map(p => `<option value="${esc(p.nome)}">${p.itens ? esc(p.itens) + (p.itens === 1 ? ' item' : ' itens') : ''}</option>`).join('');
    } catch { /* sem sugestões: o campo continua livre */ }
  };
  sugestoes('');
  form.produto.addEventListener('input', () => { clearTimeout(espera); espera = setTimeout(() => sugestoes(form.produto.value), 200); });
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const botao = form.querySelector('.primario'); botao.disabled = true;
    $('#cserro').textContent = '';
    const dados = {id, produto: form.produto.value.trim(), tipo: form.tipo.value.trim(), marca: form.marca.value.trim(),
      caracteristicas: form.caracteristicas.value.split(',').map(x => x.trim()).filter(Boolean),
      tamanho: form.tamanho.value.trim(), embalagem: Math.max(1, parseInt(form.embalagem.value, 10) || 1),
      aplicar_semelhantes: form.aplicar.checked};
    try {
      const r = await api('comparacao/corrigir', dados);
      modal.close();
      const n = Number(r.atualizados) || 0;
      avisar(n > 1 ? `Separação corrigida e gravada. ${n} itens parecidos também foram atualizados.` : 'Separação corrigida e gravada.');
      if (depois) await depois();
    } catch (er) { $('#cserro').textContent = er.message; botao.disabled = false; }
  });
}
