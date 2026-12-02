# Agent instructions

## Product rules

- Customer-facing text defaults to Myanmar; English is selectable per customer.
- Keep plans, prices, currency, payment methods, branding, hosts and node codes configurable.
- The app database owns business state. A provisioner owns VPN-side technical state.
- Payment approval and provisioning are separate states and must be retry-safe.

## Safety invariants

- Never commit `.env`, tokens, credentials, customer data, screenshots, databases or backups.
- Never read or write a live 3x-ui SQLite database from application code.
- Never call `systemctl stop` or `systemctl restart` for x-ui from application code.
- Tests must use temporary databases and the mock/fake provisioner unless an explicitly disposable integration environment is selected.
- Do not alter a live deployment from this repository without an explicit deployment request.

## Change requirements

- Add or update tests for behavior changes.
- Run `pytest -q` and `ruff check .` before committing.
- Update `docs/feature-status.md` when a feature moves between planned, integration-gated and implemented.
- Preserve idempotency for Telegram update processing, order approval and delivery retries.
