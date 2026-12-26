'use strict';
const el = id => document.getElementById(id);
const labels = {accepted:'Aceptado', waiting:'Sin aprobar', blocked:'Sin permiso', cancelled:'Cancelado', failed:'Fallido'};
const copy = {
  waiting:'Pendiente de aprobación.',
  ready:'Aprobado y en cola.',
  accepted:'Acuse registrado por el receptor local.',
  retry:'Fallo temporal. Se programó un reintento.',
  revoked:'Se retiró el permiso. Orden cancelada.',
  blocked:'El contacto no tenía permiso activo.',
  failed:'El receptor rechazó el aviso.'
};
const advice = {
  accepted:'Conserva el recibo. Si se repite el mismo evento, consulta su historial antes de actuar.',
  waiting:'Revisa la referencia y el propósito. La orden seguirá en espera hasta que se autorice o venza.',
  blocked:'No contactes a la persona. Verifica el registro del permiso por separado.',
  cancelled:'Respeta la baja. Una autorización posterior no reactiva esta orden.',
  failed:'Revisa la causa junto al operador del canal. Un fallo definitivo no activa otro intento.'
};
const summary = RUN.summary;
function node(tag, text) {
  const n=document.createElement(tag);
  n.textContent=text;
  return n;
}
el('orders').textContent=summary.orders;
for(const [label,value] of [
  ['Peticiones', summary.event_posts],['Duplicadas',summary.replays],
  ['Acuses locales', summary.receipts],['Avisos al exterior',summary.external_messages]
]) {
  const n = node('div','');
  n.append(node('b',value),node('small',label));
  el('metrics').append(n);
}
for(const [key,value] of Object.entries(labels)) {
  const n = node('option',value + ' · ' + summary.by_state[key]);
  n.value=key;
  el('group').append(n);
  const span=node('span',''), square=node('i','');
  square.dataset.s=key;
  span.append(square,value+' '+summary.by_state[key]);
  el('legend').append(span);
}

function show(row) {
  el('number').textContent=row.reference;
  if(window.matchMedia('(max-width: 780px)').matches){
    el('grid').setAttribute('aria-label',row.reference+' · '+labels[row.state]+'. Ver historial al final de la lista.');
  }
  el('verdict').textContent=labels[row.state]+' · Intentos '+row.attempts;
  el('verdict').dataset.s=row.state;
  el('events').replaceChildren();
  for (const [time,action] of row.history) {
    const li=node('li','');
    li.append(node('time','+'+time+' s'),node('span',copy[action]||action));
    el('events').append(li);
  }
  el('advice').textContent=advice[row.state];
  for(const b of el('grid').children)b.setAttribute('aria-pressed',String(b.dataset.key===row.id));
}

function render() {
  const group=el('group').value;
  const selected=RUN.rows.filter(row=>group==='all'||group===row.state);
  el('filtered').textContent=selected.length+' de '+RUN.rows.length+' órdenes';
  el('grid').replaceChildren();
  for (const row of selected) {
    const b=node('button',row.reference.slice(2));
    b.dataset.s=row.state;
    b.dataset.key=row.id;
    b.title=row.reference+' · '+labels[row.state];
    b.setAttribute('aria-label',b.title);
    b.addEventListener('click',()=>{
      show(row);
      if(matchMedia('(max-width:780px)').matches){
        back.hidden=false;
        activeKey=row.id;
        el('dt').focus({preventScroll:true});
        el('dt').parentElement.scrollIntoView({block:'start'});
      }
    });
    el('grid').append(b);
  }
  show(selected.find(row=>row.attempts===2)||selected[0]);
}
// El historial sigue a la cuadrícula en pantallas estrechas.
let activeKey='';
const back=node('button','Volver al folio');
back.type='button';
back.className='back';
back.hidden=true;
el('dt').tabIndex=-1;
document.querySelector('.detail').append(back);
back.addEventListener('click',()=>{
  const target=Array.from(el('grid').children).find(b=>b.dataset.key===activeKey);
  if(target){target.focus();target.scrollIntoView({block:'center'});}
});
el('group').addEventListener('change',()=>{back.hidden=true;render();});
render();

// The fan contains the orders with an approved event followed by a withdrawal.
const withdrawn=RUN.rows.filter(r=>r.state==='cancelled' && r.history.some(e=>e[1]==='ready') && r.history.some(e=>e[1]==='revoked'));
const envelopeSpace='http://www.w3.org/2000/svg';
const envelopeNode=(tag,attributes)=>{
 const n=document.createElementNS(envelopeSpace,tag);
 for(const [key,value] of Object.entries(attributes))n.setAttribute(key,value);
 return n;
};
if(withdrawn.length!==10)el('paused').textContent=withdrawn.length;
const panels=withdrawn.map((record,index)=>{
 const page=document.createElement('div');
 page.className='envelope';
 const rank=withdrawn.length-1-index;
 page.style.setProperty('--level',rank);
 const svg=envelopeNode('svg',{viewBox:'0 0 570 372'});
 svg.append(envelopeNode('use',{href:'#paper'}));
 const no=envelopeNode('text',{x:529,y:341,'text-anchor':'end','font-size':25,'font-weight':680,fill:'#132c62'});
 no.textContent=record.reference;
 svg.append(no);
 page.append(svg);el('letters').append(page);
 return page;
});
let which=withdrawn.length-1;
function arrange(group,key){
 const open=group==='cancelled';
 const id=withdrawn.findIndex(item=>item.id===key);
 if(id>=0)which=id;
 el('fan').classList.toggle('held',open);
 el('unseal').setAttribute('aria-pressed',String(open));
 el('unseal').querySelector('span').textContent=open?'Ver todas las órdenes':'Ver las bajas';
 el('stackcount').textContent=open?withdrawn[which].reference+'  ·  '+withdrawn[which].attempts+' intentos':'';
 for(let j=0;j<panels.length;j++){
  let rank=(which-j+panels.length)%panels.length;
  panels[j].style.zIndex=String(panels.length-rank);
  panels[j].style.setProperty('--level',rank);
 }
}
function changeFolder(group){
 el('group').value=group;
 back.hidden=true;
 render();
 const chosen=group==='cancelled'?withdrawn[which]:null;
 if(chosen)show(chosen);
 arrange(group,chosen?.id);
}
el('unseal').onclick=()=>{
 const wasOpen=el('group').value==='cancelled';
 changeFolder(wasOpen?'all':'cancelled');
 el('historial').focus({preventScroll:true});
 const smooth=matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth';
 el('historial').scrollIntoView({behavior:smooth,block:'start'});
};
el('fullBatch').onclick=()=>changeFolder('all');
el('group').addEventListener('change',()=>arrange(el('group').value,el('grid').querySelector('[aria-pressed=true]')?.dataset.key));
el('grid').addEventListener('click',evt=>{
 const id=evt.target.closest('button')?.dataset.key;
 if(id)arrange(el('group').value,id);
});
arrange(el('group').value);
