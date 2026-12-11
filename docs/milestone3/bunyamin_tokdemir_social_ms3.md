# Milestone 3: Social module (follows, favorites)

Responsible member: Bünyamin Tokdemir (GitHub `tokdemir24`) · FR-17 – FR-20, NFR-09, NFR-10 · branch `social`

This is my part of the team's Milestone 3 report. Section numbers in brackets refer to the
Milestone 3 template.

## 1. What was implemented

| Part | Files |
|---|---|
| Tables and constraints [2, 3] | `sql/schema.sql` (follows, favorites) |
| Sample data [4] | `sql/data.sql`, social section, written by `scripts/generate_social_data.py` |
| Raw SQL scripts [6] | `sql/social_crud.sql`, `sql/social_queries.sql` |
| Flask routes [7] | `app/social/routes.py` (blueprint `social`, prefix `/social`) |
| Pages | `app/templates/social/` (feed, favorites, following, organizer, dashboard, `_macros`) and the shared `base.html` navigation |
| Tests | `tests/test_social_module.py` (20 tests) |

## 2. Database implementation [2, 3]

Both tables are implemented exactly as approved in Milestone 2 (`sql/schema.sql`, section
"Bünyamin Tokdemir"). Status: **Implemented**.

```sql
CREATE TABLE follows
 (user_id       INT       NOT NULL,
  organizer_id  INT       NOT NULL,
  created_at    DATETIME  NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, organizer_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE,
  FOREIGN KEY (organizer_id) REFERENCES organizer_profiles (user_id) ON DELETE CASCADE,
  CHECK (user_id <> organizer_id),
  INDEX idx_follows_organizer (organizer_id)
 ) ENGINE=InnoDB;

CREATE TABLE favorites
 (user_id     INT       NOT NULL,
  event_id    INT       NOT NULL,
  created_at  DATETIME  NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, event_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE,
  FOREIGN KEY (event_id) REFERENCES events (event_id) ON DELETE CASCADE,
  INDEX idx_favorites_event (event_id),
  INDEX idx_favorites_user_created (user_id, created_at, event_id)
 ) ENGINE=InnoDB;
```

| Table / column | Key or constraint | Business rule |
|---|---|---|
| follows (user_id, organizer_id) | Composite PK | A user follows an organizer at most once (resolves the M:N User–Organizer). |
| follows.organizer_id | FK → organizer_profiles(user_id), CASCADE | Only accounts that were approved as organizers can be followed. |
| follows | CHECK (user_id <> organizer_id) | No self-follows. |
| favorites (user_id, event_id) | Composite PK | An event is saved at most once per user (resolves the M:N User–Event). |
| favorites.event_id | FK → events(event_id), CASCADE | A favorite cannot point to a missing event; deleting an unsold event removes its favorites. |
| all columns | NOT NULL; created_at DEFAULT CURRENT_TIMESTAMP | Every row has both parents and a creation time. |

Rules that depend on the current state of other tables (organizer still approved and active, event
published and upcoming, row owned by the logged-in user) are checked in the SQL of the routes,
because a CHECK constraint cannot read other rows.

### Constraint verification [3.3]

From `tests/test_social_module.py::test_constraints` and `::test_cascades` (run on a throw-away
copy, all changes rolled back):

| Test | SQL | Expected | Actual |
|---|---|---|---|
| Duplicate follow | `INSERT INTO follows VALUES (2, 3)` | rejected | 1062 Duplicate entry |
| Unknown user | `INSERT INTO follows VALUES (999, 3)` | rejected | 1452 FK fails |
| Follow a non-organizer | `INSERT INTO follows VALUES (2, 5)` | rejected | 1452 FK fails (user 5 has no profile) |
| Self-follow | `INSERT INTO follows VALUES (4, 4)` | rejected | 3819 Check constraint violated |
| NULL user | `INSERT INTO follows VALUES (NULL, 3)` | rejected | 1048 Column cannot be null |
| Duplicate favorite | `INSERT INTO favorites VALUES (2, 11)` | rejected | 1062 Duplicate entry |
| Unknown event | `INSERT INTO favorites VALUES (2, 9999)` | rejected | 1452 FK fails |
| Delete a user | `DELETE FROM users WHERE user_id = <new user>` | follows and favorites removed | 0 rows left |
| Delete an unsold event | `DELETE FROM events WHERE event_id = 30` | its favorites removed | 0 rows left |

## 3. Sample data [4]

| Table | Method | Inserted rows |
|---|---|---|
| follows | `scripts/generate_social_data.py`, Python `random`, fixed seed 20261209 | 67 in `data.sql`, 9,970 in `generated_social_data.sql` (10,037 in total) |
| favorites | same script | 136 in `data.sql`, 20,137 in `generated_social_data.sql` (20,273 in total) |

How the generator works: it reads the parent rows from a database loaded with `schema.sql` and
`data.sql`, then rewrites only the social section of `data.sql` with explicit `INSERT … VALUES`
rows, so `data.sql` stays a plain SQL file that anyone can load and review. Popularity is uneven
(log-normal weights per organizer and event), and the number of rows per user follows a skewed
distribution, so some users are very active and others are not. With `--output` the same script
writes a separate bulk file for a large demo database, with `--target-follows` and
`--target-favorites` setting the totals.

The bulk file `sql/generated_social_data.sql` is built on top of the team's other generated files
(users 41–3040, events 31–5030, orders and tickets) and is loaded last:

```bash
python scripts/generate_social_data.py --output sql/generated_social_data.sql --target-follows 10000 --target-favorites 20000
mysql -u root -p data_menders < sql/generated_social_data.sql
```

It holds 9,970 follows and 20,137 favorites from 2,826 generated attendees, on 69 approved organizers
and 4,682 events; 16,634 favorites are on events after the snapshot time. Together with the rows in
`data.sql` the database has 10,037 follows and 20,273 favorites, the volume planned in Milestone 2
(about 10,000 and 20,000). An attendee follows 3.7 organizers and saves 7.2 events on average (at most
15 and 37). The file follows the same rules as the rows in `data.sql`, and the same command on the same
parent data rebuilds it byte for byte.

```bash
mysql -u root -p < sql/schema.sql
mysql -u root -p data_menders < sql/data.sql
python scripts/generate_social_data.py
```

Consistency rules the data follows (checked by `test_sample_data_*`):

- Followers and savers are only the active attendees 2 and 11–40. Users 5–8 are never used (README ID plan).
- Only approved, active organizers (3, 4, 9, 10) are followed, and nobody follows themselves.
  Followers per organizer: 13, 19, 25 and 10.
- Only published (127) or cancelled (9) events are saved, never drafts. 98 favorites are on events after
  the snapshot time.
- Every `created_at` comes after the user registered and after the organizer's approval or the event's
  creation. Every favorite comes before the event started or was cancelled, and before the snapshot
  time 2026-12-08 22:00. The timestamps differ, so "newest first" ordering is meaningful.
- 29 of the 31 attendees follow 1–4 organizers; all 31 have saved 1–8 events. Organizers whose events a
  user saved are more likely to be followed.
- Demo account `ayse.yilmaz@example.com` (user 2) has fixed rows: it follows 3, 4 and 9 and has 6 saved
  events, one of them cancelled. Its feed shows events of 3, 4 and 9, and its recommendations show
  organizer 10's events in the saved categories.

## 4. Routes and the SQL they run [6, 7]

All SQL is raw and parameterized with `%s` (NFR-06). Every POST form carries a CSRF token, checked
in `protect_social_forms()`.

| Route | Method | View function | FR | Who | DB operation | Status |
|---|---|---|---|---|---|---|
| `/social/feed` | GET | `feed()` | FR-19 | logged-in user | Q-S1 (followed organizers' upcoming events, 20 per page) + Q-S3 (recommendations) | Implemented |
| `/social/favorites` | GET | `favorites()` | FR-18 | owner | Q-S2, newest first, 20 per page | Implemented |
| `/social/favorites/<event_id>` | POST | `save_event()` | FR-18 | logged-in user | INSERT … SELECT: only upcoming published events of other approved, active organizers | Implemented |
| `/social/favorites/<event_id>/remove` | POST | `remove_event()` | FR-18 | owner | DELETE keyed by the session user | Implemented |
| `/social/following` | GET | `following()` | FR-17 | owner | followed organizers + organizers to discover | Implemented |
| `/social/follow/<organizer_id>` | POST | `follow()` | FR-17 | logged-in user | INSERT … SELECT: approved active organizer, not self, no duplicate | Implemented |
| `/social/unfollow/<organizer_id>` | POST | `unfollow()` | FR-17 | owner | DELETE keyed by the session user | Implemented |
| `/social/organizers/<organizer_id>` | GET | `organizer()` | FR-17 | everyone | profile, active follower count, upcoming events | Implemented |
| `/social/dashboard` | GET | `dashboard()` | FR-20 | approved organizer | Q-S4, Q-S5, Q-S6 filtered by the session organizer | Implemented |

Example route, follow (FR-17):

```python
@bp.route("/follow/<int:organizer_id>", methods=["POST"])
@login_required
def follow(organizer_id):
    uid = session["user_id"]
    try:
        changed = _write(FOLLOW, (organizer_id, uid))      # INSERT … SELECT, one transaction
    except IntegrityError:                                  # same pair from a second tab
        changed = 0
    ...
    if changed:
        flash("You are now following this organizer.", "success")
    elif organizer_id == uid:
        flash("You cannot follow yourself.", "warning")
    elif <already following>:
        flash("You already follow this organizer.", "info")
    else:
        abort(404)                                          # no approved, active organizer
```

```sql
INSERT INTO follows (user_id, organizer_id)
SELECT u.user_id, op.user_id
FROM users u
JOIN organizer_profiles op ON op.user_id = %s
JOIN users owner ON owner.user_id = op.user_id
WHERE u.user_id = %s AND u.is_active = TRUE
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND u.user_id <> op.user_id
  AND NOT EXISTS (SELECT 1 FROM follows f WHERE f.user_id = u.user_id AND f.organizer_id = op.user_id)
```

Application flow (FR-20): `GET /social/dashboard` → `role_required("organizer")` → the profile must
still be `approved` (else 403) → Q-S5, Q-S4 and Q-S6 run with the session user's id → `_build_dashboard()`
groups the per-ticket-type rows by event and adds totals → `dashboard.html`.

### Complex queries (Q-S1 … Q-S6 = report Q-20 … Q-25)

| ID | Purpose | Techniques |
|---|---|---|
| Q-S1 | Feed: upcoming events of followed organizers | 6-table JOIN, status, approval and date filters, ORDER BY start_time, event_id, LIMIT/OFFSET |
| Q-S2 | Saved events, newest first | JOIN, ownership filter, computed `organizer_available` and `is_past` flags |
| Q-S3 | Recommendations from saved categories | EXISTS + two NOT EXISTS; excludes saved events, followed organizers and the user's own events |
| Q-S4 | Sales, revenue, seats, check-ins per ticket type | LEFT JOINs with the paid filter in ON, COUNT, conditional SUM, COALESCE, NULLIF, GROUP BY |
| Q-S5 | Favorites per event and follower count | two correlated COUNT subqueries (avoids row multiplication) |
| Q-S6 | Saved but not bought: upcoming events whose savers hold no paid ticket yet, with the conversion rate | derived table with a correlated EXISTS on event and user, GROUP BY, HAVING, conditional aggregation |

## 5. Changes since Milestone 2

| Component | M2 design | Implemented | Reason |
|---|---|---|---|
| Q-S2 saved list | Hid events whose organizer was suspended or revoked | Shows them with an "Organizer unavailable" badge | Users can see and remove every row they own, as stated in the M2 design. |
| Q-S3 recommendations | Excluded saved events and followed organizers | Also excludes the user's own events | Organizers are not recommended their own events. |
| Q-S4 | Ordered by event_id | Ordered by start_time DESC; also returns price and start_time | Newest events first on the dashboard. |
| Saving | Any published event | Only upcoming published events of other organizers can be saved; past and cancelled ones stay in the list | Saving an event that is already over, or one's own event, has no use. |
| Q-S6 (Q-25) | Upcoming events with no paid ticket | Upcoming events saved by users who have not bought a ticket, with the conversion rate | Q-13 in the events module already lists events without sales; Q-S6 now adds a measure that only the social data can give. |
| Sample data | Small fixture built inside `data.sql` | Explicit, timestamped rows from `scripts/generate_social_data.py` | Follows the team's sample-data ID plan and gives realistic creation times. |
| `social_crud.sql` | Demo pair fixed to user 11 / organizer 10 | Demo pair chosen dynamically; only rows the script created are deleted | The script works with any sample data and always restores it. |
| FR-17 organizer page | — | `/social/organizers/<id>` | M1 FR-17 asks for a public organizer page with upcoming events and follower count. |

No table or column changed.

## 6. Testing

`python -m pytest tests/test_social_module.py -v` builds `data_menders_social_test` from `schema.sql`
and `data.sql`, runs 21 tests and drops the database at the end:

- **Sample data:** follows the README ID plan, consistent timestamps, the demo user's rows.
- **Bulk file:** in a second throw-away database (`data_menders_social_bulk_test`) with all generated
  files loaded, the generator rebuilds `generated_social_data.sql` byte for byte, the file adds exactly the
  rows its header states, and every row follows the same rules.
- **Constraints and cascades:** the table in section 2.
- **`social_crud.sql`:** runs end to end and ends with `follows_unchanged = 1, favorites_unchanged = 1`.
- **Q-S1 … Q-S6** are checked against independent counts:
  - Q-S1 returns exactly the followed organizers' upcoming events.
  - Q-S2 keeps events of a suspended organizer.
  - Q-S3 returns [12, 16, 20, 24] for user 2 and never an organizer's own events.
  - Q-S4 matches the paid-ticket count, revenue and remaining seats for every ticket type, including zero-sales rows.
  - Q-S5 counts are not multiplied.
  - Q-S6 matches an independent count of savers with and without a paid ticket, for every organizer.
- **Routes:**
  - Guests are redirected to login and can see organizer pages.
  - CSRF is checked (403 without a token).
  - Duplicate follows and self-follows are refused; draft, past, cancelled, unknown and own events can't be saved.
  - Nobody can remove another user's favorite.
  - Open redirects are refused.
  - Paging works (page 2 of a 26-item list shows 6 items).
  - The dashboard returns 403 for attendees and for a revoked organizer, shows only the organizer's own events, and its revenue matches the database.
  - Two simultaneous follows of the same organizer from two tabs produce one row and no HTTP 500.

Also checked manually on desktop and at 375 px width (NFR-10): no horizontal page scrolling, and the
dashboard table scrolls inside its own container.

## 7. Screenshots

| Figure | Page | File |
|---|---|---|
| S-1 | Feed, logged in as user 2 (Q-S1) | `screenshots/social_feed.jpg` |
| S-2 | Recommendations below the feed (Q-S3) | `screenshots/social_recommendations.jpg` |
| S-3 | Saved events with Cancelled / Past badges (Q-S2) | `screenshots/social_saved_events.jpg` |
| S-4 | Organizers followed and organizers to discover | `screenshots/social_following.jpg` |
| S-5 | Public organizer page with follower count | `screenshots/social_organizer_page.jpg` |
| S-6 | Organizer dashboard of organizer 3 (Q-S4 – Q-S6) | `screenshots/social_dashboard.jpg` |
| S-7 | Dashboard at 375 px width | `screenshots/social_dashboard_mobile.jpg` |
