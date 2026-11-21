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
  deleted_at     DATETIME,
  PRIMARY KEY (user_id),
  UNIQUE (email),
  CHECK (role IN ('admin', 'organizer', 'attendee')),
  CHECK (is_active IN (0, 1)),
  CHECK (CHAR_LENGTH(TRIM(full_name)) > 0),
  CHECK (deleted_at IS NULL OR (is_active = FALSE AND deleted_at >= created_at))
 );

CREATE TABLE organizer_profiles
 (user_id            INT,
  organization_name  VARCHAR(100)  NOT NULL,
  description        TEXT,
  website            VARCHAR(255),
  contact_phone      VARCHAR(20),
  status             VARCHAR(20)   NOT NULL DEFAULT 'pending',
  applied_at         DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  reviewed_at        DATETIME,
  reviewed_by        INT,
  PRIMARY KEY (user_id),
  UNIQUE (organization_name),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
     ON DELETE CASCADE,
  FOREIGN KEY (reviewed_by) REFERENCES users (user_id)
     ON DELETE RESTRICT,
  CHECK (status IN ('pending', 'approved', 'rejected')),
  CHECK (CHAR_LENGTH(TRIM(organization_name)) > 0),
  CHECK ((status = 'pending'  AND reviewed_at IS NULL     AND reviewed_by IS NULL)
      OR (status <> 'pending' AND reviewed_at IS NOT NULL AND reviewed_by IS NOT NULL)),
  CHECK (reviewed_at IS NULL OR reviewed_at >= applied_at),
  CHECK (reviewed_by IS NULL OR reviewed_by <> user_id)
 );

-- =====================================================================
-- Ufuk Talha Can Güngör — venues, event_categories
-- =====================================================================
CREATE TABLE venues
 (venue_id    INT           AUTO_INCREMENT,
  name        VARCHAR(150)  NOT NULL,
  address     VARCHAR(255)  NOT NULL,
  city        VARCHAR(100)  NOT NULL,
  capacity    INT           NOT NULL,
  created_by  INT           NOT NULL,
  is_active   BOOLEAN       NOT NULL DEFAULT TRUE,
  PRIMARY KEY (venue_id),
  FOREIGN KEY (created_by) REFERENCES users (user_id)
     ON DELETE RESTRICT,
  CHECK (capacity > 0),
  CHECK (is_active IN (0, 1))
 );

CREATE TABLE event_categories
 (category_id  INT           AUTO_INCREMENT,
  name         VARCHAR(100)  NOT NULL,
  description  TEXT,
  is_active    BOOLEAN       NOT NULL DEFAULT TRUE,
  PRIMARY KEY (category_id),
  UNIQUE (name),
  CHECK (is_active IN (0, 1))
 );


-- =====================================================================
-- Mustafa Kerem Erten — events, ticket_types
-- =====================================================================


-- =====================================================================
-- Salih Yiğit Dönmez — orders, tickets
-- =====================================================================
CREATE TABLE orders
 (order_id        INT           AUTO_INCREMENT,
  user_id         INT           NOT NULL,
  payment_method  VARCHAR(20)   NOT NULL,
  status          VARCHAR(20)   NOT NULL DEFAULT 'paid',
  created_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  cancelled_at    DATETIME,
  PRIMARY KEY (order_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
     ON DELETE RESTRICT,
  CHECK (payment_method IN ('credit_card', 'debit_card', 'bank_transfer', 'free')),
  CHECK (status IN ('paid', 'cancelled')),
  CHECK ((status = 'paid'      AND cancelled_at IS NULL)
      OR (status = 'cancelled' AND cancelled_at IS NOT NULL)),
  CHECK (cancelled_at IS NULL OR cancelled_at >= created_at)
 );

CREATE TABLE tickets
 (ticket_id       INT           AUTO_INCREMENT,
  order_id        INT           NOT NULL,
  ticket_type_id  INT           NOT NULL,
  ticket_code     CHAR(12)      NOT NULL,
  checked_in_at   DATETIME,
  PRIMARY KEY (ticket_id),
  UNIQUE (ticket_code),
  FOREIGN KEY (order_id) REFERENCES orders (order_id)
     ON DELETE CASCADE,
  FOREIGN KEY (ticket_type_id) REFERENCES ticket_types (ticket_type_id)
     ON DELETE RESTRICT,
  CHECK (REGEXP_LIKE(ticket_code, '^[A-HJ-NP-Z2-9]{12}$', 'c'))
 );


-- =====================================================================
-- Bünyamin Tokdemir — follows, favorites
-- =====================================================================

