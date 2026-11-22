-- Sample data for data_menders (run after schema.sql)
-- Run:  mysql -u root -p data_menders < sql/data.sql
-- Insert parent tables before child tables (users → organizer_profiles → venues …).
-- Accounts with real passwords are created with scripts/create_user.py, because
-- passwords must be stored hashed (NFR-01).

USE data_menders;

-- =====================================================================
-- Demir Demirtaş — users, organizer_profiles
-- =====================================================================
-- Sample users are created with scripts/create_user.py (hashed passwords).


-- =====================================================================
-- Ufuk Talha Can Güngör — venues, event_categories
-- =====================================================================


-- =====================================================================
-- Mustafa Kerem Erten — events, ticket_types
-- =====================================================================


-- =====================================================================
-- Salih Yiğit Dönmez — orders, tickets
-- =====================================================================


-- =====================================================================
-- Bünyamin Tokdemir — follows, favorites
-- =====================================================================

-- Small repeatable social fixture. Populate eligible parents first.
-- IDs are selected from existing rows, not assumed to start at 1.
-- These are smoke examples; the bulk row targets are in the module design.
START TRANSACTION;

INSERT INTO follows (user_id, organizer_id, created_at)
SELECT u.user_id, op.user_id, NOW()
FROM (SELECT user_id FROM users WHERE is_active = TRUE ORDER BY user_id LIMIT 5) u
CROSS JOIN (
    SELECT op.user_id FROM organizer_profiles op
    JOIN users owner ON owner.user_id = op.user_id
    WHERE op.status = 'approved' AND owner.is_active = TRUE
    ORDER BY op.user_id LIMIT 3
) op
LEFT JOIN follows existing
  ON existing.user_id = u.user_id AND existing.organizer_id = op.user_id
WHERE existing.user_id IS NULL;

INSERT INTO favorites (user_id, event_id, created_at)
SELECT u.user_id, e.event_id, NOW()
FROM (SELECT user_id FROM users WHERE is_active = TRUE ORDER BY user_id LIMIT 5) u
CROSS JOIN (
    SELECT e.event_id FROM events e
    JOIN organizer_profiles op ON op.user_id = e.organizer_id
    JOIN users owner ON owner.user_id = op.user_id
    WHERE e.status = 'published' AND op.status = 'approved'
      AND owner.is_active = TRUE
    ORDER BY e.event_id LIMIT 5
) e
LEFT JOIN favorites existing
  ON existing.user_id = u.user_id AND existing.event_id = e.event_id
WHERE existing.user_id IS NULL;

COMMIT;

