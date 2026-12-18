"""
Import config.yaml definitions into the database so they become editable from
the Admin page:

  * category_forms  -> category_forms table  (CategoryFormDB)
  * rooms           -> rooms table           (RoomDB)

Idempotent: re-running updates category forms in place and skips rooms that
already exist (ON CONFLICT). Safe to run more than once.

Run from the project root, AFTER applying migrations 004/006 (so the tables
exist) and with the app NOT needing to be stopped:

    python3 migrate_config_to_db.py

After it runs, the category fields and rooms you had in config.yaml show up in
Admin and can be edited there. The config entries can stay as a fallback — the
DB versions take precedence.
"""

from modules.pg_db import init_pool
init_pool()  # same call main.py makes; reads config.postgres

from modules.config import config
from modules.database import CategoryFormDB, DepartmentDB, RoomDB, TeamCategoryDB, TeamDB


def migrate_category_forms() -> int:
    forms = getattr(config, "category_forms", {}) or {}
    n = 0
    for category, fields in forms.items():
        if not category:
            continue
        CategoryFormDB.upsert(category, fields or [])
        print(f"  category_forms: {category}  ({len(fields or [])} field(s))")
        n += 1
    return n


def migrate_departments() -> int:
    depts = getattr(config, "departments", []) or []
    n = 0
    for d in depts:
        name = (d if isinstance(d, str) else (d or {}).get("name", "")).strip()
        if name:
            DepartmentDB.create(name)  # ON CONFLICT (name) DO NOTHING
            print(f"  department: {name}")
            n += 1
    return n


def migrate_rooms() -> int:
    rooms = getattr(config, "rooms", []) or []
    n = 0
    for r in rooms:
        if isinstance(r, dict):
            name = (r.get("name") or "").strip()
            floor = r.get("floor")
        else:
            name = str(r).strip()
            floor = None
        if not name:
            continue
        RoomDB.create(name, floor=floor)  # ON CONFLICT (name) DO NOTHING
        print(f"  room: {name}" + (f"  (floor {floor})" if floor else ""))
        n += 1
    return n


def migrate_teams() -> int:
    teams = getattr(config, "teams", []) or []
    n = 0
    for tm in teams:
        if not isinstance(tm, dict):
            continue
        tid = (tm.get("id") or "").strip().lower()
        name = (tm.get("name") or "").strip()
        name_he = (tm.get("name_he") or "").strip() or None
        if tid and name:
            # Preserve a notify_email already set in Admin — config doesn't
            # carry it, so don't clobber it on a re-run.
            existing = TeamDB.get(tid) or {}
            TeamDB.upsert(tid, name, name_he, existing.get("notify_email"))
            print(f"  team: {tid} ({name})")
            n += 1
    return n


def migrate_team_categories() -> int:
    mapping = getattr(config, "team_categories", {}) or {}
    n = 0
    for team_id, cats in mapping.items():
        tid = (team_id or "").strip().lower()
        cats = [c for c in (cats or []) if c]
        if tid and cats:
            TeamCategoryDB.set(tid, cats)
            print(f"  team_categories: {tid}  ({len(cats)} categor(y/ies))")
            n += 1
    return n


if __name__ == "__main__":
    print("Importing config.yaml -> database …")
    nt = migrate_teams()
    ntc = migrate_team_categories()
    nd = migrate_departments()
    nf = migrate_category_forms()
    nr = migrate_rooms()
    print(f"Done. {nt} team(s), {ntc} team-category map(s), {nd} department(s), "
          f"{nf} category form(s), {nr} room(s) imported.")
