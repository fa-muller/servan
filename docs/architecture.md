# Architecture

servan prepares the ground for a team of coding agents and checks what they do. For
small models it also does the agent's work and only asks for code. Interactive agents run in
[OpenCode](https://opencode.ai), and their tasks live in
[Beads](https://github.com/gastownhall/beads); servan drives both through their command line or
HTTP interface.

```mermaid
flowchart LR
    config["~/.config/servan<br/>providers, models, profiles,<br/>prices, standards, library"]
    project[".servan.toml"]
    sync(["servan sync"])
    files["opencode.json<br/>agent files<br/>STANDARDS.md<br/>skills"]
    opencode["OpenCode<br/>agent team"]
    beads[("Beads<br/>task ledger")]
    wiki[("wiki/ and specs/")]
    watch(["servan watch"])
    run(["servan run"])
    gates(["lint, check,<br/>council, canary"])
    human((you))

    config --> sync
    project --> sync
    sync --> files --> opencode
    beads -- "next task" --> run -- "work, retry" --> opencode
    run -- "done or blocked" --> beads
    opencode --> wiki
    watch -- "polls, replaces full sessions" --> opencode
    watch --> beads
    gates -- "exit codes" --> human
    wiki --> gates
    human -- "talks to one agent" --> opencode
```

## Packages

| Package | Responsibility |
|---|---|
| `cli` | Parses arguments, builds object graphs, owns all console output |
| `config` | Reads and validates the TOML layers |
| `team` | Resolves each role to a provider and model |
| `rendering` | Plans and writes the files OpenCode reads (`sync`) |
| `library` | Reusable agents and skills, and the lockfile of what was installed |
| `scaffold` | New projects (`new`) and existing ones (`init`) |
| `survey` | Repository inventory |
| `lint` | Wiki and spec pages: one rule per file |
| `check` | The machine-checkable part of the standards |
| `council` | Votes on contested specs, one backend per API style |
| `run` | The task loop: worktree, failing tests, attempts, commit, record |
| `engines` | Who does the work of an attempt: a plain model or a coding agent |
| `context` | Chooses and shortens files so that a request fits the model |
| `governance` | Entitlements and the log of refused writes |
| `llm` | Chat completions over HTTP |
| `agents` | Runs a coding agent without its interface |
| `tasks` | Tasks and test verdicts |
| `canary` | Model comparison on golden beads |
| `observability` | Sessions, context warden, metrics, cost |
| `ledger` | What servan needs from a task ledger, implemented with `bd` |
| `status` | The ledger as a wiki page or JSON |

## How the code is put together

Services hold the logic and receive their collaborators through the constructor. Everything
outside the process has an interface: `ProcessRunner` and `Clock` in `abstractions.py`, and
package-specific ones such as `TaskLedger`, `SessionSource` and `VoterBackend` next to the
service that uses them. `cli/app.py` connects the real implementations; tests connect the
doubles in `tests/fakes.py`.

To extend servan you add a class beside an existing one:

| To add | Implement | Register it in |
|---|---|---|
| a lint rule | `LintRule` | `lint/rules/__init__.py` |
| another agent harness | `Renderer` | `rendering/sync_service.py` |
| another way to work on a task | `Engine` | `cli/app.py` |
| another coding agent | `CodingAgent` | `cli/app.py` |
| the output of another test runner | `OutputParser` | `tasks/verdict.py` |
| a model API for the council | `VoterBackend` | `cli/app.py` |
| another task ledger | `TaskLedger` | `cli/app.py` |

`sync` runs in two steps. Each renderer returns planned artifacts, and writing starts once all
of them have succeeded. `sync --check` is the same plan without the second step.

## The task loop

`servan run` takes a task from the ledger, or from a markdown file, and works on it in a scratch
git worktree.

```mermaid
flowchart TD
    task[next ready bead] --> before{check fails<br/>already?}
    before -- no --> tester[tester writes tests] --> red{do they fail?}
    red -- "no, once more" --> tester
    red -- yes --> engineer
    before -- yes --> engineer[engineer works<br/>in a fresh session]
    engineer --> restore[servan restores<br/>existing tests] --> after{check passes?}
    after -- "no: output goes into<br/>the next attempt" --> engineer
    after -- yes --> commit[commit, fast-forward<br/>your branch, close bead]
    after -- "attempts used up" --> block[reset, block bead,<br/>keep output in its notes]
```

- The check is a shell command from `.servan.toml`. Its exit status decides whether a task is
  done; what the agent says about its own work is not read.
- A check that passes before any work proves nothing about the task. The tester then writes
  tests that fail, and servan keeps only its changes to test files. If it cannot produce a
  failing test, the task goes ahead and the result says that no test failed before the work.
- The engineer's edits to existing test files are undone before the check runs.
- An attempt after which fewer tests pass is undone. When several attempts bring no progress, the
  files go back to their original state and the next attempt is asked for a different approach.
- A crash or timeout of an agent does not decide anything. If its changes pass, the task is done.
- A finished task adds a page to `wiki/tasks/` in the same commit: the request, the files and
  public names that changed, the tests that failed before, and the writes servan refused. All of
  it comes from what the loop has seen; no model writes the page.
- Nothing is committed to `main` or `master`, and your uncommitted changes are left alone. The
  agent does not see them either.

### Engines

The engine does the work of one attempt. `[run] engine` selects it.

**`direct`**, the default, is made for small models. Every attempt is a single request without
tools and without history. servan picks the files, the model answers with files, and servan checks
and writes them.

- The request is built from the repository each time, within the `ctx` of the model: the task, the
  relevant files in full, others reduced to their signatures, and the first failing test. Files
  are ranked by whether the task or the failure names them and by who imports whom.
- Since there is no conversation, there is nothing to compact and nothing to forget.
- servan refuses an answer that does not parse, that writes where the role may not, or that drops
  a name other files use. The reason goes into the next attempt.

**`opencode`** gives each attempt to OpenCode with its own tools, for models that handle them well.

### Entitlements

`[entitlements.<role>]` in `.servan.toml` lists what a role may write. servan compares every change
with it after each attempt, whichever engine made it, and undoes the rest. Some rules always
hold: the tester writes test files only, the engineer cannot change existing tests, and no agent
changes servan's configuration, the git hooks, CI, the standards or the wiki. Refused writes are
logged in `.servan/logs/refused.jsonl`.

With the direct engine the model cannot run commands or read files at all. With OpenCode it can,
within the permissions of its role file, and only its changes to files are checked.

Every finished task adds a line with its attempts, tokens and cost to `.servan/logs/runs.jsonl`.

## The council

A spec marked as contested goes to a vote with `servan council SPEC.md`.

1. Every voter judges the proposal alone. Providers are asked in parallel, voters on the same
   provider one after another, because a local server can hold few models in memory.
2. Each voter has a lane: the engineer judges feasibility, the tester testability, the reviewer
   correctness and security, the librarian consistency with the wiki. Only a `must` objection
   inside the voter's own lane blocks.
3. If something blocks, the architect revises the proposal and the voters see the open
   objections without names.
4. After `max_cycles` rounds (two by default) the boss model phrases the one question a human
   has to answer, and the command exits with 4.

Providers with an OpenAI-compatible URL are called directly. For the ones OpenCode handles itself,
such as `anthropic` in the example config, servan asks through `opencode run`. Votes are validated
against a schema, and the minutes in `wiki/meetings/` keep every objection,
including the ones that lost.

## The context warden

`servan watch` polls the OpenCode server for the sessions of one project. For each session that
is busy and whose model has a known context size:

- above `soft` (70%) it adds a note to the bead in progress, asking for a progress note and a
  `wip:` commit, once per climb;
- above `hard` (85%) it aborts the session and opens a new one in the same role, with a prompt
  that names the bead to resume. The old session is deleted last.

If no bead or more than one is in progress, the warden cannot tell what the session is working
on and leaves it alone. Three failed polls in a row end the command.

The same poll feeds `http://127.0.0.1:9105/metrics` for Prometheus. There is a
[Grafana dashboard](../examples/grafana/dashboard.json).

| Metric | Labels |
|---|---|
| `servan_sessions_active` | project, role, model, provider |
| `servan_context_fill_ratio` | project, role, model, provider |
| `servan_tokens_total` | the same, plus kind: input, output, cached |
| `servan_cost_usd_total` | project, role, model, provider |
| `servan_beads` | status |

## Who writes what in a servan project

| Path | Written by |
|---|---|
| `wiki/vision.md`, `wiki/roadmap.md` | product agent |
| `wiki/status.md` | git hook or `servan status` |
| `wiki/meetings/` | `servan council` |
| the rest of `wiki/` | librarian agent |
| `specs/` | architect and designer agents |
| `raw/` | you, `servan survey`, surveyor agent |
| `STANDARDS.md`, `opencode.json`, `.opencode/` | `servan sync` |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | an external command or model call failed, or a bug; see the logfile |
| 2 | configuration, missing tool or unusable target |
| 3 | findings from `lint` or `check`, drift from `sync --check` |
| 4 | the council needs a human decision |
| 5 | the canary found a regression |
| 6 | `run` left a task undone |

The logfile is `.servan/logs/servan.log` in projects that have a `.servan/` folder and
`~/.local/state/servan/servan.log` elsewhere.

## Known limits

- `run` works on one task at a time. Independent tasks could run in parallel worktrees, but
  landing them would need merge handling.
- Progress between attempts is measured for pytest, jest, vitest and cargo. With other runners the
  loop only knows passed or failed.
- The direct engine understands imports in Python, JavaScript and TypeScript. Elsewhere it ranks
  files by name.
- The worktree separates files, not privileges. An agent can run any command its role allows, so
  use a container for models or repositories you do not trust. The evals do.
- Tests written by the tester can misread the task, and the engineer cannot change them. Such a
  task ends up blocked.
- The warden replaces a subagent's session with a top-level one. The orchestrator sees its
  subagent fail and the new session carries on with the bead.
- The OpenCode adapters were checked against version 1.18.15, the Beads adapter
  against 1.3.4.
