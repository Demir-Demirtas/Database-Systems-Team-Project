# Milestone 4: Social module (follows, favorites)

Responsible member: Bünyamin Tokdemir (150240709, GitHub `tokdemir24`) · FR-17 to FR-20, NFR-09, NFR-10 · branch `social`

This is my part of the team's final report. The section numbers are those of the Milestone 4
template. Q-20 to Q-25 are called Q-S1 to Q-S6 in my SQL files and in `app/social/routes.py`. Unless a
section says otherwise, the outputs below come from the sample data (`schema.sql` and `data.sql`);
section 6.3 also measures the pages on the full demo dataset.

## 2.4 ER-to-relational mapping and final schema

In the Chen diagram (`docs/milestone4/chen_er_diagram.png`) FOLLOW and FAVORITE are weak entities.
A follow exists only together with the user who gives it and the organizer who receives it, and a
favorite only together with the user and the event. Neither has a key of its own, and each has one
attribute of its own, `created_at`.

| ER component | Resulting table(s) | Mapping explanation |
|---|---|---|
| FOLLOW (weak entity) | `follows` | One row per follow. Its key is made of the keys of its two owners, so the primary key is `(user_id, organizer_id)`. `created_at` is its own attribute. |
| User GIVES Follow (identifying, 1:N) | `users`, `follows` | `follows.user_id` is a NOT NULL foreign key to `users`, part of the primary key. ON DELETE CASCADE: a follow cannot exist without its user. |
| Organizer RECEIVES Follow (identifying, 1:N) | `organizer_profiles`, `follows` | `follows.organizer_id` is a NOT NULL foreign key to `organizer_profiles(user_id)`, part of the primary key. Pointing to the profile, not to `users`, means only accounts that were approved as organizers can be followed. ON DELETE CASCADE. |
| FAVORITE (weak entity) | `favorites` | One row per saved event. Primary key `(user_id, event_id)`, own attribute `created_at`. |
| User SAVES Favorite (identifying, 1:N) | `users`, `favorites` | `favorites.user_id` is a NOT NULL foreign key, part of the primary key, ON DELETE CASCADE. |
| Event MARKS Favorite (identifying, 1:N) | `events`, `favorites` | `favorites.event_id` is a NOT NULL foreign key, part of the primary key, ON DELETE CASCADE. An event with sold tickets cannot be deleted (`tickets` references its ticket types with ON DELETE RESTRICT), so only an event without sales can take its favorites with it. |
| Derived attributes (follower count, favorite count, conversion rate) | none | Calculated by Q-24, Q-25 and the organizer page, not stored (section 3.2). |

Seen from the users, the two tables connect users with organizers and users with events
many-to-many. Each row is also a fact with its own time that exists only with both owners, which is
why the diagram shows FOLLOW and FAVORITE as weak entities (section 2.5).

```sql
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
```

| Constraint | Business rule | Checked by |
|---|---|---|
| Composite primary keys | A user follows an organizer once and saves an event once. | `INSERT INTO follows (user_id, organizer_id) VALUES (2, 3)` → error 1062 |
| `CHECK (user_id <> organizer_id)` | Nobody follows themselves. | `INSERT INTO follows (user_id, organizer_id) VALUES (4, 4)` → error 3819 |
| FK to `organizer_profiles` | Only approved (or formerly approved) organizers can be followed. | `INSERT INTO follows (user_id, organizer_id) VALUES (2, 5)`, user 5 has no profile → error 1452 |
| FK to `events` | A favorite cannot point to a missing event. | `INSERT INTO favorites (user_id, event_id) VALUES (2, 9999)` → error 1452 |
| NOT NULL, `DEFAULT CURRENT_TIMESTAMP` | Every row has both owners and a time. | `INSERT INTO follows (user_id, organizer_id) VALUES (NULL, 3)` → error 1048 |
| `idx_follows_organizer`, `idx_favorites_event` | The primary keys start with `user_id`; these indexes serve "followers of an organizer" and "savers of an event" (Q-24, Q-25). | |
| `idx_favorites_user_created` | Holds the filter and sort columns of the saved list, newest first (Q-21). A user has a few dozen saved events at most; reading them and sorting them takes 7 ms on the full data (section 6.3). | |

Rules that depend on the current state of other rows (the organizer is still approved and active, the
event is published and upcoming) cannot be CHECK constraints, because a CHECK cannot read other rows.
The INSERT statements check them (section 4.2).

## 2.5 Changes from previous milestones

| Component | Previous version | Final version | Reason |
|---|---|---|---|
| ER diagram (M3) | Follow and Favorite as entities with two 1:N relationships (crow's-foot diagram) | FOLLOW and FAVORITE as Chen weak entities | Each row exists only with both owners and has no key of its own. The tables did not change. |
| Page design (M3) | Plain Bootstrap pages | The team's common theme (by Demir Demirtaş) | The SQL and the routes of the social pages did not change. |
| Q-25 (M2) | Upcoming events without sales | Upcoming events saved by users who have not bought a ticket, with the conversion rate | TA feedback: the old query repeated Q-13 of the events module. |
| Saving (M2) | Any published event | Only upcoming, published events of other approved, active organizers | Saving an event that is over, cancelled or one's own has no use. Saved events that later end or are cancelled stay in the list. |
| Q-21 (M2) | Hid events of organizers who were suspended or revoked | Shows them, marked "Organizer unavailable" | A user can always see and remove their own rows. |
| Q-22 (M2) | Excluded saved events and followed organizers | Also excludes the user's own events | Organizers are not recommended their own events. |
| Organizer page (M2) | none | `/social/organizers/<id>` | FR-17 asks for a public page with the upcoming events and the follower count. |

## 3. Normalization

### 3.1 Functional dependencies and keys

| Relation | Candidate key(s) | Functional dependencies |
|---|---|---|
| follows | `{user_id, organizer_id}` | `user_id, organizer_id → created_at` |
| favorites | `{user_id, event_id}` | `user_id, event_id → created_at` |

Prime attributes: `user_id` and `organizer_id` in follows; `user_id` and `event_id` in favorites.
`created_at` is the only non-prime attribute.

Dependencies that do **not** hold, from the business rules:

- `user_id → organizer_id` and `organizer_id → user_id`: a user follows many organizers and an
  organizer has many followers. The same holds for users and events in favorites.
- `user_id → created_at` or `organizer_id → created_at`: the time belongs to one follow, not to the
  user or the organizer alone.
- `user_id, created_at → organizer_id`: nothing stops a user from following two organizers in the
  same second, for example from two tabs.
- `CHECK (user_id <> organizer_id)` is a constraint on one row, not a functional dependency.

### 3.2 Normal form analysis

| Relation | Normal form | Justification |
|---|---|---|
| follows | BCNF | 1NF: every column holds one value, and a user's follows are separate rows, not a list in `users`. 2NF: `created_at` depends on the whole key; neither `user_id` nor `organizer_id` alone determines it. 3NF and BCNF: the only determinant is `{user_id, organizer_id}`, the candidate key. |
| favorites | BCNF | Same reasoning with `{user_id, event_id}`. The event's title, organizer and category are not copied into the table; they are read from `events` with a join. |

**Values that are not stored.** Storing them would add dependencies on rows of other tables:

| Value | Depends on | Calculated in |
|---|---|---|
| Follower count of an organizer | the organizer's rows in `follows` | organizer page, Q-24, Q-03 |
| Favorite count of an event | the event's rows in `favorites` | Q-24 |
| Conversion rate of an event | `favorites`, `orders`, `tickets` | Q-25 |
| "Organizer unavailable" | `organizer_profiles.status`, `users.is_active` | Q-21, following list |
| Category of a saved event | `event_id → category_id` | Q-22 (join with `events`) |

A `follower_count` column in `organizer_profiles` would have to be changed with every follow and
unfollow, and two follows at the same moment could leave it wrong. Counting the rows gives the right
number every time, and the indexes keep it fast (section 6.3).

### 3.3 Normalization process

The two tables came from the ER diagram, so no existing table had to be split. To show why the design
has separate tables, this is one table that stores a user's saved events with everything a page shows
about them:

```
SAVED(user_id, event_id, saved_at,
      event_title, category_id, organizer_id, organization_name,
      followed_at)                                  -- when the user followed the event's organizer
Candidate key: {user_id, event_id}
```

| Problem dependency | Why it is a problem | Step | Result |
|---|---|---|---|
| `user_id, organizer_id → followed_at` | `{user_id, organizer_id}` is not a key of SAVED. A follow would be repeated for every saved event of that organizer, unfollowing would change many rows, and a follow without a saved event could not be stored at all. | Move it to its own relation, keep `organizer_id` for the next steps | **follows**(<u>user_id, organizer_id</u>, created_at) |
| `event_id → event_title, category_id, organizer_id` | Partial dependency on a part of the key (breaks 2NF). The title would be repeated for every user who saved the event. | Move these attributes to their own relation, keep `event_id` | **events**(<u>event_id</u>, title, category_id, organizer_id, …) |
| `organizer_id → organization_name` | Transitive dependency through `event_id` (breaks 3NF). | Move it to the organizer's relation | **organizer_profiles**(<u>user_id</u>, organization_name, …) |
| none left | Only the candidate key is a determinant. | | **favorites**(<u>user_id, event_id</u>, created_at) |

- **Lossless join.** In each step the shared attributes are the key of the new relation:
  `{user_id, organizer_id}` for follows, `event_id` for events and `organizer_id` for the profile.
  Joining the relations back gives exactly the rows of SAVED.
- **Dependency preservation.** Every dependency above can be checked inside one relation. The rules
  "an organizer does not follow themselves" and "only upcoming, published events can be saved" are
  not functional dependencies; the first is a CHECK constraint and the second is checked by the
  INSERT (section 4.2).

## 4. SQL queries and CRUD

### 4.1 CRUD operations

| Operation / FR ID | C/R/U/D | Role / route | Tables | Responsible member |
|---|---|---|---|---|
| Follow an organizer / FR-17 | C | Logged-in user, not the organizer / `POST /social/follow/<organizer_id>` | follows (reads users, organizer_profiles) | Bünyamin Tokdemir |
| Save an event / FR-18 | C | Logged-in user, not the event's organizer / `POST /social/favorites/<event_id>` | favorites (reads users, events, organizer_profiles) | Bünyamin Tokdemir |
| Organizers I follow / FR-17 | R | Logged-in user / `GET /social/following` | follows, organizer_profiles, users, events | Bünyamin Tokdemir |
| Saved events / FR-18 | R | Logged-in user / `GET /social/favorites` (Q-21) | favorites, events, organizer_profiles, users, venues | Bünyamin Tokdemir |
| Feed and recommendations / FR-19 | R | Logged-in user / `GET /social/feed` (Q-20, Q-22) | follows, favorites, events, organizer_profiles, users, venues, event_categories | Bünyamin Tokdemir |
| Organizer page / FR-17 | R | Everyone, guests too / `GET /social/organizers/<organizer_id>` | organizer_profiles, users, follows, events | Bünyamin Tokdemir |
| Organizer dashboard / FR-20 | R | Approved organizer / `GET /social/dashboard` (Q-23, Q-24, Q-25) | events, ticket_types, tickets, orders, favorites, follows, users | Bünyamin Tokdemir |
| Unfollow / FR-17 | D | The follower / `POST /social/unfollow/<organizer_id>` | follows | Bünyamin Tokdemir |
| Remove a saved event / FR-18 | D | The user who saved it / `POST /social/favorites/<event_id>/remove` | favorites | Bünyamin Tokdemir |

**Why there is no Update.** A row of `follows` or `favorites` holds only the keys of its two owners
and the time it was created. Changing a key would make it a different follow or favorite, which is a
delete and an insert; changing `created_at` would falsify when the user acted. So the module has no
UPDATE, and the application has no edit form for these rows. Following again after an unfollow creates
a new row with a new time. Update is therefore not applicable for this module.

### 4.2 CRUD implementation and evidence

All operations below were done through the application on 2026-12-20, as user 2 (Ayşe Yılmaz,
attendee), user 11 (attendee) and organizer 3. The rows shown are the database contents after each step.
Source: `app/social/routes.py`; the same SQL with session variables is in `sql/social_crud.sql`, which
also runs in the MySQL client and leaves the data unchanged.

Every write is one statement in its own transaction (`_write()`, section 5.2). The INSERTs are
`INSERT … SELECT`: the rules are in the WHERE clause, so the check and the insert happen in one
statement and nothing can change in between. If a rule fails, the statement inserts 0 rows, and the
route then picks the message to show.

#### C: follow an organizer (FR-17) — `follow()`

```sql
INSERT INTO follows (user_id, organizer_id)
SELECT u.user_id, op.user_id
FROM users u
JOIN organizer_profiles op ON op.user_id = %s          -- organizer from the URL
JOIN users owner ON owner.user_id = op.user_id
WHERE u.user_id = %s AND u.is_active = TRUE            -- the session user
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND u.user_id <> op.user_id
  AND NOT EXISTS (SELECT 1 FROM follows f
                  WHERE f.user_id = u.user_id AND f.organizer_id = op.user_id);
```

**Input:** user 2 presses "Follow" on the page of organizer 10, Üsküdar Kitap ve Söyleşi.
**Expected:** one new row; the organizer appears on `/social/following` and their events in the feed.
**Result:** "You are now following this organizer." Back on the organizer page, the follower count is
11 and the button says "Unfollow" (Figure S-2). The new row (Figure S-4):

| user_id | organizer_id | created_at |
|---|---|---|
| 2 | 10 | 2026-12-20 23:48:11 |

**Validation and failure.** In each case below no row is added (`follows` keeps 68 rows):

| Input | Response |
|---|---|
| Follow organizer 10 again | "You already follow this organizer." |
| Organizer 3 follows organizer 3 | "You cannot follow yourself." |
| Follow user 5, an applicant who is not an organizer (no organizer profile) | 404 |
| Organizer id 99999 | 404 |
| The form without its CSRF token | 403 |
| The same follow from two tabs at the same moment | One row, and both requests end with a redirect, not an error page (`test_simultaneous_follows`). If the second INSERT meets the primary key (error 1062), the route treats it as "already following". |

#### C: save an event (FR-18) — `save_event()`

```sql
INSERT INTO favorites (user_id, event_id)
SELECT u.user_id, e.event_id
FROM users u
JOIN events e ON e.event_id = %s
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE u.user_id = %s AND u.is_active = TRUE
  AND e.status = 'published' AND e.start_time > NOW()
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.organizer_id <> u.user_id
  AND NOT EXISTS (SELECT 1 FROM favorites f
                  WHERE f.user_id = u.user_id AND f.event_id = e.event_id);
```

**Input:** user 2 presses "Save" on event 12, Watercolor Painting Workshop (organizer 10, 2027-02-13).
**Result:** "Event saved to your favorites." The event is first in the saved list (Figure S-3). The
new row (Figure S-4):

| user_id | event_id | created_at |
|---|---|---|
| 2 | 12 | 2026-12-20 23:48:12 |

| Input | Response (no row added) |
|---|---|
| Save event 12 again | "This event is already in your favorites." |
| Draft event 29 | "Only upcoming, published events of other active organizers can be saved." |
| Past event 1, form sent directly (the page shows no Save button for past events) | same message (Figure S-5) |
| Cancelled event 9 | same message |
| Organizer 3 saves their own event 13 | same message |
| Event id 99999 | 404 |

#### R: following list, saved list, feed, organizer page and dashboard (FR-17 to FR-20)

The saved list is Q-21, the feed is Q-20 and Q-22, and the dashboard is Q-23 to Q-25 (section 4.4).
The list of followed organizers:

```sql
SELECT op.user_id AS organizer_id, op.organization_name, f.created_at AS followed_at,
       (op.status = 'approved' AND owner.is_active = TRUE) AS organizer_available,
       (SELECT COUNT(*) FROM events e WHERE e.organizer_id = op.user_id
        AND e.status = 'published' AND e.start_time > NOW()) AS upcoming_events
FROM follows f
JOIN organizer_profiles op ON op.user_id = f.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE f.user_id = %s
ORDER BY f.created_at DESC, op.user_id
LIMIT %s OFFSET %s;
```

User 2 after following organizer 10 (Figure S-6):

| organizer_id | organization_name | followed_at |
|---|---|---|
| 10 | Üsküdar Kitap ve Söyleşi | 2026-12-20 23:48:11 |
| 9 | Galata Caz Gecesi | 2026-11-25 08:31:00 |
| 3 | Kadıköy Sahne Kolektifi | 2026-11-22 13:52:00 |
| 4 | Boğaziçi Müzik Atölyesi | 2026-09-20 03:31:00 |

The `user_id` condition comes from the session, never from the URL, so every user sees only their
own rows. Below the list, the page suggests the ten most-followed organizers the user does not follow
yet. The organizer page (open to guests) shows the profile, the number of active followers and the
upcoming events, 20 per page:

```sql
SELECT op.user_id AS organizer_id, op.organization_name, op.description, op.website, op.approved_at,
       (SELECT COUNT(*) FROM follows f JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
        WHERE f.organizer_id = op.user_id) AS followers
FROM organizer_profiles op
JOIN users owner ON owner.user_id = op.user_id
WHERE op.user_id = %s AND op.status = 'approved' AND owner.is_active = TRUE;
```

For organizer 3 it returns Kadıköy Sahne Kolektifi with 13 followers; the page lists its 3 upcoming
events below. A revoked or suspended organizer gives 404.

#### D: remove a saved event and unfollow (FR-17, FR-18) — `remove_event()`, `unfollow()`

```sql
DELETE FROM favorites WHERE user_id = %s AND event_id = %s;     -- user_id from the session
DELETE FROM follows   WHERE user_id = %s AND organizer_id = %s;
```

Both statements are keyed by the session user, so nobody can delete another user's rows; trying it
only finds 0 rows.

| Step | Message | Row in the database |
|---|---|---|
| User 11 sends the remove form for event 12 | "This event was not in your favorites." | (2, 12) still there |
| User 2 removes event 12 | "Event removed from your favorites." (Figure S-7) | (2, 12) deleted |
| User 2 removes it again | "This event was not in your favorites." | none |
| User 2 unfollows organizer 10 | "You no longer follow this organizer." (Figure S-8) | (2, 10) deleted |
| User 2 unfollows again | "You did not follow this organizer." | none |

After these steps the tables are back to 67 follows and 136 favorites, the counts of `data.sql`
(Figure S-9).

These are physical deletes: a follow or a favorite records no history that another table needs. When a
user deletes their account, the accounts module deletes their follows and favorites in the same
transaction, or ON DELETE CASCADE removes them (`test_cascades`).

### 4.3 Complex SQL queries

| Query ID / purpose | Related FR ID | Tables / SQL techniques | Responsible member |
|---|---|---|---|
| Q-20: feed, upcoming events of followed organizers | FR-17, FR-19 | follows, organizer_profiles, users, events, venues, event_categories / 6-table JOIN, filters, ORDER BY, LIMIT/OFFSET | Bünyamin Tokdemir |
| Q-21: saved events, newest first | FR-18 | favorites, events, organizer_profiles, users, venues / 5-table JOIN, computed flags, ORDER BY, LIMIT/OFFSET | Bünyamin Tokdemir |
| Q-22: recommendations from the categories of saved events | FR-19 | events, event_categories, venues, organizer_profiles, users, favorites, follows / EXISTS and two NOT EXISTS subqueries | Bünyamin Tokdemir |
| Q-23: sales, revenue, seats and check-ins per ticket type | FR-20 | events, ticket_types, tickets, orders / LEFT JOINs, conditional SUM, COUNT, COALESCE, NULLIF, GROUP BY | Bünyamin Tokdemir |
| Q-24: favorites per event and follower count | FR-20 | events, favorites, follows, users / two correlated COUNT subqueries | Bünyamin Tokdemir |
| Q-25: saved but not bought, with the conversion rate | FR-18, FR-20 | events, favorites, users, tickets, ticket_types, orders / derived table, correlated EXISTS, GROUP BY, HAVING | Bünyamin Tokdemir |

Changes from Milestone 2 are in section 2.5. All six can be run without Flask from
`sql/social_queries.sql`; `test_q_s1` to `test_q_s6` compare their results with independent counts.

### 4.4 Complex query implementation and evidence

#### Q-20: feed — `GET /social/feed`, `feed()`

Input: the logged-in user's id (`@uid = 2`), page number.

```sql
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, op.organization_name
FROM follows f
JOIN organizer_profiles op ON op.user_id = f.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN events e ON e.organizer_id = f.organizer_id
JOIN venues v ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE f.user_id = @uid AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.status = 'published' AND e.start_time > NOW()
ORDER BY e.start_time, e.event_id
LIMIT 20 OFFSET 0;
```

Starting from the user's follows, the query collects the upcoming, published events of those
organizers. Organizers who were revoked or suspended after the user followed them drop out of the feed,
although the follow row stays. The page reads 21 rows and shows 20, so it knows whether there is a
next page.

Output for user 2 (follows organizers 3, 4 and 9): 10 events, the first 4. The page is Figure S-1.

| event_id | title | start_time | venue | city | category | organization_name |
|---|---|---|---|---|---|---|
| 13 | Ancient Coins Exhibition | 2027-01-09 10:00:00 | Ada Kültür Merkezi | İstanbul | Exhibition | Kadıköy Sahne Kolektifi |
| 14 | Winter Light Festival | 2027-01-23 17:00:00 | Anadolu Kongre Merkezi | Ankara | Festival | Boğaziçi Müzik Atölyesi |
| 15 | Stand-up Special: Mira Kaya | 2027-02-06 21:00:00 | Rota Atölye Merkezi | İstanbul | Stand-up | Galata Caz Gecesi |
| 17 | Classical Piano Recital | 2027-03-06 19:00:00 | Pera Etkinlik Salonu | İstanbul | Concert | Kadıköy Sahne Kolektifi |

#### Q-21: saved events — `GET /social/favorites`, `favorites()`

Input: the logged-in user's id, page number.

```sql
SELECT e.event_id, e.title, e.start_time, e.status, f.created_at AS saved_at,
       v.name AS venue, v.city, op.organization_name,
       (op.status = 'approved' AND owner.is_active = TRUE) AS organizer_available,
       (e.start_time <= NOW()) AS is_past
FROM favorites f
JOIN events e ON e.event_id = f.event_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
JOIN venues v ON v.venue_id = e.venue_id
WHERE f.user_id = @uid AND e.status IN ('published', 'cancelled')
ORDER BY f.created_at DESC, e.event_id DESC
LIMIT 20 OFFSET 0;
```

Past and cancelled events stay in the list, so the user can see what happened to them and remove them.
The two computed columns become the badges "Past", "Cancelled" and "Organizer unavailable" on the page.

Output for user 2 before saving event 12 (Figure S-3 shows the page after the save, with event 12 on top):

| event_id | title | start_time | status | saved_at | organizer_available | is_past |
|---|---|---|---|---|---|---|
| 25 | Printmaking Exhibition | 2027-06-19 10:00:00 | cancelled | 2026-11-23 13:31:00 | 1 | 0 |
| 11 | Winter Rock Night | 2027-12-11 20:00:00 | published | 2026-11-07 11:40:00 | 1 | 0 |
| 17 | Classical Piano Recital | 2027-03-06 19:00:00 | published | 2026-11-02 18:48:00 | 1 | 0 |
| 14 | Winter Light Festival | 2027-01-23 17:00:00 | published | 2026-10-15 04:03:00 | 1 | 0 |
| 6 | The Lighthouse (Theatre) | 2026-11-21 19:30:00 | published | 2026-10-04 04:13:00 | 1 | 1 |
| 2 | Beginner Pottery Workshop | 2026-10-24 14:00:00 | published | 2026-09-19 11:51:00 | 1 | 1 |

#### Q-22: recommendations — `GET /social/feed`, `feed()`

Input: the logged-in user's id; the page shows at most 6 recommendations under the feed.

```sql
SELECT e.event_id, e.title, e.start_time, c.name AS category,
       v.name AS venue, v.city, op.user_id AS organizer_id, op.organization_name
FROM events e
JOIN event_categories c ON c.category_id = e.category_id
JOIN venues v ON v.venue_id = e.venue_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users owner ON owner.user_id = op.user_id
WHERE e.status = 'published' AND e.start_time > NOW()
  AND op.status = 'approved' AND owner.is_active = TRUE
  AND e.organizer_id <> @uid
  AND EXISTS (SELECT 1 FROM favorites f
              JOIN events saved ON saved.event_id = f.event_id
              WHERE f.user_id = @uid AND saved.category_id = e.category_id)
  AND NOT EXISTS (SELECT 1 FROM favorites f WHERE f.user_id = @uid AND f.event_id = e.event_id)
  AND NOT EXISTS (SELECT 1 FROM follows f WHERE f.user_id = @uid AND f.organizer_id = e.organizer_id)
ORDER BY e.start_time, e.event_id
LIMIT 6;
```

An upcoming event is recommended when it is in a category of one of the user's saved events, is not
saved yet, and its organizer is not followed (those events are already in the feed) and is not the
user. EXISTS is used instead of a join so that an event matching three saved events appears once, not
three times.

Output for user 2 (Figure S-1, under the feed). The user saved events in the categories Workshop, Theatre, Festival, Concert and
Exhibition, and follows 3, 4 and 9, so only organizer 10's events are left:

| event_id | title | start_time | category | city | organization_name |
|---|---|---|---|---|---|
| 12 | Watercolor Painting Workshop | 2027-02-13 14:00:00 | Workshop | İstanbul | Üsküdar Kitap ve Söyleşi |
| 16 | A Midsummer Night's Dream | 2027-02-20 19:30:00 | Theatre | İzmir | Üsküdar Kitap ve Söyleşi |
| 20 | Spring Music Festival | 2027-04-10 14:00:00 | Festival | Bursa | Üsküdar Kitap ve Söyleşi |
| 24 | Street Food Cooking Workshop | 2027-06-05 12:00:00 | Workshop | Ankara | Üsküdar Kitap ve Söyleşi |

#### Q-23: sales per ticket type — `GET /social/dashboard`, `dashboard()`

Input: the logged-in organizer's id (`@org_id = 9`, Galata Caz Gecesi).

```sql
SELECT e.event_id, e.title, e.status, e.start_time, tt.ticket_type_id, tt.name AS ticket_type,
       tt.price, tt.quota, COUNT(o.order_id) AS tickets_sold,
       COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price ELSE 0 END), 0) AS retained_revenue,
       CASE WHEN tt.ticket_type_id IS NULL THEN NULL
            ELSE tt.quota - COUNT(o.order_id) END AS remaining_seats,
       SUM(CASE WHEN o.order_id IS NOT NULL AND t.checked_in_at IS NOT NULL
                THEN 1 ELSE 0 END) AS checked_in,
       ROUND(100.0 * SUM(CASE WHEN o.order_id IS NOT NULL
                                  AND t.checked_in_at IS NOT NULL THEN 1 ELSE 0 END)
             / NULLIF(COUNT(o.order_id), 0), 2) AS check_in_pct
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE e.organizer_id = @org_id
GROUP BY e.event_id, e.title, e.status, e.start_time, tt.ticket_type_id, tt.name, tt.price, tt.quota
ORDER BY e.start_time DESC, e.event_id, tt.ticket_type_id;
```

The LEFT JOINs keep events without ticket types and ticket types without sales, with 0 sold. The
condition `o.status = 'paid'` is in the ON clause, not in WHERE: a ticket of a cancelled order then has
no matching order (`o.order_id` is NULL), so it is not counted, but its ticket type is kept. NULLIF
avoids a division by zero when nothing was sold. `_build_dashboard()` groups the rows by event in Python
and adds the totals at the top of the page.

Output for organizer 9: 14 rows, the first 4. On the page they are the ticket types under each
event (Figure S-10, event 11 opened):

| event_id | title | ticket_type | price | quota | tickets_sold | retained_revenue | remaining_seats | checked_in | check_in_pct |
|---|---|---|---|---|---|---|---|---|---|
| 11 | Winter Rock Night | Standard | 350.00 | 60 | 10 | 3500.00 | 50 | 0 | 0.00 |
| 11 | Winter Rock Night | Student | 250.00 | 20 | 5 | 1250.00 | 15 | 0 | 0.00 |
| 11 | Winter Rock Night | VIP | 700.00 | 10 | 10 | 7000.00 | 0 | 0 | 0.00 |
| 27 | Shadow Play for Children | Standard | 90.00 | 50 | 0 | 0.00 | 50 | 0 | NULL |

#### Q-24: favorites per event and follower count — `GET /social/dashboard`, `dashboard()`

```sql
SELECT e.event_id, e.title, e.status,
       (SELECT COUNT(*) FROM favorites fav
        JOIN users u ON u.user_id = fav.user_id AND u.is_active = TRUE
        WHERE fav.event_id = e.event_id) AS active_user_favorites,
       (SELECT COUNT(*) FROM follows f
        JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
        WHERE f.organizer_id = @org_id) AS active_user_followers
FROM events e
WHERE e.organizer_id = @org_id
ORDER BY e.event_id;
```

Each count is its own correlated subquery. Joining `favorites` and `follows` into one query would
multiply the rows (favorites × followers) and give wrong counts; `test_q_s5_counts_not_multiplied`
checks this. Suspended and deleted users are not counted.

Output for organizer 9: 7 events and 25 active followers (the "Followers" and "Favorites" cards and the
♥ count per event in Figure S-10). The first 4:

| event_id | title | status | active_user_favorites | active_user_followers |
|---|---|---|---|---|
| 3 | Modern Photography Exhibition | published | 5 | 25 |
| 7 | Acoustic Sunset Session | published | 14 | 25 |
| 11 | Winter Rock Night | published | 15 | 25 |
| 15 | Stand-up Special: Mira Kaya | published | 18 | 25 |

#### Q-25: saved but not bought — `GET /social/dashboard`, `dashboard()`

```sql
SELECT e.event_id, e.title, e.start_time,
       COUNT(*)                                        AS savers,
       SUM(s.has_ticket)                               AS savers_with_ticket,
       COUNT(*) - SUM(s.has_ticket)                    AS savers_without_ticket,
       ROUND(100.0 * SUM(s.has_ticket) / COUNT(*), 1)  AS conversion_pct
FROM events e
JOIN (SELECT f.event_id, f.user_id,
             EXISTS (SELECT 1
                     FROM tickets t
                     JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                     JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                     WHERE tt.event_id = f.event_id AND o.user_id = f.user_id) AS has_ticket
      FROM favorites f
      JOIN users u ON u.user_id = f.user_id AND u.is_active = TRUE
      JOIN events fe ON fe.event_id = f.event_id
      WHERE fe.organizer_id = @org_id) s ON s.event_id = e.event_id
WHERE e.organizer_id = @org_id AND e.status = 'published' AND e.start_time > NOW()
GROUP BY e.event_id, e.title, e.start_time
HAVING savers_without_ticket > 0
ORDER BY savers_without_ticket DESC, e.start_time, e.event_id
LIMIT 20 OFFSET 0;
```

The derived table has one row per favorite of the organizer's events; the join with `fe` keeps out the
favorites of other organizers' events, so the EXISTS runs only for these rows. The correlated EXISTS looks at
two columns, the same event and the same user, and gives 1 if that user holds a paid ticket for the
event. Grouping by event then counts the savers, those who bought, those who did not, and the
conversion rate. HAVING keeps only events where someone saved the event but did not buy; these are
the people the organizer could still reach. Q-13 of the events module lists events
without any sales; Q-25 uses the favorites, which only the social module records.

Output for organizer 9 (MySQL client: Figure S-11; on the page: "Saved but not bought yet" in Figure S-10):

| event_id | title | start_time | savers | savers_with_ticket | savers_without_ticket | conversion_pct |
|---|---|---|---|---|---|---|
| 15 | Stand-up Special: Mira Kaya | 2027-02-06 21:00:00 | 18 | 0 | 18 | 0.0 |
| 19 | Contemporary Sculpture Exhibition | 2027-03-27 10:00:00 | 12 | 0 | 12 | 0.0 |
| 11 | Winter Rock Night | 2027-12-11 20:00:00 | 15 | 6 | 9 | 40.0 |
| 23 | Electronic Music Night | 2027-05-22 22:00:00 | 7 | 0 | 7 | 0.0 |

Event 11 is the only one of these events with sales: 6 of its 15 savers bought a ticket.

## 5. Flask architecture (social part)

### 5.1 Files

| Part | File |
|---|---|
| Blueprint `social`, prefix `/social` | `app/social/routes.py` |
| Pages | `app/templates/social/`: `feed`, `favorites`, `following`, `organizer`, `dashboard`, `_macros` |
| Save and follow buttons on other modules' pages | `social/_macros.html` (`favorite_button`, `follow_button`), used on the event page `events/detail.html` |
| Raw SQL | `sql/social_crud.sql`, `sql/social_queries.sql` |
| Data generator | `scripts/generate_social_data.py` (seed section of `data.sql` and `sql/generated_social_data.sql`) |
| Tests | `tests/test_social_module.py` (21 tests) |

### 5.2 Raw SQL and transactions

All SQL is written by hand and gets its values as `%s` parameters (NFR-06); nothing from the request is
put into the SQL text. Reads use `query()` of `app/db.py`. Each write is one statement, run by a small
helper inside `transaction()`, which commits at the end and rolls back on any exception:

```python
def _write(sql, params):
    """Run one INSERT/DELETE in its own transaction and return the number of changed rows."""
    with transaction() as cur:
        cur.execute(sql, params)
        return cur.rowcount
```

The number of changed rows decides what the user is told. For example, saving an event (shortened):

```python
try:
    changed = _write(SAVE, (event_id, uid))
except IntegrityError:          # the same pair was saved at the same moment in another tab
    changed = 0
except Error:
    flash("The event could not be saved. Please try again.", "danger")
    return _back("social.favorites")
if changed:
    flash("Event saved to your favorites.", "success")
elif <the row already exists>:
    flash("This event is already in your favorites.", "info")
elif <the event does not exist>:
    abort(404)
else:
    flash("Only upcoming, published events of other active organizers can be saved.", "warning")
```

Error handling:

- A rule that fails inserts 0 rows; the user gets a message and nothing is stored.
- A duplicate from a second tab (1062) is treated as "already saved", not as an error page.
- Any other database error is rolled back and shown as "Please try again"; the page does not crash.
- After every POST the browser is redirected (POST/redirect/GET), so a refresh does not send the form
  again. The return address is only accepted if it is a path on this site (no open redirect).

All POST forms of the blueprint carry a CSRF token, checked before any route runs:

```python
@bp.before_request
def protect_social_forms():
    if request.method == "POST":
        token = session.get("social_csrf", "")
        submitted = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
            abort(403)
```

### 5.3 Routes

| Route / method | View function / page | FR ID / role | DB operation / query ID |
|---|---|---|---|
| `/social/` (GET) | `index` / redirect to the feed | FR-19 / logged-in user | none |
| `/social/feed` (GET) | `feed` / `feed.html` | FR-19 / logged-in user | SELECT / Q-20, Q-22 |
| `/social/favorites` (GET) | `favorites` / `favorites.html` | FR-18 / logged-in user | SELECT / Q-21 |
| `/social/favorites/<event_id>` (POST) | `save_event` / redirect back | FR-18 / logged-in user | INSERT … SELECT favorites |
| `/social/favorites/<event_id>/remove` (POST) | `remove_event` / redirect back | FR-18 / the user who saved it | DELETE favorites |
| `/social/following` (GET) | `following` / `following.html` | FR-17 / logged-in user | SELECT follows, suggested organizers |
| `/social/follow/<organizer_id>` (POST) | `follow` / redirect back | FR-17 / logged-in user | INSERT … SELECT follows |
| `/social/unfollow/<organizer_id>` (POST) | `unfollow` / redirect back | FR-17 / the follower | DELETE follows |
| `/social/organizers/<organizer_id>` (GET) | `organizer` / `organizer.html` | FR-17 / everyone | SELECT profile, follower count, upcoming events |
| `/social/dashboard` (GET) | `dashboard` / `dashboard.html` | FR-20 / approved organizer | SELECT / Q-23, Q-24, Q-25 |

### 5.4 Application flow

1. An attendee opens an event page. The "Save" and "Follow" buttons come from `social/_macros.html`;
   each is a small POST form with the CSRF token and the current page as the return address.
2. `save_event()` or `follow()` runs the INSERT … SELECT and redirects back with a message. The button
   now says "♥ Saved" or "Unfollow"; pressing it again removes the row.
3. "My social → Feed" in the navigation bar shows the upcoming events of the followed organizers (Q-20)
   and, under them, recommendations from the categories of the saved events (Q-22).
4. "My social → Saved events" shows the saved list (Q-21) with a "♥ Saved" button per event that removes it; "My social →
   Following" shows the followed organizers with an "Unfollow" button.
5. The organizer opens "Dashboard". `dashboard()` runs Q-24, Q-23 and Q-25 with the session user's id.
   The page shows the totals, one row per event that opens into its ticket types, and the "Saved but
   not bought yet" table.

**NFR-09 and NFR-10 (my non-functional requirements).**

- Every main page is reachable from the navigation bar in at most two clicks: Feed, Saved events and
  Following are in the "My social" menu, Dashboard and Organizers are links of their own.
- The social forms are buttons without input fields. They are checked on the server, and the answer is
  one of the messages in section 4.2, shown at the top of the page the user returns to.
- All pages extend one Jinja base template, `base.html` (the admin pages through `admin/layout.html`).
- At 375 px width no page of any role scrolls sideways. Wide tables scroll inside their own box, each
  event card of the dashboard keeps its content inside, and the dashboard's figures get smaller on
  narrow screens (Figure S-12).

### 5.5 Authorization

Login, passwords and sessions belong to the accounts module. The social routes use its
`login_required` and `role_required("organizer")`, and add their own checks:

| Request | Response |
|---|---|
| Logged-in user opens `/social/feed`, `/social/favorites` or `/social/following` | 200, only their own rows (Figures S-1, S-3, S-6) |
| Approved organizer opens `/social/dashboard` | 200, only their own events (Figure S-10) |
| Guest opens `/social/feed`, `/social/favorites`, `/social/following` or `/social/dashboard` | 302 to `/auth/login?next=…` (Figure S-14) |
| Guest opens `/social/organizers/3` | 200, the page is public; instead of Follow it shows "Log in to follow" |
| Guest sends a follow form | 403 (no CSRF token in a guest session) |
| Attendee or admin opens `/social/dashboard` | 403 (Figure S-13) |
| Organizer whose role was revoked opens the dashboard | 403 (the profile must still be `approved`) |
| User removes another user's favorite or follow | Nothing is deleted: "This event was not in your favorites." or "You did not follow this organizer." |
| POST without a CSRF token | 403 |
| Organizer follows themselves or saves their own event | Refused with a message |

The dashboard reads only the session organizer's events: every query has `organizer_id = %s` with the
session user's id, so one organizer cannot see another organizer's sales.

## 6. Setup, data and challenges

### 6.1 Setup notes for this module

The setup steps are in `README.md`. The tests of this module need only a running MySQL server and the
`.env` file. They build `data_menders_social_test` (and `data_menders_social_bulk_test` for the bulk
file), and drop them at the end:

```bash
python -m pytest tests/test_social_module.py -v
```

The raw SQL files run in the MySQL client on the sample data:

```bash
mysql -u root -p data_menders < sql/social_crud.sql      # C, R, D; ends with follows_unchanged = 1, favorites_unchanged = 1
mysql -u root -p data_menders < sql/social_queries.sql   # Q-20 to Q-25 for user 2 and organizer 3
```

The file runs Q-23 to Q-25 for organizer 3; for the outputs of section 4.4, change `@org_id` to 9 in the file.

Demo accounts (password `DemoPass123!`): `ayse.yilmaz@example.com` (user 2, follows 3, 4 and 9, has 6
saved events) and `deniz.aydin@example.com` (organizer 9, the dashboard with sales and the
"saved but not bought" list).

### 6.2 Final data population

| Table | Source / method | Actual rows | Script / consistency notes |
|---|---|---|---|
| follows | Generated sample data | 67 | `scripts/generate_social_data.py` (seed 20261209), social section of `sql/data.sql` |
| favorites | Generated sample data | 136 (98 on events after the snapshot) | same script |
| follows | Generated bulk data | 10,068 | `scripts/generate_social_data.py --output sql/generated_social_data.sql --target-follows 10000 --target-favorites 20000` |
| favorites | Generated bulk data | 19,872 (16,073 on events after the snapshot) | same command |

With the full demo dataset there are 10,135 follows and 20,008 favorites. The bulk rows come from 2,827
of the 2,858 attendees who may follow and save, on 69 organizers and 4,682 events. On average such an
attendee follows 3.6 organizers and saves 7.0 events; the most active ones follow 15 organizers and
save 35 events.

The generator reads the users, organizers and events from a loaded database and writes plain
`INSERT … VALUES` rows, so the SQL files can be read and loaded without Python. It follows these rules,
and `test_sample_data_*` and `test_bulk_file_is_reproducible_and_consistent` check them on the data:

- Followers and savers are active attendees only; the special test users 5 to 8 are never used.
- Only approved, active organizers are followed, and nobody follows themselves.
- Only published or cancelled events are saved, never drafts, and only before the event started or was
  cancelled.
- Every `created_at` is after the user registered and after the organizer was approved or the event
  was created, and before the snapshot time 2026-12-08 22:00.
- Popularity is uneven: a few organizers and events get most of the followers and favorites, and users
  tend to follow organizers whose events they saved.
- The same command on the same parent data writes the file again byte for byte; the test runs it and
  compares.
- The file ends with `ANALYZE TABLE follows, favorites`, so MySQL's statistics describe the loaded
  rows (section 6.3).

### 6.3 Challenges and solutions

| Challenge | Solution / design decision | Result / remaining limitation |
|---|---|---|
| **Rules that depend on other rows.** "Only approved, active organizers" and "only upcoming, published events" cannot be CHECK constraints. A SELECT first and an INSERT afterwards would leave a gap in which the organizer could be revoked. | One `INSERT … SELECT` per write, with all rules in its WHERE clause. | The check and the insert are one statement. Two follows from two tabs at the same moment give one row and no error page. |
| **Correct counts on the dashboard.** Joining favorites and followers to the sales rows would multiply the numbers. | Q-23 has only the sales; Q-24 counts favorites and followers in separate subqueries. | The tests compare the counts with independent queries. |
| **A dashboard query that adds new information.** Events without any sales are already listed by Q-13 of the events module. | Q-25 combines favorites with orders: who saved an event but has not bought a ticket for it. | The organizer sees, per event, how many interested users have not bought yet and the conversion rate. |
| **Dashboard speed on the full data (NFR-05).** Q-25 checks each favorite for a paid ticket of the same user and event. Run over all 20,008 favorites in the database, this takes about 1.1 s. | The derived table joins `events` and reads only the favorites of the organizer's own events. | Q-25 takes 133 ms for the organizer with the most favorites (2,236). The dashboard takes 28 ms in the median over all 69 organizers. |
| **Social data built on the other modules' data.** Follows and favorites must match the users, organizers and events of the other generated files. | The generator reads the parent rows from the loaded database, uses a fixed seed and writes plain `INSERT` rows. | The test rebuilds the file byte for byte from the same parents and checks every rule on the loaded rows. |
| **Index statistics after a bulk load (NFR-05).** Right after 30,000 rows are loaded at once, MySQL's index statistics may not describe them yet, and the pages can get a slower plan. | `generated_social_data.sql` ends with `ANALYZE TABLE follows, favorites`. | The pages are fast straight after loading (table below). |
| **Wide tables on a 375 px screen (NFR-10).** Ticket-type and admin tables are wider than a phone screen. | Tables are placed in a box that scrolls on its own (`table-responsive`). Each event card of the dashboard keeps its content inside (`overflow: hidden`), and the size of the figures follows the screen width (`clamp()`). | No page of any role scrolls sideways at 375 px, even with all 344 events of organizer 4 opened. |

#### Performance on the full dataset (NFR-05)

MySQL 8.4 and Flask on a laptop, full demo dataset (3,040 users, 5,030 events, 99,707 tickets, 10,135
follows, 20,008 favorites), loaded with all generated files. 15 requests per page after one warm-up
request; the users and organizers with the most rows were chosen.

| Page | Median | Slowest |
|---|---|---|
| Feed, user 325 (15 follows) | 17 ms | 19 ms |
| Following, same user | 14 ms | 16 ms |
| Saved events, user 2797 (35 saved) | 7 ms | 8 ms |
| Organizer page 3026 (775 followers), guest | 7 ms | 8 ms |
| Dashboard, organizer 4 (344 events) | 105 ms | 116 ms |
| Dashboard, organizer 9 (2,236 favorites) | 162 ms | 174 ms |

Over all 69 organizers the dashboard takes 28 ms in the median, 91 ms at the 90th percentile and
182 ms at most.

#### Tests

`tests/test_social_module.py` has 21 tests, and all pass (Figure S-15):

| Group | Tests |
|---|---|
| Sample data rules (ID plan, times, demo user) | 3 |
| Constraints and cascades | 2 |
| `sql/social_crud.sql` leaves the data unchanged | 1 |
| Q-20 to Q-25 against independent counts | 6 |
| Routes: guests, pages, follow and CSRF, self-follow, save rules and ownership, paging, dashboard access and numbers | 7 |
| Simultaneous follows | 1 |
| Bulk file: rebuilt byte for byte, row counts, rules | 1 |

## 7. Individual contribution

| Member / student ID | GitHub username | Tables / FR IDs | Implemented work / query IDs |
|---|---|---|---|
| Bünyamin Tokdemir / 150240709 | `tokdemir24` | follows, favorites / FR-17, FR-18, FR-19, FR-20, NFR-09, NFR-10 | Follow and unfollow, save and remove, feed with recommendations, organizer page, organizer dashboard; Q-20, Q-21, Q-22, Q-23, Q-24, Q-25; sample and bulk data of follows and favorites; `tests/test_social_module.py`; 375 px checks of all pages |

## Figures

Files are in `docs/milestone4/screenshots/`. All come from one run on the sample data (`schema.sql` and
`data.sql`) on 2026-12-20; S-2 to S-9 show the operations of section 4.2 in order, so their times match
the rows there.

| Figure | Page | Shows | Section | File |
|---|---|---|---|---|
| S-1 | `/social/feed`, user 2 | Feed of the followed organizers (Q-20) and the recommendations under it (Q-22) | 4.4 | [`social_feed.png`](screenshots/social_feed.png) |
| S-2 | `/social/organizers/10` after "Follow", user 2 | Success message, 11 followers, "Unfollow" button | 4.2 C | [`social_follow.png`](screenshots/social_follow.png) |
| S-3 | `/social/favorites` after "Save" on event 12 | Event 12 first; "Cancelled" and "Past" badges (Q-21) | 4.2 C, 4.4 | [`social_saved.png`](screenshots/social_saved.png) |
| S-4 | MySQL client | The new rows (2, 10) in `follows` and (2, 12) in `favorites` | 4.2 C | [`social_crud_db.png`](screenshots/social_crud_db.png) |
| S-5 | `/social/favorites` after a save form for past event 1 | Refused save, no row added | 4.2 C | [`social_save_refused.png`](screenshots/social_save_refused.png) |
| S-6 | `/social/following`, user 2 | The four followed organizers, newest first | 4.2 R | [`social_following.png`](screenshots/social_following.png) |
| S-7 | `/social/favorites` after removing event 12 | Message; event 12 no longer in the list | 4.2 D | [`social_remove.png`](screenshots/social_remove.png) |
| S-8 | `/social/following` after unfollowing organizer 10 | Message; organizer 10 under "Organizers you may like" | 4.2 D | [`social_unfollow.png`](screenshots/social_unfollow.png) |
| S-9 | MySQL client | Both rows deleted; 67 follows and 136 favorites again | 4.2 D | [`social_delete_db.png`](screenshots/social_delete_db.png) |
| S-10 | `/social/dashboard`, organizer 9 | Totals, "Saved but not bought yet" (Q-25), ticket types of event 11 (Q-23), favorites and followers (Q-24) | 4.4 | [`social_dashboard.png`](screenshots/social_dashboard.png) |
| S-11 | MySQL client | Q-25 for organizer 9 | 4.4 | [`social_q25_db.png`](screenshots/social_q25_db.png) |
| S-12 | `/social/dashboard` at 375 px | Event 11 opened; its table scrolls inside the card | 5.4 | [`social_dashboard_mobile.png`](screenshots/social_dashboard_mobile.png) |
| S-13 | `/social/dashboard` as an attendee | Access denied (403) | 5.5 | [`social_forbidden.png`](screenshots/social_forbidden.png) |
| S-14 | `/social/feed` as a guest | Redirected to the login page | 5.5 | [`social_guest_redirect.png`](screenshots/social_guest_redirect.png) |
| S-15 | Terminal | 21 passed tests | 6.3 | [`social_tests.png`](screenshots/social_tests.png) |
