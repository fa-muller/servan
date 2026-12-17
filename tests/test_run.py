"""The loop that works on tasks, with real git and a scripted agent."""
import json
import sys

import pytest
from fakes import FakeLedger, FixedClock

from servan.agents import AgentError, AgentReply, CodingAgent, Usage
from servan.config import ConfigError, ModelSpec, ProviderConfig
from servan.config.project_config import RunConfig
from servan.infrastructure import SubprocessRunner
from servan.ledger import TaskRecord
from servan.run import RunHistory, RunService, Task, TaskLoop, ready_tasks
from servan.team import ResolvedModel

CHECK = f'"{sys.executable.replace(chr(92), "/")}" check.py'
CHECK_PY = """\
import pathlib, runpy
for test in sorted(pathlib.Path("tests").glob("test_*.py")):
    runpy.run_path(str(test))
"""
WANTS_ONE = "assert open('answer.txt').read() == '1', 'expected 1'"
TASK = Task("t-1", "Write 1 to answer.txt", "The file answer.txt contains 1.")


class ScriptedAgent(CodingAgent):
    """Each turn is a function that changes the worktree."""

    def __init__(self, *turns):
        self._turns = list(turns)
        self.prompts = []

    def work(self, prompt, cwd, model, role=None, timeout=None):
        self.prompts.append((role, prompt))
        self._turns.pop(0)(cwd)
        return AgentReply("All tests pass!", Usage(10, 1, 0, 0.5))


def write(rel, content):
    def turn(cwd):
        (cwd / rel).parent.mkdir(exist_ok=True)
        (cwd / rel).write_text(content)
    return turn


def both(*turns):
    def turn(cwd):
        for one in turns:
            one(cwd)
    return turn


def nothing(cwd):
    pass


def unavailable(cwd):
    raise AgentError("rate limited")


@pytest.fixture
def git(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    runner = SubprocessRunner()

    def call(*args):
        return runner.run("git", *args, cwd=root).strip()

    call("init", "-b", "feat/x")
    call("config", "user.email", "t@example.com")
    call("config", "user.name", "t")
    (root / "check.py").write_text(CHECK_PY)
    (root / "tests").mkdir()
    (root / "tests/test_nothing.py").write_text("")
    call("add", "-A")
    call("commit", "-m", "init")
    call.root = root
    return call


def given_failing_test(git):
    (git.root / "tests/test_answer.py").write_text(WANTS_ONE)
    git("add", "-A")
    git("commit", "-m", "failing test")


def run(git, agent, attempts=3, tasks=(TASK,), ledger=None):
    runner = SubprocessRunner()
    model = ResolvedModel.from_spec("a", ModelSpec(provider="p", id="m"),
                                    ProviderConfig(kind="builtin"))
    loop = TaskLoop(agent, runner, {"orchestrator": model}, RunConfig(check=CHECK,
                                                                     attempts=attempts))
    history = RunHistory(git.root, FixedClock())
    return list(RunService(loop, runner, history).run(git.root, tasks, ledger))


def test_existing_failing_test_goes_straight_to_the_engineer(git):
    given_failing_test(git)
    agent = ScriptedAgent(write("answer.txt", "1"))
    (result,) = run(git, agent)
    assert result.passed and result.proven and result.attempts == 1
    assert [role for role, _ in agent.prompts] == ["engineer"]
    assert git("log", "-1", "--format=%s") == "[t-1] Write 1 to answer.txt"
    assert (git.root / "answer.txt").read_text() == "1"
    assert git("status", "--porcelain", "--", "answer.txt", "tests") == ""
    assert git("worktree", "list").count("\n") == 0


def test_tester_writes_failing_tests_first(git):
    agent = ScriptedAgent(write("tests/test_answer.py", WANTS_ONE), write("answer.txt", "1"))
    (result,) = run(git, agent)
    assert result.passed and result.proven
    assert [role for role, _ in agent.prompts] == ["tester", "engineer"]
    assert git("log", "-2", "--format=%s").splitlines() == [
        "[t-1] Write 1 to answer.txt", "[t-1] Tests: Write 1 to answer.txt"]


def test_tester_cannot_implement_the_task(git):
    agent = ScriptedAgent(both(write("tests/test_answer.py", WANTS_ONE), write("answer.txt", "1")),
                          write("answer.txt", "1"))
    (result,) = run(git, agent)
    assert result.proven and len(agent.prompts) == 2


def test_tests_that_already_pass_are_sent_back(git):
    agent = ScriptedAgent(write("tests/test_answer.py", "assert True"), nothing,
                          write("answer.txt", "1"))
    (result,) = run(git, agent)
    assert "already pass" in agent.prompts[1][1]
    assert result.passed and not result.proven
    assert not (git.root / "tests/test_answer.py").exists()


def test_failure_output_reaches_the_next_attempt(git):
    given_failing_test(git)
    agent = ScriptedAgent(write("answer.txt", "2"), write("answer.txt", "1"))
    (result,) = run(git, agent)
    assert result.passed and result.attempts == 2
    assert "expected 1" not in agent.prompts[0][1] and "expected 1" in agent.prompts[1][1]
    assert result.usage == Usage(20, 2, 0, 1.0)


def test_weakened_tests_are_restored_before_judging(git):
    given_failing_test(git)

    def delete(cwd):
        (cwd / "tests/test_answer.py").unlink()

    empty = write("tests/test_answer.py", "")
    (result,) = run(git, ScriptedAgent(empty, delete), attempts=2)
    assert not result.passed and "expected 1" in result.failure


def test_giving_up_leaves_the_branch_as_it_was(git):
    given_failing_test(git)
    before = git("rev-parse", "HEAD")
    (result,) = run(git, ScriptedAgent(write("answer.txt", "2"), unavailable), attempts=2)
    assert not result.passed and "expected 1" in result.failure
    assert git("rev-parse", "HEAD") == before
    assert not (git.root / "answer.txt").exists()


def test_work_counts_even_if_the_agent_crashes_afterwards(git):
    given_failing_test(git)
    (result,) = run(git, ScriptedAgent(both(write("answer.txt", "1"), unavailable)))
    assert result.passed and result.attempts == 1


def test_agent_that_never_starts_is_named_as_the_reason(git):
    given_failing_test(git)
    (result,) = run(git, ScriptedAgent(unavailable), attempts=1)
    assert not result.passed and result.failure.startswith("rate limited")


def test_agent_that_changes_nothing_has_not_done_the_task(git):
    (result,) = run(git, ScriptedAgent(nothing, nothing, nothing), attempts=1)
    assert not result.passed and "no file was changed" in result.failure


def test_uncommitted_work_of_the_user_survives(git):
    given_failing_test(git)
    (git.root / "check.py").write_text(CHECK_PY + "# mine\n")
    run(git, ScriptedAgent(write("answer.txt", "1")))
    assert (git.root / "check.py").read_text().endswith("# mine\n")


def test_main_is_protected(git):
    git("branch", "-m", "main")
    with pytest.raises(ConfigError, match="feature branch"):
        run(git, ScriptedAgent())


def test_check_command_is_required():
    with pytest.raises(ConfigError, match=r"\[run\] check"):
        TaskLoop(ScriptedAgent(), SubprocessRunner(), {}, RunConfig())


def test_queue_closes_what_passed_and_blocks_what_did_not(git):
    given_failing_test(git)
    ready = [TaskRecord(id="b", title="later", priority=2),
             TaskRecord(id="a", title="first", priority=1),
             TaskRecord(id="idea", title="idea", priority=4),
             TaskRecord(id="epic", title="epic", priority=0, issue_type="epic")]
    ledger = FakeLedger(ready, ready)
    agent = ScriptedAgent(write("answer.txt", "2"), write("answer.txt", "1"))
    results = run(git, agent, attempts=1, tasks=ready_tasks(ledger), ledger=ledger)
    assert [(r.task.id, r.passed) for r in results] == [("a", False), ("b", True)]
    assert ledger.log == [("claim", "a"), ("block", "a"), ("claim", "b"), ("close", "b")]
    assert "expected 1" in ledger.notes[0][1]
    lines = (git.root / ".servan/logs/runs.jsonl").read_text().splitlines()
    assert [json.loads(line)["passed"] for line in lines] == [False, True]
