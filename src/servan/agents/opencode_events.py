"""The lines `opencode run --format json` prints, as far as servan needs them."""
from __future__ import annotations

from pydantic import BaseModel, ValidationError

from ..llm.usage import Usage
from .base import AgentError, AgentReply


class _Cache(BaseModel):
    read: int = 0
    write: int = 0


class _Tokens(BaseModel):
    input: int = 0
    output: int = 0
    reasoning: int = 0
    cache: _Cache = _Cache()


class _Part(BaseModel):
    text: str = ""
    tokens: _Tokens = _Tokens()
    cost: float = 0.0


class _ErrorData(BaseModel):
    message: str = ""


class _Error(BaseModel):
    name: str = "unknown error"
    data: _ErrorData = _ErrorData()


class _Event(BaseModel):
    type: str
    part: _Part = _Part()
    error: _Error = _Error()


def parse_events(output: str) -> AgentReply:
    texts: list[str] = []
    usage = Usage()
    for event in _events(output):
        match event.type:
            case "text":
                texts.append(event.part.text)
            case "step_finish":
                tokens = event.part.tokens
                usage += Usage(tokens.input + tokens.cache.write,
                               tokens.output + tokens.reasoning, tokens.cache.read,
                               event.part.cost)
            case "error":
                raise AgentError(f"opencode reported an error: {_reason(event.error)}")
    return AgentReply("\n".join(texts).strip(), usage)


def error_in(output: str) -> str | None:
    return next((_reason(event.error) for event in _events(output) if event.type == "error"), None)


def _reason(error: _Error) -> str:
    return error.data.message or error.name


def _events(output: str) -> list[_Event]:
    events: list[_Event] = []
    for line in output.splitlines():
        if not line.startswith("{"):
            continue  # plugins print to stdout as well
        try:
            events.append(_Event.model_validate_json(line))
        except ValidationError:
            continue
    return events

