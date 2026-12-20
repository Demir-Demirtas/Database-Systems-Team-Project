-- Social module — complex queries planned in Milestone 2 (owner: Bünyamin Tokdemir)
-- Q-S1 … Q-S6 from docs/milestone2/bunyamin_tokdemir_follows_favorites.md,
-- Q-20 to Q-25 in the team report.
-- In the application every @variable below is a %s parameter bound by the driver;
-- here they are user variables so the file runs in the MySQL client:
--   mysql -u root -p data_menders < sql/social_queries.sql
-- Only SELECTs, nothing is changed.

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

SET @uid    = 2;   -- demo attendee: follows organizers 3, 4 and 9 and saved 6 events
SET @org_id = 3;   -- approved organizer with followers and events

-- Q-S1 (Q-20): upcoming events of followed organizers, the feed (FR-17, FR-19)
-- 6-table JOIN, approval / activity / publication / date filters, ORDER BY, LIMIT/OFFSET.
-- LIMIT and OFFSET are numbers here (MySQL does not accept variables in LIMIT).
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, op.organization_name
FROM follows f
JOIN organizer_profiles op ON op.user_id = f.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN events e ON e.organizer_id = f.organizer_id
JOIN venues v ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE f.user_id = @uid AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.status = 'published' AND e.start_time > NOW()
ORDER BY e.start_time, e.event_id
LIMIT 20 OFFSET 0;

-- Q-S2 (Q-21): saved events with status (FR-18)
-- JOIN with ownership filter; newest-first saved list including past and cancelled events.
-- Events of organizers who were later revoked or suspended stay in the list, flagged as
-- unavailable, so the user can still see and remove them. Drafts are never shown.
SELECT e.event_id, e.title, e.start_time, e.status, f.created_at AS saved_at,
       v.name AS venue, v.city, op.organization_name,
       (op.status = 'approved' AND owner.is_active = TRUE) AS organizer_available,
       (e.start_time <= NOW()) AS is_past
FROM favorites f
JOIN events e ON e.event_id = f.event_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN venues v ON v.venue_id = e.venue_id
WHERE f.user_id = @uid AND e.status IN ('published', 'cancelled')
ORDER BY f.created_at DESC, e.event_id DESC
LIMIT 20 OFFSET 0;

-- Q-S3 (Q-22): recommendations from favorite categories (FR-19)
-- EXISTS and two NOT EXISTS subqueries; upcoming events in saved categories,
-- excluding saved events, followed organizers and the user's own events (an organizer
-- cannot follow themselves, so the follows check alone would not remove them).
-- One row per event: EXISTS avoids multiplying rows by matching favorites.
SELECT e.event_id, e.title, e.start_time, c.name AS category,
       v.name AS venue, v.city, op.user_id AS organizer_id, op.organization_name
FROM events e
JOIN event_categories c ON c.category_id = e.category_id
JOIN venues v ON v.venue_id = e.venue_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE e.status = 'published' AND e.start_time > NOW()
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.organizer_id <> @uid
  AND EXISTS (
      SELECT 1 FROM favorites f
      JOIN events saved ON saved.event_id = f.event_id
      WHERE f.user_id = @uid AND saved.category_id = e.category_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM favorites f WHERE f.user_id = @uid AND f.event_id = e.event_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM follows f WHERE f.user_id = @uid AND f.organizer_id = e.organizer_id
  )
ORDER BY e.start_time, e.event_id
LIMIT 20 OFFSET 0;

-- Q-S4 (Q-23): organizer sales and check-ins per ticket type (FR-20)
-- LEFT JOIN, conditional SUM, COUNT, COALESCE, NULLIF, GROUP BY; keeps zero-sales rows.
-- Role/active-account checks precede SQL in the application.
-- Do not join follows/favorites here: doing so would multiply ticket rows.
SELECT e.event_id, e.title, e.status, e.start_time, tt.ticket_type_id, tt.name AS ticket_type,
       tt.price, tt.quota, COUNT(o.order_id) AS tickets_sold,
       COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price ELSE 0 END), 0)
           AS retained_revenue,
       CASE WHEN tt.ticket_type_id IS NULL THEN NULL
            ELSE tt.quota - COUNT(o.order_id) END AS remaining_seats,
       SUM(CASE WHEN o.order_id IS NOT NULL AND t.checked_in_at IS NOT NULL
                THEN 1 ELSE 0 END) AS checked_in,
       ROUND(100.0 * SUM(CASE WHEN o.order_id IS NOT NULL
                                  AND t.checked_in_at IS NOT NULL THEN 1 ELSE 0 END)
             / NULLIF(COUNT(o.order_id), 0), 2) AS check_in_pct
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE e.organizer_id = @org_id
GROUP BY e.event_id, e.title, e.status, e.start_time, tt.ticket_type_id, tt.name, tt.price, tt.quota
ORDER BY e.start_time DESC, e.event_id, tt.ticket_type_id;

-- Q-S5 (Q-24): event favorites and organizer followers (FR-20)
-- Two separate COUNT subqueries so followers and favorites do not multiply each other.
-- Only active accounts are counted (suspended or deleted users are not an audience).
SELECT e.event_id, e.title, e.status,
       (SELECT COUNT(*) FROM favorites fav
        JOIN users u ON u.user_id = fav.user_id AND u.is_active = TRUE
        WHERE fav.event_id = e.event_id) AS active_user_favorites,
       (SELECT COUNT(*) FROM follows f
        JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
        WHERE f.organizer_id = @org_id) AS active_user_followers
FROM events e
WHERE e.organizer_id = @org_id
ORDER BY e.event_id;

-- Q-S6 (Q-25): saved but not bought (FR-18, FR-20)
-- For the organizer's upcoming published events: how many active users saved the event, how many of
-- them already hold a paid ticket for it, how many do not, and the conversion rate.
-- Derived table with a correlated EXISTS on two columns (same event, same user), GROUP BY, HAVING.
-- The derived table reads only the favorites of this organizer's events, so the EXISTS is not run
-- for every favorite in the database (about 1 s on the full demo data without that filter).
SELECT e.event_id, e.title, e.start_time,
       COUNT(*)                                        AS savers,
       SUM(s.has_ticket)                               AS savers_with_ticket,
       COUNT(*) - SUM(s.has_ticket)                    AS savers_without_ticket,
       ROUND(100.0 * SUM(s.has_ticket) / COUNT(*), 1)  AS conversion_pct
FROM events e
JOIN (SELECT f.event_id, f.user_id,
             EXISTS (SELECT 1
                     FROM tickets t
                     JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                     JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                     WHERE tt.event_id = f.event_id AND o.user_id = f.user_id) AS has_ticket
      FROM favorites f
      JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
      JOIN events fe ON fe.event_id = f.event_id
      WHERE fe.organizer_id = @org_id) s ON s.event_id = e.event_id
WHERE e.organizer_id = @org_id AND e.status = 'published' AND e.start_time > NOW()
GROUP BY e.event_id, e.title, e.start_time
HAVING savers_without_ticket > 0
ORDER BY savers_without_ticket DESC, e.start_time, e.event_id
LIMIT 20 OFFSET 0;

-- Organizer page (FR-17): public profile of an approved, active organizer with the
-- active follower count and the upcoming published events. Not a planned complex query;
-- it backs /social/organizers/<id>.
SELECT op.user_id, op.organization_name, op.description, op.website,
       (SELECT COUNT(*) FROM follows f JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
        WHERE f.organizer_id = op.user_id) AS followers,
       (SELECT COUNT(*) FROM events e WHERE e.organizer_id = op.user_id
        AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events
FROM organizer_profiles op
JOIN users owner ON owner.user_id = op.user_id
WHERE op.user_id = @org_id AND op.status = 'approved' AND owner.is_active = TRUE;
