-- Events module: complex queries Q-10 to Q-15 of the team report (owner: Mustafa Kerem Erten)
-- In the application every @variable below is a %s parameter bound by the driver;
-- here they are user variables so the file runs in the MySQL client:
--   mysql -u root -p data_menders < sql/events_queries.sql

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

SET @organizer  = 3;
SET @event_id   = 11;
SET @date_from  = '2026-12-01';
SET @date_to    = '2027-07-01';
SET @category   = 1;
SET @city       = 'İstanbul';
SET @max_price  = 300;
SET @keyword    = 'rock';
SET @last_start = '2026-12-12 20:00:00';   -- last row of the previous page
SET @last_id    = 11;
SET @min_events = 2;

-- Q-10: event search with filters and paging (FR-12, NFR-05)
-- JOIN, derived table with MIN(price), FULLTEXT MATCH (uses ft_events_text, no LIKE '%...%').
-- The application adds only the filters the user chose: every condition below is a plain AND,
-- and MATCH is added only when a keyword was typed, so MySQL can use the indexes.
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, p.min_price
FROM events e
JOIN venues v           ON v.venue_id    = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
LEFT JOIN (SELECT event_id, MIN(price) AS min_price
           FROM ticket_types GROUP BY event_id) p ON p.event_id = e.event_id
WHERE e.status = 'published'
  AND e.start_time >= @date_from
  AND e.start_time < @date_to
  AND e.category_id = @category
  AND v.city = @city
  AND p.min_price <= @max_price
  AND MATCH(e.title, e.description) AGAINST (@keyword IN NATURAL LANGUAGE MODE)
ORDER BY e.start_time, e.event_id
LIMIT 20;

-- Q-10, next page: keyset paging. Instead of OFFSET (which reads and drops all earlier rows),
-- continue after the last row of the previous page. The first page is Q-10 above.
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, p.min_price
FROM events e
JOIN venues v           ON v.venue_id    = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
LEFT JOIN (SELECT event_id, MIN(price) AS min_price
           FROM ticket_types GROUP BY event_id) p ON p.event_id = e.event_id
WHERE e.status = 'published'
  AND e.start_time >= @date_from
  AND (e.start_time, e.event_id) > (@last_start, @last_id)
ORDER BY e.start_time, e.event_id
LIMIT 20;

-- Q-11: ticket types of an event with remaining seats and sales state (FR-12)
-- LEFT JOIN with the paid condition, COUNT, GROUP BY, CASE.
SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota,
       tt.quota - COUNT(o.order_id) AS remaining,
       CASE WHEN NOW() < tt.sales_start THEN 'not_started'
            WHEN NOW() > tt.sales_end   THEN 'closed'
            WHEN tt.quota - COUNT(o.order_id) <= 0 THEN 'sold_out'
            ELSE 'on_sale' END AS sale_state
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = @event_id
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end
ORDER BY tt.price;

-- Q-12: organizer's events with sales and "can be deleted" (FR-09, FR-10)
-- LEFT JOINs over four tables, COUNT(DISTINCT), SUM, GROUP BY.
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
LIMIT 20;

-- Q-13: organizer's published events in the next 7 days without a paid ticket (FR-20)
-- Nested NOT EXISTS subquery.
SELECT e.event_id, e.title, e.start_time
FROM events e
WHERE e.organizer_id = @organizer AND e.status = 'published'
  AND e.start_time BETWEEN NOW() AND NOW() + INTERVAL 7 DAY
  AND NOT EXISTS (SELECT 1
                  FROM ticket_types tt
                  JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                  JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
                  WHERE tt.event_id = e.event_id);

-- Q-14: ticket types priced above the average of their category (FR-11)
-- Correlated subquery with AVG.
SELECT e.title, tt.name, tt.price
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE tt.price > (SELECT AVG(tt2.price)
                  FROM ticket_types tt2
                  JOIN events e2 ON e2.event_id = tt2.event_id
                  WHERE e2.category_id = e.category_id);

-- Q-15: city and category pairs with the most upcoming events (FR-12)
-- JOIN, GROUP BY, HAVING, ORDER BY.
SELECT v.city, c.name AS category, COUNT(*) AS upcoming_events
FROM events e
JOIN venues v           ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE e.status = 'published' AND e.start_time > NOW()
GROUP BY v.city, c.name
HAVING COUNT(*) >= @min_events
ORDER BY upcoming_events DESC;
