/* Planilhas de caixa lidas e fechamentos do Gourmet (só para conferir): aparecem em Configurações.
   importarVendas() também é usada pelas telas Vendas e Lucro.
   Rotas: GET /api/vendas/leituras, POST /api/vendas/importar, POST /api/vendas/turno. */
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

function painelImportacao(im) {
  if (!im.pasta) return `<div class="alerta">Escolha a pasta das planilhas de caixa acima. O programa lê todas as planilhas dela (e das subpastas) e não altera nenhuma.</div>`;
  const avisos = im.meses.filter(m => m.avisos.length);
  return `<section class="painel" id="cfplanilhas"><div class="entre"><h2>Planilhas de caixa lidas</h2><button id="vimportar">Importar agora</button></div>
    <p class="nota">Pasta: <span class="chave">${esc(im.pasta)}</span>. Importar de novo substitui o mês inteiro (não duplica). As planilhas nunca são alteradas.</p>
    ${tabela(['Mês', 'Período', 'Planilha', '#Dias', '#Vendas', '#Pessoas', 'Avisos'], im.meses.map(m => `<tr>
      <td><b>${MESES[+m.periodo.slice(5) - 1]} ${m.periodo.slice(0, 4)}</b></td><td>${data(m.inicio)} a ${data(m.fim)}</td>
      <td>${esc(m.arquivo)}<br><small class="muted">${esc(m.aba)} · importada ${esc(quando(m.importado))}</small></td>
      <td class="n">${m.dias}</td><td class="n">${brl(m.total)}</td><td class="n">${num(m.pessoas)}</td>
      <td>${m.avisos.length ? `<span class="tag aberta">${m.avisos.length}</span>` : '<span class="tag paga">ok</span>'}</td></tr>`).join(''), 'Nenhuma planilha importada ainda.')}
    ${avisos.length ? `<details style="margin-top:10px"><summary><b>Avisos da leitura (confira na planilha)</b></summary>
      ${avisos.map(m => `<p><b>${MESES[+m.periodo.slice(5) - 1]} ${m.periodo.slice(0, 4)}</b> (${esc(m.arquivo)})</p><ul>${m.avisos.map(a => `<li><small>${esc(a)}</small></li>`).join('')}</ul>`).join('')}</details>` : ''}
    ${im.ignorados.length ? `<details style="margin-top:10px"><summary><b>Planilhas não usadas (${im.ignorados.length})</b></summary><ul>
      ${im.ignorados.map(x => `<li><small><b>${esc(x.arquivo)}${x.aba ? ' · ' + esc(x.aba) : ''}</b>: ${esc(x.motivo)}</small></li>`).join('')}</ul></details>` : ''}
  </section>`;
}

const TURNOS_F = {cafe: 'Café', almoco: 'Almoço', tarde: 'Tarde', janta: 'Janta', fora: 'Não comparar'};
const hora = t => String(t).slice(11, 16);

function situacaoFechamento(f) {
  if (f.turno === 'fora') return '<span class="tag">não comparado</span>';
  if (f.planilha === null) return '<span class="tag">esperando a planilha</span>';
  if (Math.abs(f.diferenca_planilha) <= 5) return '<span class="tag paga">igual à planilha</span>';
  return `<span class="tag aberta">diferente da planilha</span><br><small class="muted">planilha ${brl(f.planilha)} (${f.diferenca_planilha > 0 ? '+' : '−'}${brl(Math.abs(f.diferenca_planilha))})</small>`;
}

function painelFechamentos(x, dias) {
  const usados = x.lista.filter(f => f.turno !== 'fora'), avisos = x.lista.filter(f => f.avisos.length);
  if (!x.lista.length && !x.problemas.length) return !x.pasta ? '' : '<section class="painel"><h2>Fechamentos do Gourmet lidos</h2><p class="nota">Nenhum fechamento nos últimos dias.</p></section>';
  const descontos = usados.reduce((s, f) => s + f.descontos, 0);
  return `<section class="painel"><h2>Fechamentos do Gourmet lidos</h2>
    <p class="nota">Últimos ${dias} dias. Só para conferir: as vendas, as pessoas e o lucro vêm da planilha de caixa. O turno sai do horário do caixa; troque aqui se estiver errado.</p>
    ${tabela(['Caixa', 'Dia', 'Turno', '#Vendas', 'Situação', '#Dinheiro', '#Débito', '#Crédito', '#Pix', '#Pessoas', '#Diferença do caixa'], x.lista.map(f => `<tr>
      <td><b>${f.numero}</b><br><small class="muted">${esc([f.origem, f.usuario.split(' - ')[0].toLowerCase()].filter(Boolean).join(' · '))}</small></td>
      <td>${data(f.dia)}<br><small class="muted">${hora(f.abertura)} às ${hora(f.fechamento)}</small></td>
      <td><select data-fech="${f.id}" aria-label="Turno do caixa ${f.numero}">${Object.entries(TURNOS_F).map(([v, t]) => `<option value="${v}" ${v === f.turno ? 'selected' : ''}>${t}</option>`).join('')}</select></td>
      <td class="n"><b>${brl(f.vendido)}</b></td><td>${situacaoFechamento(f)}</td><td class="n">${brl(f.dinheiro)}</td><td class="n">${brl(f.debito)}</td><td class="n">${brl(f.credito)}</td><td class="n">${brl(f.pix)}</td>
      <td class="n">${num(f.buffet + f.rodizio + f.chuleta + f.marmita)}${f.meias ? `<br><small class="muted">${f.meias} meias</small>` : ''}</td>
      <td class="n">${brl(f.diferenca)}</td></tr>`).join(''), 'Nenhum fechamento nos últimos dias.')}
    ${avisos.length ? `<details style="margin-top:10px" open><summary><b>Avisos da leitura</b></summary><ul>${avisos.map(f => f.avisos.map(a => `<li><small><b>Caixa ${f.numero}</b>: ${esc(a)}</small></li>`).join('')).join('')}</ul></details>` : ''}
    ${x.problemas.length ? `<details style="margin-top:10px"><summary><b>Arquivos não usados (${x.problemas.length})</b></summary><ul>${x.problemas.map(p => `<li><small><b>${esc(p.arquivo)}</b>: ${esc(p.motivo)}</small></li>`).join('')}</ul></details>` : ''}
    ${x.produtos.length ? `<details style="margin-top:10px"><summary><b>Produtos vendidos (${x.produtos.length})</b></summary>
      ${tabela(['Código', 'Produto', '#Quantidade', '#Total', '#Preço médio'], x.produtos.map(p => `<tr><td>${esc(p.codigo)}</td><td>${esc(p.nome)}</td>
        <td class="n">${num(p.qtd)}</td><td class="n">${brl(p.total)}</td><td class="n">${p.qtd ? brl(Math.round(p.total / p.qtd)) : '—'}</td></tr>`).join(''))}</details>` : ''}
    ${descontos ? `<p class="nota">Descontos dados: <b>${brl(descontos)}</b></p>` : ''}</section>`;
}

async function carregarLeituras() {
  const alvo = $('#cfleituras'); if (!alvo) return;
  let d; try { d = await api('vendas/leituras'); } catch (e) { alvo.innerHTML = `<div class="alerta">${esc(e.message)}</div>`; return; }
  alvo.innerHTML = painelImportacao(d.importacao) + painelFechamentos(d.fechamentos, d.dias_fechamentos);
  alvo.querySelectorAll('[data-fech]').forEach(s => s.addEventListener('change', async () => {
    try { await api('vendas/turno', {id: +s.dataset.fech, turno: s.value}); avisar('Turno trocado.'); } catch (e) { falha(e); }
    manterRolagem(carregarLeituras);
  }));
  const b = $('#vimportar');
  if (b) b.onclick = async () => { if (await importarVendas(b)) manterRolagem(carregarLeituras); };
}
