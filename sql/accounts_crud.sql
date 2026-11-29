-- Accounts module — CRUD on users and organizer_profiles (owner: Demir Demirtaş)
-- FR-01 … FR-04. Same statements as app/auth/routes.py and docs/milestone2, with
-- the %s parameters replaced by user variables so the file runs in the MySQL client:
--   mysql -u root -p data_menders < sql/accounts_crud.sql
-- Run after schema.sql and data.sql. The demo account is deleted at the end,
-- so the sample data is unchanged afterwards.

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- C  Register a new attendee (FR-01)
-- ---------------------------------------------------------------------
-- In the application the hash comes from werkzeug generate_password_hash (NFR-01).
SET @email = 'crud.demo@example.com';
INSERT INTO users (email, password_hash, full_name, role)
VALUES (@email, 'scrypt:32768:8:1$demo$not-a-real-hash', 'CRUD Demo', 'attendee');
SET @uid = LAST_INSERT_ID();

-- ---------------------------------------------------------------------
-- R  Log in: look the account up by e-mail (FR-02)
-- ---------------------------------------------------------------------
SELECT user_id, full_name, role, is_active
FROM users
WHERE email = @email;

-- ---------------------------------------------------------------------
-- U  Change the display name (FR-03)
-- ---------------------------------------------------------------------
UPDATE users SET full_name = 'CRUD Demo (renamed)'
WHERE user_id = @uid AND deleted_at IS NULL;

-- ---------------------------------------------------------------------
-- C  Apply to become an organizer (FR-04)
-- ---------------------------------------------------------------------
INSERT INTO organizer_profiles (user_id, organization_name, description, website, contact_phone)
VALUES (@uid, 'CRUD Demo Events', 'Demo organization for the CRUD script.', NULL, NULL);

-- R  My account page with the application status (FR-03)
SELECT u.user_id, u.email, u.full_name, u.role,
       op.organization_name, op.status AS organizer_status
FROM users u
LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.user_id = @uid;

-- ---------------------------------------------------------------------
-- U  Admin approves the application in one transaction (FR-04)
-- ---------------------------------------------------------------------
-- The row lock stops two admins from reviewing the same application at once.
SET @admin_id = 1;
START TRANSACTION;
SELECT user_id FROM organizer_profiles
WHERE user_id = @uid AND status = 'pending'
FOR UPDATE;
UPDATE organizer_profiles
SET status = 'approved', reviewed_at = NOW(), reviewed_by = @admin_id
WHERE user_id = @uid AND status = 'pending';
UPDATE users SET role = 'organizer'
WHERE user_id = @uid AND role = 'attendee' AND is_active = TRUE;
COMMIT;

SELECT u.user_id, u.role, op.status, op.reviewed_by
FROM users u
JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.user_id = @uid;

-- ---------------------------------------------------------------------
-- D  Delete the account (FR-03)
-- ---------------------------------------------------------------------
-- Q-U3: the row may be deleted only if no order, venue, event or review refers to it.
-- Otherwise the application anonymizes it instead (see accounts_queries.sql).
SELECT NOT (EXISTS (SELECT 1 FROM orders o WHERE o.user_id = @uid)
         OR EXISTS (SELECT 1 FROM venues v WHERE v.created_by = @uid)
         OR EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = @uid)
         OR EXISTS (SELECT 1 FROM organizer_profiles r WHERE r.reviewed_by = @uid)) AS can_hard_delete;

-- The organizer profile is removed by ON DELETE CASCADE.
DELETE FROM users WHERE user_id = @uid;

SELECT (SELECT COUNT(*) FROM users WHERE user_id = @uid)              AS users_left,
       (SELECT COUNT(*) FROM organizer_profiles WHERE user_id = @uid) AS profiles_left;
