# To-Do List and Skills Matrix — vpn-bot

> Historical implementation roadmap. Most phases through the mock-backed MVP are now implemented.
> Use feature-status.md as the current source of truth. Remaining real-infrastructure work
> must begin with disposable 3x-ui compatibility tests, never the live panel.

## Goal of this file
This file translates the agreed product/ops direction into a concrete pre-code and implementation-ready task structure. Each section lists:
- the task or task group
- the expected output
- the required skill/workstream
- the dependency order

## Phase 0 — Planning lock

### Task 0.1 — Freeze current project definition
**Output:** approved planning pack under `plans/vpn-bot/`
**Skills/workstreams:**
- product/business analysis
- technical planning
- documentation discipline
**Depends on:** none

### Task 0.2 — Record unresolved assumptions separately
**Output:** list of deferred technical unknowns (3x-ui contract, Dinger payloads, client-app final validation)
**Skills/workstreams:**
- architecture planning
- risk management
**Depends on:** Task 0.1

## Phase 1 — Repo and baseline project setup

### Task 1.1 — Create repo skeleton
**Output:** clean repo with `app/`, `tests/`, `docs/`, `scripts/`, `deployments/`
**Skills/workstreams:**
- backend project bootstrapping
- Python packaging/app layout
**Depends on:** Phase 0

### Task 1.2 — Create environment/config system
**Output:** typed settings module and `.env.example`
**Skills/workstreams:**
- backend configuration design
- secrets handling
**Depends on:** Task 1.1

### Task 1.3 — Establish logging/error baseline
**Output:** structured logging and baseline error reporting hooks
**Skills/workstreams:**
- observability
- production hygiene
**Depends on:** Task 1.2

## Phase 2 — Domain and data model

### Task 2.1 — Define core entities
**Output:** models for customer, plan, order, payment, subscription, node, subscription-node access, usage snapshot, admin action
**Skills/workstreams:**
- domain modeling
- business analysis
- database design
**Depends on:** Phase 1

### Task 2.2 — Add schema migrations
**Output:** migration files and local DB bootstrap flow
**Skills/workstreams:**
- relational database design
- migration tooling
**Depends on:** Task 2.1

### Task 2.3 — Define state enums and lifecycle rules
**Output:** order/payment/subscription/provisioning state definitions
**Skills/workstreams:**
- backend domain logic
- reliability design
**Depends on:** Task 2.1

## Phase 3 — Telegram customer/admin surfaces

### Task 3.1 — Customer bot baseline
**Output:** `/start`, plan browsing, purchase initiation, help entry
**Skills/workstreams:**
- Telegram bot development
- conversation design
**Depends on:** Phase 2

### Task 3.2 — Admin bot baseline
**Output:** admin auth/allowlist, pending review queue, customer search, status lookup
**Skills/workstreams:**
- Telegram admin UX
- authorization design
**Depends on:** Phase 2

### Task 3.3 — Recovery and resend flows
**Output:** resend subscription link, changed phone guidance, support entry paths
**Skills/workstreams:**
- UX simplification
- supportability
**Depends on:** Task 3.1

## Phase 4 — 3x-ui integration

### Task 4.1 — Inspect deployed 3x-ui API contract
**Output:** local integration notes from real Swagger / real API evidence
**Skills/workstreams:**
- API integration engineering
- evidence-grounded integration work
**Depends on:** Phase 2

### Task 4.2 — Build 3x-ui client wrapper
**Output:** auth/session handling, create/update/suspend/query methods
**Skills/workstreams:**
- HTTP/API client engineering
- external-system error handling
**Depends on:** Task 4.1

### Task 4.3 — Provisioning orchestration
**Output:** payment-approved -> provisioning -> delivery workflow with retries
**Skills/workstreams:**
- workflow orchestration
- idempotency design
- retry logic
**Depends on:** Task 4.2, Phase 3

## Phase 5 — Subscription delivery and multi-node behavior

### Task 5.1 — Design customer delivery artifact flow
**Output:** one-link subscription delivery path for customer-facing use
**Skills/workstreams:**
- product UX
- VPN delivery semantics
**Depends on:** Task 4.3

### Task 5.2 — Implement subscription resend-safe behavior
**Output:** stable resend flow for same customer after phone change or reinstall
**Skills/workstreams:**
- access lifecycle design
- supportability
**Depends on:** Task 5.1

### Task 5.3 — Implement multi-node mapping rules
**Output:** subscription-to-node access mapping consistent with shared quota model
**Skills/workstreams:**
- multi-node backend design
- VPN operations
**Depends on:** Task 5.1

## Phase 6 — Payment flow (manual first, Dinger later)

### Task 6.1 — Manual payment approval workflow
**Output:** admin review, approve/reject actions, payment note/state handling
**Skills/workstreams:**
- business operations design
- admin UX
**Depends on:** Phase 3

### Task 6.2 — Customer payment re-check flow
**Output:** customer self-service "check payment again" path
**Skills/workstreams:**
- support UX
- state-machine design
**Depends on:** Task 6.1

### Task 6.3 — Prepare Dinger integration plan
**Output:** documented contract requirements and adapter design
**Skills/workstreams:**
- payment integration planning
- cryptography-aware API integration
**Depends on:** Phase 0, Phase 2

## Phase 7 — Automation and reliability

### Task 7.1 — Warning jobs
**Output:** pre-expiry and pre-cap warnings
**Skills/workstreams:**
- scheduler/automation
- notification design
**Depends on:** Phase 2, Phase 3

### Task 7.2 — Auto-suspension jobs
**Output:** hard-limit enforcement across linked nodes
**Skills/workstreams:**
- automation reliability
- multi-node state consistency
**Depends on:** Task 5.3, Task 7.1

### Task 7.3 — Provisioning retry jobs
**Output:** automated retry + escalation behavior
**Skills/workstreams:**
- job orchestration
- incident-handling logic
**Depends on:** Task 4.3

### Task 7.4 — Node issue support paths
**Output:** customer guidance to switch nodes + admin escalation when widespread
**Skills/workstreams:**
- support design
- operational monitoring
**Depends on:** Phase 3

## Phase 8 — Hardening and operational polish

### Task 8.1 — Audit trail and admin action logging
**Output:** admin action history for key overrides and approvals
**Skills/workstreams:**
- observability
- operational accountability
**Depends on:** Phase 2, Phase 3

### Task 8.2 — Health checks and diagnostic surfaces
**Output:** checks for bot, DB, and 3x-ui integration health
**Skills/workstreams:**
- production operations
- diagnostics
**Depends on:** Phase 4

### Task 8.3 — Runbooks and support docs
**Output:** operator guidance for common failures
**Skills/workstreams:**
- technical writing
- support operations
**Depends on:** all major flows

## Skill matrix by domain

| Domain | Why needed |
|---|---|
| Product/business analysis | plan model, quota rules, renewal/suspension policy |
| Telegram bot development | customer/admin UX and operator control flows |
| Backend application design | domain model, lifecycle logic, orchestration |
| Database design | customer/order/subscription state durability |
| API integration engineering | 3x-ui client and later Dinger adapter |
| Scheduler/automation | warnings, retries, suspension, sync |
| VPN operations / 3x-ui operations | nodes, provisioning, technical controls |
| Supportability / observability | low-chaos operations and recoverability |
| Payment integration planning | later Dinger onboarding without redesign |

## Proposed working order
1. finalize planning pack
2. bootstrap repo
3. define domain/data model
4. build Telegram customer/admin baseline
5. integrate real 3x-ui contract
6. implement provisioning + delivery
7. add manual payment workflow
8. add automation and hardening
9. add Dinger later

## Anti-drift note
Do **not** start with Dinger integration, client-app experimentation, or fancy dashboards. The agreed priority order is:
- business truth
- Telegram flows
- 3x-ui integration
- delivery/recovery
- automation
- payment automation later
