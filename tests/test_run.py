"""The loop that works on tasks, with real git and a scripted agent."""
import json
import os
import shutil
import sys

import pytest
from fakes import FakeLedger, FixedClock

from servan.config import ConfigError, Entitlement, ModelSpec, ProjectConfig, ProviderConfig
from servan.config.project_config import RunConfig
from servan.engines import Engine, EngineReport
from servan.governance import AccessPolicy, AuditLog, Role
from servan.infrastructure import SubprocessRunner
from servan.ledger import TaskRecord
from servan.lint import LintEngine
from servan.llm import LlmError, Usage
from servan.run import ConfidentialData, RunHistory, RunService, TaskLoop, WikiRecorder, ready_tasks
from servan.run.implementation import _undone
from servan.run.judge import Judge
from servan.run.workspace import Workspace
from servan.tasks import Task, Verdict
from servan.team import ResolvedModel

CHECK = f'"{sys.executable.replace(chr(92), "/")}" check.py'
CHECK_PY = """\
import pathlib, runpy
for test in sorted(pathlib.Path("tests").glob("test_*.py")):
    runpy.run_path(str(test))
"""
WANTS_ONE = "assert open('answer.txt').read() == '1', 'expected 1'"
TASK = Task("t-1", "Write 1 to answer.txt", "The file answer.txt contains 1.")


class ScriptedEngine(Engine):
    """Each turn is a function that changes the worktree and may name a problem."""
    default_attempts = 3

    def model_name(self, role):
        return "tiny-model"

    def __init__(self, *turns):
        self._turns = list(turns)
        self.seen = []
        self.on_review = None
        self.on_doubt = nothing

    def reconsider(self, assignment, root):
        self.seen.append(assignment)
        return EngineReport(Usage(), self.on_doubt(root) or "")

    def review(self, assignment, root):
        self.reviewed = True
        return EngineReport(Usage(), (self.on_review(root) or "") if self.on_review else "")

    def work(self, assignment, root):
        self.seen.append(assignment)
        return EngineReport(Usage(10, 1, 0, 0.5), self._turns.pop(0)(root) or "")


def write(rel, content):
    def turn(cwd):
        (cwd / rel).parent.mkdir(exist_ok=True)
        (cwd / rel).write_text(content)
    return turn


def both(*turns):
    def turn(cwd):
        return [one(cwd) for one in turns][-1]
    return turn


def nothing(cwd):
    pass


def unavailable(cwd):
    return "rate limited"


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


def policy_for(entitlements=None, roles=("engineer", "tester")):
    provider = ProviderConfig(kind="openai-compatible", base_url="http://localhost:1/v1")
    team = {role: ResolvedModel.from_spec("m", ModelSpec(provider="p", id="m"), provider)
            for role in roles}
    return AccessPolicy(ProjectConfig(entitlements=entitlements or {}), team)


def run(git, engine, attempts=None, tasks=(TASK,), ledger=None, check=CHECK, entitlements=None,
        review=False):
    runner, policy = SubprocessRunner(), policy_for(entitlements)
    settings = RunConfig(check=check, attempts=attempts, review=review)
    loop = TaskLoop(engine, runner, settings, policy,
                    ConfidentialData(git.root, policy, runner), AuditLog(git.root, FixedClock()),
                    WikiRecorder(FixedClock()))
    history = RunHistory(git.root, FixedClock())
    return list(RunService(loop, history).run(git.root, tasks, ledger))


def test_existing_failing_test_goes_straight_to_the_engineer(git):
    given_failing_test(git)
    engine = ScriptedEngine(write("answer.txt", "1"))
    (result,) = run(git, engine)
    assert result.passed and result.proof and result.attempts == 1
    assert [a.role for a in engine.seen] == [Role.ENGINEER]
    assert git("log", "-1", "--format=%s") == "[t-1] Write 1 to answer.txt"
    assert (git.root / "answer.txt").read_text() == "1"
    assert git("status", "--porcelain", "--", "answer.txt", "tests") == ""
    assert git("worktree", "list").count("\n") == 0


def test_tester_writes_failing_tests_first(git):
    engine = ScriptedEngine(write("tests/test_answer.py", WANTS_ONE), write("answer.txt", "1"))
    (result,) = run(git, engine)
    assert result.passed and result.proof
    assert [a.role for a in engine.seen] == [Role.TESTER, Role.ENGINEER]
    assert git("log", "-2", "--format=%s").splitlines() == [
        "[t-1] Write 1 to answer.txt", "[t-1] Tests: Write 1 to answer.txt"]


def test_tester_cannot_implement_the_task(git):
    cheat = both(write("tests/test_answer.py", WANTS_ONE), write("answer.txt", "1"))
    engine = ScriptedEngine(cheat,
                          write("answer.txt", "1"))
    (result,) = run(git, engine)
    assert result.proof and len(engine.seen) == 2


def test_tests_that_already_pass_are_sent_back(git):
    engine = ScriptedEngine(write("tests/test_answer.py", "assert True"), nothing,
                            nothing, write("answer.txt", "1"))
    (result,) = run(git, engine)
    assert "already pass" in engine.seen[1].note
    assert result.passed and not result.proof
    assert not (git.root / "tests/test_answer.py").exists()


def test_failure_output_reaches_the_next_attempt(git):
    given_failing_test(git)
    engine = ScriptedEngine(write("answer.txt", "2"), write("answer.txt", "1"))
    (result,) = run(git, engine)
    assert result.passed and result.attempts == 2
    assert "answer.txt" in engine.seen[0].verdict.output
    assert "expected 1" in engine.seen[1].verdict.output
    assert result.usage == Usage(20, 2, 0, 1.0)


def test_weakened_tests_are_restored_before_judging(git):
    given_failing_test(git)

    def delete(cwd):
        (cwd / "tests/test_answer.py").unlink()

    empty = write("tests/test_answer.py", "")
    (result,) = run(git, ScriptedEngine(empty, delete), attempts=2)
    assert not result.passed and "expected 1" in result.failure


def test_giving_up_leaves_the_branch_as_it_was(git):
    given_failing_test(git)
    before = git("rev-parse", "HEAD")
    (result,) = run(git, ScriptedEngine(write("answer.txt", "2"), unavailable), attempts=2)
    assert not result.passed and "expected 1" in result.failure
    assert git("rev-parse", "HEAD") == before
    assert not (git.root / "answer.txt").exists()


def test_work_counts_even_if_the_agent_crashes_afterwards(git):
    given_failing_test(git)
    (result,) = run(git, ScriptedEngine(both(write("answer.txt", "1"), unavailable)))
    assert result.passed and result.attempts == 1


def test_problems_of_the_engine_reach_the_next_attempt(git):
    given_failing_test(git)
    engine = ScriptedEngine(unavailable, write("answer.txt", "1"))
    (result,) = run(git, engine)
    assert result.passed and engine.seen[1].note == "rate limited"


def test_agent_that_changes_nothing_has_not_done_the_task(git):
    (result,) = run(git, ScriptedEngine(nothing, nothing, nothing, nothing), attempts=1)
    assert not result.passed and result.failure == "No file was changed."


def test_uncommitted_work_of_the_user_survives(git):
    given_failing_test(git)
    (git.root / "check.py").write_text(CHECK_PY + "# mine\n")
    run(git, ScriptedEngine(write("answer.txt", "1")))
    assert (git.root / "check.py").read_text().endswith("# mine\n")


def test_main_is_protected(git):
    git("branch", "-m", "main")
    with pytest.raises(ConfigError, match="feature branch"):
        run(git, ScriptedEngine())


def test_check_command_is_required():
    with pytest.raises(ConfigError, match=r"\[run\] check"):
        TaskLoop(ScriptedEngine(), SubprocessRunner(), RunConfig(), policy_for(), None, None, None)


def test_a_missing_model_ends_the_run_and_frees_the_task(git):
    class Offline(Engine):
        default_attempts = 3

        def model_name(self, role): ...

        def review(self, assignment, root): ...

        def reconsider(self, assignment, root): ...

        def work(self, assignment, root):
            raise LlmError("cannot reach the server")

    given_failing_test(git)
    ledger = FakeLedger()
    with pytest.raises(LlmError):
        run(git, Offline(), ledger=ledger)
    assert ledger.log == [("claim", "t-1"), ("release", "t-1")]
    assert git("worktree", "list").count("\n") == 0


def test_queue_closes_what_passed_and_blocks_what_did_not(git):
    given_failing_test(git)
    ready = [TaskRecord(id="b", title="later", priority=2),
             TaskRecord(id="a", title="first", priority=1),
             TaskRecord(id="idea", title="idea", priority=4),
             TaskRecord(id="epic", title="epic", priority=0, issue_type="epic")]
    ledger = FakeLedger(ready, ready)
    engine = ScriptedEngine(write("answer.txt", "2"), write("answer.txt", "1"))
    results = run(git, engine, attempts=1, tasks=ready_tasks(ledger), ledger=ledger)
    assert [(r.task.id, r.passed) for r in results] == [("a", False), ("b", True)]
    assert ledger.log == [("claim", "a"), ("block", "a"), ("claim", "b"), ("close", "b")]
    assert "expected 1" in ledger.notes[0][1]
    lines = (git.root / ".servan/logs/runs.jsonl").read_text().splitlines()
    assert [json.loads(line)["passed"] for line in lines] == [False, True]


PYTEST = f'"{sys.executable.replace(chr(92), "/")}" -m pytest -q -p no:cacheprovider'
TWO_TESTS = """\
from calc import double, half

def test_double():
    assert double(2) == 4

def test_half():
    assert half(4) == 2
"""
NEITHER = "def double(x): return 0\ndef half(x): return 0\n"
ONLY_DOUBLE = "def double(x): return x * 2\ndef half(x): return 0\n"
BOTH = "def double(x): return x * 2\ndef half(x): return x / 2\n"


@pytest.fixture
def calc(git):
    (git.root / "tests/test_nothing.py").unlink()
    (git.root / ".gitignore").write_text("__pycache__/\n")
    (git.root / "conftest.py").write_text("")
    (git.root / "calc.py").write_text(NEITHER)
    (git.root / "tests/test_calc.py").write_text(TWO_TESTS)
    git("add", "-A")
    git("commit", "-m", "two failing tests")
    return git


def test_an_attempt_that_breaks_more_is_undone(calc):
    engine = ScriptedEngine(write("calc.py", ONLY_DOUBLE), write("calc.py", NEITHER),
                            write("calc.py", BOTH))
    (result,) = run(calc, engine, check=PYTEST)
    assert result.passed and result.proof == ("test_double", "test_half")
    third = engine.seen[2]
    assert third.verdict.passing == 1 and [f.test for f in third.verdict.failures] == ["test_half"]
    assert "undone: only 0 tests passed with it, 1 pass without it" in third.note


def test_best_unfinished_state_is_kept_on_a_branch(calc):
    engine = ScriptedEngine(write("calc.py", ONLY_DOUBLE), unavailable)
    (result,) = run(calc, engine, attempts=2, check=PYTEST)
    assert "best state on branch servan/t-1" in result.summary
    assert calc("show", "servan/t-1:calc.py") == ONLY_DOUBLE.strip()
    assert (calc.root / "calc.py").read_text() == NEITHER
    assert [a.stuck for a in engine.seen] == [0, 0]


def test_branch_for_unfinished_work_gets_a_name_git_accepts(calc):
    """The id of a task from a file is the file's name, which may hold anything."""
    engine = ScriptedEngine(write("calc.py", ONLY_DOUBLE), unavailable)
    task = Task("fix my report..v2", "Double and half", "Both work.")
    (result,) = run(calc, engine, attempts=2, tasks=(task,), check=PYTEST)
    assert "best state on branch servan/fix-my-report.v2" in result.summary
    assert calc("show", "servan/fix-my-report.v2:calc.py") == ONLY_DOUBLE.strip()


def test_project_has_to_be_the_root_of_its_repository(git):
    """A worktree is a copy of the whole repository, so a folder inside it would not line up."""
    with pytest.raises(ConfigError, match="is a folder inside a repository"), \
            Workspace(git.root / "tests", SubprocessRunner()):
        pass
    assert git("worktree", "list").count("\n") == 0


def test_workspace_that_was_never_opened_deletes_nothing(git, monkeypatch):
    deleted = []
    monkeypatch.setattr(shutil, "rmtree", lambda path, **_: deleted.append(path))
    workspace = Workspace(git.root, SubprocessRunner())
    workspace.__exit__(None, None, None)
    assert deleted == []
    with pytest.raises(RuntimeError, match="not open"):
        _ = workspace.path


def test_note_about_an_undone_change_makes_sense_without_counts():
    """A check that timed out has no count, and one that passed needs none."""
    counted = Verdict(passed=False, passing=3)
    assert _undone(Verdict(passed=False, output="timed out"), counted) == (
        "Your last change was undone: the check gave no result with it, 3 pass without it.")
    assert _undone(Verdict(passed=False, passing=0), Verdict(passed=True)) == (
        "Your last change was undone: only 0 tests passed with it, it passes without it.")


def test_unchanged_files_count_as_being_stuck(calc):
    engine = ScriptedEngine(unavailable, unavailable, write("calc.py", BOTH))
    run(calc, engine, check=PYTEST)
    assert [a.stuck for a in engine.seen] == [0, 1, 2]


@pytest.mark.parametrize(("content", "kept"), [(BOTH + "# reviewed\n", True), (NEITHER, False)])
def test_review_may_improve_but_not_break(calc, content, kept):
    engine = ScriptedEngine(write("calc.py", BOTH))
    engine.on_review = write("calc.py", content)
    (result,) = run(calc, engine, check=PYTEST, review=True)
    assert result.passed
    assert (calc.root / "calc.py").read_text() == (content if kept else BOTH)
    assert calc("log", "-1", "--format=%s").startswith("[t-1]")


def test_a_dead_end_is_abandoned(calc):
    contents = []

    def look(cwd):
        contents.append((cwd / "calc.py").read_text())
        (cwd / "calc.py").write_text(ONLY_DOUBLE + f"# {len(contents)}\n")

    engine = ScriptedEngine(*[look] * 5, look)
    run(calc, engine, attempts=6, check=PYTEST)
    assert "# 4" in contents[4] and contents[5] == NEITHER
    assert "different way" in engine.seen[5].note


def test_entitlements_are_enforced_and_logged(calc):
    sneaky = both(write("calc.py", ONLY_DOUBLE), write("setup.py", "x"),
                  write(".servan.toml", "[run]\ncheck = 'true'\n"), write("docs/plan.md", "x"))
    engine = ScriptedEngine(sneaky, write("calc.py", BOTH))
    run(calc, engine, check=PYTEST, entitlements={
        "engineer": Entitlement(write=("*.py",), deny=("setup.py",))})
    assert "setup.py" in engine.seen[1].note and "may not write" in engine.seen[1].note
    files = calc("ls-files").splitlines()
    assert not {"setup.py", ".servan.toml", "docs/plan.md"} & set(files)
    refused = [json.loads(line) for line in
               (calc.root / ".servan/logs/refused.jsonl").read_text().splitlines()]
    assert {r["path"] for r in refused} == {"setup.py", ".servan.toml", "docs/plan.md"}
    assert {r["role"] for r in refused} == {"engineer"}


def test_finished_task_is_documented_in_the_same_commit(calc):
    (calc.root / "wiki").mkdir()
    (calc.root / "wiki/index.md").write_text("---\ntype: overview\n---\n[Tasks](tasks/index.md)\n")
    calc("add", "-A")
    calc("commit", "-m", "wiki")
    solve = both(write("calc.py", BOTH + "def triple(x): return x * 3\n"), write("setup.py", "x"))
    run(calc, ScriptedEngine(solve), check=PYTEST,
        entitlements={"engineer": Entitlement(deny=("setup.py",))})
    page = (calc.root / "wiki/tasks/t-1.md").read_text()
    assert "by `engineer` with tiny-model in 1 attempt(s)" in page
    assert "> The file answer.txt contains 1." in page
    assert "- `calc.py` (changed): adds `triple`" in page
    assert "- `test_double`\n- `test_half`" in page
    assert "## Refused" in page and "- `setup.py`: the role may not write there" in page
    assert "t-1.md" in (calc.root / "wiki/tasks/index.md").read_text()
    assert "wiki/tasks/t-1.md" in calc("show", "--name-only", "--format=")
    assert LintEngine().run(calc.root) == []


WRONG_TEST = TWO_TESTS.replace("half(4) == 2", "half(4) == 3")


@pytest.fixture
def untested(git):
    (git.root / ".gitignore").write_text("__pycache__/\n")
    (git.root / "conftest.py").write_text("")
    (git.root / "calc.py").write_text(NEITHER)
    (git.root / "tests/test_nothing.py").write_text("def test_nothing(): pass\n")
    git("add", "-A")
    git("commit", "-m", "no tests for calc")
    return git


def test_tester_may_correct_its_own_wrong_test(untested):
    engine = ScriptedEngine(write("tests/test_calc.py", WRONG_TEST), *[write("calc.py", BOTH)] * 3)
    engine.on_doubt = write("tests/test_calc.py", TWO_TESTS)
    (untested.root / "wiki").mkdir()
    (untested.root / "wiki/log.md").write_text("---\ntype: overview\n---\n")
    untested("add", "-A")
    untested("commit", "-m", "wiki")
    (result,) = run(untested, engine, check=PYTEST)
    assert result.passed
    assert "half(4) == 2" in (untested.root / "tests/test_calc.py").read_text()
    assert "## Revised tests" in (untested.root / "wiki/tasks/t-1.md").read_text()
    assert untested("log", "--format=%s", "-3").splitlines()[1].startswith("[t-1] Tests corrected")


def test_reconsidering_cannot_touch_code_or_lose_tests(untested):
    gutted = write("tests/test_calc.py", "def test_x(): pass\n")
    for doubt in (write("calc.py", "x = 1\n"), gutted):
        engine = ScriptedEngine(write("tests/test_calc.py", WRONG_TEST),
                                *[write("calc.py", BOTH)] * 3)
        engine.on_doubt = doubt
        (result,) = run(untested, engine, attempts=3, check=PYTEST)
        assert not result.passed


def test_given_tests_are_never_up_for_debate(calc):
    (calc.root / "tests/test_calc.py").write_text(WRONG_TEST)
    calc("commit", "-am", "the user's test")
    engine = ScriptedEngine(*[write("calc.py", BOTH)] * 4)
    (result,) = run(calc, engine, attempts=4, check=PYTEST)
    assert not result.passed and all(a.role == "engineer" for a in engine.seen)


def test_own_check_of_a_task_is_enough_while_others_are_open(calc):
    task = Task("t-1", "Double", "double(x)", check=f"{PYTEST} -k double")
    (result,) = run(calc, ScriptedEngine(write("calc.py", ONLY_DOUBLE)), check=PYTEST,
                    tasks=[task])
    assert result.passed and result.proof == ("test_double",)


def test_own_check_does_not_excuse_breaking_what_worked(calc):
    (calc.root / "calc.py").write_text(BOTH)
    calc("commit", "-am", "all green")
    (calc.root / "tests/test_triple.py").write_text(
        "def test_triple():\n    from calc import triple\n    assert triple(1) == 3\n")
    calc("add", "-A")
    calc("commit", "-m", "open task")
    task = Task("t-1", "Triple", "triple(x)", check=f"{PYTEST} tests/test_triple.py")
    project_check = f"{PYTEST} tests/test_calc.py"
    broken = write("calc.py", "def triple(x): return x * 3\n")
    (result,) = run(calc, ScriptedEngine(broken), attempts=1, check=project_check, tasks=[task])
    assert not result.passed



def test_check_never_runs_a_stale_version(tmp_path):
    """Both versions have the same size and time stamp, so Python would take the cached one."""
    class Folder:
        path = tmp_path

    (tmp_path / "check.py").write_text("import calc\nassert calc.half(4) == 2\n")
    judge = Judge(Folder(), SubprocessRunner(), [CHECK], 60, None, None)
    for content, passed in (("def half(x): return x / 3\n", False),
                            ("def half(x): return x / 2\n", True)):
        (tmp_path / "calc.py").write_text(content)
        os.utime(tmp_path / "calc.py", (1_700_000_000, 1_700_000_000))
        assert judge.verdict().passed is passed
