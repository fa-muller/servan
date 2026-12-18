"""How servan identifies itself to a provider."""
from __future__ import annotations

import os

from ..config.provider import ProviderConfig
from ..errors import ConfigError


def bearer(provider: ProviderConfig) -> dict[str, str]:
    """The Authorization header, or none for a server that wants no key.

    The key comes from the environment when the provider names a variable, so that it never has
    to stand in a file.
    """
    key = provider.api_key
    if provider.api_key_env:
        key = os.environ.get(provider.api_key_env, "")
        if not key:
            raise ConfigError(f"environment variable {provider.api_key_env} is not set")
    return {"Authorization": f"Bearer {key}"} if key else {}
