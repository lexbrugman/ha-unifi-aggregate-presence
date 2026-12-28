from http import HTTPStatus
from unittest.mock import patch

import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.unifi_aggregate_presence import unifi
from custom_components.unifi_aggregate_presence.unifi import (
    UnifiAuthError,
    UnifiClient,
    UnifiConnectionError,
    UnifiSiteNotFoundError,
    WirelessClient,
)

BASE = "https://unifi.local/proxy/network/integration/v1"
SITE_UUID = "1b2c-uuid"


def _page(items, offset, total):
    return {"offset": offset, "limit": 2, "count": len(items), "totalCount": total, "data": items}


@pytest.fixture
async def client(hass, aioclient_mock):
    return UnifiClient(async_get_clientsession(hass), "unifi.local", "key", "default")


@pytest.fixture
def sites(aioclient_mock):
    aioclient_mock.get(
        f"{BASE}/sites",
        json=_page([{"id": "other", "internalReference": "x"}, {"id": SITE_UUID, "internalReference": "default"}], 0, 2),
    )


async def test_wireless_clients_are_mapped_and_paginated(client, sites, aioclient_mock, monkeypatch):
    monkeypatch.setattr(unifi, "PAGE_LIMIT", 2)
    clients = [
        {"type": "WIRELESS", "name": "Phone", "ipAddress": "192.168.1.20"},
        {"type": "WIRED", "name": "Desktop", "ipAddress": "192.168.1.10"},
        {"type": "WIRELESS", "ipAddress": "192.168.1.30"},
    ]
    url = f"{BASE}/sites/{SITE_UUID}/clients"
    aioclient_mock.get(url, params={"offset": 0, "limit": 2}, json=_page(clients[:2], 0, 3))
    aioclient_mock.get(url, params={"offset": 2, "limit": 2}, json=_page(clients[2:], 2, 3))

    assert await client.get_wireless_clients() == [
        WirelessClient(name="Phone", ip_address="192.168.1.20"),
        WirelessClient(name="", ip_address="192.168.1.30"),
    ]
    assert all(call[3]["X-API-KEY"] == "key" for call in aioclient_mock.mock_calls)


async def test_site_uuid_is_resolved_once(client, sites, aioclient_mock):
    aioclient_mock.get(f"{BASE}/sites/{SITE_UUID}/clients", json=_page([], 0, 0))

    await client.get_wireless_clients()
    await client.get_wireless_clients()

    site_lookups = [c for c in aioclient_mock.mock_calls if str(c[1]).split("?")[0] == f"{BASE}/sites"]
    assert len(site_lookups) == 1


async def test_site_uuid_can_be_configured_directly(hass, sites, aioclient_mock):
    aioclient_mock.get(f"{BASE}/sites/{SITE_UUID}/clients", json=_page([], 0, 0))
    client = UnifiClient(async_get_clientsession(hass), "unifi.local", "key", SITE_UUID)
    assert await client.get_wireless_clients() == []


async def test_unknown_site(hass, sites):
    client = UnifiClient(async_get_clientsession(hass), "unifi.local", "key", "nope")
    with pytest.raises(UnifiSiteNotFoundError):
        await client.get_wireless_clients()


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (HTTPStatus.UNAUTHORIZED, UnifiAuthError),
        (HTTPStatus.FORBIDDEN, UnifiAuthError),
        (HTTPStatus.NOT_FOUND, UnifiConnectionError),
        (HTTPStatus.INTERNAL_SERVER_ERROR, UnifiConnectionError),
    ],
)
async def test_http_errors(client, aioclient_mock, status, error):
    aioclient_mock.get(f"{BASE}/sites", status=status)
    with pytest.raises(error):
        await client.get_wireless_clients()


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"error": "busy"},
        {"data": []},
        {"totalCount": 0},
        {"data": None, "totalCount": 0},
        [],
        _page([], 0, 3),
    ],
)
async def test_incomplete_response_is_an_error(client, sites, aioclient_mock, response):
    aioclient_mock.get(f"{BASE}/sites/{SITE_UUID}/clients", json=response)
    with pytest.raises(UnifiConnectionError):
        await client.get_wireless_clients()


async def test_redirects_are_not_followed(hass, sites, aioclient_mock):
    aioclient_mock.get(f"{BASE}/sites/{SITE_UUID}/clients", json=_page([], 0, 0))
    session = async_get_clientsession(hass)
    with patch.object(session, "get", wraps=session.get) as get:
        await UnifiClient(session, "unifi.local", "key", "default").get_wireless_clients()
    assert get.call_count == 2
    assert all(call.kwargs["allow_redirects"] is False for call in get.call_args_list)


async def test_recreated_site_is_looked_up_again(client, sites, aioclient_mock):
    aioclient_mock.get(f"{BASE}/sites/{SITE_UUID}/clients", json=_page([], 0, 0))
    await client.get_wireless_clients()

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE}/sites/{SITE_UUID}/clients", status=HTTPStatus.NOT_FOUND)
    aioclient_mock.get(f"{BASE}/sites", json=_page([{"id": "new", "internalReference": "default"}], 0, 1))
    aioclient_mock.get(f"{BASE}/sites/new/clients", json=_page([], 0, 0))

    with pytest.raises(UnifiConnectionError):
        await client.get_wireless_clients()
    assert await client.get_wireless_clients() == []


async def test_connection_error(client, aioclient_mock):
    aioclient_mock.get(f"{BASE}/sites", exc=TimeoutError())
    with pytest.raises(UnifiConnectionError):
        await client.get_wireless_clients()


@pytest.mark.parametrize(
    ("record", "name"),
    [
        ({"name": "phone 0a:1b", "macAddress": "02:00:00:00:0a:1b"}, "phone"),
        ({"name": "Plug-AB12 0A:1B", "macAddress": "02:00:00:00:0a:1b"}, "Plug-AB12"),
        ({"name": "kitchen-fan", "macAddress": "02:00:00:00:0a:1b"}, "kitchen-fan"),
        ({"name": "laptop ff:ff", "macAddress": "02:00:00:00:0a:1b"}, "laptop ff:ff"),
        ({"name": "tablet 0a:1b"}, "tablet 0a:1b"),
        ({"macAddress": "02:00:00:00:0a:1b"}, ""),
    ],
)
async def test_hostname_mac_suffix_is_stripped(client, sites, aioclient_mock, record, name):
    aioclient_mock.get(
        f"{BASE}/sites/{SITE_UUID}/clients",
        json=_page([{"type": "WIRELESS", "ipAddress": "192.168.1.20", **record}], 0, 1),
    )
    assert await client.get_wireless_clients() == [WirelessClient(name=name, ip_address="192.168.1.20")]
