# VPN Bot

Myanmar-first Telegram VPN sales and subscription-management bot with a modular provisioning boundary, a small admin web app, manual payment review, and safe local development defaults.

> **အရေးကြီး:** ဒီ repository က generic public implementation ဖြစ်ပါတယ်။ Live credentials၊ customer data၊ payment account နဲ့ production database မပါပါ။ Default development mode မှာ mock provisioner သုံးသဖြင့် 3x-ui မရှိဘဲ run နိုင်ပါတယ်။

## What works

- 🇲🇲 Myanmar default UI with 🇬🇧 English switch
- Configurable trial and paid plans
- Manual payment screenshot review and idempotent approval
- Subscription delivery, resend, renewal, usage and expiry state
- Admin Telegram actions and responsive admin web dashboard
- Polling for local development; authenticated Telegram webhook for deployment
- Mock provisioner plus an isolated 3x-ui HTTP adapter boundary
- SQLite by default, SQLAlchemy models, migrations, retries and audit records

See [docs/feature-status.md](docs/feature-status.md) for implemented and integration-gated features.

## Quick start

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
vpn-bot db upgrade
vpn-bot run --mode polling
```

The bot starts only when `VPN_BOT_TELEGRAM_TOKEN` is configured. Without a token, database and health commands still work.

Run tests:

```bash
pytest -q
ruff check .
```

## Safe development defaults

- `VPN_BOT_PROVISIONER=mock` never changes a VPN server.
- `VPN_BOT_ENV=development` may load `.env`; exported environment variables win.
- Real Telegram, 3x-ui and webhook credentials must stay in `.env` or a secret manager.
- Application code must never stop or restart x-ui. Provisioning uses its adapter API.

## Runtime modes

```bash
vpn-bot run --mode polling
vpn-bot run --mode webhook
vpn-bot healthcheck
```

Webhook mode serves the Telegram webhook, admin API, static admin UI, and subscription feed from one HTTP process. See [docs/deployment.md](docs/deployment.md).

## Architecture

Telegram customer/admin handlers call application services. Services own order, payment and subscription state in the app database. A `Provisioner` interface isolates mock and 3x-ui behavior. The admin web app consumes authenticated `/admin-api/*` endpoints. See [docs/architecture.md](docs/architecture.md).

## License

MIT — see [LICENSE](LICENSE).
