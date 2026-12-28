from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import UnifiAggregateCoordinator


class UnifiAggregateEntity(CoordinatorEntity[UnifiAggregateCoordinator]):
    """Base for the entities of one tracker, which share a device named after it."""

    _attr_has_entity_name = True

    @property
    def device_info(self) -> DeviceInfo:
        entry = self.coordinator.config_entry
        return DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=self.coordinator.settings.name or entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )
