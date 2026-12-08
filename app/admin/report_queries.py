"""FR-08 reports, based on sql/venues_queries.sql. End date is exclusive."""

Q06 = """SELECT YEAR(o.created_at) AS sale_year,
       MONTH(o.created_at) AS sale_month,
       c.category_id,
       c.name AS category_name,
       COUNT(t.ticket_id) AS tickets_sold,
       SUM(tt.price) AS total_revenue
FROM orders o
JOIN tickets t ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e ON e.event_id = tt.event_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE o.status = 'paid'
  AND o.created_at >= %s
  AND o.created_at < %s
GROUP BY YEAR(o.created_at), MONTH(o.created_at),
         c.category_id, c.name
ORDER BY sale_year, sale_month, total_revenue DESC"""

Q07 = """SELECT op.user_id AS organizer_id,
       op.organization_name,
       COUNT(e.event_id) AS published_events
FROM organizer_profiles op
JOIN events e ON e.organizer_id = op.user_id
WHERE e.status = 'published'
  AND e.start_time >= %s
  AND e.start_time < %s
GROUP BY op.user_id, op.organization_name
ORDER BY published_events DESC, op.user_id
LIMIT 10"""

Q08 = """WITH EventOccupancy AS (
    SELECT v.venue_id,
           v.name AS venue_name,
           e.event_id,
           COUNT(o.order_id) AS tickets_sold,
           vc.capacity,
           100.0 * COUNT(o.order_id) / vc.capacity AS occupancy_pct
    FROM venues v
    JOIN events e ON e.venue_id = v.venue_id
    LEFT JOIN venue_capacities vc ON vc.venue_id = e.venue_id
      AND vc.valid_from = (
          SELECT MAX(h.valid_from) FROM venue_capacities h
          WHERE h.venue_id = e.venue_id AND h.valid_from <= e.start_time
      )
    LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
    LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
    LEFT JOIN orders o ON o.order_id = t.order_id
                      AND o.status = 'paid'
    WHERE e.status = 'published'
      AND e.start_time >= %s
      AND e.start_time < %s
    GROUP BY v.venue_id, v.name, e.event_id, vc.capacity
)
SELECT venue_id,
       venue_name,
       COUNT(event_id) AS event_count,
       SUM(CASE WHEN capacity IS NULL THEN 1 ELSE 0 END) AS missing_capacity_count,
       CASE WHEN COUNT(capacity) = COUNT(*)
            THEN ROUND(AVG(occupancy_pct), 2) END AS avg_occupancy_pct
FROM EventOccupancy
GROUP BY venue_id, venue_name
ORDER BY avg_occupancy_pct DESC, venue_id"""

Q09 = """SELECT YEAR(o.created_at) AS sale_year,
       MONTH(o.created_at) AS sale_month,
       COUNT(DISTINCT o.order_id) AS paid_orders,
       COUNT(t.ticket_id) AS tickets_sold,
       SUM(tt.price) AS total_revenue
FROM orders o
JOIN tickets t ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE o.status = 'paid'
  AND o.created_at >= %s
  AND o.created_at < %s
GROUP BY YEAR(o.created_at), MONTH(o.created_at)
ORDER BY sale_year, sale_month"""
