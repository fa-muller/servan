---
type: decision
title: Copy library items and remember their hash
tags: [decision]
timestamp: 2026-08-07
status: current
---

# Copy library items and remember their hash

## Context

Agents and skills are shared between projects, but a project often needs a small change to one.
Symlinks would carry that change into every project and break on Windows and in fresh clones.

## Decision

`sync` copies agents and skills into the project and records the hash of each copy in
`.servan/library.lock.json`. If the copy still matches, servan may update it. If not, somebody
edited it, and servan leaves it alone unless it is told `--force`.

Skills use the Agent Skills format without additions, so a Claude Code skill can be imported as
it is.

## Consequences

- Every installed prompt is visible in the project's git history.
- An edited copy stops receiving library updates. `sync` says so in its output.
