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
from ..llm import ChatModel, Completion, LlmError, Message, Usage
from ..logging_setup import get_logger
from .base import Assignment, Engine, EngineReport
from .direct_prompts import (
    ANSWER_FORMAT,
    DIAGNOSE,
    RECONSIDER,
    REVIEW,
    failure_text,
    files_text,
    system_text,
    task_text,
)
from .edits import Edit, EditError, check_content, check_interface, parse_reply

_log = get_logger("engines.direct")

MIN_CONTEXT = 4_096
MAX_ANSWER = 16_384
SAFETY = 256
MIN_FILES = 500
STUCK_TEMPERATURE = 1.0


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
        usage, diagnosis = Usage(), ""
        if assignment.stuck:
            # Asked for code again, a small model repeats itself. Asked for the cause, it does not.
            thought = self._ask(assignment, root, DIAGNOSE)[0]
            usage, diagnosis = thought.usage, f"# Why it fails\n\n{thought.text.strip()}"
        completion, pack = self._ask(assignment, root, ANSWER_FORMAT, diagnosis)
        return self._save(completion, usage + completion.usage, pack, assignment, root)

    def review(self, assignment: Assignment, root: Path) -> EngineReport:
        return self._change_if_needed(assignment, root, REVIEW)

    def reconsider(self, assignment: Assignment, root: Path) -> EngineReport:
        return self._change_if_needed(assignment, root, RECONSIDER)

    def _change_if_needed(self, assignment: Assignment, root: Path, request: str) -> EngineReport:
        completion, pack = self._ask(assignment, root, f"{request}\n\n{ANSWER_FORMAT}")
        if "FILE:" not in completion.text and "EDIT:" not in completion.text:
            return EngineReport(completion.usage)
        return self._save(completion, completion.usage, pack, assignment, root)

    def _save(self, completion: Completion, usage: Usage, pack: ContextPack,
              assignment: Assignment, root: Path) -> EngineReport:
        if completion.truncated:
            return EngineReport(usage, "Your answer was cut off because it was too long. Think "
                                       "less and send only the files.")
        try:
            _apply(parse_reply(completion.text, pack.files), root, pack, assignment)
        except EditError as exc:
            return EngineReport(usage, str(exc))
        return EngineReport(usage)

    def _ask(self, assignment: Assignment, root: Path, request: str,
             diagnosis: str = "") -> tuple[Completion, ContextPack]:
        model, window = self._models[assignment.role]
        answer = min(window // 3, MAX_ANSWER)
        budget = window - answer - SAFETY
        system = system_text(assignment.role)
        task = task_text(assignment)
        failure = failure_text(assignment, budget // 4)
        used = sum(map(estimate_tokens, (system, task, failure, diagnosis, request)))
        if budget - used < MIN_FILES:
            raise ConfigError(f"task {assignment.task.id} does not fit the context of the "
                              f"{assignment.role} model; split it or use a larger model")
        pack = self._context.build(root, f"{assignment.task.title}\n{assignment.task.body}",
                                   failure, assignment.touched, assignment.may_write,
                                   budget - used)
        # Stable parts first: model servers reuse the prefix they have already read.
        parts = (task, files_text(pack), failure, diagnosis, request)
        messages = [Message(role="system", content=system),
                    Message(role="user", content="\n\n".join(part for part in parts if part))]
        temperature = STUCK_TEMPERATURE if assignment.stuck else None
        return _complete(model, messages, answer, temperature), pack


def _complete(model: ChatModel, messages: list[Message], max_tokens: int,
              temperature: float | None) -> Completion:
    """One retry for a hiccup. A server that stays away ends the run instead of the task."""
    try:
        return model.complete(messages, max_tokens, temperature)
    except LlmError as exc:
        _log.warning("asking again: %s", exc)
        return model.complete(messages, max_tokens, temperature)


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
