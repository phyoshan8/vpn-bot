const keyDialog = find('#key-dialog');
const keyContent = find('#key-content');
const keyNames = {
  create:'Create manual key', link:'Adopt orphan', import:'Import client', retry:'Retry creation',
  edit:'Edit', renew:'Renew', revoke:'Revoke', usage:'Refresh usage', resend:'Resend'
};
const keySources = {order:'Order', trial:'Trial', orphan:'Orphan', manual:'Manual'};
const keyState = {page:1, version:0, timer:null, owner:null};
const keyContact = typeof contactButton === 'function' ? contactButton : c => {
  const username = String(c?.username || '').trim().replace(/^@/, '');
  const href = /^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(username) ? `https://t.me/${username}` :
    (/^[1-9][0-9]{0,19}$/.test(String(c?.telegram_user_id || '')) ? `tg://user?id=${c.telegram_user_id}` : '');
  return href ? `<a class="action" target="_blank" rel="noopener" href="${href}">Open chat</a>` : '';
};
const keyPost = (path, body) => api('/admin-api/keys/' + path, {method:'POST',body:JSON.stringify(body)});
const gbText = bytes => bytes == null ? 'Unknown' : Number((bytes / 1024**3).toFixed(3)) + ' GB';
const limitText = bytes => bytes === 0 ? 'Unlimited' : gbText(bytes);
const ownerName = c => c ? nameOf(c) + ' · Telegram ' + c.telegram_user_id : 'Unlinked';
const displayPlan = k => html(k.plan_name || k.plan_code || 'Plan unset');
const keyButton = (action, index) =>
  `<button class="action ${action==='revoke'?'reject':''}" data-key="${index}" data-task="${action}">${keyNames[action]}</button>`;

function keyCard(k, i) {
  const disabled = !k.customer || k.sync?.startsWith('pending:');
  const actions = k.status === 'failed' ? (k.sync === 'failed:import' ? [] : ['retry']) : [
    ...(k.source === 'orphan' ? ['link'] : []), 'renew', 'edit',
    ...(k.status === 'active' && !k.sync ? ['resend'] : []), 'usage',
    ...(k.status !== 'revoked' ? ['revoke'] : [])
  ];
  return `<article class="key-card">
    <div class="key-heading"><strong>#${k.id} · ${displayPlan(k)}</strong>
      <span class="badge">${keySources[k.source]}</span>
      <span class="badge ${k.status === 'active' ? 'good':'warn'}">${html(k.status)}</span></div>
    <div class="meta">${ownerName(k.customer)} ${keyContact(k.customer)}</div>
    <div class="meta">Expiry · ${localTime(k.expires_at)} · ${html(k.masked.join(', ') || 'Key hidden')}</div>
    <p>${gbText(k.used)} used / ${limitText(k.limit_bytes)}</p>
    <div class="meta">↑ ${gbText(k.upload)} · ↓ ${gbText(k.download)} · Remaining ${k.limit_bytes===0?'Unlimited':gbText(k.remaining)}</div>
    <div class="meta">Last online · ${localTime(k.last_online)}<br>Usage checked · ${localTime(k.refreshed)}</div>
    ${k.note ? '<p class="key-note">' + html(k.note) + '</p>' : ''}
    ${k.sync ? '<p class="key-warning">' + html(k.sync) + ' · Check audit and panel before retrying.</p>' : ''}
    <div class="key-actions">${k.customer ? `<button class="action" data-message-customer="${k.customer.id}" data-customer='${JSON.stringify(k.customer)}'>Message via bot</button>` : ''}${disabled ? '' : actions.map(a=>keyButton(a,i)).join('')}</div>
  </article>`;
}

function renderKeys(el, data, reload, customer) {
  el.innerHTML = (customer ? `<div class="key-actions"><button class="action approve" id="manual-key">Manual Key</button>
    <button class="action" id="discover">Find panel orphans</button></div>` : '') +
    `<p class="meta">${data.total} keys · ${customer ? 'This customer' : 'All matching subscriptions'}</p>` +
    (data.keys.map(keyCard).join('') || empty('No keys found.')) +
    (data.pages>1 || data.page>1 ? `<div class="directory-tools">
      <button class="action" data-turn="-1" ${data.page===1?'disabled':''}>Previous</button>
      ${data.page} / ${data.pages}
      <button class="action" data-turn="1" ${data.page>=data.pages?'disabled':''}>Next</button></div>` : '');
  el.onclick = event => {
    const b = event.target.closest('button');
    if (!b) return;
    if (b.dataset.turn) return reload(data.page + Number(b.dataset.turn));
    if (b.id==='manual-key') return keyForm('create',customer,null,data.plans);
    if (b.id==='discover') return discoverKeys(customer);
    const k = data.keys[b.dataset.key];
    if (k) keyForm(b.dataset.task,k.customer,k,data.plans);
  };
}

async function loadKeys(page=keyState.page) {
  keyState.page=page;
  const version=++keyState.version;
  const el=find('#key-results');
  el.textContent='Loading keys…';
  try {
    const data=await keyPost('list',{page,source:find('#key-source').value,status:find('#key-status').value,
      sort:find('#key-sort').value,q:find('#key-search').value.trim()});
    if (version===keyState.version) renderKeys(el,data,loadKeys);
  } catch(e) { if (version===keyState.version) el.textContent=e.message+' Tap ↻ to retry.'; }
}
for (const id of ['source','status','sort']) find('#key-'+id).onchange=()=>loadKeys(1);
find('#key-search').oninput=()=>{
  clearTimeout(keyState.timer);
  keyState.timer=setTimeout(()=>loadKeys(1),250);
};
async function loadOwnerKeys(customer,page=1) {
  const el=find('#owner-keys');
  keyState.owner=customer;
  el.textContent='Loading keys…';
  try {
    const data=await keyPost('list',{customer_id:customer.id,page});
    if (el.isConnected) renderKeys(el,data,p=>loadOwnerKeys(customer,p),customer);
  } catch(e) { el.textContent=e.message; }
}

function keyStep(title,markup) {
  find('#key-title').textContent=title;
  find('#key-error').textContent='';
  keyContent.innerHTML=markup;
  if (!keyDialog.open) keyDialog.showModal();
  keyDialog.scrollTop=0;
}
find('#key-close').onclick=()=>keyDialog.close();
keyDialog.onclose=()=>keyContent.replaceChildren();

async function discoverKeys(c) {
  keyStep('Unlinked panel clients','<p>Checking matching Telegram ownership…</p>');
  const marker=keyContent.firstChild;
  try {
    const data=await keyPost('discover',{customer_id:c.id});
    if (!marker.isConnected) return;
    keyContent.innerHTML=`<p>${ownerName(c)}</p><p class="meta">Only clients with this Telegram ID, one inbound and no stored key are eligible.</p>`+
      (data.clients.map((k,i)=>`<p>${html(k.masked)} · ${localTime(k.expires_at)} · ${limitText(k.limit_bytes)}
        <button class="action" data-import="${i}">Import</button></p>`).join('') || empty('No eligible clients.'));
    keyContent.querySelectorAll('[data-import]').forEach(b=>b.onclick=()=>
      keyForm('import',c,null,[],data.clients[b.dataset.import]));
  } catch(e) { if (marker.isConnected) keyContent.textContent='Panel discovery unavailable. Stored keys are still accessible.'; }
}

function keyForm(action,c,k,plans,remote) {
  const body={action,customer_id:c.id};
  if (k) body.id=k.id;
  if (remote) body.ref=remote.ref;
  const dates=['create','renew'].includes(action);
  const metadata=['create','link'].includes(action) || (action==='edit' && k.source==='manual');
  const notes=['create','link','import','edit'].includes(action);
  if (!dates && !notes) return previewKey(body);
  keyStep(keyNames[action],`<p>${ownerName(c)}</p>
    ${k?`<p>Key #${k.id} · ${displayPlan(k)} · ${localTime(k.expires_at)}</p>`:''}
    ${remote?`<p>${html(remote.masked)} · ${limitText(remote.limit_bytes)} · ${localTime(remote.expires_at)}</p>`:''}
    ${action==='link'?'<p>Keep the owner, key and stored expiry. Leave optional fields blank to preserve existing limits.</p>':''}
    <form id="key-form">
    ${metadata?`<label>Plan<select name="plan" ${action==='create'?'required':''}>
      <option value="">${action==='create'?'Select a plan':'Keep current plan'}</option>
      ${plans.map((p,i)=>`<option value="${i}">${html(p.name)}${p.trial?' · Trial':''}</option>`).join('')}
      <option value="custom">Custom</option></select></label>
      <input name="custom" maxlength="120" placeholder="Custom plan name" aria-label="Custom plan name" hidden>`:''}
    ${dates?`<label>Expiry<select name="mode"><option value="days">Extend by days</option>
      <option value="expiry">Set UTC date and time</option></select></label>
      <input name="days" type="number" min="1" max="3650" placeholder="Days" aria-label="Days" required>
      <input name="expiry" type="datetime-local" aria-label="UTC expiry" hidden>`:''}
    ${metadata||action==='renew'?`
      ${action==='renew'?'<label>Traffic change<select name="traffic"><option value="gb">Set total limit</option><option value="add_gb">Add to current limit</option></select></label>':''}
      <label>Traffic (GB)<input name="gb" type="number" min="0" max="1000000"
        placeholder="${action==='create'?'0 for unlimited':'Blank keeps current limit'}" ${action==='create'?'required':''}></label>
      <p class="meta">0 sets an unlimited total. Changing the limit syncs to the panel and keeps used traffic.</p>`:''}
    ${notes?'<label>Note<textarea name="note" rows="3" maxlength="500" placeholder="No links or secrets"></textarea></label>':''}
    <button class="action approve">Review changes</button></form>`);
  const form=find('#key-form'), f=form.elements;
  if (notes) f.note.value=k?.note||'';
  if (dates) f.mode.onchange=()=>{
    for (const field of [f.days,f.expiry]) {
      field.hidden=f.mode.value!==field.name;
      field.required=!field.hidden;
    }
  };
  if (metadata) f.plan.onchange=()=>{
    f.custom.hidden=f.plan.value!=='custom';
    f.custom.required=!f.custom.hidden;
    const p=plans[f.plan.value];
    if (p && action==='create') { f.days.value=p.days; f.gb.value=p.gb; }
  };
  form.onsubmit=event=>{
    event.preventDefault();
    const draft={...body};
    if (notes) draft.note=f.note.value;
    if (metadata && f.plan.value) {
      if (f.plan.value==='custom') {draft.plan='custom';draft.custom=f.custom.value;}
      else draft.plan=plans[f.plan.value].code;
    }
    if (dates) {
      if (f.mode.value==='days') draft.days=Number(f.days.value);
      else draft.expiry=f.expiry.value+'Z';
    }
    if (f.gb && f.gb.value!=='') draft[f.traffic?.value||'gb']=Number(f.gb.value);
    previewKey(draft,form);
  };
}

async function previewKey(body,form) {
  if (!form) keyStep(keyNames[body.action],'<p>Preparing preview…</p>');
  const marker=keyContent.firstChild;
  if (form) form.querySelector('button').disabled=true;
  try {
    const d=await keyPost('preview',body);
    if (!marker.isConnected) return;
    const k=d.current||{}, change=d.changes;
    const warnings={
      create:'Create a new client. No order or Telegram message will be sent.',
      retry:'Reconcile the original provisioning request using the same identity.',
      renew:'Reactivates this key, including expired or revoked access. Traffic counters are preserved.',
      revoke:'Disable this client on the panel. Its history and identity will be retained.',
      resend:'Send the stored access link privately to this owner only. The key stays hidden here.',
      link:'Adopt as Manual. Keep the same key, customer and expiry.',
      import:'Attach the existing client to this customer without changing it on the panel.',
      usage:'Read current usage and limits from the panel. Cached values remain if unavailable.'
    };
    const expiry=change.expires_at||k.expires_at;
    keyStep('Confirm · '+keyNames[d.action],`
      <p>${ownerName(d.customer)}</p><strong>${k.id?'Key #'+k.id:'Manual key'} · ${displayPlan({...k,...change})}</strong>
      <p>${html(d.masked||k.masked?.join(', ')||'Key hidden')} · ${html(k.status||change.status||'New')}</p>
      <p>Expiry · ${localTime(expiry)}<br>Limit · ${limitText(change.traffic_limit_bytes??k.limit_bytes)}</p>
      ${d.action==='link'?'<p>Stored expiry · '+html(k.stored_expiry||'Unknown')+'</p>':''}
      ${d.mock && ['create','renew','revoke','retry'].includes(d.action)?'<p class="key-warning">Mock provider. No live panel changes.</p>':''}
      ${change.note!=null?'<p class="key-note">Note · '+html(change.note||'None')+'</p>':''}
      ${d.action==='import' && change.already_expired?'<p class="key-warning">Already expired. Import does not renew.</p>':''}
      <p class="key-warning">${warnings[d.action]||'Save these changes?'}</p>
      ${change.traffic_limit_bytes!=null && ['edit','link'].includes(d.action)?'<p>Update the panel traffic limit. Preserve usage.</p>':''}
      <button class="action ${d.action==='revoke'?'reject':'approve'}" id="key-confirm">${keyNames[d.action]}</button>`);
    find('#key-confirm').onclick=event=>commitKey(event.currentTarget,d.confirmation);
  } catch(e) {
    if (marker.isConnected) {
      if (form) form.querySelector('button').disabled=false;
      else keyContent.replaceChildren();
      find('#key-error').textContent=e.message;
    }
  }
}
async function commitKey(button,confirmation) {
  button.disabled=true;
  button.textContent='Working…';
  try {
    const result=await keyPost('confirm',{confirmed:true,confirmation});
    if (button.isConnected) {
      keyStep('Key #'+result.id,`<p>Audit #${result.audit_id} · ${html(result.outcome)}</p>
        ${result.outcome==='unavailable'?'<p>Usage unavailable. Showing last known values.</p>':
          result.outcome!=='complete'?'<p>Check key audit before retrying.</p>':''}`);
    }
    if (find('#keys').classList.contains('active')) loadKeys();
    if (find('#owner-keys')) loadOwnerKeys(keyState.owner);
    if (find('#customers').classList.contains('active')) loadDirectory();
  } catch(e) {
    if (!button.isConnected) return;
    find('#key-error').textContent=e.message+' Check audit before starting a new request.';
    button.textContent='Check same request';
    button.disabled=false;
  }
}
find('#key-history').onclick=async()=>{
  keyStep('Key audit','<p>Loading history…</p>');
  const marker=keyContent.firstChild;
  try {
    const data=await api('/admin-api/keys/audit');
    if (!marker.isConnected) return;
    keyContent.innerHTML=data.audit.map(a=>`<details class="key-card"><summary>#${a.id} · ${html(a.action)} · Key #${a.subscription_id}
      <span class="badge">${html(a.outcome)}</span><div class="meta">Admin ${a.admin} · ${localTime(a.at)}</div></summary>
      ${['before','after'].map(field=>`<p>${field} · ${html(JSON.stringify(a[field],null,2))}</p>`).join('')}</details>`).join('') || empty('No key actions yet.');
  } catch(e) { if (marker.isConnected) keyContent.textContent=e.message; }
};
