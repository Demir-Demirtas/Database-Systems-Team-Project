-- Local Event Discovery & Ticketing Platform — database schema (MySQL 8.4)
-- Team: Data Menders
-- Each member adds and commits their own two tables in their section below.
-- Run:  mysql -u root -p < sql/schema.sql

DROP DATABASE IF EXISTS data_menders;
CREATE DATABASE data_menders CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE data_menders;

-- =====================================================================
-- Demir Demirtaş — users, organizer_profiles
-- =====================================================================
CREATE TABLE users
 (user_id        INT           AUTO_INCREMENT,
  email          VARCHAR(255)  NOT NULL,
  password_hash  VARCHAR(255)  NOT NULL,
  full_name      VARCHAR(100)  NOT NULL,
  role           VARCHAR(20)   NOT NULL DEFAULT 'attendee',
  is_active      BOOLEAN       NOT NULL DEFAULT TRUE,
  created_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id),
  UNIQUE (email),
  CHECK (role IN ('admin', 'organizer', 'attendee'))
 );

CREATE TABLE organizer_profiles
 (user_id            INT,
  organization_name  VARCHAR(100)  NOT NULL,
  description        TEXT,
  website            VARCHAR(255),
  contact_phone      VARCHAR(20),
  status             VARCHAR(20)   NOT NULL DEFAULT 'pending',
  applied_at         DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  approved_at        DATETIME,
  PRIMARY KEY (user_id),
  UNIQUE (organization_name),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
     ON DELETE CASCADE,
  CHECK (status IN ('pending', 'approved', 'rejected'))
 );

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

