-- Milestone 2 planning examples, MySQL 8.4 / mysql-connector-python.
-- Bind every %s through the driver, not string interpolation.
-- Read queries only; this file is not a standalone mysql CLI seed script.

-- Q-S1: upcoming feed from followed organizers (FR-17, FR-19).
-- Parameters: authenticated user ID, page size, offset.
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, op.organization_name
FROM follows f
JOIN organizer_profiles op ON op.user_id = f.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN events e ON e.organizer_id = f.organizer_id
JOIN venues v ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE f.user_id = %s AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.status = 'published' AND e.start_time > NOW()
ORDER BY e.start_time, e.event_id
LIMIT %s OFFSET %s;

-- Q-S2: user's saved events, including cancelled/past events (FR-18).
-- Drafts and events of unavailable organizers remain stored but are hidden.
-- Parameters: authenticated user ID, page size, offset.
SELECT e.event_id, e.title, e.start_time, e.status, f.created_at AS saved_at,
       v.name AS venue, v.city, op.organization_name
FROM favorites f
JOIN events e ON e.event_id = f.event_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN venues v ON v.venue_id = e.venue_id
WHERE f.user_id = %s AND e.status IN ('published', 'cancelled')
  AND op.status = 'approved' AND owner.is_active = TRUE
ORDER BY f.created_at DESC, e.event_id DESC
LIMIT %s OFFSET %s;

-- Q-S3: category recommendations from favorites (proposed FR-19 refinement).
-- Parameters: authenticated user ID three times, page size, offset.
-- One row per event: EXISTS avoids multiplying rows by matching favorites.
SELECT e.event_id, e.title, e.start_time, c.name AS category
FROM events e
JOIN event_categories c ON c.category_id = e.category_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE e.status = 'published' AND e.start_time > NOW()
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND EXISTS (
      SELECT 1 FROM favorites f
      JOIN events saved ON saved.event_id = f.event_id
      WHERE f.user_id = %s AND saved.category_id = e.category_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM favorites f WHERE f.user_id = %s AND f.event_id = e.event_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM follows f WHERE f.user_id = %s AND f.organizer_id = e.organizer_id
  )
ORDER BY e.start_time, e.event_id
LIMIT %s OFFSET %s;

-- Q-S4: organizer sales by event and ticket type, including zero sales (FR-20).
-- Parameter: authenticated organizer ID. Role/active-account checks precede SQL.
-- Do not join follows/favorites here: doing so would multiply ticket rows.
SELECT e.event_id, e.title, e.status, tt.ticket_type_id, tt.name AS ticket_type,
       tt.quota, COUNT(o.order_id) AS tickets_sold,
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
WHERE e.organizer_id = %s
GROUP BY e.event_id, e.title, e.status, tt.ticket_type_id, tt.name, tt.quota
ORDER BY e.event_id, tt.ticket_type_id;

-- Q-S5: interest by event without multiplying followers by favorites (FR-20).
-- Parameters: authenticated organizer ID twice.
SELECT e.event_id, e.title, e.status,
       (SELECT COUNT(*) FROM favorites fav
        JOIN users u ON u.user_id = fav.user_id AND u.is_active = TRUE
        WHERE fav.event_id = e.event_id) AS active_user_favorites,
       (SELECT COUNT(*) FROM follows f
        JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
        WHERE f.organizer_id = %s) AS active_user_followers
FROM events e
WHERE e.organizer_id = %s
ORDER BY e.event_id;

-- Q-S6: upcoming events with no retained sales (FR-20).
-- Parameters: authenticated organizer ID, page size, offset.
SELECT e.event_id, e.title, e.start_time
FROM events e
WHERE e.organizer_id = %s AND e.status = 'published' AND e.start_time > NOW()
  AND NOT EXISTS (
      SELECT 1 FROM ticket_types tt
      JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
      JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
      WHERE tt.event_id = e.event_id
  )
ORDER BY e.start_time, e.event_id
LIMIT %s OFFSET %s;
