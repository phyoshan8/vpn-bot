# vpn-bot Planning Pack

This directory is the session-aligned planning pack for the **vpn-bot** initiative. It is intended to keep planning, architecture, requirements, workflow, and implementation sequencing coherent before code development starts.

## Purpose

This pack exists to prevent drift. It captures what has already been decided in the current sessions and separates:
- **decided business/product rules**
- **operator workflow decisions**
- **failure-handling expectations**
- **implementation todo sequencing**
- **required skills/workstreams**
- **git workflow and commit discipline**
- **later-stage integration evidence still needed**

## Recommended organizational structure

```text
plans/
└── vpn-bot/
    ├── README.md
    ├── session-alignment.md
    ├── business-requirements.md
    ├── architecture.md
    ├── todo-and-skills.md
    └── git-workflow.md
```

## File roles

| File | Role |
|---|---|
| `README.md` | Entry point for the planning pack |
| `session-alignment.md` | Current-session decisions, assumptions, and anti-drift guardrails |
| `business-requirements.md` | Product rules, plan model, customer delivery model, admin rules |
| `architecture.md` | System boundaries, component layout, data/control flow |
| `todo-and-skills.md` | Detailed implementation to-do list mapped to required skills/workstreams |
| `git-workflow.md` | Branching, PR sequencing, commit plan, checkpoint rules |

## Current scope anchor

This pack reflects the current direction agreed in session:
- customer-facing **Telegram bot**
- admin also operates through **Telegram admin flows**
- 3x-ui is the **VPN engine**, not the business control panel
- customers use a **Play Store client app**
- preferred UX target is **one subscription link** that surfaces **multiple server choices** inside the client app
- quota is **shared across all servers** under one customer subscription
- payment approval is **manual first**
- provisioning is **automatic after approval**, with admin retry capability
- renewal is **automatic with admin override**
- warn before **time expiry** and **traffic limit**, then auto-suspend at hard limit

## Usage rule

Before any code work begins, review files in this order:
1. `session-alignment.md`
2. `business-requirements.md`
3. `architecture.md`
4. `todo-and-skills.md`
5. `git-workflow.md`

This order keeps implementation aligned to the product and avoids jumping into integrations too early.

## Not yet locked

These items are intentionally deferred until later technical phases:
- exact 3x-ui Swagger/API contract from the real deployed panel
- exact Dinger staging/production payload samples and callback samples
- final client-app recommendation after live testing
- final node topology and multi-node quota enforcement strategy at implementation level

## Status

This pack is suitable for:
- project definition
- pre-implementation review
- repo bootstrapping
- task slicing
- commit planning

It is **not yet** the final integration spec.
