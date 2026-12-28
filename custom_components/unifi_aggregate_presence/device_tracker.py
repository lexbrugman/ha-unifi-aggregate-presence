from typing import Any

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.components.zone import ENTITY_ID_HOME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoredExtraData, RestoreEntity
from homeassistant.util import dt as dt_util

from .coordinator import UnifiAggregateConfigEntry, UnifiAggregateCoordinator
from .entity import UnifiAggregateEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: UnifiAggregateConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([PresenceTracker(entry.runtime_data)])


class PresenceTracker(UnifiAggregateEntity, TrackerEntity, RestoreEntity):
    """Home while any non-fixed wireless client was seen within the grace period."""

    _attr_name = None
    _attr_source_type = SourceType.ROUTER

    def __init__(self, coordinator: UnifiAggregateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.config_entry.entry_id

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if restored := await self.async_get_last_extra_data():
            last_seen = restored.as_dict()["last_seen"]
            self.coordinator.restore_last_seen(last_seen and dt_util.parse_datetime(last_seen))

    @property
    def extra_restore_state_data(self) -> RestoredExtraData:
        last_seen = self.coordinator.data.last_seen
        return RestoredExtraData({"last_seen": last_seen and last_seen.isoformat()})

    @property
    def force_update(self) -> bool:
        """Don't let every poll count as a change, which trackers do by default."""
        return False

    @property
    def in_zones(self) -> list[str]:
        return [ENTITY_ID_HOME] if self.coordinator.data.is_home else []

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Tell since when nobody is online; while someone is, it would change on every poll."""
        presence = self.coordinator.data
        if presence.online_hosts or presence.last_seen is None:
            return None
        return {"last_seen": presence.last_seen}
