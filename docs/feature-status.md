# Feature status

ဒီစာမျက်နှာက repository ကို AI agent သို့မဟုတ် developer အသစ်တစ်ယောက် ဆက်လုပ်ရာမှာ production-ready ဖြစ်ပြီးသားအပိုင်းနဲ့ environment-specific အပိုင်းကို မရောစေရန် ခွဲပြထားပါတယ်။

## Implemented

- Myanmar default customer menu and English language switch
- Button-based packages, account, usage, resend, renewal, setup and support flows
- My Orders with customer-scoped pages, English and Myanmar menus, and retry feedback
- One trial per Telegram account after Telegram accepts the key. Configured admins are exempt.
- Payment number copy, change, back and cancel. Pending includes awaiting payment and under review.
- Admin-only HTTPS Mini App button and independent overview requests
- Manual payment screenshot submission and admin approve/reject
- Idempotent order approval and delivery retry/resend state
- Plans and payment methods stored in the application database
- Opaque subscription feed URL; raw VLESS configs stay behind the feed
- Admin Mini App authentication through Telegram initData
- Development-only bearer token for local dashboard testing
- Customers, orders, clients, payment settings and audit views
- Mock provisioner, lifecycle warnings, expiry/quota suspension and notification deduplication

### Legacy order lifecycle mapping

`domain/order_lifecycle.py` is the single interpreter for the legacy status columns. It applies this precedence:

| Precedence | Canonical lifecycle | Legacy evidence |
| --- | --- | --- |
| 1 | rejected/cancelled/expired | terminal order or rejected payment |
| 2 | failed | failed order or provisioning |
| 3 | active | approved + provisioned + delivered active order |
| 4 | delivery | provisioned but not delivered |
| 5 | provisioning | all remaining non-payment setup states |
| 6 | payment_review | under-review payment or review order |
| 7 | awaiting_payment | pending/awaiting payment or payment order |

Only `awaiting_payment` and `payment_review` are actionable in the admin pending queue. The API emits canonical `lifecycle`, `actionable`, `status_label`, and configured plan amount; the frontend filters only on `actionable === true`.
- Alembic migration, CLI, tests, lint and CI

## Integration-gated

- Real 3x-ui provisioning requires a compatible panel API, credentials and disposable-server testing.
- Enable, disable and renewal operations are deliberately not guessed for unknown 3x-ui versions.
- Automatic payment verification is not implemented; payment review is manual.
- Multi-country service requires a real VPN node in each advertised country. Cloudflare does not turn one origin server into VPN exits in other countries.
- Usage synchronization requires a verified panel statistics endpoint.

Never point an untested adapter at a live panel. Start with VPN_BOT_PROVISIONER=mock.


## Review and recovery

- In **Admin Dashboard → Settings → Payment Methods**, add or edit a method, review the confirmation, then enable it if disabled. The demo code is permanently excluded. Create a separate method for real use. Incomplete records stay hidden from customers, including old buttons.
- The blue button opens the configured HTTPS origin at `/admin` (see [webhook setup](../deployments/admin-webhook.md)) in a private bot chat. The web service must serve `/admin/static/` and forward Authorization to `/admin-api/`. A healthy public health route does not verify admin access. Check the first failed request and status without collecting tokens, initData or payment fields.
- The additive `order_work` table keeps provisioning identities, trial reservations and delivery receipts. Preserve it on rollback. SQLite uses short immediate writes with bounded lock retries. Journal mode stays unchanged because WAL requires compatible local storage.
- An interrupted new purchase can retry after its three-minute lease expires. A remote timeout after Telegram acceptance can repeat the same key. Compare order, inbound and identity before resolving any pre-migration in-flight order or uncertain renewal manually. Never match a remote client by email alone.
- Historical trial flags are preserved. Review flagged accounts against order, provisioning and delivery records before any separately authorized correction. Older versions could mark a trial used before sending and lack a receipt. Absence of a receipt alone is inconclusive.
