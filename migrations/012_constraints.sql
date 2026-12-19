-- 012_constraints.sql
-- Repairs constraints/defaults the SQLite->Postgres migration dropped — the
-- root cause of the ON CONFLICT and NULL-timestamp bugs. Backfills first so the
-- constraints can be applied to existing data. Safe and idempotent.

-- 1+2. Timestamp defaults + backfill (tickets, tasks) ------------------------
--   These columns are TEXT in some installs (a SQLite->Postgres leftover) and
--   real timestamps in others. NOW() is a timestamptz, so a plain
--   COALESCE(created_at, updated_at, NOW()) fails on TEXT columns with
--   "COALESCE types text and timestamp cannot be matched". This block inspects
--   each column's actual type and uses NOW() cast to that type, so it works
--   either way without changing the column type.
DO $$
DECLARE
  r      RECORD;
  now_expr TEXT;
BEGIN
  FOR r IN
    SELECT table_name, column_name, data_type
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name IN ('tickets', 'tasks')
      AND column_name IN ('created_at', 'updated_at')
  LOOP
    -- A text column stores the timestamp as text; a real timestamp column keeps NOW() as-is.
    IF r.data_type IN ('text', 'character varying', 'character') THEN
      now_expr := '(NOW())::text';
    ELSE
      now_expr := 'NOW()';
    END IF;

    EXECUTE format('ALTER TABLE %I ALTER COLUMN %I SET DEFAULT %s',
                   r.table_name, r.column_name, now_expr);
  END LOOP;

  -- Backfill NULLs, pairing created_at<->updated_at and falling back to now.
  FOR r IN
    SELECT table_name, data_type
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name IN ('tickets', 'tasks')
      AND column_name = 'created_at'
  LOOP
    IF r.data_type IN ('text', 'character varying', 'character') THEN
      now_expr := '(NOW())::text';
    ELSE
      now_expr := 'NOW()';
    END IF;

    EXECUTE format(
      'UPDATE %1$I SET created_at = COALESCE(created_at, updated_at, %2$s) WHERE created_at IS NULL',
      r.table_name, now_expr);
    EXECUTE format(
      'UPDATE %1$I SET updated_at = COALESCE(updated_at, created_at, %2$s) WHERE updated_at IS NULL',
      r.table_name, now_expr);
  END LOOP;
END $$;

-- 3. ticket_collaborators: de-duplicate, then enforce one row per (ticket,user)
DELETE FROM ticket_collaborators a
USING ticket_collaborators b
WHERE a.ctid < b.ctid
  AND a.ticket_id = b.ticket_id
  AND a.user_id   = b.user_id;
CREATE UNIQUE INDEX IF NOT EXISTS ix_ticket_collab_uniq
  ON ticket_collaborators(ticket_id, user_id);

-- 4. Optional hygiene indexes that fail loudly if duplicates exist.
--    Wrapped so a pre-existing duplicate does NOT abort the whole migration —
--    it just prints a NOTICE telling you to dedupe and re-run that part.
DO $$
BEGIN
  CREATE UNIQUE INDEX IF NOT EXISTS ix_rooms_name_lower ON rooms(lower(name));
EXCEPTION WHEN others THEN
  RAISE NOTICE 'rooms(lower(name)) not made unique: % — merge duplicate room names, then re-run.', SQLERRM;
END $$;

DO $$
BEGIN
  CREATE UNIQUE INDEX IF NOT EXISTS ix_departments_name_lower ON departments(lower(name));
EXCEPTION WHEN others THEN
  RAISE NOTICE 'departments(lower(name)) not made unique: % — merge duplicates, then re-run.', SQLERRM;
END $$;
