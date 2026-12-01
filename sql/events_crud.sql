-- Events module: CRUD on events and ticket_types (FR-09 to FR-12), owner: Mustafa Kerem Erten.
-- Run after schema.sql and data.sql:  mysql -u root -p data_menders < sql/events_crud.sql
-- In the application the values below are bound as parameters; here they are user variables.
-- The demo event is deleted at the end.

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- C  Create an event as a draft (FR-09)
SET @organizer = 3;      -- the logged-in organizer
INSERT INTO events (organizer_id, venue_id, category_id, title, description, start_time, end_time)
SELECT @organizer, v.venue_id, c.category_id, 'CRUD Demo Concert',
       'Demo event created by sql/events_crud.sql.',
       '2027-11-06 20:00:00', '2027-11-06 23:00:00'
FROM venues v, event_categories c
WHERE v.venue_id = 1 AND v.is_active = TRUE            -- active venue and category only
  AND c.category_id = 1 AND c.is_active = TRUE;
SET @eid = LAST_INSERT_ID();

-- C  Add ticket types (FR-11)
-- Inserted only if the event's total quota stays within the venue capacity (0 rows = refused).
SET @tt_name = 'Standard', @tt_price = 200.00, @tt_quota = 40;
INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
SELECT e.event_id, @tt_name, @tt_price, @tt_quota,
       '2027-09-20 00:00:00', '2027-11-06 20:00:00'
FROM events e
JOIN venues v ON v.venue_id = e.venue_id
WHERE e.event_id = @eid AND e.organizer_id = @organizer AND e.status <> 'cancelled'
  AND (SELECT COALESCE(SUM(tt.quota), 0) FROM ticket_types tt WHERE tt.event_id = e.event_id)
      + @tt_quota <= v.capacity;
SELECT ROW_COUNT() AS ticket_type_rows_inserted;
SET @tt_id = LAST_INSERT_ID();

SET @tt_name = 'Student', @tt_price = 120.00, @tt_quota = 20;
INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
SELECT e.event_id, @tt_name, @tt_price, @tt_quota,
       '2027-09-20 00:00:00', '2027-11-06 20:00:00'
FROM events e
JOIN venues v ON v.venue_id = e.venue_id
WHERE e.event_id = @eid AND e.organizer_id = @organizer AND e.status <> 'cancelled'
  AND (SELECT COALESCE(SUM(tt.quota), 0) FROM ticket_types tt WHERE tt.event_id = e.event_id)
      + @tt_quota <= v.capacity;
SET @tt_id2 = LAST_INSERT_ID();

-- R  My events with ticket types, tickets sold and "can be deleted" (Q-12)
SELECT e.event_id, e.title, e.start_time, e.status,
       COUNT(DISTINCT tt.ticket_type_id) AS type_count,
       COUNT(o.order_id) AS tickets_sold,
       COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price END), 0) AS revenue,
       (COUNT(t.ticket_id) = 0) AS deletable
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
WHERE e.organizer_id = @organizer
GROUP BY e.event_id, e.title, e.start_time, e.status
ORDER BY e.start_time DESC
LIMIT 5 OFFSET 0;

-- U  Edit the event (FR-09): only own events that are not cancelled
UPDATE events
SET title = 'CRUD Demo Concert (renamed)', description = 'Edited by sql/events_crud.sql.'
WHERE event_id = @eid AND organizer_id = @organizer AND status IN ('draft', 'published');
SELECT ROW_COUNT() AS event_rows_updated;               -- 0 = not the owner or cancelled

-- U  Edit a ticket type (FR-11): only while no ticket of the type has been sold
UPDATE ticket_types tt
JOIN events e ON e.event_id = tt.event_id
SET tt.price = 220.00
WHERE tt.ticket_type_id = @tt_id AND e.organizer_id = @organizer AND e.status <> 'cancelled'
  AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.ticket_type_id = tt.ticket_type_id);

-- U  Publish the draft (FR-09): future draft of the organizer with at least one ticket type
UPDATE events e
SET e.status = 'published'
WHERE e.event_id = @eid AND e.organizer_id = @organizer AND e.status = 'draft'
  AND e.start_time > NOW()
  AND EXISTS (SELECT 1 FROM ticket_types tt WHERE tt.event_id = e.event_id);

-- R  Search published events: keyword, city, maximum price, 20 per page (Q-10, FR-12)
SET @keyword = 'CRUD Demo', @city = NULL, @max_price = 300;
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, p.min_price
FROM events e
JOIN venues v           ON v.venue_id    = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
LEFT JOIN (SELECT event_id, MIN(price) AS min_price
           FROM ticket_types GROUP BY event_id) p ON p.event_id = e.event_id
WHERE e.status = 'published' AND e.start_time >= NOW()
  AND (@city IS NULL OR v.city = @city)
  AND (@max_price IS NULL OR p.min_price <= @max_price)
  AND (@keyword IS NULL OR e.title LIKE CONCAT('%', @keyword, '%'))
ORDER BY e.start_time
LIMIT 20 OFFSET 0;

-- R  Event page: ticket types with remaining seats and sales state (Q-11, FR-12)
SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota,
       tt.quota - COUNT(o.order_id) AS remaining,
       CASE WHEN NOW() < tt.sales_start THEN 'not_started'
            WHEN NOW() > tt.sales_end   THEN 'closed'
            WHEN tt.quota - COUNT(o.order_id) <= 0 THEN 'sold_out'
            ELSE 'on_sale' END AS sale_state
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = @eid
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end
ORDER BY tt.price;

-- U  Cancel the event (FR-10): the event and its paid orders in one transaction
START TRANSACTION;
UPDATE events SET status = 'cancelled', cancelled_at = NOW()
WHERE event_id = @eid AND organizer_id = @organizer AND status = 'published';
UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = NOW()
WHERE o.status = 'paid'
  AND EXISTS (SELECT 1 FROM tickets t
              JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
              WHERE t.order_id = o.order_id AND tt.event_id = @eid);
COMMIT;
SELECT event_id, status, cancelled_at IS NOT NULL AS has_cancel_time FROM events WHERE event_id = @eid;

-- D  Remove a ticket type (FR-11): only while no ticket of the type has been sold
DELETE tt FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE tt.ticket_type_id = @tt_id2 AND e.organizer_id = @organizer
  AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.ticket_type_id = tt.ticket_type_id);

-- D  Delete the event (FR-10): only when no ticket was sold; ticket types go with it (CASCADE)
DELETE FROM events
WHERE event_id = @eid AND organizer_id = @organizer
  AND NOT EXISTS (SELECT 1 FROM ticket_types tt
                  JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                  WHERE tt.event_id = events.event_id);

-- Sample data unchanged: 30 events, 60 ticket types.
SELECT (SELECT COUNT(*) FROM events) AS events_left,
       (SELECT COUNT(*) FROM ticket_types) AS ticket_types_left;
