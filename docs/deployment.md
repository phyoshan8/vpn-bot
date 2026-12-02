# Deployment

ဒီ guide က generic deployment အတွက်ဖြစ်ပြီး live hostnames၊ tokens၊ customer data မပါပါ။

## 1. Prepare

    python3 -m venv .venv
    . .venv/bin/activate
    pip install -e .
    cp .env.example .env
    vpn-bot db upgrade

.env ထဲတွင် Telegram token, admin IDs, HTTPS public base URL နဲ့ random webhook secret ထည့်ပါ။ Production မှာ file အစား systemd credentials သို့မဟုတ် secret manager သုံးရန်အကြံပြုပါတယ်။

## 2. Verify safely

    VPN_BOT_PROVISIONER=mock vpn-bot healthcheck
    VPN_BOT_PROVISIONER=mock vpn-bot run --mode polling

Customer flow, approval, subscription delivery နဲ့ admin dashboard ကို mock mode ဖြင့်အရင်စမ်းပါ။

## 3. Webhook mode

Public HTTPS proxy သည် configured listen port ကို forward လုပ်ရပါမယ်။ ပြီးလျှင်:

    vpn-bot run --mode webhook

Telegram webhook URL သည် VPN_BOT_PUBLIC_BASE_URL/telegram/webhook ဖြစ်ပြီး secret-token header ကို server က စစ်ဆေးပါတယ်။ /admin ကို Telegram Mini App အဖြစ်ဖွင့်လျှင် signed initData ဖြင့် admin authentication လုပ်ပါတယ်။

## 4. Service

deployments/vpn-bot.service.example ကို copy ပြီး path/user ပြင်ပါ။ Application ကိုသီးခြား Unix user ဖြင့် run ပါ။ x-ui service ကို bot service ရဲ့ ExecStartPre, ExecStop သို့မဟုတ် restart hook ထဲ မထည့်ပါနှင့်။

## 5. Real 3x-ui

Disposable 3x-ui instance ပေါ်မှာ login, inbound lookup, client creation နဲ့ generated VLESS URI ကို supported client app ဖြင့်အရင် verify လုပ်ပါ။ Adapter compatibility confirm မဖြစ်မချင်း production .env မှာ VPN_BOT_PROVISIONER=mock ထားပါ။
