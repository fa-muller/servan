"""Context limits."""
from servan.config import WardenSettings
from servan.observability import AgentSession, ContextWarden, WardenActionKind


def test_limits_decide_the_action():
    warden = ContextWarden(WardenSettings(soft=0.70, hard=0.85))
    sessions = [AgentSession(session_id=str(tokens), tokens_in_context=tokens, ctx=10_000,
                             busy=True) for tokens in (6_999, 7_000, 8_499, 8_500)]
    assert [(a.session.session_id, a.kind) for a in warden.evaluate(sessions)] == [
        ("7000", WardenActionKind.CHECKPOINT),
        ("8499", WardenActionKind.CHECKPOINT),
        ("8500", WardenActionKind.REBOOT)]
