/* Tela Notas: documentos fiscais recebidos (NF-e, resumos, eventos, cupons, comprovantes) e a janela
   que mostra uma nota por dentro, com as ações de conferência.
   Rotas: GET /api/notas, GET /api/nota, GET /api/nota-xml, GET /api/comprovantes, GET /api/anexo,
   POST /api/nota-vista, POST /api/nota-nova, POST /api/nota-substituir, POST /api/abrir-pasta. */

// ---------- Notas
async function paginaNotas() {
  const tipos = [['todas', 'Todas as notas'], ['completas', 'Notas completas'], ['resumos', 'Só resumo (sem itens)'],
    ['conferir', 'Para conferir'], ['eventos', 'Cancelamentos e eventos'], ['cupons', 'Cupons de mercado (QR code)'], ['manuais', 'Lançamentos à mão'], ['comprovantes', 'Comprovantes anexados (foto/PDF)']];
  conteudo.innerHTML = `<section class="painel">
    <div class="acoes" style="margin-bottom:10px">
      <input id="nbusca" type="search" placeholder="Buscar por fornecedor ou chave" value="${esc(S.nbusca)}">
      <select id="ntipo">${tipos.map(([v, t]) => `<option value="${v}" ${S.tipoNota === v ? 'selected' : ''}>${t}</option>`).join('')}</select>
      ${S.windows ? `<button onclick="abrirPasta(S.tipoNota==='comprovantes'?'comprovantes':'notas')">Abrir pasta</button>` : ''}
    </div>
    <p class="nota">Toda nota recebida fica guardada no programa e também como arquivo XML em <b>dados\\notas</b>, separada por mês.
      Fotos e PDFs de recibos anexados nas compras ficam em <b>dados\\comprovantes</b>.
      Lançamentos à mão e cupons de mercado lidos pelo QR code aparecem aqui só para consulta: nada é enviado ou registrado na SEFAZ.</p>
    <div id="nlista"></div></section>`;
  let t; $('#nbusca').oninput = e => { clearTimeout(t); t = setTimeout(() => { S.nbusca = e.target.value; listaNotas(); }, 300); };
  $('#ntipo').onchange = e => { S.tipoNota = e.target.value; paginaNotas(); };
  $('#nbusca').classList.toggle('hidden', S.tipoNota === 'comprovantes');
  await listaNotas();
}
async function listaNotas() {
  if (S.tipoNota === 'comprovantes') {
    const r = await api('comprovantes?' + qs(periodo()));
    r.forEach(a => S.anexos[a.id] = a);
    $('#nlista').innerHTML = tabela(['Data da compra', 'Fornecedor', 'Arquivo', '#Tamanho', 'Anexado em', ''], r.map(a => `<tr>
      <td>${data(a.day)}</td><td>${esc(a.fornecedor)}</td><td>${esc(a.nome)}</td><td class="n">${tamanho(a.tamanho)}</td><td>${quando(a.criado)}</td>
      <td class="acoes"><button onclick="verAnexo(${a.id})">Ver</button><button onclick="abrir(${a.compra})">Abrir compra</button></td></tr>`).join(''),
      'Nenhum comprovante anexado no período. Para anexar, abra uma compra e use “Anexar foto ou PDF”.');
    return;
  }
  const r = await api('notas?' + qs({...periodo(), tipo: S.tipoNota, q: S.nbusca}));
  const compra = n => n.compra ? (n.status === 'active' ? '<span class="tag paga">Nos gastos</span>' : '<span class="tag fora">Fora dos gastos</span>')
                               : '<span class="tag">Não lançada</span>';
  $('#nlista').innerHTML = `<p class="nota">${r.length} ${r.length === 1 ? 'documento' : 'documentos'}</p>` +
    tabela(['Data', 'Fornecedor', 'Tipo', '#Valor', 'Compra', 'Chave'], r.map(n => `<tr class="clic" onclick="${n.hash ? `verNota('${n.hash}')` : `abrir(${n.compra})`}">
      <td>${data(n.day)}</td><td>${esc(n.supplier || '—')}</td>
      <td><span class="tag ${n.pendente ? 'aberta' : ''}">${esc(n.rotulo)}</span>${n.pendente ? '<br><small class="muted">precisa de atenção</small>' : ''}</td>
      <td class="n">${n.total ? brl(n.total) : '—'}</td><td>${compra(n)}</td>
      <td><small class="muted chave">${esc(chaveBonita(n.ref))}</small></td></tr>`).join(''), 'Nenhuma nota neste período.');
}
const EXPLICA = {
  'resumo': 'A SEFAZ entregou só o resumo, sem itens. Importe o XML completo (RMS, contador ou fornecedor) ou lance à mão usando a chave.',
  'sem cobrança (bonificação/remessa)': 'Bonificação, amostra ou remessa: não tem custo, por isso não entrou nos gastos.',
  'sem protocolo de autorização': 'A nota não tem autorização da SEFAZ. Não entrou nos gastos.',
  'nota completa de lançamento manual': 'Chegou a nota completa de uma despesa que você já tinha lançado à mão. Você pode trocar os itens digitados pelos da nota.',
  'outro': 'Arquivo não reconhecido como nota de compra.',
  'possível lançamento repetido': 'Esta nota parece ser a mesma compra que você já lançou à mão. Ela ainda NÃO entrou nos gastos, para não contar duas vezes.'};
const explicar = k => EXPLICA[k] || (String(k).startsWith('revisar') ? 'Não parece uma compra comum (' + k.replace('revisar operação fiscal ', '') + '). Confira com o contador.' : '');
function campo(rot, val) { return val ? `<div><small class="muted">${rot}</small><div>${val}</div></div>` : ''; }
async function verNota(hash) {
  try {
    const n = await api('nota?hash=' + encodeURIComponent(hash)), d = n.dados;
    let corpo = '';
    if (d.tipo === 'nfe') {
      const t = d.totais;
      corpo = `<div class="ficha">
          <div>${campo('Fornecedor (emitente)', `<b>${esc(d.emitente.nome)}</b>${d.emitente.fantasia ? '<br>' + esc(d.emitente.fantasia) : ''}`)}
            ${campo('CNPJ/CPF', esc(d.emitente.doc))}${campo('Inscrição estadual', esc(d.emitente.ie))}${campo('Endereço', esc(d.emitente.endereco))}</div>
          <div>${campo('Número / série', esc(d.numero) + (d.serie ? ' / ' + esc(d.serie) : ''))}${campo('Emissão', quando(d.emissao))}
            ${campo('Natureza da operação', esc(d.natureza))}${campo('Autorização', esc(d.protocolo.numero) + (d.protocolo.quando ? ' em ' + quando(d.protocolo.quando) : ''))}</div>
        </div>
        ${tabela(['Item', 'Código', 'Descrição', 'NCM', 'CFOP', '#Qtd', 'Un', '#Unitário', '#Total'], d.itens.map(i => `<tr>
          <td>${esc(i.n)}</td><td><small>${esc(i.codigo)}</small></td><td>${esc(i.descricao)}${i.sem_custo ? '<br><small class="muted">sem custo (bonificação/remessa)</small>' : ''}</td>
          <td><small>${esc(i.ncm)}</small></td><td><small>${esc(i.cfop)}</small></td><td class="n">${num(i.qtd)}</td><td>${esc(i.unidade)}</td>
          <td class="n">${Number(i.unitario).toLocaleString('pt-BR', {style: 'currency', currency: 'BRL', maximumFractionDigits: 4})}</td><td class="n">${brl(i.total)}</td></tr>`).join(''))}
        <div class="totais">${[['Produtos', t.produtos], ['Frete', t.frete], ['Seguro', t.seguro], ['Desconto', -t.desconto], ['Outras despesas', t.outros],
          ['IPI', t.ipi], ['ICMS ST', t.st]].filter(x => x[1]).map(([r, v]) => `<div><small class="muted">${r}</small><b>${brl(v)}</b></div>`).join('')}
          <div class="destaque"><small>Total da nota</small><b>${brl(t.nota)}</b></div></div>
        ${d.observacoes ? `<p class="nota"><b>Informações complementares:</b> ${esc(d.observacoes)}</p>` : ''}`;
    } else if (d.tipo === 'resumo') {
      corpo = `<div class="ficha"><div>${campo('Fornecedor', '<b>' + esc(d.emitente.nome) + '</b>')}${campo('CNPJ/CPF', esc(d.emitente.doc))}</div>
        <div>${campo('Emissão', quando(d.emissao))}${campo('Valor da nota', '<b>' + brl(d.valor) + '</b>')}${campo('Situação na SEFAZ', esc(d.situacao))}</div></div>`;
    } else if (d.tipo === 'evento') {
      corpo = `<div class="ficha"><div>${campo('Evento', '<b>' + esc(d.evento) + '</b>')}${campo('Data', quando(d.quando))}</div>
        <div>${campo('Protocolo', esc(d.protocolo.numero))}${campo('Motivo / texto', esc(d.justificativa))}</div></div>`;
    } else corpo = `<p class="perigo">Não foi possível ler este arquivo: ${esc(d.erro || '')}</p>`;
    const manual = n.kind === 'nota completa de lançamento manual', dup = n.kind === 'possível lançamento repetido';
    modal.innerHTML = `<div class="entre"><h2 style="margin:0">${esc(n.rotulo)}${n.day ? ' · ' + data(n.day) : ''}</h2><button onclick="modal.close()">Fechar ✕</button></div>
      <p class="nota chave">Chave ${esc(chaveBonita(n.ref)) || '—'}${n.recebido ? ' · recebida em ' + quando(n.recebido) : ''}</p>
      ${n.pendente && explicar(n.kind) ? `<div class="alerta">${esc(explicar(n.kind))}${n.parecida ? `<br><b>Lançamento parecido:</b> ${esc(n.parecida.fornecedor)}, ${data(n.parecida.day)}, ${brl(n.parecida.total)}
        <button class="link" onclick="abrir(${n.parecida.id})">ver</button>` : ''}</div>` : ''}
      ${corpo}
      ${n.historico.length ? '<h2>Outros documentos desta chave</h2>' + n.historico.map(h => `<button class="link" onclick="verNota('${h.hash}')">${esc(h.rotulo)} (${quando(h.recebido || h.day)})</button>`).join(' ') : ''}
      <div class="acoes" style="margin-top:16px">
        ${n.pendente && manual ? `<button class="primario" onclick="notaAcao('substituir','${n.hash}')">Usar os itens da nota</button>` : ''}
        ${n.pendente && dup ? `<button class="primario" onclick="notaAcao('substituir','${n.hash}')">É a mesma compra: trocar pelos itens da nota</button>
          <button onclick="notaAcao('nova','${n.hash}')">São compras diferentes: lançar a nota</button>` : ''}
        ${n.pendente && !dup ? `<button onclick="notaAcao('vista','${n.hash}')">${manual ? 'Manter o lançamento manual' : 'Ok, já vi'}</button>` : ''}
        ${n.compra ? `<button onclick="abrir(${n.compra.id})">Abrir a compra</button>` : ''}
        ${d.tipo === 'resumo' && !n.compra ? `<button class="primario" onclick="lancarResumo('${n.ref}','${n.day || ''}',${n.total || 0})">Lançar à mão com esta chave</button>` : ''}
        <button onclick="salvarArquivo('/api/nota-xml?hash=${n.hash}','${esc((n.ref || 'nota') + '-' + n.kind.split(' ')[0])}.xml')">Salvar XML</button>
      </div>`;
    if (!modal.open) modal.showModal();
  } catch (e) { falha(e); }
}
function lancarResumo(ref, dia, total) {
  const n = modal.querySelector('.ficha b')?.textContent || '';
  S.edicao = {day: dia || hoje(), fornecedor: n, ref, notes: '', itens: []};
  modal.close(); ir('lancar');
  avisar(`Fornecedor, data e chave preenchidos. Lance os itens (total da nota: ${brl(total)}).`);
}
async function notaAcao(acao, hash) {
  try {
    const r = await api('nota-' + acao, {hash});
    avisar({vista: 'Pronto, marcada como vista.', nova: 'Nota lançada como compra nova.', substituir: 'Itens trocados pelos da nota fiscal. A compra conta uma vez só.'}[acao]);
    if (r.id) await abrir(r.id); else modal.close();
    render();
  } catch (e) { falha(e); }
}

// ---------- Comprovantes
async function anexar(cid, input) {
  const arquivos = [...input.files];
  for (const f of arquivos) {
    try { await api('anexar', {id: cid, nome: f.name, data: await blobB64(f)}); }
    catch (e) { falha(e); }
  }
  if (arquivos.length) avisar(arquivos.length > 1 ? 'Comprovantes anexados.' : 'Comprovante anexado.');
  await abrir(cid);
}
function verAnexo(id) {
  const {tipo, nome, compra: cid} = S.anexos[id];
  const url = `/api/anexo?id=${id}&t=${TOKEN}`;
  const vis = tipo.startsWith('image/') ? `<img src="${url}" alt="${esc(nome)}" style="max-width:100%;max-height:70vh;display:block;margin:auto">`
    : tipo === 'application/pdf' ? `<iframe src="${url}" style="width:100%;height:70vh;border:0"></iframe>`
    : '<p class="nota">Este tipo de arquivo não tem visualização. Use “Salvar”.</p>';
  modal.innerHTML = `<div class="entre"><h2 style="margin:0">${esc(nome)}</h2><div class="acoes">
      <button onclick="salvarArquivo('/api/anexo?id=${id}',S.anexos[${id}].nome)">Salvar</button>
      ${cid ? `<button onclick="abrir(${cid})">Voltar à compra</button>` : ''}<button onclick="modal.close()">Fechar ✕</button></div></div>
    <div style="margin-top:12px">${vis}</div>`;
  if (!modal.open) modal.showModal();
}
async function removerAnexo(cid, id) {
  if (!confirm('Remover este comprovante da compra? (a cópia na pasta dados\\comprovantes continua guardada)')) return;
  try { await api('anexo-remover', {id}); await abrir(cid); } catch (e) { falha(e); }
}

registrar('notas', 'Notas', paginaNotas, true);
