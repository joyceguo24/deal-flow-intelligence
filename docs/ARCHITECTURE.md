# VC Intelligence: architecture

A multi-tenant AI analyst for venture firms. Decks arrive by upload or email. Each one is
triaged against the firm's thesis in minutes. On request, deep research produces a memo in
the firm's template. Every claim in it carries quotes that code has found in the stored
sources. Analysts can chat with a deal, and results sync to the firm's CRM.

## 1. Rules the code never relaxes

1. **Firm isolation at every layer.** Postgres row-level security filters every firm-private
   table by `app.firm_id`, the blob store keeps each firm's files under its own prefix, and
   the API returns 404 for any id that belongs to another firm. Model calls, caches and
   logs carry the firm id. Public web pages and facts are shared on purpose. Licensed data
   never is.
2. **No claim without a quote that code located.** The model returns a source key and an
   exact quote. Code finds the quote in the stored text and records the offsets; the model
   never supplies them. A number in a claim must appear in one of its verified quotes.
   Claims that fail are dropped and counted.
3. **Status comes from evidence, not from the model.** The statuses are `conflicting`,
   `corroborated` (two or more origins, at least one not the founder),
   `founder_reported`, `single_source` and `unverified`.
4. **Conflicts are shown, never resolved.** Disagreeing sources appear side by side, and
   each conflict becomes a founder question.
5. **Intake never waits for a model.** Requests store files and queue jobs. Workers do the
   rest.

## 2. Components

```
browser ── nginx (SPA, /api proxy, SSE unbuffered) ── api (FastAPI)
                                                        │  writes jobs in the same transaction
email provider ── signed webhook ── api                  ▼
                                                     Postgres (RLS) ◀── worker(s)
                                                        │              ├─ triage queue
                                                        │              ├─ deep queue
                                                     blob store        ├─ sync queue (CRM)
                                                     (per-firm prefix) └─ eval queue
```

| Area | Where |
|---|---|
| Schema, RLS policies, grants | `backend/alembic/versions/0001_initial.sql` |
| Tenant sessions (`SET LOCAL ROLE vci_tenant`, `app.firm_id`) | `backend/app/db.py` |
| Intake (upload and email), dedup to one deal per firm and company | `app/services/intake.py`, `app/services/companies.py`, `app/api/inbound.py` |
| Jobs: outbox, fair-share claim, deferral when over budget | `app/pipeline/jobs.py`, `app/worker.py` |
| Run steps and checkpoints | `app/pipeline/orchestrator.py`, `app/pipeline/steps/*` |
| Deck parsing, hidden-text stripping | `app/parsing/decks.py` |
| Research tools (deal sources, shared public cache, web) | `app/research/*` |
| Grounding checks | `app/validation/grounding.py`, `quotes.py`, `numbers.py` |
| Chat (full-text retrieval, SSE, citation checks) | `app/services/chat.py`, `app/api/chat.py` |
| CRM webhook adapter | `app/services/crm.py` |
| Evals | `app/evals/*`, `fixtures/` |
| Admin | `app/api/admin.py`, `app/admin_cli.py` |

## 3. Data model (essentials)

- **Company** is keyed by canonical domain and shared across firms. It holds no private data.
- **Deal** is one per firm and company (`UNIQUE (firm_id, company_id)`). A second deck for
  the same company adds documents to the existing deal.
- **Run** is one tier (`triage` or `deep`) at one point in time. It snapshots the thesis
  and template versions, the model ids and the prompt versions. At most one run per deal
  and tier is active at a time. **RunStep** rows hold checkpoints, so a retry resumes from
  the last finished step.
- **Source** is any text a claim can cite. Each one has a `license_scope` (`firm`,
  `public` or `licensed`) and a trust rank. **SourceChunk** holds full-text-search chunks
  that never span pages.
- **Memo**, **Claim** and **Citation**: citations store the quote and the character
  offsets that code located. **Feedback** is one verdict per user per claim.
- **Job** is the queue and the outbox. **LLMCall** stores cost and tokens per firm and run.
  **AuditLog** is append-only.

## 4. Pipelines

**Triage** (fast model, aim under 2 minutes): `parse`, then `triage`, then `deliver`.
- `parse` extracts text page by page and removes hidden text: white or near-white text,
  text under 2pt and text off the page. When it removes any, the deal is flagged
  `hidden_text`.
- `triage` returns a company snapshot, key facts, a fit label with a reason per thesis
  criterion, and red flags. All of them pass the grounding checks.
- `deliver` writes the memo, updates the deal, queues the CRM sync, and starts deep
  research automatically when the firm has turned that on and the label is `prioritize`.

**Deep** (main model): `parse`, `research`, `synthesize`, `verify`, `deliver`.
- `research` is a tool loop over the deal's sources and the shared public facts, plus the
  web when that is enabled. It records facts only with located quotes.
- `synthesize` writes the memo in the firm's template.
- `verify` runs the grounding checks, then sends only high-stakes claims (financial, team,
  legal) to a judge model, then adds founder questions for conflicts.

**Budgets and fairness.**
- Each firm has a monthly budget. A run that would go over it waits in
  `waiting_budget`, and its job is deferred without spending an attempt.
- Workers claim the oldest job from the firm with the fewest running jobs, using
  `FOR UPDATE SKIP LOCKED`, so one firm cannot starve another.
- The deal page shows an ETA based on the run's place in the queue.

## 5. Chat

1. The question is matched against the deal's chunks with Postgres full-text search,
   falling back to the most recent chunks.
2. The model answers with inline markers `[K3: "exact words"]`. The answer streams to the
   browser as SSE events (`token`, then `citations`, then `done`, or `error`).
3. After the stream ends, each marker's quote is located in its passage, and markers whose
   quote is not found are marked unverified.
4. Each conversation belongs to one user. Messages are rate-limited per user per hour.

## 6. Evals

`python -m app.evals.cli run --mode fake` runs every case in `fixtures/` through the real
pipeline. Each case runs in a temporary firm that is deleted afterwards. The metrics are:
- `citation_precision` (gate 1.0): every citation shown to analysts, re-checked
  independently.
- `model_citation_precision`: how often the model quotes accurately. Informational.
- `unsupported_claim_rate`.
- `label_agreement`, `claim_recall`, `conflict_recall` (gate 0.8 each).
- `forbidden_hits` (gate 0).
- `model_calls` and `cost_usd`, per case and in total: read before the throwaway firm and
  its call log are deleted. Informational.

Fake mode tests the code around the model; `--mode live` measures the model and costs money.
`export-feedback` turns a reviewed deal into a new case. Run it only with the firm's
consent.

## 7. Security notes

- Sign-in uses a cookie session: HttpOnly and SameSite=Lax, with a CSRF header on every
  state change. Sign-in is rate-limited, and passwords are hashed with argon2.
- The inbound webhook is HMAC-signed with a timestamp inside a 5-minute window, and the
  provider's message id makes retries idempotent. Recipient tokens are random, so a sender
  cannot reach another firm by guessing.
- The signature proves who sent the request, not who wrote the email. An email joins an
  existing company's deal only when the provider reports DKIM or SPF passed for the sender
  (`sender_authenticated`). Any other email becomes a separate deal for an analyst to
  match.
- Shared rows hold no firm text. Company names come from the domain. A public fact stores
  only the quote that code located in the public page, never the model's paraphrase,
  because the model wrote that after reading private material.
- The company's own website counts as founder material, not as an independent source.
- The CRM webhook is HTTPS only. The client pins the resolved public address, follows no
  redirects, signs each payload, and sends only fields it owns (`vci_*`).
- Web fetching uses the same pinned client, so private and loopback addresses are refused.
  Page text goes to the model as data inside delimiters.
- Document text, including deck text, is untrusted. Prompts tell the model to ignore
  instructions inside it, and hidden text is removed before the model sees it.

## 8. Known limits and tradeoffs (v1)

Findings from the backend review that were fixed after v1 (each has a regression test):
- **Shared rows are read-only to firms** (`alembic/versions/0002_shared_rows.sql`). A firm
  may read and add public sources, chunks and facts, but only system work changes or removes
  them. A trigger requires a chunk or fact to belong to the same firm as its source and its
  text to match the source at its offsets. Retiring an expired public page goes through
  `retire_public_page()`, which touches nothing else. The trigger runs with the caller's
  rights, so another firm's source looks missing rather than being compared. A public
  page a firm adds must carry an expiry. Firms cannot update shared companies.
- **One worker per run.** A worker takes a Postgres advisory lock on the run for as long as
  it runs it, so a worker whose job was recovered cannot run alongside the new owner. Before
  each step and each model call, a guard checks that the worker still holds the job, that
  the run was not cancelled and that the budget is not spent. Cancelling now stops research
  at its next model call, and a run that spends its budget midway waits and resumes at the
  same step. Chat is refused with 429 once the budget is spent.
- **Quote repair keeps the meaning.** A fuzzy repair needs the same words in the same
  order. Two words may differ only by an inflection suffix (-s, -es, -ed, -ing), and every
  number must match with its sign, currency and unit. So "unprofitable", "decreased",
  "billion" or "-20%" never stand in for "profitable", "increased", "million" or "20%".
- **Chat checks a quote inside the cited passage only**, and offsets point into the source.
- **Prose carries no unsupported numbers.** Summaries, the rationale, fit reason
  explanations, red flags and the snapshot lose any sentence that states a number none of
  the verified quotes (or the firm's thesis) contains. The count is stored in the run's
  grounding record (`free_text_removed`). Short snapshot fields (one-liner, stage, sector,
  geography) are checked only for amounts (currency, unit or percent), so "3D printing" or
  "24/7 support" survive.

Still open:
- **Adding a user reveals that an email exists in another firm,** because sign-in is by
  email alone, so emails are unique across all firms. Only firm admins can probe this. The
  fix is an invitation flow or firm-scoped sign-in.
- **The run lock holds a database connection for the whole run** (one pooled connection
  per running run). The guard checks that connection before each model call, so a dropped
  connection, which releases the lock, stops the run there.
- **A budget check is not a hard cap.** It runs before each call, so one call in flight
  (and each firm's concurrent runs) can overshoot by a call's cost.

Other limits:

- There is no OCR. Image-only decks yield little text, and the document shows a low page
  text count.
- DocSend and similar links are recorded but not fetched. That needs a headless fetcher.
- Retrieval is Postgres full-text search with no vector embeddings. That is enough for
  single-deal chat, but weaker on paraphrase.
- The CRM uses a generic signed webhook. Native Affinity or Salesforce adapters plug into
  `adapter_for`.
- The CRM secret is stored in the firm's settings row. In a deployed system it belongs in a
  secrets manager, with per-firm KMS keys for blobs on S3.
- The shared public cache reveals, to the database operator only, that some firm researched
  a company. Firms never see each other's activity.
- The app's database owner role is used for migrations, sign-in lookups and job claims
  ("system" sessions). Firm work always runs as `vci_tenant`, which has no BYPASSRLS.
