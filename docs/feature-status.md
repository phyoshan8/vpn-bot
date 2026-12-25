# Feature status

ဒီစာမျက်နှာက repository ကို AI agent သို့မဟုတ် developer အသစ်တစ်ယောက် ဆက်လုပ်ရာမှာ production-ready ဖြစ်ပြီးသားအပိုင်းနဲ့ environment-specific အပိုင်းကို မရောစေရန် ခွဲပြထားပါတယ်။

## Implemented

- Myanmar default customer menu and English language switch
- Button-based packages, account, usage, resend, renewal, setup and support flows
- My Orders with customer-scoped pages, English and Myanmar menus, and retry feedback
- One trial per Telegram account after Telegram accepts the key. Configured admins are exempt.
- Inline payment method selection, native Telegram account-number copy, change, resume and cancel.
- Payment buttons use conservative native Unicode colour markers for KBZPay, Wave and AYA Pay; configured
  display names and callback data remain authoritative. No unlicensed logo artwork is bundled.
- Payment Mini App is implemented at `/payment-miniapp/{order_id}` on the configured bot/admin API origin. It
  uses unmodified official Google Play app icons with provenance in `docs/payment-miniapp-assets.md`; unknown
  brands keep text-only fallback. Telegram initData is HMAC-verified, short-lived, ownership checked and
  rate-limited. The Mini App writes only `payment_method_id`, the same state selected by callbacks.
- Admin-only HTTPS Mini App button and independent overview requests
- Manual payment screenshot submission and admin approve/reject
- Idempotent order approval and delivery retry/resend state
- Plans and payment methods stored in the application database
- Opaque subscription feed URL; raw VLESS configs stay behind the feed
- Dedicated configurable subscription hostname with admin-host separation, no-store/security headers and restricted nginx routing
- Admin Mini App authentication through Telegram initData
- Development-only bearer token for local dashboard testing
- Customers, orders, clients, payment settings and audit views
- Customer segments, individual and named-segment Telegram messages, preview, confirmation and delivery audit
- Mock provisioner, lifecycle warnings, expiry/quota suspension and notification deduplication

### Inline checkout

Purchases and renewals show one button per enabled, configured payment method in catalog order.
Without a usable method the bot directs the customer to support. Selection shows the order, plan,
formatted amount, account, localized instructions and the existing chat screenshot step.
The native Telegram copy button copies only the selected account number.
Change clears the selection. Back keeps it and returns to packages with a Resume button.
Approval notifications and review lists identify the selected method by display name.
Amounts use the current catalog since orders have no price snapshot.

The bot accepts existing `payment:<order>:<method>` and `pay:<change|back|cancel>:<order>` buttons.
It checks the sender's latest order and the normal 24-hour lifecycle cutoff inside a short write
transaction. Repeated taps resume the same unsubmitted plan and renewal target.
Only an unclaimed, awaiting-payment order can select a method or submit its first screenshot.
Pending review still permits cancellation before approval. Cancellation keeps the method and any
submitted proof. No payment provider, account details or access keys are encoded in callbacks.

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


## Customers and Telegram messages

`services/customer_segments.py` reads a single ordered projection of customers, subscriptions, configured plans,
unlinked historical orders and message exclusions. The directory, preview and send use the same classifier.
Dates use UTC internally and Asia/Yangon (MMT) in the Mini App. The first matching segment wins.

1. `paid_active` has a valid non-trial subscription.
2. `trial_active` has a valid trial, including a delivered legacy trial with no matching subscription whose
   expiry can be inferred from creation time plus the configured plan duration.
3. `paid_expired` has non-trial subscription history or an approved or delivered non-trial order without
   a matching subscription. This includes paid customers awaiting provisioning. Payment alone never grants active access.
4. `trial_expired` has trial history, a delivered trial or the existing trial-used flag.
5. `never_started` has none of this evidence.

Validity requires active or trial status, quota remaining and expiry strictly after the evaluation time.
The latest expiry within the winning class is displayed. Missing or malformed dates cannot establish validity.
Suspended and exhausted subscriptions count as inactive even before the displayed expiry. Linked renewals
use the updated subscription. Configured trial plans, trial status, legacy trial code prefixes and trial
operations identify free trials. Rejected and cancelled orphan orders and undelivered trial reservations are ignored.
An active expiry within 72 hours gets a secondary badge.

`GET /admin-api/customers` accepts q, segment, soon=1 and page. Search and the expiry toggle narrow the
counts before applying the segment and newest-first 25-row page. Counts include excluded customers.
Open one customer or choose a named segment with search and the expiry toggle cleared. Segment sends cover
all pages. There is no send-to-all action. Inspect the exact plain text, sample, eligible count and exclusions
before confirming. Segment confirmation requires the checkbox and the final send button.

`POST /admin-api/messages/preview` takes body and exactly one of customer_id or segment. A preview lives in
the webhook process for five minutes and is bound to its admin, body, target and audience. Only its
idempotency_key and confirmed=true are accepted by `POST /admin-api/messages/send`. Changes to eligible
recipients or the exclusion count require a fresh preview. Five new submissions per minute per admin are
allowed. The single webhook service serializes deliveries, waits at least 100 ms between recipients,
respects Telegram flood delays and retries only an explicit rate-limit response once. Any row in
message_exclusions (including opted_out) prevents delivery. Forbidden and unreachable results add a row.

`GET /admin-api/messages` returns the latest 25 sends. Append /{id} for one audit entry. Bodies are kept
in the application database for accountability. Keep secrets out of messages. Delivery totals are derived
from durable recipient receipts. Check history on a timeout. An interrupted queue is marked on webhook
restart and never replayed automatically. An in-flight receipt can mean Telegram accepted a message
before the local write finished. Investigate before manually sending again.

Before deploying, create and verify a consistent backup of the application database. With the production
service environment and correct working directory, apply Alembic revision `72cb5f83a17d` via
`.venv/bin/alembic upgrade head`. This migration only creates missing admin_messages, message_receipts and
message_exclusions tables. Keep all three on application rollback. Never downgrade or reseed the database.

## Manual keys and orphan adoption

Keys are existing subscription rows with their existing node mappings. Revision `b7e91c5a2d40` adds
nullable metadata and the `key_audit` table. There is no order creation or historical backfill.
The source is Manual after explicit creation, adoption or import. Otherwise a subscription without
a linked order is Orphan. Linked trials are Trial and other linked subscriptions are Order.

- In Customers, open an owner to create a manual key or adopt one of their orphans. Leaving plan
  and traffic blank on adoption preserves the current values and never contacts the panel. The
  identity, owner, expiry and original link stay in place. The confirmation shows the stored time
  as well as Myanmar time. An expired orphan stays expired until separately renewed.
- In Keys, filter by source or status, search by owner, subscription number or the displayed masked
  identifier, and sort by expiry. Key audit shows the latest 30 operations and safe before/after data.
  Only a confirmed resend delivers the existing link to its owner. It respects message exclusions.
- Enter UTC for an absolute expiry. Days extend the later of now or the existing expiry. Renewal
  re-enables revoked, suspended or expired access. Traffic is in binary GB. Zero means unlimited.
  Leave blank to preserve, add GB to the existing limit or set an absolute total. No action resets
  counters. Usage refresh reads client counters and limits, sums usage across verified identities
  and keeps cached data on failure. Use refresh before renewing when the panel limit has changed.
- Manual non-trial and unclassified keys are paid entitlements. Only explicit trial plans make a
  manual key a trial. Legacy orphan trials retain the plan/status hints until adopted. The shared
  directory classifier excludes pending or failed creations. Revocation retains history and never
  grants active access. A customer with another valid subscription retains that entitlement.
- Panel-only discovery is scoped to the selected customer. It requires a matching nonzero Telegram
  owner, one inbound, a unique client identifier, a dated expiry and no matching local mapping or
  inline key. Import rechecks the binding and requests a unique matching VLESS link. Ambiguous,
  shared, undated or unowned clients require operator review and cannot be silently assigned.
- All key operations use the existing admin middleware. The API below /admin-api/keys supports
  POST list, discover, preview and confirm plus GET audit. Five-minute previews bind the admin,
  owner and changes. The durable operation digest is unique. Creation, retry, import and resend
  share a five-per-minute limit per admin. The query and audit responses never include raw links,
  client identifiers, credentials or provisioning seeds.
- A pending audit reserves the operation before remote work. A failed or interrupted operation
  requires inspection. Do not create a second key to resolve uncertain delivery. Retry creation
  reuses the stored seed and checks the original client identity on each inbound. Verify the same
  configured nodes before retrying. A partial multi-inbound edit may require panel reconciliation.
  Do not replay an uncertain Telegram send. Keep the audit and all metadata on rollback.
