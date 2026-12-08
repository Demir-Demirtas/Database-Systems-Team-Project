
-- Venues and categories module — CRUD (owner: Ufuk Talha Can Güngör)
-- FR-05, FR-06.
-- Run: mysql -u root -p data_menders < sql/venues_crud.sql
-- Run after schema.sql and data.sql.
-- Demo records are deleted at the end, leaving sample rows unchanged.

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

SET @creator_id = 3;

START TRANSACTION;

-- =====================================================================
-- Venue management (FR-06)
-- =====================================================================

-- C: Create a new venue.
INSERT INTO venues
 (name, address, city, created_by)
VALUES
 ('CRUD Demo Venue', 'Demo Street No: 1', 'İstanbul', @creator_id);

SET @venue_id = LAST_INSERT_ID();
INSERT INTO venue_capacities (venue_id, valid_from, capacity)
VALUES (@venue_id, NOW(), 300);

-- R: Read venue details and creator information.
SELECT v.venue_id, v.name, v.address, v.city,
       vc.capacity, v.is_active, u.full_name AS creator
FROM venues v
JOIN users u ON u.user_id = v.created_by
JOIN venue_capacities vc ON vc.venue_id = v.venue_id
WHERE v.venue_id = @venue_id;

-- U: Edit the venue.
-- Only the owner may perform this organizer operation.
-- The demo venue has no events, so its capacity can safely be changed.
UPDATE venues
SET name = 'CRUD Demo Venue (renamed)'
WHERE venue_id = @venue_id
  AND created_by = @creator_id;

-- Add a future capacity period. This temporary venue has no events.
-- Production writes lock the parent and check all event quotas in the affected period.
SELECT venue_id FROM venues WHERE venue_id = @venue_id FOR UPDATE;
INSERT INTO venue_capacities (venue_id, valid_from, capacity)
VALUES (@venue_id, NOW() + INTERVAL 1 DAY, 450);
SELECT venue_id, valid_from, capacity
FROM venue_capacities WHERE venue_id = @venue_id ORDER BY valid_from;

-- U: Retire the venue without deleting its history.
UPDATE venues
SET is_active = FALSE
WHERE venue_id = @venue_id
  AND created_by = @creator_id;

SELECT venue_id, name, is_active
FROM venues
WHERE venue_id = @venue_id;

-- D: Delete the venue only if no event references it.
DELETE FROM venues
WHERE venue_id = @venue_id
  AND created_by = @creator_id
  AND NOT EXISTS (
      SELECT 1
      FROM events e
      WHERE e.venue_id = @venue_id
  );

-- =====================================================================
-- Event category management (FR-05)
-- =====================================================================

-- C: Create a new category.
INSERT INTO event_categories (name, description)
VALUES ('CRUD Demo Category', 'Temporary category for CRUD demonstration.');

SET @category_id = LAST_INSERT_ID();

-- R: Read category details.
SELECT category_id, name, description, is_active
FROM event_categories
WHERE category_id = @category_id;

-- U: Edit category information.
UPDATE event_categories
SET name = 'CRUD Demo Category (renamed)',
    description = 'Updated demonstration category.'
WHERE category_id = @category_id;

SELECT category_id, name, description
FROM event_categories
WHERE category_id = @category_id;

-- U: Retire the category without deleting its history.
UPDATE event_categories
SET is_active = FALSE
WHERE category_id = @category_id;

SELECT category_id, name, is_active
FROM event_categories
WHERE category_id = @category_id;

-- D: Delete the category only if no event references it.
DELETE FROM event_categories
WHERE category_id = @category_id
  AND NOT EXISTS (
      SELECT 1
      FROM events e
      WHERE e.category_id = @category_id
  );

COMMIT;

-- Verify that both temporary records were removed.
-- Both counts must be zero.
SELECT
    (SELECT COUNT(*) FROM venues
     WHERE venue_id = @venue_id) AS demo_venues_left,
    (SELECT COUNT(*) FROM event_categories
     WHERE category_id = @category_id) AS demo_categories_left;

