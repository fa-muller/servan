# servan

[![CI](https://github.com/fablukm/servan/actions/workflows/ci.yml/badge.svg)](https://github.com/fablukm/servan/actions/workflows/ci.yml)

servan sets up a team of coding agents for a repository and keeps it in check. The agents run in
[OpenCode](https://opencode.ai), on local models through [Ollama](https://ollama.com) or on
hosted ones, and take their tasks from [Beads](https://github.com/gastownhall/beads).

In Swiss folklore, a *servan* is a house spirit that keeps the household running.

## Why

Role prompts are the easy part of a multi-agent setup. The trouble starts around them: contexts
fill up, agents forget what was decided, a new model does worse than the old one, and a
design debate between agents never ends. servan handles these with ordinary code, so the result
does not depend on a model remembering an instruction.

| Problem | What servan does |
|---|---|
| Each project has its own copy of the model settings | Layered TOML, rendered by `sync`; `sync --check` finds drift |
| Agents forget between sessions | A wiki with typed pages and a task ledger in git, checked by `lint` |
| A context fills up in the middle of a task | `watch` asks for a progress note, then replaces the session and names the task to resume |
| An agent says it is done when it is not | `run` needs a test that failed before the work and passes after it |
| A model swap makes things worse | `canary` runs both models on known tasks in separate worktrees |
| Nobody can settle a contested design | `council` collects independent votes, limits the rounds and hands a deadlock to you |
| House rules exist only in prompts | `check` enforces the ones a program can check |
| An agent meets an unfamiliar codebase | `survey` collects facts first, and agents mark their own conclusions as hypotheses |

## How it fits together

```mermaid
flowchart LR
    you((you)) <-- "scope, approval" --> product
    you -- "go" --> run([servan run])
    subgraph opencode [OpenCode]
        product
        tester
        engineer
        librarian
    end
    product -- backlog --> beads[(Beads)]
    beads -- "one task at a time" --> run
    run -- "failing tests" --> tester
    run -- "until they pass" --> engineer
    librarian --> wiki[(wiki)]
    config[TOML layers] --> sync([servan sync]) --> opencode
    watch([servan watch]) -- "context, cost" --> opencode
    wiki --> gates([lint, check, council, canary]) -- "exit codes" --> you
```

You plan with `product`. Then `servan run` takes one task at a time: a tester writes tests that
fail, an engineer works until they pass, and servan commits the result or blocks the task. Agents
never talk to each other; what is worth keeping goes into the ledger or the wiki. Commits stay
local until you push them.

The template ships eleven roles: product, orchestrator, architect, engineer, tester, reviewer,
data, designer, researcher, librarian and surveyor.

## Try it

```bash
git clone https://github.com/fablukm/servan.git && cd servan
uv tool install .
mkdir -p ~/.config/servan
cp -r examples/config/*.toml examples/standards examples/library ~/.config/servan/
```

Two commands need neither a model nor any setup in the target repository:

```bash
cd some-repo
servan survey            # inventory in raw/survey/: languages, dependencies, hot spots, TODOs
servan init --dry-run    # what adopting servan would add
```

A project's configuration is short:

```toml
profile = "local-36gb"
standards = ["base", "react-typescript"]

[team]
skills = ["react-quality"]
```

`servan sync` turns it into OpenCode files, and `--check` notices when someone edits them by hand:

```console
$ servan sync
  default model ollama/qwen3.6:27b
  architect -> ollama/deepseek-r1:32b
  engineer -> ollama/qwen3.6:27b
  reviewer -> ollama/glm-4.7-flash
  ...
  standards: base, react-typescript
  library skill react-quality installed
8 of 14 artifacts updated.

$ servan sync --check
drift: .opencode/agent/reviewer.md (reviewer -> ollama/glm-4.7-flash)
$ echo $?
3
```

[Getting started](docs/getting-started.md) covers new projects, adopting an existing repository
and removing servan again.

## Commands

| Command | Purpose |
|---|---|
| `servan new NAME` | Create a project from the template |
| `servan init` | Add servan to an existing repository without changing its files |
| `servan survey` | Take inventory of a repository |
| `servan sync` | Render the configuration into the project |
| `servan standards` | List the house rules and preview how they merge |
| `servan library` | Manage reusable agents and skills, including Claude Code skills |
| `servan run` | Work on the next task until its check passes, then commit it |
| `servan status` | Publish the task ledger as a wiki page or JSON |
| `servan lint` | Check the wiki's frontmatter and links |
| `servan check` | Enforce forbidden literals, lockfile and linter config |
| `servan council SPEC` | Put a contested spec to a vote |
| `servan canary ROLE MODEL` | Compare a model with the current one on golden tasks |
| `servan watch` | Guard context budgets and export Prometheus metrics |
| `servan cost` | Price the project's token usage per role and model |

Each failure has its own [exit code](docs/architecture.md#exit-codes), so the commands work in git
hooks and CI.

## Does it help?

That depends on the model, and the repository measures it instead of claiming it. The
[evals](evals/README.md) give servan, plain OpenCode and pi the same model and the same tasks, and
grade them with tests the agents never see.

## Design decisions

The reasoning behind the design is in short decision pages. These are a good place to start:

- [Keep the deterministic parts out of the model](wiki/decisions/deterministic-shell.md)
- [A command decides when a task is done](wiki/decisions/code-decides-done.md)
- [Vote on contested specs, with lanes and a limit](wiki/decisions/council-with-lanes.md)
- [Collect facts before asking a model](wiki/decisions/facts-before-judgment.md)
- [The warden acts only when it is certain](wiki/decisions/warden-acts-when-certain.md)
- [Check external tools against the real thing](wiki/decisions/verify-external-tools.md), with the
  bugs that only showed up that way

All of them are listed in the [wiki index](wiki/index.md). The structure of the code is described
in [architecture](docs/architecture.md), and the TOML files in
[configuration](docs/configuration.md).

## Development

```bash
uv sync
uv run pytest -q
uv run ruff check
uv run mypy
```

CI runs the same checks on Linux, Windows and macOS. The tests use git but need no network, no
model and neither `bd` nor `opencode`.

The repository uses its own tools: `servan lint` checks the [wiki](wiki/index.md), and tasks are
tracked in Beads. It is set up for [Claude Code](https://claude.com/claude-code), with the working
rules in [CLAUDE.md](CLAUDE.md) and a project skill that takes a task from claim to commit.

Current limits are listed at the [end of the architecture page](docs/architecture.md#known-limits).

## License

[MIT](LICENSE)
