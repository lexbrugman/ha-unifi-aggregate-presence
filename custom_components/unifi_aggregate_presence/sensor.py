from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UnifiAggregateConfigEntry, UnifiAggregateCoordinator
from .entity import UnifiAggregateEntity

PARALLEL_UPDATES = 0

# The frontend's green, which it also uses for trackers that are home
ONLINE_COLOR = (76, 175, 80)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: UnifiAggregateConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([OnlineDeviceCountSensor(entry.runtime_data)])


class OnlineDeviceCountSensor(UnifiAggregateEntity, SensorEntity):
    """Number of non-fixed wireless clients online right now."""

    _attr_translation_key = "online_device_count"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "devices"
    _unrecorded_attributes = frozenset({"rgb_color"})

    def __init__(self, coordinator: UnifiAggregateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}-online-device-count"

    @property
    def native_value(self) -> int:
        return len(self.coordinator.data.online_hosts)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Color the icon while devices are online.

        The glance card doesn't color sensors by value, but honors rgb_color on any entity.
        """
        return {"rgb_color": ONLINE_COLOR} if self.native_value else None
