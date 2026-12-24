'use strict';
const el = id => document.getElementById(id);
const labels = {accepted:'Aceptado', waiting:'Sin aprobar', blocked:'Sin permiso', cancelled:'Cancelado', failed:'Fallido'};
const copy = {
  waiting:'Se requiere revisión humana.',
  ready:'Revisión aprobada. En cola.',
  accepted:'El destino de prueba devolvió un recibo.',
  retry:'Fallo temporal. Se programó un reintento.',
  revoked:'Se retiró el permiso. Orden cancelada.',
  blocked:'El contacto no tenía permiso activo.',
  failed:'Fallo definitivo del destino de prueba.'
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
  ['Peticiones de eventos', summary.event_posts],['Repeticiones reconocidas',summary.replays],
  ['Recibos del simulador', summary.receipts],['Envíos externos',summary.external_messages]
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
  el('filtered').textContent=selected.length+' de '+RUN.rows.length+' órdenes. Elige un folio para consultar su historial.';
  el('grid').replaceChildren();
  for (const row of selected) {
    const b=node('button',row.reference.slice(2));
    b.dataset.s=row.state;
    b.dataset.key=row.id;
    b.title=row.reference+' · '+labels[row.state];
    b.setAttribute('aria-label',b.title);
    b.addEventListener('click',()=>show(row));
    el('grid').append(b);
  }
  show(selected.find(row=>row.attempts===2)||selected[0]);
}
el('group').addEventListener('change',render);
render();
