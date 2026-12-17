---
type: decision
title: Split configuration by reason to change
tags: [decision]
timestamp: 2026-07-29
status: current
---

# Split configuration by reason to change

## Context

OpenCode keeps endpoints, models and role assignments in files inside each project. With several
projects, trying a new model would mean editing all of them.

## Decision

One file per reason to change: providers, models, profiles, prices, standards, and a small
`.servan.toml` in the project. Roles refer to model aliases and aliases to providers.
`servan sync` renders the result into the files OpenCode reads.

Unknown keys and dangling references are errors.

## Consequences

- Replacing a model is one line in `models.toml`, followed by `sync` in each project.
- Generated files must not be edited by hand. `sync --check` finds the ones that were.
- There are more files to understand at the start, so the examples have to work as shipped.
