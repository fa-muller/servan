"""Runs inside a container without network: hidden tests against the finished project."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def main() -> None:
    # Only the product code is graded. Tests and pytest settings of the agent stay behind.
    grade = Path("/tmp/grade")
    shutil.copytree("/out/work", grade / "project", ignore=shutil.ignore_patterns(
        "conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml", "tests",
        "*_test.py"))
    shutil.copytree("/hidden", grade / "hidden")
    report = grade / "report.xml"
    results: dict[str, bool] = {}
    try:
        subprocess.run([sys.executable, "-m", "pytest", "-q", "--import-mode=importlib",
                        "--continue-on-collection-errors",
                        f"--junitxml={report}", "--rootdir", str(grade / "hidden"),
                        str(grade / "hidden")], cwd=grade, check=False, timeout=600,
                       env={"PYTHONPATH": str(grade / "project"),
                            "PATH": "/usr/local/bin:/usr/bin:/bin"})
    except subprocess.TimeoutExpired:
        # Code that never returns has failed its tests. A container that dies here would look
        # like a broken grader, and the run would be repeated instead of counted.
        Path("/out/grade.json").write_text("{}")
        return
    for case in ET.parse(report).iter("testcase"):
        bad = any(case.find(tag) is not None for tag in ("failure", "error"))
        if case.get("classname"):  # a file that cannot be loaded is reported without one
            results[f"{case.get('classname')}::{case.get('name')}"] = not bad
    Path("/out/grade.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
