"""Tells which keys in .env work, without showing them: uv run python evals/check_keys.py"""
from __future__ import annotations

import os
import urllib.error
import urllib.request

import typer
from providers import HOSTED, HostedProvider, load_keys


def verdict(provider: HostedProvider) -> str:
    key = os.environ.get(provider.key)
    if not key:
        return "not set"
    request = urllib.request.Request(f"{provider.base_url}/models", headers={
        "Authorization": f"Bearer {key}", "User-Agent": "servan-evals"})
    try:
        with urllib.request.urlopen(request, timeout=20):
            return "works"
    except urllib.error.HTTPError as exc:
        return "rejected" if exc.code in (401, 403) else f"unclear, the server answered {exc.code}"
    except OSError as exc:
        return f"unclear, {exc}"


def main() -> None:
    load_keys()
    for name, provider in HOSTED.items():
        typer.echo(f"{name:<10} {provider.key:<18} {verdict(provider)}")


if __name__ == "__main__":
    main()
