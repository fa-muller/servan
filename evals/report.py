"""Summarises raw results as markdown: uv run python evals/report.py evals/results/raw/*.jsonl"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import typer

BASELINE = "opencode"
RESAMPLES = 10_000

type Runs = list[dict]


def interval(successes: int, runs: int) -> tuple[float, float]:
    """95% Wilson interval, which stays sensible for few runs and for rates near 0 or 1."""
    z = 1.96
    rate = successes / runs
    centre = rate + z * z / (2 * runs)
    margin = z * math.sqrt(rate * (1 - rate) / runs + z * z / (4 * runs * runs))
    scale = 1 + z * z / runs
    return (centre - margin) / scale, (centre + margin) / scale


def paired_difference(arm: Runs, baseline: Runs, key: str) -> tuple[float, float, float] | None:
    """Mean difference per (task, trial) pair, with a bootstrap interval over tasks."""
    other = {(r["task"], r["trial"]): r for r in baseline}
    by_task: dict[str, list[float]] = defaultdict(list)
    for run in arm:
        match = other.get((run["task"], run["trial"]))
        if match:
            by_task[run["task"]].append(value(run, key) - value(match, key))
    if not by_task:
        return None
    # With one task there is nothing to resample but its trials.
    groups = list(by_task.values()) if len(by_task) > 1 else [[d] for d in by_task.popitem()[1]]
    rng = random.Random(0)
    means = sorted(mean(x for group in rng.choices(groups, k=len(groups)) for x in group)
                   for _ in range(RESAMPLES))
    return (mean(x for group in groups for x in group), means[int(0.025 * RESAMPLES)],
            means[int(0.975 * RESAMPLES)])


def value(run: dict, key: str) -> float:
    return run["passed"] / run["tests"] if key == "share" else float(run[key])


def tokens_read(run: dict) -> int:
    return int(run.get("tokens_in", 0) + run.get("tokens_cached", 0))


def table(runs: Runs) -> list[str]:
    arms: dict[str, Runs] = defaultdict(list)
    for run in runs:
        arms[run["arm"]].append(run)
    lines = ["| Arm | Runs | Solved (95% interval) | Hidden tests passed "
             "| Wrongly reported as done | Tokens read | Tokens written |",
             "|---|---|---|---|---|---|---|"]
    for arm, group in sorted(arms.items()):
        solved = sum(r["solved"] for r in group)
        low, high = interval(solved, len(group))
        false = sum(bool(r.get("claimed")) and not r["solved"] for r in group)
        lines.append(
            f"| {arm} | {len(group)} | {solved} ({low:.0%} to {high:.0%}) "
            f"| {mean(value(r, 'share') for r in group):.0%} | {false} "
            f"| {median(map(tokens_read, group)):,.0f} "
            f"| {median(r.get('tokens_out', 0) for r in group):,.0f} |")
    for arm, group in sorted(arms.items()):
        if arm == BASELINE or BASELINE not in arms:
            continue
        for key, label in (("solved", "solved tasks"), ("share", "hidden tests passed")):
            difference = paired_difference(group, arms[BASELINE], key)
            if difference:
                middle, low, high = (100 * x for x in difference)
                lines += ["", f"{arm} against {BASELINE}, {label}: {middle:+.0f} points "
                          f"(95% interval {low:+.0f} to {high:+.0f})."]
    timeouts = sum(r["outcome"] == "timeout" for r in runs)
    if timeouts:
        lines += ["", f"{timeouts} run(s) hit the time limit and count as unsolved."]
    return lines


def main() -> None:
    suites: dict[tuple[str, str], Runs] = defaultdict(list)
    for name in sys.argv[1:]:
        for line in Path(name).read_text(encoding="utf-8").splitlines():
            run = json.loads(line)
            suites[run["suite"], run["model"]].append(run)
    for (suite, model), runs in sorted(suites.items()):
        graded = [r for r in runs if r["tests"]]
        tasks = len({r["task"] for r in graded})
        typer.echo(f"### {suite}, {model}\n\n{tasks} task(s), medians for tokens.\n")
        if graded:
            typer.echo("\n".join(table(graded)) + "\n")
        if len(graded) < len(runs):
            typer.echo(f"{len(runs) - len(graded)} run(s) left out, no test count recorded.\n")


if __name__ == "__main__":
    main()
