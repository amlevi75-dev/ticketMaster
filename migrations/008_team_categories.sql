-- 008_team_categories.sql
-- Which categories each team offers, editable from Admin. One row per team;
-- `categories` is a JSONB ordered list of category names. Safe to re-run.
--
-- No seed here: categories_for() reads this table first and falls back to
-- config.yaml's `team_categories:` until you import it with
-- migrate_config_to_db.py, so nothing changes until then.

CREATE TABLE IF NOT EXISTS team_category_map (
    team_id    TEXT PRIMARY KEY,
    categories JSONB NOT NULL DEFAULT '[]'::jsonb
);
