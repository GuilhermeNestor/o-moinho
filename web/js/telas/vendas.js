/* Tela Vendas: o mês num calendário. No alto, o total e a média de semana, sábado e domingo; no meio, cada dia pintado
   conforme o comum daquele dia da semana (normal, calculado no servidor) e, ao lado, o detalhe do que foi clicado;
   embaixo, quanta gente esperar e as próximas datas fortes. Tudo vem das planilhas de caixa.
   Período ainda sem venda lida: a mesma tela mostra o esperado de cada dia (d.comum), tracejado e sem cor.
   "Ano todo" troca o calendário por um quadro de meses. Quando uma planilha muda, a tela importa de novo ao abrir.
   As planilhas lidas e os fechamentos do Gourmet ficam em Configurações (leituras.js).
   Rotas: GET /api/vendas, POST /api/vendas/importar. */
const SEMANA = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'], ORDEM_SEMANA = [1, 2, 3, 4, 5, 6, 0];
const DIA_SEMANA = ['Domingo', 'Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado'];
const GRUPOS_SEMANA = {semana: ['Segunda a sexta', [1, 2, 3, 4, 5]], sabado: ['Sábado', [6], 'Os sábados'], domingo: ['Domingo', [0], 'Os domingos']};
const FORMAS_VENDA = [['dinheiro', 'Dinheiro', '#2a78d6'], ['pix', 'Pix', '#1baf7a'], ['debito', 'Débito', '#eda100'], ['credito', 'Crédito', '#4a3aa7']];
const TIPOS_PESSOA = [['Buffet', ['buffet']], ['Rodízio', ['rodizio']], ['Marmitas', ['marmita_almoco', 'marmita_janta']], ['Chuleta', ['chuleta']], ['Janta', ['janta']]];

const reaisInteiros = v => 'R$ ' + Math.round(v / 100).toLocaleString('pt-BR');            // sem centavos
const milhar = v => v >= 1e5 ? `${(v / 1e5).toLocaleString('pt-BR', {maximumFractionDigits: 1})}<u> mil</u>` : reaisInteiros(v);
const nomeDoMes = m => MESES[+m.slice(5) - 1];
const diaDaSemana = dia => new Date(dia + 'T12:00:00').getDay();
const diaMes = dia => dia.slice(8, 10) + '/' + dia.slice(5, 7);
const somaDe = (lista, f) => lista.reduce((t, x) => t + f(x), 0);
const mediaDe = lista => lista.length ? somaDe(lista, x => x) / lista.length : 0;
function outroDia(dia, n) { const d = new Date(dia + 'T12:00:00'); d.setDate(d.getDate() + n); return iso(d); }

// Forte ou fraco em relação ao comum daquele dia da semana: [classe, sinal, em palavras].
function forcaDoDia(x) {
  if (!x.normal) return ['normal', '', 'sem dia parecido para comparar'];
  const r = x.total / x.normal;
  return r >= 1.3 ? ['forte2', '▲', 'bem acima do comum'] : r >= 1.15 ? ['forte1', '▲', 'acima do comum'] : r > .85 ? ['normal', '', 'normal']
    : r > .7 ? ['fraco1', '▼', 'abaixo do comum'] : ['fraco2', '▼', 'bem abaixo do comum'];
}
function comparacaoDoDia(x) {
  if (!x.normal) return 'Ainda não há dia parecido para comparar';
  const r = x.total / x.normal, w = diaDaSemana(x.dia), nome = DIA_SEMANA[w].toLowerCase(), um = w === 0 || w === 6 ? 'um' : 'uma', comum = `(${reaisInteiros(x.normal)})`;
  if (r >= 1.5) return `${r.toLocaleString('pt-BR', {maximumFractionDigits: 1})} vezes ${um} ${nome} comum ${comum}`;
  if (r > .85 && r < 1.15) return `Dentro do comum para ${um} ${nome} ${comum}`;
  return `${Math.round(Math.abs(r - 1) * 100)}% ${r > 1 ? 'acima' : 'abaixo'} de ${um} ${nome} comum ${comum}`;
}

// O que está escolhido: {dia}, {grupo} ou {mes}. Vale só para o período aberto.
const escolhido = () => S.vendaSel?.periodo === qs(periodoFin()) ? S.vendaSel : null;
const estaEscolhido = (tipo, valor) => escolhido()?.[tipo] === valor;

// Sem venda lida no período, a tela usa o esperado de cada dia no lugar das vendas.
const soEsperado = d => !d.total && !d.total_pessoas && d.comum.length > 0;
const diasDaTela = d => soEsperado(d) ? d.comum : d.dias;
// Os dias de um grupo (semana, sábado, domingo). No esperado, data especial não conta como dia comum.
const doGrupo = (d, id) => diasDaTela(d).filter(x => x.total > 0 && GRUPOS_SEMANA[id][1].includes(diaDaSemana(x.dia)) && !(soEsperado(d) && x.especial));
const nomeDoPeriodo = () => vendasAno() ? mesFin().slice(0, 4) : nomeDoMes(mesFin()).toLowerCase();

function destaqueVendas(d) {
  const p = periodoFin();
  if (soEsperado(d)) {
    const m = mesDoDia(d.ultima_venda), ano = m.slice(0, 4) === mesFin().slice(0, 4) ? '' : ` de ${m.slice(0, 4)}`;
    return `<section class="painel vheroi vsem"><span>${vendasAno() ? 'Ano de ' + nomeDoPeriodo() : nomeDoMes(mesFin())} (${diaMes(p.inicio)} a ${diaMes(p.fim)})</span>
      <strong>Vendas ainda não lidas</strong><span>O que aparece abaixo é só o esperado, pelo comum. Não é venda.</span>
      <div class="acoes"><button type="button" id="vultimo">Ver ${nomeDoMes(m).toLowerCase()}${ano}</button><button type="button" class="link vleituras">Ver planilhas lidas</button></div></section>`;
  }
  const comVenda = d.dias.filter(x => x.total > 0), doms = comVenda.filter(x => diaDaSemana(x.dia) === 0);
  const ultimo = comVenda[0]?.dia, parte = d.total_turnos ? Math.round(somaDe(doms, x => x.total) / d.total_turnos * 100) : 0;
  const de = vendasAno() ? 'do ano' : 'do mês';
  const frase = !doms.length ? '' : doms.length === 1 ? `O domingo fez ${parte}% ${de}` : `Os ${doms.length} domingos fizeram ${parte}% ${de}`;
  return `<section class="painel vheroi"><span>Vendido em ${nomeDoPeriodo()} (${diaMes(p.inicio)} a ${diaMes(ultimo && ultimo < p.fim ? ultimo : p.fim)})</span>
      <strong>${reaisInteiros(d.total)}</strong><span>${frase}</span></section>`;
}
function topoVendas(d) {
  const esp = soEsperado(d);
  return `<div class="vtopo">${destaqueVendas(d)}
    ${Object.entries(GRUPOS_SEMANA).map(([id, [nome]]) => {
      const lista = doGrupo(d, id), pes = lista.filter(x => x.total_pessoas).map(x => x.total_pessoas);
      return `<button type="button" class="painel vmedia ${esp ? 'esperado' : ''} ${estaEscolhido('grupo', id) ? 'sel' : ''}" data-grupo-dia="${id}" ${lista.length ? '' : 'disabled'}><small>${nome}, ${esp ? 'o comum' : 'por dia'}</small>
        <strong>${lista.length ? reaisInteiros(mediaDe(lista.map(x => x.total))) : '—'}</strong><small>${pes.length ? `${num(Math.round(mediaDe(pes)))} pessoas por dia` : 'pessoas não anotadas'}</small></button>`; }).join('')}</div>`;
}

function calendarioVendas(d) {
  const p = periodoFin(), esp = soEsperado(d), por = new Map(diasDaTela(d).map(x => [x.dia, x])), ultimo = d.dias[0]?.dia || '';
  let cel = '';
  for (let s = outroDia(p.inicio, -((diaDaSemana(p.inicio) + 6) % 7)); s <= p.fim; s = outroDia(s, 1)) {
    const x = por.get(s);
    if (s < p.inicio) { cel += '<span></span>'; continue; }
    if (!x?.total) { cel += `<div class="vdia vazio"><small>${s.slice(8)}</small><em>${s <= ultimo ? 'sem venda' : esc(x?.especial || '')}</em></div>`; continue; }
    const [classe, sinal, texto] = esp ? ['esperado', '', 'esperado, ainda sem venda lida'] : forcaDoDia(x);
    const sel = estaEscolhido('dia', s) || GRUPOS_SEMANA[escolhido()?.grupo]?.[1].includes(diaDaSemana(s));
    cel += `<button type="button" class="vdia ${classe} ${sel ? 'sel' : ''}" data-dia="${s}" title="${esc(x.especial)}" aria-label="${DIA_SEMANA[diaDaSemana(s)]}, ${diaMes(s)}${x.especial ? ', ' + esc(x.especial) : ''}: ${reaisInteiros(x.total)}, ${texto}">
      <small>${s.slice(8)}<b>${sinal}</b></small><strong>${milhar(x.total)}</strong><em>${esc(x.especial.replace('Consciência', 'Consc.'))}</em></button>`;
  }
  const legenda = esp ? '<i class="esperado"></i>esperado, pelo comum das últimas 12 semanas'
    : 'Comparado ao mesmo dia da semana: <i class="forte2"></i>▲ forte <i class="normal"></i>normal <i class="fraco2"></i>▼ fraco';
  return `<section class="painel vcal"><div class="entre vcab"><h2>${esp ? 'O que esperar de cada dia' : 'Como foi cada dia'}</h2><span class="nota vlegenda">${legenda}</span></div>
    <div class="vgrade">${ORDEM_SEMANA.map(w => `<b>${SEMANA[w]}</b>`).join('')}${cel}</div></section>`;
}
function mesesVendas(d) {
  const grupos = new Map(), esp = soEsperado(d);
  diasDaTela(d).filter(x => x.total > 0).forEach(x => { const m = mesDoDia(x.dia); grupos.set(m, [...(grupos.get(m) || []), x]); });
  const ano = mesFin().slice(0, 4), totais = new Map([...grupos].map(([m, l]) => [m, somaDe(l, x => x.total)])), maior = Math.max(1, ...totais.values());
  return `<section class="painel vcal"><h2 class="vcab">${esp ? 'O que esperar de cada mês' : 'Como foi cada mês'}</h2><div class="vmeses">${MESES.map((nome, i) => {
    const m = `${ano}-${String(i + 1).padStart(2, '0')}`, l = grupos.get(m);
    if (!l) return `<div class="vmes vazio"><small>${nome}</small><em>sem vendas</em></div>`;
    return `<button type="button" class="vmes ${esp ? 'esperado' : ''} ${estaEscolhido('mes', m) ? 'sel' : ''}" data-mes="${m}"><small>${nome}${esp ? ', esperado' : ''}</small><strong>${reaisInteiros(totais.get(m))}</strong>
      <span class="trilho"><span style="width:${totais.get(m) / maior * 100}%"></span></span><small>${reaisInteiros(totais.get(m) / l.length)} por dia</small></button>`; }).join('')}</div>
    <p class="nota">${esp ? 'Pelo comum das últimas 12 semanas. Não é venda.' : 'Sem os eventos.'}</p></section>`;
}

// A frase de um dia sem venda lida: de onde vem o número e, em data especial, quanto foi da última vez.
function explicacaoDoEsperado(x) {
  const w = diaDaSemana(x.dia), um = w === 0 || w === 6 ? 'um' : 'uma', nome = DIA_SEMANA[w].toLowerCase();
  if (!x.especial) return `Pelo comum de ${um} ${nome} nas últimas 12 semanas`;
  return `Data especial: o comum de ${um} ${nome} pode não valer.`
    + (x.ultima ? ` Da última vez foram ${reaisInteiros(x.ultima.total)}, em ${data(x.ultima.dia)}.` : '');
}
function detalheVendas(d) {
  const sel = escolhido(), ano = vendasAno(), esp = soEsperado(d), dias = diasDaTela(d);
  let lista = dias, titulo = ano ? 'Ano inteiro' : 'Mês inteiro', nota = '';
  if (sel?.dia) {
    lista = dias.filter(x => x.dia === sel.dia);
    titulo = `${DIA_SEMANA[diaDaSemana(sel.dia)]}, ${diaMes(sel.dia)}${lista[0].especial ? ' · ' + esc(lista[0].especial) : ''}`;
    nota = esp ? explicacaoDoEsperado(lista[0]) : comparacaoDoDia(lista[0]);
  } else if (sel) {
    lista = sel.mes ? dias.filter(x => x.total > 0 && mesDoDia(x.dia) === sel.mes) : doGrupo(d, sel.grupo);
    titulo = sel.mes ? nomeDoMes(sel.mes) : GRUPOS_SEMANA[sel.grupo][2] || GRUPOS_SEMANA[sel.grupo][0];
    nota = `${lista.length} ${lista.length === 1 ? 'dia' : 'dias'} · média de ${reaisInteiros(mediaDe(lista.map(x => x.total)))}`;
  } else nota = (d.total_eventos ? `Sem ${reaisInteiros(d.total_eventos)} de evento, que não tem horário. ` : '')
    + (esp ? 'Pelo comum das últimas 12 semanas. ' : '') + `Clique em um ${ano ? 'mês' : 'dia'} para ver só ele`;
  const total = somaDe(lista, x => x.total), pessoas = somaDe(lista, x => x.total_pessoas);
  const turnos = [['Almoço', 'almoco'], ['Tarde', 'tarde'], ['Janta', 'janta'], ['Café', 'cafe']].map(([n, k]) => [n, somaDe(lista, x => x.vendas[k])]);
  const formas = FORMAS_VENDA.map(([k, n, c]) => [n, somaDe(lista, x => somaDe(Object.values(x.formas), t => t[k])), c]);
  const maior = Math.max(1, ...turnos.map(t => t[1]));
  return `<section class="painel vdet ${esp ? 'esperado' : ''}" aria-live="polite"><div class="entre"><h2>${titulo}</h2>${sel ? `<button type="button" class="link" id="vvoltar">Voltar ao ${ano ? 'ano' : 'mês'}</button>` : ''}</div>
    <strong class="vvalor">${esp ? '<small>esperado</small> ' : ''}${reaisInteiros(total)}</strong><span class="nota">${nota}</span>
    ${sel?.mes ? `<div><button type="button" class="link" id="vabrirmes">Abrir o calendário deste mês</button></div>` : ''}
    <h3>${esp ? 'Em que horário costuma vender' : 'Em que horário vendeu'}</h3>${turnos.map(([n, v]) => `<div class="entre vturno"><span>${n}</span><b>${reaisInteiros(v)}</b></div><div class="trilho"><span style="width:${v / maior * 100}%"></span></div>`).join('')}
    <h3>${esp ? 'Como costumam pagar' : 'Como pagaram'}</h3><div class="vpagou">${formas.filter(f => f[1] > 0).map(([n, v, c]) => `<i title="${n}: ${reaisInteiros(v)}" style="flex:${v};background:${c}"></i>`).join('')}</div>
    <div class="vpares">${formas.map(([n, v, c]) => `<span title="${reaisInteiros(v)}"><u><i style="background:${c}"></i>${n}</u><b>${total ? Math.round(v / total * 100) : 0}%</b></span>`).join('')}</div>
    ${pessoas ? `<h3>${num(pessoas)} ${pessoas === 1 ? 'pessoa' : 'pessoas'}${esp ? ' esperadas' : ''}</h3>
    <div class="vpares vgente">${TIPOS_PESSOA.map(([n, k]) => `<span>${n}<b>${num(somaDe(lista, x => somaDe(k, t => x.pessoas[t])))}</b></span>`).join('')}</div>` : '<h3>Pessoas não anotadas</h3>'}</section>`;
}

function esperarVendas(d) {
  if (!d.semana.length) return '';
  const maior = Math.max(1, ...d.semana.map(x => x.pessoas || 0)), v = x => x == null ? '—' : num(x);
  return `<section class="painel"><h2>Quanta gente esperar</h2><span class="nota">O comum nas últimas 12 semanas, sem feriados. Ajuda na escala e nas compras.</span>
    <div class="vsemana">${d.semana.map((x, i) => `<div class="${i === 6 ? 'dom' : ''}"><div class="vbarra"><strong>${v(x.pessoas)}</strong><i style="height:${(x.pessoas || 0) / maior * 72}px"></i></div>
      <b>${SEMANA[ORDEM_SEMANA[i]]}</b><small>${x.dias ? `de ${v(x.de)} a ${v(x.ate)}` : ''}</small><span>${v(x.buffet)} buffet<br>${v(x.rodizio)} rodízio<br>${v(x.marmita)} marmita</span></div>`).join('')}</div></section>`;
}
function datasVendas(d) {
  if (!d.proximas.length) return '';
  return `<section class="painel"><h2>Próximas datas fortes</h2><span class="nota">O que venderam da última vez</span>
    <table class="vdatas"><tbody>${d.proximas.map(x => `<tr><td><b>${esc(x.nome === 'Carnaval' ? 'Carnaval (terça)' : x.nome)}</b><small>${data(x.dia)} · ${SEMANA[diaDaSemana(x.dia)]}</small></td>
      <td class="n"><b>${reaisInteiros(x.total)}</b><small>${x.pessoas ? num(x.pessoas) + ' pessoas' : 'pessoas não anotadas'}</small></td></tr>`).join('')}</tbody></table></section>`;
}
function eventosVendas(d) {
  if (!d.eventos.length) return '';
  return `<section class="painel"><h2>Eventos</h2><span class="nota">Vêm da última aba da planilha de caixa. O que está a receber não entra no total.</span>
    ${tabela(['Mês', 'Dia', 'Descrição', '#Valor', ''], d.eventos.map(e => `<tr><td>${nomeDoMes(e.periodo)} ${e.periodo.slice(0, 4)}</td><td>${e.dia ? data(e.dia) : '—'}</td><td>${esc(e.descricao)}</td>
      <td class="n">${brl(e.valor)}</td><td>${e.tipo === 'haver' ? '<span class="tag aberta">a receber</span>' : '<span class="tag paga">no total</span>'}</td></tr>`).join(''))}</section>`;
}
function rodapeVendas(im, semLeitura) {
  const link = texto => `<button type="button" class="link vleituras">${texto}</button>`;
  if (!im.pasta) return `<div class="alerta">Escolha a pasta das planilhas de caixa em ${link('Configurações')}. O programa só lê: não altera nenhuma.</div>`;
  if (im.pendente) return `<div class="alerta">Uma planilha de caixa mudou e não foi lida. Os números podem estar atrasados. ${link('Ver em Configurações')}</div>`;
  if (semLeitura) return '';   // o destaque do alto já leva às planilhas lidas
  const p = periodoFin(), avisos = somaDe(im.meses.filter(m => m.fim >= p.inicio && m.inicio <= p.fim), m => m.avisos.length);
  return `<p class="nota">Números da planilha de caixa${avisos ? `, com ${avisos} ${avisos === 1 ? 'aviso' : 'avisos'} de leitura` : ''}. ${link('Ver planilhas lidas')}</p>`;
}

function desenharVendas(d) {
  // Sem nenhuma venda em lugar nenhum não há o que esperar: fica só o aviso.
  const vazio = !d.total && !d.total_pessoas && !d.eventos.length && !d.comum.length;
  conteudo.innerHTML = `${vazio ? '<p class="vazio">Nenhuma venda importada neste período.</p>' : `${topoVendas(d)}
    <div class="vduas">${vendasAno() ? mesesVendas(d) : calendarioVendas(d)}${detalheVendas(d)}</div>`}
    <div class="vduas">${esperarVendas(d)}${datasVendas(d)}</div>${eventosVendas(d)}${rodapeVendas(d.importacao, soEsperado(d))}`;
  const escolher = (tipo, valor, seletor) => {
    S.vendaSel = !tipo || estaEscolhido(tipo, valor) ? null : {periodo: qs(periodoFin()), [tipo]: valor};
    manterRolagem(() => desenharVendas(d)); if (seletor) $(seletor)?.focus({preventScroll: true});
  };
  conteudo.querySelectorAll('[data-dia]').forEach(b => { b.onclick = () => escolher('dia', b.dataset.dia, `[data-dia="${b.dataset.dia}"]`); });
  conteudo.querySelectorAll('[data-mes]').forEach(b => { b.onclick = () => escolher('mes', b.dataset.mes, `[data-mes="${b.dataset.mes}"]`); });
  conteudo.querySelectorAll('[data-grupo-dia]').forEach(b => { b.onclick = () => escolher('grupo', b.dataset.grupoDia, `[data-grupo-dia="${b.dataset.grupoDia}"]`); });
  if ($('#vvoltar')) $('#vvoltar').onclick = () => escolher();
  if ($('#vabrirmes')) $('#vabrirmes').onclick = () => { const [y, m] = escolhido().mes.split('-').map(Number); trocarMesFin(y, m - 1); };
  if ($('#vultimo')) $('#vultimo').onclick = () => { const [y, m] = mesDoDia(d.ultima_venda).split('-').map(Number); trocarMesFin(y, m - 1); };
  conteudo.querySelectorAll('.vleituras').forEach(b => { b.onclick = () => { S.verLeituras = true; ir('configuracoes'); }; });
  conteudo.onkeydown = e => { if (e.key === 'Escape' && S.pagina === 'vendas' && escolhido()) escolher(); };
}

async function paginaVendas() {
  const p = periodoFin(), buscar = () => api('vendas?' + qs(p));
  let d = await buscar();
  if (d.importacao.pendente && !S.vendasImportando) {   // planilha nova ou alterada
    S.vendasImportando = true;
    try { if (await importarVendas()) d = await buscar(); } finally { S.vendasImportando = false; }
  }
  if (S.pagina !== 'vendas' || qs(p) !== qs(periodoFin())) return;   // trocou de aba ou de mês enquanto carregava
  desenharVendas(d);
}

registrar('vendas', 'Vendas', paginaVendas);
