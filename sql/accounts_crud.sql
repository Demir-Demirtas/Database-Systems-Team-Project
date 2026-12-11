-- Accounts module — CRUD on users, organizer_applications and organizer_profiles
-- (owner: Demir Demirtaş). FR-01 … FR-04, FR-07.
-- Same statements as the application, with the %s parameters replaced by user
-- variables so the file runs in the MySQL client:
--   mysql -u root -p data_menders < sql/accounts_crud.sql
-- Run after schema.sql and data.sql. The demo account is deleted at the end,
-- so the sample data is unchanged afterwards.

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;

SET @admin_id = 1;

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
-- C  Apply to become an organizer (FR-04): application no. 1
-- ---------------------------------------------------------------------
-- The user row is locked so two submissions cannot get the same number.
-- A second pending application is refused by uq_one_pending_application.
START TRANSACTION;
SELECT user_id FROM users WHERE user_id = @uid AND is_active = TRUE FOR UPDATE;
SELECT COALESCE(MAX(application_no), 0) + 1 INTO @app_no
FROM organizer_applications WHERE user_id = @uid;
INSERT INTO organizer_applications (user_id, application_no, organization_name, description)
VALUES (@uid, @app_no, 'CRUD Demo Events', 'First application.');
COMMIT;

-- ---------------------------------------------------------------------
-- U  Admin rejects the application (FR-04)
-- ---------------------------------------------------------------------
START TRANSACTION;
SELECT user_id, application_no FROM organizer_applications
WHERE user_id = @uid AND status = 'pending'
FOR UPDATE;
UPDATE organizer_applications
SET status = 'rejected', reviewed_at = NOW(), reviewed_by = @admin_id
WHERE user_id = @uid AND status = 'pending';
COMMIT;

-- ---------------------------------------------------------------------
-- C  Re-apply after the rejection: application no. 2 (the first one is kept)
-- ---------------------------------------------------------------------
START TRANSACTION;
SELECT user_id FROM users WHERE user_id = @uid AND is_active = TRUE FOR UPDATE;
SELECT COALESCE(MAX(application_no), 0) + 1 INTO @app_no
FROM organizer_applications WHERE user_id = @uid;
INSERT INTO organizer_applications (user_id, application_no, organization_name, description, website)
VALUES (@uid, @app_no, 'CRUD Demo Events', 'Second application with more detail.', 'https://example.com/crud-demo');
COMMIT;

-- R  Application history of the user (both applications are there)
SELECT application_no, organization_name, status, applied_at, reviewed_by
FROM organizer_applications
WHERE user_id = @uid
ORDER BY application_no;

-- ---------------------------------------------------------------------
-- U  Admin approves the pending application in one transaction (FR-04)
-- ---------------------------------------------------------------------
-- The application row is locked so two admins cannot decide on it at once.
-- Approval creates the organizer profile (or re-activates a revoked one)
-- and gives the user the organizer role. Either all three change or none.
START TRANSACTION;
SELECT user_id, application_no FROM organizer_applications
WHERE user_id = @uid AND status = 'pending'
FOR UPDATE;
UPDATE organizer_applications
SET status = 'approved', reviewed_at = NOW(), reviewed_by = @admin_id
WHERE user_id = @uid AND status = 'pending';
-- A revoked profile is re-activated with the new details ...
UPDATE organizer_profiles op
JOIN organizer_applications a ON a.user_id = op.user_id AND a.application_no = @app_no
SET op.organization_name = a.organization_name, op.description = a.description,
    op.website = a.website, op.contact_phone = a.contact_phone,
    op.status = 'approved', op.approved_at = NOW(), op.revoked_at = NULL
WHERE op.user_id = @uid;
-- ... otherwise the first approval creates it. (Not ON DUPLICATE KEY UPDATE: a clash on the
-- UNIQUE organization_name would then silently update another organizer's profile.)
INSERT INTO organizer_profiles (user_id, organization_name, description, website, contact_phone)
SELECT a.user_id, a.organization_name, a.description, a.website, a.contact_phone
FROM organizer_applications a
WHERE a.user_id = @uid AND a.application_no = @app_no
  AND NOT EXISTS (SELECT 1 FROM organizer_profiles p WHERE p.user_id = @uid);
UPDATE users SET role = 'organizer'
WHERE user_id = @uid AND role = 'attendee' AND is_active = TRUE;
COMMIT;

SELECT u.user_id, u.role, op.organization_name, op.status AS profile_status
FROM users u
JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.user_id = @uid;

-- ---------------------------------------------------------------------
-- U  Admin takes the organizer role back (FR-07)
-- ---------------------------------------------------------------------
-- Role and profile change together, so "organizer" and "approved profile"
-- never disagree (Q-05). Not allowed while the organizer has upcoming or ongoing
-- published events: the profile UPDATE then changes no row and the
-- application rolls back.
START TRANSACTION;
UPDATE organizer_profiles
SET status = 'revoked', revoked_at = NOW()
WHERE user_id = @uid AND status = 'approved'
  AND NOT EXISTS (SELECT 1 FROM events e
                  WHERE e.organizer_id = @uid AND e.status = 'published'
                    AND e.end_time > NOW());   -- upcoming or still running
UPDATE users SET role = 'attendee'
WHERE user_id = @uid AND role = 'organizer';
COMMIT;

SELECT u.user_id, u.role, op.status AS profile_status, op.revoked_at IS NOT NULL AS has_revoked_at
FROM users u
JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.user_id = @uid;

-- ---------------------------------------------------------------------
-- D  Delete the account (FR-03)
-- ---------------------------------------------------------------------
-- Q-04: the row may be deleted only if no order, venue, event or review refers to it.
-- Otherwise the application anonymizes it instead (next section).
SELECT NOT (EXISTS (SELECT 1 FROM orders o WHERE o.user_id = @uid)
         OR EXISTS (SELECT 1 FROM venues v WHERE v.created_by = @uid)
         OR EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = @uid)
         OR EXISTS (SELECT 1 FROM organizer_applications r WHERE r.reviewed_by = @uid)) AS can_hard_delete;

-- The profile and both applications are removed by ON DELETE CASCADE.
DELETE FROM users WHERE user_id = @uid;

SELECT (SELECT COUNT(*) FROM users WHERE user_id = @uid)                  AS users_left,
       (SELECT COUNT(*) FROM organizer_profiles WHERE user_id = @uid)     AS profiles_left,
       (SELECT COUNT(*) FROM organizer_applications WHERE user_id = @uid) AS applications_left;

-- ---------------------------------------------------------------------
-- D' Anonymize an account that cannot be deleted (FR-03)
-- ---------------------------------------------------------------------
-- User 2 has paid orders, so the row must stay for the organizers' sales reports.
-- Personal data is removed instead. Shown inside a transaction that is rolled back,
-- so the sample data stays unchanged. In the application the password hash is a
-- hash of a random string, so nobody can log in again.
SET @uid = 2;
START TRANSACTION;
SELECT user_id FROM users WHERE user_id = @uid FOR UPDATE;
DELETE FROM follows WHERE user_id = @uid OR organizer_id = @uid;
DELETE FROM favorites WHERE user_id = @uid;
DELETE FROM organizer_applications WHERE user_id = @uid AND status = 'pending';
UPDATE organizer_profiles SET status = 'revoked', revoked_at = NOW()
WHERE user_id = @uid AND status = 'approved';
UPDATE users
SET email = CONCAT('deleted-', user_id, '@deleted.invalid'), full_name = 'Deleted user',
    password_hash = 'scrypt:32768:8:1$random$not-a-real-hash', role = 'attendee',
    is_active = FALSE, deleted_at = NOW()
WHERE user_id = @uid;
SELECT user_id, email, full_name, is_active, deleted_at IS NOT NULL AS deleted,
       (SELECT COUNT(*) FROM orders o WHERE o.user_id = @uid) AS orders_kept
FROM users WHERE user_id = @uid;
ROLLBACK;
