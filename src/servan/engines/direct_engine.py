"""The engine for small models: the model writes code, servan does everything else.

One attempt is one request without tools or history. The model sees the task, the files that
matter and the first failure. It answers with files. servan checks them and writes them.
"""
from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from ..context import ContextBuilder, ContextPack, estimate_tokens
from ..errors import ConfigError
from ..files import read_source, write_text
from ..governance import Role
from ..llm import ChatModel, Completion, LlmError, Message
from ..logging_setup import get_logger
from .base import Assignment, Engine, EngineReport
from .direct_prompts import ANSWER_FORMAT, failure_text, files_text, system_text, task_text
from .edits import Edit, EditError, check_content, check_interface, parse_reply

_log = get_logger("engines.direct")

MIN_CONTEXT = 4_096
MAX_ANSWER = 16_384
SAFETY = 256


class DirectEngine(Engine):
    default_attempts: ClassVar[int] = 12

    def __init__(self, models: dict[Role, tuple[ChatModel, int]], context: ContextBuilder) -> None:
        for role, (_, window) in models.items():
            if window < MIN_CONTEXT:
                raise ConfigError(f"the {role} model has a context of {window} tokens; the direct "
                                  f"engine needs at least {MIN_CONTEXT}")
        self._models = models
        self._context = context

    @property
    def model_names(self) -> tuple[str, ...]:
        return (self._models[Role.ENGINEER][0].name,)

    def work(self, assignment: Assignment, root: Path) -> EngineReport:
        model, window = self._models[assignment.role]
        answer = min(window // 3, MAX_ANSWER)
        messages, pack = self._request(assignment, root, window - answer - SAFETY)
        completion = _complete(model, messages, answer)
        if completion.truncated:
            return EngineReport(completion.usage, "Your answer was cut off because it was too "
                                                  "long. Think less and send only the files.")
        try:
            _apply(parse_reply(completion.text, pack.files), root, pack, assignment)
        except EditError as exc:
            return EngineReport(completion.usage, str(exc))
        return EngineReport(completion.usage)

    def _request(self, assignment: Assignment, root: Path,
                 budget: int) -> tuple[list[Message], ContextPack]:
        system = system_text(assignment.role)
        task = task_text(assignment)
        failure = failure_text(assignment, budget // 4)
        used = sum(estimate_tokens(text) for text in (system, task, failure, ANSWER_FORMAT))
        if budget - used < 500:
            raise ConfigError(f"task {assignment.task.id} does not fit the context of the "
                              f"{assignment.role} model; split it or use a larger model")
        pack = self._context.build(root, f"{assignment.task.title}\n{assignment.task.body}",
                                   failure, assignment.touched, assignment.may_write,
                                   budget - used)
        # Stable parts first: model servers reuse the prefix they have already read.
        parts = (task, files_text(pack), failure, ANSWER_FORMAT)
        content = "\n\n".join(part for part in parts if part)
        return [Message(role="system", content=system), Message(role="user", content=content)], pack


def _complete(model: ChatModel, messages: list[Message], max_tokens: int) -> Completion:
    """One retry for a hiccup. A server that stays away ends the run instead of the task."""
    try:
        return model.complete(messages, max_tokens)
    except LlmError as exc:
        _log.warning("asking again: %s", exc)
        return model.complete(messages, max_tokens)


def _apply(edits: list[Edit], root: Path, pack: ContextPack, assignment: Assignment) -> None:
    """All or nothing, so that one bad file does not leave the others half changed."""
    others = {file.path: file.text for file in pack.files}
    results: dict[str, str] = {}
    for edit in edits:
        if not _inside(root, edit.path) or not assignment.may_write(edit.path):
            raise EditError(f"You may not change {edit.path}. Solve the task in other files.")
        current = results.get(edit.path, read_source(root / edit.path))
        content = edit.apply(current)
        check_content(edit.path, content)
        check_interface(edit.path, current, content, others)
        results[edit.path] = content
    if all(read_source(root / rel) == content for rel, content in results.items()):
        raise EditError("Your answer does not change anything. The failure below is still there, "
                        "so the code needs a different solution.")
    for rel, content in results.items():
        write_text(root / rel, content)


def _inside(root: Path, rel: str) -> bool:
    return (root / rel).resolve().is_relative_to(root.resolve())
