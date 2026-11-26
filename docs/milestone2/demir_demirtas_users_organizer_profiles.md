# Milestone 2 — Accounts module (users, organizer_profiles)

**Responsible member:** Demir Demirtaş (150240093), team leader
**Team:** Data Menders — Local Event Discovery & Ticketing Platform
**Requirements covered:** FR-01, FR-02, FR-03, FR-04, NFR-01, NFR-02
**Tables:** `users`, `organizer_profiles` (SQL: `sql/schema.sql`, section "Demir Demirtaş")

Each section below matches the section of the same number in `BBF302E_Milestone2_Template.docx`, and every table
uses the same columns as the template table, so rows can be copied straight into the team document.
IDs with a letter (DR-U1, Q-U1) are temporary and are renumbered when the team document is merged.
Table numbers 1–2 follow the order in `schema.sql` (Demir 1–2, Ufuk 3–4, Mustafa 5–6, Salih 7–8, Bünyamin 9–10).

> **Requirements from the Milestone 1 proposal (Section 4–5):** FR-01 register with full name, e-mail and password,
> one account per e-mail; FR-02 log in / log out, role-based menus and pages, protected pages require login; FR-03 update
> name and password, deactivate or delete the account; FR-04 apply to become an organizer (organization name,
> description, contact details), follow the application status, admin approves or rejects. NFR-01 salted Werkzeug
> hashes, HttpOnly cookie, 30-minute inactivity timeout; NFR-02 redirect to login / HTTP 403 for a wrong role or another
> organizer's event.
>
> **Columns used from other modules** (confirmed against the merged `schema.sql`):
> `events(event_id PK, organizer_id FK → organizer_profiles(user_id) ON DELETE RESTRICT, venue_id FK, category_id FK, title, start_time, end_time, status IN ('draft', 'published', 'cancelled'))`;
> `follows(user_id FK → users, organizer_id FK → organizer_profiles(user_id))` and
> `favorites(user_id FK → users, event_id FK → events)`, both with ON DELETE CASCADE.

---

## 2. Entity Identification and Completeness

| Entity | Purpose / information represented | Related FR ID(s) |
|---|---|---|
| User | Every registered account on the platform: e-mail (login name), password hash, full name, role (attendee, organizer or admin), whether the account is active, when it was created and, if the account was deleted, when. Admins, organizers and attendees are the same entity distinguished by `role`, because they share the same login data and an attendee can later become an organizer. | FR-01, FR-02, FR-03, FR-07, NFR-01, NFR-02 |
| Organizer Profile | The public organization information of an organizer (organization name, description, website, contact phone) together with the life cycle of the organizer application: when it was submitted, whether it is pending, approved or rejected, when it was reviewed and by which admin. Only users with an approved profile may publish events. | FR-04, FR-09, FR-17 |

No separate Admin, Organizer or Attendee entities are needed: they would repeat the same attributes and make role
changes (FR-04, FR-07) a move between tables. No Session or Login History entity is stored: Flask keeps the session in a
signed cookie (NFR-01), and login history is not a Milestone 1 requirement.

---

## 3. Relationships and Cardinality Correctness

### 3.1 ER diagram (accounts part)

Crow's foot notation (Mermaid). Paste into https://mermaid.live to render it. Entities owned by other members show only
the columns used in this module; their full attributes are in their own documents.

```mermaid
erDiagram
    USERS ||--o| ORGANIZER_PROFILES : "has (is-a organizer)"
    USERS |o--o{ ORGANIZER_PROFILES : reviews
    ORGANIZER_PROFILES ||--o{ EVENTS : organizes
    USERS ||--o{ ORDERS : places
    USERS ||--o{ VENUES : creates
    USERS ||--o{ FOLLOWS : follows
    ORGANIZER_PROFILES ||--o{ FOLLOWS : "is followed in"
    USERS ||--o{ FAVORITES : saves

    USERS {
        int user_id PK
        varchar email UK
        varchar password_hash
        varchar full_name
        varchar role
        boolean is_active
        datetime created_at
        datetime deleted_at
    }
    ORGANIZER_PROFILES {
        int user_id PK, FK
        varchar organization_name UK
        text description
        varchar website
        varchar contact_phone
        varchar status
        datetime applied_at
        datetime reviewed_at
        int reviewed_by FK
    }
    EVENTS {
        int event_id PK
        int organizer_id FK
    }
    ORDERS {
        int order_id PK
        int user_id FK
    }
    VENUES {
        int venue_id PK
        int created_by FK
    }
    FOLLOWS {
        int user_id PK, FK
        int organizer_id PK, FK
    }
    FAVORITES {
        int user_id PK, FK
        int event_id PK, FK
    }
```

In the Chen notation used in the lectures, Organizer Profile is a weak entity of User: it cannot exist without its
owner and is identified by the owner's key (1:1 identifying relationship). It is not drawn as an ISA subclass, because a
pending or rejected profile belongs to an attendee, not to an organizer. It is translated to a table whose primary key
is also the foreign key to `users`.

### 3.2 Relationship details

| Entity A | Relationship | Entity B | Cardinality | Explanation |
|---|---|---|---|---|
| User | has | Organizer Profile | 1:1 | A user has at most one organizer profile (the application); each profile belongs to exactly one user. Participation is optional for User (attendees and admins have none) and mandatory for Organizer Profile. Implemented by making `organizer_profiles.user_id` both PK and FK. |
| User (admin) | reviews | Organizer Profile | 1:N | An admin can review many applications; a reviewed application records exactly one reviewing admin, a pending one has none. Participation is optional on both sides. Implemented by the nullable FK `reviewed_by`. |
| Organizer Profile | organizes | Event | 1:N | An approved organizer can organize zero or many events; every event has exactly one organizer. Optional for Organizer Profile, mandatory for Event. FK `events.organizer_id` (Mustafa's table). |
| User | places | Order | 1:N | Defined in Salih's module (`orders.user_id`). Listed here because it decides how accounts can be deleted (FR-03). |
| User | creates | Venue | 1:N | Defined in Ufuk's module (`venues.created_by`). Same deletion impact. |
| User | follows | Organizer Profile | M:N | An attendee can follow many organizers and an organizer has many followers. Resolved by the junction table `follows` (Bünyamin's module). |
| User | saves as favorite | Event | M:N | Resolved by the junction table `favorites` (Bünyamin's module). |

Business rules that come with these relationships:
- `users.role = 'organizer'` if and only if the user has an approved organizer profile. The role is changed in the same
  transaction that approves the application (Section 8), and Q-U4 detects any violation.
- An application can only be reviewed by a different user than its applicant, and only admins review (checked by the
  application through NFR-02 role checks).

---

## 4. Data Requirements

| Data Req. ID | Data requirement / information needed | Related FR ID(s) | Relevant entities |
|---|---|---|---|
| DR-U1 | Store each account's unique e-mail address, full name, role and creation time. New accounts are attendees by default. | FR-01 | User |
| DR-U2 | Store only a salted hash of each password (never the plain password), and retrieve the hash, role and active flag by e-mail at login. Retrieve the role on every protected request to allow or refuse access. | FR-02, NFR-01, NFR-02 | User |
| DR-U3 | Store whether an account is active and, if it was deleted, when; allow the owner to change the name and password, to deactivate the account and to delete it. Deleted accounts that are referenced by orders, venues or events keep their row but lose their personal data. | FR-03, FR-07 | User, Order, Venue, Event |
| DR-U4 | Store each organizer application with organization name (unique), description, website, contact phone, submission time and status (pending, approved, rejected). | FR-04 | Organizer Profile, User |
| DR-U5 | Store when each application was reviewed and which admin reviewed it; retrieve the pending applications with applicant details for the admin review page. | FR-04, NFR-02 | Organizer Profile, User |
| DR-U6 | Retrieve the public profile of an approved organizer together with its upcoming events and follower count. | FR-04, FR-09, FR-17 | Organizer Profile, Event, Follows |

---

## 5. ER-to-Relational Schema Mapping and Table Planning

| ER component / relationship | Resulting table(s) | Mapping explanation / design decision |
|---|---|---|
| User (strong entity) | users | One row per account with surrogate key `user_id` (INT AUTO_INCREMENT). `email` is a second candidate key (UNIQUE); it is not the PK because users may change it and it would be copied into every referencing table. |
| User role hierarchy (attendee / organizer / admin) | users | Single-table mapping with the discriminator column `role` (CHECK IN three values), because the three roles share all attributes and change over time. Organizer-only attributes are moved to `organizer_profiles` instead of nullable columns in `users`. |
| Organizer Profile (weak entity of User, 1:1 identifying) | organizer_profiles | Mapped with the owner's key as its own key: `user_id` is both PK and FK → `users(user_id)`. This guarantees the 1:1 cardinality without an extra UNIQUE column. ON DELETE CASCADE because a profile cannot exist without its user. |
| User has Organizer Profile (1:1) | users, organizer_profiles | No separate table; represented by the shared key above. The FK is placed on the optional-total side (`organizer_profiles`), so attendees need no NULL column. |
| Admin reviews Organizer Profile (1:N) | users, organizer_profiles | FK `reviewed_by` → `users(user_id)` on the N side, nullable because pending applications have no reviewer. ON DELETE RESTRICT keeps the audit trail; admin accounts are deactivated instead of deleted. |
| Organizer Profile organizes Event (1:N) | organizer_profiles, events | FK `events.organizer_id` → `organizer_profiles(user_id)` (Mustafa). Referencing the profile instead of `users` lets the DBMS guarantee that only users with a profile can be organizers. ON DELETE RESTRICT is proposed. |
| User follows Organizer, User favorites Event (M:N) | follows, favorites | Junction tables with composite primary keys (Bünyamin). Proposed ON DELETE CASCADE from `users`. |
| Derived attributes | — (computed by queries) | "Is organizer approved", follower count, number of events and application waiting time are not stored; they are computed from `status`, `follows`, `events` and `applied_at` (3NF, NFR-03). |

### 5.1 Planned table overview

| # | Table name | Purpose | Related table(s) | Responsible member |
|---|---|---|---|---|
| 1 | users | Stores all accounts (attendees, organizers, admins) with login credentials, role and account state. | organizer_profiles, orders, venues, follows, favorites | Demir Demirtaş |
| 2 | organizer_profiles | Stores organizer applications and the public organization information of approved organizers. | users, events, follows | Demir Demirtaş |

---

## 6. Attributes, Keys, and Data Types

### Table 1: users

**Purpose:** Stores every registered account and its login data. **Responsible member:** Demir Demirtaş

| Column | SQL data type | PK / FK (reference) | Nullability / Uniqueness / Other Constraints |
|---|---|---|---|
| user_id | INT | PK | NOT NULL, AUTO_INCREMENT |
| email | VARCHAR(255) | - (candidate key) | NOT NULL, UNIQUE (case-insensitive through `utf8mb4_unicode_ci`; stored in lower case by the application) |
| password_hash | VARCHAR(255) | - | NOT NULL; Werkzeug salted hash (scrypt / PBKDF2), never the plain password (NFR-01) |
| full_name | VARCHAR(100) | - | NOT NULL, CHECK (CHAR_LENGTH(TRIM(full_name)) > 0) |
| role | VARCHAR(20) | - | NOT NULL, DEFAULT 'attendee', CHECK IN ('admin', 'organizer', 'attendee') |
| is_active | BOOLEAN | - | NOT NULL, DEFAULT TRUE, CHECK (is_active IN (0, 1)) |
| created_at | DATETIME | - | NOT NULL, DEFAULT CURRENT_TIMESTAMP |
| deleted_at | DATETIME | - | NULL (set once, when the account is deleted but must be kept for history) |

Table-level constraint: `CHECK (deleted_at IS NULL OR (is_active = FALSE AND deleted_at >= created_at))` — a deleted account can never be active.

### Table 2: organizer_profiles

**Purpose:** Stores organizer applications and organizer public information. **Responsible member:** Demir Demirtaş

| Column | SQL data type | PK / FK (reference) | Nullability / Uniqueness / Other Constraints |
|---|---|---|---|
| user_id | INT | PK, FK → users(user_id) | NOT NULL, ON DELETE CASCADE |
| organization_name | VARCHAR(100) | - (candidate key) | NOT NULL, UNIQUE, CHECK (CHAR_LENGTH(TRIM(organization_name)) > 0) |
| description | TEXT | - | NULL allowed |
| website | VARCHAR(255) | - | NULL allowed (URL format validated by the application) |
| contact_phone | VARCHAR(20) | - | NULL allowed (stored as text to keep leading zeros and "+90") |
| status | VARCHAR(20) | - | NOT NULL, DEFAULT 'pending', CHECK IN ('pending', 'approved', 'rejected') |
| applied_at | DATETIME | - | NOT NULL, DEFAULT CURRENT_TIMESTAMP |
| reviewed_at | DATETIME | - | NULL while pending; CHECK (reviewed_at IS NULL OR reviewed_at >= applied_at) |
| reviewed_by | INT | FK → users(user_id) | NULL while pending, ON DELETE RESTRICT, CHECK (reviewed_by IS NULL OR reviewed_by <> user_id) |

Table-level constraint: `CHECK ((status = 'pending' AND reviewed_at IS NULL AND reviewed_by IS NULL) OR (status <> 'pending' AND reviewed_at IS NOT NULL AND reviewed_by IS NOT NULL))` — a pending application has no review data and a reviewed one always has both.

### Integrity rules and design decisions

- **Passwords (NFR-01).** Only `werkzeug.security.generate_password_hash` output is stored; it contains the algorithm,
  a random salt and the hash, so equal passwords give different hashes. Login compares with `check_password_hash`. The
  same error message is shown for an unknown e-mail and a wrong password, so accounts cannot be enumerated.
- **Sessions (NFR-01).** HttpOnly, SameSite=Lax session cookie, signed with `SECRET_KEY` from `.env`, 30-minute
  inactivity timeout (`app/config.py`). Only `user_id`, `full_name` and `role` are kept in the session.
- **Access control (NFR-02).** `login_required` and `role_required(...)` decorators; a wrong role gets HTTP 403. Pages
  that show one user's data (account page, organizer edit page) also check ownership in the SQL `WHERE` clause.
- **Account states (FR-03, FR-07).** `is_active = TRUE` → normal; `is_active = FALSE, deleted_at IS NULL` → deactivated
  or suspended (reversible by an admin); `deleted_at IS NOT NULL` → deleted (irreversible). This answers the
  "account lifecycle" question raised in Ufuk's and Salih's documents without changing the `is_active` column they use.
- **Deleting an account (FR-03).** If the account is not referenced by orders, venues, events or reviews (Q-U3), the row
  is physically deleted; the profile, follows and favorites go with it through ON DELETE CASCADE. Otherwise the
  RESTRICT foreign keys of the other modules block DELETE, and the account is anonymized in one UPDATE: e-mail becomes
  `deleted-<id>@deleted.invalid`, name becomes "Deleted user", the password hash is replaced by the hash of a random
  secret, `is_active = FALSE` and `deleted_at = NOW()`. Order and sales history stay correct and no personal data is kept.
  An organizer with upcoming published events can neither delete the account nor be demoted by an admin until those
  events are cancelled (FR-10).
- **Role consistency.** Approving an application updates `organizer_profiles` and `users.role` in one transaction.
  A user cannot become an organizer only because a profile row exists. This cross-table rule cannot be a CHECK
  constraint; Q-U4 is the audit query that must always return zero rows.
- **Re-applying.** Because `user_id` is the PK of `organizer_profiles`, a user has one application. A rejected user
  re-applies by setting the same row back to 'pending' (review fields cleared by the same UPDATE).
- **Not stored.** Follower count, number of events and waiting time are derived (Section 5).

**Normalization.** `users`: candidate keys `user_id` and `email`; every other attribute depends only on the whole key
and on nothing else, so the table is in BCNF. `organizer_profiles`: candidate keys `user_id` and `organization_name`;
the reviewer's name is not copied (it is reached through `reviewed_by`), so there is no transitive dependency; BCNF.

---

## 7. Data Population Planning

| Table / entity | Source or generation method | Estimated rows | Relationship / realism considerations |
|---|---|---|---|
| users | Realistically generated fictional accounts with a Python script (Faker `tr_TR` locale for Turkish names, `random` with a fixed seed), written as INSERT statements into `sql/data.sql`. A handful of fixed demo accounts (one per role) are added for the TA demo. | ~5,000 (≈4,700 attendees, ≈280 organizers, 5 admins) | E-mails are unique and use the reserved `example.com` domain, so no real address is stored. All demo accounts share one documented demo password, hashed with Werkzeug (salted, so hashes still differ). About 4% are deactivated and 1% are deleted/anonymized. `created_at` is spread over the last two years. Enough attendees exist for Salih's ~35,000 orders and Bünyamin's follows/favorites. |
| organizer_profiles | Same script, generated right after users. | ~330 (≈280 approved, ≈30 pending, ≈20 rejected) | Every user with role 'organizer' has exactly one approved profile and no attendee has one (Q-U4 returns 0 rows). Pending and rejected profiles belong to attendees. `applied_at` is after the user's `created_at`; `reviewed_at` is 0–10 days after `applied_at` and `reviewed_by` is one of the admins. Organization names are unique. Only approved organizers are used as `events.organizer_id`. |

Insertion order (NFR-04): users (admins first, because they are referenced by `reviewed_by`) → organizer_profiles →
venues, categories → events → … . The demo data currently in `sql/data.sql` (section "Demir Demirtaş") loads with the
schema and was tested; see the test script `tests/test_accounts_module.py`.

---

## 8. CRUD Operation Planning

| Operation / scenario | C / R / U / D | User role | Affected tables | Related FR ID(s) | Database Interaction / Description |
|---|---|---|---|---|---|
| Register | C | Guest | users | FR-01, NFR-01 | Validate name, e-mail format and password length; INSERT a row with the lower-cased e-mail, the password hash and role 'attendee'. A UNIQUE violation is shown as "e-mail already registered". (Implemented.) |
| Log in / log out | R | Guest / any user | users | FR-02, NFR-01 | SELECT the hash, role and active flag by e-mail; compare the hash; refuse inactive accounts; store `user_id` and `role` in the session. Logout clears the session. (Implemented.) |
| View my account and application status | R | Attendee, Organizer | users, organizer_profiles | FR-03, FR-04 | SELECT the user's own row with a LEFT JOIN to the profile, so an applicant can follow the status of the application (pending / approved / rejected, FR-04). `password_hash` is never selected. |
| Update name / change password | U | Attendee, Organizer | users | FR-03, NFR-01 | UPDATE `full_name`, or, after the current password is verified, UPDATE `password_hash`, WHERE `user_id` = session user and the account is not deleted. |
| Deactivate my account | U | Attendee, Organizer | users | FR-03 | UPDATE `is_active = FALSE`; the session is cleared. An admin can reactivate it (FR-07). |
| Delete my account | D / U | Attendee, Organizer | users (+ cascade to organizer_profiles, follows, favorites) | FR-03 | In one transaction run Q-U3. If nothing references the user, DELETE the row. Otherwise anonymize it (UPDATE e-mail, name, hash, `is_active`, `deleted_at`) and clear the profile's contact fields. An organizer with upcoming published events cannot delete the account until those events are cancelled (FR-10). |
| Apply to become organizer | C | Attendee | organizer_profiles | FR-04 | INSERT a 'pending' profile with organization name, description, website and phone for the session user. A rejected user re-applies with an UPDATE of the same row back to 'pending'. |
| Review applications | R | Admin | organizer_profiles, users, orders | FR-04, NFR-02 | List pending applications with applicant data, waiting time and activity (Q-U1). |
| Approve / reject application | U | Admin | organizer_profiles, users | FR-04, NFR-02 | Approve in one transaction: lock the pending profile with `SELECT … FOR UPDATE`, set `status = 'approved'`, `reviewed_at`, `reviewed_by`, and set `users.role = 'organizer'`. Reject: one UPDATE of status and review fields. Both affect 0 rows if the application is no longer pending (double click / two admins). |
| Edit organizer profile | U | Organizer | organizer_profiles | FR-04 | UPDATE description, website, contact phone WHERE `user_id` = session user AND `status = 'approved'`. |
| View organizer page | R | Guest, Attendee (everyone) | organizer_profiles, users, events, follows | FR-04, FR-09, FR-17 | SELECT an approved, active organizer's public data with upcoming event and follower counts (Q-U5). |

All SQL is parameterized (`%s` placeholders via `app/db.py`) and the role checks use the decorators in `app/auth/decorators.py`.

---

## 9. Complex Query Planning

| Query ID / purpose | Related FR ID(s) | Tables involved | Planned techniques / expected result |
|---|---|---|---|
| Q-U1: Pending organizer applications, oldest first, with applicant activity | FR-04 | organizer_profiles, users, orders | JOIN, WHERE on status and active account, TIMESTAMPDIFF, correlated subquery (COUNT of the applicant's paid orders), ORDER BY. Returns applicant name, e-mail, organization, days waiting and number of paid orders, oldest application first. |
| Q-U2: Monthly registrations and organizer-application funnel | FR-01, FR-04, FR-08 | users, organizer_profiles | LEFT JOIN, YEAR/MONTH, GROUP BY, conditional SUM, NULLIF, ROUND. One row per registration month: new users, applications, approved, rejected and the approval rate among reviewed applications. |
| Q-U3: Account deletion check | FR-03 | users, orders, venues, events, organizer_profiles | Four EXISTS subqueries. For one user returns which references exist and `can_hard_delete` (1 only if none exist), used by the delete transaction. |
| Q-U4: Role / profile consistency audit | NFR-03, FR-04 | users, organizer_profiles | LEFT JOIN anti-join combined with UNION ALL. Lists organizers without an approved profile and approved profiles whose user is not an organizer. Must return no rows. |
| Q-U5: Organizer directory | FR-04, FR-09, FR-17 | organizer_profiles, users, events, follows | JOIN plus two correlated subqueries (to avoid the row multiplication of joining two 1:N tables), ORDER BY, LIMIT. Approved, active organizers with their number of upcoming published events and followers, most-followed first. |

### Appendix — draft SQL (for Milestone 3; not required in the template)

Parameterized for `mysql-connector-python` (`%s`). Every statement below was executed against MySQL 8.0.46 by
`tests/test_accounts_module.py`; Q-U3 and Q-U5 use the assumed `events` and `follows` columns at the top of this document.

```sql
-- C-REGISTER (FR-01)
INSERT INTO users (email, password_hash, full_name, role)
VALUES (%s, %s, %s, 'attendee');

-- R-LOGIN (FR-02)
SELECT user_id, full_name, password_hash, role, is_active
FROM users
WHERE email = %s;

-- R-MY-ACCOUNT (FR-03)
SELECT u.user_id, u.email, u.full_name, u.role, u.created_at,
       op.organization_name, op.status AS organizer_status
FROM users u
LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.user_id = %s;

-- U-NAME (FR-03)
UPDATE users SET full_name = %s
WHERE user_id = %s AND deleted_at IS NULL;

-- U-PASSWORD (FR-03, NFR-01)
UPDATE users SET password_hash = %s
WHERE user_id = %s AND deleted_at IS NULL;

-- U-DEACTIVATE (FR-03)
UPDATE users SET is_active = FALSE
WHERE user_id = %s AND deleted_at IS NULL;

-- D-DELETE (FR-03) — only when Q-U3 returns can_hard_delete = 1
DELETE FROM users WHERE user_id = %s;

-- U-ANONYMIZE (FR-03) — when Q-U3 returns can_hard_delete = 0
UPDATE users
SET email = CONCAT('deleted-', user_id, '@deleted.invalid'),
    full_name = 'Deleted user', password_hash = %s,
    is_active = FALSE, deleted_at = NOW()
WHERE user_id = %s AND deleted_at IS NULL;

-- U-ANONYMIZE-PROFILE (FR-03)
UPDATE organizer_profiles SET website = NULL, contact_phone = NULL
WHERE user_id = %s;

-- C-APPLY (FR-04)
INSERT INTO organizer_profiles (user_id, organization_name, description, website, contact_phone)
VALUES (%s, %s, %s, %s, %s);

-- U-REAPPLY (FR-04)
UPDATE organizer_profiles
SET organization_name = %s, description = %s, website = %s, contact_phone = %s,
    status = 'pending', applied_at = NOW(), reviewed_at = NULL, reviewed_by = NULL
WHERE user_id = %s AND status = 'rejected';

-- U-APPROVE-LOCK (FR-04) — step 1 of the approval transaction
SELECT user_id FROM organizer_profiles
WHERE user_id = %s AND status = 'pending'
FOR UPDATE;

-- U-APPROVE-PROFILE (FR-04) — step 2; parameters: admin_id, applicant_id
UPDATE organizer_profiles
SET status = 'approved', reviewed_at = NOW(), reviewed_by = %s
WHERE user_id = %s AND status = 'pending';

-- U-APPROVE-ROLE (FR-04) — step 3, same transaction
UPDATE users SET role = 'organizer'
WHERE user_id = %s AND role = 'attendee' AND is_active = TRUE;

-- U-REJECT (FR-04); parameters: admin_id, applicant_id
UPDATE organizer_profiles
SET status = 'rejected', reviewed_at = NOW(), reviewed_by = %s
WHERE user_id = %s AND status = 'pending';

-- U-EDIT-PROFILE (FR-04)
UPDATE organizer_profiles
SET description = %s, website = %s, contact_phone = %s
WHERE user_id = %s AND status = 'approved';

-- Q-U1: pending applications, oldest first
SELECT op.user_id, u.full_name, u.email, op.organization_name, op.applied_at,
       TIMESTAMPDIFF(DAY, op.applied_at, NOW()) AS days_waiting,
       (SELECT COUNT(*) FROM orders o
        WHERE o.user_id = op.user_id AND o.status = 'paid') AS paid_orders
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'pending' AND u.is_active = TRUE
ORDER BY op.applied_at, op.user_id;

-- Q-U2: monthly registrations and organizer funnel
SELECT YEAR(u.created_at) AS reg_year, MONTH(u.created_at) AS reg_month,
       COUNT(*) AS new_users,
       COUNT(op.user_id) AS applications,
       SUM(op.status = 'approved') AS approved,
       SUM(op.status = 'rejected') AS rejected,
       ROUND(100 * SUM(op.status = 'approved')
             / NULLIF(SUM(op.status <> 'pending'), 0), 1) AS approval_rate_pct
FROM users u
LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.created_at >= %s AND u.created_at < %s
GROUP BY YEAR(u.created_at), MONTH(u.created_at)
ORDER BY reg_year, reg_month;

-- Q-U3: can this account be physically deleted?
SELECT u.user_id,
       EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.user_id)               AS has_orders,
       EXISTS (SELECT 1 FROM venues v WHERE v.created_by = u.user_id)            AS has_venues,
       EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = u.user_id)          AS has_events,
       EXISTS (SELECT 1 FROM organizer_profiles r WHERE r.reviewed_by = u.user_id) AS has_reviews,
       NOT (EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.user_id)
         OR EXISTS (SELECT 1 FROM venues v WHERE v.created_by = u.user_id)
         OR EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = u.user_id)
         OR EXISTS (SELECT 1 FROM organizer_profiles r WHERE r.reviewed_by = u.user_id)) AS can_hard_delete
FROM users u
WHERE u.user_id = %s;

-- Q-U4: role / profile consistency audit (must return no rows)
SELECT u.user_id, u.role, op.status, 'organizer without approved profile' AS problem
FROM users u
LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.role = 'organizer' AND (op.user_id IS NULL OR op.status <> 'approved')
UNION ALL
SELECT u.user_id, u.role, op.status, 'approved profile but user is not organizer'
FROM organizer_profiles op
JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'approved' AND u.role <> 'organizer';

-- Q-U5: organizer directory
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
LIMIT %s;
```

---

## 10. Additional Design Information

### 10.1 Relational DBMS Selection

**Selected DBMS:** MySQL 8.4 (InnoDB). It supports foreign keys with RESTRICT/CASCADE, enforced CHECK constraints
(8.0.16+), transactions with row locking (`SELECT … FOR UPDATE`, needed for NFR-07 and for approving applications)
and CTEs/subqueries for the reporting queries. Flask accesses it with raw parameterized SQL through
`mysql-connector-python` (`app/db.py`). No ORM and no SQLite.

### 10.2 Milestone 1 Scope Changes (accounts part)

No significant changes: the two tables were listed in the Milestone 1 proposal (Section 2.3) and every requirement
FR-01–FR-04, NFR-01–NFR-02 is kept as written. Refinements made during the design:
- `users.deleted_at` added to separate deleted accounts from deactivated ones; deleted accounts referenced by
  sales history are anonymized instead of physically deleted (FR-03).
- `organizer_profiles.approved_at` renamed to `reviewed_at` and `reviewed_by` added, so that rejected applications
  also record when and by which admin they were reviewed (FR-04).
- The 1:1 User–Organizer Profile relationship uses the shared primary key, and events reference
  `organizer_profiles` instead of `users` (to be confirmed with Mustafa).

---

## Notes for the team (not part of the template)

1. **Mustafa:** done — `events.organizer_id` references `organizer_profiles(user_id)` with ON DELETE RESTRICT.
2. **Bünyamin:** done — `follows` and `favorites` use ON DELETE CASCADE. Still to add (team report, Section 6):
   `CHECK (user_id <> organizer_id)` in `follows` and the matching filter in the `data.sql` sample follows.
3. **Ufuk (FR-07):** suspension = `is_active = FALSE`; do not reactivate rows with `deleted_at IS NOT NULL`. Admin role
   changes must keep Q-U4 empty (e.g., demoting an organizer must be handled together with their profile).
4. **Everyone:** `organizer_profiles.approved_at` no longer exists — it is `reviewed_at` now (nobody else used it).
   Demo accounts with fixed IDs are in `sql/data.sql` (1 admin, 3–4 organizers, 2/5/6 attendees); use them as FK
   targets in your own sample data.
5. **Implementation (Milestone 3):** `login_required` only checks the session, so a user deactivated by an admin keeps
   access until the session expires (max. 30 min). Add a `before_request` check of `is_active` / `role` from the DB.
