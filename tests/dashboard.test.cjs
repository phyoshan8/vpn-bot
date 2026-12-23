const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');
const code = fs.readFileSync('src/vpn_bot/web/static/app.js', 'utf8');

test('Mini App sends Telegram authorization and keeps orders if settings fail', async () => {
  const calls = [];
  const elements = {};
  function element() {
    return {addEventListener(){}, prepend(node){this.notice=node.textContent}};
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
      if (path.endsWith('payment-methods')) throw new Error('settings unavailable');
      return {ok:true, status:200, json:async()=>path.endsWith('orders')?
        {orders:[{id:13,order_status:'awaiting_payment'}]}:{pending_payments:1}};
    }
  };
  await vm.runInNewContext(code,context);
  assert.deepEqual(calls,['tma fixture','tma fixture','tma fixture']);
  assert.match(elements['#pending-preview'].innerHTML,/Order #13/);
  assert.match(elements['#summary'].notice,/settings unavailable/);
});
