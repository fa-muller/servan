---
type: decision
title: Collect facts before asking a model
tags: [decision]
timestamp: 2026-08-07
status: current
---

# Collect facts before asking a model

## Context

A model that meets an unfamiliar codebase mixes what it read with what it guesses. Once both are
in the wiki, later agents treat the guesses as facts.

## Decision

Adoption has stages with different authors. `servan survey` counts and lists things and uses no
model. `surveyor` interprets the inventory and labels each claim as verified or hypothesis.
`librarian` moves only verified claims into the wiki. The first two write to `raw/`.

## Consequences

- The inventory is the same on every run apart from its timestamp, so it can be compared.
- Reaching a useful wiki takes three steps and a human who starts them.
