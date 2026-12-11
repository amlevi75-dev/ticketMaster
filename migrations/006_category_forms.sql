-- 006_category_forms.sql
-- Per-category dynamic question forms, editable from the Admin screen.
-- One row per category; `fields` is a JSONB array of field definitions in the
-- same shape config.yaml's category_forms used. Safe to re-run.
--
-- No seed: categories still defined only in config.yaml keep working untouched
-- (_category_forms merges config + DB, with DB taking precedence). Editing a
-- category in Admin creates/updates its row here.

CREATE TABLE IF NOT EXISTS category_forms (
    category TEXT PRIMARY KEY,
    fields   JSONB NOT NULL DEFAULT '[]'::jsonb
);
