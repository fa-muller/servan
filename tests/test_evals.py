"""The scripts that compare servan with OpenCode. Docker is replaced by a function."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

EVALS = Path(__file__).parent.parent / "evals"
ARM = {"claimed": True, "visible": True, "seconds": 1.0, "error": "", "crashed": "",
       "tokens_in": 100, "tokens_out": 20, "tokens_cached": 0, "cost": 0.0}


@pytest.fixture
def script(monkeypatch):
    """Loads a script of evals/ by name, the way `python evals/NAME.py` finds its neighbours."""
    def load(name):
        spec = importlib.util.spec_from_file_location(name, EVALS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
        return module

    load("providers")
    return load


@pytest.fixture
def runs(script, tmp_path, monkeypatch):
    """evals/run.py with its cache in a temp folder, a task with four hidden tests, no pauses."""
    module = script("run")
    monkeypatch.setattr(module, "CACHE", tmp_path / "cache")
    module.pauses = []
    monkeypatch.setattr(module.time, "sleep", module.pauses.append)
    task = tmp_path / "task"
    (task / "seen").mkdir(parents=True)
    (task / "hidden").mkdir()
    (task / "expected").write_text("4")
    return module, task


def _out(args) -> Path:
    return Path(next(arg for arg in args if arg.endswith(":/out"))[:-len(":/out")])


def _containers(module, monkeypatch, arm=ARM, grades=None):
    """Containers that leave the given files behind. Returns the names they were started with."""
    names = []

    def docker(*args, minutes, name):
        names.append(name)
        if "/grade.py" in args:
            if grades is not None:
                (_out(args) / "grade.json").write_text(json.dumps(grades))
        elif arm is not None:
            (_out(args) / "arm.json").write_text(json.dumps(arm))
        return True

    monkeypatch.setattr(module, "docker", docker)
    return names


def test_graded_run_counts_the_hidden_tests(runs, monkeypatch):
    module, task = runs
    grades = {"t::a": True, "t::b": True, "t::c": False}
    names = _containers(module, monkeypatch, grades=grades)
    record = module.trial("exercises", "bowling", task, "servan", "alibaba/qwen3.8-flash", 1)
    assert (record["outcome"], record["passed"], record["tests"], record["solved"]) == (
        "graded", 2, 4, False)
    assert record["failed"] == ["t::c"]
    assert names == ["servan-eval-exercises-alibaba_qwen3.8-flash-servan-bowling-1",
                     "servan-eval-exercises-alibaba_qwen3.8-flash-servan-bowling-1-grade"]


def test_docker_that_fails_is_not_a_run_that_hit_the_time_limit(runs, monkeypatch):
    module, task = runs

    def daemon_down(argv, **_):
        raise subprocess.CalledProcessError(125, argv, stderr=b"Cannot connect to the daemon")

    monkeypatch.setattr(module.subprocess, "run", daemon_down)
    record = module.trial("exercises", "bowling", task, "servan", "x/y", 1)
    assert record["outcome"] == "infrastructure"
    assert "Cannot connect to the daemon" in record["error"]


def test_container_that_runs_too_long_is_a_timeout(runs, monkeypatch):
    module, task = runs

    def too_slow(argv, **_):
        if argv[1] == "run":
            raise subprocess.TimeoutExpired(argv, 1)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(module.subprocess, "run", too_slow)
    record = module.trial("exercises", "bowling", task, "servan", "x/y", 1)
    assert (record["outcome"], record["solved"]) == ("timeout", False)


def test_grader_that_fails_does_not_count_as_zero_tests_passed(runs, monkeypatch):
    module, task = runs

    def docker(*args, minutes, name):
        if "/grade.py" in args:
            raise module.DockerError("no space left on device")
        (_out(args) / "arm.json").write_text(json.dumps(ARM))
        return True

    monkeypatch.setattr(module, "docker", docker)
    record = module.trial("exercises", "bowling", task, "servan", "x/y", 1)
    assert record["outcome"] == "infrastructure" and "no space left" in record["error"]


def test_leftover_folder_does_not_stop_a_run_or_lend_it_old_results(runs, monkeypatch):
    module, task = runs
    out = module.CACHE / "runs" / "exercises" / "x_y" / "servan" / "bowling-1"
    out.mkdir(parents=True)
    (out / "grade.json").write_text(json.dumps({"t::a": True, "t::b": True}))
    monkeypatch.setattr(module.shutil, "rmtree", lambda *args, **kwargs: None)
    _containers(module, monkeypatch, grades=None)
    record = module.trial("exercises", "bowling", task, "servan", "x/y", 1)
    assert (record["outcome"], record["passed"]) == ("graded", 0)


def test_provider_errors_are_retried_without_a_pause_after_the_last_one(runs, monkeypatch):
    module, task = runs
    _containers(module, monkeypatch, arm=ARM | {"error": "429"})
    record = module.trial("exercises", "bowling", task, "servan", "x/y", 1)
    assert record["outcome"] == "infrastructure"
    assert module.pauses == [60, 120]


def test_one_run_that_breaks_does_not_cost_the_others_their_results(runs, monkeypatch):
    module, task = runs

    def trial(suite, name, task, arm, model, number):
        if name == "b":
            raise FileExistsError("out")
        return {"task": name, "arm": arm, "trial": number, "outcome": "graded"}

    monkeypatch.setattr(module, "trial", trial)
    plan = [(name, "servan", 1) for name in "abcd"]
    records = list(module.run_plan(plan, dict.fromkeys("abcd", task), "exercises", "x/y", 2))
    assert sorted(record["task"] for record in records) == ["a", "c", "d"]


def test_unknown_task_name_is_named_with_the_ones_there_are(runs):
    module, task = runs
    tasks = {"bowling": task, "wordy": task}
    assert module.select(tasks, None) == tasks
    assert module.select(tasks, "wordy") == {"wordy": task}
    with pytest.raises(SystemExit, match=r"unknown task bowlin; .* bowling, wordy"):
        module.select(tasks, "bowlin,wordy")


def test_class_that_loses_its_only_test_stays_valid_python(runs):
    module, _ = runs
    halved = module.every_other_test(
        "class A:\n    def test_a(self): pass\nclass B:\n    def test_b(self): pass\n")
    compile(halved, "tests.py", "exec")
    assert "test_a" in halved and "test_b" not in halved


@pytest.mark.parametrize(("code", "stderr", "expected"), [
    (1, "servan: http://m/v1/chat/completions answered 429: slow down\n", "answered 429"),
    (1, "servan: no answer from http://m/v1/chat/completions within 1200s\n", "no answer"),
    (1, 'servan: http://m/v1/chat/completions answered 500: {\n "error": "x"\n}\n', "answered 500"),
    (1, "servan: unexpected error: KeyError('http://m/v1/chat/completions') (details in x)\n", ""),
    (1, "servan: `git commit` failed (1): nothing to commit\n", ""),
    (2, "servan: task t does not fit the context of the engineer model; split it\n", ""),
    (6, "", ""),
    (0, "", ""),
], ids=["rate limit", "silence", "answer over several lines", "crash that quotes the address",
        "another error", "configuration", "unfinished", "done"])
def test_only_a_failure_of_the_model_server_is_a_reason_to_repeat_a_servan_run(
        script, code, stderr, expected):
    error = script("arm").provider_error(code, stderr, "http://m/v1/")
    assert (expected in error) if expected else error == ""


def _line(**fields) -> str:
    base = {"suite": "exercises", "model": "x/y", "task": "a", "trial": 1, "arm": "servan",
            "outcome": "graded", "solved": True, "passed": 4, "tests": 4, "claimed": True,
            "tokens_in": 900, "tokens_out": 300, "tokens_cached": 100}
    return json.dumps(base | fields)


def test_report_reads_a_wildcard_the_shell_did_not_expand(script, tmp_path, monkeypatch, capsys):
    (tmp_path / "one.jsonl").write_text(_line() + "\n")
    (tmp_path / "two.jsonl").write_text(_line(task="b", solved=False, passed=1) + "\n")
    monkeypatch.setattr(sys, "argv", ["report.py", str(tmp_path / "*.jsonl")])
    script("report").main()
    assert "| servan | 2 | 1 (" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["report.py", str(tmp_path / "*.csv")])
    with pytest.raises(SystemExit, match="no results file"):
        script("report").main()


def test_runs_without_token_counts_stay_out_of_the_medians(script):
    report = script("report")
    timeout = {"suite": "exercises", "model": "x/y", "task": "b", "trial": 1, "arm": "servan",
               "outcome": "timeout", "solved": False, "passed": 0, "tests": 1}
    runs = [report.Run.model_validate_json(_line()), report.Run.model_validate(timeout)]
    row = report.table(runs)[2]
    assert row.split("|")[-3:-1] == [" 1,000 ", " 300 "]
    assert report.table(runs)[-1] == "1 run(s) hit the time limit and count as unsolved."
