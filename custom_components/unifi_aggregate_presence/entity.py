from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import UnifiAggregateCoordinator


class UnifiAggregateEntity(CoordinatorEntity[UnifiAggregateCoordinator]):
    """Base for the entities of one tracker, which share a device named after it."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:wifi-marker"

    def __init__(self, coordinator: UnifiAggregateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
            name=coordinator.settings.name,
            entry_type=DeviceEntryType.SERVICE,
        )
