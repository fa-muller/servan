"""Prometheus text exposition over the standard library's HTTP server."""
from __future__ import annotations

import sys
import threading
from collections import Counter
from collections.abc import Iterable, Mapping
from http.server import BaseHTTPRequestHandler, HTTPServer

from ..ledger.base import TaskRecord, TaskStatus
from .session import AgentSession

type Series = tuple[str, tuple[tuple[str, str], ...]]


def series(name: str, **labels: str) -> Series:
    return name, tuple(sorted(labels.items()))


def collect_samples(sessions: Iterable[AgentSession],
                    tasks: Iterable[TaskRecord]) -> dict[Series, float]:
    """Sum sessions that share labels; for context fill, report the fullest one."""
    samples: dict[Series, float] = {}

    def add(value: float, name: str, **labels: str) -> None:
        key = series(name, **labels)
        samples[key] = samples.get(key, 0) + value

    for session in sessions:
        labels = {"project": session.directory or "unknown",
                  "role": session.role or "unknown",
                  "model": session.model_alias or "unknown",
                  "provider": session.provider_id or "unknown"}
        add(int(session.busy), "servan_sessions_active", **labels)
        add(session.cost, "servan_cost_usd_total", **labels)
        add(session.tokens_in, "servan_tokens_total", kind="input", **labels)
        add(session.tokens_out, "servan_tokens_total", kind="output", **labels)
        add(session.tokens_cached, "servan_tokens_total", kind="cached", **labels)
        if session.fill is not None:
            key = series("servan_context_fill_ratio", **labels)
            samples[key] = max(samples.get(key, 0), session.fill)
    # bd knows more statuses than servan works with, and a project can add its own.
    counts = Counter(task.status or "unknown" for task in tasks)
    for status in sorted({*map(str, TaskStatus), *counts}):
        add(counts[status], "servan_beads", status=status)
    return samples


class MetricsRegistry:
    """Holds the latest poll. Each publish replaces the last, so ended sessions drop out."""

    def __init__(self) -> None:
        self._samples: Mapping[Series, float] = {}

    def publish(self, samples: Mapping[Series, float]) -> None:
        self._samples = dict(samples)

    def render(self) -> str:
        lines: list[str] = []
        previous = None
        for (name, labels), value in sorted(self._samples.items()):
            if name != previous:
                lines.append(f"# TYPE {name} gauge")
                previous = name
            label_text = ",".join(f'{key}="{_escape(text)}"' for key, text in labels)
            lines.append(f"{name}{{{label_text}}} {_format(value)}")
        return "\n".join(lines) + "\n"


class _OwnPortServer(HTTPServer):
    # With SO_REUSEADDR, Windows lets a second process listen on a port that is in use.
    allow_reuse_address = sys.platform != "win32"


class MetricsServer:
    """Serves GET /metrics from a background thread."""

    def __init__(self, registry: MetricsRegistry, host: str, port: int) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path != "/metrics":
                    self.send_error(404)
                    return
                body = registry.render().encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self._server = _OwnPortServer((host, port), Handler)
        self.port = self._server.server_port

    def start(self) -> None:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else repr(float(value))
