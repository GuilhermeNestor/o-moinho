/* Tela Vendas: vendas por turno e forma de pagamento, pessoas por tipo (buffet, rodízio, marmitas...) e
   comparação com os gastos, tudo importado das planilhas de caixa e dos fechamentos do Gourmet (Configurações).
   Quando uma planilha da pasta muda, a tela importa de novo sozinha ao abrir.
   Rotas: GET /api/vendas, POST /api/vendas/importar, POST /api/vendas/turno. */
const pct = v => v == null ? '—' : String(v).replace('.', ',') + '%';
const SEMANA = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];

async function importarVendas(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await api('vendas/importar', {});
    const f = r.fechamentos, partes = [];
    if (r.meses) partes.push(`planilhas: ${r.meses} ${r.meses === 1 ? 'mês' : 'meses'}, ${r.dias} dias`);
    if (f.novos) partes.push(`${f.novos} ${f.novos === 1 ? 'fechamento novo' : 'fechamentos novos'}`);
    avisar(f.problema || (partes.length ? `Importado: ${partes.join(' · ')}.` : 'Nada novo para importar.'), !!f.problema);
    return true;
  } catch (e) { falha(e); return false; } finally { if (btn) btn.disabled = false; }
}

// Média por dia de segunda a sexta, no sábado e no domingo, só com o que está na planilha de caixa.
// Cada média usa os dias em que houve venda (ou pessoas anotadas) naquele turno: dia fechado não puxa para baixo.
function mediasSemana(dias) {
  const media = (lista, valor) => { const v = lista.map(valor).filter(x => x > 0); return v.length ? Math.round(v.reduce((t, x) => t + x, 0) / v.length) : null; };
  return [['Segunda a sexta', [1, 2, 3, 4, 5]], ['Sábado', [6]], ['Domingo', [0]]].map(([nome, quais]) => {
    const lista = dias.filter(x => x.total > 0 && quais.includes(new Date(x.dia + 'T12:00:00').getDay()));
    return {nome, dias: lista.length, total: media(lista, x => x.total), almoco: media(lista, x => x.vendas.almoco),
      janta: media(lista, x => x.vendas.janta), pessoas: media(lista, x => x.total_pessoas)};
  });
}
function painelSemana(dias) {
  const valor = v => v == null ? '—' : brl(v);
  return `<section class="painel" id="vsemana"><h2>Média por dia: semana, sábado e domingo</h2>
    ${tabela(['', '#Dias', '#Vendas por dia', '#Almoço', '#Janta', '#Pessoas por dia'], mediasSemana(dias).map(m => `<tr><td><b>${m.nome}</b></td><td class="n">${m.dias}</td>
      <td class="n"><b>${valor(m.total)}</b></td><td class="n">${valor(m.almoco)}</td><td class="n">${valor(m.janta)}</td><td class="n">${m.pessoas == null ? '—' : num(m.pessoas)}</td></tr>`).join(''))}
    <p class="nota">Da planilha de caixa, sem os eventos. Só contam os dias com venda; vendas por dia inclui café e tarde.</p></section>`;
}
// Parte recolhida da tela; continua aberta quando a tela se redesenha.
const recolhido = (id, titulo, corpo) => `<details class="painel" data-recolhido="${id}" ${S.vendasAbertos?.[id] ? 'open' : ''}><summary><b>${titulo}</b></summary>${corpo}</details>`;

function painelImportacao(im) {
  if (!im.pasta) return `<div class="alerta">Escolha a pasta das planilhas de caixa em <button class="link" data-p="configuracoes">Configurações</button>. O programa lê todas as planilhas dela (e das subpastas) e não altera nenhuma.</div>`;
  const avisos = im.meses.filter(m => m.avisos.length);
  return recolhido('planilhas', `Planilhas de caixa lidas (${im.meses.length})${avisos.length ? ` · avisos em ${avisos.length} ${avisos.length === 1 ? 'mês' : 'meses'}` : ''}`, `
    <div class="acoes" style="margin-top:10px"><button id="vimportar">Importar agora</button></div>
    <p class="nota">Pasta: <span class="chave">${esc(im.pasta)}</span>. Importar de novo substitui o mês inteiro (não duplica). As planilhas nunca são alteradas.</p>
    ${tabela(['Mês', 'Período', 'Planilha', '#Dias', '#Vendas', '#Pessoas', 'Avisos'], im.meses.map(m => `<tr>
      <td><b>${MESES[+m.periodo.slice(5) - 1]} ${m.periodo.slice(0, 4)}</b></td><td>${data(m.inicio)} a ${data(m.fim)}</td>
      <td>${esc(m.arquivo)}<br><small class="muted">${esc(m.aba)} · importada ${esc(quando(m.importado))}</small></td>
      <td class="n">${m.dias}</td><td class="n">${brl(m.total)}</td><td class="n">${num(m.pessoas)}</td>
      <td>${m.avisos.length ? `<span class="tag aberta">${m.avisos.length}</span>` : '<span class="tag paga">ok</span>'}</td></tr>`).join(''), 'Nenhuma planilha importada ainda.')}
    ${avisos.length ? `<details style="margin-top:10px"><summary><b>Avisos da leitura (confira na planilha)</b></summary>
      ${avisos.map(m => `<p><b>${MESES[+m.periodo.slice(5) - 1]} ${m.periodo.slice(0, 4)}</b> (${esc(m.arquivo)})</p><ul>${m.avisos.map(a => `<li><small>${esc(a)}</small></li>`).join('')}</ul>`).join('')}</details>` : ''}
    ${im.ignorados.length ? `<details style="margin-top:10px"><summary><b>Planilhas não usadas (${im.ignorados.length})</b></summary><ul>
      ${im.ignorados.map(x => `<li><small><b>${esc(x.arquivo)}${x.aba ? ' · ' + esc(x.aba) : ''}</b>: ${esc(x.motivo)}</small></li>`).join('')}</ul></details>` : ''}`);
}

const TURNOS_F = {cafe: 'Café', almoco: 'Almoço', tarde: 'Tarde', janta: 'Janta', fora: 'Não comparar'};
const hora = t => String(t).slice(11, 16);

function situacaoFechamento(f) {
  if (f.turno === 'fora') return '<span class="tag">não comparado</span>';
  if (f.planilha === null) return '<span class="tag">esperando a planilha</span>';
  if (Math.abs(f.diferenca_planilha) <= 5) return '<span class="tag paga">igual à planilha</span>';
  return `<span class="tag aberta">diferente da planilha</span><br><small class="muted">planilha ${brl(f.planilha)} (${f.diferenca_planilha > 0 ? '+' : '−'}${brl(Math.abs(f.diferenca_planilha))})</small>`;
}

function painelFechamentos(x) {
  const usados = x.lista.filter(f => f.turno !== 'fora'), avisos = x.lista.filter(f => f.avisos.length);
  if (!x.lista.length && !x.problemas.length) return !x.pasta ? '' : '<section class="painel"><h2>Fechamentos do Gourmet</h2><p class="nota">Nenhum fechamento neste período.</p></section>';
  const descontos = usados.reduce((s, f) => s + f.descontos, 0);
  return recolhido('fechamentos', `Fechamentos do Gourmet (${x.lista.length})`, `
    <p class="nota">Só para conferir: as vendas, as pessoas e o lucro vêm da planilha de caixa. O turno sai do horário do caixa; troque aqui se estiver errado.</p>
    ${tabela(['Caixa', 'Dia', 'Turno', '#Vendas', 'Situação', '#Dinheiro', '#Débito', '#Crédito', '#Pix', '#Pessoas', '#Diferença do caixa'], x.lista.map(f => `<tr>
      <td><b>${f.numero}</b><br><small class="muted">${esc([f.origem, f.usuario.split(' - ')[0].toLowerCase()].filter(Boolean).join(' · '))}</small></td>
      <td>${data(f.dia)}<br><small class="muted">${hora(f.abertura)} às ${hora(f.fechamento)}</small></td>
      <td><select data-fech="${f.id}" aria-label="Turno do caixa ${f.numero}">${Object.entries(TURNOS_F).map(([v, t]) => `<option value="${v}" ${v === f.turno ? 'selected' : ''}>${t}</option>`).join('')}</select></td>
      <td class="n"><b>${brl(f.vendido)}</b></td><td>${situacaoFechamento(f)}</td><td class="n">${brl(f.dinheiro)}</td><td class="n">${brl(f.debito)}</td><td class="n">${brl(f.credito)}</td><td class="n">${brl(f.pix)}</td>
      <td class="n">${num(f.buffet + f.rodizio + f.chuleta + f.marmita)}${f.meias ? `<br><small class="muted">${f.meias} meias</small>` : ''}</td>
      <td class="n">${brl(f.diferenca)}</td></tr>`).join(''), 'Nenhum fechamento neste período.')}
    ${avisos.length ? `<details style="margin-top:10px" open><summary><b>Avisos da leitura</b></summary><ul>${avisos.map(f => f.avisos.map(a => `<li><small><b>Caixa ${f.numero}</b>: ${esc(a)}</small></li>`).join('')).join('')}</ul></details>` : ''}
    ${x.problemas.length ? `<details style="margin-top:10px"><summary><b>Arquivos não usados (${x.problemas.length})</b></summary><ul>${x.problemas.map(p => `<li><small><b>${esc(p.arquivo)}</b>: ${esc(p.motivo)}</small></li>`).join('')}</ul></details>` : ''}
    ${x.produtos.length ? `<details style="margin-top:10px"><summary><b>Produtos vendidos (${x.produtos.length})</b></summary>
      ${tabela(['Código', 'Produto', '#Quantidade', '#Total', '#Preço médio'], x.produtos.map(p => `<tr><td>${esc(p.codigo)}</td><td>${esc(p.nome)}</td>
        <td class="n">${num(p.qtd)}</td><td class="n">${brl(p.total)}</td><td class="n">${p.qtd ? brl(Math.round(p.total / p.qtd)) : '—'}</td></tr>`).join(''))}</details>` : ''}
    ${descontos ? `<p class="nota">Descontos dados no período: <b>${brl(descontos)}</b></p>` : ''}`);
}

async function paginaVendas() {
  const p = periodoFin(), buscar = () => api('vendas?' + qs(p));
  let d = await buscar();
  if (d.importacao.pendente && !S.vendasImportando) {   // planilha nova ou alterada
    S.vendasImportando = true;
    try { if (await importarVendas()) d = await buscar(); } finally { S.vendasImportando = false; }
  }
  if (S.pagina !== 'vendas' || qs(p) !== qs(periodoFin())) return;   // trocou de aba ou de mês enquanto carregava
  const g = d.gastos, im = d.importacao;
  const maxTurno = Math.max(1, ...d.turnos.map(t => t.total)), maxPessoas = Math.max(1, ...d.pessoas.map(p => p.quantidade));
  const sem = !d.total && !d.total_pessoas && !d.eventos.length;
  conteudo.innerHTML = `
    ${sem ? `<p class="vazio">Nenhuma venda importada neste período.</p>` : `
    <div class="cards">
      <div class="card"><small>Vendas no período</small><strong>${brl(d.total)}</strong><small>${d.dias_venda} ${d.dias_venda === 1 ? 'dia' : 'dias'} com venda${d.total_eventos ? ` · ${brl(d.total_eventos)} de eventos` : ''}</small></div>
      <div class="card"><small>Pessoas atendidas</small><strong>${num(d.total_pessoas)}</strong><small>buffet, rodízio, chuleta, janta e marmitas</small></div>
      <div class="card"><small>Venda por pessoa</small><strong>${d.venda_por_pessoa == null ? '—' : brl(d.venda_por_pessoa)}</strong><small>vendas do almoço e da janta ÷ pessoas</small></div>
    </div>
    ${g.incompleto ? `<div class="alerta">As compras ${g.primeira_compra ? `só estão no programa a partir de ${data(g.primeira_compra)}` : 'ainda não estão no programa'}: neste período não dá para comparar gastos com vendas.</div>` : `<div class="cards">
      <div class="card"><small>Compras ÷ vendas</small><strong>${pct(g.compras_pct)}</strong><small>${brl(g.compras)} em compras lançadas no programa</small></div>
      <div class="card"><small>Pessoal ÷ vendas</small><strong>${pct(g.pessoal_pct)}</strong><small>${brl(g.pessoal)} em folha e extras</small></div>
      <div class="card"><small>Vendas − gastos lançados</small><strong class="${g.resultado < 0 ? 'sobe' : ''}">${brl(g.resultado)}</strong><small>não é o lucro: aqui contam as compras do mês, pagas ou não. Veja a aba Lucro</small></div>
    </div>`}
    ${d.fila ? `<div class="alerta">Ainda há ${d.fila} ${d.fila === 1 ? 'nota esperando' : 'notas esperando'} consulta na fila: as compras do período podem estar incompletas.</div>` : ''}
    <div class="duas">
      <section class="painel"><h2>Vendas por turno</h2>${d.turnos.map(t => `<div class="barra"><div class="entre"><span class="rot">${t.nome}</span><b>${brl(t.total)}</b></div>
        <div class="trilho"><span style="width:${t.total / maxTurno * 100}%"></span></div><small class="muted">${d.total_turnos ? Math.round(t.total / d.total_turnos * 100) : 0}% · dinheiro ${brl(t.dinheiro)} · débito ${brl(t.debito)} · crédito ${brl(t.credito)} · pix ${brl(t.pix)}</small></div>`).join('')}
        <p class="nota">Total por forma: dinheiro ${brl(d.formas.dinheiro)} · débito ${brl(d.formas.debito)} · crédito ${brl(d.formas.credito)} · pix ${brl(d.formas.pix)}</p></section>
      <section class="painel"><h2>Pessoas por tipo</h2>${d.pessoas.map(p => `<div class="barra"><div class="entre"><span class="rot">${p.nome}</span><b>${num(p.quantidade)}</b></div>
        <div class="trilho"><span style="width:${p.quantidade / maxPessoas * 100}%"></span></div><small class="muted">${d.total_pessoas ? Math.round(p.quantidade / d.total_pessoas * 100) : 0}%${d.dias_pessoas ? ` · média de ${num(Math.round(p.quantidade / d.dias_pessoas * 10) / 10)} por dia` : ''}</small></div>`).join('')}</section>
    </div>
    ${painelSemana(d.dias)}
    ${d.eventos.length ? `<section class="painel"><div class="entre"><h2>Eventos e lançamentos a mais</h2><b>${brl(d.total_eventos)}</b></div>
      <p class="nota">Vêm da aba a mais no fim de cada planilha de caixa. Eventos entram no total de vendas; linhas com HAVER são valores a receber e não entram.</p>
      ${tabela(['Mês', 'Dia', 'Descrição', '#Valor', ''], d.eventos.map(e => `<tr><td>${MESES[+e.periodo.slice(5) - 1]} ${e.periodo.slice(0, 4)}</td><td>${e.dia ? data(e.dia) : '—'}</td>
        <td>${esc(e.descricao)}<br><small class="muted">${esc(e.arquivo)} · ${esc(e.aba)}</small></td><td class="n">${brl(e.valor)}</td>
        <td>${e.tipo === 'haver' ? '<span class="tag aberta">a receber · não somado</span>' : '<span class="tag paga">evento</span>'}</td></tr>`).join(''))}
      ${d.a_receber ? `<p class="nota">A receber (HAVER): <b>${brl(d.a_receber)}</b></p>` : ''}</section>` : ''}
    ${recolhido('dias', `Por dia (${d.dias.length})`, tabela(['Dia', '#Café', '#Almoço', '#Tarde', '#Janta', '#Total', '#Buffet', '#Rodízio', '#Marmitas', '#Chuleta', '#Janta (pessoas)'], d.dias.map(x => `<tr>
        <td>${data(x.dia)} <small class="muted">${SEMANA[new Date(x.dia + 'T12:00:00').getDay()]}</small></td>
        <td class="n">${brl(x.vendas.cafe)}</td><td class="n">${brl(x.vendas.almoco)}</td><td class="n">${brl(x.vendas.tarde)}</td><td class="n">${brl(x.vendas.janta)}</td><td class="n"><b>${brl(x.total)}</b></td>
        <td class="n">${x.pessoas.buffet}</td><td class="n">${x.pessoas.rodizio}</td><td class="n">${x.pessoas.marmita_almoco + x.pessoas.marmita_janta}</td><td class="n">${x.pessoas.chuleta}</td><td class="n">${x.pessoas.janta}</td></tr>`).join('')))}`}
    ${painelFechamentos(d.fechamentos)}
    ${painelImportacao(im)}`;
  conteudo.querySelectorAll('[data-fech]').forEach(s => s.addEventListener('change', async () => {
    try { await api('vendas/turno', {id: +s.dataset.fech, turno: s.value}); avisar('Turno trocado.'); } catch (e) { falha(e); }
    manterRolagem(paginaVendas);
  }));
  conteudo.querySelectorAll('[data-recolhido]').forEach(x => x.addEventListener('toggle', () => {
    S.vendasAbertos = {...S.vendasAbertos, [x.dataset.recolhido]: x.open};
  }));
  const b = $('#vimportar');
  if (b) b.onclick = async () => { if (await importarVendas(b)) manterRolagem(paginaVendas); };
}

registrar('vendas', 'Vendas', paginaVendas);
