import logging
from typing import Any

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
    DEVICE_DEFAULT_NAME,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_API_KEY,
    CONF_FIXED_HOSTS,
    CONF_HOME_SUBNET,
    CONF_SITE_ID,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
)
from .coordinator import create_client
from .settings import Settings, SettingsError
from .unifi import UnifiAuthError, UnifiConnectionError, UnifiSiteNotFoundError

_LOGGER = logging.getLogger(__name__)


def _split_fixed_hosts(raw_hosts: str) -> list[str]:
    return [host.strip() for host in raw_hosts.splitlines() if host.strip()]


async def _async_validate_input(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Normalize and validate user input, returning (data, errors)."""
    data = {
        **user_input,
        CONF_FIXED_HOSTS: _split_fixed_hosts(user_input.get(CONF_FIXED_HOSTS, "")),
    }
    errors: dict[str, str] = {}

    try:
        settings = Settings.parse(data)
    except SettingsError as err:
        return data, err.errors

    try:
        await create_client(hass, settings).get_wireless_clients()
    except UnifiAuthError:
        errors["base"] = "invalid_auth"
    except UnifiSiteNotFoundError:
        errors[CONF_SITE_ID] = "invalid_site"
    except UnifiConnectionError:
        errors["base"] = "cannot_connect"
    except Exception:
        _LOGGER.exception("Unexpected error validating UniFi connection")
        errors["base"] = "unknown"

    return data, errors


DATA_SCHEMA = probatio.Schema({
    probatio.Optional(CONF_NAME, default=DEVICE_DEFAULT_NAME): str,
    probatio.Required(CONF_HOST): str,
    probatio.Required(CONF_API_KEY): selector.TextSelector(
        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
    ),
    probatio.Required(CONF_SITE_ID, default="default"): str,
    probatio.Required(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): bool,
    probatio.Required(CONF_HOME_SUBNET): str,
    probatio.Optional(CONF_FIXED_HOSTS, default=""): selector.TextSelector(
        selector.TextSelectorConfig(multiline=True)
    ),
    probatio.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): probatio.All(
        probatio.Coerce(int), probatio.Range(min=10)
    ),
})


CONNECTION_FIELDS = (CONF_HOST, CONF_API_KEY, CONF_SITE_ID, CONF_VERIFY_SSL)


def _form_values(config: dict[str, Any]) -> dict[str, Any]:
    """Convert stored config into the values the form fields display."""
    return {**config, CONF_FIXED_HOSTS: "\n".join(config.get(CONF_FIXED_HOSTS, []))}


class FlowHandler(ConfigFlow, domain=DOMAIN):
    VERSION = 1
    MINOR_VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "OptionsFlowHandler":
        return OptionsFlowHandler()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            data, errors = await _async_validate_input(self.hass, user_input)
            if not errors:
                return self.async_create_entry(title=data[CONF_NAME], data=data)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                DATA_SCHEMA, user_input or self._known_connection()
            ),
            errors=errors,
        )

    def _known_connection(self) -> dict[str, Any]:
        """Connection details of an existing tracker, so adding another needs no retyping."""
        for entry in self._async_current_entries():
            config = {**entry.data, **entry.options}
            return {key: config[key] for key in CONNECTION_FIELDS if key in config}
        return {}


class OptionsFlowHandler(OptionsFlowWithReload):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            data, errors = await _async_validate_input(self.hass, user_input)
            if not errors:
                return self.async_create_entry(title="", data=data)

        current_config = {**self.config_entry.data, **self.config_entry.options}

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                DATA_SCHEMA, user_input or _form_values(current_config)
            ),
            errors=errors,
        )
