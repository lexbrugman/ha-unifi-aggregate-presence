"""Presence rules: which clients count, and how long someone stays home after the last one."""

import ipaddress
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from .const import AWAY_GRACE_TIME
from .unifi import WirelessClient

type IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True, slots=True)
class FixedHosts:
    """Stationary devices that never count towards presence."""

    names: frozenset[str] = frozenset()
    patterns: tuple[re.Pattern[str], ...] = ()

    @classmethod
    def parse(cls, rules: Iterable[str]) -> "FixedHosts":
        """Parse rules: plain names match case-insensitively, "re:" rules are full-match regexes.

        Raises re.error when a regex rule is invalid.
        """
        rules = [rule.strip() for rule in rules]
        return cls(
            names=frozenset(rule.lower() for rule in rules if not rule.startswith("re:")),
            patterns=tuple(
                re.compile(rule[3:], re.IGNORECASE) for rule in rules if rule.startswith("re:")
            ),
        )

    def matches(self, name: str) -> bool:
        return name.lower() in self.names or any(p.fullmatch(name) for p in self.patterns)


@dataclass(frozen=True, slots=True)
class ClientFilter:
    """Decides whether a wireless client counts towards presence."""

    home_subnet: IPNetwork
    fixed_hosts: FixedHosts = FixedHosts()

    def counts(self, client: WirelessClient) -> bool:
        return (
            bool(client.name)
            and self._in_home_subnet(client.ip_address)
            and not self.fixed_hosts.matches(client.name)
        )

    def _in_home_subnet(self, ip_address: str | None) -> bool:
        try:
            return ip_address is not None and ipaddress.ip_address(ip_address) in self.home_subnet
        except ValueError:
            return False


@dataclass(frozen=True, slots=True)
class Presence:
    """Who was online at the latest poll, and whether that still counts as home."""

    online_hosts: tuple[str, ...] = ()
    last_seen: datetime | None = None
    is_home: bool = False

    def observe(self, online_hosts: Iterable[str], now: datetime) -> "Presence":
        hosts = tuple(online_hosts)
        last_seen = now if hosts else self.last_seen
        return Presence(
            online_hosts=hosts,
            last_seen=last_seen,
            is_home=last_seen is not None and now - last_seen <= AWAY_GRACE_TIME,
        )
