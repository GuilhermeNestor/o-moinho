/* Lançar despesa: o que não pode se perder e a leitura do leitor de código de barras fora da caixa.
   - rascunho do formulário, cupons em espera e texto da caixa ficam no localStorage (até salvar);
   - cupom só abre com o formulário livre; "Limpar formulário" é a saída para abrir o próximo;
   - leitura feita com o cursor num campo (ou sem cursor) sai do campo e vai para a fila. */

function lembrado(nome, padrao) {
  try { return JSON.parse(localStorage.getItem('moinho.' + nome)) ?? padrao; } catch { return padrao; }
}
function lembrar(nome, valor) {   // vazio apaga; sem espaço ou sem localStorage o programa segue igual
  try {
    if (valor && valor.length !== 0) localStorage.setItem('moinho.' + nome, JSON.stringify(valor));
    else localStorage.removeItem('moinho.' + nome);
    return true;
  } catch { return false; }
}

// ---------- cupons em espera
S.cupons = [].concat(lembrado('cupons', [])).filter(t => typeof t === 'string');
const compactar = t => t.replace(/<(script|style|svg)\b[\s\S]*?<\/\1>/gi, ' ');   // da página salva, só o que se lê
function guardarCupons(lista) {
  S.cupons = lista;
  if (!lembrar('cupons', lista)) lembrar('cupons', lista.filter(t => t.length < 2000));   // ao menos os links
}
async function proximoCupom() {
  while (S.cupons.length && !formOcupado()) {
    const t = S.cupons[0], r = await lerCupom(t);
    if (r === 'espera') break;
    guardarCupons(S.cupons.filter(x => x !== t));
    if (r === 'aberto') break;
  }
  mostrarEspera();
}
const quantosEsperam = () => S.cupons.length === 1 ? '1 cupom esperando' : `${S.cupons.length} cupons esperando`;
function mostrarEspera() {
  const alvo = $('#cupomespera'); if (!alvo) return;
  alvo.classList.toggle('hidden', !S.cupons.length);
  const saida = S.edicao?.id ? 'Cancelar a correção e abrir o próximo' : 'Limpar o formulário e abrir o próximo';
  const html = !S.cupons.length ? '' : `<b>${quantosEsperam()}.</b> ` + (formOcupado()
    ? `Abre depois de salvar o que está no formulário. <button type="button" onclick="limparFormulario()">${saida}</button>`
    : '<button type="button" onclick="emOrdem(proximoCupom)">Abrir o próximo cupom</button>');
  if (alvo.innerHTML !== html) alvo.innerHTML = html;
}

// ---------- rascunho do formulário (correção de compra não é guardada)
function lerFormulario(f) {
  const campo = (l, n) => l.querySelector(`[name=${n}]`);
  return {day: f.day.value === f.day.dataset.padrao ? '' : f.day.value, fornecedor: f.fornecedor.value, doc: f.doc.value,
    ref: f.ref.value, notes: f.notes.value, pagamento: f.pagamento.value,
    itens: [...f.querySelectorAll('.linha')].map(l => ({nome: campo(l, 'nome').value, qtd: campo(l, 'qtd').value,
      unidade: campo(l, 'unidade').value, valor: campo(l, 'valor').value, area: campo(l, 'area').value,
      manual: !!campo(l, 'area').dataset.manual})),
    parcelas: [...f.querySelectorAll('.parcela')].map(l => ({vencimento: campo(l, 'pvenc').value,
      valor: campo(l, 'pvalor').value, manual: !!l.dataset.manual})),
    cupom: f.dataset.cupom ? JSON.parse(f.dataset.cupom) : null};
}
const preenchido = r => !!(r.day || r.fornecedor || r.doc || r.ref || r.notes || r.pagamento || r.cupom ||
  r.itens.some(i => i.nome || i.valor || i.qtd !== '1') || r.parcelas.some(p => p.vencimento || p.valor));
const cupomAberto = () => { const a = $('#cupomaviso'); return !!a && !a.classList.contains('hidden'); };
// Ocupado: fora da tela, corrigindo uma compra ou com algo no formulário. O cupom então espera.
function formOcupado() {
  const f = $('#form');
  return !f || S.pagina !== 'lancar' || !!S.edicao?.id || cupomAberto() || preenchido(lerFormulario(f));
}
function guardarRascunho() {
  const f = $('#form');
  if (f && !f.dataset.salvo && !S.edicao?.id) {
    const r = lerFormulario(f);
    lembrar('rascunho', preenchido(r) ? r : null);
  }
  mostrarEspera();
}
function esquecerFormulario() {   // salvo ou descartado: o que ainda está na tela não volta a ser guardado
  const f = $('#form'); if (f) f.dataset.salvo = '1';
  if (!S.edicao?.id) lembrar('rascunho', null);
  S.edicao = null;
}
async function limparFormulario() {
  const pergunta = S.edicao?.id ? 'Cancelar a correção desta compra?' : 'Apagar o que está no formulário?';
  if (formOcupado() && !confirm(pergunta)) return;
  esquecerFormulario();
  await render();
  await emOrdem(proximoCupom);
  $('#entrada')?.focus({preventScroll: true});
}

// ---------- leitor de código de barras fora da caixa
const LEITURA_RX = /(?<!\d)\d{44}(?!\d)/;   // chave de nota ou link de cupom, mesmo com os sinais trocados
const PAUSA_MS = 300, TECLA_MS = 100;     // por tecla: ninguém digita 44 números nesse ritmo
let rajada = {texto: ''};

const fotografar = () => [...document.querySelectorAll('#form input, #form select, #form textarea')]
  .map(el => ({el, valor: el.value, marcado: el.checked, manual: el.dataset.manual}));
function devolverCampos(foto) {   // o que o leitor digitou num campo sai dele
  for (const {el, valor, marcado, manual} of foto) {
    if (el.type === 'number' || el.type === 'date') el.value = '';   // limpa também o que o campo recusou
    el.value = valor; el.checked = marcado;
    if (manual) el.dataset.manual = manual; else delete el.dataset.manual;
    if (el.classList.contains('area-sel')) el.style.setProperty('--cor', cor(valor));
  }
  if (!$('#form')) return;
  $('#total').textContent = brl(totalDigitado());
  mostrarParcelas(); guardarRascunho();
}
function fimDaLeitura(e) {
  const r = rajada, campo = e.target; rajada = {texto: ''};
  const digitando = campo.matches('input:not([type=radio]):not([type=checkbox]), select, textarea');
  const rapida = r.texto && e.timeStamp - r.fim < PAUSA_MS && (!digitando || (r.fim - r.ini) / r.texto.length < TECLA_MS);
  const naChave = campo.name === 'ref' && /^\d{44}$/.test(r.texto.trim());   // a chave no campo dela fica
  if (rapida && LEITURA_RX.test(r.texto) && !naChave) {
    e.preventDefault(); e.stopPropagation();
    devolverCampos(r.foto);
    return lancarLeitura(r.texto.trim());
  }
  if (campo.matches('#form input, #form select')) e.preventDefault();   // só o botão salva
}
document.addEventListener('keydown', e => {
  if (S.pagina !== 'lancar' || modal.open || e.target.id === 'entrada') { rajada = {texto: ''}; return; }
  if (e.key === 'Enter') return fimDaLeitura(e);
  if (e.key.length !== 1 || e.metaKey || e.ctrlKey !== e.altKey) return;   // AltGr (os dois) é caractere
  if (!rajada.texto || e.timeStamp - rajada.fim > PAUSA_MS) rajada = {texto: '', ini: e.timeStamp, foto: fotografar()};
  rajada.texto += e.key; rajada.fim = e.timeStamp;
}, true);
