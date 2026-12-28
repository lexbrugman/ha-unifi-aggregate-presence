"""Presence rules: which clients count, and how long someone stays home after the last one."""

import ipaddress
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .const import AWAY_GRACE_TIME
from .unifi import WirelessClient

REGEX_PREFIX = "re:"

type IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True, slots=True)
class FixedHosts:
    """Stationary devices that never count towards presence."""

    names: frozenset[str] = frozenset()
    patterns: tuple[re.Pattern[str], ...] = ()

    @classmethod
    def parse(cls, rules: Iterable[str]) -> "FixedHosts":
        """Parse rules: names match case-insensitively, those with REGEX_PREFIX as full-match regex.

        Raises re.error when a regex rule is invalid.
        """
        rules = [rule.strip() for rule in rules]
        return cls(
            names=frozenset(rule.lower() for rule in rules if not rule.startswith(REGEX_PREFIX)),
            patterns=tuple(
                re.compile(rule.removeprefix(REGEX_PREFIX), re.IGNORECASE)
                for rule in rules
                if rule.startswith(REGEX_PREFIX)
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
    """Who was online at a poll, and when anyone was last seen before it."""

    online_hosts: tuple[str, ...]
    polled_at: datetime
    seen_before: datetime | None = None

    @property
    def last_seen(self) -> datetime | None:
        return self.polled_at if self.online_hosts else self.seen_before

    @property
    def is_home(self) -> bool:
        # A last_seen in the future comes from a clock that was wrong, so it says nothing
        return (
            self.last_seen is not None
            and timedelta(0) <= self.polled_at - self.last_seen <= AWAY_GRACE_TIME
        )
