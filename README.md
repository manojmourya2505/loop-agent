# Loop agent

The AI server behind [loop-flutter](https://github.com/manojmourya2505/loop-flutter),
a cashback and local commerce demo app. It is a LangGraph agent using OpenAI
(`gpt-4o-mini` by default), served with FastAPI.

It can find a meal deal, order it, summarise your cashback and check a
suspicious card payment.

## How it works

```mermaid
flowchart LR
  App[Flutter app] -->|/chat| M[model]
  M -->|tool call| T[tool]
  T -->|result| M
  T -->|order| P{{pause for approval}}
  P -->|/decide| T
  T --> S[(Firestore or memory)]
  M -->|reply| App
```

The graph has two nodes, `model` and `tool`, with a checkpointer. Ordering calls
LangGraph's `interrupt`, so the run stops until the app sends Confirm or Cancel.

## Guardrails

These are enforced in code, not only asked for in the prompt.

| Rule | How |
| --- | --- |
| Money needs a tap | An order pauses until approved. A new message cancels it |
| The model never sets a price | It passes an item id and quantity (1 to 10). The total comes from the catalogue |
| No invented amounts | A reply with a figure no tool returned (and the user did not type) is replaced |
| No empty promises | "Ordering now" without a tool call is retried once |
| No double payment | An order is saved once, under the approval id |
| Only the app can call it | Every request needs `x-loop-token` |

## Tools

| Tool | Does | Needs approval |
| --- | --- | --- |
| `search_deals` | Best cashback meal within a budget | No |
| `place_order` | Pays for an order | **Yes** |
| `get_wallet_summary` | Earnings, balance and best category | No |
| `check_card_charge` | Scores a charge and freezes the card if risky | No (reversible) |

The risk score is a simple rule, not a trained model.

## Run it

Needs Python 3.12 or newer and an OpenAI key.

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest
cp .env.example .env
```

Fill in `OPENAI_API_KEY` and `LOOP_TOKEN` in `.env`, then:

```bash
./serve.sh
```

Or chat in the terminal:

```bash
.venv/bin/python -m loop_agent.cli
```

## API

| Method | Path | Body |
| --- | --- | --- |
| GET | `/health` | |
| POST | `/chat` | `{session, message}` |
| POST | `/decide` | `{session, approval_id, approved}` |

Both POSTs return `items` of type `reply`, `tool`, `deal`, `approval` or `alert`.

## Tests

```bash
.venv/bin/pytest -q                  # 10 tests with a scripted model, no key needed
.venv/bin/python evals/run_evals.py  # 11 behaviour checks against the real model
```

The behaviour checks cost a few API calls. On the last run all 11 passed with
`gpt-4o-mini`.

## Limits

- Conversations and pending orders are forgotten when the server restarts.
- One demo user.
- The Firestore connection uses no credentials, so it needs a database in test
  mode. Use demo data only. A real service needs a service account and locked rules.
- Messages and the wallet figures the tools return are sent to OpenAI.

## Notes

Built with AI coding tools.
