# Business Requirements — vpn-bot

## Goal
Build a Telegram-driven VPN sales and subscription management system that sells capped VPN plans, provisions customer access through 3x-ui, delivers a single subscription link with multiple server choices, and keeps admin operations manageable from Telegram.

## Core product requirements

### 1. Customer-facing surface
- Customers interact through a **Telegram bot**.
- The Telegram bot must support:
  - plan browsing
  - purchase initiation
  - payment status guidance
  - subscription delivery
  - resend access flow
  - renewal flow
  - support/help path

### 2. VPN client delivery model
- Customers do **not** use a custom-built client app.
- Customers use an **existing Android Play Store app**.
- The preferred delivery model is:
  - **one subscription link**
  - **multiple server locations visible inside the client app**
- The system should avoid forcing customers to import several separate configs in the intended final UX.

### 3. Plan catalog
The default seeded plan set is:
- **Free trial:** 5 GB for 3 days
- **Premium:** 30 days with 50 GB for 3,000 MMK

### 4. Limit rules
- Paid plans are constrained by **both time and data**.
- Access should remain active until either:
  - the time limit ends, or
  - the shared traffic cap is reached

### 5. Shared quota rule
- One active customer subscription may surface multiple server choices.
- All linked server choices must consume **one shared quota**.
- Time validity is also shared across all linked server access.

### 6. Renewal rule
- Renewal must **extend the same existing subscription/account**.
- Renewal must not create a messy chain of unrelated customer accounts unless explicitly needed for recovery.

## Admin/business requirements

### 7. Admin operating model
- Admin operates through **Telegram admin flows and an authenticated web Mini App**.
- Admin must be able to:
  - review pending orders/payments
  - approve payment manually
  - search customer
  - resend subscription link
  - view usage and expiry
  - suspend/reactivate access
  - retry failed provisioning
  - override renewal when needed
  - manage server access assignment if required

### 8. Payment policy
- Payment approval is **manual first**.
- The MVP must not assume fully trusted automatic payment approval.
- The system should be ready for later Dinger integration, but manual review is the initial business rule.

### 9. Provisioning policy
- Once payment is approved, provisioning should run **automatically**.
- Admin must be able to retry or recover provisioning if it fails.
- 3x-ui should be the provisioning/control engine, but not the primary business truth store.

### 10. Warning and suspension policy
The system must warn customers before:
- **time expiry**
- **traffic limit**

At the hard limit, the system should:
- auto-suspend all linked server access for the subscription

## Reliability and support requirements

### 11. Self-service recovery
Customers should be able to:
- receive the same subscription link again
- get minimal setup guidance
- be told to switch server if one node is slow or blocked

### 12. Failure handling requirements
The system must support these behaviors:
- retry provisioning after temporary failure
- allow payment re-check when customer says paid but still appears unpaid
- let customer recover by switching server when one node is impaired
- preserve consistent subscription state when customer changes phone

### 13. Operator control requirements
The operator must not lose control over:
- manual payment acceptance/rejection
- retrying provisioning
- manual override on renewal
- manual suspension/reactivation

## Data/business truth requirements

### 14. Source-of-truth boundaries
- The app database should own:
  - customer records
  - order/payment states
  - subscription states
  - renewal states
  - admin actions
- 3x-ui should own:
  - VPN client/node configuration facts
  - connection-side technical settings
  - node-level access controls

### 15. MVP boundary
The MVP should prioritize:
- simple plan sales
- manual-first payment approval
- automatic provisioning after approval
- one-link customer delivery goal
- manageable Telegram-based admin operations

It should not yet prioritize:
- custom mobile app development
- complex self-serve customer dashboards outside Telegram
- multi-country payment expansion
