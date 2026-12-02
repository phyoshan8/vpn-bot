# Feature status

ဒီစာမျက်နှာက repository ကို AI agent သို့မဟုတ် developer အသစ်တစ်ယောက် ဆက်လုပ်ရာမှာ production-ready ဖြစ်ပြီးသားအပိုင်းနဲ့ environment-specific အပိုင်းကို မရောစေရန် ခွဲပြထားပါတယ်။

## Implemented

- Myanmar default customer menu and English language switch
- Button-based packages, account, usage, resend, renewal, setup and support flows
- One trial per Telegram account
- Manual payment screenshot submission and admin approve/reject
- Idempotent order approval and delivery retry/resend state
- Plans and payment methods stored in the application database
- Opaque subscription feed URL; raw VLESS configs stay behind the feed
- Admin Mini App authentication through Telegram initData
- Development-only bearer token for local dashboard testing
- Customers, orders, clients, payment settings and audit views
- Mock provisioner, lifecycle warnings, expiry/quota suspension and notification deduplication
- Alembic migration, CLI, tests, lint and CI

## Integration-gated

- Real 3x-ui provisioning requires a compatible panel API, credentials and disposable-server testing.
- Enable, disable and renewal operations are deliberately not guessed for unknown 3x-ui versions.
- Automatic payment verification is not implemented; payment review is manual.
- Multi-country service requires a real VPN node in each advertised country. Cloudflare does not turn one origin server into VPN exits in other countries.
- Usage synchronization requires a verified panel statistics endpoint.

Never point an untested adapter at a live panel. Start with VPN_BOT_PROVISIONER=mock.
