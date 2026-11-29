from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError

from .coordinator import UnifiAggregateConfigEntry, UnifiAggregateCoordinator
from .settings import Settings, SettingsError

PLATFORMS = [Platform.DEVICE_TRACKER]


async def async_setup_entry(hass: HomeAssistant, entry: UnifiAggregateConfigEntry) -> bool:
    try:
        settings = Settings.parse({**entry.data, **entry.options})
    except SettingsError as err:
        raise ConfigEntryError(f"Invalid configuration: {err}") from err

    coordinator = UnifiAggregateCoordinator(hass, entry, settings)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: UnifiAggregateConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
