-- Social module — CRUD on follows and favorites (owner: Bünyamin Tokdemir)
-- FR-17, FR-18. Same statements as planned in docs/milestone2, with the %s
-- parameters replaced by user variables so the file runs in the MySQL client:
--   mysql -u root -p data_menders < sql/social_crud.sql
-- Run after schema.sql and data.sql. Every row created here is deleted again,
-- so the sample data is unchanged afterwards (checked at the end).

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- Demo user: attendee 11 (no follows or favorites in the sample data).
-- Demo organizer: approved organizer 10, which the sample data does not use for follows.
SET @uid    = 11;
SET @org_id = 10;

SET @follows_before   = (SELECT COUNT(*) FROM follows);
SET @favorites_before = (SELECT COUNT(*) FROM favorites);

-- ---------------------------------------------------------------------
-- C  Follow an organizer (FR-17)
-- ---------------------------------------------------------------------
-- Inserted only if the user is active, the organizer is approved and active,
-- the user is not the organizer, and the pair does not exist yet.
INSERT INTO follows (user_id, organizer_id)
SELECT u.user_id, op.user_id
FROM users u
JOIN organizer_profiles op ON op.user_id = @org_id
JOIN users owner ON owner.user_id = op.user_id
WHERE u.user_id = @uid AND u.is_active = TRUE
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND u.user_id <> op.user_id
  AND NOT EXISTS (SELECT 1 FROM follows f
                  WHERE f.user_id = u.user_id AND f.organizer_id = op.user_id);
SELECT ROW_COUNT() AS followed;            -- 1

-- The same statement for pending applicant 5 inserts nothing (not approved).
INSERT INTO follows (user_id, organizer_id)
SELECT u.user_id, op.user_id
FROM users u
JOIN organizer_profiles op ON op.user_id = 5
JOIN users owner ON owner.user_id = op.user_id
WHERE u.user_id = @uid AND u.is_active = TRUE
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND u.user_id <> op.user_id
  AND NOT EXISTS (SELECT 1 FROM follows f
                  WHERE f.user_id = u.user_id AND f.organizer_id = op.user_id);
SELECT ROW_COUNT() AS followed_pending;    -- 0

-- ---------------------------------------------------------------------
-- R  List the organizers I follow (FR-17)
-- ---------------------------------------------------------------------
SELECT op.user_id AS organizer_id, op.organization_name, op.status,
       owner.is_active AS organizer_active, f.created_at AS followed_at
FROM follows f
JOIN organizer_profiles op ON op.user_id = f.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE f.user_id = @uid
ORDER BY f.created_at DESC, op.user_id
LIMIT 20 OFFSET 0;

-- ---------------------------------------------------------------------
-- C  Save an event as a favorite (FR-18)
-- ---------------------------------------------------------------------
-- Demo event: the first published event of an approved, active organizer.
-- If no events are loaded yet, @event_id is NULL and the favorite statements
-- below affect 0 rows without an error.
SET @event_id = (SELECT e.event_id
                 FROM events e
                 JOIN organizer_profiles op ON op.user_id = e.organizer_id
                 JOIN users owner ON owner.user_id = op.user_id
                 WHERE e.status = 'published' AND op.status = 'approved'
                   AND owner.is_active = TRUE
                 ORDER BY e.event_id
                 LIMIT 1);

INSERT INTO favorites (user_id, event_id)
SELECT u.user_id, e.event_id
FROM users u
JOIN events e ON e.event_id = @event_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE u.user_id = @uid AND u.is_active = TRUE
  AND e.status = 'published' AND op.status = 'approved' AND owner.is_active = TRUE
  AND NOT EXISTS (SELECT 1 FROM favorites f
                  WHERE f.user_id = u.user_id AND f.event_id = e.event_id);
SELECT @event_id AS event_id, ROW_COUNT() AS saved;   -- 1 once events are loaded

-- ---------------------------------------------------------------------
-- R  List my saved events, newest first (FR-18, Q-S2)
-- ---------------------------------------------------------------------
SELECT e.event_id, e.title, e.start_time, e.status, f.created_at AS saved_at,
       v.name AS venue, v.city, op.organization_name
FROM favorites f
JOIN events e ON e.event_id = f.event_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN venues v ON v.venue_id = e.venue_id
WHERE f.user_id = @uid AND e.status IN ('published', 'cancelled')
  AND op.status = 'approved' AND owner.is_active = TRUE
ORDER BY f.created_at DESC, e.event_id DESC
LIMIT 20 OFFSET 0;

-- ---------------------------------------------------------------------
-- U  Not applicable (FR-17, FR-18)
-- ---------------------------------------------------------------------
-- A follow or favorite has no editable attribute: the pair is the key and
-- created_at records when it was made. Changing the target is a DELETE
-- followed by a new INSERT, as planned in Milestone 2.

-- ---------------------------------------------------------------------
-- D  Remove the saved event and unfollow the organizer (FR-17, FR-18)
-- ---------------------------------------------------------------------
-- Ownership: the key always includes the session user.
DELETE FROM favorites WHERE user_id = @uid AND event_id = @event_id;
DELETE FROM follows   WHERE user_id = @uid AND organizer_id = @org_id;

SELECT (SELECT COUNT(*) FROM follows)   = @follows_before   AS follows_unchanged,
       (SELECT COUNT(*) FROM favorites) = @favorites_before AS favorites_unchanged;
