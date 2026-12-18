"""Summarises raw results as markdown: uv run python evals/report.py evals/results/raw/*.jsonl"""
from __future__ import annotations

import glob
import math
import random
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from statistics import mean, median

import typer
from pydantic import BaseModel, ConfigDict

BASELINE = "opencode"
RESAMPLES = 10_000


class Run(BaseModel):
    """One line of a results file. A run that hit the time limit has no token counts."""
    model_config = ConfigDict(extra="ignore", frozen=True)

    suite: str
    model: str
    task: str
    arm: str
    trial: int
    outcome: str
    solved: bool
    passed: int
    tests: int
    claimed: bool = False
    tokens_in: int | None = None
    tokens_out: int | None = None
    tokens_cached: int = 0

    @property
    def share(self) -> float:
        return self.passed / self.tests

    @property
    def tokens_read(self) -> int | None:
        return None if self.tokens_in is None else self.tokens_in + self.tokens_cached


def interval(successes: int, runs: int) -> tuple[float, float]:
    """95% Wilson interval, which stays sensible for few runs and for rates near 0 or 1."""
    z = 1.96
    rate = successes / runs
    centre = rate + z * z / (2 * runs)
    margin = z * math.sqrt(rate * (1 - rate) / runs + z * z / (4 * runs * runs))
    scale = 1 + z * z / runs
    return (centre - margin) / scale, (centre + margin) / scale


def paired_difference(arm: list[Run], baseline: list[Run],
                      score: Callable[[Run], float]) -> tuple[float, float, float] | None:
    """Mean difference per (task, trial) pair, with a bootstrap interval over tasks."""
    other = {(run.task, run.trial): run for run in baseline}
    by_task: dict[str, list[float]] = defaultdict(list)
    for run in arm:
        match = other.get((run.task, run.trial))
        if match:
            by_task[run.task].append(score(run) - score(match))
    if not by_task:
        return None
    # With one task there is nothing to resample but its trials.
    groups = list(by_task.values()) if len(by_task) > 1 else [[d] for d in by_task.popitem()[1]]
    rng = random.Random(0)
    means = sorted(mean(x for group in rng.choices(groups, k=len(groups)) for x in group)
                   for _ in range(RESAMPLES))
    return (mean(x for group in groups for x in group), means[int(0.025 * RESAMPLES)],
            means[int(0.975 * RESAMPLES)])


def typical(counts: Iterable[int | None]) -> str:
    """The median of the runs that were counted."""
    known = [count for count in counts if count is not None]
    return f"{median(known):,.0f}" if known else "n/a"


def table(runs: list[Run]) -> list[str]:
    arms: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        arms[run.arm].append(run)
    lines = ["| Arm | Runs | Solved (95% interval) | Hidden tests passed "
             "| Wrongly reported as done | Tokens read | Tokens written |",
             "|---|---|---|---|---|---|---|"]
    for arm, group in sorted(arms.items()):
        solved = sum(run.solved for run in group)
        low, high = interval(solved, len(group))
        false = sum(run.claimed and not run.solved for run in group)
        lines.append(
            f"| {arm} | {len(group)} | {solved} ({low:.0%} to {high:.0%}) "
            f"| {mean(run.share for run in group):.0%} | {false} "
            f"| {typical(run.tokens_read for run in group)} "
            f"| {typical(run.tokens_out for run in group)} |")
    scores: tuple[tuple[str, Callable[[Run], float]], ...] = (
        ("solved tasks", lambda run: float(run.solved)),
        ("hidden tests passed", lambda run: run.share))
    for arm, group in sorted(arms.items()):
        if arm == BASELINE or BASELINE not in arms:
            continue
        for label, score in scores:
            difference = paired_difference(group, arms[BASELINE], score)
            if difference:
                middle, low, high = (100 * x for x in difference)
                lines += ["", f"{arm} against {BASELINE}, {label}: {middle:+.0f} points "
                          f"(95% interval {low:+.0f} to {high:+.0f})."]
    timeouts = sum(run.outcome == "timeout" for run in runs)
    if timeouts:
        lines += ["", f"{timeouts} run(s) hit the time limit and count as unsolved."]
    return lines


def result_files(pattern: str) -> list[Path]:
    """PowerShell and cmd pass a wildcard on as it is."""
    found = [Path(pattern)] if Path(pattern).is_file() else sorted(map(Path, glob.glob(pattern)))
    if not found:
        raise SystemExit(f"no results file matches {pattern}")
    return found


def main() -> None:
    suites: dict[tuple[str, str], list[Run]] = defaultdict(list)
    for path in (path for pattern in sys.argv[1:] for path in result_files(pattern)):
        for line in path.read_text(encoding="utf-8").splitlines():
            run = Run.model_validate_json(line)
            suites[run.suite, run.model].append(run)
    for (suite, model), runs in sorted(suites.items()):
        graded = [run for run in runs if run.tests]
        tasks = len({run.task for run in graded})
        typer.echo(f"### {suite}, {model}\n\n{tasks} task(s), medians for tokens.\n")
        if graded:
            typer.echo("\n".join(table(graded)) + "\n")
        if len(graded) < len(runs):
            typer.echo(f"{len(runs) - len(graded)} run(s) left out, no test count recorded.\n")


if __name__ == "__main__":
    main()
