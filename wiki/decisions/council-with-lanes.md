---
type: decision
title: Vote on contested specs, with lanes and a limit
tags: [decision]
timestamp: 2026-08-07
status: current
---

# Vote on contested specs, with lanes and a limit

## Context

Some designs are expensive to reverse. Agents that discuss freely tend to agree with whoever
wrote last, and a debate has no natural end.

## Decision

A vote in rounds, after the Delphi method. Voters answer alone in the first round and see
objections without names later. Each may block only in its own field. One editor revises. After a
fixed number of rounds the open question goes to a human.

servan sets the voter's name and lane itself, because a model can claim to be someone else.

## Consequences

- The cost has an upper bound: voters times rounds, plus one revision between rounds.
- A human sees a deadlock as one question and can read every objection in the minutes.
- A council with a missing voter or editor is a configuration error. It used to pass with the
  voters it had, or with none.
