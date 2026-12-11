-- 005_normalize_usernames.sql   (optional hygiene)
--
-- The code now matches usernames case-insensitively (UserDB.by_username and
-- the AD sync both use lower(username)), so login works regardless of stored
-- case WITHOUT this migration. This file is cleanup: it lowercases stored
-- usernames and enforces one casing per user from here on.
--
-- If you have case-duplicate accounts (e.g. 'admin' AND 'Admin' as two rows),
-- the UNIQUE index at the bottom will FAIL and name them. Merge those first:
-- repoint every users.id reference (tickets.reporter_id, tickets.assigned_to_id,
-- tasks.assigned_to, tasks.created_by, ticket_collaborators.user_id,
-- user_passwords.user_id, comment author ids, …) onto the surviving row, then
-- delete the duplicate, then re-run this file.

-- 1. Lowercase usernames that won't collide with an existing lowercase row.
UPDATE users u
SET username = lower(username)
WHERE username <> lower(username)
  AND NOT EXISTS (
    SELECT 1 FROM users x
    WHERE lower(x.username) = lower(u.username) AND x.id <> u.id
  );

-- 2. Enforce case-insensitive uniqueness going forward.
--    Fails loudly (listing the offending value) if case-duplicates remain.
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username_lower ON users (lower(username));
