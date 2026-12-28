import logging

from homeassistant.config_entries import ConfigEntry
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
from .unifi import UnifiClient, UnifiError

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
        except UnifiError as err:
            raise UpdateFailed(f"UniFi controller update failed: {err}") from err

        client_filter = self.settings.client_filter
        online_hosts = [client.name for client in clients if client_filter.counts(client)]

        return (self.data or Presence()).observe(online_hosts, now=dt_util.utcnow())
