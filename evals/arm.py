"""Runs inside the container: one arm on one task, from a clean project to its final files."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from servan.agents import AgentError
from servan.agents.opencode_events import parse_events
from servan.llm import Usage

TASK, WORK, OUT = Path("/task"), Path("/work"), Path("/out")
CONFIG = Path.home() / ".config/servan"


# A model server on the host, for example llama.cpp: the same endpoint for every arm.
BASE_URL, CTX = os.environ.get("MODEL_URL"), int(os.environ.get("MODEL_CTX") or 32768)
# OpenCode and pi know these providers. servan calls them itself and needs the address.
HOSTED = {"openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
          "deepseek": ("https://api.deepseek.com/v1", "DEEPSEEK_API_KEY")}


def sh(*argv: str, stdin: str = "", ok: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(argv, cwd=WORK, input=stdin, capture_output=True, encoding="utf-8",
                            errors="replace", check=False)
    with (OUT / "log.txt").open("a", encoding="utf-8") as log:
        log.write(f"$ {' '.join(argv)[:300]}\n{result.stdout}\n{result.stderr}\n")
    if ok and result.returncode:
        raise SystemExit(f"{argv[0]} failed: {result.stderr[-500:]}")
    return result


def prompt(tasks: list[str], check: str) -> str:
    intro = ("Implement this task completely." if len(tasks) == 1
             else "Implement all of these tasks completely, in this order.")
    return (f"{intro}\n\n" + "\n\n".join(tasks) + f"\n\nThe project is checked with `{check}`, "
            "which has to pass when you are done.")


def opencode(tasks: list[str], check: str, model: str) -> tuple[bool, Usage, str]:
    result = sh("opencode", "run", "--pure", "--auto", "--format", "json", "--model", model,
                stdin=prompt(tasks, check), ok=False)
    try:
        return result.returncode == 0, parse_events(result.stdout).usage, ""
    except AgentError as exc:
        return False, Usage(), str(exc)


def opencode_split(tasks: list[str], check: str, model: str) -> tuple[bool, Usage, str]:
    """A fresh session per task: what servan does, without its checks and retries."""
    usage, claimed, errors = Usage(), True, []
    for task in tasks:
        ok, used, error = opencode([task], check, model)
        usage, claimed = usage + used, claimed and ok
        errors += [error] if error else []
    return claimed, usage, "; ".join(errors)


def pi(tasks: list[str], check: str, model: str) -> tuple[bool, Usage, str]:
    provider, _, name = model.partition("/")
    result = sh("pi", "-p", "--mode", "json", "--no-session", "--provider", provider,
                "--model", name, stdin=prompt(tasks, check), ok=False)
    usage, error = Usage(), ""
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        message = event.get("message") or {}
        if event.get("type") == "message_end" and message.get("role") == "assistant":
            used = message.get("usage") or {}
            usage += Usage(used.get("input", 0) + used.get("cacheWrite", 0),
                           used.get("output", 0), used.get("cacheRead", 0),
                           (used.get("cost") or {}).get("total", 0.0))
            error = message.get("errorMessage") or ""
    if not usage.tokens_out:
        error = error or result.stderr[-300:] or "no answer"
    return result.returncode == 0 and not error, usage, error


def register_local_model(model: str) -> None:
    """Tell OpenCode and pi about the server. servan renders this into the project itself."""
    provider, _, name = model.partition("/")
    output = CTX // 4
    opencode_config = Path.home() / ".config/opencode/opencode.json"
    opencode_config.parent.mkdir(parents=True, exist_ok=True)
    opencode_config.write_text(json.dumps({"provider": {provider: {
        "npm": "@ai-sdk/openai-compatible", "name": provider,
        "options": {"baseURL": BASE_URL, "apiKey": "none"},
        "models": {name: {"name": name, "limit": {"context": CTX, "output": output}}}}}}))
    pi_config = Path.home() / ".pi/agent/models.json"
    pi_config.parent.mkdir(parents=True, exist_ok=True)
    pi_config.write_text(json.dumps({"providers": {provider: {
        "baseUrl": BASE_URL, "api": "openai-completions", "apiKey": "none",
        "compat": {"supportsDeveloperRole": False, "supportsReasoningEffort": False},
        "models": [{"id": name, "contextWindow": CTX, "maxTokens": output}]}}}))


def servan(tasks: list[str], check: str, model: str) -> tuple[bool, Usage, str]:
    provider, _, name = model.partition("/")
    CONFIG.mkdir(parents=True, exist_ok=True)
    direct = BASE_URL is not None or provider in HOSTED
    url, key = HOSTED.get(provider, (BASE_URL, ""))
    secret = f'api_key_env = "{key}"' if key else 'api_key = "none"'
    kind = (f'kind = "openai-compatible"\nbase_url = "{url}"\n{secret}'
            if direct else 'kind = "builtin"')
    ctx = f", ctx = {CTX}" if direct else ""
    (CONFIG / "providers.toml").write_text(f"schema = 1\n[providers.{provider}]\n{kind}\n")
    (CONFIG / "models.toml").write_text(
        f'schema = 1\n[models]\n"m" = {{ provider = "{provider}", id = "{name}"{ctx} }}\n')
    (CONFIG / "profiles.toml").write_text(
        'schema = 1\n[profiles.eval]\norchestrator = "m"\nengineer = "m"\ntester = "m"\n')
    sh("servan", "init", "--no-bd")
    (WORK / ".servan.toml").write_text(
        f'profile = "eval"\n[run]\ncheck = "{check}"\n'
        f'engine = "{"direct" if direct else "opencode"}"\n{os.environ.get("SERVAN_RUN", "")}\n')
    sh("servan", "sync")
    sh("git", "add", "-A")
    sh("git", "commit", "--no-verify", "-m", "servan")
    files = []
    for number, task in enumerate(tasks, 1):
        path = Path(f"/tmp/task-{number}.md")
        path.write_text(task)
        files += ["--file", str(path)]
    result = sh("servan", "run", *files, ok=False)
    history = WORK / ".servan/logs/runs.jsonl"
    runs = ([json.loads(line) for line in history.read_text().splitlines()]
            if history.exists() else [])
    (OUT / "runs.json").write_text(json.dumps(runs, indent=1))
    for folder in (WORK / ".servan/logs", Path.home() / ".local/state/servan"):
        for log in folder.glob("*"):
            shutil.copy(log, OUT / log.name)
    usage = sum((Usage(r["tokens_in"], r["tokens_out"], r["tokens_cached"], r["cost"])
                 for r in runs), Usage())
    error = "" if result.returncode in (0, 6) else result.stderr[-300:]
    return result.returncode == 0, usage, error


ARMS = {"opencode": opencode, "opencode-split": opencode_split, "pi": pi, "servan": servan}


def main() -> None:
    arm, model = sys.argv[1:]
    check = (TASK / "check").read_text().strip()
    shutil.copytree(TASK / "project", WORK, dirs_exist_ok=True)
    sh("git", "init", "-b", "work")
    sh("git", "add", "-A")
    sh("git", "commit", "-m", "start")
    tasks = [path.read_text().strip() for path in sorted((TASK / "tasks").glob("*.md"))]
    if BASE_URL and arm != "servan":
        register_local_model(model)
    start = time.monotonic()
    claimed, usage, error = ARMS[arm](tasks, check, model)
    seconds = time.monotonic() - start
    visible = sh("sh", "-c", check, ok=False).returncode == 0
    shutil.copytree(WORK, OUT / "work", ignore=shutil.ignore_patterns(
        ".git", "__pycache__", ".pytest_cache", ".opencode", "node_modules"))
    (OUT / "arm.json").write_text(json.dumps({
        "claimed": claimed, "visible": visible, "seconds": round(seconds, 1), "error": error,
        "tokens_in": usage.tokens_in, "tokens_out": usage.tokens_out,
        "tokens_cached": usage.tokens_cached, "cost": usage.cost}))


main()
