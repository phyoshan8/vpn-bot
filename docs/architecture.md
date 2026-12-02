# Architecture — vpn-bot

## Architecture intent
The architecture should separate **business truth**, **customer/admin UX**, **VPN provisioning**, and **future payment integration** so the project remains maintainable as it grows.

## High-level component map

```text
Customer
   |
   v
Telegram Customer Bot
   |
   v
Backend / Business Logic
   |        |            |              |
   |        |            |              +--> Scheduler / Jobs
   |        |            |
   |        |            +--> 3x-ui Integration Layer
   |        |
   |        +--> App Database
   |
   +--> Delivery / Subscription Service

Admin
   |
   +--> Telegram Admin Flows
   |
   +--> Authenticated Web Mini App
   |
   v
Backend / Business Logic

Later:
Dinger Integration Layer -> Backend / Business Logic
```

## Primary system boundaries

### 1. Telegram customer layer
Owns:
- customer onboarding/start
- plan presentation
- purchase flow guidance
- payment status guidance
- delivery of the subscription link
- resend/recovery flows
- renewal initiation
- support/help prompts

Must stay thin: it should trigger backend use-cases, not hold core business rules.

### 2. Telegram admin layer
Owns:
- pending payment review
- manual approval actions
- customer search and lookup
- usage/expiry lookup
- retry provisioning
- suspend/reactivate actions
- override actions for renewal/recovery

This remains an operator control surface alongside the authenticated admin web app.

### 3. Backend / business logic layer
Owns:
- order lifecycle
- payment lifecycle
- subscription lifecycle
- shared-quota interpretation
- renewal behavior
- failure handling and retries
- permission/role checks for admin actions

This is the core business brain of the project.

### 4. App database
Owns durable business truth for:
- users/customers
- plans
- orders
- payment states
- subscriptions
- node access mappings
- renewal records
- usage snapshots or aggregates
- admin actions/audit history

### 5. 3x-ui integration layer
Owns technical integration with 3x-ui for:
- authentication/session handling
- customer VPN access provisioning
- updating quotas/expiry where relevant
- enabling/disabling technical access
- fetching technical usage/access facts

3x-ui is the VPN engine, not the primary business truth store.

### 6. Delivery/subscription service
Owns:
- generating or retrieving the customer subscription delivery artifact
- mapping one subscription to multiple nodes/servers
- resend-safe access delivery
- keeping customer-facing delivery stable across renewal where possible

### 7. Scheduler/jobs layer
Owns periodic automation:
- warning before expiry
- warning before traffic cap
- provisioning retry queue
- usage sync
- auto-suspension at hard limits
- health checks
- pending-payment recheck flows (later, if supported)

### 8. Future Dinger integration layer
Owns:
- token retrieval
- payment request creation
- callback verification
- transaction status lookup
- mapping Dinger results into internal payment states

This is intentionally separated so manual-first MVP can ship before payment automation is added.

## Recommended internal model

### Subscription-centered model
Use a model built around:
- **customer**
- **subscription**
- **server node**
- **subscription-node access**

Why:
- one customer plan can expose multiple nodes
- quota is shared across nodes
- renewal affects the subscription as a whole
- suspension should affect all linked access consistently

## Suggested repo/module structure

```text
vpn-bot/
├── docs/
├── app/
│   ├── bot/
│   │   ├── customer/
│   │   └── admin/
│   ├── domain/
│   ├── services/
│   ├── repositories/
│   ├── integrations/
│   │   ├── three_x_ui/
│   │   └── payments/
│   ├── jobs/
│   ├── db/
│   └── utils/
├── tests/
├── scripts/
└── deployments/
```

## Control flow examples

### Payment-approved flow
```text
Customer starts order
-> admin reviews payment manually
-> admin approves payment
-> backend marks order/payment approved
-> provisioning service calls 3x-ui
-> delivery service sends subscription link
-> scheduler begins normal monitoring/warning cycle
```

### Failed provisioning flow
```text
Payment approved
-> provisioning attempt fails
-> system retries automatically
-> if still failing, customer sees "preparing access"
-> admin receives alert and can retry manually
```

### Node issue flow
```text
One node is slow or blocked
-> customer returns to bot/help
-> bot tells customer to switch server in app
-> backend/admin only escalates if issue is widespread
```

## Key architecture principles
- Keep **business truth** out of Telegram state.
- Keep **payment truth** distinct from **provisioning truth**.
- Keep **subscription truth** distinct from **node-level technical access**.
- Keep manual-first MVP possible by isolating future payment automation.
- Prefer stable customer delivery artifacts across renewal and phone-change recovery.

## Open technical questions to resolve later
- exact 3x-ui multi-node/subscription behavior in the deployed version
- exact enforcement model for shared quota across multiple nodes
- exact Dinger callback/state reconciliation mechanics
- exact recommended client app after real field testing
