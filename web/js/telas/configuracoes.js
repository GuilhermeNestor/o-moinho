/* Tela Configurações (engrenagem no rodapé da barra lateral): empresa (somente leitura), mês da empresa,
   período da média de preços, backup, comparação de preços (vocabulário e regras aprendidas), consultas à SEFAZ,
   pastas e versão.
   Rotas: GET /api/configuracoes, POST /api/configuracoes/salvar, POST /api/inicio-mes, POST /api/backup,
   POST /api/abrir-pasta, GET /api/backup/situacao, GET /api/backups, POST /api/backup/restaurar,
   POST /api/backup/liberar-planilha, GET /api/config (reserva, se a rota nova faltar),
   GET/POST /api/comparacao/vocabulario, POST /api/comparacao/vocabulario-excluir, GET /api/comparacao/produtos,
   GET /api/regras, GET /api/regras-sub, POST /api/regra-area-excluir, POST /api/regra-sub-excluir.
   Se uma rota nova faltar, a seção correspondente mostra um aviso discreto e o resto da tela funciona. */
const CFG = {dados: {}, vocabulario: null};
const CLASSES_VOCAB = {produto: 'Produto', variante_nome: 'Outro nome do produto', tipo: 'Tipo', marca: 'Marca',
  caracteristica: 'Característica', ignorar: 'Ignorar a palavra'};
const MEDIAS = [['1', 'Último mês'], ['2', 'Últimos 2 meses'], ['3', 'Últimos 3 meses'], ['4', 'Últimos 4 meses'],
  ['6', 'Últimos 6 meses'], ['12', 'Último ano'], ['tudo', 'Todo o histórico'], ['tela', 'Usar o período do alto da tela']];

// Grava um pedaço das configurações e guarda a resposta; devolve true se deu certo.
async function salvarConfig(parcial, mensagem) {
  try {
    const r = await api('configuracoes/salvar', parcial);
    if (r && typeof r === 'object') Object.assign(CFG.dados, r);
    avisar(mensagem || 'Configuração salva.');
    return true;
  } catch (e) { falha(e); return false; }
}

async function paginaConfiguracoes() {
  let c, aviso = '';
  try { c = await api('configuracoes'); }
  catch (e) {   // rota nova ausente: mostra o que já se sabe
    const b = await api('config');
    c = {empresa: b.empresa, cnpj_mascarado: '', inicio_mes: b.inicio_mes, versao: b.versao,
         backup: {ultimo: b.backup || ''}, pastas: {}, media_meses: null};
    aviso = `<div class="alerta">Parte das configurações não está disponível agora (${esc(e.message)}). O mês da empresa e o backup continuam funcionando.</div>`;
  }
  CFG.dados = c;
  const b = c.backup || {}, tentativas = c.fila_resumo_tentativas ?? 3, intervalo = c.fila_resumo_intervalo_horas ?? 24;
  const pastaRotulo = {notas: 'Notas fiscais (XML)', comprovantes: 'Comprovantes (fotos e PDFs)', backups: 'Backups'};
  const mediaAtual = c.media_meses == null ? '' : String(c.media_meses);
  conteudo.innerHTML = `${aviso}
  <section class="painel"><h2>Empresa</h2>
    <p class="nota">Estes dados vêm do arquivo de configuração do programa e não mudam por aqui.</p>
    <div class="ficha"><div><small class="muted">Nome</small><b>${esc(c.empresa || '—')}</b></div>
      <div><small class="muted">CNPJ</small><b>${esc(c.cnpj_mascarado || '—')}</b></div></div></section>

  <section class="painel"><h2>Mês da empresa</h2>
    <p class="nota">Ex.: com o dia 10, o mês de Janeiro vai de 10/01 a 09/02. Vale para todos os filtros de mês (compras, notas, painel e folha). A folha de cada mês entra nos gastos nesse dia.</p>
    <form id="cfmes" class="acoes"><label>Mês começa no dia (1 a 28)
      <input name="dia" type="number" min="1" max="28" required value="${esc(c.inicio_mes ?? S.inicioMes)}"></label>
      <button class="primario" style="align-self:end">Salvar</button></form></section>

  <section class="painel"><h2>Período da média de preços</h2>
    <p class="nota">Na tela Preços, a média considera as compras deste período.</p>
    <label>Calcular a média sobre
      <select id="cfmedia">${mediaAtual === '' ? '<option value="" selected>Escolha…</option>' : ''}${MEDIAS.map(([v, t]) => `<option value="${v}" ${v === mediaAtual ? 'selected' : ''}>${t}</option>`).join('')}</select></label></section>

  <section class="painel"><h2>Backup</h2>
    <p class="nota">Último backup: <b>${b.ultimo ? esc(quando(b.ultimo)) : 'ainda não feito'}</b>${b.retencao ? ` · ${esc(b.retencao)}` : ''}${b.pasta ? `<br>Pasta: <span class="chave">${esc(b.pasta)}</span>` : ''}</p>
    ${b.onedrive ? '<div class="alerta">A pasta de dados parece estar dentro do OneDrive. Arquivos de banco de dados podem ser danificados pela sincronização: prefira uma pasta fora dele e use a pasta extra abaixo para uma cópia a mais.</div>' : ''}
    <div id="cfcopias"></div>
    <div class="acoes"><button class="primario" id="cfbackup">Fazer backup agora</button><button type="button" id="cfrestaurar">Restaurar um backup…</button></div>
    <div id="cflista"></div>
    <form id="cfextra" class="acoes" style="margin-top:12px"><label style="flex:1">Pasta extra para uma cópia dos backups (opcional)
      <input name="pasta" value="${esc(b.pasta_extra || '')}" placeholder="Ex.: D:\\Copias do Moinho"></label>
      <button style="align-self:end">Salvar pasta extra</button></form></section>

  <section class="painel"><h2>Comparação de preços</h2>
    <p class="nota">O programa separa cada item em produto, tipo, marca e tamanho usando este vocabulário. Se uma palavra for entendida errado, ensine aqui.
      Para corrigir um item específico, use <b>Corrigir separação</b> nas telas Preços ou Itens.</p>
    <h2 style="font-size:15px">Vocabulário</h2>
    <div id="cfvocab">Carregando…</div>
    <form id="cfvform" class="campos" autocomplete="off" style="margin-top:12px">
      <label>Palavra (como aparece na nota)<input name="termo" required maxlength="60" placeholder="Ex.: itálac"></label>
      <label>Classe<select name="classe">${Object.entries(CLASSES_VOCAB).map(([v, t]) => `<option value="${v}">${t}</option>`).join('')}</select></label>
      <label>Valor (o nome certo)<input name="valor" maxlength="60" placeholder="Ex.: Italac"></label>
      <label>Só para o produto (opcional)<input name="produto" list="cfprodutos" maxlength="80" placeholder="Vazio: vale para todos"></label>
      <datalist id="cfprodutos"></datalist>
      <div style="align-self:end"><button class="primario">Adicionar ao vocabulário</button></div></form>
    <details style="margin-top:14px" id="regras"><summary><b>Regras que o programa aprendeu com você (área e subgrupo)</b></summary>
      <p class="nota">Quando você muda a área de um item, pode ensinar uma palavra (ex.: “água” → Bebidas). Nas próximas notas, todo item com essa palavra segue a regra, qualquer marca.</p>
      <div id="regraslista">Carregando…</div></details></section>

  <section class="painel"><h2>Planilhas de caixa (vendas)</h2>
    <p class="nota">Pasta onde ficam as planilhas de caixa de cada mês (ex.: a pasta CAIXA do OneDrive). O programa lê todas as planilhas dela e das subpastas, sem alterar nenhuma, e mostra o resultado na tela Vendas. Quando uma planilha muda, a tela Vendas importa de novo sozinha.</p>
    <form id="cfvendas" class="acoes"><label style="flex:1">Pasta das planilhas
      <input name="pasta" value="${esc(c.vendas_pasta || '')}" placeholder="Ex.: C:\\Users\\voce\\OneDrive\\Área de Trabalho\\CAIXA"></label>
      <button class="primario" style="align-self:end">Salvar e importar</button></form></section>

  <section class="painel" id="cftaxas"><h2>Taxas da maquininha</h2>
    <p class="nota">Descontadas na conta da aba Lucro. Preencha só se o valor da planilha de caixa ainda não vem com a taxa descontada.</p>
    <form class="acoes" id="cftaxasform"><label>Débito (%)<input name="debito" inputmode="decimal" size="6"></label>
      <label>Crédito (%)<input name="credito" inputmode="decimal" size="6"></label>
      <button class="primario" style="align-self:end">Salvar taxas</button></form></section>

  <section class="painel"><h2>Fechamentos do Gourmet</h2>
    <p class="nota">${c.fechamentos_automatica ? `<b>Ligado:</b> lendo sozinho a pasta <b>${esc(c.fechamentos_automatica)}</b>, onde chegam os fechamentos dos computadores do caixa. Preencha abaixo só se quiser outra pasta.` : 'Pasta onde ficam os fechamentos de caixa. Depois de rodar o Instalar.bat neste computador (opção PC 1), ela é achada sozinha.'} Os fechamentos exportados em XLS pelo Gourmet também podem ficar na pasta das planilhas de caixa, sem preencher nada aqui. Eles servem para conferir: as vendas e o lucro vêm só da planilha de caixa.</p>
    <form id="cffech" class="acoes"><label style="flex:1">Pasta dos fechamentos
      <input name="pasta" value="${esc(c.fechamentos_pasta || '')}" placeholder="Ex.: \\\\CAIXA-PC\\Fechamentos"></label>
      <button class="primario" style="align-self:end">Salvar e ler</button></form></section>

  <div id="cfleituras"></div>

  <section class="painel"><h2>Planilha de boletos (financeiro)</h2>
    <p class="nota">Arquivo do Excel em que o financeiro marca o que foi pago. O programa lê e também grava nela os boletos novos e os pagamentos feitos aqui, sempre com uma cópia de segurança antes. Precisa estar numa pasta deste computador (pode ser a do OneDrive); o link do navegador não serve. Quando a planilha muda, a tela Boletos lê de novo sozinha. Deixe vazio para marcar os pagamentos no próprio programa.</p>
    <form id="cfboletos" class="acoes"><label style="flex:1">Arquivo da planilha
      <input name="arquivo" value="${esc(c.boletos_planilha || '')}" placeholder="Ex.: C:\\Users\\voce\\OneDrive\\boletos.xlsx"></label>
      <button class="primario" style="align-self:end">Salvar e ler</button></form>
    <label class="check"><input type="checkbox" id="cfblgravar" ${c.boletos_gravar ? 'checked' : ''}> Gravar na planilha os boletos novos e os pagamentos feitos no programa</label>
    <p class="nota">Com a planilha aberta no Excel deste computador, o programa espera fechar. Só o modelo com a tabela de pagos ao lado é gravado; as outras planilhas são só lidas.</p></section>

  <div id="cfblplanilhas"></div>

  <section class="painel"><h2>Consultas à SEFAZ</h2>
    <label class="check"><input type="checkbox" id="cfrms" ${c.sefaz_combinado_rms ? 'checked' : ''}> Consultas à SEFAZ combinadas com o RMS</label>
    <p class="nota">Marque só depois de combinar com o RMS (ou com o contador) a “ciência da operação”. Sem isso a fila de consultas não pesquisa na SEFAZ.</p>
    <p class="nota">Limite da SEFAZ: <b>${esc(c.sefaz_limite || '10 consultas a cada 65 min')}</b>. O programa respeita este limite e ele não pode ser mudado.</p>
    <form id="cffila" class="campos">
      <label>Tentativas para uma nota que veio só como resumo (1 a 5)<input name="tentativas" type="number" min="1" max="5" value="${esc(tentativas)}"></label>
      <label>Intervalo entre tentativas, em horas (6 a 72)<input name="intervalo" type="number" min="6" max="72" value="${esc(intervalo)}"></label>
      <div style="align-self:end"><button>Salvar</button></div></form></section>

  <section class="painel"><h2>Pastas</h2>
    ${Object.keys(pastaRotulo).map(q => `<div class="entre" style="margin-bottom:8px"><div><b>${pastaRotulo[q]}</b>${(c.pastas || {})[q] ? `<br><small class="chave muted">${esc(c.pastas[q])}</small>` : ''}</div>
      ${S.windows ? `<button data-pasta="${q}">Abrir pasta</button>` : ''}</div>`).join('')}</section>

  <section class="painel"><h2>Sobre</h2>
    <p>O Moinho | Gestão de gastos · versão <b>${esc(c.versao || '')}</b></p>
    <p class="nota">Só consulta notas. Não emite, não cancela e não manifesta nada.</p></section>`;

  $('#cfmes').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const r = await api('inicio-mes', {dia: Number(e.target.dia.value)});
      S.inicioMes = r.inicio_mes; prepararMeses(); mostrarFaixa();
      avisar(`Pronto: o mês agora começa no dia ${r.inicio_mes}.`);
    } catch (er) { falha(er); }
  });
  $('#cfmedia').addEventListener('change', e => { if (e.target.value) salvarConfig({media_meses: e.target.value}, 'Período da média salvo.'); });
  avisosCopias();
  $('#cfrestaurar').addEventListener('click', listarCopias);
  $('#cfbackup').addEventListener('click', e => backupAgora(e.currentTarget).then(() => paginaConfiguracoes()));
  $('#cfextra').addEventListener('submit', async e => {
    e.preventDefault();
    if (await salvarConfig({backup_pasta_extra: e.target.pasta.value.trim()}, 'Pasta extra salva.')) paginaConfiguracoes();
  });
  $('#cfvendas').addEventListener('submit', async e => {
    e.preventDefault();
    const pasta = e.target.pasta.value.trim();
    if (await salvarConfig({vendas_pasta: pasta}, pasta ? 'Pasta das planilhas salva.' : 'Pasta das planilhas removida.') && pasta && await importarVendas()) ir('vendas');
  });
  api('lucro/taxas').then(t => { const f = $('#cftaxasform'); if (!f) return;
    f.debito.value = t.debito.replace('.', ','); f.credito.value = t.credito.replace('.', ',');
    if (S.verTaxas) { S.verTaxas = false; $('#cftaxas').scrollIntoView(); }
  }).catch(falha);
  $('#cftaxasform').addEventListener('submit', async e => {
    e.preventDefault();
    try { await api('lucro/taxas', Object.fromEntries(new FormData(e.target))); avisar('Taxas salvas.'); } catch (x) { falha(x); }
  });
  $('#cffech').addEventListener('submit', async e => {
    e.preventDefault();
    const pasta = e.target.pasta.value.trim();
    if (await salvarConfig({fechamentos_pasta: pasta}, pasta ? 'Pasta dos fechamentos salva.' : 'Pasta dos fechamentos removida.') && pasta && await importarVendas()) ir('configuracoes', {verLeituras: true});
  });
  $('#cfboletos').addEventListener('submit', async e => {
    e.preventDefault();
    const arquivo = e.target.arquivo.value.trim();
    if (await salvarConfig({boletos_planilha: arquivo}, arquivo ? 'Planilha de boletos salva.' : 'Planilha de boletos removida.') && arquivo && await lerPlanilhaBoletos()) ir('boletos');
  });
  $('#cfblgravar').addEventListener('change', e => salvarConfig({boletos_gravar: e.target.checked ? 1 : 0},
    e.target.checked ? 'Gravação na planilha ligada.' : 'Gravação na planilha desligada: o programa só lê.'));
  $('#cfrms').addEventListener('change', e => salvarConfig({sefaz_combinado_rms: e.target.checked ? 1 : 0},
    e.target.checked ? 'Consultas à SEFAZ combinadas com o RMS: marcado.' : 'Consultas à SEFAZ combinadas com o RMS: desmarcado.'));
  $('#cffila').addEventListener('submit', e => {
    e.preventDefault();
    salvarConfig({fila_resumo_tentativas: Number(e.target.tentativas.value), fila_resumo_intervalo_horas: Number(e.target.intervalo.value)}, 'Tentativas e intervalo salvos.');
  });
  conteudo.querySelectorAll('[data-pasta]').forEach(b => b.addEventListener('click', () => abrirPasta(b.dataset.pasta)));
  $('#cfvform').addEventListener('submit', adicionarVocabulario);
  carregarVocabulario();
  carregarRegras();
  carregarPlanilhasBoletos().then(() => {   // veio de Boletos ou do Lucro
    if (S.verPlanilhas) { S.verPlanilhas = false; $('#cfboletos')?.closest('.painel').scrollIntoView(); }
  });
  carregarLeituras().then(() => {   // veio do link da tela Vendas: já mostra as planilhas lidas
    if (S.verLeituras) { S.verLeituras = false; $('#cfleituras')?.scrollIntoView(); }
  });
  api('comparacao/produtos?' + qs({q: ''})).then(r => {
    const alvo = $('#cfprodutos'); if (alvo && Array.isArray(r)) alvo.innerHTML = r.map(p => `<option value="${esc(p.nome)}">`).join('');
  }).catch(() => {});
}

async function backupAgora(btn) {
  btn.disabled = true;
  try {
    const r = await api('backup', {});
    avisar('Backup feito em dados/backups.');
  } catch (e) { falha(e); } finally { btn.disabled = false; atualizarBackup(); }
}

// ---------- avisos e restauração das cópias
async function avisosCopias() {
  let s; try { s = await api('backup/situacao'); } catch { return; }
  const alvo = $('#cfcopias'); if (!alvo) return;
  alvo.innerHTML = s.avisos.map(a => `<div class="alerta">${esc(a)}</div>`).join('') + (s.planilha_em_espera
    ? `<div class="alerta">Um backup foi restaurado. O programa não está gravando na planilha de boletos, para não escrever dados antigos nela.
        Confira a planilha; o que estava esperando para ir a ela na data da cópia não será gravado.
        <br><button type="button" id="cfliberar">Conferi a planilha: voltar a gravar</button></div>` : '');
  $('#cfliberar')?.addEventListener('click', async () => {
    try { await api('backup/liberar-planilha', {}); avisar('Gravação na planilha liberada.'); avisosCopias(); atualizarBackup(); }
    catch (e) { falha(e); }
  });
}
function nomeCopia(nome) {
  return nome.startsWith('manual-') ? 'Feita por você' : nome.startsWith('antes-restaurar') ? 'Antes de uma restauração'
    : nome.startsWith('antes-') ? 'Antes de atualizar o programa' : 'Automática';
}
async function listarCopias() {
  const alvo = $('#cflista'); alvo.innerHTML = '<p class="nota">Lendo as cópias…</p>';
  let copias; try { copias = (await api('backups')).copias; } catch (e) { alvo.innerHTML = `<p class="perigo">${esc(e.message)}</p>`; return; }
  alvo.innerHTML = tabela(['Data', 'Tipo', '#Tamanho', '#Compras', 'Última compra', ''], copias.map((x, j) => `<tr>
    <td>${esc(quando(x.quando))}</td><td>${esc(nomeCopia(x.nome))}</td><td class="n">${esc(tamanho(x.tamanho))}</td>
    <td class="n">${x.compras == null ? 'não dá para ler' : esc(x.compras)}</td><td>${x.ultima_compra ? esc(data(x.ultima_compra)) : '—'}</td>
    <td class="n">${x.compras == null ? '' : `<button type="button" data-copia="${j}">Restaurar</button>`}</td></tr>`).join(''),
    'Nenhuma cópia na pasta de backups.');
  alvo.querySelectorAll('[data-copia]').forEach(b => b.addEventListener('click', () => restaurarCopia(copias[+b.dataset.copia], b)));
}
async function restaurarCopia(x, btn) {
  if (!confirm(`Restaurar a cópia de ${quando(x.quando)} (${x.compras} compras)?\n\n` +
    `VOCÊ PERDE tudo o que foi lançado ou mudado depois dessa data: compras, notas, pagamentos, fotos e ajustes.\n\n` +
    'Antes de trocar, o programa guarda uma cópia de como está agora.')) return;
  btn.disabled = true;
  try {
    await api('backup/restaurar', {nome: x.nome});
    alert('Cópia restaurada. A tela vai recarregar.');
    location.reload();
  } catch (e) { falha(e); btn.disabled = false; }
}

// ---------- vocabulário da comparação de preços
async function carregarVocabulario() {
  const alvo = $('#cfvocab'); if (!alvo) return;
  try {
    const r = await api('comparacao/vocabulario');
    CFG.vocabulario = Array.isArray(r) ? r : [];
    alvo.innerHTML = tabela(['Palavra', 'Classe', 'Valor', 'Produto', ''], CFG.vocabulario.map((x, j) => `<tr>
      <td><b>${esc(x.termo)}</b></td><td>${esc(CLASSES_VOCAB[x.classe] || x.classe)}</td><td>${esc(x.valor || '—')}</td>
      <td>${esc(x.produto || 'Todos')}</td>
      <td class="n"><button class="link perigo" data-vexcluir="${j}">excluir</button></td></tr>`).join(''),
      'Nenhuma palavra no vocabulário ainda.');
    alvo.querySelectorAll('[data-vexcluir]').forEach(b => b.addEventListener('click', async () => {
      const x = CFG.vocabulario[Number(b.dataset.vexcluir)];
      if (!confirm(`Excluir "${x.termo}" do vocabulário? Itens já separados só mudam quando forem analisados de novo.`)) return;
      try {
        const r = await api('comparacao/vocabulario-excluir', {termo: x.termo, produto: x.produto || ''});
        avisar(r.atualizados ? `Palavra excluída. ${r.atualizados} ${r.atualizados === 1 ? 'item reanalisado' : 'itens reanalisados'}.` : 'Palavra excluída.');
        carregarVocabulario();
      } catch (e) { falha(e); }
    }));
  } catch (e) { alvo.innerHTML = `<p class="nota">O vocabulário não está disponível agora. ${esc(e.message)}</p>`; }
}
async function adicionarVocabulario(e) {
  e.preventDefault();
  const f = e.target, o = {termo: f.termo.value.trim(), classe: f.classe.value, valor: f.valor.value.trim(), produto: f.produto.value.trim()};
  if (o.classe !== 'ignorar' && !o.valor) return avisar('Escreva o valor (o nome certo) para esta palavra.', true);
  try {
    const r = await api('comparacao/vocabulario', o);
    avisar(r.atualizados ? `Palavra salva. ${r.atualizados} ${r.atualizados === 1 ? 'item reanalisado' : 'itens reanalisados'}.` : 'Palavra salva.');
    f.reset(); carregarVocabulario();
  } catch (er) { falha(er); }
}

// ---------- regras aprendidas de área e subgrupo (antes ficavam no fim da tela Itens)
async function carregarRegras() {
  const alvo = $('#regraslista'); if (!alvo) return;
  try {
    const [r, rs] = await Promise.all([api('regras'), api('regras-sub')]);
    const linhas = [...r.map(x => ({...x, destino: x.area, tipo: 'area'})), ...rs.map(x => ({...x, destino: `${x.area} › ${x.sub}`, tipo: 'sub'}))];
    alvo.innerHTML = linhas.length ? tabela(['Palavra', 'Vai para', ''], linhas.map(x => `<tr><td><b>${esc(x.termo)}</b></td>
      <td><i class="ponto" style="background:${cor(x.area)}"></i>${esc(x.destino)}</td>
      <td class="n"><button class="link perigo" data-termo="${esc(x.termo)}" data-tipo="${x.tipo}">remover</button></td></tr>`).join(''))
      : '<p class="vazio">Nenhuma regra ainda. Mude a área ou o subgrupo de um item e escolha “Aprender”.</p>';
    alvo.querySelectorAll('[data-termo]').forEach(b => b.onclick = async () => {
      if (!confirm(`Remover a regra "${b.dataset.termo}"? Itens já classificados continuam como estão.`)) return;
      try { await api(b.dataset.tipo === 'sub' ? 'regra-sub-excluir' : 'regra-area-excluir', {termo: b.dataset.termo}); carregarRegras(); } catch (e) { falha(e); }
    });
  } catch (e) { alvo.innerHTML = `<p class="perigo">${esc(e.message)}</p>`; }
}

registrar('configuracoes', 'Configurações', paginaConfiguracoes, false);
