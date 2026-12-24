const customerUI = {
  page: 1, segment: '', version: 0, historyVersion: 0, timer: null, poll: null
};
const find = selector => document.querySelector(selector);
const dialog = find('#composer');
const labels = {
  all: 'All', paid_active: 'Paid active', trial_active: 'Trial active',
  paid_expired: 'Paid expired', trial_expired: 'Trial expired', never_started: 'Never started'
};
const localTime = iso => iso ? iso.slice(0,16).replace('T',' ') + ' MMT' : 'Unknown';
const nameOf = c => html(c.display_name || c.username || 'Customer') + ' · #' + c.id;
const filters = () => ({
  q: find('#customer-search').value.trim(),
  soon: find('#soon').checked ? '1' : '0',
  segment: customerUI.segment, page: customerUI.page
});

function customerInfo(c) {
  const username = c.username ? '@' + html(c.username) + ' · ' : '';
  const excluded = c.excluded ? '<span class="badge warn">' + html(c.excluded.replaceAll('_',' ')) + '</span>' : '';
  const expiry = c.segment === 'never_started' ? '' : 'Expiry · ' + localTime(c.expires_at);
  return `<span class="row-title">${nameOf(c)}</span>
    <span class="meta">${username}Telegram ${c.telegram_user_id}</span>
    <span class="customer-badges">
      <span class="badge ${c.segment.endsWith('_active') ? 'good' : ''}">${labels[c.segment]}</span>
      ${c.has_manual ? '<span class="badge">Manual key</span>' : ''}
      ${c.expiring_soon ? '<span class="badge warn">Expires soon</span>' : ''} ${excluded}
    </span>
    <span class="meta">${expiry}</span>`;
}

function loadCustomers() {
  loadDirectory();
  loadHistory();
}
async function loadDirectory() {
  const version = ++customerUI.version;
  const list = find('#customers-list');
  const bulk = find('#bulk');
  const query = filters();
  list.textContent = 'Loading customers…';
  bulk.hidden = true;
  find('#pager').replaceChildren();
  try {
    const data = await api('/admin-api/customers?' + new URLSearchParams(query));
    if (version !== customerUI.version) return;
    state.customers = data.customers;
    find('#segments').innerHTML = Object.entries(labels).map(([id, label]) =>
      `<button data-segment="${id}" aria-pressed="${id === (query.segment || 'all')}">
        ${label} <strong>${data.counts[id]}</strong></button>`).join('');
    list.innerHTML = data.customers.map((c, i) =>
      `<button class="customer-info" data-customer="${i}">${customerInfo(c)}</button>`
    ).join('') || empty('No matching customers.');
    if (query.segment && !query.q && query.soon === '0' && data.total) {
      bulk.hidden = false;
      bulk.textContent = 'Message segment · ' + labels[query.segment];
      bulk.onclick = () => compose({segment: query.segment});
    }
    if (data.pages > 1 || data.page > 1) {
      find('#pager').innerHTML = `<button data-page="-1" ${data.page <= 1 ? 'disabled' : ''}>Previous</button>
        <span>${data.page} / ${data.pages}</span>
        <button data-page="1" ${data.page >= data.pages ? 'disabled' : ''}>Next</button>`;
    }
  } catch (error) {
    if (version !== customerUI.version) return;
    find('#segments').replaceChildren();
    list.textContent = error.message + ' Tap ↻ to retry.';
  }
}

function resetDirectory() {
  customerUI.page = 1;
  clearTimeout(customerUI.timer);
  loadDirectory();
}
find('#customer-search').oninput = () => {
  find('#bulk').hidden = true;
  customerUI.version++;
  clearTimeout(customerUI.timer);
  customerUI.timer = setTimeout(resetDirectory, 250);
};
find('#soon').onchange = resetDirectory;
find('#segments').onclick = event => {
  const id = event.target.closest('[data-segment]')?.dataset.segment;
  if (!id) return;
  customerUI.segment = id === 'all' ? '' : id;
  resetDirectory();
};
find('#pager').onclick = event => {
  const step = Number(event.target.dataset.page);
  if (!step) return;
  customerUI.page += step;
  loadDirectory();
  find('#customer-search').scrollIntoView({block: 'center'});
};
find('#customers-list').onclick = event => {
  const customer = state.customers[event.target.closest('[data-customer]')?.dataset.customer];
  if (!customer) return;
  showStep('Customer details', `<div class="customer-info">${customerInfo(customer)}</div>
    ${contactButton(customer)} <button class="action approve" id="individual" ${customer.excluded ? 'disabled' : ''}>Send message</button>
    <div id="owner-keys"></div>`);
  loadOwnerKeys(customer);
  find('#individual').onclick = () => compose({customer_id: customer.id}, customer);
};

function showStep(title, markup) {
  find('#composer-title').textContent = title;
  find('#composer-content').innerHTML = markup;
  find('#message-error').textContent = '';
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
find('#close-dialog').onclick = () => dialog.close();
dialog.onclose = () => {
  clearTimeout(customerUI.poll);
  find('#composer-content').replaceChildren();
};
async function postMessageAction(button, action, payload, done) {
  button.disabled = true;
  find('#message-error').textContent = '';
  try {
    const response = await api('/admin-api/messages/' + action, {method:'POST', body: JSON.stringify(payload)});
    if (dialog.open && button.isConnected) done(response);
    if (action === 'send') loadHistory();
  } catch (error) {
    if (!dialog.open || !button.isConnected) return;
    find('#message-error').textContent = error.message + (action === 'send' ?
      ' Check message history before starting a new send.' : '');
    button.disabled = false;
  }
}

function compose(target, customer, draft = '') {
  const title = customer ? nameOf(customer) : 'Entire segment · ' + labels[target.segment];
  showStep('Send message', `<p>${title}</p>
    <label>Telegram message<textarea id="draft" rows="6" placeholder="Write a plain text message"></textarea></label>
    <div class="directory-tools"><span id="length"></span><button class="action approve" id="preview">Preview</button></div>`);
  const input = find('#draft');
  const button = find('#preview');
  input.value = draft;
  input.oninput = () => {
    const size = Array.from(input.value).length;
    find('#length').textContent = size + ' / 4096';
    button.disabled = !input.value.trim() || size > 4096;
  };
  input.oninput();
  button.onclick = async () => {
    input.disabled = true;
    await postMessageAction(button, 'preview', {...target, body: input.value}, data => review(data, false));
    input.disabled = false;
  };
  function review(data, confirm) {
    const sample = data.segment && data.sample.length ?
      '<p class="meta">Sample · ' + data.sample.map(nameOf).join(', ') + '</p>' : '';
    const count = data.count + (data.count === 1 ? ' customer' : ' customers');
    const check = confirm && data.segment;
    showStep(confirm ? 'Confirm send' : 'Preview', `<p>${title}</p>
      <strong>${count}</strong> · ${data.excluded} excluded (blocked, opted out or unreachable)
      ${sample}<div class="message-text">${html(data.body)}</div>
      ${check ? '<label><input type="checkbox" id="verify"> I confirm this segment and count</label>' : ''}
      <div class="directory-tools"><button class="action" id="edit">Edit</button>
        <button class="action approve" id="advance" ${!data.count || check ? 'disabled' : ''}>
        ${confirm ? 'Send to ' + count : 'Review & confirm'}</button></div>`);
    find('#edit').onclick = () => compose(target, customer, data.body);
    const next = find('#advance');
    if (check) find('#verify').onchange = event => { next.disabled = !event.target.checked; };
    next.onclick = () => {
      if (!confirm) return review(data, true);
      find('#edit').disabled = true;
      if (check) find('#verify').disabled = true;
      postMessageAction(next, 'send', {confirmed:true, idempotency_key:data.idempotency_key}, result => {
        showStep('Message audit #' + result.id, 'Loading results…');
        showResult(result.id);
      });
    };
  }
}

function auditSummary(m) {
  const target = m.target_type === 'segment' ? labels[m.target] : 'Customer #' + html(m.target);
  const errors = Object.entries(m.errors).map(([code, n]) => html(code.replaceAll('_',' ')) + ' × ' + n);
  if (m.uncertain) errors.push(m.uncertain + ' uncertain. Check before resending.');
  return `<strong>#${m.id} · ${target}</strong> <span class="badge">${html(m.status)}</span>
    <div class="meta">${localTime(m.created_at)} · Admin ${m.admin_id}</div>
    <div class="meta">Previewed ${m.previewed} · Resolved ${m.resolved} · Excluded ${m.excluded} · Skipped ${m.skipped}</div>
    <p>Attempted ${m.attempted} · Delivered ${m.delivered} · Blocked ${m.blocked} · Failed ${m.failed}</p>
    <div class="meta">${errors.join(' · ')}</div>`;
}
async function showResult(id, marker = document.createElement('div')) {
  if (!marker.isConnected) find('#composer-content').replaceChildren(marker);
  try {
    const data = await api('/admin-api/messages/' + id);
    if (!dialog.open || !marker.isConnected) return;
    const m = data.messages[0];
    marker.innerHTML = auditSummary(m) + '<div class="message-text">' + html(m.body) + '</div>';
    if (m.status === 'sending') customerUI.poll = setTimeout(() => showResult(id, marker), 1500);
    else loadCustomers();
  } catch(error) {
    if (marker.isConnected) marker.textContent = error.message + ' Check message history.';
  }
}
find('#history-link').onclick = () => {
  loadHistory();
  find('#message-history').scrollIntoView();
};
async function loadHistory() {
  const version = ++customerUI.historyVersion;
  const list = find('#history-list');
  list.textContent = 'Loading history…';
  try {
    const data = await api('/admin-api/messages');
    if (version !== customerUI.historyVersion) return;
    list.innerHTML = data.messages.map(m =>
      `<details><summary>${auditSummary(m)}</summary><div class="message-text">${html(m.body)}</div></details>`
    ).join('') || empty('No messages sent.');
  } catch(error) {
    if (version === customerUI.historyVersion) list.textContent = error.message + ' Tap ↻ to retry.';
  }
}
