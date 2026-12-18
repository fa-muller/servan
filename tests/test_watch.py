"""The context warden and the daemon around it."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fakes import FakeLedger, FakeSource, FixedClock
from typer.testing import CliRunner

from servan.cli import app
from servan.config import WardenSettings
from servan.ledger import TaskRecord
from servan.observability import (
    AgentSession,
    ContextWarden,
    MetricsRegistry,
    OpenCodeSessionControl,
    OpenCodeSessionSource,
    SessionControl,
    WardenActionKind,
    WatchDaemon,
    WatchError,
)
from servan.observability import daemon as daemon_module

CLAIMED = TaskRecord(id="bd-1", status="in_progress")


def _session(tokens, ctx=10_000, session_id="s1", busy=True):
    return AgentSession(session_id=session_id, role="engineer", model_alias="local/coder",
                        directory="proj", busy=busy, tokens_in_context=tokens, ctx=ctx)


class FakeControl(SessionControl):
    def __init__(self):
        self.respawned = []

    def respawn(self, session, note):
        self.respawned.append((session, note))


def _daemon(sessions, tasks=(CLAIMED,), clock=None, poll_seconds=0):
    source, ledger, control = FakeSource(sessions), FakeLedger(tasks), FakeControl()
    warden = ContextWarden(WardenSettings(soft=0.7, hard=0.85))
    return WatchDaemon(source, warden, ledger, control, MetricsRegistry(), clock or FixedClock(),
                       poll_seconds=poll_seconds), source, ledger, control


def test_checkpoint_annotates_the_claimed_bead():
    daemon, _, ledger, control = _daemon([_session(7_500)])
    assert [a.kind for a in daemon.poll_once()] == [WardenActionKind.CHECKPOINT]
    ((bead_id, note),) = ledger.notes
    assert bead_id == "bd-1" and "progress note" in note and "75%" in note
    assert control.respawned == []


def test_checkpoint_is_requested_once_per_climb():
    daemon, source, ledger, _ = _daemon([_session(7_500)])
    daemon.poll_once()
    daemon.poll_once()
    assert len(ledger.notes) == 1
    source.current = [_session(2_000)]
    daemon.poll_once()
    source.current = [_session(7_600)]
    daemon.poll_once()
    assert len(ledger.notes) == 2


def test_reboot_tells_the_new_session_which_bead_to_resume():
    daemon, _, ledger, control = _daemon([_session(9_000)])
    assert [a.kind for a in daemon.poll_once()] == [WardenActionKind.REBOOT]
    ((session, note),) = control.respawned
    assert session.session_id == "s1" and "bd show bd-1" in note
    assert ledger.notes == []


@pytest.mark.parametrize("session", [
    _session(1_000), _session(10**9, ctx=None), _session(None), _session(9_900, busy=False)],
    ids=["below the limit", "unknown context size", "unknown fill", "idle"])
def test_sessions_left_alone(session):
    daemon, _, ledger, control = _daemon([session])
    assert daemon.poll_once() == []
    assert ledger.notes == [] and control.respawned == []


@pytest.mark.parametrize("tasks", [(), (CLAIMED, TaskRecord(id="bd-2", status="in_progress"))],
                         ids=["none claimed", "two claimed"])
def test_no_session_is_replaced_without_one_clear_bead(tasks):
    daemon, _, ledger, control = _daemon([_session(9_000), _session(7_500, session_id="s2")],
                                         tasks)
    assert daemon.poll_once() == []
    assert ledger.notes == [] and control.respawned == []


def test_daemon_survives_a_blip_but_not_an_outage(monkeypatch):
    daemon, source, *_ = _daemon([])
    outcomes = iter([WatchError("blip"), [], *[WatchError("down")] * 3])
    polls = []

    def sessions():
        outcome = next(outcomes)
        polls.append(outcome)
        if isinstance(outcome, WatchError):
            raise outcome
        return outcome

    monkeypatch.setattr(source, "sessions", sessions)
    with pytest.raises(WatchError, match="down"):
        daemon.serve_forever()
    assert len(polls) == 2 + daemon_module.MAX_FAILED_POLLS


def test_daemon_waits_after_every_poll_it_survives(monkeypatch):
    clock = FixedClock()
    daemon, source, *_ = _daemon([], clock=clock, poll_seconds=5)
    outcomes = iter([[], WatchError("blip"), []])

    def sessions():
        outcome = next(outcomes, WatchError("down"))
        if isinstance(outcome, WatchError):
            raise outcome
        return outcome

    monkeypatch.setattr(source, "sessions", sessions)
    with pytest.raises(WatchError, match="down"):
        daemon.serve_forever()
    assert clock.sleeps == [5] * (3 + daemon_module.MAX_FAILED_POLLS - 1)


def test_warden_limits_must_be_ordered():
    with pytest.raises(ValueError, match="soft must be below hard"):
        WardenSettings(soft=0.9, hard=0.8)


def test_source_names_the_fix_when_the_server_is_down(tmp_path):
    with pytest.raises(WatchError, match="opencode serve"):
        OpenCodeSessionSource("http://127.0.0.1:1", {}, tmp_path, timeout=0.5).sessions()


def test_server_address_that_is_no_url_is_a_watch_error(tmp_path):
    with pytest.raises(WatchError, match="not-a-url"):
        OpenCodeSessionSource("not-a-url", {}, tmp_path).sessions()


def test_answer_that_breaks_off_is_a_failed_poll(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"400\r\n[")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(WatchError, match="cannot poll"):
            OpenCodeSessionSource(f"http://127.0.0.1:{server.server_port}", {}, tmp_path).sessions()
    finally:
        server.shutdown()


@pytest.fixture
def recording_server():
    """Answers like OpenCode and records each request; `fail_on` makes one path break."""
    class Handler(BaseHTTPRequestHandler):
        calls: list = []  # noqa: RUF012
        fail_on = None
        created = b'{"id": "ses_new"}'

        def _answer(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if length else None
            self.calls.append((self.command, self.path, body))
            if self.fail_on and self.fail_on in self.path:
                self.send_error(500)
                return
            self.send_response(200)
            self.end_headers()
            if self.command == "POST" and self.path.startswith("/session?"):
                self.wfile.write(self.created)

        do_POST = do_DELETE = _answer

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", Handler
    server.shutdown()


def test_respawn_stays_in_the_project_and_deletes_last(recording_server):
    url, handler = recording_server
    OpenCodeSessionControl(url).respawn(_session(9_000), "resume bd-1")
    assert handler.calls == [
        ("POST", "/session/s1/abort?directory=proj", None),
        ("POST", "/session?directory=proj", {"title": "warden respawn: engineer"}),
        ("POST", "/session/ses_new/prompt_async?directory=proj",
         {"agent": "engineer", "parts": [{"type": "text", "text": "resume bd-1"}]}),
        ("DELETE", "/session/s1?directory=proj", None),
    ]


def test_failed_respawn_keeps_the_old_session(recording_server):
    url, handler = recording_server
    handler.fail_on = "prompt_async"
    with pytest.raises(WatchError, match="respawn of s1 stopped at POST"):
        OpenCodeSessionControl(url).respawn(_session(9_000), "note")
    assert all(method != "DELETE" for method, *_ in handler.calls)


def test_respawn_stops_when_opencode_does_not_name_the_new_session(recording_server):
    url, handler = recording_server
    handler.created = b""
    with pytest.raises(WatchError, match="respawn of s1 stopped"):
        OpenCodeSessionControl(url).respawn(_session(9_000), "note")
    assert [method for method, *_ in handler.calls] == ["POST", "POST"]


def test_cli_watch_once_reports_actions(cfg_dir, monkeypatch):
    cli_module = sys.modules["servan.cli.app"]
    monkeypatch.setattr(cli_module, "OpenCodeSessionSource",
                        lambda base_url, models, project: FakeSource([_session(7_500)]))
    monkeypatch.setattr(cli_module, "BeadsLedger", lambda root, runner: FakeLedger([CLAIMED]))
    result = CliRunner().invoke(app, ["watch", "--once", "--server", "http://unused"])
    assert result.exit_code == 0, result.output
    assert "checkpoint: s1" in result.output


def test_cli_watch_once_exits_2_when_server_down(cfg_dir):
    result = CliRunner().invoke(app, ["watch", "--once", "--server", "http://127.0.0.1:1"])
    assert result.exit_code == 2
    assert "opencode serve" in result.output
