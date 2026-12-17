---
type: decision
title: Check external tools against the real thing
tags: [decision]
timestamp: 2026-12-17
status: current
---

# Check external tools against the real thing

## Context

servan depends on `bd` and `opencode`, which both change often. Fakes in tests keep passing
when the real tool has moved on. Running servan on this repository and against live servers found
errors that the tests could not:

- `bd init` overwrites `core.hooksPath`, which switched off the hook servan had installed.
- `bd sync` used to export the ledger. It now pushes to a remote.
- `bd list` stops at 50 rows and hides closed tasks unless told otherwise.
- OpenCode reports cached tokens outside `input`, so subtracting them again made costs too low.
- `servan status` wrote a page that `servan lint` rejected.

## Decision

Look at the installed version before relying on a flag or response shape. Keep captured responses
as fixtures, and where the real system reports a result servan also computes, such as the cost of
a session, compare the two in a test.

OpenCode can be tested without a model bill: point a provider at a local server that answers
with a canned completion.

## Consequences

- The known limits in `docs/architecture.md` name the versions that were checked.
- Upgrading either tool is a task of its own.
