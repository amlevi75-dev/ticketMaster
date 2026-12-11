"""
Teams.

One place that answers three questions the rest of the API keeps asking:
which teams exist, which one is this user on, and which tickets is this
user allowed to see.

Teams are defined in config.yaml:

    teams:
      - id: it
        name: IT
        name_he: מחלקת IT
      - id: tech
        name: Tech
        name_he: צוות טכני

    team_categories:
      it: [Network, Hardware, Software, Access, Other]
      tech: [Machinery, Electrical, Facilities, Other]

If `teams` is missing from config, the app behaves exactly as before: one
'it' team, categories from the old `ticket_categories` key. That is what
makes this change safe to deploy before the config is touched.
"""

from modules.config import config

DEFAULT_TEAM = "it"


def all_teams() -> list[dict]:
    """The teams, DB-first then config.

    Admin-managed teams live in the teams table; until they're imported there
    (migrate_config_to_db.py), this falls back to config.yaml's `teams:`, and
    finally to the single implicit 'it' team. Any DB error degrades to config
    rather than taking the whole app down."""
    try:
        from modules.database import TeamDB
        rows = TeamDB.all()
        if rows:
            return rows
    except Exception:
        pass
    teams = getattr(config, "teams", None)
    if teams:
        return teams
    return [{"id": DEFAULT_TEAM, "name": "IT"}]


def team_ids() -> set[str]:
    return {t["id"] for t in all_teams()}


def categories_for(team_id: str) -> list:
    """The ticket categories for one team.

    DB-first (admin-managed in team_category_map), then config.team_categories,
    then the flat ticket_categories list. The DB layer lets the per-team
    category assignment be edited from Admin without touching config.yaml."""
    try:
        from modules.database import TeamCategoryDB
        cats = TeamCategoryDB.get(team_id)
        if cats:
            return cats
    except Exception:
        pass
    mapping = getattr(config, "team_categories", None)
    if mapping and team_id in mapping:
        return mapping[team_id]
    # No per-team mapping configured — every team shares the old flat list.
    return getattr(config, "ticket_categories", [])


def problem_types_for(team_id: str) -> list:
    """
    The problem-type options for a team, from config.yaml:

        team_problem_types:
          tech:
            - Machine stoppage
            - Abnormal noise

    A team with no entry gets an empty list and the field is not shown —
    which keeps IT's form exactly as it is today unless you configure it.
    """
    mapping = getattr(config, "team_problem_types", None) or {}
    return mapping.get(team_id, [])


def departments() -> list:
    """
    The department list.

    Departments now live in the `departments` table so they can be managed
    from the admin screen without editing config.yaml or restarting. The
    config.yaml `departments:` key is kept only as the seed for the migration
    and as a fallback for the window before the migration has run.

    Order of preference:
      1. the database table, if it has rows — this is the live source once
         the migration (004_departments.sql) has been applied;
      2. the config.yaml list, if the table is missing or empty — so the app
         behaves exactly as before on a server where the migration has not
         run yet. This makes the code safe to deploy before the migration.

    Any database error (table absent on an un-migrated server, connection
    hiccup) falls through to config rather than taking the ticket form down.
    """
    try:
        from modules.database import DepartmentDB
        names = DepartmentDB.all_names()
        if names:
            return names
    except Exception:
        pass
    return getattr(config, "departments", None) or []


def shows_asset_field(team_id: str) -> bool:
    """
    Whether a team's ticket form asks for an asset.

    Asset tags are an IT inventory concept; a machinery ticket has no asset
    tag to give, and an empty field people can't fill is a field that trains
    them to skip the form. Configurable rather than hardcoded:

        asset_teams: [it]

    Defaults to IT only.
    """
    configured = getattr(config, "asset_teams", None)
    if configured is None:
        return team_id == DEFAULT_TEAM
    return team_id in configured


def user_team(user: dict) -> str:
    """The team a user belongs to. Rows predating the migration default to it."""
    return user.get("team") or DEFAULT_TEAM


def visible_team_filter(user: dict, requested: str | None) -> str | None:
    """
    Which team's rows a staff query may see.

    Returns a team id to filter by, or None for "all teams".

    A system admin sees everything, and may narrow to one team with the
    `requested` parameter. Staff see their own team — whatever they asked for.
    The requested value from a non-admin is ignored rather than rejected,
    because a filter widget in the UI should never be able to turn into an
    access-control bypass just by being tampered with.
    """
    if user["role"] == "system_admin":
        return requested if requested in team_ids() else None
    return user_team(user)
