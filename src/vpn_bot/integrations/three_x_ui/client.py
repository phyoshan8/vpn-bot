from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlencode, urlparse

import httpx

from vpn_bot.config import Settings
from vpn_bot.domain.models import Subscription
from vpn_bot.integrations.three_x_ui.keys import KeyOperations, millis


@dataclass(slots=True)
class ThreeXUIClient(KeyOperations):
    settings: Settings
    _client: httpx.AsyncClient | None = None
    _cookies: dict[str, str] | None = None
    _csrf_token: str | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            # HTTP request URLs include the private panel path and client identifiers.
            logging.getLogger("httpx").setLevel(logging.WARNING)
            logging.getLogger("httpcore").setLevel(logging.WARNING)
            panel_url = self._normalized_panel_url()
            self._client = httpx.AsyncClient(
                # Keep the optional 3x-ui web base path, e.g.
                # http://host:55923/41wDK4skBqyu1b5cfF/
                base_url=panel_url,
                timeout=30.0,
                follow_redirects=True,
            )
        return self._client

    def _normalized_panel_url(self) -> str:
        """Return the 3x-ui web base URL, even if config was copied from a subpage."""
        raw_url = self.settings.three_x_ui_base_url.strip().rstrip("/")
        parsed = urlparse(raw_url)
        path = parsed.path.rstrip("/")

        # Users often copy an internal panel page URL like
        # /<web-base-path>/panel/hosts. API/login paths must be relative to
        # only /<web-base-path>/.
        if "/panel" in path:
            path = path.split("/panel", 1)[0]
        if path.endswith("/login"):
            path = path[: -len("/login")]

        rebuilt = parsed._replace(path=path + "/", params="", query="", fragment="")
        return rebuilt.geturl()

    async def _login(self) -> None:
        client = await self._get_client()
        await client.get("")
        csrf_token = await self._get_csrf_token()
        headers = {
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
        }
        if csrf_token:
            headers["X-CSRF-Token"] = csrf_token
        resp = await client.post(
            "login",
            data={"username": self.settings.three_x_ui_username, "password": self.settings.three_x_ui_password},
            headers=headers,
        )
        resp.raise_for_status()
        try:
            payload = resp.json()
        except ValueError as exc:
            raise ValueError("3x-ui login returned invalid JSON") from exc
        if not payload.get("success", False):
            raise ValueError("3x-ui authentication failed")
        # 3x-ui sets session cookie
        self._cookies = dict(client.cookies)

    async def _get_csrf_token(self) -> str | None:
        if self._csrf_token:
            return self._csrf_token
        client = await self._get_client()
        resp = await client.get("csrf-token", headers={"X-Requested-With": "XMLHttpRequest"})
        if resp.status_code != 200:
            return None
        data = resp.json()
        token = data.get("obj") if data.get("success") else None
        self._csrf_token = token if isinstance(token, str) else None
        return self._csrf_token

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        client = await self._get_client()
        if self._cookies is None:
            await self._login()
        headers = dict(kwargs.pop("headers", {}))
        headers.setdefault("Accept", "application/json")
        headers.setdefault("X-Requested-With", "XMLHttpRequest")
        if method.upper() not in {"GET", "HEAD", "OPTIONS", "TRACE"}:
            csrf_token = await self._get_csrf_token()
            if csrf_token:
                headers.setdefault("X-CSRF-Token", csrf_token)
        extra_cookies = kwargs.pop("cookies", {})
        cookies = {**(self._cookies or {}), **extra_cookies}
        path = path.lstrip("/")
        resp = await client.request(method, path, headers=headers, cookies=cookies, **kwargs)
        if resp.status_code == 401:
            # Re-login once
            await self._login()
            cookies = {**(self._cookies or {}), **extra_cookies}
            resp = await client.request(method, path, headers=headers, cookies=cookies, **kwargs)
        resp.raise_for_status()
        return resp

    async def _get_inbound_id_by_tag(self, tag: str) -> int | None:
        """Find inbound ID by remark/tag."""
        resp = await self._request("GET", "panel/api/inbounds/list")
        data = resp.json()
        for inbound in data.get("obj", []):
            if inbound.get("remark") == tag or inbound.get("tag") == tag:
                return inbound["id"]
            if str(inbound.get("id")) == tag or str(inbound.get("port")) == tag:
                return inbound["id"]
        return None

    async def _add_client(
        self, inbound_id: int, email: str, total_gb: int, expires_at: datetime, client_uuid: str
    ) -> str:
        """Add client to inbound, return client UUID."""

        expiry_time = millis(expires_at)
        client_settings = {
            "id": client_uuid,
            "uuid": client_uuid,
            "flow": "",
            "email": email,
            "limitIp": 0,
            "totalGB": total_gb * 1024 * 1024 * 1024,
            "expiryTime": expiry_time,
            "enable": True,
            "tgId": 0,
            "subId": "",
            "reset": 0,
        }
        resp = await self._request(
            "POST",
            "panel/api/clients/add",
            json={"client": client_settings, "inboundIds": [inbound_id]},
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success", False):
            raise ValueError("3x-ui failed to add client")
        return client_uuid

    async def _get_inbound_config(self, inbound_id: int) -> dict[str, Any]:
        resp = await self._request("GET", f"panel/api/inbounds/get/{inbound_id}")
        data = resp.json()
        return data.get("obj", {})

    def _build_vless_url(self, inbound: dict[str, Any], client_uuid: str, tag: str) -> str:
        """Build VLESS Reality URL from inbound settings."""
        raw_stream_settings = inbound.get("streamSettings", {})
        stream_settings = (
            json.loads(raw_stream_settings) if isinstance(raw_stream_settings, str) else raw_stream_settings
        )
        reality_settings = stream_settings.get("realitySettings", {})
        reality_client_settings = reality_settings.get("settings", {})

        parsed_panel_url = urlparse(self.settings.three_x_ui_base_url)
        host = self.settings.public_host or parsed_panel_url.hostname or parsed_panel_url.path.split(":")[0]
        port = inbound.get("port", 443)
        server_names = reality_settings.get("serverNames") or []
        sni = reality_client_settings.get("serverName", "") or (server_names[0] if server_names else "")
        pbk = reality_client_settings.get("publicKey", "") or reality_settings.get("publicKey", "")
        short_ids = reality_settings.get("shortIds") or []
        sid = short_ids[0] if short_ids else ""
        fp = reality_client_settings.get("fingerprint", "chrome") or reality_settings.get("fingerprint", "chrome")
        spx = reality_client_settings.get("spiderX", "") or reality_settings.get("spiderX", "")
        type_ = stream_settings.get("network", "tcp")
        header_type = stream_settings.get("tcpSettings", {}).get("header", {}).get("type", "none")

        params = {
            "type": type_,
            "encryption": "none",
            "flow": "",
            "security": "reality",
            "pbk": pbk,
            "fp": fp,
            "sni": sni,
            "sid": sid,
            "spx": spx,
            "headerType": header_type,
        }
        # Filter empty values
        params = {k: v for k, v in params.items() if v or k in {"encryption", "flow"}}
        query = urlencode(params)
        return f"vless://{client_uuid}@{host}:{port}/?{query}#{quote(tag)}"

    @staticmethod
    def _matches(inbound, email, expected):
        settings = inbound.get("settings")
        if isinstance(settings, str):
            settings = json.loads(settings)
        if not isinstance(settings, dict) or not isinstance(settings.get("clients"), list):
            raise ValueError("Cannot verify inbound clients")
        found = False
        for client in settings["clients"]:
            identity = client.get("uuid") or client.get("id")
            if client.get("email") == email or identity == expected:
                if found or identity != expected or client.get("email") != email or not client.get("enable", True):
                    raise ValueError("Conflicting client ownership or status")
                found = True
        return found

    async def provision_subscription(self, subscription: Subscription) -> str:
        if not self.settings.has_three_x_ui_credentials:
            raise ValueError("3x-ui credentials are required when VPN_BOT_PROVISIONER=3xui")

        if not self.settings.default_node_codes:
            raise ValueError("No default node codes configured (VPN_BOT_DEFAULT_NODE_CODES)")

        namespace = uuid.UUID(subscription.provisioning_seed)
        urls = []

        for tag in self.settings.default_node_codes:
            inbound_id = await self._get_inbound_id_by_tag(tag)
            if inbound_id is None:
                raise ValueError(f"Inbound with tag '{tag}' not found in 3x-ui")

            identity = f"{subscription.customer_id}:{subscription.plan_code}:{tag}:{inbound_id}"
            client_uuid = str(uuid.uuid5(namespace, identity))
            email = f"user-{subscription.customer_id}-{uuid.uuid5(namespace, 'email:' + identity).hex}"
            inbound = await self._get_inbound_config(inbound_id)
            if inbound.get("id", inbound_id) != inbound_id:
                raise ValueError("Unexpected inbound")
            if not self._matches(inbound, email, client_uuid):
                try:
                    await self._add_client(
                        inbound_id, email, subscription.quota_gb, subscription.expires_at, client_uuid
                    )
                except (ValueError, httpx.HTTPError):
                    # A timed-out POST may have succeeded. Verify both identifiers on this inbound.
                    inbound = await self._get_inbound_config(inbound_id)
                    if inbound.get("id", inbound_id) != inbound_id or not self._matches(inbound, email, client_uuid):
                        raise
            url = self._build_vless_url(inbound, client_uuid, tag)
            urls.append(url)

        # Return multi-line subscription (one URL per line)
        return "\n".join(urls)

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def set_subscription_enabled(self, remote_client_ids: list[str], enabled: bool) -> None:
        # The exact update endpoint differs across 3x-ui releases. Refuse to
        # guess against a live panel until the selected version is verified.
        raise NotImplementedError("3x-ui enable/disable compatibility is integration-gated")

    async def renew_subscription(self, remote_client_ids: list[str], quota_gb: int, duration_days: int) -> None:
        raise NotImplementedError("3x-ui renewal compatibility is integration-gated")
