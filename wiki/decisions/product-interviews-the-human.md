---
type: decision
title: One role talks to the human about scope
tags: [decision]
timestamp: 2026-08-07
status: current
---

# One role talks to the human about scope

## Context

Planning needs an interview. OpenCode subagents cannot hold a conversation with the user, and a
separate project manager role would work on the same documents as the product owner.

## Decision

`product` is a primary agent. It interviews the user in at most two rounds, owns
`wiki/vision.md` and `wiki/roadmap.md`, and fills the backlog. Every question comes with the
default it will assume if it gets no answer. `architect` breaks one feature at a time into
tasks, shortly before it is built.

## Consequences

- The user switches between two agents: `product` for planning, the orchestrator for building.
- An unanswered question never blocks the plan. It shows up there as an assumption.
