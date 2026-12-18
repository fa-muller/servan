"""The command line. This module builds the object graphs and owns all console output."""
from __future__ import annotations

import itertools
import os
import pathlib
import sys
import urllib.parse
from collections.abc import Iterator
from typing import Annotated, Any

import typer
import typer.core

from .. import __version__
from ..agents import OpenCodeAgent
from ..canary import AgentTrial, CanaryRunner
from ..check import CheckService
from ..config import GlobalConfig, ProjectConfig
from ..config.council_settings import CouncilSettings
from ..config.loader import ConfigLoader
from ..config.provider import ProviderConfig, ProviderKind
from ..config.run_config import EngineKind
from ..config.standards_loader import StandardsLoader
from ..context import ContextBuilder
from ..council import (
    AgentVoterBackend,
    CouncilEngine,
    DispatchVoterBackend,
    GovernedVoterBackend,
    MinutesWriter,
    OllamaVoterBackend,
    OpenAICompatibleVoterBackend,
    VoterBackend,
)
from ..engines import AgentEngine, ConfiguredRoleModels, DirectEngine, Engine
from ..errors import ConfigError, ServanError
from ..governance import AccessPolicy, AuditLog
from ..infrastructure import SubprocessRunner, SystemClock
from ..ledger import BeadsLedger
from ..library import ItemKind, LibraryLoader, LibraryService
from ..lint import LintEngine, Severity
from ..logging_setup import configure_logging, get_logger, log_file
from ..observability import (
    ContextWarden,
    MetricsRegistry,
    MetricsServer,
    OpenCodeSessionControl,
    OpenCodeSessionSource,
    WatchDaemon,
    WatchError,
    summarize,
)
from ..rendering import SyncService
from ..rendering.standards_renderer import render_standards_md
from ..run import (
    ConfidentialData,
    RunHistory,
    RunService,
    TaskLoop,
    WikiRecorder,
    find_task,
    ready_tasks,
)
from ..scaffold import InitService, PackagedTemplateSource, ScaffoldService
from ..status import StatusService
from ..survey import DEFAULT_OUT as DEFAULT_SURVEY
from ..survey import SurveyCollector
from ..tasks import Task
from ..team import Team, TeamResolver

EXIT_FINDINGS = 3
EXIT_ESCALATED = 4
EXIT_REGRESSION = 5
EXIT_UNFINISHED = 6
OLLAMA_PORT = 11434

_log = get_logger("cli")


class _ErrorReportingGroup(typer.core.TyperGroup):
    """Turns failures into one line on stderr and the exit code of the error type."""

    def invoke(self, ctx: Any) -> Any:
        try:
            return super().invoke(ctx)
        except ServanError as exc:
            _log.error("%s", exc)
            typer.secho(f"servan: {exc}", fg="red", err=True)
            raise typer.Exit(exc.exit_code) from exc


app = typer.Typer(cls=_ErrorReportingGroup, no_args_is_help=True, add_completion=False,
                  invoke_without_command=True,
                  help="Coding agents with data governance: each role has its own model, and only "
                       "local models see confidential data.")
standards_app = typer.Typer(no_args_is_help=True, help="Inspect your house rules.")
library_app = typer.Typer(no_args_is_help=True, help="Manage reusable agents and skills.")
app.add_typer(standards_app, name="standards")
app.add_typer(library_app, name="library")

Project = Annotated[pathlib.Path, typer.Option("--project", "-p", help="Project root.",
                                                exists=True, file_okay=False)]
Server = Annotated[str, typer.Option("--server", help="OpenCode server URL.")]
NoLedger = Annotated[bool, typer.Option("--no-bd", help="Skip the Beads task ledger.")]
HERE = pathlib.Path(".")
LOCAL_OPENCODE = "http://localhost:4096"


def entry_point() -> None:
    try:
        app()
    except Exception as exc:
        if isinstance(exc, OSError) and _reader_has_left():
            raise SystemExit(1) from None
        # Not done yet if the error came before any command, and the traceback belongs in the file.
        configure_logging(pathlib.Path.cwd())
        _log.exception("unexpected error")
        typer.secho(f"servan: unexpected error: {exc!r} (details in "
                    f"{log_file(pathlib.Path.cwd())})", fg="red", err=True)
        raise SystemExit(1) from exc


def _reader_has_left() -> bool:
    """Whether nobody reads the output any more, as after `servan status --json | head`."""
    try:
        sys.stdout.flush()
    except OSError:
        # The interpreter flushes once more when it exits and would complain about the same pipe.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return True
    return False


@app.callback()
def main(ctx: typer.Context,
         version: Annotated[bool, typer.Option("--version", is_eager=True)] = False,
         config_dir: Annotated[pathlib.Path | None, typer.Option(
             "--config-dir", help="Use this instead of $SERVAN_CONFIG_DIR.")] = None) -> None:
    configure_logging(pathlib.Path.cwd())
    ctx.obj = ConfigLoader(config_dir)
    if version:
        typer.echo(f"servan {__version__}")
        raise typer.Exit()


@app.command()
def new(name: str, no_bd: NoLedger = False) -> None:
    """Create a project from the template."""
    service = ScaffoldService(PackagedTemplateSource(), SubprocessRunner())
    typer.echo(f"created {service.create(pathlib.Path(name), with_ledger=not no_bd)}")


@app.command()
def init(project: Project = HERE,
         scan: Annotated[bool, typer.Option("--scan", help="Also run `servan survey`.")] = False,
         no_bd: NoLedger = False,
         dry_run: Annotated[bool, typer.Option(
             "--dry-run", help="Print the plan and change nothing.")] = False) -> None:
    """Add servan to an existing git repository without changing its files."""
    runner = SubprocessRunner()
    service = InitService(PackagedTemplateSource(), runner,
                          SurveyCollector(runner, SystemClock()))
    plan = service.plan if dry_run else service.apply
    for action in plan(project, scan=scan, with_ledger=not no_bd):
        typer.echo(action.line)
    if dry_run:
        typer.echo("(dry run, nothing written)")


@app.command()
def survey(project: Project = HERE,
           out: Annotated[pathlib.Path, typer.Option(
               "--out", help="Output folder, relative to the project.")]
           = DEFAULT_SURVEY) -> None:
    """Take inventory of a repository. Uses no model and no network."""
    collector = SurveyCollector(SubprocessRunner(), SystemClock())
    markdown, data = collector.write(collector.collect(project, out), project / out)
    typer.echo(f"wrote {markdown} and {data}")


@app.command()
def sync(ctx: typer.Context, project: Project = HERE,
         check: Annotated[bool, typer.Option(
             "--check", help="Write nothing; exit 3 if anything is out of date.")] = False,
         force: Annotated[bool, typer.Option(
             "--force", help="Replace locally edited library installs.")] = False) -> None:
    """Render the configuration into the project's OpenCode files."""
    artifacts = SyncService(ctx.obj).sync(project, check=check, force=force)
    changed = [artifact for artifact in artifacts if artifact.changed]
    if check:
        for artifact in changed:
            typer.echo(f"drift: {artifact.path} ({artifact.summary})")
        if changed:
            raise typer.Exit(EXIT_FINDINGS)
        typer.echo(f"{len(artifacts)} artifacts in sync.")
        return
    for artifact in artifacts:
        typer.echo(f"  {artifact.summary}")
    typer.echo(f"{len(changed)} of {len(artifacts)} artifacts updated.")


@standards_app.command("list")
def standards_list(ctx: typer.Context) -> None:
    """List the available standards."""
    names = _standards(ctx).available()
    typer.echo("\n".join(names) or "no standards found.")


@standards_app.command("show")
def standards_show(ctx: typer.Context, name: str) -> None:
    """Print a standard together with everything it extends."""
    merged = _standards(ctx).load(name)
    typer.echo(render_standards_md(merged, (name,)), nl=False)


def _standards(ctx: typer.Context) -> StandardsLoader:
    return StandardsLoader(ctx.obj.standards_dir)


@library_app.command("list")
def library_list(ctx: typer.Context, project: Project = HERE) -> None:
    """Show library items and whether this project uses them."""
    loader = LibraryLoader(ctx.obj.library_dir)
    team = ctx.obj.load_project(project).team
    for kind, items, used in (("agents", loader.agents(), team.extra_agents),
                              ("skills", loader.skills(), team.skills)):
        typer.echo(f"{kind}:")
        for name in items:
            typer.echo(f"  {name} ({'installed' if name in used else 'available'})")
        if not items:
            typer.echo("  (none)")


@library_app.command("add")
def library_add(ctx: typer.Context, name: str, project: Project = HERE) -> None:
    """Add an agent or skill to the project; the next sync installs it."""
    typer.echo(_library(ctx).add(project, name))


@library_app.command("remove")
def library_remove(ctx: typer.Context, name: str, project: Project = HERE) -> None:
    """Remove an agent or skill. A copy you have edited stays on disk."""
    typer.echo(_library(ctx).remove(project, name))


@library_app.command("new")
def library_new(ctx: typer.Context, kind: ItemKind, name: str) -> None:
    """Start a library item: `servan library new agent|skill NAME`."""
    service = _library(ctx)
    create = service.new_agent if kind is ItemKind.AGENT else service.new_skill
    typer.echo(f"created {create(name)}")


@library_app.command("import")
def library_import(ctx: typer.Context, claude: Annotated[pathlib.Path, typer.Option(
        "--claude", help="Folder of a Claude Code skill.")]) -> None:
    """Copy a Claude Code skill into the library as it is."""
    typer.echo(f"imported {_library(ctx).import_claude(claude)}")


def _library(ctx: typer.Context) -> LibraryService:
    return LibraryService(LibraryLoader(ctx.obj.library_dir))


@app.command()
def check(ctx: typer.Context, project: Project = HERE) -> None:
    """Enforce the machine-checkable standards."""
    findings = CheckService(ctx.obj, _standards(ctx), SubprocessRunner()).check(project)
    for finding in findings:
        typer.echo(str(finding))
    if findings:
        raise typer.Exit(EXIT_FINDINGS)
    typer.echo("check clean.")


@app.command()
def lint(project: Project = HERE) -> None:
    """Check the wiki's frontmatter and links."""
    findings = LintEngine().run(project)
    for finding in findings:
        typer.echo(str(finding))
    if any(finding.severity is Severity.ERROR for finding in findings):
        raise typer.Exit(EXIT_FINDINGS)
    typer.echo("lint clean." if not findings else f"{len(findings)} warning(s), no errors.")


@app.command()
def run(ctx: typer.Context,
        task_id: Annotated[str | None, typer.Argument(
            help="Task from the ledger; by default the next one that is ready.")] = None,
        project: Project = HERE,
        every: Annotated[bool, typer.Option(
            "--all", help="Continue until nothing is ready.")] = False,
        files: Annotated[list[pathlib.Path] | None, typer.Option(
            "--file", "-f", help="Take the task from a markdown file. Repeatable.")] = None,
        ) -> None:
    """Have the team work on a task until its check passes. Exits 6 if one is left undone."""
    if files and (every or task_id):
        raise ConfigError("--file cannot be combined with a task id or --all; a run takes its "
                          "tasks either from files or from the ledger")
    # Read now, so that a mistyped name does not surface after an hour of work on the first file.
    from_files = [Task.from_file(_existing(path)) for path in files or []]
    runner = SubprocessRunner()
    project_config = ctx.obj.load_project(project)
    config = ctx.obj.load_global()
    policy = AccessPolicy(project_config, TeamResolver(config).resolve(project_config))
    audit = AuditLog(project, SystemClock())
    loop = TaskLoop(_engine(config, project_config, policy, audit), runner, project_config.run,
                    policy, ConfidentialData(project, policy, runner), audit,
                    WikiRecorder(SystemClock()))
    ledger = BeadsLedger(project, runner)
    tasks: Iterator[Task]
    if files:
        tasks = iter(from_files)
    elif task_id:
        tasks = iter([find_task(ledger, task_id)])
    else:
        tasks = ready_tasks(ledger) if every else itertools.islice(ready_tasks(ledger), 1)
    service = RunService(loop, RunHistory(project, SystemClock()))
    results = []
    for result in service.run(project, tasks, None if files else ledger):
        results.append(result)
        typer.echo(f"{result.task.id}: {result.summary} "
                   f"({result.usage.tokens_in + result.usage.tokens_cached} tokens in, "
                   f"{result.usage.tokens_out} out, ${result.usage.cost:.4f})")
    if not results:
        typer.echo("nothing is ready.")
    if not all(result.passed for result in results):
        raise typer.Exit(EXIT_UNFINISHED)


def _engine(config: GlobalConfig, project: ProjectConfig, policy: AccessPolicy,
            audit: AuditLog) -> Engine:
    timeout = project.run.timeout_minutes * 60
    if project.run.engine is EngineKind.OPENCODE:
        return AgentEngine(OpenCodeAgent(SubprocessRunner()), policy, timeout)
    return DirectEngine(ConfiguredRoleModels(policy, config, timeout),
                        ContextBuilder(SubprocessRunner()), audit)


@app.command()
def access(ctx: typer.Context, path: Annotated[str | None, typer.Argument(
        help="Show who may read and write this file.")] = None, project: Project = HERE) -> None:
    """Show which role uses which model, where it runs, and what it may see."""
    project_config = ctx.obj.load_project(project)
    team = TeamResolver(ctx.obj.load_global()).resolve(project_config)
    policy = AccessPolicy(project_config, team)
    row = "{:<18} {:<34} {:<9} {}"
    last = path or "confidential files"
    if path:
        # The rules name files from the project root with forward slashes, however it was typed.
        path = _within(project, project / path)
    typer.echo(row.format("role", "model", "zone", last))
    for role, model in sorted(team.items()):
        if path:
            rights = [word for word, allowed in (("read", policy.may_read(role, path)),
                                                 ("write", policy.may_write(role, path)))
                      if allowed]
            answer = " and ".join(rights) or "no access"
        else:
            answer = "cleared" if policy.cleared(role) else "never sent"
        typer.echo(row.format(role, model.qualified_id, model.provider.zone, answer))
    files = ConfidentialData(project, policy, SubprocessRunner()).files
    typer.echo(f"{len(files)} confidential file(s) match {list(policy.confidential_patterns)}")


def _existing(path: pathlib.Path) -> pathlib.Path:
    if not path.is_file():
        raise ConfigError(f"file not found: {path}")
    return path


@app.command()
def status(project: Project = HERE,
           as_json: Annotated[bool, typer.Option(
               "--json", help="Print JSON and write nothing.")] = False) -> None:
    """Publish the task ledger to wiki/status.md."""
    service = StatusService(BeadsLedger(project, SubprocessRunner()), SystemClock())
    if as_json:
        typer.echo(service.collect().to_json(), nl=False)
    else:
        typer.echo(f"wrote {service.write(project)}")


@app.command()
def council(ctx: typer.Context, spec: pathlib.Path, project: Project = HERE) -> None:
    """Put a contested spec to a vote. Exits 4 if a human has to decide."""
    config = ctx.obj.load_global()
    project_config = ctx.obj.load_project(project)
    if not project_config.council.enabled:
        raise ConfigError("the council is disabled in .servan.toml ([council].enabled = false)")
    team = TeamResolver(config).resolve(project_config)
    policy = AccessPolicy(project_config, team)
    rel = _within(project, _existing(spec))
    if policy.is_confidential(rel):
        raise ConfigError(f"{spec} is confidential, and council voters are not cleared for it")
    boss = "boss" if "boss" in team else "orchestrator"
    data = ConfidentialData(project, policy, SubprocessRunner(), unvetted=rel)
    backend = GovernedVoterBackend(_council_backend(config.council, team, boss, policy),
                                   data.redactor, AuditLog(project, SystemClock()),
                                   meeting=f"council:{spec.stem}", spec=rel, boss=boss)
    minutes = CouncilEngine(backend, config.council, team).run(
        topic=spec.stem, proposal=spec.read_text(encoding="utf-8"))
    path = MinutesWriter(SystemClock()).write(project, minutes)
    typer.echo(f"{minutes.outcome}: {len(minutes.rounds)} round(s); minutes at {path}")
    if minutes.outcome == "escalated":
        question = backend.boss_question(team[boss], minutes.topic, minutes.unresolved)
        typer.secho(f"escalated to human: {question}", fg="yellow")
        raise typer.Exit(EXIT_ESCALATED)


def _within(project: pathlib.Path, path: pathlib.Path) -> str:
    """The path as the project's rules name it, or as given when it lies elsewhere."""
    full, root = path.resolve(), project.resolve()
    return (full.relative_to(root) if full.is_relative_to(root) else path).as_posix()


def _council_backend(settings: CouncilSettings, team: Team, boss: str,
                     policy: AccessPolicy) -> VoterBackend:
    models = [team[role] for role in (*settings.voters, "architect", boss) if role in team]
    return DispatchVoterBackend({model.provider_name: _voter_backend(model.provider, policy)
                                 for model in models})


def _voter_backend(provider: ProviderConfig, policy: AccessPolicy) -> VoterBackend:
    if provider.kind is ProviderKind.BUILTIN or provider.base_url is None:
        return AgentVoterBackend(OpenCodeAgent(SubprocessRunner()), policy)
    if urllib.parse.urlparse(provider.base_url).port == OLLAMA_PORT:
        return OllamaVoterBackend(provider.base_url.removesuffix("/v1"))
    return OpenAICompatibleVoterBackend(provider)


@app.command()
def canary(ctx: typer.Context, role: str, candidate: str, project: Project = HERE) -> None:
    """Try a model on the golden beads before giving it a role. Exits 5 if it does worse."""
    runner = SubprocessRunner()
    config = ctx.obj.load_global()
    service = CanaryRunner(config, TeamResolver(config),
                           AgentTrial(OpenCodeAgent(runner), runner), runner)
    report = service.run(project, ctx.obj.load_project(project), role, candidate)
    typer.echo(f"canary {report.role}:")
    typer.echo("| side | model | pass rate |")
    typer.echo("|---|---|---|")
    typer.echo(f"| incumbent | {report.incumbent} | {report.incumbent_pass_rate:.0%} |")
    typer.echo(f"| candidate | {report.candidate} | {report.candidate_pass_rate:.0%} |")
    if report.regressed:
        typer.secho(f"regression: {report.candidate} does worse than {report.incumbent}", fg="red")
        raise typer.Exit(EXIT_REGRESSION)


@app.command()
def watch(ctx: typer.Context, project: Project = HERE, server: Server = LOCAL_OPENCODE,
          port: Annotated[int, typer.Option("--port", help="Port for /metrics.")] = 9105,
          once: Annotated[bool, typer.Option(
              "--once", help="Poll once, act, and exit.")] = False) -> None:
    """Keep busy sessions within their context budget and export Prometheus metrics."""
    config = ctx.obj.load_global()
    registry = MetricsRegistry()
    daemon = WatchDaemon(OpenCodeSessionSource(server, config.models, project),
                         ContextWarden(config.warden),
                         BeadsLedger(project, SubprocessRunner()),
                         OpenCodeSessionControl(server), registry, SystemClock())
    if once:
        actions = daemon.poll_once()
        for action in actions:
            typer.echo(f"{action.kind}: {action.session.session_id} ({action.reason})")
        if not actions:
            typer.echo("no warden actions.")
        return
    try:
        metrics = MetricsServer(registry, "127.0.0.1", port)
    except OSError as exc:
        raise WatchError(f"cannot bind metrics port {port} ({exc}); "
                         "is another `servan watch` running?") from exc
    metrics.start()
    typer.echo(f"metrics on http://127.0.0.1:{metrics.port}/metrics")
    try:
        daemon.serve_forever()
    finally:
        metrics.stop()


@app.command()
def cost(ctx: typer.Context, project: Project = HERE, server: Server = LOCAL_OPENCODE) -> None:
    """Price the project's sessions per role and model."""
    config = ctx.obj.load_global()
    sessions = OpenCodeSessionSource(server, config.models, project).sessions()
    lines = summarize(sessions, config.prices)
    if not config.prices:
        typer.secho("servan: no prices.toml, so every cost shows n/a", fg="yellow", err=True)
    row = "{:<20.20} {:<14.14} {:<16.16} {:>4} {:>24} {:>10}"
    typer.echo(row.format("project", "role", "model", "sess", "tokens in/out/cached", "cost USD"))
    for line in lines:
        folder = pathlib.PureWindowsPath(line.project).name  # splits on both kinds of slash
        typer.echo(row.format(
            folder, line.role, line.model_alias, line.sessions,
            f"{line.tokens_in}/{line.tokens_out}/{line.tokens_cached}",
            "n/a" if line.cost is None else f"{line.cost:.4f}"))
    typer.echo(row.format("total", "", "", sum(line.sessions for line in lines), "",
                          f"{sum(line.cost or 0 for line in lines):.4f}"))
