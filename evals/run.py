"""Compares servan with plain coding agents on the same model.

    uv run python evals/run.py exercises --model alibaba/qwen4-35b-a3b --trials 2

For a model on this machine, start its server and pass the address:

    uv run python evals/run.py exercises --model local/gemma --url http://127.0.0.1:8080/v1
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
from pathlib import Path

import typer
from providers import HOSTED, load_keys
from proxy import Proxy, Upstream

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".cache"
RAW = ROOT / "results" / "raw"
IMAGE = "servan-evals"
EXERCISES = "https://github.com/Aider-AI/polyglot-benchmark"
EXERCISES_COMMIT = "7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f"
ARMS = ("opencode", "opencode-split", "servan", "pi")
MINUTES = {"backlog": 90, "exercises": 25}
INFRA_RETRIES = 2
BACKLOG_TESTS = 93


def build_image() -> None:
    shutil.rmtree(ROOT / "dist", ignore_errors=True)
    subprocess.run(["uv", "build", "--wheel", "-q", "-o", str(ROOT / "dist")], cwd=ROOT.parent,
                   check=True)
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(ROOT)], check=True)


def prepare(suite: str) -> dict[str, Path]:
    """Task folders with the parts the agent sees (`seen`) and the tests it does not (`hidden`)."""
    target = CACHE / "tasks" / suite
    shutil.rmtree(target, ignore_errors=True)
    if suite == "backlog":
        task = target / "splitter"
        shutil.copytree(ROOT / "backlog/project", task / "seen/project")
        shutil.copytree(ROOT / "backlog/tasks", task / "seen/tasks")
        shutil.copytree(ROOT / "backlog/hidden", task / "hidden")
        (task / "seen/check").write_text("python -m pytest -q")
        (task / "expected").write_text(str(BACKLOG_TESTS))
        return {"splitter": task}
    source = CACHE / "polyglot"
    if not source.exists():
        subprocess.run(["git", "clone", "-q", EXERCISES, str(source)], check=True)
    subprocess.run(["git", "checkout", "-q", EXERCISES_COMMIT], cwd=source, check=True)
    return {folder.name: exercise(folder, target / folder.name)
            for folder in sorted((source / "python/exercises/practice").iterdir())}


def exercise(source: Path, task: Path) -> Path:
    files = json.loads((source / ".meta/config.json").read_text(encoding="utf-8"))["files"]
    project = task / "seen/project"
    project.mkdir(parents=True)
    for name in files["solution"]:
        shutil.copy(source / name, project / name)
    (task / "hidden").mkdir()
    expected = 0
    for name in files["test"]:
        text = (source / name).read_text(encoding="utf-8")
        (task / "hidden" / name).write_text(text, encoding="utf-8")
        (project / name).write_text(every_other_test(text), encoding="utf-8")
        expected += len(re.findall(r"(?m)^\s+def test", text))
    (task / "expected").write_text(str(expected))
    (project / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    docs = [source / ".docs" / name for name in
            ("introduction.md", "instructions.md", "instructions.append.md")]
    text = "\n\n".join(doc.read_text(encoding="utf-8") for doc in docs if doc.exists())
    (task / "seen/tasks").mkdir()
    (task / "seen/tasks/1.md").write_text(
        f"{text}\n\nThe solution goes into {', '.join(files['solution'])}.", encoding="utf-8")
    (task / "seen/check").write_text("python -m pytest -q")
    return task


def every_other_test(source: str) -> str:
    """Keep every second test method, so that passing them is not the same as being right."""
    tree = ast.parse(source)
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            kept = []
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name.startswith("test"):
                    count += 1
                    if count % 2 == 0:
                        continue
                kept.append(item)
            node.body = kept
    return ast.unparse(tree)


def docker(*args: str, minutes: float, name: str) -> bool:
    try:
        subprocess.run(["docker", "run", "--rm", "--name", name, "--memory", "6g", "--cpus", "2",
                        "--pids-limit", "512", *args],
                       check=True, timeout=minutes * 60, capture_output=True)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True, check=False)
        return False
    except subprocess.CalledProcessError as exc:
        typer.echo(f"{name}: {exc.stderr.decode(errors='replace')[-400:]}")
        return False
    return True


def trial(suite: str, name: str, task: Path, arm: str, model: str, number: int,
          proxy: Proxy | None) -> dict:
    record = {"suite": suite, "task": name, "arm": arm, "model": model, "trial": number}
    for retry in range(INFRA_RETRIES + 1):
        out = CACHE / "runs" / suite / model.replace("/", "_") / arm / f"{name}-{number}"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        container = f"servan-eval-{suite}-{arm}-{name}-{number}"
        access = (["-e", f"MODEL_URL=http://host.docker.internal:{proxy.port}/{container}/v1"]
                  if proxy else [])
        finished = docker(*access, "-e", "SERVAN_RUN", "-e", "SERVAN_CONTEXT",
                          "-v", f"{task / 'seen'}:/task:ro",
                          "-v", f"{out}:/out", "-v", f"{ROOT / 'arm.py'}:/arm.py:ro",
                          IMAGE, "python", "/arm.py", arm, model,
                          minutes=MINUTES[suite], name=container)
        used = proxy.take(container).model_dump() if proxy else {}
        if not finished or not (out / "arm.json").exists():
            return record | used | {"outcome": "timeout", "solved": False, "passed": 0, "tests": 1}
        record |= json.loads((out / "arm.json").read_text()) | used
        if not record["error"]:
            break
        typer.echo(f"{container}: provider error, {record['error'][:150]}")
        time.sleep(60 * (retry + 1))
    else:
        return record | {"outcome": "infrastructure"}
    docker("--network", "none", "-v", f"{out}:/out", "-v", f"{task / 'hidden'}:/hidden:ro",
           "-v", f"{ROOT / 'grade.py'}:/grade.py:ro", IMAGE, "python", "/grade.py",
           minutes=12, name=f"{container}-grade")
    expected = int((task / "expected").read_text())
    grades = out / "grade.json"
    results = json.loads(grades.read_text()) if grades.exists() else {}
    return record | {"outcome": "graded", "passed": sum(results.values()),
                     "tests": expected, "solved": sum(results.values()) == expected,
                     "failed": sorted(test for test, ok in results.items() if not ok)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=MINUTES)
    parser.add_argument("--model", required=True, help="provider/model as OpenCode names it")
    parser.add_argument("--arms", default="opencode,servan")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--tasks", help="comma separated; by default all of the suite")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--url", help="OpenAI-compatible server instead of a known provider")
    parser.add_argument("--no-thinking", action="store_true", help="switch off reasoning")
    parser.add_argument("--label", default="", help="separate file for an experiment")
    parser.add_argument("--no-build", action="store_true")
    args = parser.parse_args()
    load_keys()
    arms = args.arms.split(",")
    if "pi" in arms and args.model.startswith("opencode/") and args.model.endswith("-free"):
        parser.error("OpenCode offers its free models to OpenCode only; pi needs a provider key")
    hosted = HOSTED.get(args.model.partition("/")[0])
    if hosted and not os.environ.get(hosted.key):
        parser.error(f"{hosted.key} is not set; fill it in .env")
    if args.no_thinking and not (hosted and hosted.no_thinking):
        parser.error("switching off thinking is only known for alibaba and deepseek")
    upstream = None
    if hosted:
        upstream = Upstream(base_url=hosted.base_url, key=os.environ[hosted.key],
                            options=hosted.no_thinking if args.no_thinking else {})
    elif args.url:
        upstream = Upstream(base_url=args.url)
    model = f"{args.model}{' without thinking' if args.no_thinking else ''}"
    if not args.no_build:
        build_image()
    tasks = prepare(args.suite)
    if args.tasks:
        tasks = {name: tasks[name] for name in args.tasks.split(",")}
    RAW.mkdir(parents=True, exist_ok=True)
    label = f"-{args.label}" if args.label else ""
    path = RAW / f"{args.suite}-{re.sub(r'[/ ]', '_', model)}{label}.jsonl"
    done = ({(r["task"], r["arm"], r["trial"]) for r in map(json.loads, path.open())}
            if path.exists() else set())
    # Interleave the arms, so that a slow hour at the provider hits all of them.
    plan = [(name, arm, number) for number in range(1, args.trials + 1) for name in tasks
            for arm in arms if (name, arm, number) not in done]
    typer.echo(f"{len(plan)} runs to do, {len(done)} already in {path.name}")
    proxy = Proxy(upstream) if upstream else None
    with proxy or nullcontext(), ThreadPoolExecutor(args.jobs) as pool:
        futures = [pool.submit(trial, args.suite, name, tasks[name], arm, args.model, number, proxy)
                   for name, arm, number in plan]
        for future in as_completed(futures):
            record = future.result() | {"model": model}
            if record["outcome"] == "infrastructure":
                typer.echo(f"dropped {record['task']} {record['arm']}: {record['error'][:200]}")
                continue
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(record) + "\n")
            typer.echo(f"{record['task']:<22} {record['arm']:<15} #{record['trial']} "
                  f"{record['passed']}/{record['tests']} claimed={record.get('claimed')} "
                  f"{record.get('seconds', 0):.0f}s")


if __name__ == "__main__":
    main()
