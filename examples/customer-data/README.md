# Customer data stays in the house

A cloud model and a local model work on the same project. Only the local one may see the customer
export. All people in it are invented.

| Role | Model | May read `data/` | May write |
|---|---|---|---|
| `data-engineer` | a local model | yes | `shop/customers.py` |
| `engineer`, `tester` | DeepSeek | no | everything else in `shop/` and `tests/` |

## Run it

You need a model on a machine you control, served with an OpenAI-compatible API, for example by
vLLM, llama.cpp or Ollama. Put its address and name into `config/providers.toml` and
`config/models.toml`; the example expects `qwen3.8-flash` on port 8080. Then set
`DEEPSEEK_API_KEY`.

Copy the project out of this repository, because servan commits to it:

```bash
cp -r examples/customer-data /tmp/customer-data && cd /tmp/customer-data/project
mkdir data && mv customers.sample.csv data/customers.csv
git init -b work && git add -A && git commit -m "Start"
export SERVAN_CONFIG_DIR=/tmp/customer-data/config
```

Who may see what:

```bash
servan access
servan access data/customers.csv
```

Let both roles work. The first task belongs to the data engineer, the second to the engineer:

```bash
servan run --file tasks/1-load-customers.md --file tasks/2-count-countries.md
```

Then look at the evidence. Every request is listed with its files, the model and where it runs:

```bash
cat .servan/logs/sent.jsonl
cat .servan/logs/refused.jsonl    # exists if a model tried something it may not do
```

## Try to break it

Give the data engineer the cloud model in `config/profiles.toml` and run `servan access`. servan
refuses to start.
