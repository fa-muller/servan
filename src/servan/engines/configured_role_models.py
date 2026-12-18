"""The models a profile gives to the roles."""
from __future__ import annotations

from ..config.global_config import GlobalConfig
from ..errors import ConfigError
from ..governance import AccessPolicy
from ..llm import OpenAIChatModel
from .role_models import RoleModel, RoleModels

MIN_CONTEXT = 4_096


class ConfiguredRoleModels(RoleModels):
    """From the profile. Created on first use, so an unused role needs no API key."""

    def __init__(self, policy: AccessPolicy, config: GlobalConfig, timeout: float) -> None:
        self._policy = policy
        self._config = config
        self._timeout = timeout
        self._models: dict[str, RoleModel] = {}

    def for_role(self, role: str) -> RoleModel:
        if role not in self._models:
            self._models[role] = self._create(role)
        return self._models[role]

    def _create(self, role: str) -> RoleModel:
        model = self._policy.model(role)
        if model.ctx is None or model.ctx < MIN_CONTEXT:
            raise ConfigError(f"model '{model.alias}' needs a `ctx` of at least {MIN_CONTEXT} in "
                              "models.toml: the direct engine fits every request into it")
        chat = OpenAIChatModel(model.provider, model.model_id,
                               self._config.prices.get(model.alias), self._timeout, model.options)
        return RoleModel(chat, model.ctx, model.provider_name, model.provider.zone)
