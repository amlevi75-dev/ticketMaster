-- 009_team_notify_email.sql
-- Per-team shared queue mailbox for new-ticket notifications. When set, a new
-- ticket alerts this one address instead of every staff member on the team.
-- Safe to re-run.

ALTER TABLE teams ADD COLUMN IF NOT EXISTS notify_email TEXT;
