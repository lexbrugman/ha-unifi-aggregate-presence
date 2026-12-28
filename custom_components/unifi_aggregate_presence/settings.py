import ipaddress
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.const import (
    CONF_API_KEY,
    CONF_HOST,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
)

from .const import (
    CONF_FIXED_HOSTS,
    CONF_HOME_SUBNET,
    CONF_SITE_ID,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VERIFY_SSL,
)
from .presence import ClientFilter, FixedHosts


class SettingsError(ValueError):
    """Stored or submitted settings are invalid; errors maps each field to a translation key."""

    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__(", ".join(f"{field}: {key}" for field, key in errors.items()))
        self.errors = errors


@dataclass(frozen=True, slots=True)
class Settings:
    """Validated, typed form of a config entry's data."""

    name: str | None
    host: str
    api_key: str
    site_id: str
    verify_ssl: bool
    scan_interval: timedelta
    client_filter: ClientFilter

    @classmethod
    def parse(cls, config: Mapping[str, Any]) -> "Settings":
        """Build settings from stored config, raising SettingsError for every invalid field."""
        errors: dict[str, str] = {}

        try:
            home_subnet = ipaddress.ip_network(str(config.get(CONF_HOME_SUBNET)).strip(), strict=False)
        except ValueError:
            errors[CONF_HOME_SUBNET] = "invalid_subnet"

        try:
            fixed_hosts = FixedHosts.parse(config.get(CONF_FIXED_HOSTS, []))
        except re.error:
            errors[CONF_FIXED_HOSTS] = "invalid_regex"

        if errors:
            raise SettingsError(errors)

        return cls(
            name=config.get(CONF_NAME),
            host=config[CONF_HOST],
            api_key=config[CONF_API_KEY],
            site_id=config[CONF_SITE_ID],
            verify_ssl=config.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
            scan_interval=timedelta(seconds=config.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
            client_filter=ClientFilter(home_subnet=home_subnet, fixed_hosts=fixed_hosts),
        )
