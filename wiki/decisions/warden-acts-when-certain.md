---
type: decision
title: The warden acts only when it is certain
tags: [decision]
timestamp: 2026-12-17
status: current
---

# The warden acts only when it is certain

## Context

`servan watch` can end an agent's session. The first version looked at every session OpenCode had
stored, so an abandoned one from months ago could be replaced and prompted to continue. It sent
its request for a progress note on every poll, and the new session was not told what to work on.

## Decision

The warden acts on a session if it is busy, belongs to the watched project, runs a model with a
known context size, and exactly one bead is in progress. The prompt for the new session names
that bead. The old session is deleted after the new one has started.

## Consequences

- Teams that run several beads at once get metrics but no interventions. Matching sessions to
  beads would need an identifier that neither OpenCode nor Beads offers today.
- Polling is cheaper: servan reads the messages of busy sessions only.
