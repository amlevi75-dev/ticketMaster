-- 013_outbound_webhook.sql
-- Outbound webhook settings and the projects each team may send tickets to,
-- both editable from Admin. Safe to re-run.
--
-- No seed here: until the connection is saved in Admin, config.yaml's
-- `webhooks.outbound` is used. Projects have no config fallback — a team with
-- no row here cannot send tickets.

CREATE TABLE IF NOT EXISTS webhook_outbound (
    id    SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),   -- a single row
    name  TEXT NOT NULL,
    url   TEXT NOT NULL,   -- empty = sending is off
    token TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS team_project_map (
    team_id  TEXT PRIMARY KEY,
    projects JSONB NOT NULL DEFAULT '[]'::jsonb
);
