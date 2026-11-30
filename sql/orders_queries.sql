-- Ticketing module: complex queries from Milestone 2 (Salih Yiğit Dönmez)
-- Q-T1 to Q-T4 in my design doc, Q-16 to Q-19 in the team report.
-- The app passes the values as %s parameters; here they are variables so the
-- file can be run directly:  mysql -u root -p data_menders < sql/orders_queries.sql
-- Only SELECTs, nothing is changed.

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

SET @user_id       = 11;   -- has one past and one upcoming order
SET @event_id      = 11;   -- Winter Rock Night (upcoming, VIP sold out)
SET @past_event_id = 10;   -- Late Night Laughs (already held, has check-ins)

-- Q-T1 (Q-16): remaining seats per ticket type of an event (FR-12, FR-13)
-- LEFT JOIN keeps types with no sales. Only paid orders are counted,
-- so a cancelled order gives its seats back automatically.
SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota,
       COUNT(o.order_id)              AS sold,
       tt.quota - COUNT(o.order_id)   AS remaining
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = @event_id
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota
ORDER BY tt.price, tt.ticket_type_id;

-- Q-T2 (Q-17): a user's orders, split into upcoming and past (FR-14)
-- The total is calculated from the ticket prices, it is not stored.
SELECT o.order_id, o.created_at, o.status, o.payment_method,
       e.event_id, e.title, e.start_time,
       COUNT(*)       AS ticket_count,
       SUM(tt.price)  AS total_amount,
       CASE WHEN e.start_time > NOW() THEN 'upcoming' ELSE 'past' END AS period
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
WHERE o.user_id = @user_id
GROUP BY o.order_id, o.created_at, o.status, o.payment_method,
         e.event_id, e.title, e.start_time
ORDER BY e.start_time DESC, o.order_id DESC;

-- Q-T3 (Q-18): attendee list of an event (FR-16)
-- Only tickets of paid orders are valid at the entrance.
SELECT u.full_name, u.email, tt.name AS ticket_type,
       t.ticket_id, t.ticket_code, t.checked_in_at
FROM tickets t
JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
JOIN users u         ON u.user_id = o.user_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE tt.event_id = @past_event_id
ORDER BY u.full_name, t.ticket_id;

-- Q-T3 part 2: sold, checked-in and check-in rate per ticket type (FR-16, FR-20)
-- COUNT(checked_in_at) skips NULLs, so it only counts scanned tickets.
SELECT tt.name AS ticket_type,
       COUNT(*)                                          AS sold,
       COUNT(t.checked_in_at)                            AS checked_in,
       ROUND(100 * COUNT(t.checked_in_at) / COUNT(*), 1) AS check_in_rate_pct
FROM tickets t
JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE tt.event_id = @past_event_id
GROUP BY tt.ticket_type_id, tt.name
ORDER BY tt.ticket_type_id;

-- Q-T4 (Q-19): sold-out ticket types of upcoming events (FR-12, FR-13)
-- Correlated subquery: the type is sold out when its paid tickets reach the quota.
SELECT e.event_id, e.title, e.start_time, tt.name AS ticket_type, tt.quota
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE e.status = 'published'
  AND e.start_time > NOW()
  AND tt.quota <= (SELECT COUNT(*)
                   FROM tickets t
                   JOIN orders o ON o.order_id = t.order_id
                   WHERE t.ticket_type_id = tt.ticket_type_id
                     AND o.status = 'paid')
ORDER BY e.start_time, e.event_id;
