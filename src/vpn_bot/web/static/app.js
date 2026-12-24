const tg=window.Telegram?.WebApp;tg?.ready();tg?.expand();
const state={summary:null,orders:[],customers:[],clients:[],payments:[],actions:[]};
function contactHref(c){const username=String(c?.username||'').trim().replace(/^@/,'');return /^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(username)?`https://t.me/${username}`:(/^[1-9][0-9]{0,19}$/.test(String(c?.telegram_user_id||''))?`tg://user?id=${String(c.telegram_user_id)}`:'')}
function contactButton(c){const href=contactHref(c);return href?`<a class="action" target="_blank" rel="noopener" href="${href}">Open chat</a>`:''}
function auth(){if(tg?.initData)return `tma ${tg.initData}`;const token=localStorage.getItem('vpnBotAdminToken')||new URLSearchParams(location.search).get('token');return token?`Bearer ${token}`:''}
const pendingOrder=o=>o.actionable===true;
function html(value){
  const node=document.createElement('span');
  node.textContent=value;
  return node.innerHTML;
}
async function api(path,options={}){
  const authorization=auth();
  if(!authorization)throw new Error('Open Admin Dashboard from the Telegram bot.');
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),12000);
  try{
    const separator=path.includes('?')?'&':'?';
    const res=await fetch(`${path}${separator}v=${Date.now()}`,{...options,signal:controller.signal,cache:'no-store',headers:{
      'Content-Type':'application/json','Authorization':authorization,...(options.headers||{})
    }});
    if(res.status===401||res.status===403)throw new Error('Access denied or expired. Reopen from an authorized Telegram account.');
    const body=await res.json().catch(()=>null);
    if(!body)throw new Error('Dashboard API unavailable. Check /admin-api/ routing.');
    if(!res.ok)throw new Error(body.error||('HTTP '+res.status));
    return body;
  }finally{clearTimeout(timer)}
}
async function loadOverview(){
  const [summary,orders,payments]=await Promise.allSettled([
    api('/admin-api/summary'),api('/admin-api/orders'),api('/admin-api/payment-methods')
  ]);
  const failed=[summary,orders,payments].find(r=>r.status==='rejected');
  state.summary=summary.value||{pending_payments:'—',customers:'—',active_clients:'—'};
  state.orders=orders.value?.orders||[];
  state.payments=payments.value?.payment_methods||[];
  renderSummary();
  if(!orders.value)document.querySelector('#pending-preview').textContent='Orders unavailable. Tap ↻ to retry.';
  if(failed){
    const notice=document.createElement('p');
    notice.textContent=failed.reason.message+' Tap ↻ to retry.';
    document.querySelector('#summary').prepend(notice);
  }
}
function toast(text){const el=document.querySelector('#toast');el.textContent=text;el.classList.add('show');setTimeout(()=>el.classList.remove('show'),2200)}
function empty(text){return `<div class="empty">${text}</div>`}
function go(id){document.querySelectorAll('.view').forEach(v=>v.classList.toggle('active',v.id===id));document.querySelectorAll('nav [data-go]').forEach(v=>v.classList.toggle('active',v.dataset.go===id));if(id!=='overview')loadSection(id)}
document.addEventListener('click',e=>{const goButton=e.target.closest('[data-go]');if(goButton)go(goButton.dataset.go);const order=e.target.closest('[data-order-action]');if(order)orderAction(order.dataset.orderAction,order.dataset.id);const message=e.target.closest('[data-message-customer]');if(message){e.preventDefault();compose({customer_id:Number(message.dataset.messageCustomer)},JSON.parse(message.dataset.customer));return}const receipt=e.target.closest('[data-receipt]');if(receipt)openReceipt(receipt.dataset.receipt);const client=e.target.closest('[data-client-action]');if(client)clientAction(client.dataset.clientAction,client.dataset.id);const payment=e.target.closest('[data-payment-toggle]');if(payment)togglePayment(payment.dataset.id,payment.dataset.paymentToggle==='true');const edit=e.target.closest('[data-payment-edit]');if(edit)editPayment(edit.dataset.paymentEdit);const remove=e.target.closest('[data-payment-remove]');if(remove)removePayment(remove.dataset.paymentRemove)});
function orderRow(o){const pending=pendingOrder(o);const retry=o.payment_status==='approved'&&o.provisioning_status==='retrying';const canResend=o.provisioning_status==='provisioned';const customer=JSON.stringify(o.customer||{}).replaceAll('"','&quot;');return `<div class="row"><div class="row-main"><div class="row-title">Order #${o.id} · ${html(o.plan_label||o.plan_code)}</div><div class="meta">Customer ${o.customer_id} · ${html(o.amount_display||'0 MMK')}${o.payment_method?' · '+html(o.payment_method):''} · ${html(o.status_label||o.order_status)}</div></div><div class="actions"><span class="badge ${pending?'warn':'good'}">${html(o.status_label||o.order_status)}</span>${contactButton(o.customer)}${o.customer?`<button class="action" data-message-customer="${o.customer.id}" data-customer="${customer}">Message via bot</button>`:''}${o.has_screenshot?`<button class="action" data-receipt="${o.id}">Receipt</button>`:''}${pending?`<button class="action approve" data-order-action="approve" data-id="${o.id}">Approve</button><button class="action reject" data-order-action="reject" data-id="${o.id}">Reject</button>`:''}${retry?`<button class="action" data-order-action="approve" data-id="${o.id}">Retry</button>`:''}${canResend?`<button class="action" data-order-action="resend" data-id="${o.id}">Resend link</button>`:''}</div></div>`}
function renderSummary(){const s=state.summary;document.querySelector('#summary').innerHTML=[['Pending payments',s.pending_payments,'orders'],['Customers',s.customers,'customers'],['Active clients',s.active_clients,'clients'],['Settings',state.payments.length,'settings']].map(([l,v,g])=>`<button class="card" data-go="${g}"><small>${l}</small><strong>${v}</strong></button>`).join('');const pending=state.orders.filter(pendingOrder).slice(0,5);document.querySelector('#pending-preview').innerHTML=pending.map(orderRow).join('')||empty('Pending payment မရှိပါ။')}
async function loadSection(id){try{
 if(id==='orders'){state.orders=(await api('/admin-api/orders')).orders;document.querySelector('#orders-list').innerHTML=state.orders.filter(o=>pendingOrder(o)).map(orderRow).join('')||empty('Pending order မရှိပါ။')}
 if(id==='customers')await loadCustomers();
 if(id==='keys')await loadKeys();
 if(id==='clients'){state.clients=(await api('/admin-api/clients')).clients;document.querySelector('#clients-list').innerHTML=state.clients.map(c=>`<div class="row"><div><div class="row-title">${html(c.plan_code)}</div><div class="meta">Customer ${c.customer_id} · ${c.used_gb}/${c.quota_gb} GB · ${c.expires_at.slice(0,10)}</div></div><div class="actions"><span class="badge ${c.status==='active'?'good':''}">${c.status}</span><button class="action" data-client-action="${c.status==='active'?'disable':'enable'}" data-id="${c.id}">${c.status==='active'?'Disable':'Enable'}</button></div></div>`).join('')||empty('Client မရှိပါ။')}
 if(id==='settings'){const [p,a]=await Promise.all([api('/admin-api/payment-methods'),api('/admin-api/actions')]);state.payments=p.payment_methods;state.actions=a.actions;document.querySelector('#payment-list').innerHTML=`<button class="action approve" id="add-payment">+ Add payment method</button>`+state.payments.map(m=>`<div class="row"><div><div class="row-title">${html(m.display_name)} ${m.configured?"":"⚠ [admin to set]"}</div><div class="meta">${html(m.account_name)} · ${html(m.account_number)}</div></div><div class="actions"><button class="action" data-payment-edit="${m.id}">Edit</button><button class="action" data-payment-toggle="${!m.enabled}" data-id="${m.id}">${m.enabled?'Disable':'Enable'}</button><button class="action reject" data-payment-remove="${m.id}">Remove</button></div></div>`).join('');document.querySelector('#add-payment').onclick=addPayment;document.querySelector('#actions-list').innerHTML=state.actions.map(a=>`<div class="row"><div><div class="row-title">${a.action} · ${a.target}</div><div class="meta">Admin ${a.admin_id} · ${a.created_at}</div></div></div>`).join('')||empty('Audit log မရှိပါ။')}
 }catch(e){toast(e.message)}}
async function orderAction(action,id){try{const result=await api(`/admin-api/orders/${id}/${action}`,{method:'POST',body:action==='reject'?JSON.stringify({reason:'Rejected from dashboard'}):'{}'});toast(action==='reject'?'Rejected':result.delivered?'Access sent':'Delivery pending');await loadOverview();await loadSection('orders')}catch(e){toast(e.message)}}
async function openReceipt(id){try{const res=await fetch(`/admin-api/orders/${id}/screenshot`,{headers:{Authorization:auth()}});if(!res.ok)throw new Error(`HTTP ${res.status}`);const url=URL.createObjectURL(await res.blob());window.open(url,'_blank')}catch(e){toast(e.message)}}
async function clientAction(action,id){try{await api(`/admin-api/clients/${id}/${action}`,{method:'POST',body:'{}'});toast(`Client ${action}d`);await loadSection('clients');await loadOverview()}catch(e){toast(e.message)}}
async function togglePayment(id,enabled){try{await api(`/admin-api/payment-methods/${id}`,{method:'PATCH',body:JSON.stringify({enabled})});toast('Payment method updated');await loadSection('settings')}catch(e){toast(e.message)}}
async function addPayment(){const display_name=prompt('Payment method name');if(!display_name)return;const account_name=prompt('Account name');const account_number=prompt('Account number');if(!account_name||!account_number||!confirm([display_name,account_name,account_number,'Confirm payment details?'].join('\n')))return;try{await api('/admin-api/payment-methods',{method:'POST',body:JSON.stringify({display_name,account_name,account_number})});toast('Payment method added');await loadSection('settings')}catch(e){toast(e.message)}}
async function editPayment(id){const current=state.payments.find(m=>String(m.id)===String(id));if(!current)return;const display_name=prompt('Payment method name',current.display_name);if(!display_name)return;const account_name=prompt('Account name',current.account_name);const account_number=prompt('Account number',current.account_number);if(!account_name||!account_number||!confirm([display_name,account_name,account_number,'Confirm payment details?'].join('\n')))return;try{await api(`/admin-api/payment-methods/${id}`,{method:'PATCH',body:JSON.stringify({display_name,account_name,account_number})});toast('Payment method updated');await loadSection('settings')}catch(e){toast(e.message)}}
async function removePayment(id){if(!confirm('Remove this payment method?'))return;try{await api(`/admin-api/payment-methods/${id}`,{method:'PATCH',body:JSON.stringify({remove:true})});toast('Payment method removed');await loadSection('settings')}catch(e){toast(e.message)}}
document.querySelector('#refresh').addEventListener('click',()=>{
  if(document.querySelector('#customers').classList.contains('active')) loadCustomers();
  else if(document.querySelector('#keys').classList.contains('active')) loadKeys();
  else loadOverview().catch(e=>toast(e.message));
});loadOverview().catch(e=>{toast(e.message);document.querySelector('#summary').innerHTML=empty('Admin authentication လိုအပ်ပါတယ်။')});
