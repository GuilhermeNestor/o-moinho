/* Painel "Fila de consultas" (dentro de Lançar despesa): cola ou escaneia várias chaves de NF-e (uma por linha),
   mostra a situação de cada uma e atualiza sozinho a cada 15 segundos enquanto a tela está aberta.
   O programa consulta uma nota por vez, respeitando o limite da SEFAZ (somente consulta).
   Rotas: GET /api/fila, POST /api/fila/adicionar, POST /api/fila/remover, POST /api/fila/tentar-agora.
   Se o programa ainda não tiver estas rotas, o painel mostra um aviso discreto e o resto da tela segue normal. */
const F = {timer: null, dados: null, ocupado: false};
const ROTULO_FILA = {na_fila: 'Na fila', consultando: 'Consultando', lancada: 'Lançada', resumo: 'Só resumo',
  erro: 'Erro', ja_existia: 'Já existia'};
const CLASSE_FILA = {na_fila: 'aberta', consultando: 'aberta', lancada: 'paga', resumo: 'aberta', erro: 'fora', ja_existia: ''};

function pararFila() { clearInterval(F.timer); F.timer = null; }

function montarFila() {
  const alvo = $('#filapainel'); if (!alvo) return;
  alvo.innerHTML = `<h2 id="filatitulo">Fila de consultas</h2>
    <p class="nota">Cole ou escaneie várias chaves de acesso de notas fiscais, <b>uma por linha</b>. O programa consulta uma por vez, no ritmo
      permitido pela SEFAZ, e lança sozinho cada nota completa. Você pode fechar esta tela: a fila continua andando enquanto o programa estiver aberto.
      Só consulta: não emite, não cancela e não manifesta nada.</p>
    <label>Chaves de acesso
      <textarea id="filatexto" rows="4" class="chave" placeholder="Uma chave de 44 números por linha" spellcheck="false" style="width:100%"></textarea></label>
    <div class="acoes" style="margin-top:8px"><button class="primario" id="filaadd">Colocar na fila</button>
      <button class="link" id="filalimpar" type="button">Limpar caixa</button></div>
    <div id="filaresumo" class="nota" aria-live="polite"></div>
    <div id="filaaviso" aria-live="polite"></div>
    <div id="filalista" aria-live="polite"><p class="nota">Carregando a fila…</p></div>`;
  $('#filaadd').addEventListener('click', adicionarNaFila);
  $('#filalimpar').addEventListener('click', () => { $('#filatexto').value = ''; $('#filaresumo').textContent = ''; });
  carregarFila();
  pararFila();
  F.timer = setInterval(() => {
    if (!$('#filalista') || S.pagina !== 'lancar') return pararFila();   // saiu da tela: para de atualizar
    if (!document.hidden) manterRolagem(carregarFila);
  }, 15000);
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

async function adicionarNaFila() {
  const caixa = $('#filatexto'), texto = caixa.value.trim();
  if (!texto) return avisar('Cole ou escaneie ao menos uma chave.', true);
  const botao = $('#filaadd'); botao.disabled = true;
  try {
    const r = await api('fila/adicionar', {texto});
    const n = (v, um, varios) => `${v} ${v === 1 ? um : varios}`;
    const invalidas = Array.isArray(r.invalidas) ? r.invalidas : [];
    const partes = [n(r.adicionadas || 0, 'adicionada', 'adicionadas'), n(r.ja_lancadas || 0, 'já lançada', 'já lançadas'),
      n(r.repetidas || 0, 'repetida', 'repetidas'), n(invalidas.length, 'inválida', 'inválidas')];
    $('#filaresumo').innerHTML = `<b>Resumo:</b> ${partes.join(' · ')}.` +
      (invalidas.length ? `<br><span class="perigo">Não pareceram chaves de 44 números (deixei na caixa para você corrigir):</span><br><small class="chave">${invalidas.map(esc).join('<br>')}</small>` : '');
    caixa.value = invalidas.join('\n');
    if (r.fila) { F.dados = r.fila; manterRolagem(async () => mostrarFila()); } else manterRolagem(carregarFila);
  } catch (e) { falha(e); }
  finally { botao.disabled = false; }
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
    aviso += `<p class="nota">Consultas restantes na janela atual: ${d.consultas_restantes}.</p>`;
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
  }).join(''), 'Nenhuma chave na fila.');
  lista.querySelectorAll('[data-compra]').forEach(b => b.addEventListener('click', () => abrir(Number(b.dataset.compra))));
  lista.querySelectorAll('[data-tentar]').forEach(b => b.addEventListener('click',
    () => acaoFila('fila/tentar-agora', b.dataset.tentar, 'A consulta desta chave foi pedida. Respeita o limite da SEFAZ.')));
  lista.querySelectorAll('[data-remover]').forEach(b => b.addEventListener('click', () => {
    if (confirm('Tirar esta chave da fila? Se a nota já foi lançada, a compra continua.')) acaoFila('fila/remover', b.dataset.remover, 'Chave removida da fila.');
  }));
}
