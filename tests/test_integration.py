import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_STATE_CHANGED, STATE_HOME, STATE_NOT_HOME, STATE_UNAVAILABLE
from homeassistant.core import State
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    mock_restore_cache_with_extra_data,
)

from custom_components.unifi_aggregate_presence.const import (
    AWAY_GRACE_TIME,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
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


async def _setup(hass, clients):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG, title="Anyone", minor_version=3)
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
    assert state.attributes["in_zones"] == ["zone.home"]
    assert state.attributes["source_type"] == "router"
    assert "deprecated" not in caplog.text.lower()


async def test_only_fixed_hosts_is_not_home(hass):
    await _setup(hass, [NAS, SHELLY, GUEST])
    state = hass.states.get(ENTITY)
    assert state.state == STATE_NOT_HOME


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
    last_seen = dt_util.utcnow()
    state = hass.states.get(ENTITY)
    assert state.state == STATE_HOME
    assert "last_seen" not in state.attributes

    # Still home on the last poll within the grace period
    poll_interval = timedelta(seconds=CONFIG["scan_interval"] + 1)
    await _poll(hass, freezer, [], polls=AWAY_GRACE_TIME // poll_interval)
    assert hass.states.get(ENTITY).state == STATE_HOME

    # The first poll past the grace period flips to not_home
    await _poll(hass, freezer, [])
    state = hass.states.get(ENTITY)
    assert state.state == STATE_NOT_HOME
    assert state.attributes["last_seen"] == last_seen


async def test_update_failure_marks_unavailable(hass, freezer, caplog):
    await _setup(hass, [PHONE])
    with patch(PATCH, AsyncMock(side_effect=UnifiConnectionError("boom"))):
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == STATE_UNAVAILABLE
    # Names the tracker, so it is clear which server failed
    assert "unifi_aggregate_presence Anyone" in caplog.text


async def test_polls_without_news_do_not_update_entities(hass, freezer):
    await _setup(hass, [PHONE])
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)
    await _poll(hass, freezer, [PHONE], polls=3)
    assert not changes

    await _poll(hass, freezer, [], polls=10)
    changes.clear()
    await _poll(hass, freezer, [], polls=3)
    assert not changes


async def _restart(hass, clients, last_seen):
    """Set up as after a restart, with last_seen stored as it would be on disk."""
    mock_restore_cache_with_extra_data(
        hass, [(State(ENTITY, STATE_HOME), {"last_seen": last_seen and last_seen.isoformat()})]
    )
    await _setup(hass, clients)
    return hass.states.get(ENTITY)


async def test_restart_within_grace_period_stays_home(hass, freezer):
    states = async_capture_events(hass, EVENT_STATE_CHANGED)
    seen = dt_util.utcnow() - AWAY_GRACE_TIME + timedelta(seconds=30)
    assert (await _restart(hass, [], seen)).state == STATE_HOME
    # Never away in between
    assert STATE_NOT_HOME not in [event.data["new_state"].state for event in states]

    await _poll(hass, freezer, [])
    assert hass.states.get(ENTITY).state == STATE_NOT_HOME


@pytest.mark.parametrize("last_seen", [None, dt_util.utc_from_timestamp(0)])
async def test_restart_after_grace_period_is_away(hass, last_seen):
    state = await _restart(hass, [], last_seen)
    assert state.state == STATE_NOT_HOME
    assert state.attributes.get("last_seen") == last_seen


async def test_reload_within_grace_period_stays_home(hass):
    entry, _ = await _setup(hass, [PHONE])
    with patch(PATCH, AsyncMock(return_value=[])):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == STATE_HOME


async def test_rejected_key_asks_for_a_new_one(hass, freezer):
    entry, _ = await _setup(hass, [PHONE])
    with patch(PATCH, AsyncMock(side_effect=UnifiAuthError("401"))):
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == STATE_UNAVAILABLE

    (flow,) = hass.config_entries.flow.async_progress()
    form = await hass.config_entries.flow.async_configure(flow["flow_id"])
    assert form["errors"] == {"base": "invalid_auth"}

    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {**CONFIG, "api_key": "new"}
        )
        await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data == {**CONFIG, "api_key": "new"}
    assert hass.states.get(ENTITY).state == STATE_HOME


async def test_recovers_when_rejected_key_is_accepted_again(hass, freezer):
    await _setup(hass, [PHONE])
    with patch(PATCH, AsyncMock(side_effect=UnifiAuthError("401"))):
        for _ in range(2):
            freezer.tick(timedelta(seconds=61))
            async_fire_time_changed(hass)
            await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == STATE_UNAVAILABLE
    assert len(hass.config_entries.flow.async_progress()) == 1

    await _poll(hass, freezer, [PHONE])
    assert hass.states.get(ENTITY).state == STATE_HOME
    assert not hass.config_entries.flow.async_progress()


async def test_recovers_when_key_was_rejected_at_startup(hass, freezer):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG, title="Anyone", minor_version=3)
    entry.add_to_hass(hass)
    with patch(PATCH, AsyncMock(side_effect=UnifiAuthError("401"))):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert len(hass.config_entries.flow.async_progress()) == 1

    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert not hass.config_entries.flow.async_progress()


async def test_unique_ids_are_stable(hass):
    """Changing these would orphan the entities and their history."""
    entry, _ = await _setup(hass, [PHONE])
    registry = er.async_get(hass)
    assert registry.async_get(ENTITY).unique_id == entry.entry_id
    assert registry.async_get(COUNT).unique_id == f"{entry.entry_id}-online-device-count"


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


async def test_config_flow_success(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    with patch(PATCH, AsyncMock(return_value=[])):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], CONFIG)
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["fixed_hosts"] == ["nas", "re:^shelly.*"]


@pytest.mark.parametrize(
    ("overrides", "side_effect", "errors"),
    [
        ({"home_subnet": "bad"}, None, {"home_subnet": "invalid_subnet"}),
        ({"fixed_hosts": ["re:("]}, None, {"fixed_hosts": "invalid_regex"}),
        ({}, UnifiAuthError("401"), {"base": "invalid_auth"}),
        ({}, UnifiConnectionError("x"), {"base": "cannot_connect"}),
        ({}, UnifiSiteNotFoundError("x"), {"site_id": "invalid_site"}),
        ({}, RuntimeError("x"), {"base": "unknown"}),
    ],
)
async def test_config_flow_errors(hass, overrides, side_effect, errors):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(PATCH, AsyncMock(return_value=[], side_effect=side_effect)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {**CONFIG, **overrides})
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
            result["flow_id"], {**CONFIG, "name": "Kids", "fixed_hosts": ["phone"]}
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

    assert entry.minor_version == 3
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
        result = await hass.config_entries.flow.async_configure(result["flow_id"], CONFIG)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def _reconfigure(hass, entry, **changes):
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }
    assert suggested == entry.data

    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**entry.data, **changes}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.state is ConfigEntryState.LOADED


async def test_reconfigure_applies_new_settings(hass):
    entry, _ = await _setup(hass, [PHONE])
    hass.config_entries.async_update_entry(entry, title="Renamed in the UI")

    await _reconfigure(hass, entry, fixed_hosts=["phone"])
    assert entry.data["fixed_hosts"] == ["phone"]
    assert entry.title == "Renamed in the UI"
    # Phone is now a fixed host, so it no longer counts
    assert hass.states.get(COUNT).state == "0"


async def test_fixed_hosts_are_saved_alphabetically(hass):
    entry, _ = await _setup(hass, [PHONE])
    await _reconfigure(hass, entry, fixed_hosts=["TV", "re:^shelly.*", "nas", "re:plug-.*", "Alarm"])
    assert entry.data["fixed_hosts"] == ["Alarm", "nas", "re:plug-.*", "re:^shelly.*", "TV"]


async def test_reconfigure_can_rename_tracker(hass):
    entry, _ = await _setup(hass, [PHONE])
    await _reconfigure(hass, entry, name="Family")
    assert entry.title == "Family"
    assert hass.states.get(ENTITY).name == "Family"


async def test_migration_merges_options_into_data(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=CONFIG,
        options={**CONFIG, "fixed_hosts": ["phone"]},
        version=1,
        minor_version=2,
    )
    entry.add_to_hass(hass)
    with patch(PATCH, AsyncMock(return_value=[PHONE])):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.minor_version == 3
    assert entry.data == {**CONFIG, "fixed_hosts": ["phone"]}
    assert not entry.options
    assert hass.states.get(ENTITY).state == STATE_NOT_HOME


async def test_unload(hass):
    entry, _ = await _setup(hass, [PHONE])
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_translations_cover_schema():
    base = Path(__file__).parent.parent / "custom_components/unifi_aggregate_presence"
    strings = json.loads((base / "strings.json").read_text())
    assert strings == json.loads((base / "translations/en.json").read_text())
    for key in CONFIG:
        assert key in strings["config"]["step"]["user"]["data"]


async def test_config_flow_requires_name(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with pytest.raises(InvalidData) as exc:
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {key: value for key, value in CONFIG.items() if key != "name"}
        )
    assert "name" in exc.value.schema_errors


@pytest.mark.parametrize("scan_interval", [MIN_SCAN_INTERVAL - 1, MAX_SCAN_INTERVAL + 1])
async def test_config_flow_rejects_scan_interval_out_of_range(hass, scan_interval):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with pytest.raises(InvalidData) as exc, patch(PATCH, AsyncMock(return_value=[])):
        await hass.config_entries.flow.async_configure(result["flow_id"], {**CONFIG, "scan_interval": scan_interval})
    assert "scan_interval" in exc.value.schema_errors
