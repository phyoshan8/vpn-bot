# VPN Bot documentation

ဒီ folder က implementation နှင့် operations documentation ဖြစ်ပါတယ်။ Project က pre-code planning stage မဟုတ်တော့ပါ။

ဖတ်ရန်အစီအစဉ်:

1. Root README.md — quick start နှင့် capabilities
2. feature-status.md — implemented နှင့် integration-gated အပိုင်း
3. architecture.md — system boundaries
4. business-requirements.md — current product rules
5. deployment.md — safe generic deployment
6. 3x-ui-compatibility.md — live panel မထိမီ verification checklist

Current product defaults:

- Customer UX: Myanmar-first Telegram buttons, optional English
- Admin UX: Telegram actions and authenticated web Mini App
- Trial: 3 days / 5 GB, one per Telegram account
- Paid package: 30 days / 50 GB / 3,000 MMK
- Payment: manual screenshot review
- Development provisioner: mock

Old 80 GB/120 GB constants remain only for backward-compatible tests and are not seeded as active plans.
