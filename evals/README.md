# Evals

Does servan get more work done than the agent it drives, with the same model?

## Arms

| Arm | What it does |
|---|---|
| `opencode` | One `opencode run` with the task and the command that checks the project |
| `opencode-split` | The same, with a new session for each task of a backlog |
| `pi` | One `pi -p` with the same prompt |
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

You need Docker and a model. OpenCode's free models work without an account, for the OpenCode and
servan arms only:

```bash
uv run python evals/run.py backlog --model opencode/deepseek-v4.1-flash-free --trials 3
```

For hosted models, copy `.env.example` to `.env` and fill in the keys you have. The evals call the
makers' own APIs. `check_keys.py` tells you which keys work:

```bash
uv run python evals/check_keys.py
uv run python evals/run.py exercises --model alibaba/qwen4-35b-a3b --arms opencode,pi,servan
```

The providers are `alibaba`, `deepseek`, `mistral` and `tinker`.

With a model on your own machine all arms can take part. For llama.cpp:

```bash
llama-server -m gemma-4-E4B-it-qat-UD-Q4_K_XL.gguf -c 65536 -np 1 --jinja --alias gemma-4-e4b
MODEL_URL=http://host.docker.internal:8080/v1 MODEL_CTX=65536 \
  uv run python evals/run.py exercises --model local/gemma-4-e4b --arms opencode,pi,servan
```

Summarise with `uv run python evals/report.py evals/results/raw/*.jsonl`. Interrupted runs
continue where they stopped.

## First observation

On the backlog, `deepseek-v4.1-flash` in plain OpenCode passed all 93 hidden tests in its first
trial, and so did `opencode-split`. With a model that strong, the suite leaves nothing for servan
to improve. Results for smaller local models follow.
