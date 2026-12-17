---
type: decision
title: Plan every change before writing any
tags: [decision]
timestamp: 2026-12-17
status: current
---

# Plan every change before writing any

## Context

`sync` ran its renderers one after another and each wrote its own files. A typo in the standards
list was reported after `opencode.json` and the agent files had changed. A library agent
installed before the error was missing from the lockfile, so the next run took it for a foreign
file and never updated it again.

## Decision

Renderers return planned artifacts. `SyncService` writes after all of them have succeeded.
`init` already worked this way and shares its plan with `--dry-run`.

## Consequences

- `sync --check` and `sync` cannot disagree, because they share the plan.
- A renderer cannot see what another is about to write. The library renderer therefore runs last
  and writes complete files.
- A full disk can still interrupt the writing step. Running `sync` again repairs it.
