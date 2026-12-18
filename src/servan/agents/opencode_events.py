"""The lines `opencode run --format json` prints, as far as servan needs them."""
from __future__ import annotations

from pydantic import BaseModel, Field, JsonValue, ValidationError, ValidationInfo, field_validator

from ..llm.usage import Usage
from .base import AgentError, AgentReply


class _Line(BaseModel):
    """OpenCode writes `null` where it has nothing to say. The default stands in for it."""

    @field_validator("*", mode="before")
    @classmethod
    def _default_for_null(cls, value: object, info: ValidationInfo) -> object:
        field = cls.model_fields[info.field_name or ""]
        if value is None and not field.is_required():
            return field.get_default(call_default_factory=True)
        return value


class _Cache(_Line):
    read: int = 0
    write: int = 0


class _Tokens(_Line):
    input: int = 0
    output: int = 0
    reasoning: int = 0
    total: int = 0
    cache: _Cache = _Cache()


class Metered(_Line):
    """What OpenCode has counted for a step, a message or a whole session."""
    tokens: _Tokens = _Tokens()
    cost: float = 0.0

    @property
    def usage(self) -> Usage:
        # OpenCode reports cache reads and writes outside `input`, reasoning outside `output`.
        tokens = self.tokens
        return Usage(tokens.input + tokens.cache.write, tokens.output + tokens.reasoning,
                     tokens.cache.read, self.cost)


class _Part(Metered):
    text: str = ""


class _ErrorData(_Line):
    message: str = ""


class _Error(_Line):
    name: str = "unknown error"
    data: _ErrorData = _ErrorData()


class _Event(_Line):
    type: str
    part: _Part = _Part()
    # An error in a shape servan does not know has to stay an error.
    error: _Error | JsonValue = Field(default=_Error(), union_mode="left_to_right")


def parse_events(output: str) -> AgentReply:
    texts: list[str] = []
    usage = Usage()
    for event in _events(output):
        match event.type:
            case "text":
                texts.append(event.part.text)
            case "step_finish":
                usage += event.part.usage
            case "error":
                raise AgentError(f"opencode reported an error: {_reason(event.error)}")
    return AgentReply("\n".join(texts).strip(), usage)


def error_in(output: str) -> str | None:
    return next((_reason(event.error) for event in _events(output) if event.type == "error"), None)


def _reason(error: _Error | JsonValue) -> str:
    return error.data.message or error.name if isinstance(error, _Error) else str(error)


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

