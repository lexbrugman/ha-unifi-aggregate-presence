import ipaddress
import re
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.unifi_aggregate_presence.const import AWAY_GRACE_TIME
from custom_components.unifi_aggregate_presence.presence import ClientFilter, FixedHosts, Presence
from custom_components.unifi_aggregate_presence.unifi import WirelessClient

HOME = ipaddress.ip_network("192.168.1.0/24")
NOW = datetime(2026, 12, 28, tzinfo=UTC)


def test_fixed_hosts_plain_names_are_case_insensitive():
    fixed = FixedHosts.parse([" NAS "])
    assert fixed.matches("nas")
    assert fixed.matches("NaS")
    assert not fixed.matches("nas2")


def test_fixed_hosts_regex_is_full_match_and_case_insensitive():
    fixed = FixedHosts.parse(["re:shelly-.*"])
    assert fixed.matches("Shelly-plug")
    assert not fixed.matches("my-shelly-plug")


def test_fixed_hosts_negative_lookahead_tracks_only_specific_devices():
    fixed = FixedHosts.parse(["re:(?!lex-|anna-).*"])
    assert not fixed.matches("Lex-iPhone")
    assert not fixed.matches("anna-phone")
    assert fixed.matches("laptop")


def test_fixed_hosts_invalid_regex_raises():
    with pytest.raises(re.error):
        FixedHosts.parse(["re:("])


@pytest.mark.parametrize(
    ("client", "counts"),
    [
        (WirelessClient("Phone", "192.168.1.20"), True),
        (WirelessClient("Phone", "10.0.0.5"), False),
        (WirelessClient("Phone", None), False),
        (WirelessClient("Phone", "not-an-ip"), False),
        (WirelessClient("Phone", "fe80::1"), False),
        (WirelessClient("", "192.168.1.20"), False),
        (WirelessClient("NAS", "192.168.1.2"), False),
    ],
)
def test_client_filter(client, counts):
    client_filter = ClientFilter(home_subnet=HOME, fixed_hosts=FixedHosts.parse(["nas"]))
    assert client_filter.counts(client) is counts


def test_presence_never_seen_is_away():
    presence = Presence((), polled_at=NOW)
    assert not presence.is_home
    assert presence.last_seen is None


def test_presence_online_now_overrules_seen_before():
    presence = Presence(("Phone",), polled_at=NOW, seen_before=NOW - timedelta(days=1))
    assert presence.is_home
    assert presence.last_seen == NOW


def test_presence_ignores_last_seen_in_the_future():
    assert not Presence((), polled_at=NOW, seen_before=NOW + timedelta(seconds=1)).is_home


def test_presence_grace_period():
    assert Presence((), polled_at=NOW, seen_before=NOW - AWAY_GRACE_TIME).is_home
    assert not Presence((), NOW, seen_before=NOW - AWAY_GRACE_TIME - timedelta(seconds=1)).is_home
