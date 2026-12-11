-- 1. Remove any duplicate (ticket_id, user_id) pairs first, keeping the lowest id,
--    so the unique constraint can be created.
DELETE FROM ticket_collaborators a
USING ticket_collaborators b
WHERE a.id > b.id
  AND a.ticket_id = b.ticket_id
  AND a.user_id  = b.user_id;

-- 2. Add the unique constraint that ON CONFLICT needs.
ALTER TABLE ticket_collaborators
  ADD CONSTRAINT ticket_collaborators_ticket_user_unique UNIQUE (ticket_id, user_id);
