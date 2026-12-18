"""Compares servan with plain OpenCode on the same model.

    uv run python evals/run.py exercises --model alibaba/qwen3.8-flash --trials 2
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
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import typer
from providers import HOSTED, load_keys

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".cache"
RAW = ROOT / "results" / "raw"
IMAGE = "servan-evals"
EXERCISES = "https://github.com/Aider-AI/polyglot-benchmark"
EXERCISES_COMMIT = "7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f"
MINUTES = {"backlog": 90, "exercises": 25}
INFRA_RETRIES = 2
BACKLOG_TESTS = 93

type Record = dict[str, Any]


class DockerError(Exception):
    """Docker could not run the container, or what ran in it broke."""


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
            node.body = kept or [ast.Pass()]
    return ast.unparse(tree)


def slug(model: str) -> str:
    """The model as part of a file name or a container name."""
    return re.sub(r"[^\w.-]", "_", model)


def docker(*args: str, minutes: float, name: str) -> bool:
    """Whether the container finished within its time. A container that fails is an error."""
    try:
        subprocess.run(["docker", "run", "--rm", "--name", name, "--memory", "6g", "--cpus", "2",
                        "--pids-limit", "512", *args],
                       check=True, timeout=minutes * 60, capture_output=True)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True, check=False)
        return False
    except subprocess.CalledProcessError as exc:
        raise DockerError(exc.stderr.decode(errors="replace").strip()[-400:]) from exc
    return True


def trial(suite: str, name: str, task: Path, arm: str, model: str, number: int) -> Record:
    """One graded run. `infrastructure` means that it says nothing about the arm."""
    record: Record = {"suite": suite, "task": name, "arm": arm, "model": model, "trial": number}
    out = CACHE / "runs" / suite / slug(model) / arm / f"{name}-{number}"
    container = f"servan-eval-{suite}-{slug(model)}-{arm}-{name}-{number}"
    hosted = HOSTED.get(model.partition("/")[0])
    access = (["-e", hosted.key, "-e", f"MODEL_URL={hosted.base_url}",
               "-e", f"MODEL_KEY={hosted.key}"] if hosted else [])
    try:
        for retry in range(INFRA_RETRIES + 1):
            shutil.rmtree(out, ignore_errors=True)
            out.mkdir(parents=True, exist_ok=True)
            # A file that could not be deleted must not pass for the result of this run.
            for stale in ("arm.json", "grade.json"):
                (out / stale).unlink(missing_ok=True)
            finished = docker(*access, "-e", "SERVAN_RUN", "-e", "SERVAN_CONTEXT",
                              "-v", f"{task / 'seen'}:/task:ro",
                              "-v", f"{out}:/out", "-v", f"{ROOT / 'arm.py'}:/arm.py:ro",
                              IMAGE, "python", "/arm.py", arm, model,
                              minutes=MINUTES[suite], name=container)
            if not finished:
                return record | {"outcome": "timeout", "solved": False, "passed": 0, "tests": 1}
            if not (out / "arm.json").exists():
                raise DockerError("the container ended without a result")
            record |= json.loads((out / "arm.json").read_text(encoding="utf-8"))
            if not record["error"]:
                break
            typer.echo(f"{container}: provider error, {record['error'][:150]}")
            if retry < INFRA_RETRIES:
                time.sleep(60 * (retry + 1))
        else:
            return record | {"outcome": "infrastructure"}
        graded = docker("--network", "none", "-v", f"{out}:/out",
                        "-v", f"{task / 'hidden'}:/hidden:ro",
                        "-v", f"{ROOT / 'grade.py'}:/grade.py:ro", IMAGE, "python", "/grade.py",
                        minutes=12, name=f"{container}-grade")
        if not graded:
            raise DockerError("the hidden tests did not finish in the grading container")
    except DockerError as exc:
        return record | {"outcome": "infrastructure", "error": f"docker: {exc}"}
    expected = int((task / "expected").read_text())
    grades = out / "grade.json"
    results = json.loads(grades.read_text(encoding="utf-8")) if grades.exists() else {}
    return record | {"outcome": "graded", "passed": sum(results.values()),
                     "tests": expected, "solved": sum(results.values()) == expected,
                     "failed": sorted(test for test, ok in results.items() if not ok)}


def select(tasks: dict[str, Path], names: str | None) -> dict[str, Path]:
    """The tasks named in a comma separated list, or all of them."""
    if not names:
        return tasks
    wanted = names.split(",")
    unknown = [name for name in wanted if name not in tasks]
    if unknown:
        raise SystemExit(f"unknown task {', '.join(unknown)}; the suite has {', '.join(tasks)}")
    return {name: tasks[name] for name in wanted}


def run_plan(plan: list[tuple[str, str, int]], tasks: dict[str, Path], suite: str, model: str,
             jobs: int) -> Iterator[Record]:
    """The records worth keeping, as the runs finish."""
    with ThreadPoolExecutor(jobs) as pool:
        futures = {pool.submit(trial, suite, name, tasks[name], arm, model, number):
                   (name, arm, number) for name, arm, number in plan}
        for future in as_completed(futures):
            name, arm, number = futures[future]
            try:
                record = future.result()
            except Exception as exc:
                # The other runs cost money and are still on their way.
                typer.echo(f"dropped {name} {arm} #{number}: {exc!r}")
                continue
            if record["outcome"] == "infrastructure":
                typer.echo(f"dropped {name} {arm} #{number}: {record['error'][:200]}")
                continue
            yield record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=MINUTES)
    parser.add_argument("--model", required=True, help="provider/model as OpenCode names it")
    parser.add_argument("--arms", default="opencode,servan")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--tasks", help="comma separated; by default all of the suite")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--label", default="", help="separate file for an experiment")
    parser.add_argument("--no-build", action="store_true")
    args = parser.parse_args()
    load_keys()
    arms = args.arms.split(",")
    hosted = HOSTED.get(args.model.partition("/")[0])
    if hosted and not os.environ.get(hosted.key):
        parser.error(f"{hosted.key} is not set; fill it in .env")
    if not args.no_build:
        build_image()
    tasks = select(prepare(args.suite), args.tasks)
    RAW.mkdir(parents=True, exist_ok=True)
    label = f"-{args.label}" if args.label else ""
    path = RAW / f"{args.suite}-{slug(args.model)}{label}.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    done = {(r["task"], r["arm"], r["trial"]) for r in map(json.loads, lines)}
    # Interleave the arms, so that a slow hour at the provider hits all of them.
    plan = [(name, arm, number) for number in range(1, args.trials + 1) for name in tasks
            for arm in arms if (name, arm, number) not in done]
    typer.echo(f"{len(plan)} runs to do, {len(done)} already in {path.name}")
    for record in run_plan(plan, tasks, args.suite, args.model, args.jobs):
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record) + "\n")
        typer.echo(f"{record['task']:<22} {record['arm']:<15} #{record['trial']} "
                   f"{record['passed']}/{record['tests']} claimed={record.get('claimed')} "
                   f"{record.get('seconds', 0):.0f}s")


if __name__ == "__main__":
    main()
