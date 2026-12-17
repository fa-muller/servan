"""One entry of providers.toml."""
from __future__ import annotations

import ipaddress
import urllib.parse
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_validator

PRIVATE_SUFFIXES = (".local", ".lan", ".internal", ".home.arpa", ".ts.net")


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
        if self.zone is Zone.LOCAL and not _is_private(self.base_url):
            raise ValueError(f"zone is local, but {self.base_url} is not an address on this "
                             "machine or in a private network")
        return self


def _is_private(url: str | None) -> bool:
    host = urllib.parse.urlparse(url or "").hostname
    if host is None:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith(PRIVATE_SUFFIXES)
    return address.is_private or address.is_loopback
