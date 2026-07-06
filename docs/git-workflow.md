# Git Workflow — vpn-bot

## Goal
Define a commit and branch workflow that keeps the project stable, reviewable, and aligned to the current planning pack.

## Branch model

### Primary branches
- `main` — stable, releasable branch
- `develop` — integration branch for completed feature branches

### Feature branch naming
Use small scope-specific branches such as:
- `feature/bootstrap-project-structure`
- `feature/domain-and-db-schema`
- `feature/customer-bot-foundation`
- `feature/admin-bot-foundation`
- `feature/3xui-client-wrapper`
- `feature/provisioning-workflow`
- `feature/subscription-delivery`
- `feature/manual-payment-review`
- `feature/warning-and-suspension-jobs`

## Commit discipline
Each commit should represent one meaningful checkpoint that is:
- understandable
- reviewable
- reversible
- internally coherent

Avoid commits like:
- `wip`
- `misc fixes`
- `bot updates`
- `final changes`

## Commit sequencing principle
Before writing code in a branch:
1. read `session-alignment.md`
2. read `business-requirements.md`
3. read `architecture.md`
4. confirm the branch scope maps to `todo-and-skills.md`

## Suggested milestone PR structure

### PR 1 — Repo foundation
Contains:
- repo skeleton
- config system
- logging baseline
- base documentation

Example commits:
- `chore: bootstrap vpn-bot repository structure`
- `chore: add typed settings and environment validation`
- `chore: add baseline structured logging`
- `docs: add initial repo usage and setup notes`

### PR 2 — Domain and database core
Contains:
- entities
- migrations
- lifecycle enums
- repository skeleton

Example commits:
- `feat: add core domain entities for customers orders and subscriptions`
- `feat: add initial database schema and migrations`
- `feat: add lifecycle enums for payment provisioning and subscription states`
- `test: add domain and repository smoke tests`

### PR 3 — Telegram customer and admin foundations
Contains:
- customer bot baseline
- admin bot baseline
- auth/allowlist for admin

Example commits:
- `feat: add Telegram customer bot bootstrap and routing`
- `feat: add admin allowlist and admin menu foundation`
- `feat: add customer plan browsing and purchase initiation flow`
- `feat: add admin customer lookup and pending review flow`

### PR 4 — 3x-ui integration and provisioning
Contains:
- real API wrapper
- provisioning orchestration
- retry behavior

Example commits:
- `feat: add 3x-ui authenticated client wrapper`
- `feat: add provisioning workflow for approved subscriptions`
- `feat: add provisioning retry and escalation behavior`
- `test: add mocked 3x-ui integration contract tests`

### PR 5 — Subscription delivery and recovery
Contains:
- one-link delivery flow
- resend flow
- recovery after phone change

Example commits:
- `feat: add subscription delivery service for customer access`
- `feat: add resend access and phone-change recovery flow`
- `feat: add customer help flow for switching server nodes`

### PR 6 — Manual payment and renewal operations
Contains:
- manual approval flow
- payment re-check flow
- renewal automation with override

Example commits:
- `feat: add manual payment review and approval flow`
- `feat: add customer payment re-check path`
- `feat: add renewal automation with admin override`

### PR 7 — Automation and hardening
Contains:
- warning jobs
- auto-suspension
- audit logging
- health checks

Example commits:
- `feat: add expiry and traffic warning jobs`
- `feat: add auto-suspension across linked node access`
- `chore: add admin audit logging`
- `chore: add health checks for bot database and 3x-ui`

## Commit sizing rules
- Prefer one user-visible or operator-visible change per commit.
- Keep commits small enough that rollback is safe.
- Do not mix unrelated bot UX, database schema, and integration code in one commit.
- Update docs in the same PR when behavior meaningfully changes.

## Session coherence rule
Every branch/PR must cite which planning documents it implements.
Suggested PR template section:
- Implements: `todo-and-skills.md` Task X
- Aligned with: `session-alignment.md`, `business-requirements.md`, `architecture.md`

## Anti-drift review checklist
Before merging:
- [ ] Does the change preserve one-link multi-server delivery intent?
- [ ] Does it preserve shared quota semantics?
- [ ] Does it preserve manual-first payment approval?
- [ ] Does it preserve Telegram admin as the main operator surface?
- [ ] Does it preserve renewal-on-same-subscription semantics?

## Push/merge discipline
- do not push half-finished adjacent work
- merge only stable checkpoints
- prefer more small clean PRs over fewer large mixed PRs
