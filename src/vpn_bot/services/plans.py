from vpn_bot.domain.models import DEFAULT_PLANS, Plan


def get_all_plans() -> list[Plan]:
    return list(DEFAULT_PLANS)


def find_plan(plan_code: str) -> Plan:
    for plan in DEFAULT_PLANS:
        if plan.code == plan_code:
            return plan
    raise KeyError(f"Unknown plan code: {plan_code}")
