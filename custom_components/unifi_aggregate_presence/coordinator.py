import logging
from dataclasses import replace
from datetime import datetime

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .presence import Presence
from .settings import Settings
from .unifi import UnifiAuthError, UnifiClient, UnifiError

_LOGGER = logging.getLogger(__name__)

type UnifiAggregateConfigEntry = ConfigEntry[UnifiAggregateCoordinator]


def create_client(hass: HomeAssistant, settings: Settings) -> UnifiClient:
    return UnifiClient(
        async_get_clientsession(hass, verify_ssl=settings.verify_ssl),
        settings.host,
        settings.api_key,
        settings.site_id,
    )


class UnifiAggregateCoordinator(DataUpdateCoordinator[Presence]):
    """Polls UniFi and tracks presence across polls."""

    config_entry: UnifiAggregateConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: UnifiAggregateConfigEntry, settings: Settings
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=settings.scan_interval,
        )
        self.settings = settings
        self._client = create_client(hass, settings)

    async def _async_update_data(self) -> Presence:
        try:
            clients = await self._client.get_wireless_clients()
        except UnifiAuthError as err:
            # ConfigEntryAuthFailed would stop polling, also when the rejection is temporary
            self.config_entry.async_start_reauth(self.hass)
            raise UpdateFailed(str(err)) from err
        except UnifiError as err:
            raise UpdateFailed(f"UniFi controller update failed: {err}") from err

        # The API key works, so withdraw any earlier request for a new one
        for flow in self.config_entry.async_get_active_flows(self.hass, {SOURCE_REAUTH}):
            self.hass.config_entries.flow.async_abort(flow["flow_id"])

        client_filter = self.settings.client_filter
        return Presence(
            online_hosts=tuple(client.name for client in clients if client_filter.counts(client)),
            polled_at=dt_util.utcnow(),
            seen_before=self.data.last_seen if self.data else None,
        )

    def restore_last_seen(self, last_seen: datetime | None) -> None:
        """Continue from before a restart; has no effect if anyone is online already."""
        self.data = replace(self.data, seen_before=last_seen)
