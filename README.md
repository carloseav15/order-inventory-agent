# Order and Inventory Agent

A small AI agent that answers questions about orders and stock by looking them up in a database. It is written in Python with FastAPI and uses IBM watsonx.ai for the language model.

> Which orders are delayed because we are waiting for stock?

The model decides which lookup to run. The code runs it, checks the answer and returns it with the records it came from.

All data is invented. Harbor & Pine Supply is a fictional wholesaler, and this is an independent demo project.

## How it works

```mermaid
flowchart LR
    U[Question] --> API[FastAPI /ask]
    API --> A[Agent loop]
    A <--> M[watsonx model]
    A --> T[Read-only tools]
    T --> D[(SQLite)]
    A --> C{Answer traceable to records?}
    C -->|yes| R[Answer and sources]
    C -->|no| F[Fixed fallback message]
```

1. The question goes to the model with a description of two tools: `search_orders` and `check_inventory`.
2. The model asks for a tool and fills in its filters. The code validates them and runs a fixed SQL query.
3. The results go back to the model, which can look up more or write an answer.
4. Before returning the answer, the code checks the order IDs and product SKUs it mentions. If any was never retrieved, the model gets one chance to correct it. After that, the API returns a fixed message.

## Run it

You need [uv](https://docs.astral.sh/uv/) and an IBM watsonx.ai project.

```bash
uv sync
cp .env.example .env
uv run python -m app.seed
uv run uvicorn app.main:app
```

Before starting the server, fill in `.env`:

| Variable | Where to find it |
|---|---|
| `WATSONX_API_KEY` | IBM Cloud, under Access (IAM), API keys |
| `WATSONX_PROJECT_ID` | Your watsonx project, Manage tab, General page |
| `WATSONX_URL` | The address for your project's region |
| `WATSONX_MODEL_ID` | Optional. It must be a model that supports tool calling |

Open <http://127.0.0.1:8000/docs> to try it in the browser, or use the command line:

```bash
curl http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Which orders are delayed because we are waiting for stock?"}'
```

Other questions to try:

- `Has order SO-1002 shipped?`
- `Which products are low on stock in the EAST warehouse?`
- `Where is order SO-9999?` (it does not exist)
- `What is the capital of France?` (outside its scope)

### Response

| Field | Meaning |
|---|---|
| `outcome` | `answered`, `no_data`, `no_lookup` or `unverified` |
| `answer` | The answer, or a fixed message when the outcome is not `answered` |
| `sources` | The database records that the answer mentions |
| `tool_calls` | Each lookup the model requested, its filters and how many records matched |

## Tests

```bash
uv run pytest
uv run ruff check .
```

The tests replace the model with a scripted one, so they need no API key, network or credits. They cover the queries, the agent loop, the answer check and the API errors. They do not measure how well a real model picks tools or words its answers.

## Design choices

- **The model never writes SQL.** It can only fill in typed filters for two fixed queries.
- **The database is opened as read-only.** Even a faulty query could not change data.
- **Unsupported answers are not shown.** If nothing was looked up or nothing matched, the user gets a fixed message instead of the model's text.
- **The loop has a limit.** A question can use at most six model calls, which also limits its cost.
- **The provider is isolated.** Only `app/llm.py` uses the watsonx SDK.
- **No agent framework.** With two tools, a short loop is easier to read, test and explain.

## Limits

- The answer check confirms that the IDs are real. It does not confirm every number or statement, so `sources` is returned for comparison.
- Each question is independent. The agent does not remember earlier ones.
- A lookup returns at most 20 records. The model is told when there are more.
- There is no login or rate limiting. Add both before exposing it to a network.
- SQLite with a small sample stands in for a company database.

## Next steps for production

1. Build a set of real questions with expected answers, and measure accuracy before changing the prompt or model.
2. Add login and limit each user to the data they may see.
3. Record latency, token use and outcomes for each question.
4. Connect to PostgreSQL through a read-only database user.

## Project layout

| File | Purpose |
|---|---|
| `app/main.py` | HTTP API |
| `app/agent.py` | Agent loop and answer check |
| `app/tools.py` | The two tools and their queries |
| `app/llm.py` | watsonx connection |
| `app/config.py` | Settings |
| `app/seed.py` | Invented data |
