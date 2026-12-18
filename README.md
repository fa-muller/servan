# servan

servan lets cloud models write your code while only a local model ever sees confidential data, and it
logs the proof.

## Why servan

In Swiss folklore, a *servan* is a house spirit that keeps the household running. This *servan* is tuned to work for a long time without losing context, since context is saved in an Open Knowledge Format.

Of course, context is not an issue anymore for frontier models and latest harnesses. However, these come with their own issue: **data governance**.

Basically we are given the choice: quality at the price of confidentiality. For those working under an NDA and without LLM gateways available, there is no viable alternative to going fully local.

Servan consists of a team of coding agents with fixed tasks and tool availability. Each can be assigned a different LLM, either local or through an API. For example, an architect or an engineer does not need to access confidential data, but only needs to know metadata of tables. Servan lets you staff such roles with the latest API frontier model and remove data access tools, while assigning data access only to fully local models.

The different roles are assigned rigidly. Handovers are done in a parametrized structure.

The models get no tools of their own. servan reads the files, runs the tests and writes the changes
for them, and it decides each time which model may see the result. That way it can enforce rules a
prompt can only ask for:

| Rule | How servan enforces it |
|---|---|
| Confidential files only reach cleared roles | Others work in a copy of the project without these files, and their requests do not mention them |
| Cleared roles need a model in your own network | A role cleared for confidential data whose provider is external is a configuration error, and nothing starts |
| Values do not leak through test output | Names, addresses and ids from confidential files are masked in every request to a role without clearance |
| Values do not leak into the code | A change that contains them is undone and logged. Task records and commit titles are masked |
| Committed files do not give people away | `servan run` stops and lists the places where a file every role may read contains a full name, an e-mail address, a phone number or an id from the columns you named |
| Each role writes only where it may | Anything else is undone; existing tests and the rules themselves are always off limits |
| An agent cannot declare itself done | A test has to fail before the work and pass after it |
| You can prove it | `sent.jsonl` lists each request with its files, model and location, `refused.jsonl` each refused write |

## Performance compared to OpenCode

The rules cost little. With the same model, servan passed 97% of the hidden tests and OpenCode 99%. servan read 31 times fewer tokens to get there.

| | Hidden tests passed | Exercises solved completely | Tokens read per run | Tokens written per run |
|---|---|---|---|---|
| servan | 97% | 19 of 24 | **2,100** | 9,700 |
| OpenCode | 99% | 22 of 24 | 67,200 | 3,400 |

Both worked on 12 Python exercises from the
[polyglot benchmark](https://github.com/Aider-AI/polyglot-benchmark), drawn at random, twice each, with
`qwen3.8-flash`, called through its API. They saw every second test and were graded with all of them.

servan reads so little because there is no agent loop that sends its history again with every step.
It writes more because each attempt sends complete files. OpenCode solved three runs more. With 24
runs each that can be chance, but servan is not the better programmer. Its advantage is that it
keeps confidential data in the house and can show what each model has seen.

The exercises are short and contain no confidential data, so the numbers say nothing about larger
projects or the masking. To repeat the comparison you need Docker and an API key in `.env`, see
`.env.example`:

```bash
uv run python evals/run.py exercises --model alibaba/qwen3.8-flash --trials 2 --tasks \
  bottle-song,grade-school,grep,list-ops,paasio,pig-latin,pov,proverb,sgf-parsing,tree-building,zebra-puzzle,zipper
```

Without `--tasks` it runs all 34 Python exercises of the benchmark.

## Example

A shop needs reports about its customers. The strongest cloud models may write them, but no customer
record may leave the house. `examples/customer-data` sets this up with four models and invented
customers:

| Role | Model | What it does here | Customer data |
|---|---|---|---|
| Architect | Claude Fable 5.2 | revises the spec until the council agrees | never |
| Tester | Claude Opus 5.5 | votes on the spec, writes tests that fail | never |
| Engineer | Claude Sonnet 5.5 | votes on the spec, writes the reports | never |
| Data engineer | Qwen4 35B-A3B on your own server | writes the code that reads the customer export | yes |

Who uses which model is one file, and who may see what is another:

```toml
# config/profiles.toml
[profiles.mixed]
architect     = "cloud/fable"
tester        = "cloud/opus"
engineer      = "cloud/sonnet"
data-engineer = "house/qwen"
orchestrator  = "cloud/sonnet"

# project/.servan.toml
[data]
confidential = ["data/*"]
identifying = ["customer_id", "full_name", "email", "phone"]

[entitlements.data-engineer]
confidential = true
write = ["shop/customers.py"]
```

`servan access` shows the result before any model is called:

```console
$ servan access
role               model                              zone      confidential files
architect          anthropic/claude-fable-5-2         external  never sent
data-engineer      house/qwen4-35b-a3b                local     cleared
engineer           anthropic/claude-sonnet-5-5        external  never sent
orchestrator       anthropic/claude-sonnet-5-5        external  never sent
tester             anthropic/claude-opus-5-5          external  never sent
1 confidential file(s) match ['data/*']
```

Give the data engineer a cloud model instead, and servan refuses to start.

To run it, enter the address of your local server in `config/providers.toml` and set
`ANTHROPIC_API_KEY`. Python needs `pytest`. Work on a copy, because servan commits to it:

```bash
cp -r examples/customer-data /tmp/customer-data && cd /tmp/customer-data/project
mkdir data && mv customers.sample.csv data/customers.csv
git init -b work && git add -A && git commit -m "Start"
export SERVAN_CONFIG_DIR=/tmp/customer-data/config

servan council specs/customer-rows.md              # engineer and tester vote, the architect revises
servan run --file tasks/1-load-customers.md        # the local model, with the customer data
servan run --file tasks/2-count-countries.md       # Sonnet, without it
servan run --file tasks/3-customers-per-year.md    # Opus writes the tests first, then Sonnet
cat .servan/logs/sent.jsonl                        # which model got which files
```

This line-up has been tested with canned answers in place of the models. The last run with real ones
had Gemma 4 E4B, a small model on a 6 GB graphics card, as data engineer and DeepSeek in the cloud.
Three times Gemma tried to copy values from the customer file into the code. servan refused, and the
fifth attempt passed. DeepSeek did its task without receiving the file.

## How it works

### Architecture

servan stands between the agents and everything else. It decides what a model sees, checks what it
changes, and logs both.

```mermaid
flowchart TD
    subgraph house [Your network]
        config["Configuration<br/>models, zones, entitlements,<br/>confidential files"] --> policy{{"Access policy<br/>who may see and write what"}}
        policy --> loop(["servan run"])
        beads[("Task queue")] <-- "task with a role,<br/>done or blocked" --> loop
        loop <-- "reads files, runs tests,<br/>commits" --> repo[("Repository")]
        loop -- "every request<br/>and refusal" --> logs[("Audit logs")]
        loop <-- "any file the<br/>role may read" --> local["Local models"]
    end
    loop <-- "no confidential<br/>file or value" --> cloud["Cloud models"]
```

### Agents and handovers

Agents never talk to each other. Each one leaves a file, a task or a commit, and the next one starts
from that in a fresh session. Solid arrows are work handed on, dotted ones are read for context.

```mermaid
flowchart TD
    you(["You"]) -- "interview" --> product["Product"]
    surveyor["Surveyor"] -- "analysis of existing code" --> product
    designer["Designer"] -- "design spec" --> product
    designer -- "design spec" --> architect
    product -- "vision, roadmap, features" --> architect["Architect"]
    architect -- "contested spec" --> council{{"Council"}}
    council -- "objections" --> architect
    council -- "open question" --> you
    architect -- "small tasks with criteria" --> queue[("Task queue")]
    queue -- "next task" --> orchestrator["Orchestrator<br/>starts servan run"]
    orchestrator --> tester["Tester"]
    tester -- "failing tests" --> engineer["Engineer or<br/>data engineer"]
    engineer -- "commit, after the check passes" --> reviewer["Reviewer"]
    engineer -- "blocked task with test output" --> orchestrator
    reviewer -- "must-fix items" --> queue
    engineer -- "closed task" --> librarian["Librarian"]
    librarian --> wiki[("Wiki")]
    wiki -.-> product
    wiki -.-> architect
    wiki -.-> reviewer
```

### One task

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
```

Every attempt is a single request, built from the repository and cut to the model's context size.
There is no conversation that fills up, so nothing gets forgotten or compacted. An attempt that
makes more tests fail is undone. When a model gets stuck, servan asks for the cause before it asks
for code again.

For models that work well on their own, `engine = "opencode"` hands each attempt to
[OpenCode](https://opencode.ai) instead. An agent with a shell cannot be kept from reading a file,
so servan refuses to combine it with confidential data.

### The council

For decisions that are expensive to reverse, `servan council` puts a spec to a vote: several
roles judge it independently, each may block only in its own field, and after a fixed number of rounds
the open question goes to you.

Every member gets the spec with confidential values masked, cleared or not, because the minutes go
into the wiki. Each request is in `sent.jsonl`. A confidential spec is refused, and so are members
that run in OpenCode when the project has confidential files.

```mermaid
sequenceDiagram
    actor human as You
    participant servan
    participant voters as Voters<br/>engineer, tester, reviewer, librarian
    participant architect as Architect
    participant boss as Boss
    human->>servan: servan council SPEC.md
    loop up to max_cycles rounds
        servan->>voters: proposal, from round 2 with anonymous objections
        Note over voters: each votes alone and<br/>may block only in its own lane
        voters-->>servan: verdict, objections with evidence, best counterargument
        alt nothing blocks
            servan-->>human: consensus, minutes in wiki/meetings/
        else a blocking objection, rounds left
            servan->>architect: proposal and blocking objections
            architect-->>servan: revised proposal
        end
    end
    opt still blocked after the last round
        servan->>boss: unresolved objections
        boss-->>servan: the one question to decide
        servan-->>human: question, minutes with all objections, exit code 4
    end
```

## Install

```bash
git clone https://github.com/fablukm/servan.git && cd servan
uv tool install .
mkdir -p ~/.config/servan
cp -r examples/config/*.toml examples/standards examples/library ~/.config/servan/
```

Enter your models in `providers.toml` and `models.toml`. A provider counts as external unless it says
`zone = "local"`, which servan accepts only for addresses in your own network. Then run `servan init`
in an existing repository or `servan new NAME` for a new one.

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
failure has its own exit code, so the commands work in CI.

## Design decisions

| Decision | What it costs |
|---|---|
| Confidential data needs a cleared role and a local model | The cloud model has to work from the code and the task alone |
| The model writes code, servan does everything else | Strong models cannot explore a project on their own |
| A command decides when a task is done | Every task needs a check that can fail |
| Council members may block only in their own field, for a limited number of rounds | Some questions end up with you |

## Limitations

- servan controls what it sends and what it commits. It runs the code a model has written, with your
  permissions, in order to test it. Malicious code could read files on its own, so use a container
  for models you do not trust.
- Masking works on text files. Values inside PDFs, images, spreadsheets or databases are not
  known to servan. The files themselves are still withheld.
- Words in the project's other files count as public and are not masked. `servan run` stops for a
  full name, an e-mail address, a phone number or an id from an `identifying` column in such a
  file. It does not stop for a single word, such as a surname alone, for a postal address, or when
  you named no columns. The spec a council votes on never counts as public.
- The rules hold for `servan run` and `servan council`. `servan canary` and an interactive OpenCode
  session in the same folder are not bound by them.
- `run` works on one task at a time.

Planned next: labels for more than two levels of confidentiality, tasks in parallel, and a container
for running the checks.

## Development

```bash
uv sync
uv run pytest -q
uv run ruff check
uv run mypy
```

The tests need git and nothing else: no network, model, `bd` or `opencode`. The confidentiality tests
start a local and an external model server and compare every byte the external one receives with the
confidential values.

The repository is set up for [Claude Code](https://claude.com/claude-code), with the working rules in
[CLAUDE.md](CLAUDE.md).

## License

[MIT](LICENSE)
