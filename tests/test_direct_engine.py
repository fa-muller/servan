"""The engine that asks a plain model for files. The model is scripted."""
import pytest
from fakes import FixedClock

from servan.config import ConfigError, ModelSpec, ProjectConfig, ProviderConfig, Zone
from servan.context import ContextBuilder, estimate_tokens, outline
from servan.context.relevance import rank
from servan.engines import (
    Assignment,
    ConfiguredRoleModels,
    DirectEngine,
    EditError,
    Patch,
    RoleModel,
    RoleModels,
)
from servan.engines.model_reply import parse_reply
from servan.errors import ProcessError
from servan.governance import AccessPolicy, AuditLog, Role
from servan.llm import ChatModel, Completion, LlmError, Usage
from servan.tasks import Task, Verdict, read_failure
from servan.team import ResolvedModel

GAME = "class BowlingGame:\n    def roll(self, pins):\n        pass\n"
GAME_TEST = "from bowling import BowlingGame\n\ndef test_roll():\n    BowlingGame().roll(1)\n"
DONE = "class BowlingGame:\n    def roll(self, pins):\n        self.last = pins\n"


def answer(path, content):
    return f"FILE: {path}\n```python\n{content}```\n"


class ScriptedModel(ChatModel):
    name = "tiny"

    def __init__(self, *replies):
        self._replies = list(replies)
        self.requests = []

    def complete(self, messages, max_tokens, temperature=None):
        self.requests.append((messages, max_tokens))
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, Completion) else Completion(text=reply)


class NoGit:
    def run(self, *argv, cwd=None, **_):
        raise ProcessError("not a repository")


class OneModel(RoleModels):
    def __init__(self, chat, window):
        self._model = RoleModel(chat, window, "test", Zone.LOCAL)

    def for_role(self, role):
        return self._model


PROVIDER = ProviderConfig(kind="openai-compatible", base_url="http://localhost:1/v1")
POLICY = AccessPolicy(ProjectConfig(), {role: ResolvedModel.from_spec(
    "m", ModelSpec(provider="p", id="m", ctx=2_048), PROVIDER) for role in Role})


@pytest.fixture
def project(tmp_path):
    (tmp_path / "bowling.py").write_text(GAME)
    (tmp_path / "test_bowling.py").write_text(GAME_TEST)
    return tmp_path


def work(project, *replies, window=8_192, verdict=None, note="", stuck=0,
         method="work"):
    model = ScriptedModel(*replies)
    tests = frozenset({"test_bowling.py"})
    assignment = Assignment(Role.ENGINEER, Task("t", "Bowling", "Implement bowling.py"), "pytest",
                            verdict or Verdict(False, "it failed"),
                            lambda rel: POLICY.may_write(Role.ENGINEER, rel, tests), note,
                            stuck=stuck)
    engine = DirectEngine(OneModel(model, window), ContextBuilder(NoGit()),
                          AuditLog(project / ".audit", FixedClock()))
    return getattr(engine, method)(assignment, project), model


def prompt_of(model):
    return "\n".join(message.content for message in model.requests[0][0])


def test_answer_is_written_to_the_file(project):
    report, model = work(project, Completion(text=answer("bowling.py", DONE), usage=Usage(5, 6)))
    assert report.problem == "" and report.usage == Usage(5, 6)
    assert (project / "bowling.py").read_text() == DONE
    prompt = prompt_of(model)
    assert "bowling.py (you may change it)" in prompt and "test_bowling.py (read-only)" in prompt
    assert prompt.rstrip().endswith("you will see what they say.")


def test_renaming_a_class_that_tests_use_is_refused(project):
    """Gemma 4 E4B did this in OpenCode and reported success."""
    report, _ = work(project, answer("bowling.py", DONE.replace("BowlingGame", "Bowling")))
    assert "no longer defines BowlingGame" in report.problem
    assert (project / "bowling.py").read_text() == GAME


def test_code_without_a_file_name_still_counts(project):
    """Gemma 4 E4B did this in pi after a malformed tool call, and nothing was saved."""
    report, _ = work(project, f"Here is the solution:\n\n```python\n{DONE}```\nDone!")
    assert report.problem == "" and (project / "bowling.py").read_text() == DONE


@pytest.mark.parametrize(("reply", "reason"), [
    ("I have implemented the game.", "contained no file"),
    ("```python\ngame.roll(5)\n```", "contained no file"),
    ("FILE: bowling.py\n```python\nno closing line", "could not be read"),
    (answer("bowling.py", "def broken(:\n"), "was not saved: invalid syntax"),
    (answer("test_bowling.py", "pass\n"), "may not change test_bowling.py"),
    (answer("../outside.py", "x = 1\n"), "may not change ../outside.py"),
    (answer(".servan.toml", "x = 1\n"), "may not change .servan.toml"),
    (answer("bowling.py", GAME), "does not change anything"),
    (Completion(text="FILE:", truncated=True), "cut off")])
def test_unusable_answers_change_nothing_and_say_why(project, reply, reason):
    report, _ = work(project, reply)
    assert reason in report.problem
    assert (project / "bowling.py").read_text() == GAME
    assert not (project.parent / "outside.py").exists()


def test_one_bad_file_rejects_the_whole_answer(project):
    report, _ = work(project, answer("bowling.py", DONE) + answer("extra.py", "def (\n"))
    assert "extra.py was not saved" in report.problem
    assert (project / "bowling.py").read_text() == GAME


def test_server_hiccup_is_retried_once(project):
    report, _ = work(project, LlmError("503"), answer("bowling.py", DONE))
    assert report.problem == ""
    with pytest.raises(LlmError):
        work(project, LlmError("down"), LlmError("down"))


@pytest.mark.parametrize("window", [4_096, 8_192, 32_768])
def test_request_and_answer_always_fit_the_window(project, window):
    for number in range(40):
        body = "\n".join(f"def function_{number}_{i}(x):\n    return x + {i}" for i in range(60))
        (project / f"module_{number}.py").write_text(body + "\n")
    verdict = Verdict(False, "E   boom\n" * 20_000)
    _, model = work(project, answer("bowling.py", DONE), window=window, verdict=verdict)
    _, max_tokens = model.requests[0]
    assert estimate_tokens(prompt_of(model)) + max_tokens <= window
    assert GAME in prompt_of(model)


def test_window_and_task_size_are_checked(project):
    with pytest.raises(ConfigError, match="at least 4096"):
        ConfiguredRoleModels(POLICY, None, 1).for_role("engineer")
    engine = DirectEngine(OneModel(ScriptedModel(), 4_096), ContextBuilder(NoGit()), None)
    task = Task("big", "Big", "word " * 5_000)
    with pytest.raises(ConfigError, match="split it"):
        engine.work(Assignment(Role.ENGINEER, task, "c", Verdict(False), lambda _: True), project)


def test_only_the_first_failure_is_shown_in_full(project):
    output = ("____ test_a ____\n\nE   first\n____ test_b ____\n\nE   second\n"
              "==== short test summary info ====\n2 failed, 3 passed in 0.10s\n")
    verdict = read_failure(output)
    assert verdict.passing == 3 and [f.test for f in verdict.failures] == ["test_a", "test_b"]
    _, model = work(project, answer("bowling.py", DONE), verdict=verdict, note="It was undone.")
    prompt = prompt_of(model)
    assert "E   first" in prompt and "E   second" not in prompt
    assert "Also failing: test_b" in prompt and "It was undone." in prompt


def test_patches_match_despite_trailing_blanks():
    patch = Patch("a.py", (("x = 1\ny = 2", "x = 3"),))
    assert patch.apply("x = 1  \ny = 2\nz = 4\n") == "x = 3\nz = 4\n"
    with pytest.raises(EditError, match="does not match"):
        patch.apply("other\n")
    with pytest.raises(EditError, match="2 places"):
        Patch("a.py", (("x", "y"),)).apply("x x")


def test_reply_with_rewrite_and_patch():
    reply = ("**FILE: `new.py`**\n\n```python\na = 1\n```\n\nEDIT: old.py\n<<<<<<< SEARCH\nb = 1\n"
             "=======\nb = 2\n>>>>>>> REPLACE\n")
    rewrite, patch = parse_reply(reply, ())
    assert (rewrite.path, rewrite.apply(None)) == ("new.py", "a = 1\n")
    assert (patch.path, patch.apply("b = 1\n")) == ("old.py", "b = 2\n")


def test_outline_keeps_the_interface_and_named_bodies():
    source = ("import os\n\nclass A:\n    def keep(self, x):\n        return x\n\n"
              "    def drop(self):\n        return os.name\n")
    short = outline("a.py", source, frozenset({"keep"}))
    assert "return x" in short and "def drop(self):" in short and "os.name" not in short


def test_relevant_files_come_first():
    files = {"a/unrelated.py": "", "a/parse.py": "from .model import Entry", "a/model.py": "",
             "tests/test_parse.py": "from a.parse import parse", "zebra.py": ""}
    ranked = rank(files, "Fix dates", "tests/test_parse.py:3: AssertionError")
    assert ranked[:3] == ["a/parse.py", "tests/test_parse.py", "a/model.py"]


def test_stuck_model_explains_before_it_writes(project):
    report, model = work(project, Completion(text="roll() ignores pins.", usage=Usage(1, 1)),
                         Completion(text=answer("bowling.py", DONE), usage=Usage(1, 1)), stuck=1)
    first, second = ("\n".join(m.content for m in messages) for messages, _ in model.requests)
    assert "Do not write code yet" in first and "FILE:" not in first
    assert "# Why it fails\n\nroll() ignores pins." in second
    assert report.usage == Usage(2, 2) and (project / "bowling.py").read_text() == DONE


def test_review_accepts_complete_work_and_applies_fixes(project):
    report, model = work(project, "COMPLETE", method="review")
    assert report.problem == "" and (project / "bowling.py").read_text() == GAME
    assert "sentence by sentence" in prompt_of(model)
    work(project, answer("bowling.py", DONE), method="review")
    assert (project / "bowling.py").read_text() == DONE


def test_servans_own_files_are_not_sent(project):
    for rel in ("AGENTS.md", "opencode.json", "wiki/index.md", "tools/wiki-status.sh", "uv.lock"):
        (project / rel).parent.mkdir(exist_ok=True)
        (project / rel).write_text("noise")
    (project / "STANDARDS.md").write_text("Use type hints.")
    _, model = work(project, answer("bowling.py", DONE))
    assert "noise" not in prompt_of(model) and "AGENTS.md" not in prompt_of(model)
    assert "Use type hints." in prompt_of(model)
