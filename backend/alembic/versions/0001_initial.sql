-- VC Intelligence: initial schema.
--
-- Tenancy model
--   * A firm is the tenant. Every firm-private table carries firm_id and has a row-level
--     security policy that compares it with app_firm(), the firm set for the transaction.
--   * The API and the worker run firm work as the role vci_tenant (SET LOCAL ROLE in each
--     transaction, see app/db.py). vci_tenant is not a superuser and owns no table, so the
--     policies always apply to it. A table with RLS on and no policy returns nothing:
--     a forgotten policy fails closed.
--   * Public research (web pages, public facts) is shared across firms: firm_id IS NULL.
--     Licensed data and everything a firm uploads always has a firm_id (CHECK constraints).
--   * System work (sign-in lookup, job claiming, migrations) runs without the role switch.

CREATE EXTENSION IF NOT EXISTS citext;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vci_tenant') THEN
    CREATE ROLE vci_tenant NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END
$$;

-- The firm of the current transaction, or NULL when none is set.
CREATE OR REPLACE FUNCTION app_firm() RETURNS uuid
  LANGUAGE sql STABLE
  AS $$ SELECT nullif(current_setting('app.firm_id', true), '')::uuid $$;

-- ===================== Tenants and access =====================
CREATE TABLE firms (
  id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name                    text NOT NULL,
  slug                    text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,40}$'),
  inbound_token           text NOT NULL UNIQUE,            -- deals+<token>@<domain>
  monthly_budget_usd      numeric(12,2) NOT NULL DEFAULT 500,
  auto_deep_on_prioritize boolean NOT NULL DEFAULT false,
  retention_days          integer CHECK (retention_days IS NULL OR retention_days >= 30),
  crm                     jsonb NOT NULL DEFAULT '{}',     -- {"kind": "webhook", "url": ...}
  created_at              timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id       uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  email         citext NOT NULL UNIQUE,
  name          text NOT NULL,
  password_hash text NOT NULL,
  role          text NOT NULL CHECK (role IN ('analyst','associate','partner','admin')),
  is_active     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX users_firm ON users (firm_id);

CREATE TABLE sessions (
  token_hash  text PRIMARY KEY,
  user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  firm_id     uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  created_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz NOT NULL
);

-- ===================== Firm configuration (versioned) =====================
CREATE TABLE theses (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id     uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  version     integer NOT NULL,
  status      text NOT NULL CHECK (status IN ('draft','active','retired')),
  criteria    jsonb NOT NULL,
  created_by  uuid REFERENCES users(id),
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (firm_id, version)
);
CREATE UNIQUE INDEX theses_one_active ON theses (firm_id) WHERE status = 'active';

CREATE TABLE memo_templates (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id     uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  version     integer NOT NULL,
  status      text NOT NULL CHECK (status IN ('draft','active','retired')),
  sections    jsonb NOT NULL,
  created_by  uuid REFERENCES users(id),
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (firm_id, version)
);
CREATE UNIQUE INDEX memo_templates_one_active ON memo_templates (firm_id) WHERE status = 'active';

-- ===================== Companies (shared) and deals (firm) =====================
CREATE TABLE companies (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  domain      citext NOT NULL UNIQUE,
  name        text NOT NULL,
  aliases     text[] NOT NULL DEFAULT '{}',
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE deals (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id       uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  company_id    uuid NOT NULL REFERENCES companies(id),
  name          text NOT NULL,
  stage         text NOT NULL DEFAULT 'new'
                CHECK (stage IN ('new','screening','diligence','passed','invested')),
  fit_label     text CHECK (fit_label IN ('prioritize','consider','pass')),
  fit_reasons   jsonb NOT NULL DEFAULT '[]',
  summary       text,
  origin        text NOT NULL CHECK (origin IN ('upload','email','api')),
  crm_record_id text,
  flags         jsonb NOT NULL DEFAULT '[]',   -- e.g. hidden text found in a deck
  created_by    uuid REFERENCES users(id),
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (firm_id, company_id)
);
CREATE INDEX deals_pipeline ON deals (firm_id, created_at DESC, id DESC);

CREATE TABLE documents (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id           uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  deal_id           uuid NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
  kind              text NOT NULL CHECK (kind IN ('deck','data_room','call_notes','other')),
  filename          text NOT NULL,
  blob_key          text NOT NULL,
  sha256            text NOT NULL,
  size_bytes        integer NOT NULL,
  status            text NOT NULL DEFAULT 'received' CHECK (status IN ('received','parsed','failed')),
  error             text,
  source_id         uuid,                          -- set when parsed
  page_count        integer,
  hidden_text_chars integer NOT NULL DEFAULT 0,
  origin            text NOT NULL CHECK (origin IN ('upload','email','api')),
  uploaded_by       uuid REFERENCES users(id),
  created_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (deal_id, sha256)
);

-- ===================== Sources and evidence =====================
-- trust_rank: 1 firm data room and CRM notes, 2 licensed providers, 3 founder materials,
-- 4 news, 5 open web. Lower is more trusted.
CREATE TABLE sources (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id        uuid REFERENCES firms(id) ON DELETE CASCADE,
  deal_id        uuid REFERENCES deals(id) ON DELETE CASCADE,
  company_id     uuid REFERENCES companies(id),
  kind           text NOT NULL CHECK (kind IN ('document','web','provider','crm_note')),
  license_scope  text NOT NULL CHECK (license_scope IN ('public','firm')),
  title          text NOT NULL,
  url            text,
  publisher      text,
  trust_rank     smallint NOT NULL CHECK (trust_rank BETWEEN 1 AND 5),
  founder_material boolean NOT NULL DEFAULT false,
  text           text NOT NULL,
  text_sha256    text NOT NULL,
  page_starts    jsonb NOT NULL DEFAULT '[]',     -- char offset where each page begins
  retrieved_at   timestamptz NOT NULL DEFAULT now(),
  expires_at     timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now(),
  -- Public rows are shared and belong to no firm; everything else belongs to exactly one.
  CHECK ((license_scope = 'public' AND firm_id IS NULL AND deal_id IS NULL AND kind = 'web')
      OR (license_scope = 'firm' AND firm_id IS NOT NULL))
);
CREATE INDEX sources_deal ON sources (deal_id);
CREATE INDEX sources_company_public ON sources (company_id) WHERE firm_id IS NULL;
CREATE UNIQUE INDEX sources_public_url ON sources (url) WHERE firm_id IS NULL;

ALTER TABLE documents ADD CONSTRAINT documents_source_fk
  FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE SET NULL;

CREATE TABLE source_chunks (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_id   uuid NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  firm_id     uuid REFERENCES firms(id) ON DELETE CASCADE,  -- copied from the source
  ordinal     integer NOT NULL,
  page        integer,
  text        text NOT NULL,
  char_start  integer NOT NULL,
  char_end    integer NOT NULL,
  tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
  UNIQUE (source_id, ordinal)
);
CREATE INDEX source_chunks_tsv ON source_chunks USING gin (tsv);

-- Facts the research agent recorded, each with a verified quote. Public facts are shared
-- (firm_id and deal_id NULL) and reused by later runs for the same company until they expire.
CREATE TABLE facts (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id     uuid REFERENCES firms(id) ON DELETE CASCADE,
  deal_id     uuid REFERENCES deals(id) ON DELETE CASCADE,
  company_id  uuid NOT NULL REFERENCES companies(id),
  source_id   uuid NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  field       text NOT NULL,
  value       text NOT NULL,
  quote       text NOT NULL,
  char_start  integer NOT NULL,
  char_end    integer NOT NULL,
  fetched_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz,
  CHECK ((firm_id IS NULL AND deal_id IS NULL) OR (firm_id IS NOT NULL AND deal_id IS NOT NULL))
);
CREATE INDEX facts_company_public ON facts (company_id) WHERE firm_id IS NULL;
CREATE INDEX facts_deal ON facts (deal_id);

-- ===================== Runs =====================
CREATE TABLE runs (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id          uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  deal_id          uuid NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
  tier             text NOT NULL CHECK (tier IN ('triage','deep')),
  status           text NOT NULL DEFAULT 'queued'
                   CHECK (status IN ('queued','running','waiting_budget','succeeded','failed','cancelled')),
  step             text,
  thesis_version   integer,
  template_version integer,
  config           jsonb NOT NULL DEFAULT '{}',   -- models, prompt versions, settings
  input_tokens     bigint NOT NULL DEFAULT 0,
  output_tokens    bigint NOT NULL DEFAULT 0,
  cost_usd         numeric(12,5) NOT NULL DEFAULT 0,
  error            text,
  requested_by     uuid REFERENCES users(id),
  created_at       timestamptz NOT NULL DEFAULT now(),
  started_at       timestamptz,
  finished_at      timestamptz
);
CREATE UNIQUE INDEX runs_one_active ON runs (deal_id, tier)
  WHERE status IN ('queued','running','waiting_budget');
CREATE INDEX runs_deal ON runs (deal_id, created_at DESC);

CREATE TABLE run_steps (
  run_id      uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  firm_id     uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  step        text NOT NULL,
  ordinal     smallint NOT NULL,
  status      text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','succeeded','failed')),
  output      jsonb,
  error       text,
  started_at  timestamptz,
  finished_at timestamptz,
  PRIMARY KEY (run_id, step)
);

-- ===================== Memos, claims, citations =====================
CREATE TABLE memos (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id           uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  deal_id           uuid NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
  run_id            uuid NOT NULL UNIQUE REFERENCES runs(id) ON DELETE CASCADE,
  kind              text NOT NULL CHECK (kind IN ('triage','deep')),
  template_version  integer,
  thesis_version    integer,
  fit_label         text CHECK (fit_label IN ('prioritize','consider','pass')),
  sections          jsonb NOT NULL DEFAULT '[]',   -- [{key, title, summary}]
  fit_reasons       jsonb NOT NULL DEFAULT '[]',
  founder_questions jsonb NOT NULL DEFAULT '[]',
  dropped_claims    integer NOT NULL DEFAULT 0,
  created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memos_deal ON memos (deal_id, created_at DESC);

CREATE TABLE claims (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id          uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  memo_id          uuid NOT NULL REFERENCES memos(id) ON DELETE CASCADE,
  section_key      text NOT NULL,
  ordinal          integer NOT NULL,
  text             text NOT NULL,
  normalized_value text,
  claim_type       text NOT NULL
                   CHECK (claim_type IN ('financial','traction','team','market','product','competition','legal','other')),
  status           text NOT NULL
                   CHECK (status IN ('corroborated','single_source','founder_reported','conflicting','unverified')),
  high_stakes      boolean NOT NULL DEFAULT false,
  reviewer_verdict text CHECK (reviewer_verdict IN ('supported','unsupported')),
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX claims_memo ON claims (memo_id, section_key, ordinal);

CREATE TABLE citations (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id     uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  claim_id    uuid NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
  -- Not CASCADE: a source that a memo cites cannot vanish under it (an expired public
  -- page stays while cited). Deferred to commit, so deleting a deal or a firm, whose
  -- cascades remove the claims and the sources in some order, still works.
  source_id   uuid NOT NULL REFERENCES sources(id) DEFERRABLE INITIALLY DEFERRED,
  stance      text NOT NULL CHECK (stance IN ('supports','contradicts')),
  quote       text NOT NULL,
  char_start  integer NOT NULL,
  char_end    integer NOT NULL,
  page        integer,
  repaired    boolean NOT NULL DEFAULT false
);
CREATE INDEX citations_claim ON citations (claim_id);

CREATE TABLE feedback (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id     uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  claim_id    uuid NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
  user_id     uuid NOT NULL REFERENCES users(id),
  verdict     text NOT NULL CHECK (verdict IN ('correct','incorrect','unsupported','missing_context')),
  note        text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (claim_id, user_id)
);

-- ===================== Chat =====================
CREATE TABLE conversations (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id     uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  deal_id     uuid NOT NULL REFERENCES deals(id) ON DELETE CASCADE,
  user_id     uuid NOT NULL REFERENCES users(id),
  title       text NOT NULL DEFAULT 'New conversation',
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE messages (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id          uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  conversation_id  uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  role             text NOT NULL CHECK (role IN ('user','assistant')),
  content          text NOT NULL,
  citations        jsonb NOT NULL DEFAULT '[]',
  status           text NOT NULL DEFAULT 'complete' CHECK (status IN ('complete','failed')),
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_conversation ON messages (conversation_id, created_at);

-- ===================== Intake, integration, operations =====================
CREATE TABLE inbound_messages (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  firm_id     uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  message_id  text NOT NULL,
  sender      text,
  subject     text,
  deal_id     uuid REFERENCES deals(id) ON DELETE SET NULL,
  status      text NOT NULL CHECK (status IN ('accepted','rejected')),
  detail      text,
  received_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (firm_id, message_id)
);

CREATE TABLE idempotency_keys (
  firm_id       uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  key           text NOT NULL,
  request_hash  text NOT NULL,
  response      jsonb NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (firm_id, key)
);

CREATE TABLE crm_syncs (
  deal_id      uuid PRIMARY KEY REFERENCES deals(id) ON DELETE CASCADE,
  firm_id      uuid NOT NULL REFERENCES firms(id) ON DELETE CASCADE,
  status       text NOT NULL CHECK (status IN ('pending','synced','failed','skipped')),
  payload_hash text,
  synced_at    timestamptz,
  error        text
);

CREATE TABLE jobs (
  id            bigserial PRIMARY KEY,
  firm_id       uuid REFERENCES firms(id) ON DELETE CASCADE,
  queue         text NOT NULL CHECK (queue IN ('triage','deep','sync','eval')),
  kind          text NOT NULL,
  payload       jsonb NOT NULL,
  status        text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed')),
  attempts      integer NOT NULL DEFAULT 0,
  max_attempts  integer NOT NULL DEFAULT 3,
  run_after     timestamptz NOT NULL DEFAULT now(),
  locked_by     text,
  locked_at     timestamptz,
  last_error    text,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX jobs_claim ON jobs (queue, status, run_after, id) WHERE status = 'queued';
CREATE INDEX jobs_running_firm ON jobs (firm_id) WHERE status = 'running';

CREATE TABLE llm_calls (
  id                 bigserial PRIMARY KEY,
  firm_id            uuid REFERENCES firms(id) ON DELETE CASCADE,
  run_id             uuid REFERENCES runs(id) ON DELETE SET NULL,
  stage              text NOT NULL,
  unit_key           text,
  provider           text NOT NULL,
  model              text NOT NULL,
  prompt_name        text NOT NULL,
  prompt_version     text NOT NULL,
  request            jsonb,
  response           jsonb,
  input_tokens       integer,
  output_tokens      integer,
  cache_read_tokens  integer,
  cache_write_tokens integer,
  cost_usd           numeric(12,5),
  latency_ms         integer,
  status             text NOT NULL CHECK (status IN ('ok','error','invalid_output')),
  error              text,
  created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX llm_calls_firm_month ON llm_calls (firm_id, created_at);
CREATE INDEX llm_calls_run ON llm_calls (run_id);

CREATE TABLE audit_log (
  id           bigserial PRIMARY KEY,
  firm_id      uuid REFERENCES firms(id) ON DELETE CASCADE,
  actor_id     uuid REFERENCES users(id) ON DELETE SET NULL,
  action       text NOT NULL,
  entity_type  text NOT NULL,
  entity_id    uuid,
  detail       jsonb NOT NULL DEFAULT '{}',
  ip           inet,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_firm ON audit_log (firm_id, created_at DESC);

CREATE TABLE eval_runs (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  suite        text NOT NULL,
  mode         text NOT NULL,
  config       jsonb NOT NULL DEFAULT '{}',
  metrics      jsonb NOT NULL DEFAULT '{}',
  cases        jsonb NOT NULL DEFAULT '[]',
  passed_gate  boolean,
  created_at   timestamptz NOT NULL DEFAULT now(),
  finished_at  timestamptz
);

-- ===================== Row-level security =====================
GRANT USAGE ON SCHEMA public TO vci_tenant;
GRANT EXECUTE ON FUNCTION app_firm() TO vci_tenant;

-- Firm-private tables: read and write only the current firm's rows.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'users','theses','memo_templates','deals','documents','runs','run_steps','memos',
    'claims','citations','feedback','conversations','messages','inbound_messages',
    'idempotency_keys','crm_syncs','jobs','llm_calls'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_rows ON %I USING (firm_id = app_firm()) WITH CHECK (firm_id = app_firm())', t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO vci_tenant', t);
  END LOOP;
END
$$;

-- Shared-or-private tables: a firm sees public rows and its own rows.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['sources','source_chunks','facts'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_or_public ON %I USING (firm_id IS NULL OR firm_id = app_firm()) '
      'WITH CHECK (firm_id IS NULL OR firm_id = app_firm())', t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO vci_tenant', t);
  END LOOP;
END
$$;

-- A firm reads its own firm row and nothing else; only admins change it, through the API.
ALTER TABLE firms ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_firm ON firms USING (id = app_firm()) WITH CHECK (id = app_firm());
GRANT SELECT, UPDATE ON firms TO vci_tenant;

-- The audit log is append-only for firm work.
ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_rows ON audit_log USING (firm_id = app_firm()) WITH CHECK (firm_id = app_firm());
GRANT SELECT, INSERT ON audit_log TO vci_tenant;

-- Shared reference data: no firm column.
GRANT SELECT, INSERT, UPDATE ON companies TO vci_tenant;

-- sessions and eval_runs are system tables: no grant, so firm work cannot touch them.
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO vci_tenant;
