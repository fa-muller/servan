---
type: decision
title: Keep the deterministic parts out of the model
tags: [decision]
timestamp: 2026-07-29
status: current
---

# Keep the deterministic parts out of the model

## Context

A team of agents needs scaffolding, configuration, a shared memory and quality gates. All of it
could be prompted. Prompted steps get skipped when a context fills up, and nobody notices.

## Decision

servan is a plain program around the agents. Anything with a right answer is code: rendering
config, checking links, counting votes, comparing pass rates. Models get the work that needs
judgment. servan wraps neither OpenCode nor Beads; it calls them as external tools.

Agents never talk to each other. The orchestrator hands out one task and gets one short report
back. Anything worth keeping goes into the ledger or the wiki, where it survives the session.

## Consequences

- Each gate has an exit code, so it works the same in a shell, a git hook and CI.
- servan depends on two fast-moving command line tools. See
  [Verify external tools](verify-external-tools.md).
- Agents cannot settle a question among themselves. The [council](council-with-lanes.md) exists
  for the cases where several opinions are worth their cost.
