from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

import aiohttp

DEFAULT_TIMEOUT = aiohttp.ClientTimeout(total=8)
PAGE_LIMIT = 200


class UnifiError(Exception):
    """Base error for UniFi API failures."""


class UnifiConnectionError(UnifiError):
    """The controller could not be reached or returned an unexpected response."""


class UnifiAuthError(UnifiError):
    """The controller rejected the API key."""


class UnifiSiteNotFoundError(UnifiError):
    """No site matches the configured site id."""


@dataclass(frozen=True, slots=True)
class WirelessClient:
    """A connected wireless client.

    The name is the alias when one is set in UniFi, otherwise the hostname.
    """

    name: str
    ip_address: str | None


def _client_name(client: dict[str, Any]) -> str:
    """Return the client's alias, or its hostname when no alias is set.

    Without an alias the API reports "<hostname> <last two MAC octets>", e.g.
    "lex-iphone cd:4a"; that suffix is stripped so names match the hostname.
    """
    name = client.get("name") or ""
    mac_suffix = " " + (client.get("macAddress") or "")[-5:].lower()

    if len(mac_suffix) == 6 and name.lower().endswith(mac_suffix):
        return name[: -len(mac_suffix)]

    return name


class UnifiClient:
    """Client for the UniFi Network Integration API."""

    def __init__(self, session: aiohttp.ClientSession, host: str, api_key: str, site_id: str):
        self._session = session
        self._base_url = f"https://{host}/proxy/network/integration/v1"
        self._api_key = api_key
        self._site_ref = site_id
        self._site_uuid: str | None = None

    async def get_wireless_clients(self) -> list[WirelessClient]:
        site_uuid = await self._async_get_site_uuid()
        return [
            WirelessClient(name=_client_name(client), ip_address=client.get("ipAddress"))
            for client in await self._async_get_paginated(f"/sites/{site_uuid}/clients")
            if client.get("type") == "WIRELESS"
        ]

    async def _async_get_site_uuid(self) -> str:
        """Resolve the configured site (internal reference like "default", or a UUID) to its UUID."""
        if self._site_uuid is None:
            for site in await self._async_get_paginated("/sites"):
                if self._site_ref in (site.get("internalReference"), site.get("id")):
                    self._site_uuid = site["id"]
                    break
            else:
                raise UnifiSiteNotFoundError(f"No site found matching '{self._site_ref}'")

        return self._site_uuid

    async def _async_get_paginated(self, path: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        offset = 0

        while True:
            page = await self._async_get(path, {"offset": offset, "limit": PAGE_LIMIT})
            try:
                data, total = page["data"], page["totalCount"]
                items.extend(data)
            except (KeyError, TypeError) as err:
                raise UnifiConnectionError(f"Unexpected response from {path}") from err

            offset += len(data)
            if offset >= total:
                return items
            if not data:
                raise UnifiConnectionError(f"{path} returned {offset} of {total} items")

    async def _async_get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {"X-API-KEY": self._api_key, "Accept": "application/json"}

        try:
            async with self._session.get(
                self._base_url + path,
                headers=headers,
                params=params,
                timeout=DEFAULT_TIMEOUT,
                allow_redirects=False,  # would send the API key along to another server
            ) as resp:
                if resp.status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                    raise UnifiAuthError(f"API key rejected (HTTP {resp.status})")

                if resp.status == HTTPStatus.NOT_FOUND:
                    self._site_uuid = None  # the site may have been recreated; look it up again
                    raise UnifiConnectionError(
                        f"{path} not found; the site was removed, or UniFi Network is older than 9.0"
                    )

                resp.raise_for_status()
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise UnifiConnectionError(str(err) or type(err).__name__) from err
