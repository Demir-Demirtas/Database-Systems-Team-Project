-- Local Event Discovery & Ticketing Platform — database schema (MySQL 8.4)
-- Team: Data Menders
-- Each member adds and commits their own two tables in their section below.
-- Run:  mysql -u root -p < sql/schema.sql

DROP DATABASE IF EXISTS data_menders;
CREATE DATABASE data_menders CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE data_menders;

-- =====================================================================
-- Demir Demirtaş — users, organizer_profiles, organizer_applications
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

-- One row per user who has been approved as an organizer at least once
-- (1:1 with users, the PK is shared with users). events and follows reference
-- this table, so the DBMS itself refuses events or follows for users who were
-- never approved. Applications, including pending and rejected ones, are kept
-- in organizer_applications below.
CREATE TABLE organizer_profiles
 (user_id            INT,
  organization_name  VARCHAR(100)  NOT NULL,
  description        TEXT,
  website            VARCHAR(255),
  contact_phone      VARCHAR(20),
  status             VARCHAR(20)   NOT NULL DEFAULT 'approved',
  approved_at        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  revoked_at         DATETIME,
  PRIMARY KEY (user_id),
  UNIQUE (organization_name),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
     ON DELETE CASCADE,
  CHECK (status IN ('approved', 'revoked')),
  CHECK (CHAR_LENGTH(TRIM(organization_name)) > 0),
  CHECK ((status = 'approved' AND revoked_at IS NULL)
      OR (status = 'revoked'  AND revoked_at IS NOT NULL)),
  CHECK (revoked_at IS NULL OR revoked_at >= approved_at)
 );

-- Weak entity: every organizer application ever made. The owner is users,
-- application_no is the partial key (1, 2, 3 … per user). Rows are only
-- inserted; the review fields are filled once when an admin decides.
CREATE TABLE organizer_applications
 (user_id            INT,
  application_no     INT,
  organization_name  VARCHAR(100)  NOT NULL,
  description        TEXT,
  website            VARCHAR(255),
  contact_phone      VARCHAR(20),
  status             VARCHAR(20)   NOT NULL DEFAULT 'pending',
  applied_at         DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  reviewed_at        DATETIME,
  reviewed_by        INT,
  PRIMARY KEY (user_id, application_no),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
     ON DELETE CASCADE,
  FOREIGN KEY (reviewed_by) REFERENCES users (user_id)
     ON DELETE RESTRICT,
  -- at most one pending application per user (NULL for decided rows, and UNIQUE allows many NULLs)
  UNIQUE KEY uq_one_pending_application ((CASE WHEN status = 'pending' THEN user_id END)),
  INDEX idx_applications_status (status, applied_at),
  CHECK (application_no >= 1),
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
  created_by  INT           NOT NULL,
  is_active   BOOLEAN       NOT NULL DEFAULT TRUE,
  PRIMARY KEY (venue_id),
  FOREIGN KEY (created_by) REFERENCES users (user_id)
     ON DELETE RESTRICT,
  CHECK (is_active IN (0, 1)),
  CHECK (CHAR_LENGTH(TRIM(name)) > 0),
  CHECK (CHAR_LENGTH(TRIM(address)) > 0),
  CHECK (CHAR_LENGTH(TRIM(city)) > 0)
 );

-- Effective-dated seating capacity. Each period ends at the next valid_from.
CREATE TABLE venue_capacities
 (venue_id    INT      NOT NULL,
  valid_from  DATETIME NOT NULL,
  capacity    INT      NOT NULL,
  PRIMARY KEY (venue_id, valid_from),
  FOREIGN KEY (venue_id) REFERENCES venues (venue_id) ON DELETE CASCADE,
  CHECK (capacity > 0)
 );

CREATE TABLE event_categories
 (category_id  INT           AUTO_INCREMENT,
  name         VARCHAR(100)  NOT NULL,
  description  TEXT,
  is_active    BOOLEAN       NOT NULL DEFAULT TRUE,
  PRIMARY KEY (category_id),
  UNIQUE (name),
  CHECK (is_active IN (0, 1)),
  CHECK (CHAR_LENGTH(TRIM(name)) > 0)
 );


-- =====================================================================
-- Mustafa Kerem Erten — events, ticket_types
-- =====================================================================
CREATE TABLE events
 (event_id      INT           AUTO_INCREMENT,
  organizer_id  INT           NOT NULL,
  venue_id      INT           NOT NULL,
  category_id   INT           NOT NULL,
  title         VARCHAR(150)  NOT NULL,
  description   TEXT,
  start_time    DATETIME      NOT NULL,
  end_time      DATETIME      NOT NULL,
  status        VARCHAR(20)   NOT NULL DEFAULT 'draft',
  created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  cancelled_at  DATETIME,
  PRIMARY KEY (event_id),
  FOREIGN KEY (organizer_id) REFERENCES organizer_profiles (user_id)
     ON DELETE RESTRICT,
  FOREIGN KEY (venue_id) REFERENCES venues (venue_id)
     ON DELETE RESTRICT,
  FOREIGN KEY (category_id) REFERENCES event_categories (category_id)
     ON DELETE RESTRICT,
  CHECK (end_time > start_time),
  CHECK (created_at <= start_time),
  CHECK (CHAR_LENGTH(TRIM(title)) > 0),
  CHECK (status COLLATE utf8mb4_bin IN ('draft', 'published', 'cancelled')),
  CHECK ((status = 'cancelled' AND cancelled_at IS NOT NULL)
      OR (status <> 'cancelled' AND cancelled_at IS NULL)),
  CHECK (cancelled_at IS NULL OR cancelled_at >= created_at),
  INDEX idx_events_status_start (status, start_time),
  INDEX idx_events_category (category_id),
  INDEX idx_events_venue (venue_id),
  INDEX idx_events_organizer (organizer_id, start_time),
  FULLTEXT INDEX ft_events_text (title, description)
 );

CREATE TABLE ticket_types
 (ticket_type_id  INT            AUTO_INCREMENT,
  event_id        INT            NOT NULL,
  name            VARCHAR(50)    NOT NULL,
  price           DECIMAL(10,2)  NOT NULL,
  quota           INT            NOT NULL,
  sales_start     DATETIME       NOT NULL,
  sales_end       DATETIME       NOT NULL,
  PRIMARY KEY (ticket_type_id),
  UNIQUE (event_id, name),
  FOREIGN KEY (event_id) REFERENCES events (event_id)
     ON DELETE CASCADE,
  CHECK (CHAR_LENGTH(TRIM(name)) > 0),
  CHECK (price >= 0),
  CHECK (quota > 0),
  CHECK (sales_end > sales_start),
  INDEX idx_tt_price (price)
 );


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
  -- RESTRICT: orders are cancelled, never deleted, so sales and check-in history stay
  FOREIGN KEY (order_id) REFERENCES orders (order_id)
     ON DELETE RESTRICT,
  FOREIGN KEY (ticket_type_id) REFERENCES ticket_types (ticket_type_id)
     ON DELETE RESTRICT,
  CHECK (REGEXP_LIKE(ticket_code, '^[A-HJ-NP-Z2-9]{12}$', 'c'))
 );


-- =====================================================================
-- Bünyamin Tokdemir — follows, favorites
-- =====================================================================

CREATE TABLE follows
 (user_id       INT       NOT NULL,
  organizer_id  INT       NOT NULL,
  created_at    DATETIME  NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, organizer_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
     ON DELETE CASCADE,
  FOREIGN KEY (organizer_id) REFERENCES organizer_profiles (user_id)
     ON DELETE CASCADE,
  CHECK (user_id <> organizer_id),
  INDEX idx_follows_organizer (organizer_id)
 ) ENGINE=InnoDB;

CREATE TABLE favorites
 (user_id     INT       NOT NULL,
  event_id    INT       NOT NULL,
  created_at  DATETIME  NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, event_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id)
     ON DELETE CASCADE,
  FOREIGN KEY (event_id) REFERENCES events (event_id)
     ON DELETE CASCADE,
  INDEX idx_favorites_event (event_id),
  INDEX idx_favorites_user_created (user_id, created_at, event_id)
 ) ENGINE=InnoDB;

