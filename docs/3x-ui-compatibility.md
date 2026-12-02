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
