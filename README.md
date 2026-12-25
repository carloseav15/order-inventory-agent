# Order and Inventory Agent

**[Try the live demo](https://order-inventory-agent.vercel.app)**

[![Checks](https://github.com/carloseav15/order-inventory-agent/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/carloseav15/order-inventory-agent/actions/workflows/checks.yml)

A small AI agent that answers questions about orders and stock by looking them up in a database. It is written in Python with FastAPI. The language model runs on Groq by default, and a connection to IBM watsonx.ai is included as an alternative.

> Which orders are delayed because we are waiting for stock?

The model decides which lookup to run. The code runs it, checks the answer and returns it with the records it came from.

All data is invented. Harbor & Pine Supply is a fictional wholesaler, and this is an independent demo project.

## How it works

```mermaid
flowchart LR
    U[Web page] --> API[FastAPI /ask]
    API --> A[Agent loop]
    A <--> M[Language model]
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

You need [uv](https://docs.astral.sh/uv/) and an API key from [Groq](https://console.groq.com/keys).

```bash
uv sync
cp .env.example .env
uv run python -m app.seed
uv run uvicorn app.main:app
```

Before starting the server, set `GROQ_API_KEY` in `.env`.

To use watsonx instead, run `uv sync --extra watsonx`, set `LLM_PROVIDER=watsonx` and fill in these values:

| Variable | Where to find it |
|---|---|
| `WATSONX_API_KEY` | IBM Cloud, under Access (IAM), API keys |
| `WATSONX_PROJECT_ID` | Your watsonx project, Manage tab, General page |
| `WATSONX_URL` | The address for your project's region |

The watsonx connection is written against the official SDK but has not been tested with a live account yet. Any model you choose must support tool calling.

Open <http://127.0.0.1:8000> to ask questions on the web page. Select an ID in an answer to highlight its record. The API documentation is at `/docs`, and the command line works too:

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

This is a real answer from `openai/gpt-oss-120b` to "Can we fulfill order SO-1005 from a single warehouse?":

```json
{
  "outcome": "answered",
  "answer": "Yes, order SO-1005 can be fulfilled from a single warehouse—its “can_ship_from” list shows only **WEST** can supply the entire order.",
  "sources": [
    {
      "order_id": "SO-1005",
      "customer": "Driftwood Suites",
      "status": "processing",
      "ordered_on": "2026-12-05",
      "promised_on": "2026-12-18",
      "delay_reason": null,
      "items": [
        {"sku": "CHR-100", "product": "Cypress Patio Chair", "quantity": 12},
        {"sku": "TBL-200", "product": "Cypress Dining Table", "quantity": 2}
      ],
      "can_ship_from": ["WEST"]
    }
  ],
  "tool_calls": [
    {
      "tool": "search_orders",
      "arguments": "{\"order_id\":\"SO-1005\"}",
      "matches": 1,
      "error": null
    }
  ]
}
```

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

GitHub Actions runs them on every pull request and every push to `main`.

The tests replace the model with a scripted one, so they need no API key, network or credits. They cover the queries, the agent loop, the answer check, the usage limits, the Groq connection and the API errors. The web page was checked by hand. They do not measure how well a real model picks tools or words its answers.

## What testing with a real model changed

- **Hidden IDs:** the model wrote some IDs with a typographic hyphen, so the check rejected correct answers. The code now normalizes those characters first.
- **Wrong reasoning from correct data:** the model read the stock correctly but concluded that SO-1005 could not ship from one warehouse. It can. The query now calculates `can_ship_from`, so the model only has to report it.
- **Questions in Spanish:** the model searched for "linternas" in an English catalog and found nothing. The prompt now tells it to translate product names first.
- **Daily quota:** testing used up the free plan's 100 requests a day for the main model. A second model now takes over, and the page explains when both run out.

## Design choices

- **Code does the calculations that matter.** Available stock, low stock and `can_ship_from` come from SQL, not from the model.
- **The model never writes SQL.** It can only fill in typed filters for two fixed queries.
- **The database is opened as read-only.** Even a faulty query could not change data.
- **Unsupported answers are not shown.** If nothing was looked up or nothing matched, the user gets a fixed message instead of the model's text.
- **The loop has a limit.** A question can use at most six model calls, which also limits its cost.
- **Model output is shown as text, never as HTML.** A strange answer cannot run code on the page.
- **The provider can be changed.** Only `app/llm.py` knows about Groq and watsonx. The rest of the code does not depend on either.
- **No agent framework.** With two tools, a short loop is easier to read, test and explain.

## Limits

- The answer check confirms that the IDs are real. It does not confirm every number or conclusion, so `sources` is returned for comparison.
- Each question is independent. The agent does not remember earlier ones.
- A lookup returns at most 20 records. The model is told when there are more.
- It was tried by hand with about 20 different questions, in English and Spanish. That is not a measure of accuracy.
- There is no login. Each visitor can ask 15 questions an hour, and everyone together 60 a day. Change this with `QUESTIONS_PER_VISITOR_HOUR` and `QUESTIONS_PER_DAY`.
- The live demo runs on Groq's free plan, so it can run out of quota on a busy day.
- Those counts are kept in memory. They reset on restart and are not shared between server instances, so the provider's own quota is the final limit.
- Behind a proxy, visitors are only told apart if `TRUST_FORWARDED_FOR=true`. Use it only if the proxy sets that header itself.
- SQLite with a small sample stands in for a company database.

## Next steps for production

1. Build a set of real questions with expected answers, and measure accuracy before changing the prompt or model.
2. Add login, limit each user to the data they may see, and keep usage counts in a shared store.
3. Record latency, token use and outcomes for each question.
4. Connect to PostgreSQL through a read-only database user.

## Project layout

| File | Purpose |
|---|---|
| `app/main.py` | HTTP API |
| `app/agent.py` | Agent loop and answer check |
| `app/tools.py` | The two tools and their queries |
| `app/limits.py` | Usage limits |
| `app/static/` | Web page in HTML, CSS and JavaScript |
| `app/llm.py` | Groq and watsonx connections |
| `app/config.py` | Settings |
| `app/seed.py` | Invented data |

## Deployment

The demo runs on Vercel, which detects the FastAPI app and creates the database during the build. It needs two environment variables: `GROQ_API_KEY`, stored as a secret, and `TRUST_FORWARDED_FOR=true`.
