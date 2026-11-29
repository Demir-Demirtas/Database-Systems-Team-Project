-- Accounts module — complex queries planned in Milestone 2 (owner: Demir Demirtaş)
-- Q-U1 … Q-U5 from docs/milestone2/demir_demirtas_users_organizer_profiles.md.
-- In the application every value below is a %s parameter bound by the driver;
-- here they are user variables so the file runs in the MySQL client:
--   mysql -u root -p data_menders < sql/accounts_queries.sql

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

SET @user_id   = 3;
SET @date_from = '2026-09-01';
SET @date_to   = '2027-01-01';

-- Q-U1: pending organizer applications, oldest first, with applicant activity (FR-04)
-- JOIN, TIMESTAMPDIFF, correlated subquery.
SELECT op.user_id, u.full_name, u.email, op.organization_name, op.applied_at,
       TIMESTAMPDIFF(DAY, op.applied_at, NOW()) AS days_waiting,
       (SELECT COUNT(*) FROM orders o
        WHERE o.user_id = op.user_id AND o.status = 'paid') AS paid_orders
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'pending' AND u.is_active = TRUE
ORDER BY op.applied_at, op.user_id;

-- Q-U2: monthly registrations and organizer-application funnel (FR-01, FR-04, FR-08)
-- LEFT JOIN, GROUP BY, conditional SUM, NULLIF.
SELECT YEAR(u.created_at) AS reg_year, MONTH(u.created_at) AS reg_month,
       COUNT(*) AS new_users,
       COUNT(op.user_id) AS applications,
       COALESCE(SUM(op.status = 'approved'), 0) AS approved,
       COALESCE(SUM(op.status = 'rejected'), 0) AS rejected,
       ROUND(100 * SUM(op.status = 'approved')
             / NULLIF(SUM(op.status <> 'pending'), 0), 1) AS approval_rate_pct
FROM users u
LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.created_at >= @date_from AND u.created_at < @date_to
GROUP BY YEAR(u.created_at), MONTH(u.created_at)
ORDER BY reg_year, reg_month;

-- Q-U3: can this account be physically deleted? (FR-03)
-- Four EXISTS subqueries; can_hard_delete = 1 only if none of them is true.
SELECT u.user_id,
       EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.user_id)                 AS has_orders,
       EXISTS (SELECT 1 FROM venues v WHERE v.created_by = u.user_id)              AS has_venues,
       EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = u.user_id)            AS has_events,
       EXISTS (SELECT 1 FROM organizer_profiles r WHERE r.reviewed_by = u.user_id) AS has_reviews,
       NOT (EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.user_id)
         OR EXISTS (SELECT 1 FROM venues v WHERE v.created_by = u.user_id)
         OR EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = u.user_id)
         OR EXISTS (SELECT 1 FROM organizer_profiles r WHERE r.reviewed_by = u.user_id)) AS can_hard_delete
FROM users u
WHERE u.user_id = @user_id;

-- Q-U4: role / profile consistency audit — must return no rows (NFR-03, FR-04)
-- Anti-join with LEFT JOIN, UNION ALL.
SELECT u.user_id, u.role, op.status, 'organizer without approved profile' AS problem
FROM users u
LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.role = 'organizer' AND (op.user_id IS NULL OR op.status <> 'approved')
UNION ALL
SELECT u.user_id, u.role, op.status, 'approved profile but user is not organizer'
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'approved' AND u.role <> 'organizer';

-- Q-U5: organizer directory, most-followed first (FR-04, FR-09, FR-17)
-- Two correlated subqueries instead of joining two 1:N tables (no row multiplication).
SELECT op.user_id, op.organization_name, op.website,
       (SELECT COUNT(*) FROM events e
        WHERE e.organizer_id = op.user_id
          AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events,
       (SELECT COUNT(*) FROM follows f
        WHERE f.organizer_id = op.user_id) AS followers
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'approved' AND u.is_active = TRUE
ORDER BY followers DESC, op.organization_name
LIMIT 10;
