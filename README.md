# Electronics Support Agent

A customer-support agent for a fictional electronics store. Given a customer message, it looks up
the order, searches the store's policies, checks what the customer is entitled to, and prepares a
return request. Nothing is saved until a staff member approves it.

This is the practical project for AIM414 Autonomous Intelligent Systems (2026/2027).

## Example

> My headphones from order 1042 arrived broken. I want my money back.

The agent is expected to look up order 1042, find the policy on delivery damage, run the
eligibility check, and create a refund request. The run then pauses. A staff member approves or
rejects the request on the demo screen, and the agent writes the final reply with the policy
documents it used.

## Status

All parts are built and covered by automated tests: the store data, the tools, the agent, the MCP
server, document search, the demo screen and the evaluation runner.

The agent tests use a scripted fake model. They check the code around the model, not how well a
real model decides. That is the job of the evaluation below.

## Evaluation results

The 19 cases in `data/eval/cases.json` were run once with each version of the prompt. The main
model was `gemini-3.5-flash-lite`. When it did not answer, `openai/gpt-oss-120b` on Groq took over.

| Correct in 19 cases       | First run | After the prompt fix |
| ------------------------- | --------- | -------------------- |
| Decision                  | 18        | 18                   |
| Tools                     | 18        | 19                   |
| Sources                   | 16        | 19                   |
| All three                 | 14        | 18                   |

The remaining failure is `change-of-mind-opened`: the customer says they tried the laptop for a few
days, and the agent asks whether the box was opened instead of refusing the return.

The prompt was changed after reading the first results and tested on the same cases, so the second
column is likely to be better than the result on new messages. The full output of the last run is
in `results/evaluation.json`.

## Setup

You need [uv](https://docs.astral.sh/uv/) and an internet connection for the first setup.

```bash
uv sync
uv run python -m support_agent.seed
uv run python -m support_agent.rag
cp .env.example .env
```

- `seed` creates the store database. Order dates are calculated from today's date, so run it again
  before a demo. It replaces `data/store.db`, including any saved return requests.
- `rag` downloads a small embedding model and builds the document index. Run it again after
  changing a file in `data/kb/`.
- In `.env`, fill in `GEMINI_API_KEY`, `GROQ_API_KEY`, or both. With both, the second provider is
  used when the first one fails.

## Run the demo

```bash
uv run streamlit run app.py
```

The screen shows the chat, every step the agent takes, the sources, and the staff review with its
Approve and Reject buttons.

## Run the evaluation

```bash
uv run python -m support_agent.evaluation
```

This runs the 19 cases in `data/eval/cases.json` with the real model and saves the actual decision,
tools and sources next to the expected ones in `results/evaluation.json`. That file already holds the
last run, so add `--fresh` to start over. If a free quota runs out, run the command again without
`--fresh`: finished cases are not repeated. The runner approves return requests automatically, in
place of a staff member.

## Run the tests

```bash
uv run pytest
```

No key is needed.

## How it works

```text
customer message
      |
      v
LangChain agent  <-- short-term memory, limit of 10 model calls per message
      |
      |-- lookup_order            MCP server --> SQLite
      |-- search_store_documents  Chroma index of data/kb
      |-- check_eligibility       policy rules in plain Python
      |-- create_return_request   MCP server: prepare
      |         |
      |         v
      |   PAUSE: staff approves or rejects
      |         |
      |         v
      |   MCP server: verify the signature, check again, save
      v
structured reply: decision, message, sources
```

- **Rules are code.** The model never calculates dates or amounts. `policy.py` holds every number,
  and a test fails if a store document states a different one.
- **The model cannot approve.** The staff screen signs the exact request with a secret the model
  never sees. The MCP server verifies the signature before saving.
- **Replies are checked.** A reply that claims a saved request when none was saved is replaced by a
  handover to staff. Sources the search did not return are removed.

## MCP server

The agent starts the server by itself over stdio. It exposes `lookup_order`,
`prepare_return_request` and `save_return_request`. To use it from another MCP client, run:

```bash
uv run python -m support_agent.mcp_server
```

Started this way, it has no approval secret and refuses every save.

## Folders

```text
app.py                      demo screen
data/kb/                    store policies and product guides
data/eval/cases.json        evaluation cases with expected decisions
results/evaluation.json     output of the last evaluation run
src/support_agent/
  agent.py                  agent, staff pause, reply checks
  prompts.py                all text the model reads
  llm.py, settings.py       models, keys and request limits
  tools/                    order lookup, eligibility, return request
  approval.py               staff signature and saving
  mcp_server.py             MCP server
  rag/                      document index and search
  policy.py                 return and warranty rules
  db.py, seed.py, schema.sql  store database
  evaluation.py             evaluation runner
tests/
```

## Data

All customers, orders, products, staff and policies are invented. No real personal data is used.
