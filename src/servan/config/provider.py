"""One entry of providers.toml."""
from __future__ import annotations

import ipaddress
import socket
import urllib.parse
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_validator

PRIVATE_SUFFIXES = (".local", ".lan", ".internal", ".home.arpa", ".ts.net")
# Carrier-grade NAT, where Tailscale puts its nodes. `is_private` does not count it.
SHARED_RANGE = ipaddress.ip_network("100.64.0.0/10")


class ProviderKind(StrEnum):
    BUILTIN = "builtin"
    OPENAI_COMPATIBLE = "openai-compatible"


class Zone(StrEnum):
    """Where a provider runs. Only models in the local zone can be cleared for confidential data."""
    LOCAL = "local"
    EXTERNAL = "external"


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: ProviderKind
    base_url: str | None = None
    api_key_env: str = ""
    api_key: str = ""
    zone: Zone = Zone.EXTERNAL

    @model_validator(mode="after")
    def _check(self) -> ProviderConfig:
        if self.kind is ProviderKind.OPENAI_COMPATIBLE and not self.base_url:
            raise ValueError("openai-compatible provider requires base_url")
        if self.zone is Zone.LOCAL and not self.base_url:
            raise ValueError("zone is local, which needs a base_url in your own network")
        if self.zone is Zone.LOCAL and not self.private_address:
            raise ValueError(f"zone is local, but {self.base_url} is not an address on this "
                             "machine or in a private network")
        return self

    @property
    def private_address(self) -> bool:
        """Whether base_url names this machine or a private network."""
        host = urllib.parse.urlparse(self.base_url or "").hostname
        if host is None:
            return False
        address = _as_address(host)
        if address is None:
            return "." not in host or host.endswith(PRIVATE_SUFFIXES)
        return address.is_private or address.is_loopback or address in SHARED_RANGE


def _as_address(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        # Resolvers also read 2130706433 and 0x7f000001 as addresses, so they are not names.
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except OSError:
        return None
