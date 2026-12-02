from __future__ import annotations

from vpn_bot.config import Settings
from vpn_bot.integrations.three_x_ui.client import ThreeXUIClient
from vpn_bot.services.provisioning import MockProvisioner, Provisioner


def build_provisioner(settings: Settings) -> Provisioner:
    if settings.provisioner == "mock":
        return MockProvisioner(settings.default_node_codes)
    if settings.provisioner == "3xui":
        return ThreeXUIClient(settings)
    raise ValueError(f"Unsupported provisioner: {settings.provisioner}")
