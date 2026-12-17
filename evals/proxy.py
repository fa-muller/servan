"""One door to the model for every arm.

The containers get an address on the host instead of an API key. The proxy adds the key and the
model settings of the experiment, waits out rate limits, and counts tokens per run from what the
provider reports, so that no arm is measured by its own bookkeeping.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from collections.abc import Mapping
from http.client import HTTPResponse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

RETRY_STATUS = {429, 500, 502, 503, 504}
WAITS = (5, 15, 45, 90)


class Upstream(BaseModel):
    model_config = ConfigDict(frozen=True)

    base_url: str
    key: str = "none"
    options: dict[str, JsonValue] = {}


class _Details(BaseModel):
    cached_tokens: int | None = None


class _Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    prompt_tokens_details: _Details | None = None


class _Chunk(BaseModel):
    usage: _Usage | None = None


class Meter(BaseModel):
    """What one run used. `largest_prompt` shows how much of the window an arm needs."""
    requests: int = 0
    tokens_in: int = 0
    tokens_cached: int = 0
    tokens_out: int = 0
    largest_prompt: int = 0

    def add(self, usage: _Usage) -> None:
        cached = (usage.prompt_tokens_details or _Details()).cached_tokens or 0
        self.requests += 1
        self.tokens_in += usage.prompt_tokens - cached
        self.tokens_cached += cached
        self.tokens_out += usage.completion_tokens
        self.largest_prompt = max(self.largest_prompt, usage.prompt_tokens)


class Proxy:
    """Serves http://127.0.0.1:<port>/<run>/v1 and forwards to the upstream."""

    def __init__(self, upstream: Upstream) -> None:
        self._upstream = upstream
        self._meters: dict[str, Meter] = defaultdict(Meter)
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self.port = self._server.server_port

    def __enter__(self) -> Proxy:
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()

    def take(self, run: str) -> Meter:
        """The meter of a run, which starts again at zero."""
        with self._lock:
            return self._meters.pop(run, Meter())

    def _count(self, run: str, payload: bytes) -> None:
        try:
            usage = _Chunk.model_validate_json(payload).usage
        except ValidationError:
            return
        if usage:
            with self._lock:
                self._meters[run].add(usage)

    def _open(self, path: str, body: Mapping[str, JsonValue]) -> HTTPResponse:
        request = urllib.request.Request(
            f"{self._upstream.base_url}/{path}", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "servan-evals",
                     "Authorization": f"Bearer {self._upstream.key}"})
        for wait in (*WAITS, None):
            try:
                response: HTTPResponse = urllib.request.urlopen(request, timeout=600)
                return response
            except urllib.error.HTTPError as exc:
                if wait is None or exc.code not in RETRY_STATUS:
                    raise
                time.sleep(wait)
        raise AssertionError("the last attempt returns or raises")

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"  # chunks, so that clients see where a stream ends

            def do_POST(self) -> None:
                _, run, _, path = self.path.split("/", 3)
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                body |= proxy._upstream.options
                if body.get("stream"):
                    body["stream_options"] = {"include_usage": True}
                try:
                    with proxy._open(path, body) as response:
                        self.send_response(response.status)
                        self.send_header("Content-Type", response.headers["Content-Type"])
                        self.send_header("Transfer-Encoding", "chunked")
                        self.end_headers()
                        self._relay(run, response, bool(body.get("stream")))
                except urllib.error.HTTPError as exc:
                    detail = exc.read()
                    self.send_response(exc.code)
                    self.send_header("Content-Length", str(len(detail)))
                    self.end_headers()
                    self.wfile.write(detail)

            def _relay(self, run: str, response: HTTPResponse, stream: bool) -> None:
                if not stream:
                    payload = response.read()
                    proxy._count(run, payload)
                    self._chunk(payload)
                    self._chunk(b"")
                    return
                last = b""
                for line in response:
                    self._chunk(line)
                    if line.startswith(b"data: {") and b'"usage"' in line:
                        last = line
                # Some providers repeat a growing usage in every chunk; the last one counts.
                proxy._count(run, last.removeprefix(b"data:").strip())
                self._chunk(b"")

            def _chunk(self, data: bytes) -> None:
                self.wfile.write(b"%X\r\n%s\r\n" % (len(data), data))
                self.wfile.flush()

            def log_message(self, *args: object) -> None:
                pass

        return Handler
