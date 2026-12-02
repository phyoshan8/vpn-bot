from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class FailurePolicy:
    auto_retries: int = 3
    customer_pending_message: str = "Payment received. Your access is being prepared. Please wait."
    payment_recheck_message: str = "Please tap check payment again. If it still shows unpaid, support is reviewing it."
    switch_server_message: str = (
        "This server may be slow right now. Please switch to another server in the app and try again."
    )
    resend_link_message: str = "Your subscription link has been resent. Import it again in the app."
