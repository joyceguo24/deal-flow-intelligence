<div align="center">

# VC Intelligence

**An AI analyst for venture firms: triage pitch decks against your thesis, write cited research memos, and chat with every deal.**

[![CI](https://github.com/joyceguo24/deal-flow-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/joyceguo24/deal-flow-intelligence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-API-D97757?logo=anthropic&logoColor=white)

[Quick start](#quick-start) · [Use your own API key](#use-your-own-api-key) · [How it works](#how-it-works) · [Architecture](docs/ARCHITECTURE.md)

</div>

> [!NOTE]
> This is an independent personal project, and you run it yourself, on your own computer. It ships with **no API keys and no hosted service**. Out of the box it runs in a free offline mode with scripted answers. To analyze real decks you bring your own [Anthropic API key](https://console.anthropic.com/settings/keys) and pay for your own usage. Memos are model output: check them before relying on them. They are not investment advice.

## What it does

- **Intake.** Decks arrive by upload (PDF, PowerPoint, Word, text or Markdown) or by email to the firm's private address. A second deck for the same company joins the existing deal.
- **Triage in minutes.** Each deck gets a company snapshot, key facts, red flags and a fit label (*prioritize*, *consider* or *pass*), with a reason for each criterion in the firm's thesis.
- **Deep research on request.** A research agent works through the deal's documents (and the web, if you turn that on) and writes a memo in the firm's own template.
- **Claims that cite exact quotes.** The model must quote its source, and code, not the model, finds that quote in the stored document. A claim whose quote is not found is dropped, and so is a number that appears in none of its quotes.
- **Conflicts are shown, not resolved.** When sources disagree, they appear side by side, and each conflict becomes a question for the founder.
- **Chat with a deal.** Answers stream in with inline citations, and each citation is checked against the passage it cites.
- **Several firms in one install.** Each firm's data is kept apart by Postgres row-level security, so one firm never sees another's decks, memos or chats.
- **Costs under control.** Each firm has a monthly model budget. Work that would go over it waits instead of spending.

## How it works

```mermaid
flowchart LR
    U["Upload"] --> I
    E["Email<br/>(signed webhook)"] --> I
    I["Intake<br/>(stores files, queues a job)"] --> Q[("Postgres<br/>job queue")]
    subgraph W["Background worker"]
        direction LR
        P[Parse] --> T["Triage<br/>(fast model)"]
        T -.->|on request| R["Research<br/>(agent loop)"] --> S["Write memo<br/>(firm template)"] --> V["Verify<br/>(quotes, numbers,<br/>judge model)"]
    end
    Q --> P
    T --> D["Deal page"]
    V --> D
    D --> C["Chat<br/>(cited answers)"]
    D -.-> CRM["CRM webhook"]
```

1. **Parse** extracts text page by page and strips hidden text (white text, tiny text, text off the page). A deck that hid text is flagged.
2. **Triage** uses a fast model (Claude Haiku) to label fit against the thesis.
3. **Research and memo** use the main model (Claude Sonnet) with tools over the deal's sources, a shared cache of public facts and, if you enable it, web search.
4. **Verify** checks every quote and number in code, then sends only the high-stakes claims (financial, team, legal) to a judge model (Claude Opus).

The full design, with the rules the code never relaxes and the known limits, is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Screenshots

*Screenshots are coming soon.*

<!-- Screenshots go in docs/images/. Replace the line above with:

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/images/pipeline.png" alt="The pipeline of deals" width="100%">
      <br><sub><b>Pipeline.</b> Every deal with its fit label, filtered by label and status.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/images/memo.png" alt="A deal's memo" width="100%">
      <br><sub><b>Memo.</b> Each claim with the exact quotes behind it, conflicts side by side, and questions for the founder.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/images/chat.png" alt="Chat with a deal" width="100%">
      <br><sub><b>Chat.</b> Answers with citations checked against the deck.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="docs/images/admin.png" alt="The admin page" width="100%">
      <br><sub><b>Admin.</b> The firm's thesis, memo template, users and model usage.</sub>
    </td>
  </tr>
</table>
-->

## Quick start

You need **[Docker Desktop](https://www.docker.com/products/docker-desktop/)** (or Docker Engine with Compose v2). Nothing else: Python, Node and Postgres all run inside containers.

### 1. Try it free, with no API key

```bash
git clone https://github.com/joyceguo24/deal-flow-intelligence.git
cd deal-flow-intelligence
cp .env.example .env
```

Open `.env` and fill in two values. Both are made up by you and stay on your computer:

```bash
DB_PASSWORD=<any long random string>         # e.g. the output of: openssl rand -base64 24
SEED_ADMIN_PASSWORD=<12 or more characters>  # your sign-in password for the app
```

Then start everything:

```bash
docker compose up --build
```

Open **http://localhost:8088** and sign in as `admin@example.test` (the `SEED_ADMIN_EMAIL` in `.env`) with your `SEED_ADMIN_PASSWORD`.

To see a run, upload `fixtures/lumen-grid/deck.md`, a sample deck for an invented company. In this mode (`LLM_MODE=fake`) the models are replaced by scripted placeholder answers, so the memo text is not meaningful. It shows every screen and every step without any network call or cost.

### 2. Use your own API key

To analyze real decks, you need an Anthropic API key. Create one at [console.anthropic.com](https://console.anthropic.com/settings/keys); usage is billed to your own account. Then edit `.env`:

```bash
LLM_MODE=live
ANTHROPIC_API_KEY=sk-ant-...
DEFAULT_MONTHLY_BUDGET_USD=20   # the firm's monthly model budget; set it before the first start
```

and restart:

```bash
docker compose up -d --force-recreate api worker
```

Rough costs with the default models, measured on the short sample decks: a triage costs about a cent, and a deep memo about $0.10. Longer decks and web research cost more. The app records every model call and its cost under **Admin → Usage**. Work stops once the firm's monthly budget is spent. For a hard ceiling, also set a spend limit in the Anthropic console.

> [!IMPORTANT]
> `.env` is listed in `.gitignore`. Never commit it, and never paste a real key into `.env.example` or any other tracked file. This repository contains no keys.

### What goes in `.env`

`.env.example` lists every setting with a comment. The ones you may need:

| Setting | Needed for | Where to get it |
|---|---|---|
| `DB_PASSWORD` | Always | Make one up |
| `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD` | Always (your first sign-in) | Make them up |
| `ANTHROPIC_API_KEY` with `LLM_MODE=live` | Real analysis | [Anthropic console](https://console.anthropic.com/settings/keys) |
| `RESEARCH_WEB_ENABLED=true`, `SEARCH_API_KEY` | Optional: web search during research | [Brave Search API](https://brave.com/search/api/) |
| `INBOUND_EMAIL_SECRET`, `INBOUND_EMAIL_DOMAIN` | Optional: decks by email | Your email provider's inbound webhook |
| `LLM_MODEL_FAST`, `LLM_MODEL_MAIN`, `LLM_MODEL_JUDGE` | Optional: other models | Prices live in `backend/config/models.yaml` |

The app listens on `127.0.0.1` only, so other computers cannot reach it. It is set up to run on your own computer. To put it on a server, serve it over HTTPS and set `COOKIE_SECURE=true`.

### More firms and users

Add users under **Admin → Users**. To add another firm to the same install:

```bash
docker compose exec -e ADMIN_PASSWORD='<12+ chars>' api \
  python -m app.admin_cli create-firm "Firm name" --admin-email ops@firm.test
```

The output includes the firm's intake email address.

## Tech stack

| Layer | Tools |
|---|---|
| API | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic |
| Database | PostgreSQL 16 with row-level security per firm, full-text search, and the job queue (`SKIP LOCKED`) |
| Worker | Python background worker: triage, deep research, and CRM sync queues |
| Models | Anthropic Claude (Haiku for triage, Sonnet for research and memos, Opus as judge), with a free offline `fake` mode |
| Web app | React 18, Vite, TanStack Query, Tailwind CSS, served by nginx (chat streams over server-sent events) |
| Tests | pytest (350+ tests, about 90% coverage, including firm-isolation tests), Vitest (160+ tests), Playwright end to end, and golden evals |

## Project structure

```text
backend/
├── app/
│   ├── api/          HTTP routes: auth, deals, chat, uploads, admin, inbound email
│   ├── pipeline/     the job queue, run orchestration and each step
│   ├── research/     research tools: deal sources, public cache, web search and fetch
│   ├── validation/   grounding: quote locating, number checks
│   ├── llm/          model client, modes (live, record, replay, fake), pricing
│   ├── prompts/      versioned prompts
│   ├── services/     intake, chat, memos, CRM, budgets, retention
│   ├── parsing/      deck text extraction and hidden-text stripping
│   └── evals/        golden-case runner and metrics
├── alembic/          migrations, including the row-level security policies
└── config/           model prices
frontend/src/         the React app, organized by feature
fixtures/             golden eval cases (invented companies)
docs/                 architecture
```

## Develop

For live reload while changing code, run the parts yourself instead of the full Docker stack. You need Python 3.12, Node 22 or newer, and Docker for Postgres.

```bash
docker compose -f docker-compose.dev.yml up -d       # Postgres on 127.0.0.1:5436
cd backend && python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload               # API on :8000 (COOKIE_SECURE=false)
.venv/bin/python -m app.worker                        # in another terminal
cd ../frontend && npm install && npm run dev          # http://localhost:5173
```

The tests use the `vci_test` database on the same server. Create it once with
`createdb -h localhost -p 5436 -U vci vci_test`, and run only one pytest session at a time.

| Check | Command |
|---|---|
| Backend | `cd backend && ruff format --check . && ruff check . && mypy app && pytest --cov=app` |
| Frontend | `cd frontend && npm run typecheck && npm run lint && npm test && npm run build` |
| Evals (free) | `cd backend && python -m app.evals.cli run --mode fake` |
| API types | `python scripts/export_openapi.py backend/openapi.json && (cd frontend && npm run gen:api)` |

**Live evals** run the golden cases against the real models and cost about $0.20–$0.50.
They need `ANTHROPIC_API_KEY` in `.env` (keep `LLM_MODE=fake` there) and run in a one-off
worker container, which has `fixtures/` mounted. Stop the worker first, so it does not pick
up the eval's queued job:

```bash
docker compose stop worker
docker compose run --rm -e LLM_MODE=live worker python -m app.evals.cli run --mode live
docker compose start worker
```

## Optional integrations

**Decks by email.** Point your email provider's inbound webhook at `POST /api/v1/inbound/email`, and sign each request:
- Header `X-VCI-Timestamp`: Unix seconds.
- Header `X-VCI-Signature`: `sha256=` followed by the hex HMAC-SHA256 of `timestamp + "." + body`, keyed with `INBOUND_EMAIL_SECRET`.

The body is JSON: `{message_id, from, to[], subject, text, attachments[{filename, content_base64}]}`. Each firm's address is shown under **Admin → Settings**. The webhook must reach the app, so this needs a deployed instance or a tunnel.

**CRM.** Under **Admin → Settings**, set an HTTPS webhook URL and a signing secret. After each memo, the app posts the deal's `vci_*` fields (company, fit label, summary, stage and memo link), signed the same way as inbound email. An unchanged deal is not sent again.

## Limitations

- **No OCR.** Image-only decks yield little text.
- **DocSend and similar links** are recorded but not fetched.
- **Chat retrieval** is Postgres full-text search, without embeddings, so it is weaker on paraphrase.
- **The CRM** uses a generic signed webhook; there are no native Affinity or Salesforce adapters yet.
- **A budget is checked before each model call**, so a call already in flight can go slightly over it.
- **Fit labels** have been checked on a small set of golden cases only; more cases are needed to measure them well.

More detail is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#8-known-limits-and-tradeoffs-v1).

## License

[MIT](LICENSE)
