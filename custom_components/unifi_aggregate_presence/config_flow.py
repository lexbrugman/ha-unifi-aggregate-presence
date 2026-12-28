import logging
from collections.abc import Mapping
from typing import Any

import probatio

from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.const import (
    CONF_API_KEY,
    CONF_HOST,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    CONF_VERIFY_SSL,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector

from .const import (
    CONF_FIXED_HOSTS,
    CONF_HOME_SUBNET,
    CONF_SITE_ID,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SITE_ID,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import create_client
from .presence import REGEX_PREFIX
from .settings import Settings, SettingsError
from .unifi import UnifiAuthError, UnifiConnectionError, UnifiSiteNotFoundError

_LOGGER = logging.getLogger(__name__)


async def _async_validate(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, str]:
    """Check the settings and the connection, returning an error per invalid field."""
    try:
        settings = Settings.parse(data)
    except SettingsError as err:
        return err.errors

    try:
        await create_client(hass, settings).get_wireless_clients()
    except UnifiAuthError:
        return {"base": "invalid_auth"}
    except UnifiSiteNotFoundError:
        return {CONF_SITE_ID: "invalid_site"}
    except UnifiConnectionError:
        return {"base": "cannot_connect"}
    except Exception:
        _LOGGER.exception("Unexpected error validating UniFi connection")
        return {"base": "unknown"}

    return {}


DATA_SCHEMA = probatio.Schema({
    probatio.Required(CONF_NAME): str,
    probatio.Required(CONF_HOST): str,
    probatio.Required(CONF_API_KEY): selector.TextSelector(
        selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
    ),
    probatio.Required(CONF_SITE_ID, default=DEFAULT_SITE_ID): str,
    probatio.Required(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): bool,
    probatio.Required(CONF_HOME_SUBNET): str,
    probatio.Optional(CONF_FIXED_HOSTS, default=list): selector.TextSelector(
        selector.TextSelectorConfig(multiple=True)
    ),
    probatio.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): probatio.All(
        selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL,
                max=MAX_SCAN_INTERVAL,
                mode=selector.NumberSelectorMode.SLIDER,
            )
        ),
        probatio.Coerce(int),
    ),
})


def _sort_key(rule: str) -> str:
    """Order fixed hosts by name, whether they are plain names or regexes."""
    return rule.strip().removeprefix(REGEX_PREFIX).removeprefix("^").lower()


class FlowHandler(ConfigFlow, domain=DOMAIN):
    VERSION = 1
    MINOR_VERSION = 3

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add a tracker, or edit the existing one that the flow was started for."""
        entry_id = self.context.get("entry_id")
        entry = self.hass.config_entries.async_get_known_entry(entry_id) if entry_id else None
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input[CONF_FIXED_HOSTS] = sorted(user_input[CONF_FIXED_HOSTS], key=_sort_key)
            errors = await _async_validate(self.hass, user_input)
            if not errors:
                self._async_abort_entries_match(user_input)
                name = user_input[CONF_NAME]
                if entry is None:
                    return self.async_create_entry(title=name, data=user_input)

                renamed = name != entry.data.get(CONF_NAME)
                return self.async_update_reload_and_abort(
                    entry, title=name if renamed else entry.title, data=user_input
                )
        elif self.source == SOURCE_REAUTH:
            errors = {"base": "invalid_auth"}

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                DATA_SCHEMA, user_input or (entry.data if entry else {})
            ),
            errors=errors,
        )

    async_step_reconfigure = async_step_user

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Show the same form when the controller starts rejecting the API key."""
        return await self.async_step_user()
