# servan

servan runs coding agents under rules they cannot break. Each role has its own model and its own
rights: a cloud model writes the application, while only a model in your own network gets to see
customer data.

In Swiss folklore, a *servan* is a house spirit that keeps the household running.

## Why this exists

Agentic engineering has a data governance problem. A coding agent opens files, runs commands and
sends whatever comes back to its model. If that model is in the cloud, so is the customer record that
a failing test just printed. A prompt can ask the agent to stay away from it, but nothing stops the
agent.

Running everything on local models would solve this, at the price of giving up the stronger ones.
servan splits the work: whatever touches confidential files is restricted to local LLMs, and the
rest may go to the cloud.

The models get no tools of their own. servan reads the files, runs the tests and writes the changes
for them, and it decides each time which model may see the result. That way it can enforce rules a
prompt can only ask for:

| Rule | How servan enforces it |
|---|---|
| Confidential files only reach cleared roles | Others work in a copy of the project without these files, and their requests do not mention them |
| Cleared roles need a model in your own network | A role cleared for confidential data whose provider is external is a configuration error, and nothing starts |
| Values do not leak through test output | Names, addresses and ids from confidential files are masked in every request to a role without clearance |
| Values do not leak into the code | A change that contains them is undone and logged |
| Each role writes only where it may | Anything else is undone; existing tests and the rules themselves are always off limits |
| An agent cannot declare itself done | A test has to fail before the work and pass after it |
| You can prove it | `sent.jsonl` lists each request with its files, model and location, `refused.jsonl` each refused write |

## Performance compared to OpenCode

The rules cost little. With the same model, servan passed 97% of the hidden tests and OpenCode 99%, at
about the same price. servan's model read 31 times fewer tokens to get there.

| | Hidden tests passed | Exercises solved completely | Tokens read per run | Tokens written per run | List price, 24 runs |
|---|---|---|---|---|---|
| servan | 97% | 19 of 24 | **2,100** | 9,700 | $0.12 |
| OpenCode | 99% | 22 of 24 | 67,200 | 3,400 | $0.11 |

Both worked on 12 Python exercises from the
[polyglot benchmark](https://github.com/Aider-AI/polyglot-benchmark), drawn at random, twice each, with
`qwen3.8-flash`. They saw every second test and were graded with all of them.

servan reads so little because there is no agent loop that sends its history again with every step.
It writes more because each attempt sends complete files. OpenCode solved three runs more. With 24
runs each that can be chance, but servan is not the better programmer. Its advantage is that it
keeps confidential data in the house and can show what each model has seen.

The exercises contain no confidential data, so the numbers describe the loop and not the masking.
[Evaluation](docs/evaluation.md) has the method, the intervals and what has not been measured yet.

## Example

```toml
# .servan.toml
profile = "mixed"

[run]
check = "python -m pytest -q"

[data]
confidential = ["data/*"]
identifying = ["customer_id", "full_name", "email", "phone"]

[entitlements.data-engineer]
confidential = true
write = ["shop/customers.py"]
```

```console
$ servan access
role               model                              zone      confidential files
data-engineer      house/qwen3.8-flash                local     cleared
engineer           deepseek/deepseek-flash            external  never sent
tester             deepseek/deepseek-flash            external  never sent
1 confidential file(s) match ['data/*']

$ servan run --file tasks/1-load-customers.md --file tasks/2-count-countries.md
1-load-customers: done in 5 attempt(s); 4 test(s) that failed before pass now
2-count-countries: done in 1 attempt(s); 2 test(s) that failed before pass now
```

The output of `servan run` is from a test with Gemma 4 E4B, a small model on a 6 GB graphics card, as
data engineer. Three times it tried to copy values from the customer file into the code. servan
refused, and the fifth attempt passed. DeepSeek did the second task without receiving the file.

[Getting started](docs/getting-started.md#keep-customer-data-in-the-house) explains how to run this
example, which comes with invented customers.

## How it works

```mermaid
flowchart TD
    task["task with a role"] --> red{"does its check<br/>fail already?"}
    red -- no --> tester["tester writes<br/>failing tests"] --> context
    red -- yes --> context
    subgraph servan
        context["choose files the role may read,<br/>mask confidential values"]
        judge["undo forbidden changes,<br/>run the check"]
    end
    context -- "one request" --> model["model of the role<br/>local or cloud"]
    model -- "files as text" --> judge
    judge -- "first failure" --> context
    judge -- passes --> commit["commit, wiki page,<br/>close the task"]
    judge -- "attempts used up" --> human["task blocked,<br/>best state on a branch"]
    contested["contested spec"] --> council["council: independent votes,<br/>limited rounds"] --> human
```

Every attempt is a single request, built from the repository and cut to the model's context size.
There is no conversation that fills up, so nothing gets forgotten or compacted. An attempt that
makes more tests fail is undone. When a model gets stuck, servan asks for the cause before it asks
for code again.

For models that work well on their own, `engine = "opencode"` hands each attempt to
[OpenCode](https://opencode.ai) instead. An agent with a shell cannot be kept from reading a file,
so servan refuses to combine it with confidential data.

For decisions that are expensive to reverse, `servan council` puts a spec to a vote: several
roles judge it independently, each may block only in its own field, and after a fixed number of rounds
the open question goes to you. The [meeting protocol](docs/architecture.md#the-council) is drawn as a
sequence diagram.

## Install

```bash
git clone https://github.com/fablukm/servan.git && cd servan
uv tool install .
mkdir -p ~/.config/servan
cp -r examples/config/*.toml examples/standards examples/library ~/.config/servan/
```

[Getting started](docs/getting-started.md) covers models, new projects and adopting an existing
repository.

## Commands

| Command | Purpose |
|---|---|
| `servan run` | Work on the next task until its check passes, then commit it |
| `servan access [PATH]` | Show which role uses which model, where it runs and what it may see |
| `servan init` | Add servan to an existing repository without changing its files |
| `servan new NAME` | Create a project from the template |
| `servan sync` | Render the configuration into the project; `--check` finds drift |
| `servan survey` | Take inventory of a repository, without a model |
| `servan check` | Enforce house rules: forbidden literals, lockfile, linter config |
| `servan lint` | Check the wiki's frontmatter and links |
| `servan council SPEC` | Put a contested spec to a vote |
| `servan canary ROLE MODEL` | Compare a model with the current one on golden tasks |
| `servan status` | Publish the task ledger as a wiki page or JSON |
| `servan standards` | List the house rules and preview how they merge |
| `servan library` | Manage reusable agents and skills, including Claude Code skills |
| `servan watch` | Guard the context of OpenCode sessions and export Prometheus metrics |
| `servan cost` | Price the token usage of OpenCode sessions |

Tasks come from markdown files or from [Beads](https://github.com/gastownhall/beads). Each kind of
failure has its own [exit code](docs/architecture.md#exit-codes), so the commands work in CI.

## Design decisions

Each page gives the context, the decision and what it costs:

- [Confidential data needs clearance and a local model](wiki/decisions/confidential-data.md)
- [Small models write code, servan does the rest](wiki/decisions/small-models-write-code-only.md)
- [A command decides when a task is done](wiki/decisions/code-decides-done.md)
- [Vote on contested specs, with lanes and a limit](wiki/decisions/council-with-lanes.md)
- [Check external tools against the real thing](wiki/decisions/verify-external-tools.md)

The [wiki index](wiki/index.md) lists all of them. The code is described in
[architecture](docs/architecture.md), the TOML files in [configuration](docs/configuration.md).

## Limitations

- servan controls what it sends and what it commits. It runs the code a model has written, with your
  permissions, in order to test it. Malicious code could read files on its own, so use a container
  for models you do not trust.
- Masking works on text files. Values inside PDFs, images, spreadsheets or databases are not
  known to servan. The files themselves are still withheld.
- A name that appears in a confidential file and is also an ordinary word of the project is not
  masked.
- The rules hold for `servan run`. An interactive OpenCode session in the same folder is not bound by
  them.
- `run` works on one task at a time.

Planned next: labels for more than two levels of confidentiality, tasks in parallel, and a container
for running the checks. The full list of limits is in
[architecture](docs/architecture.md#known-limits).

## Development

```bash
uv sync
uv run pytest -q
uv run ruff check
uv run mypy
```

The tests need git and nothing else: no network,
model, `bd` or `opencode`. The confidentiality tests start a local and an external model server
and compare every byte the external one receives with the confidential values.

The repository is set up for [Claude Code](https://claude.com/claude-code), with the working rules in
[CLAUDE.md](CLAUDE.md).

## License

[MIT](LICENSE)
