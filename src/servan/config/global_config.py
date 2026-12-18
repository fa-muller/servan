"""The global TOML layers merged into one validated object."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

from ..errors import ConfigError
from .council_settings import CouncilSettings
from .model_spec import ModelSpec
from .price import ModelPrice
from .provider import ProviderConfig
from .warden_settings import WardenSettings


class GlobalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    providers: dict[str, ProviderConfig]
    models: dict[str, ModelSpec]
    profiles: dict[str, dict[str, str]]
    council: CouncilSettings = CouncilSettings()
    warden: WardenSettings = WardenSettings()
    prices: dict[str, ModelPrice] = {}

    @model_validator(mode="after")
    def _references_resolve(self) -> GlobalConfig:
        """Check the references between layers, which no single file can.

        A ConfigError and not a ValueError, because pydantic hands it on untouched and the
        message reaches the user as it is written here.
        """
        for alias, spec in self.models.items():
            if spec.provider not in self.providers:
                raise ConfigError(f"model '{alias}' references unknown provider '{spec.provider}'")
        for profile, roles in self.profiles.items():
            for role, alias in roles.items():
                if alias not in self.models:
                    raise ConfigError(
                        f"profile '{profile}' role '{role}': alias '{alias}' not in models.toml"
                    )
        for alias in self.prices:
            if alias not in self.models:
                raise ConfigError(f"prices.toml entry '{alias}' not in models.toml")
        return self
