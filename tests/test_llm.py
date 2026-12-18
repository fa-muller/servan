"""Talking to an OpenAI-compatible server."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from servan.config import ConfigError, ModelPrice, ProviderConfig
from servan.llm import LlmError, Message, OpenAIChatModel, Usage

ASK = [Message(role="user", content="hi")]
USAGE = {"prompt_tokens": 100, "completion_tokens": 20,
         "prompt_tokens_details": {"cached_tokens": 60}}


def sse(*chunks):
    return b"".join(b"data: " + json.dumps(chunk).encode() + b"\n\n" for chunk in chunks)


def delta(text=None, reason=None):
    return {"choices": [{"delta": {"content": text}, "finish_reason": reason}]}


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        answer, status, requests, extra = b"", 200, [], {}

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            self.requests.append((dict(self.headers), json.loads(self.rfile.read(length))))
            self.send_response(self.status)
            for name, value in self.extra.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(self.answer)

        def log_message(self, *args):
            pass

    Handler.requests = []
    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield Handler, ProviderConfig(kind="openai-compatible", api_key="k",
                                  base_url=f"http://127.0.0.1:{http.server_port}/v1")
    http.shutdown()


def test_streamed_answer_with_usage_and_cost(server):
    handler, provider = server
    handler.answer = sse(delta(), delta("Hel"), delta("lo"), delta(None, "stop"),
                         {"choices": [], "usage": USAGE}) + b"data: [DONE]\n\n"
    price = ModelPrice(input_per_m=1e6, output_per_m=0, cached_per_m=0)
    completion = OpenAIChatModel(provider, "m", price).complete(ASK, 50)
    assert completion.text == "Hello" and not completion.truncated
    assert completion.usage == Usage(40, 20, 60, 40.0)
    ((headers, body),) = handler.requests
    assert headers["Authorization"] == "Bearer k"
    assert body["model"] == "m" and body["max_tokens"] == 50 and body["stream"]


def test_length_limit_is_reported(server):
    handler, provider = server
    handler.answer = sse(delta("half"), delta(None, "length"))
    assert OpenAIChatModel(provider, "m").complete(ASK, 5).truncated


@pytest.mark.parametrize(("status", "answer", "reason"), [
    (500, b"model crashed", "answered 500: model crashed"),
    (200, sse(delta("half an ans")), "in the middle"),
    (200, b"data: {broken\n\n", "unexpected answer.*Invalid JSON[^{]*$"),
    (200, b'{"error": {"message": "insufficient balance", "code": 402}}', "insufficient balance"),
    (200, sse(delta("half"), {"error": {"message": "upstream overloaded"}}), "upstream overloaded"),
    (200, sse({"error": "rate limited"}), "rate limited")])
def test_bad_answers_raise(server, status, answer, reason):
    handler, provider = server
    handler.status, handler.answer = status, answer
    with pytest.raises(LlmError, match=reason):
        OpenAIChatModel(provider, "m").complete(ASK, 5)


def test_connection_that_breaks_inside_a_chunk_is_an_llm_error(server):
    handler, provider = server
    handler.extra = {"Transfer-Encoding": "chunked"}
    handler.answer = b"400\r\n" + sse(delta("half"))
    with pytest.raises(LlmError, match="broke"):
        OpenAIChatModel(provider, "m").complete(ASK, 5)


def test_configuration_problems_are_named(monkeypatch):
    with pytest.raises(ConfigError, match="openai-compatible"):
        OpenAIChatModel(ProviderConfig(kind="builtin"), "m")
    monkeypatch.delenv("NO_SUCH_KEY", raising=False)
    provider = ProviderConfig(kind="openai-compatible", base_url="http://127.0.0.1:1",
                              api_key_env="NO_SUCH_KEY")
    with pytest.raises(ConfigError, match="NO_SUCH_KEY"):
        OpenAIChatModel(provider, "m").complete(ASK, 5)


def test_model_that_rejects_a_temperature_is_asked_without_it(server):
    """Claude models answer 400 to any sampling parameter."""
    handler, provider = server

    def do_post(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append(body)
        rejected = "temperature" in body
        self.send_response(400 if rejected else 200)
        self.end_headers()
        self.wfile.write(b"temperature is not supported" if rejected
                         else sse(delta("ok"), delta(None, "stop")))

    handler.do_POST = do_post
    assert OpenAIChatModel(provider, "m").complete(ASK, 5, temperature=1.0).text == "ok"
    assert ["temperature" in body for body in handler.requests] == [True, False]
