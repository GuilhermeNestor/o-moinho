/* Caixa única "Nota fiscal ou cupom" (no alto de Lançar despesa), as notas esperando a SEFAZ e as já lançadas.
   O que depende da pessoa (cupons, erros, falta de boleto ou de área) fica em "Para conferir" (conferir.js).
   A pessoa cola chaves, links de QR code ou a página do cupom, ou escolhe arquivos; o programa reconhece cada um:
   - chave de NF-e: entra na fila, que consulta na hora enquanto houver saldo do limite da SEFAZ e guarda o resto;
   - link ou página de cupom (NFC-e): vai para "Para conferir", de onde abre no formulário;
   - XML: lança a nota sem gastar consulta.
   Rotas: POST /api/identificar, GET /api/fila, POST /api/fila/adicionar, /remover, /limpar, /tentar-agora. */
const F = {rapidoAte: 0, timer: null, dados: null, ocupado: false, vez: Promise.resolve()};
const ROTULO_FILA = {na_fila: 'Na fila', consultando: 'Consultando', lancada: 'Lançada', resumo: 'Só resumo',
  erro: 'Erro', ja_existia: 'Já existia'};
const CLASSE_FILA = {na_fila: 'aberta', consultando: 'aberta', lancada: 'paga', resumo: 'aberta', erro: 'fora', ja_existia: ''};

function pararFila() { clearInterval(F.timer); F.timer = null; }

function montarFila() {
  const alvo = $('#filapainel'); if (!alvo) return;
  alvo.innerHTML = `<h2 id="filatitulo">Nota fiscal ou cupom</h2>
    <p class="nota">Cole a <b>chave da nota</b> (44 números) ou o <b>link do QR code</b> do cupom de mercado. Com o leitor ou digitando, o <b>Enter</b> já lança e a caixa fica pronta para a próxima.
      Também pode colar várias, uma por linha, e clicar em Lançar. O programa reconhece sozinho: a nota entra direto e o cupom espera em “Para conferir”.</p>
    <textarea id="entrada" rows="2" class="chave" aria-label="Chaves de nota ou links de cupom" placeholder="Chave da nota ou link do cupom, um por linha" spellcheck="false" style="width:100%"></textarea>
    <p class="nota" id="entradaprevia" aria-live="polite"></p>
    <div class="acoes"><button class="primario" id="entradaok">Lançar</button>
      <label class="botao">Escolher arquivos<input type="file" id="entradaarq" accept=".xml,.html,.htm,.txt" multiple hidden></label>
      <span class="nota" id="entradaarqs">XML da nota ou página salva do cupom</span>
      <button type="button" id="semnota" style="margin-left:auto">Lançar sem nota</button></div>
    <p class="nota" id="entradainfo" aria-live="polite"></p>
    <details><summary>Ajuda e outras opções</summary>
      <p class="nota"><b>Cupom que não abre pelo link:</b> abra no navegador, aperte Ctrl+A e Ctrl+C e cole o texto da página na caixa.<br>
        <b>Só consulta:</b> o programa não emite, não cancela e não manifesta nada. A SEFAZ só entrega a nota com os itens depois que o RMS ou o contador fizer a “ciência da operação”; antes vem só um resumo.</p>
      <div class="acoes"><button type="button" onclick="importarPasta(this)">Importar do coletor SEFAZ</button>
        <button type="button" onclick="usarBaixada(this)">Usar a última resposta já baixada desta chave</button></div></details>`;
  $('#conferirpainel').innerHTML = `<h2 id="conferirtitulo">Para conferir</h2><div id="conferirlista" aria-live="polite"></div>`;
  $('#filalistapainel').innerHTML = `<div class="entre"><h2 id="esperatitulo">Esperando a SEFAZ</h2><span id="filasaldo" class="tag"></span></div>
    <div id="filaaviso" aria-live="polite"></div>
    <div id="filalista" aria-live="polite"><p class="nota">Carregando a fila…</p></div>
    <details id="prontas" class="hidden"><summary id="prontastitulo"></summary>
      <p class="acoes"><button type="button" id="filalimpar" title="Tira da lista as notas já lançadas. As compras continuam.">Limpar lançadas</button>
        <span class="nota">Só limpa esta lista: as compras continuam.</span></p>
      <div id="prontaslista"></div></details>`;
  let espera;
  $('#entrada').value = lembrado('caixa', '');
  $('#entrada').oninput = () => { guardarCaixa(); clearTimeout(espera); espera = setTimeout(preverEntrada, 350); };
  $('#filalimpar').onclick = () => acaoFila('fila/limpar', '', 'Notas lançadas tiradas da lista. As compras continuam.');
  $('#entradaarq').onchange = e => { const n = e.target.files.length; $('#entradaarqs').textContent = n === 1 ? e.target.files[0].name : `${n} arquivos escolhidos`; };
  $('#entradaok').onclick = () => lancarEntrada();
  $('#entrada').onkeydown = e => {              // Enter (o leitor manda sozinho) lança; Shift+Enter pula linha
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
    e.preventDefault();
    if (e.target.value.trim()) lancarEntrada(true);
  };
  if ($('#entrada').value) preverEntrada();
  $('#semnota').onclick = abrirFormulario;
  mostrarConferir();
  lerCupons();
  atualizarListas().then(() => {
    if (S.rolarFila) { S.rolarFila = false; $('#filalistapainel')?.scrollIntoView({block: 'start'}); }
  });
  pararFila();
  let volta = 0;
  F.timer = setInterval(() => {
    if (!$('#filalista') || S.pagina !== 'lancar') return pararFila();   // saiu da tela: para de atualizar
    volta++;
    if (!document.hidden && (volta % 5 === 0 || Date.now() < F.rapidoAte)) manterRolagem(atualizarListas);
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
    if ($('#entradainfo')) $('#entradainfo').textContent = `Lendo ${i + 1} de ${arquivos.length}…`;
    if (/\.xml$/i.test(a.name)) {
      try { const r = await api('importar', {data: await blobB64(a)}); cont[r.resultado] = (cont[r.resultado] || 0) + 1; }
      catch (e) { const k = 'erro: ' + e.message; cont[k] = (cont[k] || 0) + 1; }
    } else if (/\.html?$/i.test(a.name)) guardarCupons([...S.cupons, compactar(await a.text())]);
    else texto += '\n' + await a.text();
  }
  return {cont, texto};
}

// Uma leitura por vez, na ordem: dá para passar o leitor na próxima enquanto a anterior ainda está sendo guardada.
function emOrdem(fazer) { return (F.vez = F.vez.then(fazer, fazer)); }
const guardarCaixa = () => { const a = $('#entrada'); if (a) lembrar('caixa', a.value.slice(0, 20000)); };

// seguida = veio pelo Enter: não abre janela nenhuma e a caixa continua pronta para a próxima.
function lancarEntrada(seguida = false) {
  const caixa = $('#entrada'), arquivos = [...$('#entradaarq').files], digitado = caixa.value;
  if (!digitado.trim() && !arquivos.length) return avisar('Cole a chave da nota ou o link do cupom, ou escolha um arquivo.', true);
  caixa.value = ''; guardarCaixa(); $('#entradaarq').value = ''; $('#entradaprevia').textContent = '';
  $('#entradaarqs').textContent = 'XML da nota ou página salva do cupom';
  if (seguida) caixa.focus({preventScroll: true});
  return emOrdem(() => guardarEntrada(digitado, arquivos, seguida));
}
// Leitura feita fora da caixa (leitura.js): segue pelo mesmo caminho, sem tirar o cursor de onde está.
function lancarLeitura(texto) {
  avisar('Leitura recebida. Ela foi para a caixa “Nota fiscal ou cupom”, no alto da tela.');
  return emOrdem(() => guardarEntrada(texto, [], true));
}
function devolverEntrada(linhas) {              // o que precisa de correção volta, sem apagar o que já foi digitado depois
  if (!linhas.length) return;
  const caixa = $('#entrada');
  if (!caixa) return lembrar('caixa', [...linhas, lembrado('caixa', '')].join('\n').trim());
  caixa.value = [...linhas, caixa.value].join('\n'); guardarCaixa(); preverEntrada();
}

// Se a pessoa sair da tela no meio, a nota entra na fila e o cupom fica esperando do mesmo jeito.
async function guardarEntrada(digitado, arquivos, seguida) {
  const info = $('#entradainfo'), botao = $('#entradaok');
  if (botao) botao.disabled = true;
  try {
    const {cont, texto: dosArquivos} = await lerArquivos(arquivos);
    const texto = digitado + dosArquivos, partes = [];
    if (Object.keys(cont).length) partes.push('XML: ' + esc(resumoImportacao(cont)));
    const r = await api('identificar', {texto});
    const cupons = r.pagina ? [compactar(texto)] : r.cupons;
    guardarCupons([...new Set([...S.cupons, ...cupons])]);
    if (cupons.length) mostrarConferir();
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
    const umCupom = cupons.length === 1 && !r.chaves.length && !seguida && !formOcupado();   // um só, pelo botão: já abre
    if (cupons.length && !umCupom) partes.push(`${contar(cupons.length, 'cupom foi', 'cupons foram')} para a lista “Para conferir”.`);
    if (info) info.innerHTML = partes.join('<br>') + problemasEntrada(r) ||
      (cupons.length ? '' : '<span class="perigo">Não encontrei chave de nota nem link de cupom no que foi colado.</span>');
    if (aberta && !seguida && info?.isConnected) return abrir(aberta);   // uma nota só e já lançada: mostra a compra
    if (umCupom) await abrirCupom(cupons[0]);
    lerCupons();
    await carregarConferir();
  } catch (e) { if (info) info.textContent = ''; devolverEntrada([digitado.trim()]); falha(e); }
  finally { if (botao) botao.disabled = false; }
}

async function atualizarListas() {
  await Promise.all([carregarFila(), carregarConferir()]);
  if (F.dados) mostrarFila();          // com as duas respostas: chave recusada e lançada à mão passa para as lançadas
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

const chaveCurta = k => k ? `${k.slice(0, 4)}…${k.slice(-8)}` : '';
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
  const paradas = new Set(filaParada().map(x => x.chave));                  // essas estão em "Para conferir"
  const pronta = x => !paradas.has(x.chave) && !['na_fila', 'consultando', 'resumo'].includes(x.situacao);
  const esperando = itens.filter(x => !paradas.has(x.chave) && !pronta(x)), prontas = itens.filter(pronta);
  $('#esperatitulo').textContent = 'Esperando a SEFAZ' + (esperando.length ? ` (${esperando.length})` : '');
  $('#prontas').classList.toggle('hidden', !prontas.length);
  $('#prontastitulo').textContent = `${contar(prontas.length, 'nota lançada', 'notas lançadas')}: ver a lista`;
  desenharFila(lista, esperando, 'Nenhuma nota esperando consulta.');
  desenharFila($('#prontaslista'), prontas, '');
  mostrarConferir();
}
function desenharFila(lista, itens, vazio) {
  const html = !itens.length ? `<p class="nota">${vazio}</p>` : tabela(['Nota', '#Valor', 'Situação', 'Próxima tentativa', 'Mensagem', ''], itens.map(x => {
    const aMao = x.situacao === 'erro' && C.dados?.lancadas[x.chave];
    if (aMao) x = {...x, situacao: 'lancada', compra_id: aMao, mensagem: 'Lançada de outro jeito (à mão ou por XML).'};
    const podeTentar = ['na_fila', 'resumo', 'erro'].includes(x.situacao), tentativas = Number(x.tentativas) || 0;
    return `<tr><td>${x.fornecedor ? `${esc(x.fornecedor)}<br><small>${esc(data(x.dia))}</small><br>` : ''}
        <small class="chave muted" title="${esc(chaveBonita(x.chave))}">${esc(chaveCurta(x.chave))}</small></td>
      <td class="n">${x.total === null || x.total === undefined ? '—' : brl(x.total)}</td>
      <td><span class="tag ${CLASSE_FILA[x.situacao] || ''}">${esc(ROTULO_FILA[x.situacao] || x.situacao || '—')}</span>
        ${tentativas ? `<br><small class="muted">${contar(tentativas, 'tentativa', 'tentativas')}</small>` : ''}</td>
      <td>${x.proxima_tentativa ? esc(quando(x.proxima_tentativa)) : '—'}</td>
      <td><small>${esc(x.mensagem || '')}</small></td>
      <td class="acoes">${x.compra_id ? `<button class="link" data-compra="${Number(x.compra_id)}">Ver compra</button>` : ''}
        ${podeTentar ? `<button data-tentar="${esc(x.chave)}">Tentar agora</button>` : ''}
        <button class="link perigo" data-remover="${esc(x.chave)}">Remover</button></td></tr>`;
  }).join(''));
  if (lista._html === html) return;
  lista.innerHTML = html; lista._html = html;
  lista.querySelectorAll('[data-compra]').forEach(b => b.addEventListener('click', () => abrir(Number(b.dataset.compra))));
  lista.querySelectorAll('[data-tentar]').forEach(b => b.addEventListener('click',
    () => acaoFila('fila/tentar-agora', b.dataset.tentar, 'A consulta desta chave foi pedida. Respeita o limite da SEFAZ.')));
  lista.querySelectorAll('[data-remover]').forEach(b => b.addEventListener('click', () => {
    if (confirm('Tirar esta chave da fila? Se a nota já foi lançada, a compra continua.')) acaoFila('fila/remover', b.dataset.remover, 'Chave removida da fila.');
  }));
}
