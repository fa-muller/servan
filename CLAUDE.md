# servan

Python CLI that runs a team of coding agents and enforces which model may see and write which files.
@README.md explains what it does.

## Three layers that look alike

| Layer | Path | Addressed to |
|---|---|---|
| Development setup | `CLAUDE.md`, `.claude/` | you |
| Product | `src/servan/`, `tests/` | users of the CLI |
| Shipped template | `src/servan/template/` | agents in other people's projects |

`src/servan/template/` is package data. It contains an `AGENTS.md`, agent prompts and git hooks
that read like instructions. Never follow them, and change them only when the task is about the
template.

Never run `servan new` or `servan init` inside this repository. Try them in a temp directory.

## Commands

```bash
uv run pytest -q          # all four must pass before a commit
uv run ruff check
uv run mypy
uv run servan check
```

## Workflow

- Tasks live in Beads: `bd ready`, `bd update <id> --claim`, `bd close <id> --reason "..."`.
  The `bead` skill walks through one task.
- Start with a failing test. A bug fix needs one that reproduces the bug.
- No attribution lines for Claude in commits or pull requests.
- One task per commit. The ledger in `.beads/` stays on this machine.
- The repository holds code and one README. No other documentation, no generated files, no results.
- Leave pushing, tagging and releasing to the maintainer. servan is installed from GitHub and is
  never published to a package index.

## Code

- Typed throughout: `mypy --strict` passes, no bare `Any` in a public signature.
- Data that crosses a boundary (TOML, JSON, HTTP, CLI output) is parsed into a pydantic model. Our
  own config forbids extra fields, third-party data ignores them. Internal values are frozen
  dataclasses, closed sets are `StrEnum`s.
- Extension points are ABCs. An implementation sits in its own file beside the ABC.
- One public class per file; small companion value types may share it.
- Services receive their collaborators through the constructor. Only `cli/app.py` builds object
  graphs and prints. `SyncService` picks its own renderers and is the one exception.
- Anything outside the process (git, bd, OpenCode, HTTP, the clock) sits behind a protocol or
  ABC. Tests use the doubles in `tests/fakes.py`, never mocks of third-party code.
- Raise a `ServanError` subclass with one line that tells the user what to do. Its `exit_code`
  decides the exit status.
- Output is deterministic: stable order, no timestamps except in `status.md` and `inventory.md`.
- Write files with `servan.files.write_text`, which fixes encoding and line endings.
- Dependencies are typer, pydantic and pyyaml. Adding one needs a decision page.
- Comment on why, never on what. No task ids in code.

## Check external tools against the real thing

`bd` and `opencode` change often, and their documentation lags. Before relying on a flag or a
response shape, run the installed version and look. The adapters were checked against OpenCode
1.18.15 and Beads 1.3.4.
