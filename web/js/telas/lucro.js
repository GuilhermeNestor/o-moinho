/* Financeiro › Lucro: o que entrou menos o que foi pago no mês da empresa, em tempo real.
   O mês escolhido é o mesmo das outras abas (mesFin, no alto da tela). À esquerda a conta, as áreas e os pagamentos por
   dia; à direita o que falta conferir ou o detalhe do que foi clicado (S.lucroSel). Enquanto a tela está aberta, ela
   consulta o programa a cada 5 segundos e redesenha só quando algum número muda.
   Rotas: GET /api/lucro, POST /api/lucro/conferir; relê as planilhas com as rotas de Vendas e Boletos. */
const LUCRO_A_CADA = 5000, LUCRO_RELER = 60000;    // consulta; e espera entre tentativas de reler planilhas
const FALTA_CURTO = {vendas: 'as vendas', credito: 'o crédito do mês anterior', folha: 'a folha', compras: 'compras', anteriores: 'boletos de compras anteriores',
  impostos: 'os impostos', contas: 'contas fixas', planilha: 'os pagos da planilha', antiga: 'os pagos da planilha antiga'};
const pessoasOuVezes = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
const juntarNomes = l => l.length > 1 ? l.slice(0, -1).join(', ') + ' e ' + l[l.length - 1] : l[0] || '';
const mesMinusculo = m => MESES[+m.slice(5) - 1].toLowerCase();
const barraLucro = (v, maior, classe) => `<span class="ltrilho"><i class="${classe}" style="width:${maior ? Math.max(0, v) / maior * 100 : 0}%"></i></span>`;
const selLucro = d => S.lucroSel?.mes === d.mes ? S.lucroSel.chave : '';
const marcaLucro = (d, chave) => `data-ls="${esc(chave)}" ${selLucro(d) === chave ? 'aria-pressed="true"' : ''}`;

function resultadoLucro(d) {
  const nome = nomeDoMes(d.mes), pesa = d.itens.filter(i => i.pesa && !i.conferido), leve = d.itens.some(i => !i.pesa && !i.conferido);
  if (!d.entrou && !d.saiu) return `<button type="button" class="painel lheroi" ${marcaLucro(d, '')}><span class="entre"><span>${nome}</span></span>
    <strong>Nada lançado ainda</strong><span>A conta aparece aqui assim que os dados entrarem.</span></button>`;
  const perda = d.lucro < 0, faltam = [...new Set(pesa.map(i => FALTA_CURTO[i.id]).filter(Boolean))];
  const titulo = d.andamento ? `${perda ? 'Faltando' : 'Sobrando'} em ${nome.toLowerCase()}, até agora`
    : pesa.length ? `${perda ? 'Faltou' : 'Sobrou'} em ${nome.toLowerCase()}, só com o que está lançado` : `${perda ? 'Prejuízo' : 'Lucro'} em ${nome.toLowerCase()}`;
  const selo = pesa.length ? (d.andamento ? 'Parcial' : 'Conta incompleta') : d.andamento ? 'Mês em andamento' : leve ? '✓ Quase tudo certo' : '✓ Pode confiar';
  const frase = pesa.length ? `Falta conferir ${juntarNomes(faltam.length > 3 ? [...faltam.slice(0, 2), `mais ${faltam.length - 2}`] : faltam)}. O valor ainda pode mudar.`
    : perda ? 'Saiu mais do que entrou.' : d.entrou ? `De cada R$ 100 que entraram, sobraram R$ ${Math.round(d.lucro / d.entrou * 100)}.` : '';
  return `<button type="button" class="painel lheroi ${perda ? 'perda' : 'ganho'}" ${marcaLucro(d, '')}><span class="entre"><span>${titulo}</span><span class="lselo ${pesa.length ? 'falta' : ''}">${selo}</span></span>
    <strong data-valor="lucro">${perda ? '▼ ' : '▲ '}${reaisInteiros(Math.abs(d.lucro))}</strong><span>${frase}</span></button>`;
}

function topoLucro(d) {
  const semVendas = !d.vendas.dias, cartao = (chave, nome, valor, nota, classe = '') => `<button type="button" class="painel lcartao" ${marcaLucro(d, chave)}>
    <small>${nome}</small><strong class="${classe}" data-valor="${chave}">${reaisInteiros(valor)}</strong><small>${nota}</small></button>`;
  const vencem = d.falta_pagar.n;
  return `<div class="ltopo">${resultadoLucro(d)}
    ${cartao('entrou', d.andamento ? 'Já entrou' : 'Entrou', d.entrou, semVendas && d.entradas.credito ? `só o crédito de ${mesMinusculo(d.anterior)}` : `${diaMes(d.inicio)} a ${diaMes(d.fim)}`, 'lverde')}
    ${cartao('saiu', d.andamento ? 'Já saiu' : 'Saiu', d.saiu, 'o que foi pago no mês', 'llaranja')}
    ${cartao('aberto', 'Falta pagar', d.falta_pagar.total, vencem ? `${pessoasOuVezes(vencem, 'boleto', 'boletos')} até ${diaMes(d.fim)}` : 'nenhum boleto em aberto')}</div>`;
}

function desempenhoLucro(d) {
  const v = d.desempenho.vendas, l = d.desempenho.lucro;
  const bloco = (nome, pct, base, nota) => {
    const perto = pct != null && Math.abs(pct) < 3, classe = pct == null || perto ? '' : pct > 0 ? 'acima' : 'abaixo', tam = Math.min(50, Math.abs(pct || 0));
    const texto = pct == null ? 'Sem comparação ainda' : perto ? `Dentro ${base}` : `${pct > 0 ? '▲' : '▼'} ${Math.abs(pct)}% ${pct > 0 ? 'acima' : 'abaixo'} ${base}`;
    return `<div class="ldes ${classe}"><span>${nome}</span><b>${texto}</b><span class="lmeio" aria-hidden="true"><i style="width:${tam}%;${pct < 0 ? 'right' : 'left'}:50%"></i></span><small>${nota}</small></div>`;
  };
  const semLucro = !l.fechado ? (d.andamento ? 'Compara quando o mês terminar e a conta estiver completa.' : 'Compara quando a conta deste mês estiver completa.')
    : 'Precisa de outro mês com a conta completa.';
  return `<section class="painel ldesempenho" aria-label="Desempenho">
    ${bloco('Vendas', v.pct, 'do comum', v.dias ? `${reaisInteiros(v.total)} em ${pessoasOuVezes(v.dias, 'dia', 'dias')}. O comum desses dias seria ${reaisInteiros(v.comum)}.` : 'Aparece quando a planilha de caixa deste mês for lida.')}
    ${bloco('Lucro', l.pct, 'da média', l.pct == null ? semLucro : `A média de ${pessoasOuVezes(l.meses, 'mês completo', 'meses completos')} é ${reaisInteiros(l.media)}.`)}</section>`;
}

function contaLucro(d) {
  const e = d.entradas, s = d.saidas, semVendas = !d.vendas.dias, maior = Math.max(...Object.values(e), ...Object.values(s));
  const linha = (chave, nome, valor, classe, nota = '', falta = '') => `<button type="button" class="llinha ${falta ? 'falta' : ''}" ${marcaLucro(d, chave)}>
    <span>${nome}${nota ? `<small>${nota}</small>` : ''}</span>${falta ? '<span class="ltrilho"></span>' : barraLucro(valor, maior, classe)}<b data-valor="${chave}">${falta || reaisInteiros(valor)}</b></button>`;
  const venda = (chave, nome) => linha(chave, nome, e[chave], 'entra', '', semVendas ? 'não lido' : '');
  return `<section class="painel lconta"><div class="entre vcab"><h2>A conta do mês</h2><span class="nota">Clique em uma linha para ver de onde veio</span></div>
    <h3>Entrou</h3>${linha('credito', `Crédito de ${mesMinusculo(d.anterior)}`, e.credito, 'entra', 'cai na conta um mês depois', d.dias_anterior ? '' : 'não lido')}
    ${venda('debito', 'Débito')}${venda('dinheiro', 'Dinheiro')}${venda('pix', 'Pix')}${e.eventos ? linha('eventos', 'Eventos', e.eventos, 'entra') : ''}
    <h3>Saiu</h3>${linha('boletos', 'Boletos pagos', s.boletos, 'sai')}${linha('folha', 'Folha de pagamento', s.folha, 'sai', '', s.folha ? '' : 'não lançada')}
    ${linha('avista', 'Compras à vista', s.avista, 'sai')}${linha('extras', 'Extras', s.extras, 'sai')}${s.taxas ? linha('taxas', 'Taxas do cartão', s.taxas, 'sai') : ''}
    <div class="entre lfim ${d.lucro < 0 ? 'llaranja' : 'lverde'}"><span>${d.lucro < 0 ? 'Faltou' : 'Sobrou'}${d.andamento ? ' até agora' : ''}</span><span>${reaisInteiros(d.lucro).replace('R$ -', '−R$ ')}</span></div></section>`;
}

function areasLucro(d) {
  const areas = {};
  d.pagamentos.forEach(p => Object.entries(p.areas).forEach(([a, v]) => { areas[a] = (areas[a] || 0) + v; }));
  const lista = Object.entries(areas).sort((a, b) => b[1] - a[1]);
  if (!lista.length) return '';
  return `<section class="painel lareas"><div class="entre vcab"><h2>Para onde foi o dinheiro das compras</h2><span class="nota">${reaisInteiros(d.saidas.boletos + d.saidas.avista)} em boletos e à vista</span></div>
    <div class="lquadros">${lista.map(([a, v]) => `<button type="button" ${marcaLucro(d, 'area|' + a)}><small>${esc(a)}</small><strong>${reaisInteiros(v)}</strong>${barraLucro(v, lista[0][1], 'sai')}</button>`).join('')}</div></section>`;
}

function diasLucro(d) {
  const pago = {}, vence = {};
  d.pagamentos.forEach(p => { pago[p.dia] = (pago[p.dia] || 0) + p.valor; });
  d.abertos.forEach(b => { if (b.dia) vence[b.dia] = (vence[b.dia] || 0) + b.valor; });
  const fora = somaDe(d.pagamentos.filter(p => !p.dia || p.dia < d.inicio || p.dia > d.fim), p => p.valor);
  let cel = '<span></span>'.repeat((diaDaSemana(d.inicio) + 6) % 7);
  for (let s = d.inicio; s <= d.fim; s = outroDia(s, 1)) {
    const v = pago[s], a = vence[s], n = s.slice(8);
    cel += v || a ? `<button type="button" class="ldia ${!v ? 'vence' : v > 1e6 ? 'p3' : v > 4e5 ? 'p2' : 'p1'}" ${marcaLucro(d, 'dia|' + s)} aria-label="${diaMes(s)}: ${v ? 'pago ' + brl(v) : ''}${v && a ? ', ' : ''}${a ? 'vence ' + brl(a) : ''}">
      <small>${n}${a ? v ? ' + vence' : ' vence' : ''}</small><strong>${milhar(v || a)}</strong></button>` : `<div class="ldia"><small>${n}</small></div>`;
  }
  return `<section class="painel ldias"><div class="entre vcab"><h2>O que foi pago em cada dia</h2><span class="nota">Mais escuro: pagou mais${d.abertos.length ? ' · tracejado: vai vencer' : ''}</span></div>
    <div class="lcal">${ORDEM_SEMANA.map(w => `<b>${SEMANA[w]}</b>`).join('')}${cel}</div>
    <p class="nota">Boletos e compras à vista. A folha e os extras não aparecem aqui.${fora ? ` Mais ${reaisInteiros(fora)} pagos em outras datas e contados neste mês.` : ''}</p></section>`;
}

function conferirLucro(d) {
  const falta = d.itens.filter(i => !i.conferido), certos = d.itens.filter(i => i.conferido), ids = new Set(d.itens.map(i => i.id)), prontos = [];
  if (!ids.has('vendas')) prontos.push(`Vendas: ${pessoasOuVezes(d.vendas.dias, 'dia lido', 'dias lidos')}`);
  if (!ids.has('credito')) prontos.push(`Crédito de ${mesMinusculo(d.anterior)}`);
  if (!ids.has('folha')) prontos.push('Folha lançada');
  const linha = (sinal, texto, resto = '', classe = 'ok') => `<div class="litem"><i class="${classe}">${sinal}</i><div><b>${esc(texto)}</b>${resto}</div></div>`;
  return `<h2>${falta.length ? 'O que falta para fechar a conta' : 'Conta conferida'}</h2><p class="nota">${falta.length ? 'O que tem “!” muda bastante o lucro. A lista se atualiza sozinha.' : 'Tudo o que o programa sabe verificar está certo.'}</p>
    ${falta.map(i => linha(i.pesa ? '!' : '?', i.texto, `${i.detalhe ? `<small>${esc(i.detalhe)}</small>` : ''}<div class="acoes"><button type="button" class="primario" data-ver="${i.tela}">${esc(i.acao)}</button>${i.pode ? `<button type="button" data-conferir="${i.id}">${esc(i.pode)}</button>` : ''}</div>`, 'falta')).join('')}
    ${prontos.map(t => linha('✓', t)).join('')}
    ${certos.map(i => linha('✓', i.texto, `<small>Você conferiu. <button type="button" class="link" data-desfazer="${i.id}">Desfazer</button></small>`)).join('')}`;
}

function paraQuem(lista) {   // maiores fornecedores primeiro
  const g = new Map();
  lista.forEach(x => { const o = g.get(x.nome) || {v: 0, n: 0}; o.v += x.valor; o.n++; g.set(x.nome, o); });
  const todos = [...g].sort((a, b) => b[1].v - a[1].v), resto = todos.slice(8);
  const linha = (nome, v, nota = '') => `<div class="entre lpago"><span>${esc(nome)}${nota ? `<small>${nota}</small>` : ''}</span><b>${brl(v)}</b></div>`;
  return todos.slice(0, 8).map(([n, o]) => linha(n, o.v, o.n > 1 ? `${o.n} pagamentos` : '')).join('') + (resto.length ? linha(`Outros ${resto.length}`, somaDe(resto, x => x[1].v)) : '');
}

function detalheLucro(d) {
  const [chave, qual] = selLucro(d).split('|');
  if (!chave) return `<section class="painel ldet">${conferirLucro(d)}</section>`;
  const mes = nomeDoMes(d.mes).toLowerCase(), total = l => somaDe(l, x => x.valor), linha = (n, v) => `<div class="entre lpago"><span>${n}</span><b>${brl(v)}</b></div>`;
  const abrir = (tela, texto) => `<div class="acoes"><button type="button" data-ver="${tela}">${texto}</button></div>`, e = d.entradas, s = d.saidas;
  let titulo, valor, nota = '', corpo = '';
  if (chave === 'boletos' || chave === 'avista') {
    const l = d.pagamentos.filter(p => p.tipo === chave);
    [titulo, valor] = chave === 'boletos' ? ['Boletos pagos', s.boletos] : ['Compras à vista', s.avista];
    nota = `${pessoasOuVezes(l.length, 'pagamento', 'pagamentos')}.${chave === 'boletos' && d.boletos.outros_meses ? ` ${brl(d.boletos.outros_meses)} são de compras de meses anteriores.` : ''}`;
    corpo = paraQuem(l) + (chave === 'boletos' ? abrir('boletos', 'Abrir Boletos') : abrir('compras', 'Abrir Compras'));
  } else if (chave === 'saiu') {
    [titulo, valor] = ['Tudo o que saiu', d.saiu];
    corpo = [['Boletos pagos', s.boletos], ['Folha de pagamento', s.folha], ['Compras à vista', s.avista], ['Extras', s.extras], ['Taxas do cartão', s.taxas]].filter(x => x[1]).map(x => linha(...x)).join('') +
      (d.pagamentos.length ? '<h3>Para quem foi mais, sem a folha</h3>' + paraQuem(d.pagamentos) : '');
  } else if (chave === 'area') {
    const l = d.pagamentos.filter(p => p.areas[qual]).map(p => ({nome: p.nome, valor: p.areas[qual]}));
    [titulo, valor, nota, corpo] = [esc(qual), total(l), `Pago em ${mes}. Para quem foi mais:`, paraQuem(l)];
  } else if (chave === 'dia') {
    const l = d.pagamentos.filter(p => p.dia === qual), a = d.abertos.filter(b => b.dia === qual);
    [titulo, valor] = [`${DIA_SEMANA[diaDaSemana(qual)]}, ${diaMes(qual)}`, total(l) || total(a)];
    corpo = (l.length ? '<h3>Pago neste dia</h3>' + paraQuem(l) : '') + (a.length ? '<h3>Vence neste dia, ainda não pago</h3>' + paraQuem(a) + abrir('boletos', 'Abrir Boletos') : '');
  } else if (chave === 'aberto') {
    [titulo, valor] = [`Falta pagar até ${diaMes(d.fim)}`, d.falta_pagar.total];
    nota = d.abertos.length ? 'Ainda não foi descontado do lucro. Entra no dia em que for pago.' : 'Nenhum boleto em aberto neste mês.';
    corpo = d.abertos.map(b => `<div class="entre lpago"><span>${esc(b.nome)}<small>${b.dia ? 'vence ' + diaMes(b.dia) : 'sem vencimento'}</small></span><b>${brl(b.valor)}</b></div>`).join('') + abrir('boletos', 'Abrir Boletos');
  } else if (chave === 'credito') {
    [titulo, valor, nota] = [`Crédito vendido em ${mesMinusculo(d.anterior)}`, e.credito, `O cartão de crédito cai na conta um mês depois. Por isso o vendido em ${mesMinusculo(d.anterior)} entra aqui.`];
    corpo = d.vendas.dias ? linha(`Vendido no crédito em ${mes}<small>vai entrar no mês que vem</small>`, d.credito_do_mes) : '';
  } else if (chave === 'folha' || chave === 'extras') {
    [titulo, valor] = [chave === 'folha' ? 'Folha de pagamento' : 'Extras', s[chave]];
    nota = d.pessoas[chave] ? pessoasOuVezes(d.pessoas[chave], 'pessoa', chave === 'folha' ? 'pessoas' : 'lançamentos').replace(/^1 pessoa$/, chave === 'folha' ? '1 pessoa' : '1 lançamento') : 'Nada lançado neste mês.';
    corpo = abrir(chave === 'folha' ? 'funcionarios' : 'extras', chave === 'folha' ? 'Abrir Funcionários' : 'Abrir Extras');
  } else if (chave === 'taxas') {
    [titulo, valor, nota, corpo] = ['Taxas do cartão', s.taxas, 'Calculadas pelas taxas informadas em Configurações.', abrir('taxas', 'Mudar as taxas')];
  } else if (chave === 'entrou') {
    [titulo, valor] = ['Tudo o que entrou', d.entrou];
    corpo = [[`Crédito de ${mesMinusculo(d.anterior)}`, e.credito], ['Débito', e.debito], ['Dinheiro', e.dinheiro], ['Pix', e.pix], ['Eventos', e.eventos]].filter(x => x[1]).map(x => linha(...x)).join('');
    if (!d.vendas.dias) nota = 'Dinheiro, Pix e débito aparecem quando a planilha de caixa for lida.';
  } else {
    [titulo, valor] = [{dinheiro: 'Dinheiro', pix: 'Pix', debito: 'Débito', eventos: 'Eventos'}[chave], e[chave]];
    nota = d.vendas.dias ? `Da planilha de caixa, ${diaMes(d.inicio)} a ${diaMes(d.fim)}.` : 'A planilha de caixa deste mês ainda não foi lida.';
    corpo = abrir('vendas', 'Abrir Vendas');
  }
  const semDado = !valor && (['folha', 'extras'].includes(chave) || (['dinheiro', 'pix', 'debito', 'eventos'].includes(chave) && !d.vendas.dias) || (chave === 'credito' && !d.dias_anterior));
  return `<section class="painel ldet"><div class="entre"><h2>${titulo}</h2><button type="button" class="link" data-ls="">Voltar</button></div>
    <strong class="vvalor">${semDado ? (['folha', 'extras'].includes(chave) ? 'Não lançado' : 'Ainda não lido') : reaisInteiros(valor)}</strong><p class="nota">${nota}</p>${corpo}</section>`;
}

function verDoLucro(d, tela) {
  if (tela === 'compras') escolherMes(d.mes);
  if (tela === 'leituras') return ir('configuracoes', {verLeituras: true});
  if (tela === 'planilhas') return ir('configuracoes', {verPlanilhas: true});
  if (tela === 'taxas') return ir('configuracoes', {verTaxas: true});
  if (tela === 'lancar') return ir('lancar', {edicao: null, formAberto: true});
  ir(tela, {vendasAno: false});
}

function desenharLucro(d, mudou = []) {
  const y = scrollY, foco = document.activeElement?.dataset?.ls;
  conteudo.innerHTML = `<div class="lvivo" aria-live="off"><i></i>Ao vivo · conferido às <span id="luhora"></span></div>${topoLucro(d)}${desempenhoLucro(d)}
    <div class="lduas"><div class="lcol">${contaLucro(d)}${areasLucro(d)}${diasLucro(d)}</div>${detalheLucro(d)}</div>`;
  marcarHoraLucro();
  conteudo.querySelectorAll('[data-ls]').forEach(b => { b.onclick = () => {
    const chave = b.dataset.ls;
    S.lucroSel = !chave || selLucro(d) === chave ? null : {mes: d.mes, chave};
    desenharLucro(d);
    if (matchMedia('(max-width:1080px)').matches) $('.ldet').scrollIntoView({block: 'nearest'});
  }; });
  conteudo.querySelectorAll('[data-ver]').forEach(b => { b.onclick = () => verDoLucro(d, b.dataset.ver); });
  const conferir = (item, ok) => api('lucro/conferir', {mes: d.mes, item, ok}).then(atualizarLucro).catch(falha);
  conteudo.querySelectorAll('[data-conferir]').forEach(b => { b.onclick = () => conferir(b.dataset.conferir, true); });
  conteudo.querySelectorAll('[data-desfazer]').forEach(b => { b.onclick = () => conferir(b.dataset.desfazer, false); });
  mudou.forEach(k => conteudo.querySelectorAll(`[data-valor="${k}"]`).forEach(x => x.classList.add('lmudou')));
  if (foco != null) [...conteudo.querySelectorAll('[data-ls]')].find(b => b.dataset.ls === foco)?.focus({preventScroll: true});
  scrollTo(0, y);
}
function marcarHoraLucro() { const h = $('#luhora'); if (h) h.textContent = new Date().toLocaleTimeString('pt-BR'); }
const valoresLucro = d => ({lucro: d.lucro, entrou: d.entrou, saiu: d.saiu, aberto: d.falta_pagar.total, ...d.entradas, ...d.saidas});

async function buscarLucro(mes) {   // relê a planilha que mudou antes de devolver a conta
  const buscar = () => api('lucro?' + qs({mes})), d = await buscar();
  if (!(d.reler.boletos || d.reler.vendas) || S.lucroLendo || Date.now() - (S.lucroRelido || 0) < LUCRO_RELER) return d;
  S.lucroLendo = true; S.lucroRelido = Date.now();
  try {
    if (d.reler.vendas) await importarVendas();
    if (d.reler.boletos) await lerPlanilhaBoletos();
    return await buscar();
  } finally { S.lucroLendo = false; }
}

async function atualizarLucro() {
  const mes = mesFin(), d = await buscarLucro(mes);
  if (S.pagina !== 'lucro' || mes !== mesFin()) return;
  const texto = JSON.stringify(d), velho = S.lucroDados;
  if (velho?.texto === texto) return marcarHoraLucro();
  const antes = velho && velho.d.mes === mes ? valoresLucro(velho.d) : null, agora = valoresLucro(d);
  S.lucroDados = {texto, d};
  desenharLucro(d, antes ? Object.keys(agora).filter(k => agora[k] !== antes[k]) : []);
}

async function paginaLucro() {
  clearTimeout(S.lucroRelogio);
  S.lucroDados = null;
  await atualizarLucro();
  const seguir = () => { clearTimeout(S.lucroRelogio); S.lucroRelogio = setTimeout(async () => {
    if (S.pagina !== 'lucro') return;
    try { if (!document.hidden) await atualizarLucro(); } catch { const h = $('#luhora'); if (h) h.textContent = 'sem resposta do programa'; }
    if (S.pagina === 'lucro') seguir();
  }, LUCRO_A_CADA); };
  if (S.pagina === 'lucro') seguir();
}
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && S.pagina === 'lucro' && S.lucroSel && S.lucroDados) { S.lucroSel = null; desenharLucro(S.lucroDados.d); }
});

registrar('lucro', 'Financeiro', paginaLucro, false);
