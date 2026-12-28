from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_HOME, STATE_NOT_HOME, STATE_UNAVAILABLE
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.unifi_aggregate_presence.const import AWAY_GRACE_TIME, DOMAIN
from custom_components.unifi_aggregate_presence.unifi import (
    UnifiAuthError,
    UnifiConnectionError,
    UnifiSiteNotFoundError,
    WirelessClient,
)

PATCH = "custom_components.unifi_aggregate_presence.unifi.UnifiClient.get_wireless_clients"
ENTITY = "device_tracker.anyone"
COUNT = "sensor.anyone_online_device_count"

CONFIG = {
    "name": "Anyone",
    "host": "unifi.local",
    "api_key": "key",
    "site_id": "default",
    "verify_ssl": True,
    "home_subnet": "192.168.1.0/24",
    "fixed_hosts": ["nas", "re:^shelly.*"],
    "scan_interval": 60,
}

PHONE = WirelessClient(name="Phone", ip_address="192.168.1.20")
NAS = WirelessClient(name="NAS", ip_address="192.168.1.2")
SHELLY = WirelessClient(name="shelly-plug-1", ip_address="192.168.1.3")
GUEST = WirelessClient(name="Guest", ip_address="10.0.0.5")
NO_NAME = WirelessClient(name="", ip_address="192.168.1.30")


async def _setup(hass, clients, options=None):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG, options=options or {}, title="Anyone")
    entry.add_to_hass(hass)
    mock = AsyncMock(return_value=clients)
    with patch(PATCH, mock):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry, mock


async def test_home_with_filtering(hass, caplog):
    entry, _ = await _setup(hass, [PHONE, NAS, SHELLY, GUEST, NO_NAME])
    assert entry.state is ConfigEntryState.LOADED

    state = hass.states.get(ENTITY)
    assert state.state == STATE_HOME
    assert state.attributes["online_device_count"] == 1
    assert state.attributes["in_zones"] == ["zone.home"]
    assert state.attributes["source_type"] == "router"
    assert "deprecated" not in caplog.text.lower()


async def test_only_fixed_hosts_is_not_home(hass):
    await _setup(hass, [NAS, SHELLY, GUEST])
    state = hass.states.get(ENTITY)
    assert state.state == STATE_NOT_HOME
    assert state.attributes["online_device_count"] == 0


async def _poll(hass, freezer, clients, polls=1):
    with patch(PATCH, AsyncMock(return_value=clients)):
        for _ in range(polls):
            freezer.tick(timedelta(seconds=CONFIG["scan_interval"] + 1))
            async_fire_time_changed(hass)
            await hass.async_block_till_done()


async def test_arrival_and_departure_grace(hass, freezer):
    await _setup(hass, [])
    assert hass.states.get(ENTITY).state == STATE_NOT_HOME

    # Arrival shows up on the same poll
    await _poll(hass, freezer, [PHONE])
    assert hass.states.get(ENTITY).state == STATE_HOME

    # Still home on the last poll within the grace period
    poll_interval = CONFIG["scan_interval"] + 1
    await _poll(hass, freezer, [], polls=AWAY_GRACE_TIME // poll_interval)
    assert hass.states.get(ENTITY).state == STATE_HOME

    # The first poll past the grace period flips to not_home
    await _poll(hass, freezer, [])
    state = hass.states.get(ENTITY)
    assert state.state == STATE_NOT_HOME
    assert state.attributes["seconds_since_last_seen"] > AWAY_GRACE_TIME


async def test_update_failure_marks_unavailable(hass, freezer, caplog):
    await _setup(hass, [PHONE])
    with patch(PATCH, AsyncMock(side_effect=UnifiConnectionError("boom"))):
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == STATE_UNAVAILABLE
    # Names the tracker, so it is clear which server failed
    assert "unifi_aggregate_presence Anyone" in caplog.text


async def test_setup_retry_when_unreachable(hass):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    with patch(PATCH, AsyncMock(side_effect=UnifiConnectionError("down"))):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_invalid_stored_subnet_is_setup_error(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={**CONFIG, "home_subnet": "nope"})
    entry.add_to_hass(hass)
    with patch(PATCH, AsyncMock(return_value=[])):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR


def _form_input(**overrides):
    data = {**CONFIG, "fixed_hosts": "nas\nre:^shelly.*", **overrides}
    return data


async def test_config_flow_success(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch(PATCH, AsyncMock(return_value=[])):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], _form_input())
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["fixed_hosts"] == ["nas", "re:^shelly.*"]


@pytest.mark.parametrize(
    ("overrides", "side_effect", "errors"),
    [
        ({"home_subnet": "bad"}, None, {"home_subnet": "invalid_subnet"}),
        ({"fixed_hosts": "re:("}, None, {"fixed_hosts": "invalid_regex"}),
        ({}, UnifiAuthError("401"), {"base": "invalid_auth"}),
        ({}, UnifiConnectionError("x"), {"base": "cannot_connect"}),
        ({}, UnifiSiteNotFoundError("x"), {"site_id": "invalid_site"}),
        ({}, RuntimeError("x"), {"base": "unknown"}),
    ],
)
async def test_config_flow_errors(hass, overrides, side_effect, errors):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(PATCH, AsyncMock(return_value=[], side_effect=side_effect)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], _form_input(**overrides))
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors


async def test_count_sensor(hass, freezer):
    await _setup(hass, [PHONE, NAS])
    state = hass.states.get(COUNT)
    assert state.state == "1"
    assert state.attributes["unit_of_measurement"] == "devices"
    assert state.attributes["state_class"] == "measurement"
    assert state.attributes["rgb_color"] == (76, 175, 80)

    # Drops to 0 right away, while the tracker is still within its grace period
    await _poll(hass, freezer, [NAS])
    state = hass.states.get(COUNT)
    assert state.state == "0"
    assert "rgb_color" not in state.attributes
    assert hass.states.get(ENTITY).state == STATE_HOME


async def test_multiple_trackers(hass):
    await _setup(hass, [PHONE])

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], _form_input(name="Kids", fixed_hosts="phone")
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY

    assert hass.states.get(ENTITY).state == STATE_HOME
    assert hass.states.get(COUNT).state == "1"
    assert hass.states.get("device_tracker.kids").state == STATE_NOT_HOME
    assert hass.states.get("sensor.kids_online_device_count").state == "0"

    devices = dr.async_get(hass).devices
    assert {device.name for device in devices} == {"Anyone", "Kids"}


async def test_migration_keeps_existing_tracker(hass):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG, version=1, minor_version=1)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "device_tracker",
        DOMAIN,
        "unifi-aggregate-anyone",
        suggested_object_id="renamed_by_user",
        config_entry=entry,
    )
    registry.async_update_entity("device_tracker.renamed_by_user", name="Our phones", icon="mdi:home")

    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.minor_version == 2
    assert hass.states.get("device_tracker.renamed_by_user").state == STATE_HOME
    trackers = [e for e in registry.entities.values() if e.domain == "device_tracker"]
    assert [(e.entity_id, e.unique_id) for e in trackers] == [
        ("device_tracker.renamed_by_user", entry.entry_id)
    ]
    assert (trackers[0].name, trackers[0].icon) == ("Our phones", "mdi:home")


async def test_identical_tracker_is_rejected(hass):
    await _setup(hass, [PHONE])
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], _form_input())
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_renaming_tracker_updates_entry_title(hass):
    entry, _ = await _setup(hass, [PHONE])
    result = await hass.config_entries.options.async_init(entry.entry_id)
    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        await hass.config_entries.options.async_configure(result["flow_id"], _form_input(name="Family"))
        await hass.async_block_till_done()
    assert entry.title == "Family"
    assert hass.states.get(ENTITY).name == "Family"


async def test_options_flow_reloads(hass, caplog):
    entry, _ = await _setup(hass, [PHONE])
    assert hass.states.get(ENTITY).state == STATE_HOME

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }
    assert suggested == _form_input()

    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], _form_input(fixed_hosts="nas\nre:^shelly.*\nphone")
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.state is ConfigEntryState.LOADED
    # Reloaded with the new rule: Phone is now a fixed host
    assert hass.states.get(ENTITY).state == STATE_NOT_HOME
    assert "update listener" not in caplog.text.lower()


async def test_unload(hass):
    entry, _ = await _setup(hass, [PHONE])
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_translations_cover_schema():
    import json
    from pathlib import Path

    base = Path(__file__).parent.parent / "custom_components/unifi_aggregate_presence"
    strings = json.loads((base / "strings.json").read_text())
    assert strings == json.loads((base / "translations/en.json").read_text())
    for key in CONFIG:
        assert key in strings["config"]["step"]["user"]["data"]
        assert key in strings["options"]["step"]["init"]["data"]


async def test_config_flow_rejects_short_scan_interval(hass):
    from homeassistant.data_entry_flow import InvalidData

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with pytest.raises(InvalidData) as exc, patch(PATCH, AsyncMock(return_value=[])):
        await hass.config_entries.flow.async_configure(result["flow_id"], _form_input(scan_interval=5))
    assert "scan_interval" in exc.value.schema_errors
