# Architecture

servan prepares the ground for a team of coding agents and checks what they do. It calls models
directly in one place only, the council. The agents run in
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
| `agents` | Runs a coding agent without its interface |
| `run` | The task loop: worktree, failing tests, attempts, commit |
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
| another coding agent | `CodingAgent` | `cli/app.py` |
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
- Each attempt is a new session with the task and the end of the last output. The files of the
  previous attempt stay.
- A crash or timeout of the agent does not decide anything. If its changes pass, the task is done.
- Nothing is committed to `main` or `master`, and your uncommitted changes are left alone. The
  agent does not see them either.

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
- The worktree separates files, not privileges. An agent can run any command its role allows, so
  use a container for models or repositories you do not trust. The evals do.
- Tests written by the tester can misread the task, and the engineer cannot change them. Such a
  task ends up blocked.
- The warden replaces a subagent's session with a top-level one. The orchestrator sees its
  subagent fail and the new session carries on with the bead.
- The OpenCode adapters were checked against version 1.18.15, the Beads adapter
  against 1.3.4.
