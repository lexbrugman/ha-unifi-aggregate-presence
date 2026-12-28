import ipaddress
import re

import pytest

from custom_components.unifi_aggregate_presence.const import AWAY_GRACE_TIME
from custom_components.unifi_aggregate_presence.presence import ClientFilter, FixedHosts, Presence
from custom_components.unifi_aggregate_presence.unifi import WirelessClient

HOME = ipaddress.ip_network("192.168.1.0/24")


def test_fixed_hosts_plain_names_are_case_insensitive():
    fixed = FixedHosts.parse(["NAS"])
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
    presence = Presence()
    assert not presence.is_home(now=1000)
    assert presence.seconds_since_last_seen(now=1000) is None


def test_presence_observe_keeps_last_seen_when_nobody_online():
    presence = Presence().observe(["Phone"], now=1000).observe([], now=1060)
    assert presence.online_hosts == ()
    assert presence.last_seen == 1000


def test_presence_grace_period():
    presence = Presence().observe(["Phone"], now=1000)
    assert presence.is_home(now=1000 + AWAY_GRACE_TIME)
    assert not presence.is_home(now=1000 + AWAY_GRACE_TIME + 1)
