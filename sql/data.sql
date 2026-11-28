-- Sample data for data_menders (run after schema.sql)
-- Run:  mysql -u root -p data_menders < sql/data.sql
-- Insert parent tables before child tables (users → organizer_profiles → venues …).
-- Accounts with real passwords are created with scripts/create_user.py, because
-- passwords must be stored hashed (NFR-01).

USE data_menders;

-- =====================================================================
-- Demir Demirtaş — users, organizer_profiles
-- =====================================================================
-- Extra users can be created with scripts/create_user.py (hashed passwords).
-- Demo password for every account below except #8: DemoPass123!  (fictional data only)
-- Hashes were made with werkzeug.security.generate_password_hash (scrypt, random salt).
-- user_id values are fixed so that other sections can reference them:
--   1 admin · 3, 4 approved organizers · 2, 5, 6 attendees · 7 deactivated · 8 deleted (anonymized)
INSERT INTO users (user_id, email, password_hash, full_name, role, is_active, created_at, deleted_at) VALUES
 (1, 'admin@example.com', 'scrypt:32768:8:1$WybkAMk5U179SXBm$f72d2059b22c4344ecceb50654f9bc69e149cc98f05aa8efa2bfd0b99e849fcf87ee1aaaadc9dc1104e3c607c971e34c8381d4ce155d688738ab444d0d6612c9', 'Selin Arslan', 'admin', TRUE, '2026-09-01 10:00:00', NULL),
 (2, 'ayse.yilmaz@example.com', 'scrypt:32768:8:1$026DFu9HgixfRyiq$d870c0a913f63ecfd4b083d9afe57a5985ea9671508e3dfc3fa29a651ea35899770a803b300f9969f2e310233ccc35b3ed3135ee461416d40c9d1a009aa0e187', 'Ayşe Yılmaz', 'attendee', TRUE, '2026-09-03 14:20:00', NULL),
 (3, 'mehmet.kaya@example.com', 'scrypt:32768:8:1$WCCkzUgOUNXXy0md$b16a410d7c9f9439d85f769b2c6d4f698759f4fc5cd8753806da9195be86f3d340c7455c87e2d856f326429ee39a4d6ca2c4f2c636e8b7277fe5323feaed5d7d', 'Mehmet Kaya', 'organizer', TRUE, '2026-09-04 09:15:00', NULL),
 (4, 'zeynep.demir@example.com', 'scrypt:32768:8:1$ujiIWNjMgg6iJeW7$4ce2c7099e574c6402804c5bda087c59ff4071bc1c1cadd6c492a91dc25e5b1d342e78b218f9ac35101135b8b1674f4d5299cb1048ae4d29f00d82fe106994e1', 'Zeynep Demir', 'organizer', TRUE, '2026-09-05 18:40:00', NULL),
 (5, 'can.ozturk@example.com', 'scrypt:32768:8:1$a2WWVDfwwPw1GGxj$70d40c367de1cfc51a9a34f1897a42cdb2885e54b89a03286f77bc2ef236f906b2951838cc71d97fafa6b4d56c7d58c6d5a7a43e85a64221073e7b417d27b2d9', 'Can Öztürk', 'attendee', TRUE, '2026-09-10 11:05:00', NULL),
 (6, 'elif.sahin@example.com', 'scrypt:32768:8:1$8vEIOlxr8AkEdPxM$eb05ef73c910331af89c31040b5a37ade95136d1931a0d4cd9626f2b628c64ffe500402ed956e9f06127d938500809dac9e5c415c6d59302496d5bdf6ac61be9', 'Elif Şahin', 'attendee', TRUE, '2026-09-12 16:30:00', NULL),
 (7, 'burak.celik@example.com', 'scrypt:32768:8:1$a4lZn8SK3h8CTgBd$e18db821aa792c433d1165f58f3790553129bfc60afcc5a45ea74c9623fb22d7589437681e0461b29a987d935f8ed6b152237e868644f8e51577f4dde8a52d29', 'Burak Çelik', 'attendee', FALSE, '2026-09-15 08:45:00', NULL),
 (8, 'deleted-8@deleted.invalid', 'scrypt:32768:8:1$L5pxe5DCx56L7pVj$296ea9c0ad05e783a3f29577afb51908bb591dbb45e42e8818451419851d7228f54d28651760c0a4e3c4cde0ff709ca2ce3d0c1942056322ec4e83664c9ae467', 'Deleted user', 'attendee', FALSE, '2026-09-20 13:00:00', '2026-10-25 21:10:00');

INSERT INTO organizer_profiles
 (user_id, organization_name, description, website, contact_phone, status, applied_at, reviewed_at, reviewed_by) VALUES
 (3, 'Kadıköy Sahne Kolektifi', 'Independent theatre and stand-up nights in Kadıköy.', 'https://example.com/kadikoy-sahne', '+90 216 555 0101', 'approved', '2026-09-04 10:00:00', '2026-09-06 12:00:00', 1),
 (4, 'Boğaziçi Müzik Atölyesi', 'Acoustic concerts and music workshops.', 'https://example.com/bogazici-muzik', '+90 212 555 0202', 'approved', '2026-09-06 09:30:00', '2026-09-07 15:45:00', 1),
 (5, 'Moda Fotoğraf Kulübü', 'Photo walks and exhibitions.', NULL, NULL, 'pending', '2026-11-15 20:00:00', NULL, NULL),
 (6, 'Gece Koşucuları', 'Night running events.', 'https://example.com/gece-kosuculari', NULL, 'rejected', '2026-10-01 19:00:00', '2026-10-03 10:20:00', 1);


-- =====================================================================
-- Ufuk Talha Can Güngör — venues, event_categories
-- =====================================================================


-- =====================================================================
-- Mustafa Kerem Erten — events, ticket_types
-- =====================================================================


-- =====================================================================
-- Salih Yiğit Dönmez — orders, tickets
-- =====================================================================


-- =====================================================================
-- Bünyamin Tokdemir — follows, favorites
-- =====================================================================

-- Small repeatable social fixture. Populate eligible parents first.
-- IDs are selected from existing rows, not assumed to start at 1.
-- These are smoke examples; the bulk row targets are in the module design.
START TRANSACTION;

INSERT INTO follows (user_id, organizer_id, created_at)
SELECT u.user_id, op.user_id, NOW()
FROM (SELECT user_id FROM users WHERE is_active = TRUE ORDER BY user_id LIMIT 5) u
CROSS JOIN (
    SELECT op.user_id FROM organizer_profiles op
    JOIN users owner ON owner.user_id = op.user_id
    WHERE op.status = 'approved' AND owner.is_active = TRUE
    ORDER BY op.user_id LIMIT 3
) op
LEFT JOIN follows existing
  ON existing.user_id = u.user_id AND existing.organizer_id = op.user_id
WHERE existing.user_id IS NULL
  AND u.user_id <> op.user_id;

INSERT INTO favorites (user_id, event_id, created_at)
SELECT u.user_id, e.event_id, NOW()
FROM (SELECT user_id FROM users WHERE is_active = TRUE ORDER BY user_id LIMIT 5) u
CROSS JOIN (
    SELECT e.event_id FROM events e
    JOIN organizer_profiles op ON op.user_id = e.organizer_id
    JOIN users owner ON owner.user_id = op.user_id
    WHERE e.status = 'published' AND op.status = 'approved'
      AND owner.is_active = TRUE
    ORDER BY e.event_id LIMIT 5
) e
LEFT JOIN favorites existing
  ON existing.user_id = u.user_id AND existing.event_id = e.event_id
WHERE existing.user_id IS NULL;

COMMIT;

