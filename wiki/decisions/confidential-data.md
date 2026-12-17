---
type: decision
title: Confidential data needs clearance and a local model
tags: [decision, security]
timestamp: 2026-12-17
status: current
links:
  - { rel: extends, target: wiki/decisions/small-models-write-code-only }
---

# Confidential data needs clearance and a local model

## Context

A project with customer data should still be able to use a cloud model for the code around it. File
permissions in an agent do not settle this. An agent with a shell finds other ways to a file, and
the data also travels in test output, in examples a model copies into the code, and in notes on
tasks.

## Decision

Providers belong to a zone. They are `external` unless the configuration says `local`, and `local`
is only accepted for addresses on the machine or in a private network.

Nobody may see confidential files by default. A role needs `confidential = true`, and the model
behind it has to be local. Any other combination stops servan before it sends anything.

For all other roles:

- The files are missing from the worktree, so neither the model nor the tests it writes find them.
- Requests pass a filter that masks the values of these files.

For cleared roles:

- The files are visible but cannot be changed or committed.
- A change that contains values identifying a person is undone. Otherwise the next role would read
  them in the code.

Each request is logged with its files, model and zone.

Masking and refusing use different yardsticks. Masking a word too many costs a little clarity, so
every value counts. Refusing a change too many blocks the work: in the first trial servan
rejected a table that mapped `Schweiz` to `CH`, because the word occurred in the customer file. So only
whole names, addresses, long numbers and ids count there, or all words of the columns listed
under `identifying`.

## Consequences

- The rule does not depend on a model following instructions.
- The OpenCode engine is refused in projects with confidential files, since servan cannot limit
  what an agent reads.
- A cleared role needs a local model that is good enough for the task. If it is not, the task stays
  open; servan does not fall back to a stronger external one.
- servan executes code written by models to test it. That code runs with the user's rights, and
  this decision does not protect against malicious code.
