/* comum.js: base de todas as telas do O Moinho.
   Reúne: token e chamadas à API (api), formatação de dinheiro e data, avisos, período do alto da tela
   (mês da empresa), navegação entre telas (registrar/ir/render), tabelas e arquivos.
   Rotas usadas: GET /api/config (carregada em principal.js).
   Este arquivo é carregado primeiro; cada tela em js/telas/ se registra com registrar().
   O token (TOKEN) vem do index.html, o único arquivo que recebe o '__TOKEN__' do servidor. */
const $ = s => document.querySelector(s);
const conteudo = $('#conteudo'), modal = $('#modal');
const S = {pagina: 'inicio', areas: [], pendente: 'A classificar', nomes: [], fornecedores: [],
           area: null, pg: 0, busca: '', situacao: 'todas', ibusca: '', iArea: '', edicao: null, itens: [],
           nbusca: '', tipoNota: 'todas', windows: false, anexos: {}, inicioMes: 1, subgrupos: {}, iSub: '', subSel: ''};
// ---------- utilidades
const esc = v => String(v ?? '').replace(/[&<>"']/g, x => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const brl = c => (Number(c || 0) / 100).toLocaleString('pt-BR', {style: 'currency', currency: 'BRL'});
const num = v => Number(v || 0).toLocaleString('pt-BR', {maximumFractionDigits: 3});
const data = d => d ? d.slice(0, 10).split('-').reverse().join('/') : '—';
const iso = d => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const hoje = () => iso(new Date());
const cor = a => `var(--${String(a).replace(/ /g, '-')})`;
const qs = o => new URLSearchParams(o).toString();

async function api(caminho, dados) {
  let r;
  try {
    r = await fetch('/api/' + caminho, {method: dados === undefined ? 'GET' : 'POST',
      headers: {'X-Local-Token': TOKEN, 'Content-Type': 'application/json'},
      body: dados === undefined ? undefined : JSON.stringify(dados)});
  } catch { throw Error('O programa não está respondendo. Feche a janela e abra O Moinho novamente.'); }
  let j; try { j = await r.json(); } catch { throw Error('Resposta inválida do programa.'); }
  if (!r.ok) { const e = Error(j.error || 'Erro'); e.dados = j; throw e; }
  return j;
}
let tempoAviso;
function avisar(texto, erro = false) {
  const a = $('#aviso'); a.textContent = texto; a.className = erro ? 'erro' : '';
  clearTimeout(tempoAviso); tempoAviso = setTimeout(() => a.classList.add('hidden'), erro ? 9000 : 5000);
}
const falha = e => avisar(e.message, true);

// O mês da empresa pode começar em qualquer dia (1 a 28). "Janeiro" com início no dia 10
// vai de 10/01 a 09/02: o nome do mês é o do dia em que ele começa.
const MESES = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro'];
function faixaMes(y, m) { const s = S.inicioMes || 1; return [new Date(y, m, s), new Date(y, m + 1, s - 1)]; }
function mesDe(d = new Date()) {  // [ano, mês 0-11] do mês da empresa que contém o dia d
  let y = d.getFullYear(), m = d.getMonth();
  if (d.getDate() < (S.inicioMes || 1)) { m--; if (m < 0) { m = 11; y--; } }
  return [y, m];
}
const mesIso = ([y, m]) => `${y}-${String(m + 1).padStart(2, '0')}`;
const mesDoDia = dia => mesIso(mesDe(new Date(dia + 'T12:00:00')));
function periodo() {
  const v = $('#per').value, [y, m] = mesDe();
  if (v === 'tudo') return {inicio: '', fim: ''};
  if (v === 'datas') return {inicio: $('#ini').value, fim: $('#fim').value};
  const [i, f] = {mes: faixaMes(y, m), passado: faixaMes(y, m - 1),
                  escolher: faixaMes(+$('#mesano').value, +$('#mesnome').value),
                  '3m': [faixaMes(y, m - 2)[0], faixaMes(y, m)[1]], ano: [faixaMes(y, 0)[0], faixaMes(y, 11)[1]]}[v];
  return {inicio: iso(i), fim: iso(f)};
}
function mostrarFaixa() {
  const v = $('#per').value, p = periodo();
  $('#faixa').textContent = p.inicio && v !== 'datas' ? `${data(p.inicio)} a ${data(p.fim)}` : '';
}
function escolherMes(mes) {  // 'AAAA-MM'
  const [y, m] = mes.split('-').map(Number);
  if (![...$('#mesano').options].some(o => +o.value === y)) $('#mesano').add(new Option(y, y));
  $('#per').value = 'escolher'; $('#mesnome').value = m - 1; $('#mesano').value = y;
  $('#mesesc').classList.remove('hidden'); $('#datas').classList.add('hidden');
}
const opcoesMes = sel => MESES.map((n, i) => `<option value="${i}" ${i === sel ? 'selected' : ''}>${n}</option>`).join('');
function opcoesAno(sel) {  // do ano que vem até 5 anos atrás, sempre com o ano que está na tela
  const [y] = mesDe(), anos = new Set([...Array.from({length: 7}, (_, k) => y + 1 - k), sel]);
  return [...anos].sort((a, b) => b - a).map(a => `<option value="${a}" ${a === sel ? 'selected' : ''}>${a}</option>`).join('');
}
// Seletor único do Financeiro, no alto da tela: o mesmo mês vale para todas as abas (S.mesFin, 'AAAA-MM').
// Só em Vendas existe também "Ano todo" (S.vendasAno).
const mesFin = () => S.mesFin || mesIso(mesDe());
const vendasAno = () => S.pagina === 'vendas' && !!S.vendasAno;
let podeTrocarMes = null;  // a aba aberta pode pedir confirmação antes de trocar (dados ainda não salvos)
function periodoFin() {
  const [y, m] = mesFin().split('-').map(Number), ano = vendasAno();
  return {inicio: iso(faixaMes(y, ano ? 0 : m - 1)[0]), fim: iso(faixaMes(y, ano ? 11 : m - 1)[1])};
}
function mostrarMesFin() {
  const [y, m] = mesFin().split('-').map(Number), p = periodoFin(), ano = vendasAno();
  $('#mfnome').innerHTML = opcoesMes(ano ? -1 : m - 1) + (S.pagina === 'vendas' ? `<option value="ano" ${ano ? 'selected' : ''}>Ano todo</option>` : '');
  $('#mfano').innerHTML = opcoesAno(y);
  $('#mffaixa').textContent = `${data(p.inicio)} a ${data(p.fim)}`;
}
function trocarMesFin(y, m, ano = false) {  // m de 0 a 11; fora disso vira o ano
  if (podeTrocarMes && !podeTrocarMes()) return mostrarMesFin();
  const d = new Date(y, m, 1);
  S.mesFin = mesIso([d.getFullYear(), d.getMonth()]); S.vendasAno = ano;
  render();
}
function andarMesFin(passo) {
  const [y, m] = mesFin().split('-').map(Number), ano = vendasAno();
  trocarMesFin(ano ? y + passo : y, ano ? m - 1 : m - 1 + passo, ano);
}
$('#mfnome').onchange = $('#mfano').onchange = () => {
  const v = $('#mfnome').value, ano = v === 'ano';
  trocarMesFin(+$('#mfano').value, ano ? +mesFin().slice(5) - 1 : +v, ano);
};
$('#mfantes').onclick = () => andarMesFin(-1);
$('#mfdepois').onclick = () => andarMesFin(1);
function prepararMeses() {
  const [y, m] = mesDe();
  $('#mesnome').innerHTML = opcoesMes(m);
  $('#mesano').innerHTML = opcoesAno(y);
}
$('#per').onchange = () => {
  const v = $('#per').value;
  $('#datas').classList.toggle('hidden', v !== 'datas');
  $('#mesesc').classList.toggle('hidden', v !== 'escolher');
  S.pg = 0; render();
};
$('#ini').onchange = $('#fim').onchange = $('#mesnome').onchange = $('#mesano').onchange = () => { S.pg = 0; render(); };
const opcoesArea = (sel, comPendente = true) =>
  [...S.areas, ...(comPendente ? [S.pendente] : [])].map(a => `<option ${a === sel ? 'selected' : ''}>${esc(a)}</option>`).join('');
const UNIDADES = ['UN', 'KG', 'G', 'L', 'ML', 'CX', 'PCT', 'FD', 'DZ', 'SC', 'BD'];
const opcoesUnidade = sel => [...new Set([...UNIDADES, sel || 'UN'])].map(u => `<option ${u === (sel || 'UN') ? 'selected' : ''}>${esc(u)}</option>`).join('');

function situacao(p) {
  if (p.status === 'canceled') return '<span class="tag fora">Nota cancelada</span>';
  if (p.status === 'excluded') return '<span class="tag fora">Fora dos gastos</span>';
  if (p.total === 0) return '<span class="tag">Sem custo</span>';
  return '';
}
function barras(lista, ehArea) {
  if (!lista.length) return '<p class="vazio">Nada no período.</p>';
  const max = Math.max(1, ...lista.map(r => Math.abs(r.total)));
  return lista.map(r => `<div class="barra ${ehArea ? 'clicavel' : ''}" ${ehArea ? `onclick="ir('consumo',{area:'${esc(r.label)}'})"` : ''}>
      <div class="entre"><span class="rot">${ehArea ? `<i class="ponto" style="background:${cor(r.label)}"></i>` : ''}${esc(r.label)}</span><b>${brl(r.total)}</b></div>
      <div class="trilho"><span style="width:${Math.abs(r.total) / max * 100}%;${ehArea ? 'background:' + cor(r.label) : ''}"></span></div></div>`).join('');
}
function tabela(cab, linhas, vazio = 'Nenhum registro.') {
  return `<div class="tabela"><table><thead><tr>${cab.map(c => `<th class="${c.startsWith('#') ? 'n' : ''}${c === 'Itens' ? ' col-itens' : ''}">${c.replace('#', '')}</th>`).join('')}</tr></thead>
    <tbody>${linhas || `<tr><td colspan="${cab.length}" class="vazio">${vazio}</td></tr>`}</tbody></table></div>`;
}
function tabelaCompras(lista) {
  return tabela(['Data', 'Fornecedor', 'Itens', '#Valor', 'Situação'], lista.map(p => `<tr class="clic" onclick="abrir(${p.id})">
    <td>${data(p.day)}</td><td>${esc(p.supplier)}<br><small class="muted">${p.source === 'NF-e' ? 'Nota fiscal' : 'Lançamento manual'}</small></td>
    <td class="col-itens"><small>${esc(p.resumo || '')}${p.itens > 3 ? ` e mais ${p.itens - 3}` : ''}</small></td>
    <td class="n"><b>${brl(p.total)}</b></td><td>${situacao(p)}</td></tr>`).join(''), 'Nenhuma compra no período.');
}

// ---------- navegação
const PAGINAS = {};
// Sub-telas do Financeiro: um botão só no menu e estas abas no alto da tela.
const FINANCEIRO = [['lucro', 'Lucro'], ['boletos', 'Boletos'], ['vendas', 'Vendas'], ['funcionarios', 'Funcionários'], ['extras', 'Extras']];
// Cada tela chama registrar(id, título, função que desenha, mostra o período do alto?).
const registrar = (id, titulo, fn, comPeriodo = false) => { PAGINAS[id] = [titulo, fn, comPeriodo]; };
function opcoesSub(area, sel) {
  return `<option value="" ${sel ? '' : 'selected'}>Sem subgrupo</option>` +
    (S.subgrupos[area] || []).map(x => `<option ${x === sel ? 'selected' : ''}>${esc(x)}</option>`).join('');
}
function ir(p, extra = {}) {
  Object.assign(S, extra); S.pagina = p; S.pg = 0; render(); scrollTo(0, 0); }
document.addEventListener('click', e => {
  const b = e.target.closest('[data-p]'); if (!b) return;
  if (b.dataset.p === 'lancar') { S.edicao = null; S.formAberto = false; }
  ir(b.dataset.p);
});
// Redesenha sem perder a rolagem: guarda a posição da página e de cada lista com rolagem
// (.tabela) e devolve depois. Usado quando algo é salvo e a mesma tela é desenhada de novo.
async function manterRolagem(fn) {
  const chaves = () => {
    const vistos = {};
    return [...conteudo.querySelectorAll('.tabela')].map(el => {
      const dono = el.closest('[id]')?.id || '';
      vistos[dono] = (vistos[dono] || 0) + 1;
      return [dono + ':' + vistos[dono], el];
    });
  };
  const y = scrollY, antes = new Map(chaves().map(([k, el]) => [k, el.scrollTop]));
  const alto = conteudo.style.minHeight;
  conteudo.style.minHeight = conteudo.offsetHeight + 'px';   // a página não encolhe enquanto redesenha
  try { await fn(); }
  finally {
    conteudo.style.minHeight = alto;
    chaves().forEach(([k, el]) => { if (antes.has(k)) el.scrollTop = antes.get(k); });
    scrollTo(scrollX, y);
  }
}
let paginaDesenhada = null;
async function render() {
  const mesma = paginaDesenhada === S.pagina; paginaDesenhada = S.pagina;
  if (mesma) return manterRolagem(desenhar);
  return desenhar();
}
async function desenhar() {
  const [titulo, fn, comPeriodo] = PAGINAS[S.pagina];
  const financeiro = FINANCEIRO.some(([id]) => id === S.pagina);
  $('#titulo').textContent = financeiro ? 'Financeiro' : titulo;
  $('#abas').classList.toggle('hidden', !financeiro);
  $('#abas').innerHTML = financeiro ? FINANCEIRO.map(([id, nome]) => `<button type="button" data-p="${id}" ${id === S.pagina ? 'aria-current="page"' : ''}>${nome}</button>`).join('') : '';
  $('#periodo').classList.toggle('hidden', !comPeriodo); mostrarFaixa();
  $('#mesfin').classList.toggle('hidden', !financeiro); podeTrocarMes = null;
  if (financeiro) mostrarMesFin();
  document.querySelectorAll('[data-p]').forEach(b => b.classList.toggle('ativo', b.dataset.grupo ? financeiro : b.dataset.p === S.pagina));
  try { await fn(); } catch (e) { conteudo.innerHTML = `<div class="painel"><p class="perigo">${esc(e.message)}</p></div>`; }
}

// ---------- arquivos e formatação
const baixarPlanilha = () => salvarArquivo('/api/planilha?' + qs(periodo()), 'moinho-gastos.csv');
const blobB64 = b => new Promise((ok, erro) => { const r = new FileReader(); r.onload = () => ok(r.result.split(',')[1]); r.onerror = erro; r.readAsDataURL(b); });
async function salvarArquivo(url, nome) {
  try {
    const r = await fetch(url, {headers: {'X-Local-Token': TOKEN}});
    if (!r.ok) throw Error('Não foi possível gerar o arquivo');
    const blob = await r.blob();
    if (window.pywebview?.api?.salvar) {  // dentro da janela do programa: pergunta onde salvar
      const destino = await window.pywebview.api.salvar(nome, await blobB64(blob));
      if (destino) avisar('Arquivo salvo em:\n' + destino);
      return;
    }
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = nome; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (e) { falha(e); }
}
async function abrirPasta(qual) { try { await api('abrir-pasta', {qual}); } catch (e) { falha(e); } }
const chaveBonita = k => k ? k.replace(/(.{4})/g, '$1 ').trim() : '';
const tamanho = b => b > 1e6 ? (b / 1e6).toFixed(1).replace('.', ',') + ' MB' : Math.max(1, Math.round(b / 1e3)) + ' KB';
// Data/hora para a tela. Texto com fuso (ex.: ...+00:00 da fila da SEFAZ) vira a hora deste computador.
const _local = d => {
  if (!/(Z|[+-]\d\d:\d\d)$/.test(d)) return d;
  const x = new Date(d), z = n => String(n).padStart(2, '0');
  return isNaN(x) ? d : `${x.getFullYear()}-${z(x.getMonth() + 1)}-${z(x.getDate())}T${z(x.getHours())}:${z(x.getMinutes())}`;
};
const quando = d => d ? (d = _local(d), data(d) + (d.length > 10 ? ' ' + d.slice(11, 16) : '')) : '—';
