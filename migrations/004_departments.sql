-- 004_departments.sql
-- Departments move from config.yaml into the database so they can be managed
-- from the admin screen without editing the file or restarting the service.
--
-- Safe to run more than once: CREATE TABLE IF NOT EXISTS + ON CONFLICT mean a
-- re-run changes nothing. Run it once against the live Postgres database.

CREATE TABLE IF NOT EXISTS departments (
    id   SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

-- Seed from the current config.yaml list so nothing changes on day one.
-- After this, the table is authoritative and the admin screen edits it.
INSERT INTO departments (name) VALUES
    ('Production'),
    ('Logistics'),
    ('Quality'),
    ('Finance'),
    ('HR')
ON CONFLICT (name) DO NOTHING;
