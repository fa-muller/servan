---
name: bead
description: Work one task from the Beads ledger from claim to commit. Use when asked to pick up the next task, continue the backlog, or work on a servan-xxx id.
---

# Work one bead

1. Pick the task: the id you were given, or the first line of `bd ready`. Read it with
   `bd show <id>`, including its notes and links.
2. Claim it with `bd update <id> --claim`. If the description leaves the outcome open, ask
   before writing code.
3. Write a failing test that states the acceptance criterion. For a bug, reproduce it first.
4. Implement the smallest change that passes. File anything else you notice as a new bead with
   `bd create` and leave it alone.
5. Run the four checks from `CLAUDE.md`. If the change touches `bd`, `opencode` or git, also try
   the command for real in a temp directory.
6. Update `docs/` and `CHANGELOG.md` if a user would notice the change.
7. Close with `bd close <id> --reason "<what changed, how you checked>"`, then run
   `bd export -o .beads/issues.jsonl` and `uv run servan status`.
8. Commit code, docs and ledger together. The subject line says what changed; the id goes in the
   body. Don't push.
