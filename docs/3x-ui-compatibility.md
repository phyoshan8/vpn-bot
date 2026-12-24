# 3x-ui compatibility boundary

3x-ui releases များအကြား API paths, authentication cookies နှင့် client payload fields ပြောင်းနိုင်ပါတယ်။ ဒီ repository သည် client creation adapter ကို သီးခြားထားပေမယ့် live panel compatibility ကို အလိုအလျောက် မယူဆပါ။

Checklist:

1. Disposable panel တစ်ခုတွင် test inbound တည်ဆောက်ပါ။
2. VPN_BOT_PUBLIC_HOST ကို VPN origin host/IP သို့ထားပါ။
3. Adapter login response နှင့် inbound lookup ကို verify ပါ။
4. Generated URI တွင် vless://uuid@host:port/?, type, encryption=none, security=reality, sni, fp, pbk, sid ပါကြောင်းစစ်ပါ။
5. Real client app နှစ်မျိုးအနည်းဆုံးဖြင့် connect/traffic စမ်းပါ။
6. Cleanup ကို panel မှ manually verify ပြီးမှ automated delete/disable/renew adapter ရေးပါ။

Application database သည် business source of truth ဖြစ်ပြီး live 3x-ui SQLite database ကို တိုက်ရိုက်ဖတ်/ရေးမလုပ်ရပါ။

## Manual key adapter

The manual-key path uses the existing panel session, CSRF flow and deterministic VLESS creator.
The v3 clients API contract was checked against upstream MHSanaei/3x-ui at eda491a,
including internal/web/controller/client.go and internal/web/service/client_partial_update.go.
It is tested with fakes. Verify compatibility with a disposable instance matching the deployed version
before using remote writes. No panel database access or panel restart is involved.

- Read clients/list and require unique identity, email and a single inbound. Check clients/get
  against the stored identity and current limits before clients/update. Patch only expiryTime
  (UTC milliseconds), totalGB (bytes) or enable. Verify the result by reading back the same client.
  Revocation disables access and never deletes it. This needs the partial-update API with the
  email query parameter. Mismatched identities and unsupported shapes fail closed.
- Usage uses the traffic object on clients/list. Panel-only import uses clients/links and requires
  the selected customer's Telegram ID to match. Identifiers and links stay server-side.
- Other legacy provisioner methods for ordinary order renewal and client toggles remain gated.
  The Keys controls use the verified client path. This release does not add continuous panel
  polling or automatic multi-inbound quota reconciliation.
