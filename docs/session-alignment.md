# Session Alignment — vpn-bot

## Why this file exists

This file is the anti-drift anchor for the project. It summarizes what has already been decided in the current sessions so future planning and implementation stay coherent.

## Current high-confidence decisions

### Product model
- The product is a **VPN sales and access management bot**, not a custom VPN client app.
- Customers will use an **existing Android Play Store app** as the VPN client.
- The target delivery model is **one subscription link** that shows **multiple server options** inside the client app.
- Customer quota is **shared across all servers** under the same active subscription.

### Default plans
- **Free trial:** 5 GB for 3 days
- **Premium:** 30 days with 50 GB for 3,000 MMK

### Subscription lifecycle
- Renewal should **extend the same existing subscription/account**.
- Customers should receive warning before:
  - time expiry
  - traffic limit
- At the hard limit, access should auto-suspend across all linked nodes.

### Admin and customer surfaces
- Customer interface is a **Telegram bot**.
- Admin operates via **Telegram bot/admin flows and an authenticated web Mini App**.
- 3x-ui is used behind the scenes for provisioning and node/client control, not as the primary daily business UI.

### Payment and provisioning policy
- Payment approval is **fully manual at first**.
- Once payment is approved, provisioning should **run automatically**.
- If provisioning fails, the system should retry automatically and then alert admin if retries fail.
- Renewal should happen automatically after validated renewal flow, with admin override available.

## Reliability expectations already chosen

### Failure case rules already agreed
1. **Paid but provisioning failed**
   - auto-retry a few times
   - then alert admin
   - customer sees a calm "preparing access" style message
2. **Customer says paid but still marked unpaid**
   - offer "check payment again"
   - escalate to support/admin if unresolved
3. **One server node is slow or blocked**
   - customer should switch server in the client app
   - admin involvement only if the issue is widespread
4. **Customer changes phone / loses imported link**
   - bot should resend the same subscription link and setup help
5. **Time expiry or traffic limit reached**
   - warn first
   - auto-suspend all linked access at hard limit

## Current implementation boundary

- Core bot, database, mock provisioning, admin API/Mini App and tests are implemented.
- Real 3x-ui compatibility remains integration-gated until tested against a disposable matching panel.
- Automatic payment-provider integration is deferred; screenshot review remains the supported flow.
- This public repository does not modify or deploy to an existing live bot automatically.

## Deferred technical unknowns
- exact 3x-ui API endpoints and payloads from the deployed panel
- exact Dinger token/pay/callback payload samples
- whether Hiddify remains the final recommended client app after field testing
- multi-node quota enforcement mechanics across nodes

## Guardrails
- Do not change the product into a direct-config-per-server UX unless explicitly re-decided.
- Keep Telegram admin actions available even when the web Mini App is used.
- Do not expand MVP into custom client-app development.
- Do not introduce fully automatic payment trust before manual-first flows are validated.

## Working interpretation

The project should be treated as:
- a **business-control backend**
- a **Telegram customer/admin interface**
- a **3x-ui-powered VPN provisioning engine**
- a later **Dinger-capable payment integration layer**

That interpretation should shape all future repo, task, and commit decisions.
