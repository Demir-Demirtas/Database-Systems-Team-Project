-- Events module: complex queries Q-10 to Q-15 of the team report (owner: Mustafa Kerem Erten).
-- MySQL 8.4 / mysql-connector-python: bind every %s through the driver. Read-only; not a CLI script.

-- Q-10: event search with filters and paging (FR-12, NFR-05).
-- Optional filters are "(%s IS NULL OR ...)" so every value stays a parameter.
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, p.min_price
FROM events e
JOIN venues v           ON v.venue_id    = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
LEFT JOIN (SELECT event_id, MIN(price) AS min_price
           FROM ticket_types GROUP BY event_id) p ON p.event_id = e.event_id
WHERE e.status = 'published'
  AND e.start_time >= %s
  AND (%s IS NULL OR e.start_time < %s)
  AND (%s IS NULL OR e.category_id = %s)
  AND (%s IS NULL OR v.city = %s)
  AND (%s IS NULL OR p.min_price <= %s)
  AND (%s IS NULL OR MATCH(e.title, e.description) AGAINST (%s IN NATURAL LANGUAGE MODE))
ORDER BY e.start_time
LIMIT 20 OFFSET %s;

-- Q-11: ticket types of an event with remaining seats and sales state (FR-12).
SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota,
       tt.quota - COUNT(o.order_id) AS remaining,
       CASE WHEN NOW() < tt.sales_start THEN 'not_started'
            WHEN NOW() > tt.sales_end   THEN 'closed'
            WHEN tt.quota - COUNT(o.order_id) <= 0 THEN 'sold_out'
            ELSE 'on_sale' END AS sale_state
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = %s
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end
ORDER BY tt.price;

-- Q-12: organizer's events with sales and "can be deleted" (FR-09, FR-10).
SELECT e.event_id, e.title, e.start_time, e.status,
       COUNT(DISTINCT tt.ticket_type_id) AS type_count,
       COUNT(o.order_id) AS tickets_sold,
       COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price END), 0) AS revenue,
       (COUNT(t.ticket_id) = 0) AS deletable
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
WHERE e.organizer_id = %s
GROUP BY e.event_id, e.title, e.start_time, e.status
ORDER BY e.start_time DESC
LIMIT %s OFFSET %s;

-- Q-13: organizer's published events in the next 7 days without a paid ticket (FR-20).
SELECT e.event_id, e.title, e.start_time
FROM events e
WHERE e.organizer_id = %s AND e.status = 'published'
  AND e.start_time BETWEEN NOW() AND NOW() + INTERVAL 7 DAY
  AND NOT EXISTS (SELECT 1
                  FROM ticket_types tt
                  JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                  JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
                  WHERE tt.event_id = e.event_id);

-- Q-14: ticket types priced above the average of their category (FR-11).
SELECT e.title, tt.name, tt.price
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE tt.price > (SELECT AVG(tt2.price)
                  FROM ticket_types tt2
                  JOIN events e2 ON e2.event_id = tt2.event_id
                  WHERE e2.category_id = e.category_id);

-- Q-15: city and category pairs with the most upcoming events (FR-12).
SELECT v.city, c.name AS category, COUNT(*) AS upcoming_events
FROM events e
JOIN venues v           ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE e.status = 'published' AND e.start_time > NOW()
GROUP BY v.city, c.name
HAVING COUNT(*) >= %s
ORDER BY upcoming_events DESC;
