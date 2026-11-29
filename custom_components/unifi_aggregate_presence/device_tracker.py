from time import time
from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.components.zone import ENTITY_ID_HOME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import UnifiAggregateConfigEntry, UnifiAggregateCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: UnifiAggregateConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([UnifiAggregateEntity(entry.runtime_data)])


class UnifiAggregateEntity(CoordinatorEntity[UnifiAggregateCoordinator], TrackerEntity):
    """Home while any non-fixed wireless client was seen within the grace period."""

    _attr_unique_id = "unifi-aggregate-anyone"
    _attr_source_type = SourceType.ROUTER
    _attr_icon = "mdi:map-marker-outline"

    def __init__(self, coordinator: UnifiAggregateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_name = coordinator.settings.name

    @property
    def in_zones(self) -> list[str]:
        return [ENTITY_ID_HOME] if self.coordinator.data.is_home(time()) else []

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        presence = self.coordinator.data
        seconds = presence.seconds_since_last_seen(time())
        return {
            "online_device_count": len(presence.online_hosts),
            "seconds_since_last_seen": None if seconds is None else round(seconds),
        }
