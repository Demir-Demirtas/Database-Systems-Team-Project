-- Accounts module — complex queries Q-01 to Q-05 of the team report (owner: Demir Demirtaş)
-- Q-U1 … Q-U5 are the names in docs/milestone2/demir_demirtas_users_organizer_profiles.md.
-- In the application every value below is a %s parameter bound by the driver;
-- here they are user variables so the file runs in the MySQL client:
--   mysql -u root -p data_menders < sql/accounts_queries.sql

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

SET @user_id   = 3;
SET @date_from = '2026-09-01';
SET @date_to   = '2027-01-01';

-- Q-U1 (Q-01): pending organizer applications, oldest first, with applicant history (FR-04)
-- JOIN, TIMESTAMPDIFF, two correlated subqueries (earlier rejections, paid orders).
SELECT a.user_id, u.full_name, u.email, a.application_no, a.organization_name, a.applied_at,
       TIMESTAMPDIFF(DAY, a.applied_at, NOW()) AS days_waiting,
       (SELECT COUNT(*) FROM organizer_applications p
        WHERE p.user_id = a.user_id AND p.status = 'rejected') AS earlier_rejections,
       (SELECT COUNT(*) FROM orders o
        WHERE o.user_id = a.user_id AND o.status = 'paid') AS paid_orders
FROM organizer_applications a
JOIN users u ON u.user_id = a.user_id
WHERE a.status = 'pending' AND u.is_active = TRUE
ORDER BY a.applied_at, a.user_id;

-- Q-U2 (Q-02): monthly registrations and organizer-application funnel (FR-01, FR-04, FR-08)
-- LEFT JOIN, GROUP BY, COUNT(DISTINCT), conditional SUM, NULLIF.
-- A user can have several applications, so users are counted with DISTINCT.
SELECT YEAR(u.created_at) AS reg_year, MONTH(u.created_at) AS reg_month,
       COUNT(DISTINCT u.user_id) AS new_users,
       COUNT(DISTINCT a.user_id) AS users_who_applied,
       COUNT(a.user_id) AS applications,
       COALESCE(SUM(a.status = 'approved'), 0) AS approved,
       COALESCE(SUM(a.status = 'rejected'), 0) AS rejected,
       ROUND(100 * SUM(a.status = 'approved')
             / NULLIF(SUM(a.status <> 'pending'), 0), 1) AS approval_rate_pct
FROM users u
LEFT JOIN organizer_applications a ON a.user_id = u.user_id
WHERE u.created_at >= @date_from AND u.created_at < @date_to
GROUP BY YEAR(u.created_at), MONTH(u.created_at)
ORDER BY reg_year, reg_month;

-- Q-U3 (Q-04): can this account be physically deleted? (FR-03)
-- Four EXISTS subqueries; can_hard_delete = 1 only if none of them is true.
SELECT u.user_id,
       EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.user_id)                     AS has_orders,
       EXISTS (SELECT 1 FROM venues v WHERE v.created_by = u.user_id)                  AS has_venues,
       EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = u.user_id)                AS has_events,
       EXISTS (SELECT 1 FROM organizer_applications r WHERE r.reviewed_by = u.user_id) AS has_reviews,
       NOT (EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.user_id)
         OR EXISTS (SELECT 1 FROM venues v WHERE v.created_by = u.user_id)
         OR EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = u.user_id)
         OR EXISTS (SELECT 1 FROM organizer_applications r WHERE r.reviewed_by = u.user_id)) AS can_hard_delete
FROM users u
WHERE u.user_id = @user_id;

-- Q-U4 (Q-05): role / profile / application consistency audit — must return no rows (NFR-03, FR-04, FR-07)
-- Anti-joins with LEFT JOIN and NOT EXISTS, combined with UNION ALL.
SELECT u.user_id, u.role, op.status AS profile_status, 'organizer without approved profile' AS problem
FROM users u
LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.role = 'organizer' AND (op.user_id IS NULL OR op.status <> 'approved')
UNION ALL
SELECT u.user_id, u.role, op.status, 'approved profile but user is not organizer'
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'approved' AND u.role <> 'organizer'
UNION ALL
SELECT op.user_id, u.role, op.status, 'profile without an approved application'
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE NOT EXISTS (SELECT 1 FROM organizer_applications a
                  WHERE a.user_id = op.user_id AND a.status = 'approved');

-- Q-U5 (Q-03): organizer directory, most-followed first (FR-04, FR-09, FR-17)
-- Two correlated subqueries instead of joining two 1:N tables (no row multiplication).
SELECT op.user_id, op.organization_name, op.website,
       (SELECT COUNT(*) FROM events e
        WHERE e.organizer_id = op.user_id
          AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events,
       (SELECT COUNT(*) FROM follows f
        JOIN users fu ON fu.user_id = f.user_id AND fu.is_active = TRUE   -- active followers, as on the social pages
        WHERE f.organizer_id = op.user_id) AS followers
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'approved' AND u.is_active = TRUE
ORDER BY followers DESC, op.organization_name
LIMIT 10;
