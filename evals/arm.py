"""Runs inside the container: one arm on one task, from a clean project to its final files."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from servan.agents import AgentError
from servan.agents.opencode_events import parse_events
from servan.llm import Usage

TASK, WORK, OUT = Path("/task"), Path("/work"), Path("/out")
CONFIG = Path.home() / ".config/servan"


# Every arm calls the same API of the model's maker.
BASE_URL, KEY = os.environ.get("MODEL_URL"), os.environ.get("MODEL_KEY", "")
# OpenCode gets a large window. servan has to manage with half of it.
AGENT_CONTEXT, AGENT_OUTPUT = 131_072, 32_768
SERVAN_CONTEXT = int(os.environ.get("SERVAN_CONTEXT") or 65_536)


@dataclass(frozen=True, slots=True)
class Outcome:
    """What an arm says about its own run. The hidden tests decide whether it is right.

    `error` is trouble at the model's server: the run says nothing about the arm and is repeated.
    `crashed` is the arm's own failure: the run is graded as it stands.
    """
    claimed: bool
    usage: Usage
    error: str = ""
    crashed: str = ""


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


def opencode(tasks: list[str], check: str, model: str) -> Outcome:
    result = sh("opencode", "run", "--pure", "--auto", "--format", "json", "--model", model,
                stdin=prompt(tasks, check), ok=False)
    try:
        usage = parse_events(result.stdout).usage
    except AgentError as exc:
        return Outcome(False, Usage(), error=str(exc))
    return Outcome(result.returncode == 0, usage,
                   crashed=result.stderr[-300:] if result.returncode else "")


def opencode_split(tasks: list[str], check: str, model: str) -> Outcome:
    """A fresh session per task: what servan does, without its checks and retries."""
    runs = [opencode([task], check, model) for task in tasks]
    return Outcome(all(run.claimed for run in runs), sum((run.usage for run in runs), Usage()),
                   "; ".join(run.error for run in runs if run.error),
                   "; ".join(run.crashed for run in runs if run.crashed))


def register_model(model: str) -> None:
    """Tell OpenCode about the endpoint. servan has its own configuration."""
    provider, _, name = model.partition("/")
    config = Path.home() / ".config/opencode/opencode.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"provider": {provider: {
        "npm": "@ai-sdk/openai-compatible", "name": provider,
        "options": {"baseURL": BASE_URL, "apiKey": f"{{env:{KEY}}}"},
        "models": {name: {"name": name, "limit": {
            "context": AGENT_CONTEXT, "output": AGENT_OUTPUT}}}}}}))


def provider_error(returncode: int, stderr: str, url: str | None) -> str:
    """The message of `servan run` if it stopped because the model's server failed.

    servan exits with 1 and names the address it called. OpenCode reports the same trouble as an
    error event, and both are repeated. Every other exit of servan is servan's own doing.
    """
    start = stderr.rfind("servan: ")
    if returncode != 1 or start < 0 or not url:
        return ""
    message = stderr[start:].strip()
    named = f"{url.rstrip('/')}/chat/completions" in message
    return message[:300] if named and not message.startswith("servan: unexpected error") else ""


def servan(tasks: list[str], check: str, model: str) -> Outcome:
    provider, _, name = model.partition("/")
    CONFIG.mkdir(parents=True, exist_ok=True)
    kind = (f'kind = "openai-compatible"\nbase_url = "{BASE_URL}"\napi_key_env = "{KEY}"'
            if BASE_URL else 'kind = "builtin"')
    ctx = f", ctx = {SERVAN_CONTEXT}" if BASE_URL else ""
    (CONFIG / "providers.toml").write_text(f"schema = 1\n[providers.{provider}]\n{kind}\n")
    (CONFIG / "models.toml").write_text(
        f'schema = 1\n[models]\n"m" = {{ provider = "{provider}", id = "{name}"{ctx} }}\n')
    (CONFIG / "profiles.toml").write_text(
        'schema = 1\n[profiles.eval]\norchestrator = "m"\nengineer = "m"\ntester = "m"\n')
    sh("servan", "init", "--no-bd")
    (WORK / ".servan.toml").write_text(
        f'profile = "eval"\n[run]\ncheck = "{check}"\n'
        f'engine = "{"direct" if BASE_URL else "opencode"}"\n{os.environ.get("SERVAN_RUN", "")}\n')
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
    error = provider_error(result.returncode, result.stderr, BASE_URL)
    # 6 is a task left undone, which servan reports itself.
    crashed = "" if error or result.returncode in (0, 6) else result.stderr[-300:]
    return Outcome(result.returncode == 0, usage, error, crashed)


ARMS = {"opencode": opencode, "opencode-split": opencode_split, "servan": servan}


def main() -> None:
    arm, model = sys.argv[1:]
    check = (TASK / "check").read_text().strip()
    shutil.copytree(TASK / "project", WORK, dirs_exist_ok=True)
    sh("git", "init", "-b", "work")
    sh("git", "add", "-A")
    sh("git", "commit", "-m", "start")
    tasks = [path.read_text().strip() for path in sorted((TASK / "tasks").glob("*.md"))]
    if BASE_URL and arm != "servan":
        register_model(model)
    start = time.monotonic()
    outcome = ARMS[arm](tasks, check, model)
    usage = outcome.usage
    seconds = time.monotonic() - start
    visible = sh("sh", "-c", check, ok=False).returncode == 0
    shutil.copytree(WORK, OUT / "work", ignore=shutil.ignore_patterns(
        ".git", "__pycache__", ".pytest_cache", ".opencode", "node_modules"))
    (OUT / "arm.json").write_text(json.dumps({
        "claimed": outcome.claimed, "visible": visible, "seconds": round(seconds, 1),
        "error": outcome.error, "crashed": outcome.crashed,
        "tokens_in": usage.tokens_in, "tokens_out": usage.tokens_out,
        "tokens_cached": usage.tokens_cached, "cost": usage.cost}))


if __name__ == "__main__":
    main()
