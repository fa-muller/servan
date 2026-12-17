"""Takes inventory of a repository without a model or the network."""
from __future__ import annotations

import json
import pathlib
import re
from collections import Counter
from pathlib import PurePosixPath

from ..abstractions import Clock, ProcessRunner
from ..errors import ProcessError
from ..files import project_files, read_source, write_text
from ..logging_setup import get_logger
from .manifests import PARSERS, parse_manifest
from .report import FileSize, GitStats, SurveyReport, render_markdown

_log = get_logger("survey.collector")

MAX_TREE_DEPTH = 3
TOP_CHANGED = 20
LARGEST = 10
_MARKERS = re.compile(r"\b(TODO|FIXME)\b")
_TEST_FILE = re.compile(r"(^test_.+|.+(_test\.(py|go)|\.test\.(ts|tsx|js|jsx)))$")


class SurveyCollector:
    def __init__(self, runner: ProcessRunner, clock: Clock) -> None:
        self._runner = runner
        self._clock = clock

    def collect(self, root: pathlib.Path) -> SurveyReport:
        root = root.resolve()
        files = project_files(root, self._runner)
        loc: Counter[str] = Counter()
        markers: Counter[str] = Counter()
        marker_files: dict[str, int] = {}
        manifests: dict[str, list[str]] = {}
        entry_points = [f"{rel} (__main__ module)" for rel in files
                        if rel.endswith("__main__.py")]
        for rel in files:
            text = read_source(root / rel)
            if text is None:
                continue
            path = PurePosixPath(rel)
            loc[path.suffix.lower() or "(none)"] += len(text.splitlines())
            hits = _MARKERS.findall(text)
            if hits:
                markers.update(hits)
                marker_files[rel] = len(hits)
            if path.name in PARSERS:
                try:
                    manifest = parse_manifest(path.name, text)
                except ValueError as exc:
                    _log.warning("cannot parse %s: %s", rel, exc)
                    manifests[rel] = ["(could not be parsed)"]
                    continue
                manifests[rel] = manifest.dependencies
                entry_points += [f"{entry} ({rel})" for entry in manifest.entry_points]
        sizes = [(rel, (root / rel).stat().st_size) for rel in files]
        sizes.sort(key=lambda item: (-item[1], item[0]))
        return SurveyReport(
            root=root.name,
            file_tree=[rel for rel in files if len(PurePosixPath(rel).parts) <= MAX_TREE_DEPTH],
            loc_by_extension=dict(_most_common(loc)),
            manifests=manifests,
            entry_points=sorted(entry_points),
            test_dirs=_test_dirs(files),
            test_files=sum(1 for rel in files if _TEST_FILE.match(PurePosixPath(rel).name)),
            git=self._git_stats(root),
            todos=markers["TODO"],
            fixmes=markers["FIXME"],
            marker_files=marker_files,
            largest_files=[FileSize(path=rel, size=size) for rel, size in sizes[:LARGEST]],
        )

    def write(self, report: SurveyReport,
              out_dir: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
        markdown, data = out_dir / "inventory.md", out_dir / "inventory.json"
        write_text(markdown, render_markdown(report, self._clock.now().isoformat()))
        write_text(data, json.dumps(report.model_dump(), indent=2, sort_keys=True) + "\n")
        return markdown, data

    def _git_stats(self, root: pathlib.Path) -> GitStats | None:
        """None outside git and in a repository without commits."""
        try:
            authors = self._runner.run("git", "log", "--format=%ae", cwd=root).splitlines()
            names = self._runner.run("git", "log", "--format=", "--name-only", "-z", cwd=root)
        except ProcessError:
            return None
        changed = Counter(name.strip() for name in names.split("\0") if name.strip())
        return GitStats(commits=len(authors), contributors=len(set(authors)),
                        top_changed=[name for name, _ in _most_common(changed)[:TOP_CHANGED]])


def _most_common(counts: Counter[str]) -> list[tuple[str, int]]:
    """Like Counter.most_common, with ties in name order."""
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def _test_dirs(files: list[str]) -> list[str]:
    parents = {parent for rel in files for parent in PurePosixPath(rel).parents}
    return sorted(str(parent) for parent in parents if parent.name in ("tests", "test"))
