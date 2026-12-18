"""Serves the registry to Prometheus over the standard library's HTTP server."""
from __future__ import annotations

import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from .metrics_registry import MetricsRegistry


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
