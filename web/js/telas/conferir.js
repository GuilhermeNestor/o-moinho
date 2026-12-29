/* Lista "Para conferir" (Lançar despesa): tudo o que depende da pessoa, uma linha por nota ou cupom.
   - cupons lidos esperam aqui até a pessoa abrir, conferir e salvar (o texto fica no localStorage, em S.cupons);
   - notas lançadas sem boleto ou com item sem área; notas recebidas que esperam decisão;
   - chaves que a SEFAZ recusou (vêm da fila, F.dados em fila.js).
   Rotas: GET /api/conferir, POST /api/cupom-ler, POST /api/boletos/dispensar, POST /api/fila/... */
const C = {dados: null, erro: '', lidos: new Map(), lendo: false};   // lidos: texto do cupom -> {d} ou {erro}

async function carregarConferir() {
  try { C.dados = await api('conferir'); C.erro = ''; }
  catch (e) {
    C.erro = e.message === 'Não encontrado' ? 'Feche e abra O Moinho para ver as notas que faltam conferir.' : e.message;
  }
  mostrarConferir();
}

// ---------- cupons: lidos um por vez, em segundo plano, só para mostrar de que mercado são
async function lerCupons() {
  if (C.lendo) return;
  C.lendo = true;
  try {
    for (let t; (t = S.cupons.find(x => !C.lidos.has(x))) !== undefined;) { await lerUmCupom(t); mostrarConferir(); }
  } finally { C.lendo = false; }
}
async function lerUmCupom(t) {
  try { C.lidos.set(t, {d: await api('cupom-ler', {texto: t})}); }
  catch (e) { C.lidos.set(t, {erro: e.message}); }
  return C.lidos.get(t);
}
function tirarCupom(t) { guardarCupons(S.cupons.filter(x => x !== t)); mostrarConferir(); }
async function abrirCupom(t) {
  const lido = C.lidos.get(t) || await lerUmCupom(t);
  mostrarConferir();
  if (!lido.d) return avisar('Cupom: ' + lido.erro, true);
  if (lido.d.existente) return avisar('Este cupom já foi lançado antes.', true);
  if (formOcupado()) return S.pagina === 'lancar' && avisar('Salve ou limpe o que está no formulário antes de abrir o cupom.', true);
  preencherCupom(lido.d, t);
  tirarCupom(t);
}
async function proximoCupom() {     // depois de salvar um cupom, abre o próximo que dá para lançar
  const t = S.cupons.find(x => C.lidos.get(x)?.d && !C.lidos.get(x).d.existente);
  if (t !== undefined) await abrirCupom(t);
}
async function cupomParaDepois() {
  const t = $('#form').dataset.cupom && JSON.parse($('#form').dataset.cupom).texto;
  if (!t || !confirm('O cupom volta para a lista. O que você mudou nele não fica guardado.')) return;
  guardarCupons([...new Set([...S.cupons, t])]);
  esquecerFormulario();
  await render();
}

// ---------- a lista
const contarItens = n => `${n} ${n === 1 ? 'item' : 'itens'}`;
const faltaTag = (texto, forte) => `<span class="tag ${forte ? 'fora' : 'aberta'}">${esc(texto)}</span>`;
const quem = (nome, sub) => `<b>${esc(nome || 'Fornecedor não informado')}</b>${sub ? `<br><small class="muted">${esc(sub)}</small>` : ''}`;
const motivoSefaz = m => /respondeu 640\b/.test(m || '') ? 'A nota não está no CNPJ do restaurante. Confira a chave ou lance à mão.' : m || '';
const semDados = {compras: [], notas: [], resumos: {}, lancadas: {}};

// Chave com erro na fila sai daqui quando a nota já foi lançada de outro jeito (à mão ou por XML).
const filaParada = () => (F.dados?.itens || []).filter(x => x.situacao === 'erro' && !(C.dados || semDados).lancadas[x.chave]);

function linhasConferir() {
  const d = C.dados || semDados, linhas = [];
  const por = (quemTxt, valor, falta, botoes) => linhas.push({html: `<tr><td>${quemTxt}</td><td class="n">${valor}</td><td>${falta}</td>
    <td class="acoes">${botoes.map(([rotulo, , tipo]) => `<button type="button" class="${tipo || ''}">${rotulo}</button>`).join(' ')}</td></tr>`,
    fazer: botoes.map(b => b[1])});
  S.cupons.forEach(t => {
    const l = C.lidos.get(t), tirar = ['Tirar', () => confirm('Tirar este cupom da lista sem lançar?') && tirarCupom(t), 'link perigo'];
    if (!l) return por(quem('Cupom de mercado'), '—', '<small class="muted">Lendo o cupom…</small>', []);
    if (l.erro) return por(quem('Cupom de mercado'), '—', `${faltaTag('Não abriu', true)}<br><small>${esc(l.erro)}</small>`,
      [['Tentar de novo', () => { C.lidos.delete(t); mostrarConferir(); lerCupons(); }], tirar]);
    const c = l.d, nome = quem(c.mercado || 'Cupom de mercado', `cupom · ${data(c.day)}`), valor = brl(Math.round(Number(c.total) * 100));
    if (c.existente) return por(nome, valor, faltaTag('Já foi lançado'), [['Ver compra', () => abrir(c.existente)], ['Tirar', () => tirarCupom(t), 'link']]);
    por(nome, valor, `${faltaTag('Conferir e salvar')}<br><small class="muted">${contarItens(c.itens.length)}</small>`,
      [['Conferir', () => emOrdem(() => abrirCupom(t)), 'primario'], tirar]);
  });
  filaParada().forEach(x => {
    const r = d.resumos[x.chave] || {};
    por(`${quem(r.fornecedor || 'Nota fiscal', r.dia ? data(r.dia) : '')}<br><small class="chave muted" title="${esc(chaveBonita(x.chave))}">${esc(chaveCurta(x.chave))}</small>`,
      r.total ? brl(r.total) : '—', `${faltaTag('A SEFAZ não entregou', true)}<br><small title="${esc(x.mensagem || '')}">${esc(motivoSefaz(x.mensagem))}</small>`,
      [['Lançar à mão', () => { S.edicao = {day: r.dia || hoje(), fornecedor: r.fornecedor || '', ref: x.chave, notes: '', itens: []}; ir('lancar'); }],
        ['Tentar de novo', () => acaoFila('fila/tentar-agora', x.chave, 'A consulta desta chave foi pedida. Respeita o limite da SEFAZ.'), 'link'],
        ['Tirar', () => confirm('Tirar esta chave da lista sem lançar a nota?') && acaoFila('fila/remover', x.chave, 'Chave tirada da lista.'), 'link perigo']]);
  });
  d.notas.forEach(n => por(quem(n.supplier, `nota · ${data(n.day)}`), n.total ? brl(n.total) : '—',
    `${faltaTag('Decidir')}<br><small class="muted">${esc(n.kind)}</small>`, [['Ver a nota', () => verNota(n.hash)]]));
  d.compras.forEach(p => {
    const falta = [], botoes = [];
    if (p.sem_boleto) {
      falta.push(faltaTag('Falta o boleto'));
      botoes.push(['Lançar boleto', () => janelaBoleto({purchase_id: p.id, empresa: p.fornecedor, nf: p.nf, valor: p.total})],
        ['Foi à vista', () => gravarBoleto('dispensar', {purchase_id: p.id}, 'Aviso retirado: a nota fica como paga à vista.'), 'link']);
    }
    if (p.sem_area) {
      falta.push(faltaTag(`${contarItens(p.sem_area)} sem área`));
      botoes.push([p.sem_area === 1 ? 'Escolher área' : 'Escolher áreas', () => abrir(p.id)]);
    } else botoes.push(['Ver', () => abrir(p.id), 'link']);
    por(quem(p.fornecedor, `${p.nf ? `nota ${p.nf} · ` : ''}${data(p.day)}`), brl(p.total), falta.join(' '), botoes);
  });
  return linhas;
}

function mostrarConferir() {
  const alvo = $('#conferirlista'); if (!alvo) return;
  const linhas = linhasConferir(), carregando = !C.dados && !C.erro;
  $('#conferirtitulo').textContent = 'Para conferir' + (linhas.length ? ` (${linhas.length})` : '');
  const html = (C.erro ? `<div class="alerta">${esc(C.erro)}</div>` : '') +
    (linhas.length ? tabela(['Nota ou cupom', '#Valor', 'O que falta', ''], linhas.map(l => l.html).join(''))
      : carregando ? '<p class="nota">Carregando…</p>' : C.erro ? '' : '<p class="nota">Tudo certo: nada esperando por você.</p>');
  if (alvo._html !== html) {      // só redesenha o que mudou: a lista não pisca nem perde o foco
    const rolagem = alvo.querySelector('.tabela')?.scrollTop || 0;
    alvo.innerHTML = html; alvo._html = html;
    if (rolagem) alvo.querySelector('.tabela')?.scrollTo(0, rolagem);
  }
  alvo.querySelectorAll('tbody tr').forEach((tr, i) => tr.querySelectorAll('td.acoes button')
    .forEach((b, k) => { b.onclick = () => linhas[i]?.fazer[k](); }));
}
