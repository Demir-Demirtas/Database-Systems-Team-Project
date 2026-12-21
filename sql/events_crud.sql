-- Events module: CRUD on events and ticket_types (FR-09 to FR-12), owner: Mustafa Kerem Erten.
-- Run after schema.sql and data.sql:  mysql -u root -p data_menders < sql/events_crud.sql
-- In the application the values below are bound as parameters; here they are user variables.
-- The demo event is deleted at the end.

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- C  Create an event as a draft (FR-09)
-- Every new ID below is kept only if a row was really inserted: after a refused INSERT ... SELECT,
-- LAST_INSERT_ID() still holds an older ID, which would point at an unrelated row.
-- ROW_COUNT() is read right after each INSERT (a comment line in between would reset it).
SET @organizer = 3;      -- the logged-in organizer
INSERT INTO events (organizer_id, venue_id, category_id, title, description, start_time, end_time)
SELECT @organizer, v.venue_id, c.category_id, 'CRUD Demo Concert',
       'Demo event created by sql/events_crud.sql.',
       '2027-11-06 20:00:00', '2027-11-06 23:00:00'
FROM venues v, event_categories c
WHERE v.venue_id = 1 AND v.is_active = TRUE            -- active venue and category only
  AND c.category_id = 1 AND c.is_active = TRUE
  AND NOT EXISTS (SELECT 1 FROM events o                 -- no other event at the venue at that time
                  WHERE o.venue_id = v.venue_id AND o.status <> 'cancelled'
                    AND o.start_time < '2027-11-06 23:00:00' AND o.end_time > '2027-11-06 20:00:00');
SET @rows = ROW_COUNT();
SET @eid = IF(@rows = 1, LAST_INSERT_ID(), NULL);

-- C  Add ticket types (FR-11)
-- Inserted only for an own, upcoming, not cancelled event; the sales period must end by the event
-- start and the event's total quota must stay within the venue's capacity on the event's date
-- (latest venue_capacities row with valid_from <= start_time; 0 rows = refused).
-- The venue row is locked first (same order as venue management: venue, then event, then types),
-- so a capacity change and a new ticket type cannot pass their checks at the same time.
SET @tt_name = 'Standard', @tt_price = 200.00, @tt_quota = 40;
SET @sales_start = '2027-09-20 00:00:00', @sales_end = '2027-11-06 20:00:00';
START TRANSACTION;
SELECT venue_id INTO @venue FROM events WHERE event_id = @eid;
SELECT venue_id INTO @locked FROM venues WHERE venue_id = @venue FOR UPDATE;
INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
SELECT e.event_id, @tt_name, @tt_price, @tt_quota, @sales_start, @sales_end
FROM events e
WHERE e.event_id = @eid AND e.organizer_id = @organizer
  AND e.status IN ('draft', 'published') AND e.start_time > NOW()
  AND @sales_end <= e.start_time
  AND (SELECT COALESCE(SUM(tt.quota), 0) FROM ticket_types tt WHERE tt.event_id = e.event_id)
      + @tt_quota <= (SELECT vc.capacity FROM venue_capacities vc
         WHERE vc.venue_id = e.venue_id AND vc.valid_from <= e.start_time
         ORDER BY vc.valid_from DESC LIMIT 1);
SET @rows = ROW_COUNT();
SET @tt_id = IF(@rows = 1, LAST_INSERT_ID(), NULL);
COMMIT;
SELECT @rows AS ticket_type_rows_inserted;

SET @tt_name = 'Student', @tt_price = 120.00, @tt_quota = 20;
START TRANSACTION;
SELECT venue_id INTO @venue FROM events WHERE event_id = @eid;
SELECT venue_id INTO @locked FROM venues WHERE venue_id = @venue FOR UPDATE;
INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
SELECT e.event_id, @tt_name, @tt_price, @tt_quota, @sales_start, @sales_end
FROM events e
WHERE e.event_id = @eid AND e.organizer_id = @organizer
  AND e.status IN ('draft', 'published') AND e.start_time > NOW()
  AND @sales_end <= e.start_time
  AND (SELECT COALESCE(SUM(tt.quota), 0) FROM ticket_types tt WHERE tt.event_id = e.event_id)
      + @tt_quota <= (SELECT vc.capacity FROM venue_capacities vc
         WHERE vc.venue_id = e.venue_id AND vc.valid_from <= e.start_time
         ORDER BY vc.valid_from DESC LIMIT 1);
SET @rows = ROW_COUNT();
SET @tt_id2 = IF(@rows = 1, LAST_INSERT_ID(), NULL);
COMMIT;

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
LIMIT 5;

-- U  Edit the event (FR-09): only own events that are not cancelled
UPDATE events
SET title = 'CRUD Demo Concert (renamed)', description = 'Edited by sql/events_crud.sql.'
WHERE event_id = @eid AND organizer_id = @organizer AND status IN ('draft', 'published');
SELECT ROW_COUNT() AS event_rows_updated;               -- 0 = not the owner or cancelled

-- U  Edit a ticket type (FR-11): only while no ticket of the type has been sold
-- The capacity on the event's date is checked again with the new quota (the other types of the
-- event + this one), with the venue row locked first.
SET @new_quota = 30;
START TRANSACTION;
SELECT venue_id INTO @venue FROM events WHERE event_id = @eid;
SELECT venue_id INTO @locked FROM venues WHERE venue_id = @venue FOR UPDATE;
UPDATE ticket_types tt
JOIN events e ON e.event_id = tt.event_id
JOIN (SELECT event_id, SUM(quota) AS total_quota FROM ticket_types GROUP BY event_id) s
     ON s.event_id = tt.event_id
SET tt.price = 220.00, tt.quota = @new_quota
WHERE tt.ticket_type_id = @tt_id AND e.organizer_id = @organizer
  AND e.status IN ('draft', 'published') AND e.start_time > NOW()
  AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.ticket_type_id = tt.ticket_type_id)
  AND s.total_quota - tt.quota + @new_quota <= (SELECT vc.capacity FROM venue_capacities vc
         WHERE vc.venue_id = e.venue_id AND vc.valid_from <= e.start_time
         ORDER BY vc.valid_from DESC LIMIT 1);
COMMIT;

-- U  Publish the draft (FR-09): future draft of an approved, active organizer with at least
--    one ticket type, at an active venue and in an active category
UPDATE events e
SET e.status = 'published'
WHERE e.event_id = @eid AND e.organizer_id = @organizer AND e.status = 'draft'
  AND e.start_time > NOW()
  AND EXISTS (SELECT 1 FROM ticket_types tt WHERE tt.event_id = e.event_id)
  AND EXISTS (SELECT 1 FROM venues v WHERE v.venue_id = e.venue_id AND v.is_active = TRUE)
  AND EXISTS (SELECT 1 FROM event_categories c WHERE c.category_id = e.category_id AND c.is_active = TRUE)
  AND EXISTS (SELECT 1 FROM organizer_profiles op JOIN users u ON u.user_id = op.user_id
              WHERE op.user_id = e.organizer_id AND op.status = 'approved' AND u.is_active = TRUE);

-- R  Search published events: FULLTEXT keyword and maximum price, 20 per page (Q-10, FR-12)
-- The keyword is searched in boolean mode, so 'demo*' also finds longer words. The application
-- cleans it first (search_terms() in app/events/routes.py). Only approved, active organizers.
SET @keyword = 'demo*', @max_price = 300;
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, p.min_price
FROM events e
JOIN venues v              ON v.venue_id    = e.venue_id
JOIN event_categories c    ON c.category_id = e.category_id
JOIN organizer_profiles op ON op.user_id    = e.organizer_id AND op.status = 'approved'
JOIN users u               ON u.user_id     = op.user_id AND u.is_active = TRUE
LEFT JOIN (SELECT event_id, MIN(price) AS min_price
           FROM ticket_types WHERE sales_end > NOW() GROUP BY event_id) p ON p.event_id = e.event_id
WHERE e.status = 'published' AND e.start_time >= NOW()
  AND p.min_price <= @max_price
  AND MATCH(e.title, e.description) AGAINST (@keyword IN BOOLEAN MODE)
ORDER BY e.start_time, e.event_id
LIMIT 20;

-- R  Event page: ticket types with remaining seats and sales state (Q-11, FR-12)
SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota,
       tt.quota - COUNT(o.order_id) AS remaining,
       CASE WHEN e.status = 'cancelled' THEN 'cancelled'
            WHEN e.status = 'draft'     THEN 'not_published'
            WHEN NOW() < tt.sales_start THEN 'not_started'
            WHEN NOW() > tt.sales_end   THEN 'closed'
            WHEN tt.quota - COUNT(o.order_id) <= 0 THEN 'sold_out'
            ELSE 'on_sale' END AS sale_state
FROM ticket_types tt
JOIN events e       ON e.event_id = tt.event_id
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = @eid
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end, e.status
ORDER BY tt.price;

-- D  Remove a ticket type (FR-11): only while no ticket of the type has been sold,
--    and a published event keeps at least one ticket type
DELETE tt FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
JOIN (SELECT event_id, COUNT(*) AS type_count FROM ticket_types GROUP BY event_id) c
     ON c.event_id = tt.event_id
WHERE tt.ticket_type_id = @tt_id2 AND e.organizer_id = @organizer
  AND e.status IN ('draft', 'published') AND e.start_time > NOW()
  AND (e.status = 'draft' OR c.type_count > 1)
  AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.ticket_type_id = tt.ticket_type_id);

-- U  Cancel the event (FR-10): the event and its paid orders in one transaction
-- Only an own, published, upcoming event without any checked-in ticket can be cancelled (check-in
-- opens 3 hours before the start). The orders are cancelled only if that event was cancelled by
-- this organizer; cancelled_at is never earlier than created_at.
START TRANSACTION;
UPDATE events e SET e.status = 'cancelled', e.cancelled_at = NOW()
WHERE e.event_id = @eid AND e.organizer_id = @organizer AND e.status = 'published' AND e.start_time > NOW()
  AND NOT EXISTS (SELECT 1 FROM tickets t JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                  WHERE tt.event_id = e.event_id AND t.checked_in_at IS NOT NULL);
UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = GREATEST(NOW(), o.created_at)
WHERE o.status = 'paid'
  AND EXISTS (SELECT 1 FROM events e
              WHERE e.event_id = @eid AND e.organizer_id = @organizer AND e.status = 'cancelled')
  AND EXISTS (SELECT 1 FROM tickets t
              JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
              WHERE t.order_id = o.order_id AND tt.event_id = @eid);
COMMIT;
SELECT event_id, status, cancelled_at IS NOT NULL AS has_cancel_time FROM events WHERE event_id = @eid;

-- D  Delete the event (FR-10): only when no ticket was sold; ticket types go with it (CASCADE)
DELETE FROM events
WHERE event_id = @eid AND organizer_id = @organizer
  AND NOT EXISTS (SELECT 1 FROM ticket_types tt
                  JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                  WHERE tt.event_id = events.event_id);

-- Sample data unchanged: 30 events, 60 ticket types.
SELECT (SELECT COUNT(*) FROM events) AS events_left,
       (SELECT COUNT(*) FROM ticket_types) AS ticket_types_left;
