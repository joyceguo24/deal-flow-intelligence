-- Shared public rows (sources, source_chunks, facts with firm_id NULL) are read and added by
-- every firm, but changed or removed only by system work (retention, evals). 0001 let any
-- firm update or delete them, so one firm could rewrite evidence another firm cites.

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['sources','source_chunks','facts'] LOOP
    EXECUTE format('DROP POLICY tenant_or_public ON %I', t);
    EXECUTE format(
      'CREATE POLICY read_own_or_public ON %I FOR SELECT '
      'USING (firm_id IS NULL OR firm_id = app_firm())', t);
    EXECUTE format(
      'CREATE POLICY add_own_or_public ON %I FOR INSERT '
      'WITH CHECK (firm_id IS NULL OR firm_id = app_firm())', t);
    EXECUTE format(
      'CREATE POLICY change_own ON %I FOR UPDATE '
      'USING (firm_id = app_firm()) WITH CHECK (firm_id = app_firm())', t);
    EXECUTE format(
      'CREATE POLICY remove_own ON %I FOR DELETE USING (firm_id = app_firm())', t);
  END LOOP;
END
$$;

-- A public page a firm adds must expire, so the shared cache refreshes it and
-- retire_public_page() can replace it.
DROP POLICY add_own_or_public ON sources;
CREATE POLICY add_own_or_expiring_public ON sources FOR INSERT
  WITH CHECK (firm_id = app_firm() OR (firm_id IS NULL AND expires_at IS NOT NULL));

-- Companies are shared and never edited by firm work (resolve_company only inserts).
REVOKE UPDATE ON companies FROM vci_tenant;

-- A chunk or fact belongs to the same firm as its source, or is public when its source is,
-- and its text (a chunk's text, a fact's quote) is exactly the source text at its offsets.
-- Without the second rule a firm could add a made-up chunk to a shared page.
-- SECURITY INVOKER on purpose: the caller sees only sources it may reference (its own and
-- public ones), so a source of another firm looks missing, and the error cannot be used to
-- test guesses against that firm's text.
CREATE OR REPLACE FUNCTION same_firm_as_source() RETURNS trigger
  LANGUAGE plpgsql SECURITY INVOKER SET search_path = public, pg_temp
  AS $$
DECLARE
  source_firm uuid;
  source_text text;
  claimed text := to_jsonb(NEW) ->> (CASE TG_TABLE_NAME WHEN 'facts' THEN 'quote' ELSE 'text' END);
BEGIN
  SELECT firm_id, text INTO source_firm, source_text FROM sources WHERE id = NEW.source_id;
  IF NOT FOUND OR source_firm IS DISTINCT FROM NEW.firm_id THEN
    RAISE EXCEPTION 'A % row must belong to the same firm as its source', TG_TABLE_NAME
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.char_start < 0 OR NEW.char_end < NEW.char_start
     OR substr(source_text, NEW.char_start + 1, NEW.char_end - NEW.char_start) IS DISTINCT FROM claimed THEN
    RAISE EXCEPTION 'A % row must match its source text at its offsets', TG_TABLE_NAME
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END
$$;
-- The budget check sums a firm's spend this month before every model call.
DROP INDEX llm_calls_firm_month;
CREATE INDEX llm_calls_firm_month ON llm_calls (firm_id, created_at) INCLUDE (cost_usd);

CREATE TRIGGER source_chunks_same_firm BEFORE INSERT OR UPDATE ON source_chunks
  FOR EACH ROW EXECUTE FUNCTION same_firm_as_source();
CREATE TRIGGER facts_same_firm BEFORE INSERT OR UPDATE ON facts
  FOR EACH ROW EXECUTE FUNCTION same_firm_as_source();

-- Web research replaces an expired public page with a fresh copy. The old row keeps its
-- text (memos may cite it) but gives up its URL, which is unique among public pages. This
-- is the only change a firm may make to a shared row, and only once the page has expired.
CREATE OR REPLACE FUNCTION retire_public_page(page_url text) RETURNS boolean
  LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
  AS $$
    WITH retired AS (
      UPDATE sources SET url = NULL
       WHERE firm_id IS NULL AND url = page_url
         AND expires_at IS NOT NULL AND expires_at <= now()
      RETURNING 1)
    SELECT EXISTS (SELECT 1 FROM retired)
  $$;
REVOKE ALL ON FUNCTION retire_public_page(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION retire_public_page(text) TO vci_tenant;
