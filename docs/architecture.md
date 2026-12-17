# Architecture

servan prepares the ground for a team of coding agents and checks what they do. It calls models
in one place only, the council. The agents themselves run in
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
    gates(["lint, check,<br/>council, canary"])
    human((you))

    config --> sync
    project --> sync
    sync --> files --> opencode
    opencode <--> beads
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
| a model API for the council | `VoterBackend` | `cli/app.py` |
| another task ledger | `TaskLedger` | `cli/app.py` |

`sync` runs in two steps. Each renderer returns planned artifacts, and writing starts once all
of them have succeeded. `sync --check` is the same plan without the second step.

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

Votes are validated against a schema, and the minutes in `wiki/meetings/` keep every objection,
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

The logfile is `.servan/logs/servan.log` in projects that have a `.servan/` folder and
`~/.local/state/servan/servan.log` elsewhere.

## Known limits

- Council voters need an OpenAI-compatible endpoint. Providers that OpenCode handles itself, such
  as `anthropic` in the example config, have no URL servan could call.
- The warden replaces a subagent's session with a top-level one. The orchestrator sees its
  subagent fail and the new session carries on with the bead.
- The OpenCode adapter was checked against version 1.18.15 and the Beads adapter against 1.3.4.
