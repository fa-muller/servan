"""Renders opencode.json: the providers in use and the default model."""
from __future__ import annotations

import json
import pathlib
from typing import Any

from ..config.project_config import ProjectConfig
from ..config.provider import ProviderConfig, ProviderKind
from ..errors import ConfigError
from ..files import read_source
from ..team.resolver import Team
from .base import Artifact, Renderer, text_artifact

MAX_OUTPUT = 32_000


class OpencodeJsonRenderer(Renderer):
    def plan(self, team: Team, project: ProjectConfig, root: pathlib.Path, *,
             force: bool = False) -> list[Artifact]:
        default_model = team["orchestrator"].qualified_id
        path = root / "opencode.json"
        payload = {"$schema": "https://opencode.ai/config.json",
                   "provider": self._providers(team),
                   "model": default_model}
        # MCP servers, permissions and whatever else the project has set stay as they are.
        payload.update({key: value for key, value in _existing(path).items()
                        if key not in payload})
        return [text_artifact(path, json.dumps(payload, indent=2) + "\n",
                              f"default model {default_model}")]

    @staticmethod
    def _providers(team: Team) -> dict[str, Any]:
        blocks: dict[str, Any] = {}
        for model in sorted(team.values(), key=lambda m: (m.provider_name, m.alias)):
            # OpenCode knows its builtin providers already.
            if model.provider.kind is ProviderKind.BUILTIN:
                continue
            block = blocks.setdefault(model.provider_name, {
                "npm": "@ai-sdk/openai-compatible", "name": model.provider_name,
                "options": _options(model.provider_name, model.provider), "models": {}})
            entry: dict[str, Any] = {"name": model.alias}
            if model.ctx:
                # Without limits OpenCode does not know when to compact a conversation.
                entry["limit"] = {"context": model.ctx, "output": min(model.ctx // 4, MAX_OUTPUT)}
            block["models"][model.model_id] = entry
        return blocks


def _existing(path: pathlib.Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(read_source(path) or "")
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise ConfigError(f"{path} is not a JSON object, so sync cannot keep your settings in "
                          "it; repair the file or delete it")
    return data


def _options(name: str, provider: ProviderConfig) -> dict[str, str]:
    options = {"baseURL": provider.base_url or ""}
    if provider.api_key_env:
        options["apiKey"] = f"{{env:{provider.api_key_env}}}"
    elif provider.api_key:
        # opencode.json is committed. A placeholder for a local server may be, a real key not.
        if not provider.private_address:
            raise ConfigError(f"provider '{name}' has a literal api_key, which sync would copy "
                              "into opencode.json; put the key in a variable and name it in "
                              "api_key_env")
        options["apiKey"] = provider.api_key
    return options
