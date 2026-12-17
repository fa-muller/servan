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
from ..governance import AuditLog
from ..governance.redactor import MASK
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
from .edits import (
    Edit,
    EditError,
    ForbiddenPathError,
    check_content,
    check_interface,
    parse_reply,
)
from .role_models import RoleModels

_log = get_logger("engines.direct")

MAX_ANSWER = 16_384
SAFETY = 256
MIN_FILES = 500
STUCK_TEMPERATURE = 1.0


class DirectEngine(Engine):
    default_attempts: ClassVar[int] = 12

    def __init__(self, models: RoleModels, context: ContextBuilder, audit: AuditLog) -> None:
        self._models = models
        self._context = context
        self._audit = audit

    def model_name(self, role: str) -> str:
        return self._models.for_role(role).chat.name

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
            refused = (exc.path,) if isinstance(exc, ForbiddenPathError) else ()
            return EngineReport(usage, str(exc), refused)
        return EngineReport(usage)

    def _ask(self, assignment: Assignment, root: Path, request: str,
             diagnosis: str = "") -> tuple[Completion, ContextPack]:
        model = self._models.for_role(assignment.role)
        answer = min(model.window // 3, MAX_ANSWER)
        budget = model.window - answer - SAFETY
        system = system_text(assignment.role)
        task = task_text(assignment)
        failure = failure_text(assignment, budget // 4)
        used = sum(map(estimate_tokens, (system, task, failure, diagnosis, request)))
        if budget - used < MIN_FILES:
            raise ConfigError(f"task {assignment.task.id} does not fit the context of the "
                              f"{assignment.role} model; split it or use a larger model")
        pack = self._context.build(root, f"{assignment.task.title}\n{assignment.task.body}",
                                   failure, assignment.touched, assignment.may_write,
                                   assignment.access, budget - used)
        # Stable parts first: model servers reuse the prefix they have already read.
        parts = (task, files_text(pack), failure, diagnosis, request)
        content = "\n\n".join(part for part in parts if part)
        clean = assignment.access.outgoing(content)
        self._audit.sent(assignment.task.id, assignment.role, model.chat.name, model.provider,
                         model.zone, tuple(file.path for file in pack.files),
                         clean.count(MASK) - content.count(MASK))
        messages = [Message(role="system", content=system), Message(role="user", content=clean)]
        temperature = STUCK_TEMPERATURE if assignment.stuck else None
        return _complete(model.chat, messages, answer, temperature), pack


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
            raise ForbiddenPathError(edit.path)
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
