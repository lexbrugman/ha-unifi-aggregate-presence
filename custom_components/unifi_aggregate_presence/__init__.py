from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import entity_registry as er

from .coordinator import UnifiAggregateConfigEntry, UnifiAggregateCoordinator
from .settings import Settings, SettingsError

PLATFORMS = [Platform.DEVICE_TRACKER, Platform.SENSOR]


async def async_migrate_entry(hass: HomeAssistant, entry: UnifiAggregateConfigEntry) -> bool:
    if entry.minor_version < 2:
        # Before multiple trackers were possible, the tracker had a fixed unique id
        await er.async_migrate_entries(
            hass,
            entry.entry_id,
            lambda entity: (
                {"new_unique_id": entry.entry_id}
                if entity.unique_id == "unifi-aggregate-anyone"
                else None
            ),
        )

    if entry.minor_version < 3:
        # Settings changed after setup used to be stored separately, as options
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, **entry.options}, options={}, minor_version=3
        )

    return True


async def async_setup_entry(hass: HomeAssistant, entry: UnifiAggregateConfigEntry) -> bool:
    try:
        settings = Settings.parse(entry.data)
    except SettingsError as err:
        raise ConfigEntryError(f"Invalid configuration: {err}") from err

    coordinator = UnifiAggregateCoordinator(hass, entry, settings)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: UnifiAggregateConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
