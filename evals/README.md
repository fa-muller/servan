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
uv run python evals/report.py evals/results/raw/*.jsonl
```

The providers are `alibaba`, `deepseek`, `mistral` and `tinker`. Interrupted runs continue where they
stopped. The containers receive the key, so use one with a spending limit.

## Results

<!-- results -->
