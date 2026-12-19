-- 011_indexes.sql
-- Indexes on the hot filter/group columns. The SQLite->Postgres migration left
-- these unindexed; dashboard, analysis, backlog and per-technician queries all
-- filter/group on them. Safe and idempotent.

CREATE INDEX IF NOT EXISTS ix_tickets_status      ON tickets(status);
CREATE INDEX IF NOT EXISTS ix_tickets_team        ON tickets(team);
CREATE INDEX IF NOT EXISTS ix_tickets_assigned_to ON tickets(assigned_to_id);
CREATE INDEX IF NOT EXISTS ix_tickets_reporter    ON tickets(reporter_id);
CREATE INDEX IF NOT EXISTS ix_tickets_created_at  ON tickets(created_at);
CREATE INDEX IF NOT EXISTS ix_tickets_priority    ON tickets(priority);
CREATE INDEX IF NOT EXISTS ix_tickets_department  ON tickets(department);
-- composite for the common "this team's open/assigned work" access paths
CREATE INDEX IF NOT EXISTS ix_tickets_team_status ON tickets(team, status);
CREATE INDEX IF NOT EXISTS ix_tickets_assigned_status ON tickets(assigned_to_id, status);

CREATE INDEX IF NOT EXISTS ix_tasks_assigned_to   ON tasks(assigned_to);
CREATE INDEX IF NOT EXISTS ix_tasks_created_by    ON tasks(created_by);
CREATE INDEX IF NOT EXISTS ix_tasks_status        ON tasks(status);
CREATE INDEX IF NOT EXISTS ix_tasks_related_ticket ON tasks(related_ticket_id);

CREATE INDEX IF NOT EXISTS ix_ticket_collab_ticket ON ticket_collaborators(ticket_id);
CREATE INDEX IF NOT EXISTS ix_ticket_collab_user   ON ticket_collaborators(user_id);
