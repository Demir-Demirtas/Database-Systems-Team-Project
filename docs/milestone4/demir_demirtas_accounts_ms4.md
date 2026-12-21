# Milestone 4: Accounts module (users, organizer applications, organizer profiles)

Responsible member: Demir Demirtaş (150240093, GitHub `Demir-Demirtas`, team leader) · FR-01 to FR-04,
FR-07 (organizer review and revocation), NFR-01, NFR-02 · branches `auth`, `fix-*`, `m4-demir`

This is my part of the team's final report. The section numbers are those of the Milestone 4 template.
Q-01 to Q-05 are called Q-U1 to Q-U5 in `sql/accounts_queries.sql`. Unless a figure says otherwise, the
screenshots and outputs come from the running application on the **full demo dataset** (all
`generated_*.sql` files loaded, Section 6.1); the database outputs were taken with the MySQL client
(`mysql -t`) right after the application step they belong to.

## 2.4 ER-to-relational mapping and final schema

| ER component (Chen diagram, `docs/milestone4/chen_er_diagram.png`) | Resulting table(s) | Mapping explanation |
|---|---|---|
| USER (strong entity) | `users` | One row per account. Surrogate key `user_id`; `email` is a second candidate key (UNIQUE). The role is an attribute (`admin`, `organizer`, `attendee`). |
| USER ISA ORGANIZER PROFILE (specialization, partial) | `organizer_profiles` | One table for the subclass, whose primary key `user_id` is also a foreign key to `users` (ON DELETE CASCADE): the 1:0..1 link between a user and the profile. Only the subclass attributes are stored there; the inherited ones stay in `users`. Partial: most users have no profile. |
| ORGANIZER APPLICATION (weak entity), identifying relationship SUBMITS (USER 1 : N) | `organizer_applications` | Primary key = owner key + partial key: `(user_id, application_no)`. `user_id` is a NOT NULL foreign key with ON DELETE CASCADE, because an application cannot exist without its owner. |
| REVIEWS (USER 1 : N ORGANIZER APPLICATION, partial on both sides), attribute `reviewed_at` | `organizer_applications.reviewed_by`, `reviewed_at` | A 1:N relationship becomes a foreign key on the N side; its attribute `reviewed_at` moves with it. `reviewed_by` is NULL while the application is pending and ON DELETE RESTRICT, so a decision always keeps its reviewer. |
| Derived and multivalued attributes | none | My tables have no derived attribute (counts such as "earlier rejections" are computed by Q-01) and no multivalued attribute. |

Two rules of the diagram cannot be written as single-column constraints and are kept by other means:

- "at most one pending application per user": a functional UNIQUE index on
  `CASE WHEN status = 'pending' THEN user_id END` (decided rows give NULL, and UNIQUE allows many NULLs);
- "the role of a user agrees with the profile" (role `organizer` ⇔ an approved profile): every route that
  changes one of them changes the other in the same transaction, and query Q-05 checks it (Section 4.4).

```sql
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
```

`events.organizer_id` and `follows.organizer_id` reference `organizer_profiles(user_id)`. The foreign key
guarantees that they point to a user who was approved as an organizer **at least once**; revoked profiles
stay in the table as history, so the current status (`status = 'approved'`) is checked by the application
when an organizer creates or changes events and when a user follows an organizer.

## 2.5 Changes from previous milestones

| Component | Previous version | Final version | Reason |
|---|---|---|---|
| `organizer_profiles` | M2: one row per user holding the application (status pending / approved / rejected, applied_at, reviewed_at, reviewed_by). A rejected user re-applied by updating the same row. | Only users approved at least once; status approved / revoked; approved_at, revoked_at. | TA feedback (M2): re-applying overwrote the earlier decision and revoking left the profile "approved". |
| `organizer_applications` | – | New weak entity, PK `(user_id, application_no)`; one pending application per user. | TA feedback: "how are past applications kept?" Every application and decision is kept. |
| Accounts pages (M3 → M4) | No CSRF tokens; Q-02 and Q-03 only in the SQL file. | CSRF tokens on every account form, open-redirect and input-length fixes; Q-02 on the admin **Statistics** page, Q-03 on the public **Organizers** page. | Edge-case review of 10–11 December and the M4 rule that queries are shown through the application. |
| Generated users data | Applications only for accounts older than 45 days. | Recent sign-ups also have applications, all still pending. | The Q-02 page showed no application at all for November and December. Approved applications would need events and change other files, so the recent ones are left pending; the users, profiles, orders and social files stay byte for byte the same. |

## 3. Normalization

### 3.1 Functional dependencies and keys

| Relation | Candidate key(s) | Functional dependencies (from the business rules) |
|---|---|---|
| users(user_id, email, password_hash, full_name, role, is_active, created_at, deleted_at) | `user_id`; `email` | user_id → all other attributes; email → all other attributes |
| organizer_profiles(user_id, organization_name, description, website, contact_phone, status, approved_at, revoked_at) | `user_id`; `organization_name` | user_id → all other attributes; organization_name → all other attributes |
| organizer_applications(user_id, application_no, organization_name, description, website, contact_phone, status, applied_at, reviewed_at, reviewed_by) | `(user_id, application_no)` | (user_id, application_no) → all other attributes |

Prime attributes: `user_id`, `email` (users); `user_id`, `organization_name` (organizer_profiles);
`user_id`, `application_no` (organizer_applications).

Dependencies that look plausible but **do not hold**, and why:

- `organization_name → user_id` in `organizer_applications`: two users may apply with the same name (only
  one of them can be approved, because the name is UNIQUE in `organizer_profiles`);
- `user_id → organization_name, website, contact_phone` in `organizer_applications`: each application
  carries the data the applicant entered that time, and it changes between attempts (Figure 6);
- `status → reviewed_at`: the CHECK only says *whether* a value exists, not which one;
- "at most one pending application per user" is a conditional uniqueness rule, not a functional
  dependency of the whole relation; it is enforced by the functional UNIQUE index.

### 3.2 Normal form analysis

| Relation | Normal form | Justification |
|---|---|---|
| users | BCNF | 1NF: atomic columns, no repeating groups. The only determinants are `user_id` and `email`, both candidate keys, so there is no partial or transitive dependency. |
| organizer_profiles | BCNF | Determinants `user_id` and `organization_name` are both candidate keys. |
| organizer_applications | BCNF | The key is composite, but no non-key attribute depends on part of it (`user_id` alone does not determine the application data, see 3.1), so 2NF holds; no non-key attribute determines another (3NF); the only determinant is the key (BCNF). |

Two deliberate overlaps between relations, which are not normal-form violations inside a relation:

- `users.role` and `organizer_profiles.status` both say whether someone is an organizer. The role is kept
  in `users` because every request reads it for authorization (`refresh_session_user`, Section 5.5);
  the two are always changed in the same transaction, and Q-05 returns no rows on the final data;
- `organizer_profiles` repeats the organization data of the approved application. They are different
  facts: the application is a record of what was submitted and decided (it never changes after the
  review), the profile is the organizer's current public data.

### 3.3 Normalization process

The Milestone 2 relation `organizer_profiles(user_id, organization_name, …, status, applied_at,
reviewed_at, reviewed_by)` had `user_id` as its key, but a user can make several applications. The
applications were therefore a repeating group of the user, and every new application overwrote the
previous one (an update anomaly that lost history). It was decomposed into

- `organizer_applications(user_id, application_no, organization_name, description, website,
  contact_phone, status, applied_at, reviewed_at, reviewed_by)`, key `(user_id, application_no)`, and
- `organizer_profiles(user_id, organization_name, description, website, contact_phone, status,
  approved_at, revoked_at)`, key `user_id`.

The common attribute `user_id` is the key of `organizer_profiles`, so joining the two relations on it is
lossless. The dependencies of the new design are all local to one relation (each relation's key
determines its own attributes), so they are preserved. `users` needed no decomposition (Section 3.2).

## 4. SQL queries and CRUD

### 4.1 CRUD operations

| Operation / FR ID | C/R/U/D | Role / route | Tables | Responsible member |
|---|---|---|---|---|
| Register / FR-01 | C | Guest / `POST /auth/register` | users | Demir Demirtaş |
| Apply to become an organizer / FR-04 | C | Attendee / `POST /auth/organizer-apply` | organizer_applications | Demir Demirtaş |
| Approve an application (creates the profile) / FR-04 | C, U | Admin / `POST /auth/applications/<user_id>/<no>/approve` | organizer_applications, organizer_profiles, users | Demir Demirtaş |
| Account page, application history / FR-03, FR-04 | R | Logged-in user / `GET /auth/account`, `GET /auth/organizer-apply` | users, organizer_profiles, organizer_applications | Demir Demirtaş |
| Pending applications (Q-01), statistics (Q-02), organizer directory (Q-03) / FR-04, FR-08, FR-17 | R | Admin / `GET /auth/applications`, `GET /auth/statistics`; everyone / `GET /auth/organizers` | all three, orders, events, follows | Demir Demirtaş |
| Change name, change password / FR-03 | U | Logged-in user / `POST /auth/account/name`, `POST /auth/account/password` | users | Demir Demirtaş |
| Reject an application / FR-04 | U | Admin / `POST /auth/applications/<user_id>/<no>/reject` | organizer_applications | Demir Demirtaş |
| Revoke the organizer role / FR-07 | U | Admin / `POST /auth/organizers/<user_id>/revoke` | organizer_profiles, users | Demir Demirtaş |
| Deactivate the account / FR-03 | U | Logged-in user / `POST /auth/account/deactivate` | users | Demir Demirtaş |
| Delete the account (DELETE, or anonymize when history must stay; Q-04) / FR-03 | D | Logged-in user / `POST /auth/account/delete` | users (+ CASCADE to applications, profile, follows, favorites) | Demir Demirtaş |

All four operations are done through the application; no row in Section 4.2 was changed by hand.

### 4.2 CRUD implementation and evidence

Every route uses the helpers of `app/db.py`: `query()` for SELECT, `execute()` for a single write
(commit or roll back), and `transaction()` for several statements that must succeed together (Section
5.2). All values are `%s` parameters. Every POST form carries a CSRF token (Section 5.5).

#### C: register (FR-01) — `app/auth/routes.py · register()`

Input: full name, e-mail, password twice. Validation before any SQL: name 1–100 characters, e-mail at
most 255 characters and of the form `x@y.z`, password at least 8 characters and confirmed. The e-mail is
stored in lower case; the duplicate check is the UNIQUE constraint itself, so two simultaneous sign-ups
cannot both succeed.

```python
try:
    execute("INSERT INTO users (email, password_hash, full_name, role) "
            "VALUES (%s, %s, %s, 'attendee')",
            (form["email"], generate_password_hash(password), form["full_name"]))
except IntegrityError:
    errors["email"] = "This e-mail address is already registered."
```

Expected result: one new `attendee` row, then the login page. On error the form is shown again with the
message and nothing is written (Figure 1). Result: Figures 2–3.

![Figure 1](screenshots/accounts_register_duplicate.png)
*Figure 1. Registration with an e-mail that already exists: the UNIQUE violation becomes a field error.*

![Figure 2](screenshots/accounts_register_done.png)
*Figure 2. Successful registration redirects to the login page.*

![Figure 3](screenshots/accounts_register_db.png)
*Figure 3. The new row in `users` (user 3042, role `attendee`, password stored only as a hash).*

#### C: apply to become an organizer (FR-04) — `organizer_apply()`

Only an attendee without a pending application may apply. The application number is computed and
inserted in one transaction with the user row locked, so two submissions from two tabs cannot get the
same number; if they still collide on the one-pending index, the IntegrityError becomes a message.

```python
with transaction() as cur:
    cur.execute("SELECT user_id FROM users WHERE user_id = %s AND is_active = TRUE FOR UPDATE", (uid,))
    cur.fetchall()
    cur.execute("SELECT COALESCE(MAX(application_no), 0) + 1 AS n "
                "FROM organizer_applications WHERE user_id = %s", (uid,))
    n = cur.fetchone()["n"]
    cur.execute("INSERT INTO organizer_applications "
                "(user_id, application_no, organization_name, description, website, contact_phone) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (uid, n, form["organization_name"], _clean(form["description"], 65000),
                 _clean(form["website"], 255), _clean(form["contact_phone"], 20)))
```

Validation: organization name 1–100 characters and not used by another organizer; description at most
2,000 characters; website `http(s)://…` and at most 255 characters; phone `+`, digits, spaces, brackets
and dashes, 7–20 characters. Result: Figures 5–6.

![Figure 4](screenshots/accounts_change_name.png)
*Figure 4. Account page (R) after changing the name (U): profile data, application history, password
change, deactivate and delete.*

![Figure 5](screenshots/accounts_apply_done.png)
*Figure 5. The application has been sent; it appears as pending in "Your applications".*

![Figure 6](screenshots/accounts_apply_db.png)
*Figure 6. The new row in `organizer_applications`: application 1 of user 3042, pending, no reviewer yet.*

#### R: account page and application history (FR-03, FR-04) — `account()`

```sql
SELECT user_id, email, full_name, role, created_at FROM users WHERE user_id = %s;
SELECT organization_name, status, approved_at, revoked_at FROM organizer_profiles WHERE user_id = %s;
SELECT a.application_no, a.organization_name, a.status, a.applied_at, a.reviewed_at, r.full_name AS reviewer
FROM organizer_applications a LEFT JOIN users r ON r.user_id = a.reviewed_by
WHERE a.user_id = %s ORDER BY a.application_no DESC;
```

The user id comes from the session, never from the URL, so a user can only read their own account
(Figure 4). The admin-side reads are the complex queries of Section 4.4.

#### U: review an application (FR-04) — `review_application()`

The admin approves or rejects. Everything happens in one transaction: the application row is locked
first (`FOR UPDATE`), so two admins cannot decide the same application, and an application that is no
longer pending is not changed again. Approval also creates the profile (or re-activates a revoked one)
and changes the role; if the organization name is already taken, the IntegrityError rolls back all of
it, including the status change.

```python
with transaction() as cur:
    cur.execute("SELECT a.status, u.role, u.is_active FROM organizer_applications a "
                "JOIN users u ON u.user_id = a.user_id "
                "WHERE a.user_id = %s AND a.application_no = %s FOR UPDATE", (user_id, application_no))
    app_row = cur.fetchone()
    if app_row is None or app_row["status"] != "pending":
        flash("This application has already been reviewed.", "warning"); return redirect(...)
    if user_id == admin_id:
        abort(403)
    cur.execute("UPDATE organizer_applications SET status = %s, reviewed_at = NOW(), reviewed_by = %s "
                "WHERE user_id = %s AND application_no = %s AND status = 'pending'",
                ("approved" if decision == "approve" else "rejected", admin_id, user_id, application_no))
    if decision == "approve":
        cur.execute(APPROVE_UPDATE_PROFILE, (application_no, user_id))           # after a revocation
        cur.execute(APPROVE_INSERT_PROFILE, (user_id, application_no, user_id))  # first approval
        cur.execute("UPDATE users SET role = 'organizer' WHERE user_id = %s AND role = 'attendee'",
                    (user_id,))
```

```sql
-- APPROVE_INSERT_PROFILE: copies the approved application; does nothing if a profile already exists
INSERT INTO organizer_profiles (user_id, organization_name, description, website, contact_phone)
SELECT a.user_id, a.organization_name, a.description, a.website, a.contact_phone
FROM organizer_applications a WHERE a.user_id = %s AND a.application_no = %s
AND NOT EXISTS (SELECT 1 FROM organizer_profiles p WHERE p.user_id = %s);
```

![Figure 7](screenshots/accounts_pending_row.png)
*Figure 7. The new application in the admin's review list (Q-01), with Approve and Reject.*

![Figure 8](screenshots/accounts_approved.png)
*Figure 8. After Approve: the application has left the list of 108 pending applications.*

![Figure 9](screenshots/accounts_approve_db.png)
*Figure 9. Database effect of one approval: the application is approved by admin 1, the profile exists,
the role is `organizer` (and the name changed in Figure 4 is kept).*

#### U: revoke the organizer role (FR-07) — `revoke_organizer()`

The profile is kept as history (`status = 'revoked'`), the role goes back to attendee. The rule "not
while the organizer has upcoming or ongoing published events" is part of the UPDATE itself, so it is
checked at the moment of the change; if no row changes, the role is not touched either.

```sql
UPDATE organizer_profiles SET status = 'revoked', revoked_at = NOW()
WHERE user_id = %s AND status = 'approved'
  AND NOT EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = %s
                  AND e.status = 'published' AND e.end_time > NOW());
-- only if one row changed:
UPDATE users SET role = 'attendee' WHERE user_id = %s AND role = 'organizer';
```

![Figure 10](screenshots/accounts_revoke_protected_row.png)
*Figure 10. Galata Caz Gecesi has 182 upcoming events: the page offers no Revoke button.*

![Figure 11](screenshots/accounts_revoke_refused.png)
*Figure 11. The same POST sent by hand (with a valid CSRF token) is refused by the server; nothing changes.*

![Figure 12](screenshots/accounts_revoke_done.png)
*Figure 12. Revoking the new organizer, who has no events, succeeds.*

![Figure 13](screenshots/accounts_revoke_db.png)
*Figure 13. Database effect: the profile is revoked with a time, the role is attendee again.*

#### D: delete the account (FR-03) — `delete_account()`, query Q-04

The user confirms with the password. In one transaction the user row is locked first (`FOR UPDATE`), then
`_lock_for_leaving` checks that the user has no upcoming or ongoing published events and no paid tickets for
them. Because a ticket purchase and a new event lock the same user row first, neither can happen between
this check and the change. Then Q-04 decides between a real DELETE and anonymization:

- nothing refers to the user → `DELETE FROM users …`; the applications, the profile, follows and
  favorites go with ON DELETE CASCADE;
- the user has orders, venues, events or review decisions, which other members' reports and foreign keys
  (ON DELETE RESTRICT) need → follows, favorites and pending applications are deleted, an approved profile
  is revoked, and the personal data is replaced: in `users` the e-mail, name and password hash (random),
  inactive, `deleted_at`; in `organizer_profiles` and every `organizer_applications` row the description,
  website and phone become NULL and the organization name becomes "Deleted organizer #id", so the real
  name is free for others. The anonymized e-mail is under the reserved `.invalid` domain, which nobody can
  register, so it can never clash with a real account.

```python
with _fresh_transaction() as cur:
    _lock_for_leaving(cur, uid)            # SELECT … FOR UPDATE on the user row, then the checks
    cur.execute(CAN_HARD_DELETE, (uid, uid, uid, uid))                 # Q-04
    if cur.fetchone()["can_hard_delete"]:
        cur.execute("DELETE FROM users WHERE user_id = %s", (uid,))
    else:
        cur.execute("DELETE FROM follows WHERE user_id = %s OR organizer_id = %s", (uid, uid))
        cur.execute("DELETE FROM favorites WHERE user_id = %s", (uid,))
        cur.execute("DELETE FROM organizer_applications WHERE user_id = %s AND status = 'pending'", (uid,))
        cur.execute("UPDATE organizer_profiles SET status = 'revoked', revoked_at = NOW() "
                    "WHERE user_id = %s AND status = 'approved'", (uid,))
        for table in ("organizer_profiles", "organizer_applications"):
            cur.execute(f"UPDATE {table} SET organization_name = CONCAT(%s, ' #', user_id), "
                        "description = NULL, website = NULL, contact_phone = NULL WHERE user_id = %s",
                        (DELETED_ORGANIZER, uid))
        cur.execute("UPDATE users SET email = CONCAT('deleted-', user_id, '@deleted.invalid'), "
                    "full_name = 'Deleted user', password_hash = %s, role = 'attendee', "
                    "is_active = FALSE, deleted_at = NOW() WHERE user_id = %s",
                    (generate_password_hash(secrets.token_urlsafe(32)), uid))
```

Two users were deleted through the page: the new user 3042 (no orders) and user 87 (14 past orders).

![Figure 14](screenshots/accounts_delete_hard.png)
*Figure 14. "Your account has been deleted": the user is logged out (shown for user 3042; user 87 sees the same page).*

![Figure 15](screenshots/accounts_delete_db.png)
*Figure 15. Database effect: user 3042 and its application are gone (DELETE + CASCADE); user 87 is
anonymized and inactive, and its 14 orders are kept for the organizers' sales history.*

### 4.3 Complex SQL queries

| Query ID / purpose | Related FR ID | Tables / SQL techniques | Responsible member |
|---|---|---|---|
| Q-01 Pending organizer applications, oldest first, with earlier rejections and paid orders of the applicant | FR-04 | organizer_applications, users, orders · JOIN, two correlated COUNT subqueries, TIMESTAMPDIFF | Demir Demirtaş |
| Q-02 Monthly registrations and application funnel for a date range | FR-01, FR-04, FR-08 | users, organizer_applications · LEFT JOIN, GROUP BY, COUNT(DISTINCT), conditional SUM, NULLIF | Demir Demirtaş |
| Q-03 Organizer directory: most-followed approved organizers with their upcoming events | FR-04, FR-09, FR-17 | organizer_profiles, users, events, follows · JOIN, two correlated COUNT subqueries, ORDER BY, LIMIT | Demir Demirtaş |
| Q-04 Can an account be physically deleted, or must it be anonymized? | FR-03 | users, orders, venues, events, organizer_applications · four EXISTS subqueries | Demir Demirtaş |
| Q-05 Role / profile / application consistency audit (must return no rows) | FR-04, FR-07, NFR-03 | users, organizer_profiles, organizer_applications · LEFT JOIN and NOT EXISTS anti-joins, UNION ALL | Demir Demirtaş (page by Ufuk Talha Can Güngör) |

Changes from M2: Q-01, Q-04 and Q-05 read `organizer_applications` since the redesign (Section 2.5);
Q-04 also checks review decisions; Q-03 counts with correlated subqueries instead of joining `events` and
`follows` together, which would multiply the two counts. All five run through Flask pages.

### 4.4 Complex query implementation and evidence

#### Q-01: pending applications — `GET /auth/applications`, `applications()`

```sql
SELECT a.user_id, u.full_name, u.email, a.application_no, a.organization_name, a.description,
       a.website, a.contact_phone, a.applied_at,
       TIMESTAMPDIFF(DAY, a.applied_at, NOW()) AS days_waiting,
       (SELECT COUNT(*) FROM organizer_applications p
        WHERE p.user_id = a.user_id AND p.status = 'rejected') AS earlier_rejections,
       (SELECT COUNT(*) FROM orders o WHERE o.user_id = a.user_id AND o.status = 'paid') AS paid_orders
FROM organizer_applications a JOIN users u ON u.user_id = a.user_id
WHERE a.status = 'pending' AND u.is_active = TRUE
ORDER BY a.applied_at, a.user_id;
```

Logic: the admin's work list. Only pending applications of active users, oldest first, so nobody waits
forever. The two subqueries give the context for the decision: how often the applicant was already
rejected, and whether they have bought tickets on the platform. No input. Expected output: one row per
pending application (108 on the full dataset).

![Figure 16](screenshots/accounts_q01_db.png)
*Figure 16. Q-01 in the MySQL client (first 6 rows) and the number of pending applications.*

![Figure 17](screenshots/accounts_q01_applications.png)
*Figure 17. The same rows on the review page: waiting time, earlier rejections and paid orders.*

#### Q-02: monthly registrations and application funnel — `GET /auth/statistics`, `statistics()`

```sql
SELECT YEAR(u.created_at) AS reg_year, MONTH(u.created_at) AS reg_month,
       COUNT(DISTINCT u.user_id) AS new_users,
       COUNT(DISTINCT a.user_id) AS users_who_applied,
       COUNT(a.user_id) AS applications,
       COALESCE(SUM(a.status = 'approved'), 0) AS approved,
       COALESCE(SUM(a.status = 'rejected'), 0) AS rejected,
       ROUND(100 * SUM(a.status = 'approved') / NULLIF(SUM(a.status <> 'pending'), 0), 1) AS approval_rate_pct
FROM users u LEFT JOIN organizer_applications a ON a.user_id = u.user_id
WHERE u.created_at >= %s AND u.created_at < %s
GROUP BY YEAR(u.created_at), MONTH(u.created_at)
ORDER BY reg_year, reg_month;
```

Logic: the LEFT JOIN keeps users without applications, so `new_users` counts every sign-up; a user with
several applications would be counted several times, hence `COUNT(DISTINCT …)`. The approval rate leaves
pending applications out, and NULLIF avoids a division by zero when nothing was decided yet (shown as
"–"). Input: a half-open date range (`from` inclusive, `to` exclusive), checked in Python: both must be
dates, `to` after `from`, at most five years; default the last 12 months. The page adds a total row
computed from the returned rows.

![Figure 18](screenshots/accounts_q02_db.png)
*Figure 18. Q-02 for September–December 2026 in the MySQL client.*

![Figure 19](screenshots/accounts_q02_statistics.png)
*Figure 19. The Statistics page (admin) for the same range. November and December sign-ups have only
pending applications, so no approval rate yet.*

![Figure 20](screenshots/accounts_q02_error.png)
*Figure 20. An end date before the start date is refused with a message; the query is not run.*

#### Q-03: organizer directory — `GET /auth/organizers`, `organizers()`

```sql
SELECT op.user_id, op.organization_name, op.website,
       (SELECT COUNT(*) FROM events e WHERE e.organizer_id = op.user_id
        AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events,
       (SELECT COUNT(*) FROM follows f JOIN users fu ON fu.user_id = f.user_id AND fu.is_active = TRUE
        WHERE f.organizer_id = op.user_id) AS followers
FROM organizer_profiles op JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'approved' AND u.is_active = TRUE
ORDER BY followers DESC, op.organization_name
LIMIT %s;
```

Logic: only approved organizers whose account is active; revoked ones never appear. Each count is a
separate correlated subquery, because joining both `events` and `follows` would multiply the rows
(followers × events). Only followers whose account is active are counted, the same rule as the social
module's pages and the home page, so a suspended follower does not change the number on one page only. Input: the list size (10). The page is public and links each organizer to the
social module's organizer page, where a logged-in user can follow them.

![Figure 21](screenshots/accounts_q03_db.png)
*Figure 21. Q-03 in the MySQL client (top 5).*

![Figure 22](screenshots/accounts_q03_organizers.png)
*Figure 22. The public Organizers page (viewed while logged out).*

#### Q-04: may the account be deleted? — `POST /auth/account/delete`, `delete_account()`

```sql
SELECT NOT (EXISTS (SELECT 1 FROM orders o WHERE o.user_id = %s)
         OR EXISTS (SELECT 1 FROM venues v WHERE v.created_by = %s)
         OR EXISTS (SELECT 1 FROM events e WHERE e.organizer_id = %s)
         OR EXISTS (SELECT 1 FROM organizer_applications r WHERE r.reviewed_by = %s)) AS can_hard_delete;
```

Logic: these are exactly the references with ON DELETE RESTRICT (or history that the reports need). EXISTS
stops at the first matching row, so the check is fast even for a user with many orders. The SQL file
version also returns the four reasons separately. Input: the logged-in user's id. Output 1 → DELETE,
0 → anonymize (Section 4.2, D).

![Figure 23](screenshots/accounts_q04_db.png)
*Figure 23. Q-04 for four users: the admin has review decisions, organizer 3 has venues and events,
user 87 has orders, and only user 6 could be deleted physically.*

#### Q-05: consistency audit — `GET /admin/users/audit` (page by Ufuk Talha Can Güngör)

```sql
SELECT u.user_id, u.role, op.status AS profile_status, 'organizer without approved profile' AS problem
FROM users u LEFT JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.role = 'organizer' AND (op.user_id IS NULL OR op.status <> 'approved')
UNION ALL
SELECT u.user_id, u.role, op.status, 'approved profile but user is not organizer'
FROM organizer_profiles op JOIN users u ON u.user_id = op.user_id
WHERE op.status = 'approved' AND u.role <> 'organizer'
UNION ALL
SELECT op.user_id, u.role, op.status, 'profile without an approved application'
FROM organizer_profiles op JOIN users u ON u.user_id = op.user_id
WHERE NOT EXISTS (SELECT 1 FROM organizer_applications a
                  WHERE a.user_id = op.user_id AND a.status = 'approved');
```

Logic: the rules between `users.role`, the profile and the applications (Section 3.2) span tables, so no
CHECK can express them. Each branch is an anti-join that lists the rows breaking one rule. Expected output
on a consistent database: no rows. It is also run at the end of the accounts tests.

![Figure 24](screenshots/accounts_q05_db.png)
*Figure 24. Q-05 on the full dataset: empty set.*

![Figure 25](screenshots/accounts_q05_audit.png)
*Figure 25. The admin audit page reports no inconsistency.*

## 5. Flask architecture (accounts part)

### 5.1 Files

| File | Content |
|---|---|
| `app/auth/routes.py` | Blueprint `auth` (URL prefix `/auth`): all routes below, CSRF check, session refresh, Q-01–Q-04 |
| `app/auth/decorators.py` | `login_required`, `role_required(*roles)`, used by every module |
| `app/templates/auth/` | `register`, `login`, `account`, `organizer_apply`, `applications`, `statistics`, `organizers` |
| `app/templates/base.html` | Shared layout; role-based menu entries (Organizers, Applications, Statistics, Become an organizer) |
| `sql/accounts_crud.sql`, `sql/accounts_queries.sql` | The module's CRUD statements and Q-01–Q-05, runnable in the MySQL client |
| `scripts/generate_users_data.py` | Generates `sql/generated_users_data.sql` (Section 6.2) |
| `tests/test_accounts_module.py` | 153 checks: constraints, life cycle, concurrency (also closing an account during a purchase), every page, the 500 page |

### 5.2 Transactions and raw SQL

Single writes use `execute()`; multi-statement operations use `transaction()`, which commits only if every
statement succeeds and rolls back on any exception. Operations that read a row and then decide use a
locking read first (`SELECT … FOR UPDATE`): applying (lock the user), reviewing (lock the application),
revoking (lock the profile) and deleting (lock the user). Where a rule can be written into the statement
itself it is (`… AND status = 'pending'`, `… AND NOT EXISTS (upcoming events)`), so a lost race changes
0 rows instead of breaking a rule. Database errors that the user can cause (UNIQUE violations) are caught
as `IntegrityError` and shown as messages; nothing is half-written because the transaction is rolled back.

### 5.3 Routes

| Route / method | View function / page | FR ID / role | DB operation / query ID |
|---|---|---|---|
| `/auth/register` (GET, POST) | `register` / register.html | FR-01 / guest | INSERT users |
| `/auth/login` (GET, POST) | `login` / login.html | FR-02 / guest | SELECT users |
| `/auth/logout` (GET) | `logout` | FR-02 / logged in | — |
| `/auth/account` (GET) | `account` / account.html | FR-03, FR-04 / logged in | SELECT users, organizer_profiles, organizer_applications |
| `/auth/account/name` (POST) | `change_name` | FR-03 / logged in | UPDATE users |
| `/auth/account/password` (POST) | `change_password` | FR-03 / logged in | SELECT, UPDATE users |
| `/auth/account/deactivate` (POST) | `deactivate` | FR-03 / logged in (not admin) | UPDATE users |
| `/auth/account/delete` (POST) | `delete_account` | FR-03 / logged in (not admin) | Q-04; DELETE or anonymizing UPDATE (transaction) |
| `/auth/organizer-apply` (GET, POST) | `organizer_apply` / organizer_apply.html | FR-04 / logged in; POST attendee | SELECT; INSERT organizer_applications (transaction) |
| `/auth/applications` (GET) | `applications` / applications.html | FR-04, FR-07 / admin | Q-01; SELECT organizers, recent decisions |
| `/auth/applications/<user_id>/<no>/<approve\|reject>` (POST) | `review_application` | FR-04 / admin | UPDATE organizer_applications; INSERT/UPDATE organizer_profiles; UPDATE users (transaction) |
| `/auth/organizers/<user_id>/revoke` (POST) | `revoke_organizer` | FR-07 / admin | UPDATE organizer_profiles, users (transaction) |
| `/auth/statistics` (GET) | `statistics` / statistics.html | FR-08 / admin | Q-02 |
| `/auth/organizers` (GET) | `organizers` / organizers.html | FR-17 / everyone | Q-03 |
| `/admin/users/audit` (GET) | `admin.user_audit` (Ufuk) | FR-07 / admin | Q-05 |

### 5.4 Application flow

A form in a Jinja template posts to a view function; the view validates the input in Python, runs the
parameterized SQL through `app/db.py`, stores a flash message and redirects (POST/redirect/GET), so
reloading the page never repeats the change. The next page reads the new state from the database. The
complete flow of my module, as in Sections 4.2 and 4.4: register (Figures 1–3) → log in → account page
(Figure 4) → apply (Figures 5–6) → admin reviews with Q-01 (Figures 7, 17) and approves (Figures 8–9) →
the user is now an organizer (the events module lets them create events) → an organizer with events cannot
be revoked (Figures 10–11), one without events can (Figures 12–13) → the account is deleted or anonymized
according to Q-04 (Figures 14–15, 23). Q-02 and Q-03 (Figures 19, 22) show the result of these steps
across all users.

### 5.5 Authentication and authorization

- **Passwords**: stored only as a salted scrypt hash (`werkzeug.security.generate_password_hash`),
  checked with `check_password_hash`; the login error does not say whether the e-mail exists.
- **Sessions**: Flask's signed session cookie, `HttpOnly`, `SameSite=Lax`, 30 minutes of inactivity
  (`PERMANENT_SESSION_LIFETIME`). On login the old session is cleared (no session fixation).
- **Fresh role on every request**: `refresh_session_user()` (`before_app_request`) reads `role` and
  `is_active` from `users` on each request, so a suspension, deletion or role change by an admin takes
  effect at the next click, not at the next login.
- **Protected routes**: `login_required` redirects guests to the login page with `next=`; `role_required`
  returns 403 for the wrong role. The `next` value is accepted only as a path on this site (no open
  redirect: values with `//`, a backslash or control characters are ignored).
- **CSRF**: every POST form of a logged-in user carries a per-session token; a POST without the right
  token gets 403. Login and registration do not act on an account and have none.
- **Data access**: the account pages use the id from the session; an admin cannot review their own
  application (`reviewed_by <> user_id` is also a CHECK).

![Figure 26](screenshots/accounts_guest_redirect.png)
*Figure 26. A guest opening `/auth/account` is sent to the login page.*

![Figure 27](screenshots/accounts_attendee_403.png)
*Figure 27. An attendee opening the admin review page gets 403.*

## 6. Setup, data and challenges

### 6.1 Setup notes for this module

Nothing beyond the team setup in `README.md` (fresh clone → `pip install -r requirements.txt` → `.env` →
`schema.sql` and `data.sql`, or the full demo dataset in the order given in the README). Demo accounts,
password `DemoPass123!`: `admin@example.com` (admin), `mehmet.kaya@example.com` (organizer),
`ayse.yilmaz@example.com` (attendee). Tests: `python tests/test_accounts_module.py` (readable report) or
`python -m pytest tests/test_accounts_module.py`; the test file builds and drops its own database
`data_menders_test`.

### 6.2 Final data population

| Table | Source / method | Actual rows (full dataset) | Script / consistency notes |
|---|---|---|---|
| users | `sql/data.sql` (40 hand-written demo and edge-case accounts) + generator | 40 + 3,000 = 3,040 (3 admins, 69 organizers, 2,968 attendees; 64 deactivated, 44 deleted) | `scripts/generate_users_data.py`, fixed seed 150240093; Turkish names; deleted accounts anonymized exactly as the application does |
| organizer_applications | same | 8 + 215 = 223 (74 approved, 41 rejected, 108 pending) | applied after sign-up, reviewed after applying, never by the applicant, at most one pending per user; sign-ups of the last 45 days only pending |
| organizer_profiles | same | 4 + 70 = 74 (69 approved, 5 revoked) | only for users with an approved application; revoked ones are attendees again |

All generated timestamps of these three tables are before the common snapshot 2026-12-09 18:00. The orders, events and social
generators read these users, so they are loaded in the README order. The script asserts every rule while
it generates, and the twelve team consistency checks and Q-05 return no violations on the full dataset.

### 6.3 Challenges and solutions

| Challenge | Solution / design decision | Result / remaining limitation |
|---|---|---|
| TA feedback: re-applying overwrote the decision, revoking was impossible to record | Weak entity `organizer_applications` + profile status approved/revoked (Sections 2.5, 3.3) | Full history; `events`/`follows` keep their FK to the profile |
| One pending application per user cannot be a plain UNIQUE (decided rows repeat) | Functional UNIQUE index on `CASE WHEN status='pending' THEN user_id END` | Enforced by MySQL; a double submission becomes a message |
| Two admins deciding the same application at once | `SELECT … FOR UPDATE` + `AND status = 'pending'` in the UPDATE; tested with two threads | The second admin sees "already reviewed" |
| Deleting a user with orders breaks foreign keys (RESTRICT) and reports | Q-04 chooses DELETE or anonymization in one transaction | Personal data is removed either way; anonymized rows stay inactive |
| Role in the session could be stale after an admin change | Read role and `is_active` from the database on every request | One extra primary-key SELECT per request |
| Edge-case review (10–11 Dec): open redirect, HTTP 500 on long input, no CSRF on account forms | `safe_next`, length checks, CSRF tokens | Covered by tests |
| Q-02 showed no applications for the newest months | Generator gives recent sign-ups pending applications, without changing other files | Recent applications are all still pending (no approval rate for those months) |

#### Tests

`tests/test_accounts_module.py` loads `schema.sql` and `data.sql` into its own database and runs 145
checks: every CHECK and key of the three tables, the application life cycle (apply, reject, re-apply,
approve, revoke, approve again), Q-01–Q-05 against expected values, two threads approving the same
application, and every page of the module with the three roles (including CSRF, open redirect, long
input, Q-02 totals against SQL, revoked organizers missing from Q-03).

![Figure 28](screenshots/accounts_tests.png)
*Figure 28. The accounts tests: 6 test functions, 153 checks, all passing.*

## 7. Individual contribution

| Member / student ID | GitHub username | Tables / FR IDs | Implemented work / query IDs |
|---|---|---|---|
| Demir Demirtaş / 150240093 | `Demir-Demirtas` | users, organizer_applications, organizer_profiles / FR-01–FR-04, FR-07 (review, revoke), NFR-01, NFR-02 | Schema and redesign of the three tables; base and generated user data; registration, login, sessions, access decorators, CSRF; account, application, review, revoke, statistics and organizer-directory pages; Q-01–Q-05; 145 test checks; Chen/EER diagram of the whole system; integration of the team's pull requests, edge-case reviews and the team reports as leader |
