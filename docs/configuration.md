# Configuration

Settings are split across files by what makes them change. A new API key, a new model and a
project that needs a stronger reviewer are three edits in three places.

| File | Holds | Changes when |
|---|---|---|
| `~/.config/servan/providers.toml` | endpoints and the names of API key variables | you add a provider |
| `~/.config/servan/models.toml` | aliases such as `local/coder` | a better model comes out |
| `~/.config/servan/profiles.toml` | which role uses which alias, council and warden limits | you rebalance the team |
| `~/.config/servan/prices.toml` (optional) | USD per million tokens | prices change |
| `~/.config/servan/standards/*.toml` (optional) | house rules | your conventions change |
| `~/.config/servan/library/` (optional) | reusable agents and skills | you build a new one |
| `.servan.toml` in the project | profile, role overrides, standards, library items | the project needs it |

`$SERVAN_CONFIG_DIR` or `--config-dir` moves the global folder, `$SERVAN_LIBRARY_DIR` the
library. Files carry `schema = 1`, unknown keys are errors, and references between files are
checked before any command acts.

API keys stay in environment variables. `providers.toml` names the variable, and the generated
`opencode.json` refers to it as `{env:NAME}`.

## Providers and zones

```toml
[providers.house]
kind = "openai-compatible"
base_url = "http://gpu-box:8000/v1"
api_key = "none"
zone = "local"

[providers.deepseek]
kind = "openai-compatible"
base_url = "https://api.deepseek.com/v1"
api_key_env = "DEEPSEEK_API_KEY"
```

A provider is external unless it says `zone = "local"`. servan accepts that only for an address on
this machine or in a private network: `localhost`, private IP addresses, names without a dot, and
names that end in `.local`, `.lan`, `.internal`, `.home.arpa` or `.ts.net`.

## A project

```toml
profile = "local-36gb"
standards = ["base", "python"]

[roles]                        # overrides for this project
reviewer = "api/opus"
math-sme = "local/reasoner"

[team]
extra_agents = ["math-sme"]    # from the library; needs an entry in [roles]
skills = ["react-quality"]

[council]
enabled = true

[run]
check = "uv run pytest -q"     # has to pass for a task to count as done
setup = "npm ci"               # optional, once per worktree
engine = "direct"              # or "opencode"
attempts = 12                  # per task; by default 12 for direct, 3 for opencode
review = false                 # true: compare finished work with the task once more
timeout_minutes = 20           # for one attempt

[data]
confidential = ["data/*", "*.pii.csv"]
identifying = ["name", "email"]    # columns that identify people; by default all

[entitlements.data-engineer]
confidential = true            # needs a model in the local zone
write = ["pipelines/*"]        # `*` crosses folders

[entitlements.engineer]
read = ["src/*", "tests/*"]    # by default everything that is not confidential
write = ["src/*", "tests/*"]
deny = ["src/generated/*"]     # beats write
```

Check the result with `servan access`, and for a single file with `servan access data/customers.csv`.

The direct engine needs an `openai-compatible` provider and a `ctx` for the engineer's and the
tester's model. `options` in `models.toml` adds fields to each request, for example to switch off
long reasoning:

```toml
"local/small" = { provider = "ollama", id = "qwen3.5:9b", ctx = 32768, options = { reasoning_effort = "none" } }
```

Files that git ignores, such as `node_modules`, do not exist in the worktree `servan run` uses.
Install them with `setup`.

## Warden and council

```toml
[council]
max_cycles = 2
voters = ["engineer", "tester", "reviewer", "librarian"]

[warden]
soft = 0.70    # ask for a progress note
hard = 0.85    # replace the session
```

Both tables belong in `profiles.toml`. The warden ignores models without a `ctx` in
`models.toml`. The council also needs an `architect` role, and uses the `boss` role for the
final question if the profile has one, otherwise the `orchestrator`.

## Standards

```toml
schema = 1
name = "python"
extends = ["base"]

[testing]
style = "tests-first"
rules = ["Fixtures live in conftest.py."]

[tooling]
linter = "ruff"
lockfile = "uv.lock"

[forbidden]
literals = ["print("]
include = ["*.py"]
exclude_paths = ["src/*/cli/*", "tests/*"]
```

Section and key names are yours to choose. When files are merged, a later value replaces an
earlier one and lists are joined without duplicates. `sync` renders the result to
`STANDARDS.md` for the agents. `check` enforces `[forbidden]` and `[tooling]`.

Preview a merge with `servan standards show python`.

## Library

```
~/.config/servan/library/
├── agents/math-sme.md               an OpenCode agent file
└── skills/react-quality/SKILL.md    an Agent Skills folder
```

`servan library add NAME` puts an item into `.servan.toml`, and the next `sync` copies it into
the project. Agents get the model from the profile; skill folders are copied byte for byte.
`.servan/library.lock.json` records the hash of each copy, so servan can tell when you have
edited one. It then leaves your version alone unless you pass `--force`.

Claude Code skills work without changes, because OpenCode reads the same format:
`servan library import --claude path/to/skill`.
