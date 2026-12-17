# Evals

Does servan get more work done than the agent it drives, with the same model?

## Arms

| Arm | What it does |
|---|---|
| `opencode` | One `opencode run` with the task and the command that checks the project |
| `opencode-split` | The same, with a new session for each task of a backlog |
| `servan` | `servan init`, `servan sync`, then `servan run` on the same tasks |

`opencode-split` separates two effects: it has servan's fresh sessions but none of its checks and
retries.

## Suites

`exercises` are the 34 Python exercises of the
[polyglot benchmark](https://github.com/Aider-AI/polyglot-benchmark), taken from Exercism. The
agent sees every second test. All of them are used for grading, so passing the visible ones is
not enough.

`backlog` is one project with eight tasks that build on each other: a small expense splitter. The
agent gets the descriptions and no tests. 93 hidden tests follow from the wording of the
descriptions, and a reference solution passes all of them. Later tasks change the behaviour of
earlier ones, so the suite also catches regressions.

## Method

- Every run starts in a new container with the tools' versions pinned in the `Dockerfile`.
- Grading happens in a second container without network. It takes the product code only, so
  tests and pytest settings written by the agent have no influence.
- The arms take turns, so a slow hour at the provider affects all of them.
- A run that ends with a provider error is repeated up to twice and then dropped. A run that
  exceeds the time limit counts as unsolved.
- "Wrongly reported as done" counts runs that ended with exit status 0 although hidden tests fail.
- Tasks used while changing servan are development tasks and do not appear in reported results.

## Run them

You need Docker and an API key. Copy `.env.example` to `.env`, fill in the keys you have, and check
them:

```bash
uv run python evals/check_keys.py
uv run python evals/run.py exercises --model alibaba/qwen3.8-flash --trials 2
uv run python evals/run.py backlog --model alibaba/qwen3.8-flash --trials 3
uv run python evals/report.py evals/results/raw/exercises-alibaba_qwen3.8-flash.jsonl
```

The providers are `alibaba`, `deepseek`, `mistral` and `tinker`. Interrupted runs continue where they
stopped. The containers receive the key, so use one with a spending limit.

## Results

December 2026, OpenCode 1.19.6, `qwen3.8-flash` with its default reasoning. The 12 exercises were
drawn at random (seed 0) from the 29 that had not been used to develop servan. Two things changed
after watching the first few of these runs, and servan's runs were then repeated: its own project
files no longer go into requests, and the final review became optional. The same 12 exercises had
been run once before with another model, see "An earlier run" below.

### exercises, alibaba/qwen3.8-flash

12 task(s), medians for tokens.

| Arm | Runs | Solved (95% interval) | Hidden tests passed | Wrongly reported as done | Tokens read | Tokens written |
|---|---|---|---|---|---|---|
| opencode | 24 | 22 (74% to 98%) | 99% | 2 | 57,001 | 2,236 |
| servan | 24 | 19 (60% to 91%) | 97% | 5 | 1,996 | 5,620 |

servan against opencode, solved tasks: -12 points (95% interval -25 to +0).

servan against opencode, hidden tests passed: -2 points (95% interval -4 to +0).

Run times are not reported. OpenCode took between 35 and 520 seconds for comparable work on the
four-core machine used here, for a reason we did not find, so they would say more about the setup
than about the tools.

**Backlog.** Plain OpenCode passed all 93 hidden tests in both trials with `qwen3.8-flash`, and in
one with DeepSeek V4.1 Flash. There is no result for servan yet: it writes tests for each of the eight
tasks first, which takes this model several minutes per task, and no run had finished when this was
written.

**An earlier run.** `results/raw` also has 48 runs with `qwen3.7-flash` without reasoning. They went
through a metering proxy that slowed OpenCode down, so their times mean nothing, and a bug in the
grader, fixed since, lost the test count of the four `paasio` runs. Servan's loop changed
afterwards. The file is there for completeness; no claim rests on it.

**Small models.** In single trials with Gemma 4 E4B (4B parameters, 6 GB graphics card) on one
exercise, OpenCode and pi reported success and passed no hidden test, while servan passed 27 of 31.
The model's reasoning was switched on for the first two and off for servan, so this is an
observation and no comparison. It is the reason the direct engine exists.
