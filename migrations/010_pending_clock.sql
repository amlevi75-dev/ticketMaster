-- 010_pending_clock.sql
-- Supports the "pending (waiting on user)" status whose time is excluded from
-- SLA / MTTR / handling-time. pending_seconds accumulates completed pending
-- spans; pending_since marks the start of the current span while a ticket is
-- pending (NULL otherwise). Safe to re-run.

ALTER TABLE tickets ADD COLUMN IF NOT EXISTS pending_seconds BIGINT DEFAULT 0;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS pending_since   TIMESTAMP;
