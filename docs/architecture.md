# Architecture

servan runs agents on a project and stands between them and everything else: it decides what a model
sees, checks what it changes, and judges the result by a command. Interactive agents, such as the
one that interviews you about scope, run in [OpenCode](https://opencode.ai). Tasks live in
[Beads](https://github.com/gastownhall/beads) or in markdown files.

```mermaid
flowchart LR
    subgraph config [Configuration]
        global["~/.config/servan<br/>providers with zones,<br/>models, profiles"]
        project[".servan.toml<br/>checks, entitlements,<br/>confidential files"]
    end
    config --> policy{{AccessPolicy}}
    beads[("Beads")] -- "task with a role" --> loop(["servan run"])
    policy -- "who may see and write what" --> loop
    subgraph house [Your network]
        loop
        repo[("repository")]
        local["local models"]
    end
    cloud["cloud models"]
    loop <-- "worktree, commits" --> repo
    loop <-- "any file the role may read" --> local
    loop <-- "no confidential file or value" --> cloud
    loop -- "every request and refusal" --> logs[("audit logs")]
    loop -- "done or blocked" --> beads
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
| `governance` | Who may see and write what, masking, audit logs |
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
- When attempts keep failing on a test the tester wrote for this task, the tester has to find the
  sentence of the task that demands it, and corrects or drops the test if there is none. The task
  page lists such tests. Tests that came with the project are never questioned.
- With `review = true` the engineer compares the finished work with the task once more. This is meant
  for models without reasoning; the others have done it already and take minutes to do it again.
- A task can name its own check. The project's check has to keep passing too, if it did before.
- Work that stays unfinished is kept on the branch `servan/<task>`.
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
servan checks the changes, but cannot limit what the agent reads. It therefore refuses this engine
in projects with confidential files.

### Entitlements

`[entitlements.<role>]` in `.servan.toml` lists what a role may read and write. servan compares every
change with it after each attempt and undoes the rest. Some rules always hold: the tester writes
test files only, nobody else changes existing tests, and no agent changes servan's configuration,
the git hooks, CI, the standards or the wiki.

A task names its role, in the frontmatter of its file (`role: data-engineer`) or as the Beads label
`role:data-engineer`. Without one it goes to the `engineer`.

### Confidential data

Every provider belongs to a zone, `local` or `external`. Files that match `[data] confidential` are
treated like this:

| | Cleared role, local model | Any other role |
|---|---|---|
| The files | copied into the worktree, read-only | absent from the worktree |
| Requests | contain them, large tables only with their first lines | do not mention them, and their values are masked |
| Test output | unchanged | masked |
| Changes that contain identifying values | undone | undone |

Clearing a role whose model is external is a configuration error for every command. Output that
goes into the ledger is masked too, because every role can read it.

The worktree is created from git, and confidential files are usually ignored there. servan copies
them from your checkout while a cleared role works and never commits them, tracked or not.

Two logs in `.servan/logs/` keep the evidence: `sent.jsonl` with the files, model, zone and number of
masked values of each request, and `refused.jsonl` with each refused write and the reason.

Every finished task adds a line with its attempts, tokens and cost to `.servan/logs/runs.jsonl`.

## The council

A spec marked as contested goes to a vote with `servan council SPEC.md`.

```mermaid
sequenceDiagram
    actor human as You
    participant servan
    participant voters as Voters<br/>engineer, tester, reviewer, librarian
    participant architect as Architect
    participant boss as Boss
    human->>servan: servan council SPEC.md
    loop up to max_cycles rounds
        servan->>voters: proposal, from round 2 with anonymous objections
        Note over voters: each votes alone and<br/>may block only in its own lane
        voters-->>servan: verdict, objections with evidence, best counterargument
        alt nothing blocks
            servan-->>human: consensus, minutes in wiki/meetings/
        else a blocking objection, rounds left
            servan->>architect: proposal and blocking objections
            architect-->>servan: revised proposal
        end
    end
    opt still blocked after the last round
        servan->>boss: unresolved objections
        boss-->>servan: the one question to decide
        servan-->>human: question, minutes with all objections, exit code 4
    end
```

1. Every voter judges the proposal alone. They are asked at the same time, except for models on a
   local server, which take turns because it can hold few of them in memory.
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
- The check runs code a model has written, with your permissions. servan does not stop malicious
  code from reading files by itself. Use a container for models you do not trust.
- Masking knows the values of text files. The content of PDFs, images, spreadsheets and databases
  cannot be recognised in other text, only the files themselves are withheld.
- A value whose words all occur in the public files of the project is not masked.
- The policy applies to `servan run`. Interactive OpenCode sessions follow the permissions in their
  role files.
- The warden replaces a subagent's session with a top-level one. The orchestrator sees its
  subagent fail and the new session carries on with the bead.
- The OpenCode adapters were checked against version 1.18.15, the Beads adapter
  against 1.3.4.
