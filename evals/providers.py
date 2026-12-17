"""Model providers the evals can use, called directly at their makers."""
from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, JsonValue

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class HostedProvider(BaseModel):
    model_config = ConfigDict(frozen=True)

    base_url: str
    key: str
    no_thinking: dict[str, JsonValue] = {}


HOSTED = {
    "alibaba": HostedProvider(key="DASHSCOPE_API_KEY", no_thinking={"enable_thinking": False},
                              base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"),
    "deepseek": HostedProvider(key="DEEPSEEK_API_KEY", base_url="https://api.deepseek.com/v1",
                               no_thinking={"thinking": {"type": "disabled"}}),
    "mistral": HostedProvider(key="MISTRAL_API_KEY", base_url="https://api.mistral.ai/v1"),
    "tinker": HostedProvider(key="TINKER_API_KEY",
                             base_url="https://serving.thinkingmachines.dev/prod/oai/api/v1"),
}


def load_keys() -> None:
    """Keys from .env in the repository root. They win over the shell."""
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []:
        name, separator, value = line.partition("=")
        if separator and value.strip() and not line.startswith("#"):
            os.environ[name.strip()] = value.strip().strip("\"'")
