# Electronics Support Agent

A customer-support agent for a fictional electronics store. Given a customer message, the finished
agent will look up the order, check the store's policies, decide what the customer is entitled to,
and prepare a return request that a staff member must approve.

This is the practical project for AIM414 Autonomous Intelligent Systems (2026/2027).

## Status

Working today:

- A SQLite store with synthetic customers, products and orders.
- 13 store documents (policies and product guides) in `data/kb/`.
- Three tools the model may call: order lookup, return and warranty eligibility, and return-request
  preparation.
- Saving a return request, which requires a signed staff approval and is not available to the model.
- 19 evaluation cases with their expected decisions in `data/eval/cases.json`.

Not built yet: the LangChain agent, the MCP server, document search (RAG), the demo screen and the
evaluation runner. No evaluation has been run.

## Setup

Install [uv](https://docs.astral.sh/uv/), then run:

```bash
uv sync
```

## Create the store database

```bash
uv run python -m support_agent.seed
```

Order dates are calculated from today's date, so run this again before a demo. It replaces
`data/store.db`, including any saved return requests.

## Run the tests

```bash
uv run pytest
```

## Data

All customers, orders, products, staff and policies are invented. No real personal data is used.
