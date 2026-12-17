---
type: decision
title: Small models write code, servan does the rest
tags: [decision]
timestamp: 2026-12-17
status: current
links:
  - { rel: extends, target: wiki/decisions/code-decides-done }
---

# Small models write code, servan does the rest

## Context

Gemma 4 E4B, a model that fits a 6 GB graphics card, was given the bowling exercise in OpenCode and
in pi. Both runs reported success and passed none of the hidden tests.

- In OpenCode it overwrote the file without reading it and renamed the class.
- In pi it left out an argument of the edit tool, printed the code as chat and changed nothing.
- Neither run executed the tests.

The code itself was close. Asked for the same file in a plain request, the model passed 13 to 15 of
the 16 visible tests with its first answer. It failed at being an agent.

## Decision

The direct engine asks for nothing but code. servan selects the files, applies the answer, runs the
tests and shows the first failure. Each attempt is a new request built from the repository.

Three things came out of trying it:

- The answer format goes at the very end of the request. At the top it was forgotten.
- The request says that tests run right after the answer. Otherwise the model checked its work by
  hand, counted letters for minutes and ran out of room.
- Answers are streamed. A silent connection was cut by a proxy while the model was thinking.

## Consequences

- The model cannot explore. If servan picks the wrong files, the attempt is wasted.
- Capable models lose the freedom that makes them good, so the OpenCode engine stays.
- Entitlements are strict, since the model has no other way to act than its answer. This turned out
  to be worth more than the gain for small models: see
  [Confidential data](confidential-data.md).
- With a capable model the engine solves about as many tasks as an agent or slightly fewer. The
  numbers are in `docs/evaluation.md`.
