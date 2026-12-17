---
type: decision
title: A command decides when a task is done
tags: [decision]
timestamp: 2026-12-17
status: current
links:
  - { rel: extends, target: wiki/decisions/deterministic-shell }
---

# A command decides when a task is done

## Context

The template used to describe the work loop in the orchestrator's prompt: claim a task, delegate,
review, close. The model drove the process and also reported its result. That contradicts
[the first decision](deterministic-shell.md), and it costs an extra agent whose whole context is
bookkeeping.

## Decision

`servan run` is the loop. It claims the task, makes sure a test fails before the work, calls the
agent, runs the check, and commits or gives up. The agent changes files and nothing else.

Three rules keep the check meaningful:

- It has to fail before the work, otherwise the tester writes tests first.
- The agent that implements cannot change existing tests.
- Crashes and success messages of the agent are ignored. Only the check counts.

## Consequences

- A task needs a command that can judge it. Work without one, such as research or design, stays
  with the interactive agents.
- One wrong test can block a task. That is visible in the ledger, while a wrong success would not
  be.
- The loop costs tokens. Whether it pays depends on the model, which is why the repository has
  [evals](https://github.com/fablukm/servan/tree/main/evals).
