# Changelog

## Unreleased

### Added

- `servan run` works on tasks until the project's check passes: scratch worktree, failing tests
  first, protected tests, retries with the real output, commit and ledger update at the end.
- The direct engine, made for small models: one request per attempt without tools or history, always
  within the model's context size.
- Entitlements per role, enforced on every change, with a log of refused writes.
- Attempts that make more tests fail are undone.
- `wiki/tasks/` gets a page for every finished task, written from evidence.
- `options` in `models.toml` for extra request fields.
- `evals/` compares servan with plain OpenCode and pi on the same model.
- The council can ask providers that only OpenCode can reach, such as Anthropic.
- `init --no-bd`.

Every command was checked against live versions of OpenCode (1.18.15) and Beads (1.3.4).

### Fixed

- `watch` acted on every stored session. It now acts on busy sessions of the watched project, asks
  for a progress note once per climb, and tells the replacement session which bead to resume.
- `watch` metrics: sessions with the same labels overwrote each other, and ended sessions stayed.
- `cost` subtracted cached tokens that OpenCode had already left out, and ignored reasoning
  tokens. It also listed the server's own project instead of `--project`.
- `canary` passed when `opencode` was not installed, and golden beads shared one worktree.
- `council` reported consensus when voters were missing from the profile. Its `boss` role was
  never used.
- `sync` left a project half updated when a later part of the configuration was wrong.
- `new` ended up with Beads' git hooks instead of its own, so `wiki/status.md` was never
  refreshed. The shipped hook called `bd sync`, which pushes to a remote.
- `init --scan` listed servan's own files in the inventory.
- `init` let `bd init` replace an existing `core.hooksPath`.
- `status` showed arbitrary closed tasks as the latest, out of at most 50.
- `survey` stopped at deleted files, unparsable manifests and non-ASCII file names.
- `check` did not recognise eslint and biome config files.
- Generated files use UTF-8 and LF on every platform.

- `canary ROLE` never used the role: OpenCode ignores agents with `mode: subagent` when it runs
  without its interface. `engineer` and `tester` are now `mode: all`.
- `opencode.json` lacked the context size of custom models, so OpenCode did not compact in time.

### Changed

- `sync` writes only files that differ.
- `status` takes two `bd` calls instead of six: 2.3 s instead of 7.2 s on the machine used for
  testing.
- `watch` reads the messages of busy sessions only and tolerates two failed polls in a row.
- Council voters on different providers answer in parallel.
- The `[warden].recycle_beads` setting is gone. It never had an effect.
- Example config: current Claude models and prices, `product` and `surveyor` in both profiles,
  context sizes for the warden.

## 0.5.0 (2026-08-08)

Standards, a library of agents and skills, `survey`, `init` and `check`. The template gained the
`product` and `surveyor` roles.

## 0.4.0 (2026-08-07)

First tagged version: `new`, `sync`, `status`, `lint`, `council`, `canary`, `watch` and `cost`.
