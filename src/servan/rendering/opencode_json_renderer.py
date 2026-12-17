"""Renders opencode.json: the providers in use and the default model."""
from __future__ import annotations

import json
import pathlib
from typing import Any

from ..config.global_config import GlobalConfig
from ..config.project_config import ProjectConfig
from ..config.provider import ProviderConfig, ProviderKind
from ..team.resolver import Team
from .base import Artifact, Renderer, text_artifact

MAX_OUTPUT = 32_000


class OpencodeJsonRenderer(Renderer):
    def plan(self, team: Team, config: GlobalConfig, project: ProjectConfig,
             root: pathlib.Path, *, force: bool = False) -> list[Artifact]:
        default_model = team["orchestrator"].qualified_id
        payload = {"$schema": "https://opencode.ai/config.json",
                   "provider": self._providers(team),
                   "model": default_model}
        return [text_artifact(root / "opencode.json", json.dumps(payload, indent=2) + "\n",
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
                "options": _options(model.provider), "models": {}})
            entry: dict[str, Any] = {"name": model.alias}
            if model.ctx:
                # Without limits OpenCode does not know when to compact a conversation.
                entry["limit"] = {"context": model.ctx, "output": min(model.ctx // 4, MAX_OUTPUT)}
            block["models"][model.model_id] = entry
        return blocks


def _options(provider: ProviderConfig) -> dict[str, str]:
    options = {"baseURL": provider.base_url or ""}
    if provider.api_key_env:
        options["apiKey"] = f"{{env:{provider.api_key_env}}}"
    elif provider.api_key:
        options["apiKey"] = provider.api_key
    return options
