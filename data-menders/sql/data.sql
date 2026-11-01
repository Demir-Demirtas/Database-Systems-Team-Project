-- Sample data for data_menders (run after schema.sql)
-- Run:  mysql -u root -p data_menders < sql/data.sql
-- Insert parent tables before child tables (users → organizer_profiles → venues …).
-- Accounts with real passwords are created with scripts/create_user.py, because
-- passwords must be stored hashed (NFR-01).

USE data_menders;

-- =====================================================================
-- Demir Demirtaş — users, organizer_profiles
-- =====================================================================
-- Sample users are created with scripts/create_user.py (hashed passwords).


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

