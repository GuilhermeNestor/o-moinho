/* Caixa única "Nota fiscal ou cupom" (dentro de Lançar despesa) e a fila de consultas.
   A pessoa cola chaves, links de QR code ou a página do cupom, ou escolhe arquivos; o programa reconhece cada um:
   - chave de NF-e: entra na fila, que consulta na hora enquanto houver saldo do limite da SEFAZ e guarda o resto;
   - link ou página de cupom (NFC-e): preenche o formulário acima para conferir;
   - XML: lança a nota sem gastar consulta.
   Rotas: POST /api/identificar, GET /api/fila, POST /api/fila/adicionar, /remover, /tentar-agora. */
const F = {rapidoAte: 0, timer: null, dados: null, ocupado: false, vez: Promise.resolve()};
const ROTULO_FILA = {na_fila: 'Na fila', consultando: 'Consultando', lancada: 'Lançada', resumo: 'Só resumo',
  erro: 'Erro', ja_existia: 'Já existia'};
const CLASSE_FILA = {na_fila: 'aberta', consultando: 'aberta', lancada: 'paga', resumo: 'aberta', erro: 'fora', ja_existia: ''};

function pararFila() { clearInterval(F.timer); F.timer = null; }

function montarFila() {
  const alvo = $('#filapainel'); if (!alvo) return;
  alvo.innerHTML = `<div class="entre"><h2 id="filatitulo">Nota fiscal ou cupom</h2><span id="filasaldo" class="tag"></span></div>
    <p class="nota">Cole a <b>chave da nota</b> (44 números) ou o <b>link do QR code</b> do cupom de mercado. Com o leitor ou digitando, o <b>Enter</b> já lança e a caixa fica pronta para a próxima.
      Também pode colar várias, uma por linha, e clicar em Lançar. O programa reconhece sozinho: a nota entra direto e o cupom preenche o formulário acima para você conferir.</p>
    <textarea id="entrada" rows="4" class="chave" aria-label="Chaves de nota ou links de cupom" placeholder="Chave da nota ou link do cupom, um por linha" spellcheck="false" style="width:100%"></textarea>
    <p class="nota" id="entradaprevia" aria-live="polite"></p>
    <div class="acoes"><button class="primario" id="entradaok">Lançar</button>
      <label class="botao">Escolher arquivos<input type="file" id="entradaarq" accept=".xml,.html,.htm,.txt" multiple hidden></label>
      <span class="nota" id="entradaarqs">XML da nota ou página salva do cupom</span></div>
    <p class="nota" id="entradainfo" aria-live="polite"></p>
    <details><summary>Ajuda e outras opções</summary>
      <p class="nota"><b>Cupom que não abre pelo link:</b> abra no navegador, aperte Ctrl+A e Ctrl+C e cole o texto da página na caixa.<br>
        <b>Só consulta:</b> o programa não emite, não cancela e não manifesta nada. A SEFAZ só entrega a nota com os itens depois que o RMS ou o contador fizer a “ciência da operação”; antes vem só um resumo.</p>
      <div class="acoes"><button type="button" onclick="importarPasta(this)">Importar do coletor SEFAZ</button>
        <button type="button" onclick="usarBaixada(this)">Usar a última resposta já baixada desta chave</button></div></details>
    <div id="filaaviso" aria-live="polite" style="margin-top:12px"></div>
    <div id="filalista" aria-live="polite"><p class="nota">Carregando a fila…</p></div>`;
  let espera;
  $('#entrada').oninput = () => { clearTimeout(espera); espera = setTimeout(preverEntrada, 350); };
  $('#entradaarq').onchange = e => { const n = e.target.files.length; $('#entradaarqs').textContent = n === 1 ? e.target.files[0].name : `${n} arquivos escolhidos`; };
  $('#entradaok').onclick = () => lancarEntrada();
  $('#entrada').onkeydown = e => {              // Enter (o leitor manda sozinho) lança; Shift+Enter pula linha
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
    e.preventDefault();
    if (e.target.value.trim()) lancarEntrada(true);
  };
  carregarFila();
  pararFila();
  let volta = 0;
  F.timer = setInterval(() => {
    if (!$('#filalista') || S.pagina !== 'lancar') { S.cupons = []; return pararFila(); }   // saiu da tela: para de atualizar
    volta++;
    if (!document.hidden && (volta % 5 === 0 || Date.now() < F.rapidoAte)) manterRolagem(carregarFila);
  }, 3000);
}

const contar = (v, um, varios) => `${v} ${v === 1 ? um : varios}`;
// Antes de lançar: o que foi reconhecido e quantas notas passam do limite.
async function preverEntrada() {
  const caixa = $('#entrada'), alvo = $('#entradaprevia'); if (!caixa) return;
  const texto = caixa.value;
  if (!texto.trim()) { alvo.textContent = ''; return; }
  try {
    const r = await api('identificar', {texto});
    if (!$('#entrada') || $('#entrada').value !== texto) return;      // já mudou: vale a próxima leitura
    alvo.innerHTML = descreverEntrada(r);
  } catch (e) { alvo.textContent = e.message; }
}
function descreverEntrada(r) {
  if (r.pagina) return '<b>Reconheci:</b> a página de um cupom de mercado.';
  const p = r.previsao, partes = [];
  if (r.chaves.length) partes.push(contar(r.chaves.length, 'nota fiscal', 'notas fiscais'));
  if (r.cupons.length) partes.push(contar(r.cupons.length, 'cupom de mercado', 'cupons de mercado'));
  let t = partes.length ? `<b>Reconheci:</b> ${partes.join(' e ')}.` : '';
  if (p.conhecidas) t += ` ${contar(p.conhecidas, 'nota já está', 'notas já estão')} no programa ou na fila.`;
  if (p.depois) t += p.agora ? ` <b>${p.agora}</b> ${p.agora === 1 ? 'é consultada' : 'são consultadas'} agora e <b>${p.depois}</b> ${p.depois === 1 ? 'espera' : 'esperam'} na fila.`
    : ` ${p.depois === 1 ? 'Ela espera' : 'Elas esperam'} na fila até a consulta ser liberada.`;
  return t + problemasEntrada(r);
}
function problemasEntrada(r) {
  return (r.sem_link.length ? `<br><span class="perigo">${contar(r.sem_link.length, 'chave é', 'chaves são')} de cupom de mercado: para cupom, cole o link do QR code. Só a chave não basta.</span>` : '') +
    (r.invalidas.length ? `<br><span class="perigo">${contar(r.invalidas.length, 'linha não parece', 'linhas não parecem')} chave de nota nem link de cupom do Paraná. Confira.</span>` : '');
}

// XML lança direto; página salva vira cupom; .txt é lido como se estivesse na caixa.
async function lerArquivos(arquivos) {
  const cont = {}; let texto = '';
  for (let i = 0; i < arquivos.length; i++) {
    const a = arquivos[i];
    $('#entradainfo').textContent = `Lendo ${i + 1} de ${arquivos.length}…`;
    if (/\.xml$/i.test(a.name)) {
      try { const r = await api('importar', {data: await blobB64(a)}); cont[r.resultado] = (cont[r.resultado] || 0) + 1; }
      catch (e) { const k = 'erro: ' + e.message; cont[k] = (cont[k] || 0) + 1; }
    } else if (/\.html?$/i.test(a.name)) S.cupons.push(await a.text());
    else texto += '\n' + await a.text();
  }
  return {cont, texto};
}

// Uma leitura por vez, na ordem: dá para passar o leitor na próxima enquanto a anterior ainda está sendo guardada.
function emOrdem(fazer) { return (F.vez = F.vez.then(fazer, fazer)); }
const cupomAberto = () => { const a = $('#cupomaviso'); return !!a && !a.classList.contains('hidden'); };

// seguida = veio pelo Enter: não abre janela nenhuma e a caixa continua pronta para a próxima.
function lancarEntrada(seguida = false) {
  const caixa = $('#entrada'), arquivos = [...$('#entradaarq').files], digitado = caixa.value;
  if (!digitado.trim() && !arquivos.length) return avisar('Cole a chave da nota ou o link do cupom, ou escolha um arquivo.', true);
  caixa.value = ''; $('#entradaarq').value = ''; $('#entradaprevia').textContent = '';
  $('#entradaarqs').textContent = 'XML da nota ou página salva do cupom';
  if (seguida) caixa.focus({preventScroll: true});
  return emOrdem(() => guardarEntrada(digitado, arquivos, seguida));
}
function devolverEntrada(linhas) {              // o que precisa de correção volta, sem apagar o que já foi digitado depois
  const caixa = $('#entrada'); if (!caixa || !linhas.length) return;
  caixa.value = [...linhas, caixa.value].join('\n'); preverEntrada();
}

async function guardarEntrada(digitado, arquivos, seguida) {
  const info = $('#entradainfo'), botao = $('#entradaok');
  if (!info) {                                  // saiu da tela antes da vez dela: a nota entra na fila do mesmo jeito
    try { const r = await api('identificar', {texto: digitado}); if (r.chaves.length) await api('fila/adicionar', {texto: r.chaves.join('\n')}); }
    catch (e) { falha(e); }
    return;
  }
  botao.disabled = true; S.cupons = S.cupons || [];
  try {
    const {cont, texto: dosArquivos} = await lerArquivos(arquivos);
    const texto = digitado + dosArquivos, partes = [];
    if (Object.keys(cont).length) partes.push('XML: ' + esc(resumoImportacao(cont)));
    const r = await api('identificar', {texto});
    if (r.pagina) S.cupons.push(texto);
    S.cupons.push(...r.cupons);
    let aberta = null;
    if (r.chaves.length) {
      const f = await api('fila/adicionar', {texto: r.chaves.join('\n')}), p = r.previsao;
      F.dados = f.fila; F.rapidoAte = Date.now() + 90000;
      const s = [];
      if (p.agora) s.push(`${contar(p.agora, 'nota sendo consultada', 'notas sendo consultadas')} agora`);
      if (p.depois) s.push(`${p.depois} na fila`);
      if (p.conhecidas) s.push(`${p.conhecidas} já ${p.conhecidas === 1 ? 'estava' : 'estavam'} no programa ou na fila`);
      partes.push(s.join(' · ') + '.');
      if (r.chaves.length === 1) aberta = F.dados.itens.find(x => x.chave === r.chaves[0])?.compra_id;
      await manterRolagem(async () => mostrarFila());
    }
    devolverEntrada([...r.sem_link, ...r.invalidas]);
    const espera = (r.pagina || r.cupons.length) && cupomAberto();
    if (espera) partes.push(`Cupom guardado: abre depois que você salvar o que está no formulário (${contar(S.cupons.length, 'esperando', 'esperando')}).`);
    const ruins = problemasEntrada(r);
    info.innerHTML = partes.join('<br>') + ruins || (S.cupons.length ? '' : '<span class="perigo">Não encontrei chave de nota nem link de cupom no que foi colado.</span>');
    if (aberta && !seguida) return abrir(aberta);          // uma nota só e já lançada: mostra a compra
    if (!cupomAberto()) await proximoCupom();
  } catch (e) { info.textContent = ''; devolverEntrada([digitado.trim()]); falha(e); }
  finally { botao.disabled = false; }
}

async function carregarFila() {
  try { F.dados = await api('fila'); mostrarFila(); }
  catch (e) { mostrarFilaIndisponivel(e); }
}

function mostrarFilaIndisponivel(e) {
  const lista = $('#filalista'); if (!lista) return;
  $('#filaaviso').innerHTML = '';
  lista.innerHTML = `<p class="nota">A fila de consultas não está disponível agora. ${esc(e && e.message ? e.message : '')}</p>`;
}

async function acaoFila(rota, chave, mensagem) {
  if (F.ocupado) return;
  F.ocupado = true;
  try { F.dados = await api(rota, {chave}); if (mensagem) avisar(mensagem); await manterRolagem(async () => mostrarFila()); }
  catch (e) { falha(e); }
  finally { F.ocupado = false; }
}

function mostrarFila() {
  const lista = $('#filalista'); if (!lista) return;
  const d = F.dados || {}, itens = Array.isArray(d.itens) ? d.itens : [];
  let aviso = '';
  if (d.pausada_ate) {
    aviso += `<div class="alerta"><b>A fila está pausada.</b> ${d.motivo_pausa ? esc(d.motivo_pausa) + ' ' : ''}Volta a consultar em ${esc(quando(d.pausada_ate))}.</div>`;
  }
  if (d.combinado_rms === false) {
    aviso += `<div class="alerta">As consultas à SEFAZ só começam depois que você marcar a opção <b>“combinado com o RMS”</b> em Configurações.
      <button class="link" id="filacfg" type="button">Abrir Configurações</button></div>`;
  }
  if (typeof d.consultas_restantes === 'number') {
    const usadas = Math.max(0, 10 - d.consultas_restantes), saldo = $('#filasaldo');
    saldo.textContent = `${usadas} de 10 consultas usadas`; saldo.title = 'A SEFAZ aceita até 10 consultas a cada 65 minutos. O que passar espera na fila.';
    saldo.classList.toggle('aberta', !d.consultas_restantes);
  }
  $('#filaaviso').innerHTML = aviso;
  const cfg = $('#filacfg'); if (cfg) cfg.addEventListener('click', () => ir('configuracoes'));
  lista.innerHTML = tabela(['Chave', 'Situação', '#Tentativas', 'Próxima tentativa', 'Mensagem', ''], itens.map(x => {
    const podeTentar = ['na_fila', 'resumo', 'erro'].includes(x.situacao);
    return `<tr><td><small class="chave">${esc(chaveBonita(x.chave))}</small></td>
      <td><span class="tag ${CLASSE_FILA[x.situacao] || ''}">${esc(ROTULO_FILA[x.situacao] || x.situacao || '—')}</span></td>
      <td class="n">${Number(x.tentativas) || 0}</td>
      <td>${x.proxima_tentativa ? esc(quando(x.proxima_tentativa)) : '—'}</td>
      <td><small>${esc(x.mensagem || '')}</small></td>
      <td class="acoes">${x.compra_id ? `<button class="link" data-compra="${Number(x.compra_id)}">Ver compra</button>` : ''}
        ${podeTentar ? `<button data-tentar="${esc(x.chave)}">Tentar agora</button>` : ''}
        <button class="link perigo" data-remover="${esc(x.chave)}">Remover</button></td></tr>`;
  }).join(''), 'Nenhuma nota na fila.');
  lista.querySelectorAll('[data-compra]').forEach(b => b.addEventListener('click', () => abrir(Number(b.dataset.compra))));
  lista.querySelectorAll('[data-tentar]').forEach(b => b.addEventListener('click',
    () => acaoFila('fila/tentar-agora', b.dataset.tentar, 'A consulta desta chave foi pedida. Respeita o limite da SEFAZ.')));
  lista.querySelectorAll('[data-remover]').forEach(b => b.addEventListener('click', () => {
    if (confirm('Tirar esta chave da fila? Se a nota já foi lançada, a compra continua.')) acaoFila('fila/remover', b.dataset.remover, 'Chave removida da fila.');
  }));
}
