from datetime import timedelta
import ipaddress

import pytest

from custom_components.unifi_aggregate_presence.settings import Settings, SettingsError

CONFIG = {
    "name": "Anyone",
    "host": "unifi.local",
    "api_key": "key",
    "site_id": "default",
    "verify_ssl": False,
    "home_subnet": " 192.168.1.5/24 ",
    "fixed_hosts": ["nas", "re:^shelly.*"],
    "scan_interval": 30,
}


def test_parse():
    settings = Settings.parse(CONFIG)
    assert settings.host == "unifi.local"
    assert settings.verify_ssl is False
    assert settings.scan_interval == timedelta(seconds=30)
    assert settings.client_filter.home_subnet == ipaddress.ip_network("192.168.1.0/24")
    assert settings.client_filter.fixed_hosts.matches("NAS")


def test_parse_defaults_for_entries_without_newer_fields():
    config = {k: v for k, v in CONFIG.items() if k not in ("verify_ssl", "fixed_hosts")}
    settings = Settings.parse(config)
    assert settings.verify_ssl is True
    assert not settings.client_filter.fixed_hosts.matches("nas")


def test_parse_reports_every_invalid_field():
    with pytest.raises(SettingsError) as exc:
        Settings.parse({**CONFIG, "home_subnet": "nope", "fixed_hosts": ["re:("]})
    assert exc.value.errors == {"home_subnet": "invalid_subnet", "fixed_hosts": "invalid_regex"}
