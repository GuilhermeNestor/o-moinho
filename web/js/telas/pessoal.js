/* Telas Funcionários e Extras (folha de pagamento): cadastro, registro mensal e lista de lançamentos.
   Rotas: GET /api/pessoal, POST /api/pessoal, POST /api/pessoal-registrar, POST /api/cadastro,
   POST /api/cadastro-excluir, POST /api/pessoal-excluir. */

// ---------- Funcionários e extras
const titulosEquipe = {funcionarios:'Folha de pagamento',extras:'Extras'};
let pedidoEquipe=0;
function diaDoPeriodo() {
  const p=periodo(), atual=hoje();
  if(p.fim && atual>p.fim) return p.fim;
  if(p.inicio && atual<p.inicio) return p.inicio;
  return atual;
}
function mesBonito(mes) {
  return new Date(mes+'-01T12:00:00').toLocaleDateString('pt-BR',{month:'long',year:'numeric'});
}
function tabelaEquipe(tipo,lista,editar=false) {
  const folha=tipo==='funcionarios';
  const cab=[...(editar?[]:[folha?'Mês':'Data']),'Nome',...(folha?['Função']:[]),'#Valor',...(editar?['']:[])];
  return tabela(cab,lista.map(x=>`<tr>
      ${editar?'':`<td class="eqdata">${folha?data(x.dia).slice(3):data(x.dia)}</td>`}
      <td><b>${esc(x.nome)}</b>${editar&&!folha?`<br><small class="muted">${data(x.dia)}</small>`:''}</td>${folha?`<td>${esc(x.funcao)}</td>`:''}
      <td class="n">${brl(x.valor)}</td>
      ${editar?`<td class="n"><button type="button" class="link" data-editar="${x.id}">Editar</button>
      <button type="button" class="link eqexcluir" data-excluir="${x.id}">Excluir</button></td>`:''}</tr>`).join(''),
      folha?'Nenhum funcionário na folha deste período.':'Nenhum extra lançado neste período.');
}
function detalheEquipe(d,sel){
  const folha=d.tipo_pessoal==='funcionarios';
  return `<section class="painel equipe"><div class="entre">
    <h2><i class="ponto" style="background:${cor(d.area)}"></i>${esc(d.area)} · ${brl(sel.total)}</h2>
    <button class="primario" onclick="ir('${folha?'funcionarios':'extras'}')">${folha?'Abrir funcionários':'Abrir extras'}</button>
    </div><p class="nota">${folha?`Cada folha entra nos gastos no dia em que o mês começa (dia ${S.inicioMes}).`:'Cada extra entra nos gastos na data escolhida.'}</p>
    ${tabelaEquipe(d.tipo_pessoal,d.pessoal)}</section>`;
}
async function paginaEquipe(){
  const pedido=++pedidoEquipe, tipo=S.pagina, folha=tipo==='funcionarios';
  const dia=S.diaEquipe || diaDoPeriodo(), mes=mesDoDia(dia);
  const params={tipo,mes};
  const d=await api('pessoal?'+qs(params));
  if(pedido!==pedidoEquipe||S.pagina!==tipo)return;
  const titulo=titulosEquipe[tipo], mesTexto=`${MESES[+mes.slice(5)-1]} ${mes.slice(0,4)}`;
  const faixaTexto=`${data(d.inicio)} a ${data(d.fim)}`;
  const corArea=cor(titulo);
  // quem já entrou nesta folha (ou neste dia, para extras) começa desmarcado
  const jaLancado=x=>d.lista.filter(l=>l.nome.toLowerCase()===x.nome.toLowerCase()&&(folha||l.dia===dia)).length;
  const noMes=x=>d.lista.filter(l=>l.nome.toLowerCase()===x.nome.toLowerCase()).length;
  const linhasCad=d.cadastro.map(x=>{
    const ja=jaLancado(x), n=noMes(x);
    return `<tr data-id="${x.id}" class="${ja?'desmarcado':''}">
      <td class="eqchk"><input type="checkbox" data-marcar ${ja?'':'checked'} aria-label="Registrar ${esc(x.nome)}"></td>
      <td><b>${esc(x.nome)}</b>${n?`<br><small class="muted">${folha?'já está na folha deste mês':`já lançado ${n}× neste mês`}</small>`:''}</td>
      ${folha?`<td>${esc(x.funcao)}</td>`:''}
      <td class="n"><input class="eqvalor" data-valor inputmode="decimal" maxlength="18" value="${(x.valor/100).toFixed(2).replace('.',',')}" aria-label="Valor de ${esc(x.nome)}"></td>
      <td class="n"><button type="button" class="link" data-cadeditar="${x.id}">Editar</button>
        <button type="button" class="link eqexcluir" data-cadexcluir="${x.id}">Remover</button></td></tr>`}).join('');
  conteudo.innerHTML=`<section class="painel equipe">
    <div class="entre">
      <div><h2>${folha?'Funcionários cadastrados':'Extras cadastrados'}</h2>
        <span class="nota">Marque quem entra e clique em <b>Registrar despesa</b>. Mudar o valor aqui vale só para este lançamento.</span>
      </div>
      <label>${folha?'Mês da folha':'Dia do extra'}
        ${folha?campoMes('eqperiodo',mes):`<input id="eqperiodo" type="date" value="${esc(dia)}" min="2000-01-01" max="9999-12-31">`}
        <small class="muted">${mesTexto}: ${faixaTexto}</small>
      </label>
    </div>
    <div class="eqcad">${tabela(['<input type="checkbox" id="eqtodos" aria-label="Marcar todos">','Nome',...(folha?['Função']:[]),'#Valor',''],linhasCad,
      folha?'Nenhum funcionário cadastrado. Cadastre abaixo.':'Nenhum extra cadastrado. Cadastre abaixo.')}</div>
    <div class="eqregistrar"><span id="eqresumo" class="muted"></span>
      <button class="primario" id="eqregistrar">Registrar despesa</button></div>
  </section>
  <section class="painel equipe">
    <h2 id="eqtitulo">${folha?'Cadastrar funcionário':'Cadastrar extra'}</h2>
    <span class="nota">O cadastro fica guardado para todos os meses. Alterar ou remover do cadastro não mexe nas despesas já registradas.</span>
    <form id="eqform" class="${folha?'':'eqextra'}" autocomplete="off">
      <label>Nome<input name="nome" placeholder="${folha?'Nome completo':'Ex. Garçom de sábado'}" required maxlength="120"></label>
      ${folha?'<label>Função<input name="funcao" placeholder="Ex. Cozinheiro" required maxlength="120"></label>':''}
      <label>Valor (R$)<input name="valor" placeholder="0,00" inputmode="decimal" required maxlength="18"></label>
      <button type="submit" class="primario" id="eqsalvar">Adicionar ao cadastro</button>
    </form>
    <button id="eqcancelar" class="link hidden">Cancelar edição</button>
  </section>
  <section class="painel equipe">
    <div class="entre eqresumo"><div>
      <h2><i class="ponto" style="background:${corArea}"></i>${titulo} · ${mesTexto}</h2>
      <small class="muted">${faixaTexto} · ${num(d.lista.length)} ${folha?(d.lista.length===1?'funcionário':'funcionários'):(d.lista.length===1?'lançamento':'lançamentos')}</small>
      </div><div class="eqtotal"><small class="muted">Total do mês</small><div class="total">${brl(d.total)}</div></div>
    </div>${tabelaEquipe(tipo,d.lista,true)}
    <button id="eqpainel" class="link" style="margin-top:12px">Ver gastos deste mês no painel →</button>
  </section>`;
  const form=$('#eqform'), campos=form.elements, seletor=$('#eqperiodo');
  let alterar=null, ocupado=false;
  const linhas=[...conteudo.querySelectorAll('.eqcad tr[data-id]')];
  const centavos=v=>{let t=String(v||'').replace(/R\$|\s/g,'');if(/^\d{1,3}(\.\d{3})+(,\d{1,2})?$/.test(t))t=t.replace(/\./g,'');return Math.round(Number(t.replace(',','.'))*100)};
  function resumo(){
    const marcadas=linhas.filter(l=>l.querySelector('[data-marcar]').checked);
    linhas.forEach(l=>l.classList.toggle('desmarcado',!l.querySelector('[data-marcar]').checked));
    const total=marcadas.reduce((t,l)=>t+(centavos(l.querySelector('[data-valor]').value)||0),0);
    $('#eqresumo').textContent=marcadas.length?`${marcadas.length} ${marcadas.length===1?'selecionado':'selecionados'} · ${brl(total)} em ${folha?mesTexto:data(dia)}`:'Ninguém marcado';
    $('#eqregistrar').disabled=!marcadas.length;
    const todos=$('#eqtodos'); if(todos){todos.checked=marcadas.length===linhas.length&&linhas.length>0;todos.indeterminate=marcadas.length>0&&marcadas.length<linhas.length}
  }
  conteudo.querySelector('.eqcad').addEventListener('input',resumo);
  if($('#eqtodos'))$('#eqtodos').onchange=e=>{linhas.forEach(l=>l.querySelector('[data-marcar]').checked=e.target.checked);resumo()};
  resumo();
  $('#eqpainel').onclick=()=>{ escolherMes(mes); ir('inicio'); };
  function atualizarPeriodo(valor){
    if(alterar||campos.nome.value||campos.valor.value){
      if(!confirm('Descartar os dados ainda não salvos e mudar de período?')){
        if(folha){const [nome,ano]=seletor.querySelectorAll('select');nome.value=+mes.slice(5)-1;ano.value=+mes.slice(0,4)}else seletor.value=dia;
        return}
    }
    S.diaEquipe=folha?iso(faixaMes(+valor.slice(0,4),+valor.slice(5)-1)[0]):valor;
    render();
  }
  if(folha)ligarMes('eqperiodo',atualizarPeriodo);
  else{  // ano pela metade (0002, 0020...) ainda está sendo digitado: espera terminar
    seletor.onchange=()=>{ if(seletor.value&&seletor.checkValidity()&&seletor.value!==dia)atualizarPeriodo(seletor.value); };
    seletor.onblur=()=>{ if(!seletor.value||!seletor.checkValidity())seletor.value=dia; };
  }
  async function gravar(rota, dados, mensagem){
    if(ocupado)return;
    ocupado=true;
    const botoes=[...conteudo.querySelectorAll('button, input, select'),...modal.querySelectorAll('button, input')];
    botoes.forEach(b=>b.disabled=true);
    try{
      const r=await api(rota,dados);
      if(r.aviso){
        if(!confirm(r.aviso+'\nDeseja registrar mesmo assim?'))return;
        await api(rota,{...dados,confirmar:true});
      }
      if(modal.open)modal.close();
      avisar(typeof mensagem==='function'?mensagem(r):mensagem);
      if(pedido!==pedidoEquipe||S.pagina!==tipo)return;
      await render();
    }catch(e){falha(e)}
    finally{ocupado=false;botoes.forEach(b=>b.disabled=false)}
  }
  $('#eqregistrar').onclick=()=>{
    const itens=linhas.filter(l=>l.querySelector('[data-marcar]').checked)
      .map(l=>({id:Number(l.dataset.id),valor:l.querySelector('[data-valor]').value}));
    if(!itens.length)return;
    const dados={...params,itens};
    if(!folha)dados.dia=dia;
    return gravar('pessoal-registrar',dados,r=>`Despesa registrada: ${itens.length} ${itens.length===1?'lançamento':'lançamentos'} em ${folha?mesTexto:data(dia)}.`);
  };
  form.onsubmit=e=>{
    e.preventDefault();
    const dados={tipo,...Object.fromEntries(new FormData(form))};
    if(alterar)dados.id=alterar.id;
    return gravar('cadastro',dados,alterar?'Cadastro atualizado.':`${dados.nome.trim()} adicionado ao cadastro.`);
  };
  $('#eqcancelar').onclick=()=>render();
  conteudo.querySelectorAll('[data-cadeditar]').forEach(b=>b.onclick=()=>{
    alterar=d.cadastro.find(x=>x.id===Number(b.dataset.cadeditar));
    campos.nome.value=alterar.nome;
    if(folha)campos.funcao.value=alterar.funcao;
    campos.valor.value=(alterar.valor/100).toFixed(2).replace('.',',');
    $('#eqtitulo').textContent=folha?'Editar funcionário do cadastro':'Editar extra do cadastro';
    $('#eqsalvar').textContent='Salvar cadastro';
    $('#eqcancelar').classList.remove('hidden');
    campos.nome.focus();form.scrollIntoView({block:'nearest'});
  });
  conteudo.querySelectorAll('[data-cadexcluir]').forEach(b=>b.onclick=()=>{
    const x=d.cadastro.find(x=>x.id===Number(b.dataset.cadexcluir));
    if(confirm(`Remover ${x.nome} do cadastro? As despesas já registradas continuam.`))
      return gravar('cadastro-excluir',{tipo,id:x.id},'Removido do cadastro.');
  });
  conteudo.querySelectorAll('[data-editar]').forEach(b=>b.onclick=()=>{
    const x=d.lista.find(x=>x.id===Number(b.dataset.editar));
    modal.innerHTML=`<div class="entre"><h2 style="margin:0">Editar lançamento · ${esc(x.nome)}</h2><button onclick="modal.close()">Fechar ✕</button></div>
      <form class="eqmodal" id="eqedita" autocomplete="off">
        <p class="nota">Altera só este lançamento de ${folha?mesTexto:data(x.dia)}. O cadastro não muda.</p>
        <label>Nome<input name="nome" required maxlength="120" value="${esc(x.nome)}"></label>
        ${folha?`<label>Função<input name="funcao" required maxlength="120" value="${esc(x.funcao)}"></label>`:
          `<label>Dia<input name="dia" type="date" required min="${d.inicio}" max="${d.fim}" value="${x.dia}"></label>`}
        <label>Valor (R$)<input name="valor" inputmode="decimal" required maxlength="18" value="${(x.valor/100).toFixed(2).replace('.',',')}"></label>
        <div><button class="primario">Salvar alterações</button></div>
      </form>`;
    modal.showModal();
    $('#eqedita').onsubmit=e=>{
      e.preventDefault();
      return gravar('pessoal',{...params,...Object.fromEntries(new FormData(e.target)),id:x.id},'Alterações salvas.');
    };
  });
  conteudo.querySelectorAll('[data-excluir]').forEach(b=>b.onclick=()=>{
    const x=d.lista.find(x=>x.id===Number(b.dataset.excluir));
    if(confirm(`Excluir ${x.nome} · ${brl(x.valor)} de ${folha?mesTexto:data(x.dia)}?`))
      return gravar('pessoal-excluir',{...params,id:x.id},'Lançamento excluído.');
  });
}

registrar('funcionarios', 'Funcionários', paginaEquipe, false);
registrar('extras', 'Extras', paginaEquipe, false);
