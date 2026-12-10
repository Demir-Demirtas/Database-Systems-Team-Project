-- Ticketing module: CRUD on orders and tickets (Salih Yiğit Dönmez)
-- FR-13 to FR-16, NFR-07, NFR-08. The app passes the values as %s parameters;
-- here they are variables so the file can be run directly:
--   mysql -u root -p data_menders < sql/orders_crud.sql
-- Run after schema.sql and data.sql. The demo orders are deleted at the end,
-- so the sample data stays the same.

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

SET @buyer = 2;               -- an active attendee (organizers and admins may also buy)
SET @pay   = 'credit_card';

-- Find a ticket type that can be bought now: published event that starts in
-- more than 3 hours (so check-in is not open yet), sales period open, at least
-- 3 seats left (the demo buys 2 + 1).
SET @tt = NULL;
SELECT tt.ticket_type_id, tt.event_id, e.organizer_id
INTO @tt, @event_id, @organizer
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE e.status = 'published' AND e.start_time > NOW() + INTERVAL 3 HOUR
  AND NOW() BETWEEN tt.sales_start AND tt.sales_end
  AND tt.quota - (SELECT COUNT(*) FROM tickets t
                  JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                  WHERE t.ticket_type_id = tt.ticket_type_id) >= 3
ORDER BY tt.ticket_type_id
LIMIT 1;

-- A second type of the same event (for an order with two types) and a type of
-- another event (to show that one order cannot mix events).
SET @tt2 = (SELECT tt.ticket_type_id FROM ticket_types tt
            WHERE tt.event_id = @event_id AND tt.ticket_type_id <> @tt
              AND NOW() BETWEEN tt.sales_start AND tt.sales_end
              AND tt.quota - (SELECT COUNT(*) FROM tickets t
                              JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                              WHERE t.ticket_type_id = tt.ticket_type_id) >= 1
            ORDER BY tt.ticket_type_id LIMIT 1);
SET @tt_other = (SELECT tt.ticket_type_id FROM ticket_types tt
                 JOIN events e ON e.event_id = tt.event_id
                 WHERE tt.event_id <> @event_id AND e.status = 'published' AND e.start_time > NOW()
                   AND NOW() BETWEEN tt.sales_start AND tt.sales_end
                 ORDER BY tt.ticket_type_id LIMIT 1);
SELECT @tt AS ticket_type_id, @tt2 AS second_type, @tt_other AS other_event_type,
       @event_id AS event_id, @organizer AS organizer_id;

-- Remaining seats before buying
SELECT tt.ticket_type_id, tt.name, tt.quota, tt.quota - COUNT(o.order_id) AS remaining
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.ticket_type_id = @tt
GROUP BY tt.ticket_type_id, tt.name, tt.quota;

-- ---------------------------------------------------------------------
-- C  Buy 2 tickets (FR-13, NFR-07, NFR-08)
-- ---------------------------------------------------------------------
-- Everything happens in one transaction. FOR UPDATE locks the ticket type,
-- so if two people buy at the same time the second one waits and then sees
-- the updated count. This is how we avoid selling more than the quota.
-- The purchase is accepted only if:
--   the buyer's account is active (attendees, organizers and admins can buy)
--   and the buyer is not the organizer of the event, 1 to 10 tickets are
--   asked for, the event is published and has not started, its organizer is
--   still approved and active, the sales period is open, there are enough
--   seats, the buyer will not have more than 10 tickets for the event (in
--   all their paid orders), and 'free' is used only when the total is 0.
-- The buyer's own row is locked too, so two purchases of the same person
-- (a double click) run one after the other and the second sees the first.
-- In the app the codes are random (Python secrets); here they are fixed.
SET @qty = 2;
START TRANSACTION;
SELECT user_id FROM users WHERE user_id = @buyer FOR UPDATE;
SELECT ticket_type_id FROM ticket_types WHERE ticket_type_id = @tt FOR UPDATE;

SET @ok = (SELECT e.status = 'published' AND e.start_time > NOW()
              AND NOW() BETWEEN tt.sales_start AND tt.sales_end
              AND op.status = 'approved' AND org.is_active = TRUE AND e.organizer_id <> @buyer
              AND tt.quota - (SELECT COUNT(*) FROM tickets t
                              JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                              WHERE t.ticket_type_id = tt.ticket_type_id) >= @qty
              AND (SELECT COUNT(*) FROM tickets t
                   JOIN orders o         ON o.order_id = t.order_id AND o.status = 'paid'
                   JOIN ticket_types tt2 ON tt2.ticket_type_id = t.ticket_type_id
                   WHERE o.user_id = @buyer AND tt2.event_id = tt.event_id) + @qty <= 10
              AND (@pay = 'free') = (tt.price = 0)
           FROM ticket_types tt
           JOIN events e              ON e.event_id = tt.event_id
           JOIN organizer_profiles op ON op.user_id = e.organizer_id
           JOIN users org             ON org.user_id = e.organizer_id
           WHERE tt.ticket_type_id = @tt)
      AND @qty BETWEEN 1 AND 10
      AND (SELECT is_active = TRUE FROM users WHERE user_id = @buyer);

INSERT INTO orders (user_id, payment_method)
SELECT @buyer, @pay FROM DUAL WHERE @ok = 1;
SET @order_a = IF(ROW_COUNT() = 1, LAST_INSERT_ID(), NULL);

INSERT INTO tickets (order_id, ticket_type_id, ticket_code)
SELECT @order_a, @tt, c.code
FROM (SELECT 'DEMQCRUDAAA2' AS code UNION ALL SELECT 'DEMQCRUDAAA3') c
WHERE @order_a IS NOT NULL;
COMMIT;

-- Remaining seats after buying (2 less)
SELECT tt.ticket_type_id, tt.name, tt.quota, tt.quota - COUNT(o.order_id) AS remaining
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.ticket_type_id = @tt
GROUP BY tt.ticket_type_id, tt.name, tt.quota;

-- ---------------------------------------------------------------------
-- R  My orders and the ticket codes of one order (FR-14)
-- ---------------------------------------------------------------------
SELECT o.order_id, o.created_at, o.status, e.title, e.start_time,
       COUNT(*) AS ticket_count, SUM(tt.price) AS total_amount,
       CASE WHEN e.start_time > NOW() THEN 'upcoming' ELSE 'past' END AS period
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
WHERE o.user_id = @buyer
GROUP BY o.order_id, o.created_at, o.status, e.title, e.start_time
ORDER BY e.start_time DESC, o.order_id DESC;

-- Order detail; user_id check so nobody can see someone else's tickets (NFR-02)
SELECT t.ticket_id, t.ticket_code, tt.name AS ticket_type, tt.price, t.checked_in_at
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE o.order_id = @order_a AND o.user_id = @buyer
ORDER BY t.ticket_id;

-- ---------------------------------------------------------------------
-- U  Cancel the order (FR-15)
-- ---------------------------------------------------------------------
-- Cancelling only changes the status, the order is not deleted.
-- Allowed if the order is the user's own, still paid, the event has not
-- started and no ticket is checked in. 0 rows means it was refused.
UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = NOW()
WHERE o.order_id = @order_a AND o.user_id = @buyer AND o.status = 'paid'
  AND NOT EXISTS (SELECT 1
                  FROM tickets t
                  JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                  JOIN events e        ON e.event_id = tt.event_id
                  WHERE t.order_id = o.order_id
                    AND (e.start_time <= NOW() OR t.checked_in_at IS NOT NULL));
SELECT ROW_COUNT() AS cancelled_rows;

-- The seats are back, because cancelled orders are not counted
SELECT tt.ticket_type_id, tt.name, tt.quota, tt.quota - COUNT(o.order_id) AS remaining
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.ticket_type_id = @tt
GROUP BY tt.ticket_type_id, tt.name, tt.quota;

-- ---------------------------------------------------------------------
-- C  One order with two ticket types of the same event (FR-13)
-- ---------------------------------------------------------------------
-- 1 ticket of each type. Both types are locked in id order, so two buyers
-- always lock in the same order and cannot block each other (no deadlock).
-- Every type must exist and belong to this event (one order = one event),
-- and every type must pass the same checks as above.
START TRANSACTION;
SELECT user_id FROM users WHERE user_id = @buyer FOR UPDATE;
SELECT ticket_type_id FROM ticket_types
WHERE ticket_type_id IN (@tt, @tt2) ORDER BY ticket_type_id FOR UPDATE;

SET @ok = (SELECT COUNT(*) = 1 + (@tt2 IS NOT NULL)
              AND MIN(tt.event_id = @event_id
                      AND e.status = 'published' AND e.start_time > NOW()
                      AND NOW() BETWEEN tt.sales_start AND tt.sales_end
                      AND op.status = 'approved' AND org.is_active = TRUE AND e.organizer_id <> @buyer
                      AND tt.quota - (SELECT COUNT(*) FROM tickets t
                                      JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                                      WHERE t.ticket_type_id = tt.ticket_type_id) >= 1)
              AND (@pay = 'free') = (SUM(tt.price) = 0)
           FROM ticket_types tt
           JOIN events e              ON e.event_id = tt.event_id
           JOIN organizer_profiles op ON op.user_id = e.organizer_id
           JOIN users org             ON org.user_id = e.organizer_id
           WHERE tt.ticket_type_id IN (@tt, @tt2))
      AND (SELECT COUNT(*) FROM tickets t
           JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
           JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
           WHERE o.user_id = @buyer AND tt.event_id = @event_id) + 2 <= 10
      AND (SELECT is_active = TRUE FROM users WHERE user_id = @buyer);

INSERT INTO orders (user_id, payment_method)
SELECT @buyer, @pay FROM DUAL WHERE @ok = 1;
SET @order_b = IF(ROW_COUNT() = 1, LAST_INSERT_ID(), NULL);

INSERT INTO tickets (order_id, ticket_type_id, ticket_code)
SELECT @order_b, r.type_id, r.code
FROM (SELECT @tt AS type_id, 'DEMQCRUDAAA4' AS code UNION ALL SELECT @tt2, 'DEMQCRUDAAA5') r
WHERE @order_b IS NOT NULL AND r.type_id IS NOT NULL;
COMMIT;

SELECT t.ticket_code, tt.name AS ticket_type, tt.price
FROM tickets t JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE t.order_id = @order_b ORDER BY t.ticket_id;

-- ---------------------------------------------------------------------
-- C  The same order with a type of another event is refused
-- ---------------------------------------------------------------------
-- Same check as above with @tt_other instead of @tt2. The type is on sale,
-- but it belongs to another event, so @ok is 0 and nothing is inserted.
START TRANSACTION;
SELECT ticket_type_id FROM ticket_types
WHERE ticket_type_id IN (@tt, @tt_other) ORDER BY ticket_type_id FOR UPDATE;

SET @ok = (SELECT COUNT(*) = 2
              AND MIN(tt.event_id = @event_id
                      AND e.status = 'published' AND e.start_time > NOW()
                      AND NOW() BETWEEN tt.sales_start AND tt.sales_end
                      AND op.status = 'approved' AND org.is_active = TRUE AND e.organizer_id <> @buyer
                      AND tt.quota - (SELECT COUNT(*) FROM tickets t
                                      JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                                      WHERE t.ticket_type_id = tt.ticket_type_id) >= 1)
              AND (@pay = 'free') = (SUM(tt.price) = 0)
           FROM ticket_types tt
           JOIN events e              ON e.event_id = tt.event_id
           JOIN organizer_profiles op ON op.user_id = e.organizer_id
           JOIN users org             ON org.user_id = e.organizer_id
           WHERE tt.ticket_type_id IN (@tt, @tt_other))
      AND (SELECT is_active = TRUE FROM users WHERE user_id = @buyer);

INSERT INTO orders (user_id, payment_method)
SELECT @buyer, @pay FROM DUAL WHERE @ok = 1;
SET @order_c = IF(ROW_COUNT() = 1, LAST_INSERT_ID(), NULL);
COMMIT;
SELECT @ok AS checks_passed, @order_c IS NULL AS mixed_event_order_refused;

-- ---------------------------------------------------------------------
-- C  An organizer cannot buy tickets for their own event
-- ---------------------------------------------------------------------
-- Same check as the first purchase, with the event's organizer as buyer.
-- The account is active and the type is on sale, but e.organizer_id is the
-- buyer, so nothing is inserted. (They can buy for other organizers' events.)
SET @qty = 1, @buyer = @organizer;
START TRANSACTION;
SELECT ticket_type_id FROM ticket_types WHERE ticket_type_id = @tt FOR UPDATE;

SET @ok = (SELECT e.status = 'published' AND e.start_time > NOW()
              AND NOW() BETWEEN tt.sales_start AND tt.sales_end
              AND op.status = 'approved' AND org.is_active = TRUE AND e.organizer_id <> @buyer
              AND tt.quota - (SELECT COUNT(*) FROM tickets t
                              JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                              WHERE t.ticket_type_id = tt.ticket_type_id) >= @qty
              AND (@pay = 'free') = (tt.price = 0)
           FROM ticket_types tt
           JOIN events e              ON e.event_id = tt.event_id
           JOIN organizer_profiles op ON op.user_id = e.organizer_id
           JOIN users org             ON org.user_id = e.organizer_id
           WHERE tt.ticket_type_id = @tt)
      AND @qty BETWEEN 1 AND 10
      AND (SELECT is_active = TRUE FROM users WHERE user_id = @buyer);

INSERT INTO orders (user_id, payment_method)
SELECT @buyer, @pay FROM DUAL WHERE @ok = 1;
SET @order_d = IF(ROW_COUNT() = 1, LAST_INSERT_ID(), NULL);
COMMIT;
SELECT @ok AS checks_passed, @order_d IS NULL AS own_event_order_refused;
SET @buyer = 2;

-- ---------------------------------------------------------------------
-- U  Check in a ticket at the entrance (FR-16, NFR-08)
-- ---------------------------------------------------------------------
-- A single UPDATE that only works if:
--   the ticket belongs to this event and the event belongs to the organizer
--   who scans it, the order is paid, the ticket was not used before, and
--   check-in is open (from 3 hours before the start until the end).
-- If the same ticket is scanned twice at the same time, only one scan can
-- succeed. In the app the scan time is NOW(); the demo event has not started
-- yet, so it scans once now (refused) and then at one hour before the start.
SET @code = 'DEMQCRUDAAA4';
SET @other_organizer = (SELECT user_id FROM organizer_profiles
                        WHERE status = 'approved' AND user_id <> @organizer
                        ORDER BY user_id LIMIT 1);

SET @scanner = @organizer, @scan_time = NOW();
UPDATE tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
SET t.checked_in_at = @scan_time
WHERE t.ticket_code = @code AND tt.event_id = @event_id AND e.organizer_id = @scanner
  AND o.status = 'paid' AND t.checked_in_at IS NULL
  AND @scan_time BETWEEN e.start_time - INTERVAL 3 HOUR AND e.end_time;
SELECT ROW_COUNT() AS scan_before_check_in_opens;

-- Another organizer scans the ticket at a valid time: 0 rows
SET @scanner = @other_organizer,
    @scan_time = (SELECT start_time - INTERVAL 1 HOUR FROM events WHERE event_id = @event_id);
UPDATE tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
SET t.checked_in_at = @scan_time
WHERE t.ticket_code = @code AND tt.event_id = @event_id AND e.organizer_id = @scanner
  AND o.status = 'paid' AND t.checked_in_at IS NULL
  AND @scan_time BETWEEN e.start_time - INTERVAL 3 HOUR AND e.end_time;
SELECT ROW_COUNT() AS scan_by_other_organizer;

-- The event's own organizer at the same time: 1 row
SET @scanner = @organizer;
UPDATE tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
SET t.checked_in_at = @scan_time
WHERE t.ticket_code = @code AND tt.event_id = @event_id AND e.organizer_id = @scanner
  AND o.status = 'paid' AND t.checked_in_at IS NULL
  AND @scan_time BETWEEN e.start_time - INTERVAL 3 HOUR AND e.end_time;
SELECT ROW_COUNT() AS first_scan;

-- Scanning the same ticket again changes 0 rows, so it is rejected
UPDATE tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
SET t.checked_in_at = @scan_time
WHERE t.ticket_code = @code AND tt.event_id = @event_id AND e.organizer_id = @scanner
  AND o.status = 'paid' AND t.checked_in_at IS NULL
  AND @scan_time BETWEEN e.start_time - INTERVAL 3 HOUR AND e.end_time;
SELECT ROW_COUNT() AS second_scan;

-- Reason shown to the organizer when a scan fails (checked now, as in the app).
-- It only finds tickets of the scanning organizer's own event, so another
-- organizer learns nothing about them. Shown for both organizers:
--   DEMQCRUDAAA4 used, DEMQCRUDAAA5 valid but check-in not open yet,
--   DEMQCRUDAAA2 from the cancelled order, ZZZZZZZZZZZZ does not exist.
SELECT s.organizer_id, c.code,
       COALESCE((SELECT CASE WHEN o.status = 'cancelled'     THEN 'order cancelled'
                             WHEN t.checked_in_at IS NOT NULL THEN CONCAT('already used at ', t.checked_in_at)
                             WHEN NOW() NOT BETWEEN e.start_time - INTERVAL 3 HOUR AND e.end_time
                                                              THEN 'check-in is not open'
                             ELSE 'valid' END
                 FROM tickets t
                 JOIN orders o        ON o.order_id = t.order_id
                 JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                 JOIN events e        ON e.event_id = tt.event_id
                 WHERE t.ticket_code = c.code AND tt.event_id = @event_id
                   AND e.organizer_id = s.organizer_id),
                'unknown code for this event') AS result
FROM (SELECT @organizer AS organizer_id UNION ALL SELECT @other_organizer) s
CROSS JOIN (SELECT 'DEMQCRUDAAA4' AS code UNION ALL SELECT 'DEMQCRUDAAA5'
            UNION ALL SELECT 'DEMQCRUDAAA2' UNION ALL SELECT 'ZZZZZZZZZZZZ') c;

-- An order with a checked-in ticket cannot be cancelled (0 rows)
UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = NOW()
WHERE o.order_id = @order_b AND o.user_id = @buyer AND o.status = 'paid'
  AND NOT EXISTS (SELECT 1
                  FROM tickets t
                  JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                  JOIN events e        ON e.event_id = tt.event_id
                  WHERE t.order_id = o.order_id
                    AND (e.start_time <= NOW() OR t.checked_in_at IS NOT NULL));
SELECT ROW_COUNT() AS cancel_after_check_in;

-- ---------------------------------------------------------------------
-- D  Delete the demo orders (cleanup)
-- ---------------------------------------------------------------------
-- The app itself never deletes orders, it cancels them. These DELETEs only
-- clean up the demo. tickets.order_id is ON DELETE RESTRICT, so an order that
-- still has tickets cannot be deleted (error 1451): the tickets go first.
DELETE FROM tickets WHERE order_id IN (@order_a, @order_b, @order_c, @order_d);
DELETE FROM orders  WHERE order_id IN (@order_a, @order_b, @order_c, @order_d);

SELECT (SELECT COUNT(*) FROM orders  WHERE order_id IN (@order_a, @order_b, @order_c, @order_d)) AS orders_left,
       (SELECT COUNT(*) FROM tickets WHERE order_id IN (@order_a, @order_b, @order_c, @order_d)) AS tickets_left;
