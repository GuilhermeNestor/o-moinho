/* Tela Preços: comparação de preços por produto e tamanho (média, último, menor valor, variação),
   detalhe com gráfico, painéis "Por marca" e "Por tipo", lista "Para conferir" e correção manual da separação.
   Quadro "Carnes compradas" no alto (GET /api/carnes).
   Rotas: GET /api/precos, POST /api/preco-regra, GET /api/comparacao/conferir (via js/separacao.js). */

// ---------- Preços
const filtroInicial = {q:'',area:'',sub:'',fornecedor:'',origem:'',filtro:'',ordem:'recente'};
const P = {f:{...filtroInicial},pedido:0,lista:[],det:null};
const unPreco = x => x.tamanho ? `un. de ${esc(x.tamanho)}` : ({UN:'un.',KG:'kg',L:'L'})[x.un];
const valorPreco = v => v == null ? '—' : v > 0 && v < 1
  ? (v/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:5}) : brl(v);
// Nome do grupo: produto + tamanho (ex.: "Leite · 1 L"); sem os campos novos, usa o nome de antes.
const nomeGrupo = x => (x.produto || x.nome) + (x.tamanho && !String(x.produto || x.nome).includes(x.tamanho) ? ' · ' + x.tamanho : '');
const contaMarcas = n => n > 0 ? `${n} ${n === 1 ? 'marca' : 'marcas'}` : '';
// Menor valor já registrado: valor com data, marca e fornecedor na dica (title).
function menorValor(m) {
  if (!m || m.valor == null) return '<span class="muted">—</span>';
  const dica = [m.dia ? data(m.dia) : '', m.marca, m.fornecedor].filter(Boolean).join(' · ');
  return `<span title="${esc(dica)}">${valorPreco(m.valor)}</span>`;
}
function mudouPreco(v) {
  if(v==null) return '<span class="muted" title="Só uma compra">—</span>';
  if(Math.abs(v)<0.00001) return '<span class="tag">Estável</span>';
  const n = Math.abs(v)<0.1 ? '&lt;0,1' : Math.abs(v).toLocaleString('pt-BR',{maximumFractionDigits:1});
  return `<span class="tag ${v>0?'fora':'paga'}">${v>0?'▲':'▼'} ${n}%</span>`;
}
function paginaPrecos(){
  const f=P.f;
  conteudo.innerHTML=`<details class="painel hidden" id="pcarnes"></details><section id="precos" class="painel">
    <div id="pfiltros">
      <label>Buscar<input type="search" name="q" placeholder="Produto, marca, código ou fornecedor" value="${esc(f.q)}"></label>
      <label>Área<select name="area"><option value="">Todas as áreas</option>${opcoesArea(f.area)}</select></label>
      <label>Subgrupo<select name="sub"><option value="">Todos os subgrupos</option><option value="-">Sem subgrupo</option>${
        Object.entries(S.subgrupos).filter(([a])=>!f.area||a===f.area).map(([a,l])=>`<optgroup label="${esc(a)}">${l.map(x=>`<option>${esc(x)}</option>`).join('')}</optgroup>`).join('')}</select></label>
      <label>Fornecedor<select name="fornecedor"><option value="">Todos os fornecedores</option></select></label>
      <label>Origem<select name="origem"><option value="">Todas as origens</option><option>NF-e</option><option value="Manual">Manual</option></select></label>
    </div>
    <div class="entre pbar"><div class="acoes">
      <select name="filtro" aria-label="Variação"><option value="">Todos os preços</option><option value="alta">Subiram</option><option value="queda">Caíram</option><option value="repetidos">Duas compras ou mais</option><option value="revisar">Para conferir</option><option value="separacao">Separação para conferir</option></select>
      <select name="ordem" aria-label="Ordenação"><option value="recente">Mais recentes</option><option value="nome">Produto de A a Z</option><option value="sub">Por área e subgrupo</option><option value="compras">Mais comprados</option><option value="alta">Maiores altas</option><option value="queda">Maiores quedas</option><option value="preco">Maior preço</option></select>
    </div><button class="link" id="plimpar">Limpar filtros</button></div>
    <div id="plista" aria-live="polite">Buscando compras…</div>
    <details class="nota"><summary>Como os preços são calculados?</summary>
      <p>O preço usa o total líquido do item dividido pela quantidade convertida. A média é ponderada pelas quantidades. A variação compara as duas últimas compras do período. No mesmo dia, vale por último a compra registrada por último.</p>
      <p>A data é a da compra. Descontos e devoluções do item entram na conta. Frete, descontos gerais, juros e pagamentos ficam fora. Bonificações, notas canceladas e compras excluídas não entram.</p>
      <p>O preço é sempre por <b>unidade ou pacote</b> (garrafa, lata, pacote de 5 kg…) ou por <b>kg</b>, e kg só vale para o que a nota cobra por peso (carnes). Embalagem fechada com gramagem fixa é unidade/pacote. Caixas e fardos são abertos pela quantidade que vem dentro. Cada tamanho de embalagem fica separado (ex.: 350 ml e 600 ml, ou 1 kg e 5 kg). Se o programa não conseguir descobrir a quantidade ou o tamanho, o item vai para “para conferir”.</p>
    </details></section>`;
  const raiz=$('#precos');
  raiz.querySelectorAll('select').forEach(s=>{
    s.value=f[s.name];
    s.onchange=()=>{f[s.name]=s.value;S.pg=0;if(s.name==='area'){f.sub='';paginaPrecos();return}listaPrecos()};
  });
  raiz.querySelector('input').oninput=e=>{
    f.q=e.target.value;S.pg=0;
    clearTimeout(P.timer); P.pedido++;
    P.timer=setTimeout(()=>{if(raiz.isConnected) listaPrecos()},260);
  };
  $('#plimpar').onclick=()=>{P.f={...filtroInicial};S.pg=0;paginaPrecos()};
  quadroCarnes();
  return listaPrecos();
}
// Carnes compradas no período: kg e R$/kg por corte. É compra, não consumo.
async function quadroCarnes(){
  const alvo=$('#pcarnes');
  let d;
  try{ d=await api('carnes?'+qs(periodo())); }catch{return}
  if(!alvo.isConnected||!d.lista.length) return;
  const kg=v=>v.toLocaleString('pt-BR',{maximumFractionDigits:1})+' kg';
  const porPessoa=d.kg_pessoa==null?'':` · ${d.kg_pessoa.toLocaleString('pt-BR',{maximumFractionDigits:3})} kg por pessoa`;
  alvo.classList.remove('hidden');
  alvo.innerHTML=`<summary><b>Carnes compradas no período:</b> ${kg(d.kg)} · ${brl(d.total)}${porPessoa}</summary>
    <p class="nota">É o que foi <b>comprado</b>, não o que foi consumido (o estoque não entra).${
      d.anterior?` A variação do R$/kg compara com ${data(d.anterior.inicio)} a ${data(d.anterior.fim)}.`:''}${
      porPessoa?` Por pessoa: kg comprados divididos por ${num(d.pessoas)} pessoas em ${d.dias} dias de vendas lançadas.`:''}</p>`+
    tabela(['Corte','#Comprado','#R$/kg médio','#Variação','#Total'],d.lista.map(x=>`<tr><td>${esc(x.nome)}</td>
      <td class="n">${kg(x.kg)}</td><td class="n">${brl(x.preco)}</td><td class="n">${x.variacao==null?'—':mudouPreco(x.variacao)}</td>
      <td class="n">${brl(x.total)}</td></tr>`).join(''));
}
function filtrarPrecos(filtro){
  P.f.filtro=filtro; S.pg=0; $('#precos [name=filtro]').value=filtro;listaPrecos();
}
function pgPrecos(n){S.pg=n;listaPrecos()}
async function listaPrecos(){
  clearTimeout(P.timer);
  const alvo=$('#plista'), pedido=++P.pedido;
  if(!alvo)return;
  const params={...periodo(),...P.f,pagina:S.pg};
  const revisar=params.filtro==='revisar', separacao=params.filtro==='separacao';
  $('#precos [name=ordem]').disabled=revisar||separacao;
  alvo.style.opacity='.55';alvo.inert=true;
  try{
    if(separacao){ await listaSeparacao(alvo,pedido); return; }
    const r=await api('precos?'+qs(params));
    if(!alvo.isConnected||pedido!==P.pedido)return;
    P.lista=r.lista; P.params=params; S.pg=r.pagina;
    const select=$('#precos [name=fornecedor]');
    select.innerHTML='<option value="">Todos os fornecedores</option>'+r.fornecedores.map(x=>`<option value="${x.id}">${esc(x.nome)}</option>`).join('');
    if(params.fornecedor&&!r.fornecedores.some(x=>String(x.id)===params.fornecedor)){
      P.f.fornecedor='';return listaPrecos();
    }
    select.value=params.fornecedor;
    const pags=Math.ceil(r.quantidade/r.por_pagina);
    const pag=pags>1?`<div class="acoes"><button onclick="pgPrecos(${S.pg-1})" ${!S.pg?'disabled':''}>Anterior</button>
      <small>${S.pg+1} de ${pags}</small><button onclick="pgPrecos(${S.pg+1})" ${S.pg+1>=pags?'disabled':''}>Próxima</button></div>`:'';
    const abas=`<div class="entre psum"><div class="acoes"><b>${num(r.quantidade)} ${revisar?'para conferir':r.quantidade===1?'produto':'produtos'}</b>
      ${revisar?`<button class="link" onclick="filtrarPrecos('')">Voltar aos preços (${r.produtos})</button>`:
      r.pendentes?`<button class="tag aberta" onclick="filtrarPrecos('revisar')">${r.pendentes} para conferir →</button>`:''}
      <button class="link" onclick="filtrarPrecos('separacao')">Separação para conferir</button></div>${pag}</div>`;
    if(revisar){
      alvo.innerHTML=abas+`<p class="nota">Estas descrições ficam fora da média até a conferência. Abaixo aparece a última ocorrência de cada uma.</p>`+
        tabela(['Descrição original','Fornecedor','#Na compra','#Total do item',''],r.lista.map((x,j)=>`<tr>
         <td><b>${esc(x.descricao)}</b><br><small class="muted">${esc(x.erro)}</small></td><td>${esc(x.fornecedor)}<br><small>${data(x.dia)}</small></td>
         <td class="n">${num(x.qtd)} ${esc(x.unidade)}</td><td class="n">${brl(x.total)}</td>
         <td><button onclick="regraPreco(${j},true)">Conferir</button></td></tr>`).join(''),'Tudo conferido para estes filtros.');
    }else{
      const rotuloMedia=(r.lista.find(x=>x.media_rotulo)||{}).media_rotulo||'Média';
      alvo.innerHTML=abas+tabela(['Produto','Última compra','#'+rotuloMedia,'#Menor valor','#Último preço','#Variação','#Compras'],
        r.lista.map((x,j)=>`<tr class="clic" onclick="historicoPreco(${j})">
         <td><button class="pitem">${esc(nomeGrupo(x))}</button>${x.conferir?' <span class="tag aberta" title="O programa não teve certeza da separação deste item">conferir</span>':''}
           <br><small class="muted">por ${unPreco(x)}${x.marcas?` · ${contaMarcas(x.marcas)}`:''}${x.sub?` · ${esc(x.sub)}`:''}</small></td>
         <td>${data(x.dia)}<br><small class="muted">${esc(x.fornecedor)}</small></td>
         <td class="n">${valorPreco(x.media)}</td><td class="n">${menorValor(x.menor)}</td><td class="n"><b>${valorPreco(x.ultimo)}</b></td>
         <td class="n">${mudouPreco(x.variacao)}</td><td class="n">${x.compras} <span class="muted"> ›</span></td></tr>`).join(''),
        'Nenhum preço com estes filtros. Confira o período e as embalagens pendentes.')+
        `<p class="nota">Clique no produto para abrir o gráfico. A variação compara as duas últimas compras.</p>`;
    }
  }catch(e){if(pedido===P.pedido) alvo.innerHTML=`<p class="perigo">${esc(e.message)}</p>`}
  finally{if(pedido===P.pedido){alvo.style.opacity='';alvo.inert=false}}
}
// Lista "Separação para conferir": itens que o programa não teve certeza de como separar (produto, marca, tamanho).
async function listaSeparacao(alvo,pedido){
  let lista;
  try{ lista=await api('comparacao/conferir'); }
  catch(e){
    if(pedido===P.pedido) alvo.innerHTML=`<div class="entre psum"><button class="link" onclick="filtrarPrecos('')">Voltar aos preços</button></div>
      <p class="nota">A lista de separação para conferir não está disponível agora. ${esc(e.message)}</p>`;
    return;
  }
  if(!alvo.isConnected||pedido!==P.pedido) return;
  P.conferir=Array.isArray(lista)?lista:[];
  const separado=x=>[x.produto,x.tipo,x.marca,...(x.caracteristicas||[]),x.tamanho].filter(Boolean).map(esc).join(' · ')||'<span class="muted">sem separação</span>';
  alvo.innerHTML=`<div class="entre psum"><div class="acoes"><b>${num(P.conferir.length)} ${P.conferir.length===1?'item':'itens'} para conferir</b>
      <button class="link" onclick="filtrarPrecos('')">Voltar aos preços</button></div></div>
    <p class="nota">O programa separou estes itens sozinho, mas não teve certeza. Confira e, se estiver errado, corrija: ele grava a correção e usa nas próximas notas.</p>`+
    tabela(['Descrição original','Como o programa separou','#Compras','Última compra',''],P.conferir.map((x,j)=>`<tr>
      <td><b>${esc(x.descricao)}</b><br><small class="muted">${esc(x.motivo||'')}</small></td><td>${separado(x)}</td>
      <td class="n">${Number(x.vezes)||0}</td><td>${data(x.ultimo_dia)}</td>
      <td class="n"><button data-corrigir="${j}" style="white-space:nowrap">Corrigir separação</button></td></tr>`).join(''),'Nada para conferir na separação.');
  alvo.querySelectorAll('[data-corrigir]').forEach(b=>b.addEventListener('click',
    ()=>corrigirSeparacao(P.conferir[Number(b.dataset.corrigir)].id,listaPrecos)));
}
async function historicoPreco(j){
  const grupo=P.lista[j].id, pedido=P.pedido;
  try{
    const d=await api('precos?'+qs({...P.params,grupo}));
    if(pedido!==P.pedido||S.pagina!=='precos') return;
    P.det=d;mostrarHistorico();
  }catch(e){falha(e)}
}
function mostrarHistorico(){
  const d=P.det,x=d.resumo,menor=x.menor||d.menor;
  modal.innerHTML=`<div class="entre"><div><h2 class="ptitulo">${esc(nomeGrupo(x))} <span class="muted">/ ${unPreco(x)}</span></h2>
    <small class="muted">${x.compras} ${x.compras===1?'compra':'compras'} · ${data(d.dias[0].dia)} a ${data(x.dia)}</small></div>
    <button onclick="modal.close()">Fechar ✕</button></div>
    <div class="pmetricas">
      <div><small>Último preço</small><b>${valorPreco(x.ultimo)} ${mudouPreco(x.variacao)}</b></div>
      <div><small>${esc(x.media_rotulo||'Média ponderada')}</small><b>${valorPreco(x.media)}</b></div>
      <div><small>Menor preço</small><b>${valorPreco(x.minimo)}</b></div>
      <div><small>Maior preço</small><b>${valorPreco(x.maximo)}</b></div>
    </div>
    ${menor&&menor.valor!=null?`<p class="nota">Menor valor registrado: <b>${valorPreco(menor.valor)}</b>${menor.dia?` em ${data(menor.dia)}`:''}${menor.marca?` · ${esc(menor.marca)}`:''}${menor.fornecedor?` · ${esc(menor.fornecedor)}`:''}</p>`:''}
    <div class="acoes" style="margin-bottom:8px"><button type="button" id="pcorrigir">Corrigir separação</button>
      <small class="muted">Se o produto, a marca ou o tamanho estiverem errados, corrija e o programa grava.</small></div>
    <div class="entre"><b>Preço por dia</b><span class="nota" id="pdia"></span></div>
    <div id="pgrafico"></div>
    <div class="nota"><span class="ptraco"></span> Média do período · ${d.dias.length===1?'Só há uma data com compras.':'Cada ponto mostra a média do dia, ponderada pela quantidade.'}</div>
    ${painelPor('Por marca','Marca',d.por_marca)}${painelPor('Por tipo','Tipo',d.por_tipo)}
    <details><summary>Comparar fornecedores (${d.fornecedores.length})</summary>
    ${tabela(['Fornecedor','#Compras','Última compra','#Média','#Último preço'],d.fornecedores.map(f=>`<tr><td>${esc(f.fornecedor)}</td><td class="n">${f.compras}</td><td>${data(f.dia)}</td>
      <td class="n">${valorPreco(f.preco)}</td><td class="n"><b>${valorPreco(f.ultimo)}</b></td></tr>`).join(''))}</details>
    <h2>Histórico de compras</h2>
    ${tabela(['Data','Fornecedor e descrição original','#Quantidade','#Preço / '+unPreco(x),''], d.linhas.map((l,j)=>`<tr>
      <td><button class="link" onclick="abrir(${l.compra})">${data(l.dia)}</button><br><small class="muted">${esc(l.origem)}</small></td>
      <td>${esc(l.fornecedor)}<br><small class="muted">${esc(l.descricao)}</small></td>
      <td class="n">${num(l.quantidade)} ${esc(l.un)}<br><small class="muted">${num(l.qtd)} ${esc(l.unidade)} · ${brl(l.total)}</small></td>
      <td class="n"><b>${valorPreco(l.preco)}</b></td><td><button class="link" onclick="regraPreco(${j},false)">${l.fonte==='Regra salva'?'Editar regra':'Ajustar'}</button>
      ${idProduto(l)?`<button class="link" data-corrigir-linha="${j}">Corrigir separação</button>`:''}</td></tr>`).join(''))}
    <p class="nota">Clique na data para abrir a compra. Se uma compra tiver várias linhas do mesmo produto, o preço da compra é ponderado pela quantidade.</p>`;
  if(!modal.open)modal.showModal();
  modal.scrollTop=0;
  desenharPrecos(d.dias,x.media);
  // correção manual da separação: abre o formulário e, depois de salvar, recarrega a lista de preços
  const alvoCorrecao=idProduto(x)||d.linhas.map(idProduto).find(Boolean);
  const botao=$('#pcorrigir');
  if(alvoCorrecao) botao.addEventListener('click',()=>corrigirSeparacao(alvoCorrecao,recarregarPrecos,mostrarHistorico));
  else botao.classList.add('hidden');
  modal.querySelectorAll('[data-corrigir-linha]').forEach(b=>b.addEventListener('click',
    ()=>corrigirSeparacao(idProduto(d.linhas[Number(b.dataset.corrigirLinha)]),recarregarPrecos,mostrarHistorico)));
}
const idProduto=o=>o&&(o.product_id??o.item_id??null);
async function recarregarPrecos(){ await manterRolagem(listaPrecos); }
// Painel com a comparação por marca ou por tipo (somente se o programa devolveu os dados)
function painelPor(titulo,rotulo,lista){
  if(!Array.isArray(lista)||!lista.length) return '';
  return `<h2>${titulo}</h2>`+tabela([rotulo,'#Compras','Última compra','#Média','#Último preço','#Menor valor'],lista.map(m=>`<tr>
    <td>${esc(m.nome||'Sem '+rotulo.toLowerCase())}</td><td class="n">${m.compras??''}</td><td>${m.dia?data(m.dia):'—'}</td>
    <td class="n">${valorPreco(m.media)}</td><td class="n"><b>${valorPreco(m.ultimo)}</b></td><td class="n">${valorPreco(m.menor)}</td></tr>`).join(''));
}
function desenharPrecos(dias,media){
  const alvo=$('#pgrafico'),w=Math.max(270,alvo.clientWidth),h=196;
  const valores=dias.map(d=>d.preco), min=Math.min(...valores), max=Math.max(...valores);
  const margem=Math.max((max-min)*.2,max*.025,.01), inferior=Math.max(0,min-margem), superior=max+margem;
  const esq=Math.min(w*.4,Math.max(74,valorPreco(superior).length*7.6)), dir=w-10;
  const tempos=dias.map(d=>Date.parse(d.dia)), duracao=tempos[tempos.length-1]-tempos[0];
  const x=i=>duracao?esq+(dir-esq)*(tempos[i]-tempos[0])/duracao:(dir+esq)/2;
  const y=v=>12+(superior-v)*150/(superior-inferior);
  const pontos=valores.map((v,i)=>`${x(i)},${y(v)}`).join(' ');
  let linhas='',datas='',ultima=-Infinity;
  for(let i=0;i<=4;i++){
    const n=inferior+(superior-inferior)*i/4;
    linhas+=`<line x1="${esq}" x2="${dir}" y1="${y(n)}" y2="${y(n)}" stroke="#e5eae3"/>
      <text x="${esq-10}" y="${y(n)+4}" text-anchor="end">${valorPreco(n)}</text>`;
  }
  dias.forEach((d,i)=>{
    const px=Math.max(esq,Math.min(dir-33,x(i)));
    if(px-ultima<78||(i!==dias.length-1 && i>0 && dir-33-px<78))return;
    datas+=`<text x="${px}" y="185" text-anchor="middle">${data(d.dia)}</text>`;ultima=px;
  });
  alvo.innerHTML=`<svg width="100%" height="${h}" viewBox="0 0 ${w} ${h}" tabindex="0" role="slider" aria-label="Preço por data. Use as setas para navegar." aria-valuemin="1" aria-valuemax="${dias.length}">
    <defs><linearGradient id="pverde" x2="0" y2="1"><stop stop-color="#357550" stop-opacity=".17"/><stop offset="1" stop-color="#357550" stop-opacity="0"/></linearGradient></defs>
    ${linhas}${datas}
    <polygon points="${x(0)},163 ${pontos} ${x(dias.length-1)},163" fill="url(#pverde)"/>
    ${media==null?'':`<line x1="${esq}" x2="${dir}" y1="${y(media)}" y2="${y(media)}" stroke="#ac7521" stroke-width="1.6" stroke-dasharray="5 4"/>`}
    <polyline points="${pontos}" stroke="#2f6846" stroke-width="2.5" stroke-linejoin="round" fill="none"/>
    ${dias.length>90?'':valores.map((v,i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="3.6" fill="white" stroke="#2f6846" stroke-width="2"/>`).join('')}
    <line id="pguia" y1="8" y2="163" stroke="#52765a" stroke-dasharray="3 4"/><circle id="pmarca" r="5" fill="#285b3c" stroke="white" stroke-width="2"/></svg>`;
  const svg=alvo.querySelector('svg');
  let indice;
  function mostrar(i){
    indice=Math.max(0,Math.min(i,dias.length-1));
    const d=dias[indice],cx=x(indice);
    $('#pguia').setAttribute('x1',cx);$('#pguia').setAttribute('x2',cx);
    $('#pmarca').setAttribute('cx',cx);$('#pmarca').setAttribute('cy',y(d.preco));
    $('#pdia').textContent=`${data(d.dia)}  ·  ${valorPreco(d.preco)}  ·  ${d.compras===1?d.fornecedor:d.compras+' compras'}`;
    svg.setAttribute('aria-valuenow',indice+1);svg.setAttribute('aria-valuetext',$('#pdia').textContent);
  }
  mostrar(dias.length-1);
  svg.onpointermove=svg.onpointerdown=e=>{
    const px=(e.clientX-svg.getBoundingClientRect().left)*w/svg.getBoundingClientRect().width;
    let i=0;
    while(i<dias.length-1&&px>(x(i)+x(i+1))/2)i++;
    mostrar(i);
  };
  svg.onkeydown=e=>{
    if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
      e.preventDefault();mostrar(indice+(e.key==='ArrowRight'?1:-1));
    }
  };
}
function regraPreco(j,revisar){
  const x=(revisar?P.lista:P.det.linhas)[j],salva=x.fonte==='Regra salva';
  modal.innerHTML=`<div class="entre"><h2 class="ptitulo">Conferir produto e embalagem</h2>
    <button onclick="${revisar?'modal.close()':'mostrarHistorico()'}">Voltar</button></div>
    <p><b>${esc(x.descricao)}</b><br>${esc(x.fornecedor)} · ${data(x.dia)} · ${num(x.qtd)} ${esc(x.unidade)} por ${brl(x.total)}
    ${x.codigo?` · cód. ${esc(x.codigo)}`:''}</p>
    ${x.erro?`<div class="alerta">${esc(x.erro)}</div>`:`<p class="nota">${esc(x.fonte)}</p>`}
    ${x.trib?`<p class="nota">Conversão tributável do XML por ${esc(x.unidade)} → ${num(x.ftrib)} ${esc(x.trib)}</p>`:''}
    <form id="pregra">
      <div class="campos"><label class="larga">Nome para comparação, sem marca<input required name="nome" maxlength="120" value="${esc(x.nome)}"></label>
      <label>Comparar em<select name="base"><option value="UN">Unidades</option><option value="KG">Quilos</option></select></label>
      <label><span id="prrot"></span><input required name="fator" inputmode="decimal" value="${x.erro?'':String(x.fator).replace('.',',')}" placeholder="Ex. 12"></label>
      <label id="prtam">Tamanho de cada unidade<input name="tamanho" placeholder="Ex. 1 L ou 500 g" value="${esc(x.tamanho)}"></label></div>
      <div id="prprev" aria-live="polite"></div>
      <p class="nota">Use o mesmo nome e tamanho para juntar marcas. Para 10 caixas com 12 unidades em cada uma, informe 12 por caixa. Se a nota já traz 120 UN, informe 1 por UN.</p>
      <p>Esta regra vale para compras anteriores e futuras deste fornecedor com o mesmo código, descrição e unidade. Só a comparação de preços muda.</p>
      <p id="prerro" class="perigo" role="alert"></p>
      <div class="acoes"><button class="primario">Salvar regra</button>${salva?'<button class="perigo" type="button" id="prremover">Voltar ao automático</button>':''}
      <button type="button" class="link" onclick="abrir(${x.compra})">Ver compra</button></div>
    </form>`;
  if(!modal.open)modal.showModal();
  modal.scrollTop=0;
  const form=$('#pregra'),campos=form.elements;
  campos.base.value=x.base;
  form.oninput=()=>{
    const v=campos.fator.value.trim();
    const base=campos.base.value, n=Number(v.includes(',')?v.replaceAll('.','').replace(',','.'):v)*Number(x.qtd);
    $('#prrot').textContent=`${base} por ${x.unidade} da compra`;
    $('#prtam').classList.toggle('hidden',base!=='UN');
    $('#prprev').textContent=n>0?`${brl(x.total)} ÷ ${num(n)} ${base} = ${valorPreco(x.total/n)} por ${base}`:'Informe a quantidade por embalagem para calcular o preço.';
  };
  form.oninput();
  async function salvarRegra(remover){
    try{
      await api('preco-regra',{...Object.fromEntries(new FormData(form)),id:x.id,remover});
      modal.close();avisar(remover?'Cálculo automático restaurado.':'Regra salva. Preços recalculados.');
      await listaPrecos();
    }catch(e){$('#prerro').textContent=e.message}
  }
  form.onsubmit=e=>{e.preventDefault();salvarRegra(false)};
  if(salva)$('#prremover').onclick=()=>salvarRegra(true);
}

registrar('precos', 'Preços', paginaPrecos, true);
