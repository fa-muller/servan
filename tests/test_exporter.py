"""Reading OpenCode sessions and exporting them as metrics.

The fixtures were captured from OpenCode v1.18.15 and are replayed by a local server.
"""
import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from typer.testing import CliRunner

from servan.cli import app
from servan.config import ModelPrice, ModelSpec
from servan.ledger import TaskRecord
from servan.observability import (
    AgentSession,
    MetricsRegistry,
    MetricsServer,
    OpenCodeSessionSource,
    summarize,
)
from servan.observability.metrics_registry import collect_samples, series

FIXTURES = Path(__file__).parent / "fixtures" / "opencode"
MODELS = {"api/deepseek": ModelSpec(provider="deepseek", id="deepseek-v4-pro", ctx=131_072)}
BUSY = "ses_022ac3477ffelKpvTxFIwJCLRq"


@pytest.fixture
def opencode():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            path = self.path.partition("?")[0]
            if path == "/session":
                body = (FIXTURES / "sessions.json").read_bytes()
            elif path == "/session/status":
                body = json.dumps({BUSY: {"type": "busy"}}).encode()
            else:
                body = (FIXTURES / "messages.json").read_bytes()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", requests
    server.shutdown()


def test_source_maps_sessions(opencode, tmp_path):
    url, _ = opencode
    busy, idle = OpenCodeSessionSource(url, MODELS, tmp_path).sessions()
    assert busy.session_id == BUSY and busy.busy and not idle.busy
    assert busy.role == "build" and busy.provider_id == "deepseek"
    assert busy.model_alias == "api/deepseek" and busy.ctx == 131_072
    assert busy.tokens_in_context == 7_464 and busy.fill == pytest.approx(7_464 / 131_072)
    assert busy.cost == pytest.approx(0.003262935)
    assert busy.directory == "/home/dev/demo"
    assert idle.fill is None


def test_source_reads_messages_of_busy_sessions_only(opencode, tmp_path):
    url, requests = opencode
    OpenCodeSessionSource(url, MODELS, tmp_path).sessions()
    assert [path.partition("?")[0] for path in requests] == [
        "/session/status", "/session", f"/session/{BUSY}/message"]
    assert all("directory=" in path for path in requests)


def test_priced_usage_matches_what_the_server_charged(opencode, tmp_path):
    url, _ = opencode
    prices = {"api/deepseek": ModelPrice(input_per_m=0.435, output_per_m=0.87)}
    session = OpenCodeSessionSource(url, MODELS, tmp_path).sessions()[0]
    assert session.tokens_in == 7_427 and session.tokens_out == 24 + 13
    (line,) = summarize([session], prices)
    assert line.cost == pytest.approx(session.cost, rel=1e-5)


def test_source_leaves_unknown_models_unresolved(opencode, tmp_path):
    url, _ = opencode
    session = OpenCodeSessionSource(url, {}, tmp_path).sessions()[0]
    assert session.model_alias is None and session.fill is None


def _session(**fields):
    defaults = {"session_id": "s", "role": "build", "model_alias": "m", "provider_id": "p",
                "directory": "proj", "busy": True, "ctx": 10_000}
    return AgentSession(**(defaults | fields))


LABELS = {"project": "proj", "role": "build", "model": "m", "provider": "p"}


def test_samples_add_up_sessions_with_the_same_labels():
    samples = collect_samples([
        _session(cost=0.5, tokens_in=700, tokens_in_context=7_500),
        _session(cost=0.25, tokens_in=300, tokens_in_context=2_000),
        _session(cost=1.0, busy=False)], [])
    assert samples[series("servan_sessions_active", **LABELS)] == 2
    assert samples[series("servan_cost_usd_total", **LABELS)] == 1.75
    assert samples[series("servan_tokens_total", kind="input", **LABELS)] == 1_000
    assert samples[series("servan_context_fill_ratio", **LABELS)] == 0.75


def test_samples_count_beads_of_every_status():
    samples = collect_samples([], [TaskRecord(id="1", status="open"),
                                   TaskRecord(id="2", status="open")])
    assert samples[series("servan_beads", status="open")] == 2
    assert samples[series("servan_beads", status="closed")] == 0


def test_beads_in_a_status_servan_does_not_know_are_still_counted():
    samples = collect_samples([], [TaskRecord(id="1", status="deferred"), TaskRecord(id="2")])
    assert samples[series("servan_beads", status="deferred")] == 1
    assert samples[series("servan_beads", status="unknown")] == 1


def test_render_is_sorted_prometheus_text():
    registry = MetricsRegistry()
    registry.publish({series("servan_sessions_active", role="b", project="C:\\p"): 1,
                      series("servan_context_fill_ratio", project="p"): 0.75})
    assert registry.render() == (
        "# TYPE servan_context_fill_ratio gauge\n"
        'servan_context_fill_ratio{project="p"} 0.75\n'
        "# TYPE servan_sessions_active gauge\n"
        'servan_sessions_active{project="C:\\\\p",role="b"} 1\n')


def test_ended_sessions_disappear_from_the_export():
    registry = MetricsRegistry()
    registry.publish(collect_samples([_session()], []))
    registry.publish(collect_samples([], []))
    assert "servan_sessions_active" not in registry.render()


def test_server_exposes_the_registry():
    registry = MetricsRegistry()
    registry.publish({series("servan_beads", status="open"): 3})
    server = MetricsServer(registry, "127.0.0.1", 0)
    server.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.port}/metrics") as response:
            assert b'servan_beads{status="open"} 3' in response.read()
    finally:
        server.stop()


def test_cli_watch_exits_2_when_another_watch_has_the_port(cfg_dir):
    other = MetricsServer(MetricsRegistry(), "127.0.0.1", 0)
    other.start()
    try:
        result = CliRunner().invoke(app, ["watch", "--port", str(other.port),
                                          "--server", "http://127.0.0.1:1"])
    finally:
        other.stop()
    assert result.exit_code == 2
    assert "cannot bind metrics port" in result.output
