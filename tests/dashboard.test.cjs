const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');
const code = fs.readFileSync('src/vpn_bot/web/static/app.js', 'utf8');

test('Mini App sends Telegram authorization and keeps orders if settings fail', async () => {
  const calls = [];
  const elements = {};
  function element() {
    return {set textContent(s){this._text=s; this.innerHTML=String(s).replaceAll('<','&lt;')},get textContent(){return this._text},addEventListener(){}, prepend(node){this.notice=node.textContent}};
  }
  const context = {
    AbortController, setTimeout, clearTimeout,
    window: {Telegram: {WebApp: {ready(){}, expand(){}, initData:'fixture'}}},
    document: {
      createElement:element, addEventListener(){},
      querySelector(id){return elements[id] ??= element()}
    },
    async fetch(path, options) {
      calls.push(options.headers.Authorization);
      if (path.split('?')[0].endsWith('payment-methods')) throw new Error('settings unavailable');
      return {ok:true, status:200, json:async()=>path.includes('/orders')?
        {orders:[
          {id:13,payment_method:'Wave <Pay',order_status:'awaiting_payment',payment_status:'pending',actionable:true,plan_label:'Premium',amount_display:'3,000 MMK',status_label:'Awaiting payment'},
          {id:20,order_status:'rejected',payment_status:'pending',actionable:false,plan_label:'Premium',amount_display:'3,000 MMK',status_label:'Rejected'}
        ]}:{pending_payments:1}};
    }
  };
  await vm.runInNewContext(code,context);
  assert.deepEqual(calls,['tma fixture','tma fixture','tma fixture']);
  assert.match(elements['#pending-preview'].innerHTML,/Order #13/);
  assert.match(elements['#pending-preview'].innerHTML,/Wave &lt;Pay/);
  assert.doesNotMatch(elements['#pending-preview'].innerHTML,/Order #20/);
  assert.match(elements['#summary'].notice,/settings unavailable/);
});

test('Keys renders a masked orphan, escapes notes and offers adoption only for orphans', () => {
  const js = fs.readFileSync('src/vpn_bot/web/static/keys.js', 'utf8');
  const context = {
    find: () => ({}),
    html: s => String(s).replaceAll('<', '&lt;').replaceAll('>', '&gt;'),
    localTime: () => 'MMT', nameOf: () => 'Owner'
  };
  vm.runInNewContext(js,context);
  const key = {
    id: 1, masked: ['1234…abcd'], customer: {telegram_user_id: 7}, status: 'active',
    source: 'orphan', note: '<b>test</b>', limit_bytes: 0, used: 0
  };
  const orphan = context.keyCard(key, 0);
  assert.match(orphan,/Adopt orphan/);
  assert.match(orphan,/1234…abcd/);
  assert.match(orphan,/Unlimited/);
  assert.doesNotMatch(orphan,/<b>test/);
  const revoked = context.keyCard({...key, source:'manual', status:'revoked'}, 0);
  assert.doesNotMatch(revoked,/Adopt orphan|Resend/);
  assert.match(revoked,/Renew/);
});

test('shared contact links use validated username then Telegram id fallback', () => {
  const js = fs.readFileSync('src/vpn_bot/web/static/app.js', 'utf8');
  const stub = {addEventListener(){}, classList:{contains(){return false},add(){},remove(){}}, contains(){return false}, set textContent(v){this._text=v}, get textContent(){return this._text}, set innerHTML(v){this._html=v}, get innerHTML(){return this._html}};
  const context = {window:{}, document:{addEventListener(){}, querySelector(){return stub}, querySelectorAll(){return []}}, setTimeout, clearTimeout};
  vm.runInNewContext(js, context);
  assert.equal(context.contactHref({username:'alice_123', telegram_user_id:7}), 'https://t.me/alice_123');
  assert.equal(context.contactHref({username:'bad-name', telegram_user_id:7}), 'tg://user?id=7');
  assert.equal(context.contactHref({username:'bad-name', telegram_user_id:0}), '');
});

test('orders and keys expose bot messaging controls and mobile row regression', () => {
  const app = fs.readFileSync('src/vpn_bot/web/static/app.js', 'utf8');
  const css = fs.readFileSync('src/vpn_bot/web/static/styles.css', 'utf8');
  const stub = {addEventListener(){}, classList:{contains(){return false},add(){},remove(){}}, contains(){return false}, set textContent(v){this._text=v}, get textContent(){return this._text}, set innerHTML(v){this._html=v}, get innerHTML(){return this._html}};
  const context = {window:{}, document:{addEventListener(){}, createElement(){return {textContent:'',innerHTML:''}}, querySelector(){return stub}, querySelectorAll(){return []}}, setTimeout, clearTimeout};
  vm.runInNewContext(app, context);
  const row = context.orderRow({id:2,customer_id:4,customer:{id:4,telegram_user_id:7},plan_label:'Plan',amount_display:'1 MMK',order_status:'pending',status_label:'Pending'});
  assert.match(row, /Message via bot/);
  assert.match(fs.readFileSync('src/vpn_bot/web/static/keys.js', 'utf8'), /Message via bot/);
  assert.match(css, /@media\(max-width:759px\).*\.row\{grid-template-columns:minmax\(0,1fr\)/);
});
