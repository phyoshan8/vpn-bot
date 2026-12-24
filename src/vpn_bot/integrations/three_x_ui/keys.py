"""Verified single-inbound VLESS operations on the 3x-ui v3 clients API."""

from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass
from datetime import UTC
from urllib.parse import quote, urlsplit
from uuid import UUID


def millis(value):
    return int(value.replace(tzinfo=UTC).timestamp() * 1000)


def identifier(value):
    try:
        return str(UUID(str(value)))
    except ValueError:
        return None


def uri_identity(uri):
    try:
        parsed = urlsplit(uri)
        if parsed.scheme == "vless" and parsed.hostname:
            return identifier(parsed.username)
    except ValueError:
        pass
    return None


@dataclass(repr=False)
class RemoteKey:
    identity: str
    email: str
    inbound: int
    enabled: bool
    expiry: int
    limit: int
    telegram_id: int
    traffic: dict


class KeyOperations(ABC):
    @abstractmethod
    async def _request(self, method: str, path: str, **kwargs): ...

    async def key_clients(self) -> dict[str, RemoteKey]:
        response = (await self._request("GET", "panel/api/clients/list")).json()
        if response.get("success") is not True or not isinstance(response.get("obj"), list):
            raise ValueError("Cannot read client inventory")
        rows = response["obj"]
        ids = Counter(identifier(row.get("uuid")) for row in rows)
        names = Counter(row.get("email") for row in rows)
        result = {}
        for row in rows:
            identity = identifier(row.get("uuid"))
            email = row.get("email")
            inbounds = row.get("inboundIds") or []
            if (
                not identity
                or ids[identity] != 1
                or not email
                or names[email] != 1
                or len(inbounds) != 1
                or type(inbounds[0]) is not int
                or type(row.get("enable")) is not bool
                or type(row.get("totalGB")) is not int
                or row["totalGB"] < 0
                or type(row.get("expiryTime")) is not int
            ):
                continue
            traffic = row.get("traffic") or {}
            if traffic.get("email", email) != email:
                continue
            result[identity] = RemoteKey(
                identity,
                email,
                inbounds[0],
                row["enable"],
                row["expiryTime"],
                row["totalGB"],
                int(row.get("tgId") or 0),
                traffic,
            )
        return result

    async def import_link(self, remote: RemoteKey):
        if remote.email in {".", ".."} or "/" in remote.email:
            raise ValueError("Unsupported client name")
        data = (await self._request("GET", "panel/api/clients/links/" + quote(remote.email, safe=""))).json()
        links = data.get("obj")
        if data.get("success") is not True or not isinstance(links, list) or len(links) != 1:
            raise ValueError("No unique link")
        if uri_identity(links[0]) != remote.identity or len(links[0].splitlines()) != 1:
            raise ValueError("Client identity mismatch")
        return links[0]

    async def update_keys(self, clients: list[RemoteKey], *, enabled=None, expiry=None, limit=None):
        # Only use the partial update contract. Never substitute a replacement client
        # or infer ownership from a panel email alone.
        changes = {}
        if enabled is not None:
            changes["enable"] = enabled
        if expiry is not None:
            changes["expiryTime"] = millis(expiry)
        if limit is not None:
            changes["totalGB"] = limit
        for remote in clients:
            params = {"email": remote.email}
            obj = (await self._request("GET", "panel/api/clients/get", params=params)).json()
            data = obj.get("obj") or {}
            client = data.get("client") or {}
            if (
                obj.get("success") is not True
                or data.get("inboundIds") != [remote.inbound]
                or identifier(client.get("uuid")) != remote.identity
                or client.get("email") != remote.email
                or client.get("enable") != remote.enabled
                or client.get("totalGB") != remote.limit
                or client.get("expiryTime") != remote.expiry
            ):
                raise ValueError("Panel client changed")
            result = (await self._request("POST", "panel/api/clients/update", params=params, json=changes)).json()
            if result.get("success") is not True:
                raise ValueError("Panel update refused")
        refreshed = await self.key_clients()
        for old in clients:
            new = refreshed[old.identity]
            if (
                new.email != old.email
                or new.inbound != old.inbound
                or new.enabled != changes.get("enable", old.enabled)
                or new.expiry != changes.get("expiryTime", old.expiry)
                or new.limit != changes.get("totalGB", old.limit)
            ):
                raise ValueError("Panel update not verified")
