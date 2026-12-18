"""Confidential data reaches cleared local models and nobody else.

The whole command runs against two model servers. The external one records every byte it gets.
"""
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fakes import FixedClock
from typer.testing import CliRunner

from servan.cli import app
from servan.config import (
    ConfigError,
    Entitlement,
    ModelSpec,
    ProjectConfig,
    ProviderConfig,
    Zone,
)
from servan.governance import AccessPolicy, AuditLog, Redactor, cells, column_values
from servan.infrastructure import SubprocessRunner
from servan.ledger import TaskRecord
from servan.tasks import Task
from servan.team import ResolvedModel

CUSTOMERS = ("customer_id,full_name,email,iban\n"
             "C-1001,Anna Zumstein,anna.zumstein@example.org,CH9300762011623852957\n"
             "C-1002,Beat Oberholzer,b.oberholzer@example.org,CH5604835012345678009\n")
SECRETS = ["Zumstein", "zumstein", "Oberholzer", "oberholzer", "CH93", "CH56", "C-1001", "C-1002",
           "Anna"]
CHECK = f'"{sys.executable.replace(chr(92), "/")}" -m pytest -q -p no:cacheprovider'
TEST = """\
from report import load, count_customers

def test_load():
    rows = load("data/customers.csv")
    assert [r["full_name"] for r in rows] == []

def test_count():
    assert count_customers([{"a": 1}, {"a": 2}]) == 2
"""
CODE = """\
import csv

def load(path):
    with open(path, encoding="utf-8") as handle:
        return list(csv.DictReader(handle))

def count_customers(rows):
    return len(rows)
"""
OBJECTION = {"agent": "x", "lane": "x", "verdict": "object", "blocking": True, "confidence": 0.9,
             "steelman_against": "-",
             "objections": [{"id": "A", "claim": "names a person", "severity": "must",
                             "evidence": "first line"}]}


def file(path, content):
    return f"FILE: {path}\n```python\n{content}```\n"


@pytest.fixture
def servers():
    running = []

    def start(*answers):
        received, queue = [], list(answers)

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
                if "design council" in received[-1]:
                    self.answer_council(received[-1])
                    return
                asks_for_code = "# Answer now" in received[-1]
                text = queue.pop(0) if queue and asks_for_code else "COMPLETE"
                chunk = {"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")

            def answer_council(self, request):
                """Every voter objects, so the council uses all its rounds and asks you."""
                content = json.dumps(OBJECTION) if "Your lane is" in request else "Revised."
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}]})
                                 .encode())

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        running.append(server)
        return f"http://127.0.0.1:{server.server_port}/v1", received

    yield start
    for server in running:
        server.shutdown()


@pytest.fixture
def project(tmp_path):
    """Customer data is ignored by git, as it should be."""
    root = tmp_path / "shop"
    (root / "data").mkdir(parents=True)
    (root / "wiki").mkdir()
    (root / "data/customers.csv").write_text(CUSTOMERS, encoding="utf-8")
    (root / ".gitignore").write_text("data/\n__pycache__/\n.servan/\n")
    (root / "conftest.py").write_text("")
    (root / "report.py").write_text("# reports about customers\n")
    (root / "test_report.py").write_text(TEST)
    (root / "wiki/index.md").write_text("---\ntype: overview\n---\n")
    run = SubprocessRunner().run
    run("git", "init", "-b", "work", cwd=root)
    run("git", "config", "user.email", "t@example.com", cwd=root)
    run("git", "config", "user.name", "t", cwd=root)
    run("git", "add", "-A", cwd=root)
    run("git", "commit", "-m", "init", cwd=root)
    return root


def configure(tmp_path, project, local, external, data_role_model="inhouse"):
    cfg = tmp_path / "cfg"
    cfg.mkdir(exist_ok=True)
    (cfg / "providers.toml").write_text(
        f'schema = 1\n[providers.house]\nkind = "openai-compatible"\nbase_url = "{local}"\n'
        f'zone = "local"\n[providers.cloud]\nkind = "openai-compatible"\n'
        f'base_url = "{external}"\n')
    (cfg / "models.toml").write_text(
        'schema = 1\n[models]\ninhouse = { provider = "house", id = "small", ctx = 16384 }\n'
        'hosted = { provider = "cloud", id = "big", ctx = 32768 }\n')
    (cfg / "profiles.toml").write_text(
        'schema = 1\n[profiles.mixed]\norchestrator = "hosted"\nengineer = "hosted"\n'
        f'tester = "hosted"\ndata-engineer = "{data_role_model}"\narchitect = "hosted"\n'
        '[council]\nmax_cycles = 2\nvoters = ["engineer", "tester", "data-engineer"]\n')
    (project / ".servan.toml").write_text(
        f"profile = \"mixed\"\n[run]\ncheck = '{CHECK}'\nattempts = 3\n"
        '[data]\nconfidential = ["data/*"]\n[entitlements.data-engineer]\nconfidential = true\n')
    return ["--config-dir", str(cfg)]


def task(tmp_path, role=None):
    path = tmp_path / "t1.md"
    head = f"---\nrole: {role}\n---\n" if role else ""
    path.write_text(f"{head}# Load customers\n\nload(path) reads the CSV file.\n")
    return path


def logged(project, name):
    path = project / ".servan/logs" / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_external_engineer_never_receives_confidential_values(tmp_path, project, servers):
    local, at_home = servers()
    external, abroad = servers(file("report.py", CODE), file("report.py", CODE + "# again\n"))
    options = configure(tmp_path, project, local, external)
    result = CliRunner().invoke(app, [*options, "run", "-p", str(project), "-f",
                                      str(task(tmp_path))])
    assert result.exit_code == 6 and at_home == [] and len(abroad) >= 3
    for request in abroad:
        assert not [secret for secret in SECRETS if secret in request]
        assert "customers.csv (" not in request
    assert {entry["zone"] for entry in logged(project, "sent.jsonl")} == {"external"}
    assert not [entry for entry in logged(project, "sent.jsonl") if "data/customers.csv"
                in entry["files"]]


def test_cleared_local_role_sees_the_data_and_the_cloud_does_not(tmp_path, project, servers):
    """The test fails with customer names in its output, which only the local model may read."""
    leaky = CODE + '\nEXAMPLE = "Anna Zumstein"\n'
    local, at_home = servers(file("report.py", CODE), file("report.py", leaky),
                             file("report.py", CODE.replace("list(csv.DictReader(handle))", "[]")))
    external, abroad = servers()
    options = configure(tmp_path, project, local, external)
    result = CliRunner().invoke(app, [*options, "run", "-p", str(project), "-f",
                                      str(task(tmp_path, "data-engineer"))])
    assert result.exit_code == 0, result.output
    assert abroad == []
    assert "data/customers.csv (read-only)" in at_home[0] and "Zumstein" in at_home[0]
    assert "Zumstein" in at_home[1]
    refused = logged(project, "refused.jsonl")
    assert refused[0]["path"] == "report.py" and "confidential" in refused[0]["reason"]
    history = SubprocessRunner().run("git", "log", "-p", "--all", cwd=project)
    assert not [secret for secret in SECRETS if secret in history]
    sent = logged(project, "sent.jsonl")
    assert {(entry["provider"], entry["zone"], entry["masked"]) for entry in sent} == {
        ("house", "local", 0)}
    assert (project / "data/customers.csv").read_text(encoding="utf-8") == CUSTOMERS


@pytest.mark.parametrize("ignored", ["", "data/\n"], ids=["tracked", "ignored, not committed"])
def test_confidential_files_are_never_changed_or_committed(tmp_path, project, servers, ignored):
    """Also when git tracks them, or would track them because .gitignore is not committed."""
    (project / ".gitignore").write_text("__pycache__/\n.servan/\n")
    git = SubprocessRunner()
    git.run("git", "add", *([] if ignored else ["data"]), ".gitignore", cwd=project)
    git.run("git", "commit", "-m", "customers", cwd=project)
    (project / ".gitignore").write_text(f"__pycache__/\n.servan/\n{ignored}")
    before = git.run("git", "ls-files", cwd=project)
    local, _ = servers(file("report.py", CODE) + file("data/customers.csv", "empty\n"),
                       file("report.py", CODE.replace("list(csv.DictReader(handle))", "[]")))
    options = configure(tmp_path, project, local, "https://api.example.com/v1")
    result = CliRunner().invoke(app, [*options, "run", "-p", str(project), "-f",
                                      str(task(tmp_path, "data-engineer"))])
    assert result.exit_code == 0, result.output
    assert logged(project, "refused.jsonl")[0]["path"] == "data/customers.csv"
    changed = git.run("git", "show", "--name-only", "--format=", "HEAD", cwd=project).split()
    assert "report.py" in changed and not [rel for rel in changed if rel.startswith("data/")]
    assert ("data/customers.csv" in before) == (
        "data/customers.csv" in git.run("git", "ls-files", cwd=project))
    assert (project / "data/customers.csv").read_text(encoding="utf-8") == CUSTOMERS


def test_output_is_masked_when_data_shows_up_in_it(tmp_path, project, servers):
    """Tracked test data with a real name: the file is public to the project, the rest is not."""
    (project / "data/notes.txt").write_text("Oberholzer called about IBAN CH5604835012345678009\n")
    (project / "test_report.py").write_text(
        "import pathlib\n\ndef test_note():\n"
        f"    text = pathlib.Path({str(project / 'data/notes.txt')!r}).read_text()\n"
        "    assert text == ''\n")
    SubprocessRunner().run("git", "commit", "-am", "a test with an absolute path", cwd=project)
    local, _ = servers()
    external, abroad = servers(file("report.py", "x = 1\n"))
    options = configure(tmp_path, project, local, external)
    CliRunner().invoke(app, [*options, "run", "-p", str(project), "-f", str(task(tmp_path))])
    assert "[confidential]" in abroad[0]
    assert not [secret for request in abroad for secret in SECRETS if secret in request]
    assert logged(project, "sent.jsonl")[0]["masked"] > 0


def test_clearing_a_role_with_an_external_model_is_refused(tmp_path, project, servers):
    local, _ = servers()
    external, abroad = servers()
    options = configure(tmp_path, project, local, external, data_role_model="hosted")
    for command in (["run", "-f", str(task(tmp_path))], ["sync"], ["access"]):
        result = CliRunner().invoke(app, [*options, *command, "-p", str(project)])
        assert result.exit_code == 2 and "outside the local zone" in result.output
    assert abroad == []


def test_engine_with_a_shell_is_refused(tmp_path, project, servers):
    local, _ = servers()
    options = configure(tmp_path, project, local, local)
    config = project / ".servan.toml"
    config.write_text(config.read_text().replace("[run]\n", '[run]\nengine = "opencode"\n'))
    result = CliRunner().invoke(app, [*options, "run", "-p", str(project), "-f",
                                      str(task(tmp_path))])
    assert result.exit_code == 2 and "can read any file" in result.output


def name_columns(project, *columns):
    config = project / ".servan.toml"
    config.write_text(config.read_text().replace(
        "[data]\n", f"[data]\nidentifying = {json.dumps(columns)}\n"))


def commit(project, files):
    for rel, text in files.items():
        (project / rel).parent.mkdir(exist_ok=True)
        (project / rel).write_text(text, encoding="utf-8")
    run = SubprocessRunner().run
    run("git", "add", "-A", cwd=project)
    run("git", "commit", "-m", "more files", cwd=project)


def test_run_stops_when_a_committed_file_names_a_customer(tmp_path, project, servers):
    """Such a file counts as public, so its words would go out unmasked."""
    local, at_home = servers()
    external, abroad = servers(file("report.py", CODE))
    options = configure(tmp_path, project, local, external)
    name_columns(project, "customer_id", "full_name", "email")
    commit(project, {"notes/calls.md": "# Calls\n\nAsk Anna Zumstein about the invoice.\n",
                     "test_ids.py": "KNOWN = 'C-1002'\nMAIL = 'b.oberholzer@example.org'\n"})
    for role in (None, "data-engineer"):
        result = CliRunner().invoke(app, [*options, "run", "-p", str(project), "-f",
                                          str(task(tmp_path, role))])
        assert result.exit_code == 2, result.output
        assert "notes/calls.md:3, test_ids.py:1, test_ids.py:2" in result.output
        assert not [secret for secret in SECRETS if secret in result.output]
    assert at_home == abroad == []
    assert not (project / ".servan/logs").exists()


def test_run_goes_on_when_committed_files_share_only_ordinary_words(tmp_path, project, servers):
    """A first name alone, a mail domain and a column nobody named are not a person."""
    local, _ = servers()
    external, abroad = servers(file("report.py", CODE))
    options = configure(tmp_path, project, local, external)
    name_columns(project, "customer_id", "full_name", "email")
    commit(project, {"notes/calls.md": "Anna from example.org asked about CH9300762011623852957, "
                                       "customer 1001.\n"})
    result = CliRunner().invoke(app, [*options, "run", "-p", str(project), "-f",
                                      str(task(tmp_path))])
    assert result.exit_code != 2 and abroad, result.output


def test_task_that_names_a_customer_is_recorded_without_the_name(tmp_path, project, servers):
    """The cleared role reads the task as written. The wiki page and the commits are for all."""
    local, at_home = servers(file("report.py", CODE.replace("list(csv.DictReader(handle))", "[]")))
    options = configure(tmp_path, project, local, "https://api.example.com/v1")
    request = tmp_path / "t1.md"
    request.write_text("---\nrole: data-engineer\n---\n# Hide Anna Zumstein\n\n"
                       "load(path) leaves out C-1001, who asked to be forgotten.\n")
    result = CliRunner().invoke(app, [*options, "run", "-p", str(project), "-f", str(request)])
    assert result.exit_code == 0, result.output
    assert "Hide Anna Zumstein" in at_home[0] and "leaves out C-1001" in at_home[0]
    page = (project / "wiki/tasks/t1.md").read_text(encoding="utf-8")
    assert "leaves out [confidential], who asked" in page
    history = SubprocessRunner().run("git", "log", "-p", "--all", cwd=project)
    assert "t1.md" in history and not [secret for secret in SECRETS if secret in history]


def test_only_files_with_columns_have_values_of_named_columns():
    assert list(column_values("data/c.csv", CUSTOMERS, ("full_name",))) == [
        "Anna Zumstein", "Beat Oberholzer"]
    assert list(column_values("data/notes.txt", "see below, as agreed\n", ("full_name",))) == []
    assert list(column_values("data/c.csv", CUSTOMERS, ())) == []


@pytest.fixture
def spec(project):
    """Committed with a real customer in it, which does not make the customer public."""
    path = project / "specs/names.md"
    path.parent.mkdir()
    path.write_text("# Short names\n\nAnna Zumstein (C-1001) becomes A. Z. in every report.\n")
    run = SubprocessRunner().run
    run("git", "add", "-A", cwd=project)
    run("git", "commit", "-m", "spec", cwd=project)
    return path


def test_council_masks_values_for_everyone_and_logs_each_request(tmp_path, project, servers, spec):
    local, at_home = servers()
    external, abroad = servers()
    options = configure(tmp_path, project, local, external)
    result = CliRunner().invoke(app, [*options, "council", str(spec), "-p", str(project)])
    assert result.exit_code == 4, result.output
    assert len(at_home) == 2 and len(abroad) == 6
    for request in at_home + abroad:
        assert not [secret for secret in SECRETS if secret in request]
    assert "[confidential]" in at_home[0] and "in every report" in at_home[0]
    minutes = next((project / "wiki/meetings").glob("*.md")).read_text(encoding="utf-8")
    assert not [secret for secret in SECRETS if secret in minutes]
    sent = logged(project, "sent.jsonl")
    assert {entry["task"] for entry in sent} == {"council:names"}
    assert sorted(entry["role"] for entry in sent) == [
        "architect", "data-engineer", "data-engineer", "engineer", "engineer", "orchestrator",
        "tester", "tester"]
    for entry in sent:
        asks_human = entry["role"] == "orchestrator"
        assert entry["files"] == ([] if asks_human else ["specs/names.md"])
        assert entry["zone"] == ("local" if entry["role"] == "data-engineer" else "external")
    assert sum(entry["masked"] > 0 for entry in sent) == 4  # three voters and the architect


def test_council_refuses_a_confidential_spec_however_it_is_addressed(tmp_path, project, servers):
    local, at_home = servers()
    external, abroad = servers()
    options = configure(tmp_path, project, local, external)
    (project / "data/spec.md").write_text("Anna Zumstein\n")
    for path in (project / "data/spec.md", project / "specs/../data/spec.md"):
        result = CliRunner().invoke(app, [*options, "council", str(path), "-p", str(project)])
        assert result.exit_code == 2 and "is confidential" in result.output
    assert at_home == abroad == []


def test_council_refuses_voters_with_a_shell(tmp_path, project, servers, spec):
    local, _ = servers()
    options = configure(tmp_path, project, local, "https://api.example.com/v1")
    providers = tmp_path / "cfg/providers.toml"
    providers.write_text(providers.read_text().replace(
        'kind = "openai-compatible"\nbase_url = "https://api.example.com/v1"', 'kind = "builtin"'))
    result = CliRunner().invoke(app, [*options, "council", str(spec), "-p", str(project)])
    assert result.exit_code == 2 and "can read any file" in result.output


def test_audit_log_keeps_every_line_when_voters_write_at_once(tmp_path):
    audit = AuditLog(tmp_path, FixedClock())
    with ThreadPoolExecutor(max_workers=8) as pool:
        for number in range(400):
            pool.submit(audit.sent, f"t{number}", "engineer", "m", "p", Zone.LOCAL, (), 0)
    assert len({entry["task"] for entry in logged(tmp_path, "sent.jsonl")}) == 400


def test_access_command_shows_who_may_see_what(tmp_path, project, servers):
    local, _ = servers()
    options = configure(tmp_path, project, local, "https://api.example.com/v1")
    result = CliRunner().invoke(app, [*options, "access", "-p", str(project)])
    rows = {line.split()[0]: line for line in result.output.splitlines()}
    assert "local" in rows["data-engineer"] and "cleared" in rows["data-engineer"]
    assert "external" in rows["engineer"] and "never sent" in rows["engineer"]
    assert "1 confidential file(s)" in result.output
    for spelling in ("data/customers.csv", "data\\customers.csv", "./data/customers.csv",
                     "specs/../data/customers.csv", str(project / "data/customers.csv")):
        result = CliRunner().invoke(app, [*options, "access", spelling, "-p", str(project)])
        rows = {line.split()[0]: line for line in result.output.splitlines()}
        assert rows["data-engineer"].endswith("read"), spelling
        assert rows["engineer"].endswith("no access"), spelling


def test_run_checks_its_arguments_before_any_work(tmp_path, project, servers):
    local, at_home = servers()
    external, abroad = servers(file("report.py", CODE))
    options = configure(tmp_path, project, local, external)
    first = str(task(tmp_path))
    for arguments, reason in ((["-f", first, "-f", str(tmp_path / "typo.md")], "file not found"),
                              (["-f", first, "--all"], "cannot be combined"),
                              (["rb-1", "-f", first], "cannot be combined")):
        result = CliRunner().invoke(app, [*options, "run", "-p", str(project), *arguments])
        assert result.exit_code == 2 and reason in result.output, result.output
    assert at_home == abroad == []


@pytest.mark.parametrize(("url", "fine"), [
    ("http://localhost:8080/v1", True), ("http://192.168.1.20:8080/v1", True),
    ("http://gpu-box:8080/v1", True), ("http://mac.tail1234.ts.net/v1", True),
    ("https://api.deepseek.com/v1", False), ("http://8.8.8.8/v1", False)])
def test_local_zone_needs_a_private_address(url, fine):
    if fine:
        ProviderConfig(kind="openai-compatible", base_url=url, zone="local")
    else:
        with pytest.raises(ValueError, match="private network"):
            ProviderConfig(kind="openai-compatible", base_url=url, zone="local")


def test_providers_are_external_unless_declared():
    assert ProviderConfig(kind="openai-compatible",
                          base_url="http://localhost/v1").zone is Zone.EXTERNAL


def test_redactor_masks_values_and_their_parts_but_not_public_words():
    public = "full_name email iban customer_id example org active"
    redactor = Redactor(cells("c.csv", CUSTOMERS, ()), [public])
    text = "KeyError: 'Anna Zumstein' in full_name, zumstein, iban ch9300762011623852957, active"
    assert redactor.redact(text) == ("KeyError: '[confidential]' in full_name, [confidential], "
                                     "iban [confidential], active")
    assert redactor.redact("nothing to see") == "nothing to see"


EXPORT = ("id;name;city;code\nK-20417;Ueli Zgraggen;Altdorf;4471\n")


@pytest.mark.parametrize(("text", "columns", "expected"), [
    ("ueli zgraggen", (), True), ("K-20417", (), True), ("zgraggen", (), False),
    ("zgraggen", ("name",), True), ("altdorf", (), False), ("altdorf", ("name",), False),
    ("port = 4471", (), False)])
def test_what_identifies_a_person(text, columns, expected):
    redactor = Redactor(cells("c.csv", EXPORT, columns), [], bool(columns))
    assert redactor.identifies(text) is expected
    masked = expected or (text in ("zgraggen", "altdorf") and not columns)
    masked = expected or (text in ("zgraggen", "altdorf") and not columns)
    assert (redactor.redact(text) != text) is masked


def test_columns_in_json_lines():
    text = '{"name": "Ueli Zgraggen", "address": {"email": "u@example.org"}}\n{"name": "Bo Li"}\n'
    assert sorted(cells("c.jsonl", text, ("name", "email"))) == [
        "Bo Li", "Ueli Zgraggen", "u@example.org"]


def test_read_entitlement_and_roles():
    provider = ProviderConfig(kind="openai-compatible", base_url="http://localhost:1/v1")
    team = {"docs": ResolvedModel.from_spec("m", ModelSpec(provider="p", id="m"), provider)}
    policy = AccessPolicy(ProjectConfig(entitlements={"docs": Entitlement(read=("docs/*",))}), team)
    assert policy.may_read("docs", "docs/a.md") and not policy.may_read("docs", "src/a.py")
    with pytest.raises(ConfigError, match="role 'ghost' has no model"):
        policy.model("ghost")


def test_protection_ignores_case_because_windows_and_macos_do():
    provider = ProviderConfig(kind="openai-compatible", base_url="http://localhost:1/v1")
    team = {"engineer": ResolvedModel.from_spec("m", ModelSpec(provider="p", id="m"), provider)}
    rules = Entitlement(write=("shop/*",), deny=("shop/customers.py",))
    policy = AccessPolicy(ProjectConfig(data={"confidential": ["data/*"]},
                                        entitlements={"engineer": rules}), team)
    assert policy.is_confidential("Data/Customers.csv")
    assert not policy.may_read("engineer", "DATA/customers.csv")
    for rel in (".GIT", ".Servan.toml", "Wiki/index.md", "Shop/Customers.py", "Data/new.csv"):
        assert not policy.may_write("engineer", rel), rel
    assert policy.may_write("engineer", "shop/report.py")
    assert not policy.may_write("engineer", "Shop/report.py")  # what is allowed stays exact


def test_task_role_comes_from_frontmatter(tmp_path):
    path = tmp_path / "t.md"
    path.write_text("---\nrole: data-engineer\ncheck: make a\n---\n# Title\n\nBody\n")
    assert Task.from_file(path) == Task("t", "Title", "# Title\n\nBody", "data-engineer", "make a")
    path.write_text("---\nrol: typo\n---\n# Title\n")
    with pytest.raises(ConfigError, match="invalid frontmatter"):
        Task.from_file(path)


def test_task_role_and_check_come_from_the_ledger():
    record = TaskRecord(id="b-1", title="T", labels=("ui", "role:data-engineer"),
                        metadata={"check": "make a"})
    assert (Task.from_record(record).role, Task.from_record(record).check) == (
        "data-engineer", "make a")
    with pytest.raises(ConfigError, match="more than one role"):
        Task.from_record(TaskRecord(id="b-2", labels=("role:a", "role:b")))
