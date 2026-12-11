-- 007_teams.sql
-- Teams, editable from the Admin screen. id is the stable key (stored on
-- users.team and used to key team_categories / team_problem_types in config);
-- name / name_he are display labels. Safe to re-run.
--
-- No seed here: all_teams() reads this table first and falls back to
-- config.yaml's `teams:` until you import them with migrate_config_to_db.py,
-- so nothing changes until then.

CREATE TABLE IF NOT EXISTS teams (
    id      TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    name_he TEXT
);
