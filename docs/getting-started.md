# Getting started

## Install

You need [git](https://git-scm.com), [uv](https://docs.astral.sh/uv/) and a model: an API key, or a
server with an OpenAI-compatible API such as vLLM, llama.cpp or [Ollama](https://ollama.com).
[Beads](https://github.com/gastownhall/beads/releases) (`bd`) keeps a task list, and
[OpenCode](https://opencode.ai) runs the interactive roles. `servan run --file` works without both.

```bash
git clone https://github.com/fablukm/servan.git
cd servan
uv tool install .
mkdir -p ~/.config/servan
cp -r examples/config/*.toml examples/standards examples/library ~/.config/servan/
```

On Windows this works in Git Bash, which also runs the git hooks and the canary's checks.

## Choose the models

The example config has two profiles.

`local-36gb` runs everything on Ollama and fits a machine with 36 GB of memory:

```bash
ollama pull qwen3.6:27b        # orchestrator, engineer, data
ollama pull deepseek-r1:32b    # architect, product, surveyor, boss
ollama pull glm-4.7-flash      # reviewer, librarian
ollama pull qwen2.5-coder:7b   # tester
ollama pull gemma3:27b         # designer, researcher
```

Start Ollama with `OLLAMA_CONTEXT_LENGTH=32768`. Its default is too small for agent work, and
the example `models.toml` assumes this value.

`online-mixed` uses hosted models. Export the keys named in `providers.toml` and set
`profile = "online-mixed"` in the project's `.servan.toml`.

## Give it a first task

In any git repository with tests, on a branch other than `main`:

```toml
# .servan.toml
profile = "online-mixed"

[roles]
engineer = "api/deepseek"
tester = "api/deepseek"

[run]
check = "uv run pytest -q"
```

```bash
echo "# Add a --version option that prints the version from pyproject.toml" > task.md
servan run --file task.md
```

servan writes a failing test, lets the model work until it passes, and commits both. Your checkout
is only touched at the end, by a fast-forward. Who may see what is the topic of
[configuration](configuration.md#a-project), and
[examples/customer-data](../examples/customer-data/README.md) shows it at work.

## Start a new project

```bash
servan new myapp
cd myapp
servan sync
opencode
```

1. Talk to `@product`. It asks at most two rounds of questions, notes its assumptions and writes
   `wiki/vision.md`, `wiki/roadmap.md` and the backlog.
2. Read the roadmap and `bd list`. Nothing gets built before you agree.
3. Set `check` under `[run]` in `.servan.toml` to the command that runs your tests, switch to a
   feature branch and let servan work through the queue:

   ```bash
   git switch -c feat/first-milestone
   servan run          # the next task
   servan run --all    # until nothing is ready
   ```

   A finished task is committed and closed. An unfinished one is blocked, with the last test
   output in its notes: make it clearer or split it, then reopen it.
4. Review the commits and push them yourself.

## Adopt an existing repository

```bash
cd existing-repo
servan init --scan --dry-run    # shows the plan
servan init --scan
servan sync
opencode
```

`init` creates missing files only. If you already have an `AGENTS.md`, servan's version becomes
`AGENTS.servan.md`. With `--scan` it also takes inventory of the repository. Then:

1. `@surveyor` turns the inventory into an analysis and marks each claim as verified or as a
   hypothesis.
2. `@product` interviews you, knowing what the survey found.
3. `@librarian` moves the verified parts into the wiki.

A good first bead is a characterization test for one of the files the survey lists as most
changed.

### Undo it

Delete `AGENTS.servan.md`, `.servan.toml`, `.servan/`, `.beads/`, `.githooks/`, `.opencode/`,
`tools/wiki-status.sh`, `wiki/`, `specs/`, `raw/`, `STANDARDS.md`, `opencode.json` and the
`.gitattributes` that servan created, as far as they were not there before. Remove the block
under `# --- servan ---` and the Beads lines from `.gitignore`, then run
`git config --unset core.hooksPath`. `servan init --dry-run` beforehand tells you which files
will be new.

## Keep an eye on it

```bash
servan watch            # context warden and Prometheus metrics; needs `opencode serve`
servan cost             # usage so far, priced with prices.toml
servan lint             # wiki links and frontmatter
servan check            # house rules
servan canary engineer local/new-model    # before you change a model
```

The canary needs a few golden beads: markdown files in `tasks/golden/`, each describing a small
task that the current model solves. The optional frontmatter line `check: npm test` names the
command that decides success; the default is `uv run pytest -q`.

## When something goes wrong

| Symptom | Look at |
|---|---|
| `missing ~/.config/servan/providers.toml` | copy the files from `examples/config` |
| an agent stalls or sends malformed tool calls | give its role another model in `profiles.toml`, then `servan sync` |
| the machine swaps | `ollama ps`; two large models are loaded at once |
| `no warden actions`, though a session is nearly full | the model needs a `ctx` in `models.toml`, and one bead has to be in progress |
| `unexpected error` | the logfile, see [exit codes](architecture.md#exit-codes) |
