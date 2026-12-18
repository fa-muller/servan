"""The ledger as a wiki page and as JSON."""
import importlib
import json
from datetime import UTC, datetime, timedelta

import pytest
from fakes import FakeLedger, FixedClock
from typer.testing import CliRunner

from servan.cli.app import app
from servan.errors import MissingToolError, ProcessError
from servan.ledger import BeadsLedger, LedgerError, TaskRecord
from servan.status import StatusService

READY = [TaskRecord(id="bd-b2", status="open", priority=2, title="Ready two"),
         TaskRecord(id="bd-a1", status="open", priority=1, title="Ready one")]
TASKS = [*READY,
         TaskRecord(id="bd-c3", status="open", priority=4, title="Someday"),
         TaskRecord(id="bd-d4", status="in_progress", priority=1, title="WIP"),
         TaskRecord(id="bd-e5", status="closed", priority=4, title="Done")]


class BdOutput:
    """A runner that answers every bd command with the same text or error."""

    def __init__(self, answer):
        self._answer = answer
        self.commands = []

    def run(self, *argv, cwd=None, **_):
        self.commands.append(argv)
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


def test_writes_fenced_sections(tmp_path):
    target = StatusService(FakeLedger(TASKS, READY), FixedClock()).write(tmp_path)
    assert target == tmp_path / "wiki" / "status.md"
    text = target.read_text(encoding="utf-8")
    assert text.startswith("---\ntype: status\ntitle: Status\n"
                           "timestamp: 2026-08-07\nstatus: current\n---")
    assert "_generated 2026-08-07 08:57 UTC" in text
    backlog, ready, in_flight, closed = text.split("\n## ")[1:]
    assert backlog == "Backlog (p4)\n\n```\nbd-c3  p4  open  Someday\n```\n"
    assert ready.index("bd-a1") < ready.index("bd-b2")
    assert "bd-d4  p1  in_progress  WIP" in in_flight
    assert "bd-e5  p4  closed  Done" in closed


def test_empty_sections_still_fenced(tmp_path):
    text = StatusService(FakeLedger(), FixedClock()).write(tmp_path).read_text(encoding="utf-8")
    assert text.count("```") == 8
    assert "## Ready\n\n```\n```" in text


def test_recently_closed_goes_by_date_not_by_id(tmp_path):
    start = datetime(2026, 8, 1, tzinfo=UTC)
    tasks = [TaskRecord(id=f"bd-{99 - day}", status="closed", closed_at=start + timedelta(day))
             for day in range(25)]
    snapshot = StatusService(FakeLedger(tasks), FixedClock()).collect()
    closed = [record.id for record in snapshot.sections[-1].records]
    assert len(closed) == 20
    assert closed[0] == "bd-75" and "bd-99" not in closed


def test_bd_not_installed_exits_2_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(importlib.import_module("servan.cli.app"), "SubprocessRunner",
                        lambda: BdOutput(MissingToolError("`bd` not found on PATH")))
    result = CliRunner().invoke(app, ["status", "--project", str(tmp_path)])
    assert result.exit_code == 2
    assert "install Beads" in result.output
    assert not (tmp_path / "wiki").exists()


def test_json_output_for_dashboards(tmp_path, monkeypatch):
    cli = importlib.import_module("servan.cli.app")
    monkeypatch.setattr(cli, "BeadsLedger", lambda root, runner: FakeLedger(TASKS, READY))
    monkeypatch.setattr(cli, "SystemClock", FixedClock)
    result = CliRunner().invoke(app, ["status", "-p", str(tmp_path), "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["generated"] == "2026-08-07T08:57:00+00:00"
    assert list(data["sections"]) == ["backlog", "ready", "in_flight", "closed"]
    assert data["sections"]["ready"][0] == {
        "id": "bd-a1", "title": "Ready one", "status": "open", "priority": 1}
    assert not (tmp_path / "wiki").exists()


def test_ledger_asks_bd_for_every_task(tmp_path):
    runner = BdOutput('[{"id": "x-1", "title": "naïve → retry", "status": "closed",'
                      ' "closed_at": "2026-08-07T17:54:20Z", "new_bd_field": 1}]')
    (task,) = BeadsLedger(tmp_path, runner).tasks()
    assert task.title == "naïve → retry" and task.closed_at.year == 2026
    assert runner.commands == [("bd", "list", "--all", "--limit", "0", "--json")]


def test_ledger_sends_the_closing_reason_on_stdin(tmp_path):
    """Where no shell and no .cmd shim reads it. `bd update` has no such route for notes."""
    sent = []

    class Bd:
        def run(self, *argv, cwd=None, stdin="", **_):
            sent.append((argv, stdin))
            return ""

    BeadsLedger(tmp_path, Bd()).close("x-1", "2 passed & 100% done\nsecond line")
    assert sent == [(("bd", "close", "x-1", "--reason-file", "-", "--json"),
                     "2 passed & 100% done\nsecond line")]


def test_ledger_error_is_the_first_line_of_what_bd_said(tmp_path):
    class Bd:
        def run(self, *argv, **_):
            raise ProcessError("`bd list` failed (1): Error: no beads database found\n"
                               "Hint: run 'bd where' to inspect\n      or set BEADS_DIR")

    with pytest.raises(LedgerError) as error:
        BeadsLedger(tmp_path, Bd()).tasks()
    assert str(error.value) == "`bd list` failed (1): Error: no beads database found"


@pytest.mark.parametrize("answer", ["not json", '{"unexpected": true}',
                                    ProcessError("unknown flag: --all")])
def test_unusable_bd_answers_are_ledger_errors(tmp_path, answer):
    with pytest.raises(LedgerError):
        BeadsLedger(tmp_path, BdOutput(answer)).tasks()
