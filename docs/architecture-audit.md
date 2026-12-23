# Architecture audit and order lifecycle refactor

## Summary

This is one Python service: Telegram webhook/aiogram handlers, an aiohttp admin API and static Mini App, SQLAlchemy repositories, business services, and a 3x-ui adapter. The application database owns business state; the provisioner owns remote VPN technical state. Existing schema and rows are preserved.

## Responsibilities and flows

- `main.py`/`web/server.py`: startup, Telegram webhook, admin HTTP routes, health.
- `bot/router.py` and `bot/handlers/*`: customer/admin interaction and routing.
- `services/*`: payment proof, approval, provisioning, delivery, retries, subscriptions.
- `repositories.py`: transactions, idempotency, pending queries.
- `db/models.py` and migrations: customers, configurable plans/payment methods, orders, subscriptions, node access, notifications, processed updates and durable order work.
- `integrations/three_x_ui/client.py`: the remote VPN boundary.
- `web/static/*`: admin Mini App, consuming API payloads and submitting admin actions.

```mermaid
flowchart LR
 T[Telegram webhook] --> R[aiogram router] --> H[handlers] --> S[services] --> RP[repositories] --> DB[(application DB)]
 S --> X[3x-ui provisioner]
 A[Admin Mini App] --> API[aiohttp admin API] --> RP
 API --> S
```

## Schema and lifecycle

`orders` contains independent legacy columns: `order_status`, `payment_status`, `provisioning_status`, and `delivery_status`, plus operation, subscription/payment references, proof, approval and retry fields. `subscriptions.status` is `trial`, `active`, `suspended`, or `expired`; `customers.trial_used` prevents repeat trials. Plans and payment methods are configurable records.

The canonical derived lifecycle is `awaiting_payment -> payment_review -> provisioning -> delivery -> active`. Terminal states are `rejected`, `cancelled`, and `expired`; `failed` is retryable only through an explicit provisioning retry. Pending means only awaiting payment or payment review, and excludes approved/rejected payment. Services write the raw columns; the domain module derives lifecycle, actionability, labels and terminal state.

## Root causes

1. Four status fields were repeatedly treated as one state.
2. Migrated rows contain legacy combinations (`awaiting_payment`, `pending_payment`, `rejected`, `cancelled`).
3. Pending/actionable logic was duplicated in repository SQL, API Python, frontend JavaScript, customer display and admin handlers.
4. Rejection was written as `order_status=rejected` in one service and `order_status=cancelled` plus `payment_status=rejected` in another.
5. Plan labels and amounts were reconstructed independently, including fallback behavior.

## Refactor plan, risks, and single source of truth

Phase 1 (implemented): `domain/order_lifecycle.py` centralizes precedence, pending/actionable, terminal definitions, labels and plan details; repository filtering, admin payload/JS, admin pending text and customer payment actions use it. No destructive migration.

Phase 2: route all customer status prose through the domain view and add reconciliation metrics for impossible legacy combinations.

Phase 3: optionally add an event/audit log and only later replace redundant columns with an additive, backup-tested migration.

Main risks are legacy combinations, retry races and cached old payloads. Matrix tests protect precedence; temporary-database tests protect handlers/API. Rollout must use a backup, health check, pending/active counts and rollback to the previous application version if counts or retries change unexpectedly.

The database remains the source of truth for durable facts and separate payment/provisioning/delivery facts. `domain.order_lifecycle` is the source of truth for their derived customer/admin lifecycle, actionability and labels. Handlers and frontend should not infer lifecycle from raw fields.
