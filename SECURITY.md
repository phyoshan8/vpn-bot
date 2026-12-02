# Security policy

## Reporting

Security issue တွေကို public issue ထဲတွင် token, credential, VLESS link သို့မဟုတ် customer data မထည့်ပါနှင့်။ Repository owner ကို private channel ဖြင့် ဆက်သွယ်ပါ။

## Operational rules

- .env, database files, Telegram tokens, panel credentials and real payment accounts must never be committed.
- Rotate a Telegram token immediately if it appears in chat, logs or git history.
- Use HTTPS and a random Telegram webhook secret in production.
- Admin web access trusts only verified Telegram Mini App initData; bearer access is development-only.
- Subscription URLs are bearer secrets. Do not publish or log them.
- Do not read or write the live 3x-ui database directly.
- Test provisioning changes against a disposable panel before production.
