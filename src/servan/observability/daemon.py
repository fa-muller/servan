"""Polls agent sessions, publishes metrics and carries out the warden's decisions."""
from __future__ import annotations

from ..abstractions import Clock
from ..errors import ServanError
from ..ledger.base import TaskLedger
from ..ledger.task_record import TaskRecord, TaskStatus
from ..logging_setup import get_logger
from .metrics_registry import MetricsRegistry, collect_samples
from .session_control import SessionControl
from .session_source import SessionSource
from .warden import ContextWarden, WardenAction, WardenActionKind

_log = get_logger("watch.daemon")

MAX_FAILED_POLLS = 3

# Nobody is sent this note. The session on the bead may read it, or the one that replaces it.
_CHECKPOINT_NOTE = ("Context warden: {reason} in a session working on this bead, and at the hard "
                    "limit the session is replaced. If that session is you, write a progress note "
                    "of at most 200 tokens on this bead and commit your work as `wip:`.")
_REBOOT_NOTE = ("The previous session on this task was replaced ({reason}). "
                "Resume bead {bead}: run `bd show {bead}`, read its notes and linked pages, "
                "check `git log` for `wip:` commits, then continue.")


class WatchDaemon:
    def __init__(self, source: SessionSource, warden: ContextWarden, ledger: TaskLedger,
                 control: SessionControl, metrics: MetricsRegistry, clock: Clock,
                 poll_seconds: float = 5.0) -> None:
        self._source = source
        self._warden = warden
        self._ledger = ledger
        self._control = control
        self._metrics = metrics
        self._clock = clock
        self._poll_seconds = poll_seconds
        self._checkpointed: set[str] = set()

    def poll_once(self) -> list[WardenAction]:
        """Run one poll and return the actions that were carried out."""
        sessions = self._source.sessions()
        tasks = self._ledger.tasks()
        self._metrics.publish(collect_samples(sessions, tasks))

        actions = self._warden.evaluate(sessions)
        # Forget sessions that dropped below the limit, so a later climb is reported again.
        self._checkpointed &= {action.session.session_id for action in actions}
        if not actions:
            return []
        bead = _claimed_bead(tasks)
        if bead is None:
            _log.warning("%d session(s) over the limit, but no single bead is in progress",
                         len(actions))
            return []
        return [action for action in actions if self._carry_out(action, bead)]

    def serve_forever(self) -> None:
        failures = 0
        while True:
            try:
                self.poll_once()
                failures = 0
            except ServanError as exc:
                failures += 1
                _log.warning("poll failed (%d of %d): %s", failures, MAX_FAILED_POLLS, exc)
                if failures == MAX_FAILED_POLLS:
                    raise
            self._clock.sleep(self._poll_seconds)

    def _carry_out(self, action: WardenAction, bead: str) -> bool:
        session = action.session
        if action.kind is WardenActionKind.REBOOT:
            self._control.respawn(session, _REBOOT_NOTE.format(reason=action.reason, bead=bead))
            return True
        if session.session_id in self._checkpointed:
            return False
        self._ledger.annotate(bead, _CHECKPOINT_NOTE.format(reason=action.reason))
        self._checkpointed.add(session.session_id)
        return True


def _claimed_bead(tasks: list[TaskRecord]) -> str | None:
    """The bead being worked on. The team works one at a time; more is ambiguous."""
    claimed = [task.id for task in tasks if task.status == TaskStatus.IN_PROGRESS]
    return claimed[0] if len(claimed) == 1 else None
