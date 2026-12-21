# Milestone 4: Events module (events, ticket types)

Responsible member: Mustafa Kerem Erten (150240712, GitHub `kerem-erten`) · FR-09 to FR-12, NFR-05, NFR-06 · branch `events`

This is my part of the team's final report. The section numbers are those of the Milestone 4 Final
Report Template. Q-10 to Q-15 are in `sql/events_queries.sql`, and the statements that change data are
in `sql/events_crud.sql`. Both files run in the MySQL client. The outputs below come from the full
demo dataset (`schema.sql`, `data.sql` and the five `generated_*` files), because the demo runs on it
and NFR-05 is measured on it. The rows with IDs 5031 and 5032 were made through the application on
21 Dec 2026. Afterwards the data was loaded again, so they are not in the repository.

## 2. Project Overview and Database Design Documentation

### 2.1 Project Overview

The platform lets organizers publish local events and sell tickets, and lets visitors find and buy
them. My module is the event catalogue: it holds what is sold (events and their ticket types) and
the pages where events are created, managed and found.

- **Users and roles in this module.** Approved organizers create and manage their own events.
  Everyone, including guests, can search and open published events. The admin can open any event,
  drafts included.
- **Main features.**
  - Events are created as drafts, get ticket types, and are then published.
  - Organizers edit, duplicate, cancel or delete their events.
  - The search has keyword, category, city, date range, maximum price and "on sale now" filters,
    three sort orders and keyset paging.
  - The event page shows the seats left, "Premium" prices and a calendar download.
  - "My events" shows tabs with sales and revenue, and warns about events in the next 7 days without
    any sale.

| Requirement | Status in the final system |
|---|---|
| FR-09 Create and manage events | Implemented: create, edit, publish, duplicate. The date, venue and category are locked once a ticket is sold. |
| FR-10 Cancel or delete events | Implemented: delete only without tickets, otherwise cancel. Cancelling also cancels the paid orders in the same transaction. |
| FR-11 Ticket types | Implemented: price, quota and sales period. Quotas fit the venue's capacity on the event date. A type with tickets cannot change. |
| FR-12 Search and event page | Implemented: Q-10, Q-11, Q-14, Q-15. |
| NFR-05 Search under 1 s with 5,000 events and 100,000 tickets | Met: 71–97 ms on 5,030 events and 99,707 tickets (section 6.3). |
| NFR-06 Parameterized SQL | Met: every value is a `%s` parameter (section 5.2). |

**Not implemented / limitations.** A venue is booked only for the event's own start and end time,
with no time added for setting up. An event cannot take place at more than one venue. The keyword
search matches whole words and word beginnings of 3 or more letters, not text inside a word.

### 2.2 Conceptual ER Diagram (Chen/EER Notation)

The team's complete Chen diagram is `docs/milestone4/chen_er_diagram.png` (in the team part of the
report). The diagram below is the part for my two entities. It matches the final schema in 2.4.

- **Entities.** EVENT and TICKET TYPE are strong entities. Entities of other modules are grey and
  show only their key.
- **Attributes.** `schedule` and `sales_period` are composite attributes. `remaining_seats` is derived
  and is not stored.
- **Participation.** Double lines mark total participation: every event has exactly one organizer,
  venue and category, and every ticket type belongs to one event. An event may have no ticket type
  while it is a draft.
- **What is not in my part.** There is no ISA hierarchy, weak entity or multivalued attribute here.
  The weak entity of the project (organizer applications) belongs to the accounts module.

![Figure E-0: Chen ER diagram of the events module](../milestone2/events_chen_er.png)

*Figure E-0: Chen ER diagram of the events module (`docs/milestone2/events_chen_er.png`).*

### 2.3 Relational Database Diagram (Crow's Foot Notation) – Optional

Not included for this module. The relational schema is given as SQL DDL in section 2.4.

### 2.4 ER-to-Relational Mapping and Final Schema

| ER component | Resulting table(s) | Mapping explanation |
|---|---|---|
| Event (strong entity) | `events` | One row per event. Surrogate key `event_id`. `schedule` (start, end) is a composite attribute, stored as two columns. |
| Ticket Type (strong entity) | `ticket_types` | One row per kind of ticket of one event. Surrogate key `ticket_type_id`; (`event_id`, `name`) is a second candidate key (UNIQUE). `sales_period` is stored as two columns. |
| Organizer profile organizes Event (1:N) | `organizer_profiles`, `events` | `events.organizer_id` is a NOT NULL foreign key to `organizer_profiles(user_id)`, not to `users`. Only a user whose application was approved has a profile, so the database itself refuses an event of a user who is not an organizer. ON DELETE RESTRICT. |
| Venue hosts Event (1:N) | `venues`, `events` | `events.venue_id`, NOT NULL, ON DELETE RESTRICT: a venue in use cannot be deleted. |
| Category classifies Event (1:N) | `event_categories`, `events` | `events.category_id`, NOT NULL, ON DELETE RESTRICT. |
| Event offers Ticket Type (1:N) | `events`, `ticket_types` | `ticket_types.event_id`, NOT NULL, ON DELETE CASCADE. Deleting an unsold draft removes its ticket types. If any ticket exists, the RESTRICT key from `tickets` makes the whole DELETE fail. |
| User attends Event (M:N) | none of its own | Resolved through `orders` and `tickets` (ticketing module). Another table would only copy that data. |
| Derived attributes (remaining seats, sold, revenue, lowest price, city, "Premium") | none | Calculated by Q-10 to Q-14 and never stored (section 3.2). |

```sql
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
```

Three rules involve more than one table, so a CHECK cannot express them. The routes check them
inside one transaction, with the rows involved locked (section 5.2):

- The sales period of a ticket type ends by the event start.
- The total quota of an event fits the venue's capacity on the event date. The capacity is the latest
  `venue_capacities` row with `valid_from <= start_time`.
- A venue holds one event at a time: two events that are not cancelled may not overlap at the same
  venue (new in Milestone 4).

### 2.5 Changes from Previous Milestones

| Component | Previous version | Final version | Reason |
|---|---|---|---|
| CHECKs on `events` and `ticket_types` (M2) | `end_time > start_time`, status list, price, quota, sales period | Also: created before the start, no blank title or name, case-sensitive status, `cancelled_at` set exactly for cancelled events and not before `created_at` | Review of edge cases (commit `42804de`): rows such as an event cancelled before it was created were accepted. |
| Quota limit (M2) | Venue capacity | Venue capacity **on the event date** (`venue_capacities`) | The venue module keeps the capacity history. A venue may grow or shrink later. |
| Cancel an event (M2) | Published and upcoming | Also refused once a ticket was checked in (check-in opens 3 hours before the start) | A used ticket must keep its paid order. The ticketing module applies the same rule to single orders. |
| Venue double booking (M3) | Two events could take the same venue at the same time. The generated data had such pairs. | Refused on create, edit and publish: "Mavi Sahne already has another event from … to …". Cancelled events free their slot. `scripts/generate_events_data.py` moves 86 generated events to a free venue (82 of them in the same city). | Found in the team's final review. Now 0 overlapping pairs in the data. |
| Editing after an admin deactivated the category or venue (M3) | The form listed only active ones, so the event could not even be saved with a new title | The form also lists the event's own inactive category and venue, marked "(inactive)". The title and description can change. A move to another inactive one is refused. | Found in the team's final review. |
| Publishing (M3) | Checked the venue, not the category | A draft in a category that was deactivated cannot be published | Found by Ufuk. Search lists only active categories, so such an event would be invisible. |
| Cancel at the moment of the start (M3) | The event UPDATE could change 0 rows while the orders UPDATE still ran | If the event UPDATE changes no row, the transaction is rolled back | Found by Ufuk. The orders of an event that stays published must stay paid. |
| Keyword search (M3) | Removed only the FULLTEXT operators `+ - < > ( ) ~ * " ` | Keeps only letters, digits and `_` | A keyword such as `%%%` caused MySQL error 1064 and an HTTP 500. |
| "From" date in the search (M3) | A past "from" date listed past events | The search starts at `max(from, now)` | The search is for upcoming events (FR-12). |
| Q-12 "My events" (M2) | One list with keyset paging | Tabs (Upcoming, Past, Drafts, Cancelled, All) with counts, numbered pages (OFFSET) and a title search | One organizer has at most a few hundred events, so OFFSET is cheap, and "jump to page 7" is useful there. The public search keeps keyset paging. |
| Q-14 in the query file (M2) | Correlated subquery with AVG | Derived table with the average of each category, joined once | On the full data the correlated form took 17.7 s, the derived table 62 ms, with the same rows. The event page keeps the correlated form for its 1–3 ticket types. |
| Delete button (M3) | Always shown. With tickets it failed with a message. | Greyed out with the reason: "Can't be deleted: 2 tickets sold. Cancel the event instead." | The page did not say why the delete failed. Tickets from cancelled orders also block it, and the page now says so. |
| Search and pages (M3) | Filters and keyset paging only | Sort by date, price or newest, quick date ranges, "On sale now", seat bars, related events, calendar download (`.ics`), "Duplicate" for a new draft | Usability overhaul of 18 Dec. The SQL rules are unchanged, and every sort has its own keyset. |
| Generated events (M3) | About 300 each for the four organizers of the sample data | Spread over all 69 approved, active organizers (7 to 344 events each) | More realistic data, and Q-12 has realistic list sizes. |

## 3. Normalization Documentation

### 3.1 Functional Dependencies and Keys

| Relation | Candidate key(s) | Functional dependencies |
|---|---|---|
| events | `event_id` | `event_id → organizer_id, venue_id, category_id, title, description, start_time, end_time, status, created_at, cancelled_at` |
| ticket_types | `ticket_type_id`, (`event_id`, `name`) | `ticket_type_id → event_id, name, price, quota, sales_start, sales_end`<br>`event_id, name → ticket_type_id, price, quota, sales_start, sales_end` |

Prime attributes: `event_id` in events; `ticket_type_id`, `event_id` and `name` in ticket_types.

Dependencies that do **not** hold, from the business rules:

- `venue_id, start_time → event_id`: a cancelled event frees its slot, so a cancelled event and a new
  one can have the same venue and start. The overlap rule covers only events that are not cancelled.
- `organizer_id, title → event_id`: an organizer can repeat an event; for example one organizer has
  two events called "Open Mic Night".
- `cancelled_at → status`: a NULL `cancelled_at` can mean draft or published. The CHECK only ties the
  two columns together; it is not a dependency.
- `event_id → price` and `category_id → price`: an event has 1 to 3 ticket types with different prices.
- `name → price`: "Standard" costs ₺450 at one event and ₺350 at another.

### 3.2 Normal Form Analysis

| Relation | Normal form | Justification |
|---|---|---|
| events | BCNF | 1NF: every column holds one value. The schedule is two columns, and ticket types are rows of their own table, not a list. 2NF: the key is one column. BCNF: the only determinant is `event_id`, the key. |
| ticket_types | BCNF | 1NF: one row per ticket type. 2NF: `ticket_type_id` is one column, and in the key (`event_id`, `name`) no non-prime attribute depends on `event_id` or `name` alone. BCNF: both determinants are candidate keys. |

**Values that are not stored.** Each would add a dependency that breaks 3NF, or a counter that must be
updated on every sale and cancellation:

| Value | Depends on | Calculated in |
|---|---|---|
| City of an event | `venue_id → city` | join with `venues` (Q-10, Q-15) |
| Lowest price of an event | the ticket types that are still on sale | derived table in Q-10 |
| Remaining seats of a type | quota and the tickets of paid orders | Q-11 |
| Tickets sold, revenue, "deletable" | tickets, orders and prices | Q-12 |
| "Premium" (price above the category average) | all prices of the category | Q-14 |
| Upcoming or past | `start_time` and the current time | every query, with `NOW()` |

### 3.3 Normalization Process

The two tables came directly from the ER diagram, so no existing table had to be split. To show why
the design has these tables, this is what one table for the event pages would look like:

```
LISTING(ticket_type_id, type_name, price, quota, sales_start, sales_end,
        event_id, title, description, start_time, end_time, status, created_at, cancelled_at,
        organizer_id, organization_name, venue_id, venue_name, city, capacity,
        category_id, category_name)
Candidate keys: ticket_type_id, (event_id, type_name)
```

| Problem dependency | Why it is a problem | Step | Result |
|---|---|---|---|
| `event_id → title, description, start_time, end_time, status, created_at, cancelled_at, organizer_id, venue_id, category_id` | Partial dependency on part of the key (`event_id`, `type_name`). The title is repeated for each ticket type, and a draft without ticket types could not be stored. | Move these attributes to their own relation, keep `event_id` | **events**(<u>event_id</u>, organizer_id, venue_id, category_id, title, …) |
| `venue_id → venue_name, city, capacity`, `category_id → category_name`, `organizer_id → organization_name` | Transitive dependencies through `event_id`. Renaming a venue would change many rows. | They belong to the venue, category and account modules, which already have these tables; keep only the foreign keys | `venues`, `event_categories`, `organizer_profiles` |
| none left | Only the candidate keys are determinants. | | **ticket_types**(<u>ticket_type_id</u>, event_id, name, price, quota, sales_start, sales_end) |

- **Lossless join.** In each step the shared attribute is the key of the new relation: `event_id` in
  events, and `venue_id`, `category_id` and `organizer_id` in the other modules' tables. Joining them
  gives exactly the rows of LISTING.
- **Dependency preservation.** Every dependency in the table can be checked inside one relation.
  Three business rules cannot: the sales period ends by the event start, the quotas fit the capacity on
  the event date, and one event per venue at a time. Each needs two tables, so the routes check them in
  one transaction with the rows locked (section 5.2). The tests check them on the data.

## 4. SQL Queries and CRUD Documentation

### 4.1 CRUD Operations

| Operation / FR ID | C/R/U/D | Role / route | Tables | Responsible member |
|---|---|---|---|---|
| Create an event as a draft / FR-09 | C | Approved organizer / `POST /events/new` | events (reads venues, venue_capacities, event_categories) | Mustafa Kerem Erten |
| Add a ticket type / FR-11 | C | The event's organizer / `POST /events/<id>/ticket-types` | ticket_types (reads events, venue_capacities) | Mustafa Kerem Erten |
| Search, event page / FR-12 | R | Everyone / `GET /events/`, `GET /events/<id>` | events, ticket_types, venues, event_categories, organizer_profiles, users, tickets, orders | Mustafa Kerem Erten |
| My events / FR-09, FR-10 | R | Organizer / `GET /events/mine` | events, ticket_types, tickets, orders | Mustafa Kerem Erten |
| Edit an event, publish / FR-09 | U | The event's organizer / `POST /events/<id>/edit`, `POST /events/<id>/publish` | events (reads ticket_types, tickets, venues, venue_capacities) | Mustafa Kerem Erten |
| Edit a ticket type / FR-11 | U | The event's organizer / `POST /events/<id>/ticket-types/<tt>/edit` | ticket_types | Mustafa Kerem Erten |
| Cancel an event / FR-10 | U (logical delete) | The event's organizer / `POST /events/<id>/cancel` | events, orders | Mustafa Kerem Erten |
| Delete an event or a ticket type / FR-10, FR-11 | D | The event's organizer / `POST /events/<id>/delete`, `POST /events/<id>/ticket-types/<tt>/delete` | events, ticket_types (CASCADE) | Mustafa Kerem Erten |

**Two ways to remove an event.** An event without any ticket is physically deleted, and its ticket
types go with it by CASCADE. An event with tickets is a record that orders, dashboards and the buyers'
order history depend on, so it is only cancelled: its status changes and its paid orders are cancelled
in the same transaction. The database enforces this split. A DELETE of an event with tickets fails with
error 1451 (section 4.2, operation D).

### 4.2 CRUD Implementation and Evidence

All operations below were done through the application, logged in as an approved organizer and, for
the purchase, as attendee 2. The rows shown are the database contents
after each step. Source: `app/events/routes.py`; the same SQL with session variables is in
`sql/events_crud.sql`.

#### C: create an event and its ticket types (FR-09, FR-11)

`create()` runs one transaction: it checks the organizer, locks the venue, checks place and time, then
inserts the draft.

```sql
-- 1. the user is still an active organizer with an approved profile
SELECT u.user_id FROM users u
JOIN organizer_profiles op ON op.user_id = u.user_id
WHERE u.user_id = %s AND u.is_active = TRUE AND u.deleted_at IS NULL
  AND u.role = 'organizer' AND op.status = 'approved'
FOR SHARE;

-- 2. lock the venue: a second request for the same venue waits here
SELECT venue_id, name, is_active FROM venues WHERE venue_id = %s FOR UPDATE;

-- 3. another event at this venue at the same time? (cancelled events do not count)
SELECT start_time, end_time FROM events
WHERE venue_id = %s AND status <> 'cancelled' AND event_id <> %s
  AND start_time < %s AND end_time > %s          -- new end, new start
ORDER BY start_time LIMIT 1;

-- 4. the venue's capacity on the event date
SELECT capacity FROM venue_capacities
WHERE venue_id = %s AND valid_from <= %s ORDER BY valid_from DESC LIMIT 1 FOR SHARE;

-- 5. the draft
INSERT INTO events (organizer_id, venue_id, category_id, title, description, start_time, end_time)
VALUES (%s, %s, %s, %s, %s, %s, %s);
```

Adding a ticket type locks the venue, the event and its other ticket types (`FOR UPDATE`), then
checks that sales end by the start and that the quotas fit the capacity:

```sql
INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
VALUES (%s, %s, %s, %s, %s, %s);
```

**Input:** "Evidence Jazz Trio Night", Concert, Mavi Sahne (800 seats), 19 Feb 2027 20:00–22:30.
Then Standard ₺450 × 80 and VIP ₺1,500 × 20, on sale from now until the start. Then Publish.
**Result:** "Draft created. Add at least one ticket type, then publish it.", "Ticket type added." (twice),
"Event published."

![Figure E-1: the New event form, filled in before saving.](screenshots/events_create_form.png)

*Figure E-1: the New event form, filled in before saving.*

![Figure E-2: the ticket types page of event 5031 with Standard and VIP and the venue's seats used on the event date.](screenshots/events_ticket_types.png)

*Figure E-2: the ticket types page of event 5031 with Standard and VIP and the venue's seats used on the event date.*

![Figure E-3: event 5031 after Publish: seats left per type (Q-11), VIP marked Premium (Q-14).](screenshots/events_detail_published.png)

*Figure E-3: event 5031 after Publish: seats left per type (Q-11), VIP marked Premium (Q-14).*

![Figure E-4: MySQL rows of event 5031 and its ticket types after the steps above.](screenshots/events_create_db.png)

*Figure E-4: MySQL rows of event 5031 and its ticket types after the steps above.*

| event_id | organizer_id | venue_id | category_id | title | start_time | end_time | status | cancelled_at |
|---|---|---|---|---|---|---|---|---|
| 5031 | 3 | 1 | 1 | Evidence Jazz Trio Night | 2027-02-19 20:00:00 | 2027-02-19 22:30:00 | published | NULL |

| ticket_type_id | event_id | name | price | quota | sales_start | sales_end |
|---|---|---|---|---|---|---|
| 10441 | 5031 | Standard | 450.00 | 80 | 2026-12-21 16:00:00 | 2027-02-19 20:00:00 |
| 10442 | 5031 | VIP | 1500.00 | 20 | 2026-12-21 16:00:00 | 2027-02-19 20:00:00 |

**Validation and failure.** If a rule fails, the exception leaves the transaction and nothing is stored:

| Input | Message |
|---|---|
| Pera Etkinlik Salonu, 6 Mar 2027 19:30–21:30 (event 17 is there 19:00–21:00) | "Pera Etkinlik Salonu already has another event from 06 Mar 2027 19:00 to 06 Mar 2027 21:00. Choose another time or venue." |
| A start in the past | "The event must start in the future." |
| End before start, blank title | Shown on the field; the CHECKs would also refuse them (error 3819) |
| A ticket type with more seats than are left | "The venue holds 800 on the event date; the other ticket types already use … seats, so at most … are left." |
| A second "Standard" for the same event | Refused by UNIQUE (`event_id`, `name`), error 1062, shown as a message |
| Sales ending after the start | "Ticket sales must end by the start of the event." |
| Publish without ticket types | "Add at least one ticket type before publishing." |

![Figure E-5: creating an event at an occupied venue is refused, and nothing is stored.](screenshots/events_create_overlap.png)

*Figure E-5: creating an event at an occupied venue is refused, and nothing is stored.*

#### R: search, event page and My events (FR-12, FR-09, FR-10)

The search is Q-10 with Q-15 beside it, the event page Q-11 and Q-14, and My events Q-12 and Q-13
(section 4.4). A draft is shown only to its organizer and the admin; anyone else gets 404, so they do
not even learn that it exists.

#### U: edit an event and a ticket type (FR-09, FR-11)

```sql
UPDATE ticket_types SET name = %s, price = %s, quota = %s, sales_start = %s, sales_end = %s
WHERE ticket_type_id = %s AND event_id = %s;      -- only if no ticket of this type exists

UPDATE events SET title = %s, description = %s, category_id = %s, venue_id = %s,
                  start_time = %s, end_time = %s
WHERE event_id = %s AND organizer_id = %s AND status IN ('draft', 'published');
```

When the date, venue or category changes, the edit repeats the checks of create: active venue and
category, no overlap (the event itself is left out), and capacity and sales periods for the new date.

**Input:** VIP price ₺1,500 → ₺400 while nothing was sold; title → "Evidence Jazz Trio Night: Two
Sets" and end 22:30 → 23:00. **Result:** "Ticket type updated.", "Event updated." The "Premium" label
of VIP (Q-14) disappeared, because ₺400 is below the published concert average of ₺492.11.

| event_id | title | start_time | end_time | status |
|---|---|---|---|---|
| 5031 | Evidence Jazz Trio Night: Two Sets | 2027-02-19 20:00:00 | 2027-02-19 23:00:00 | published |

| ticket_type_id | name | price | quota |
|---|---|---|---|
| 10441 | Standard | 450.00 | 80 |
| 10442 | VIP | 400.00 | 20 |

![Figure E-6: event 5031 after the updates: new title and end time, VIP at ₺400 without Premium.](screenshots/events_detail_updated.png)

*Figure E-6: event 5031 after the updates: new title and end time, VIP at ₺400 without Premium.*

![Figure E-7: MySQL rows after the two updates.](screenshots/events_update_db.png)

*Figure E-7: MySQL rows after the two updates.*

**After a sale.** Attendee 2 bought 2 Standard tickets (order 35041, ticketing module). The edit page
now says "Tickets have been sold, so only the title and description can change." The date, venue and
category fields are read-only. A forged request that changes the date anyway is refused by the server:
"Tickets have been sold: only the title and description can change. Cancel the event if it cannot
take place as planned." The sold Standard type can no longer be edited or removed.

![Figure E-8: the edit page after a sale: only the title and description can change.](screenshots/events_edit_locked.png)

*Figure E-8: the edit page after a sale: only the title and description can change.*

![Figure E-9: a request with a changed date, sent anyway, is refused by the server.](screenshots/events_edit_refused.png)

*Figure E-9: a request with a changed date, sent anyway, is refused by the server.*

#### D: delete an unsold event, cancel a sold one (FR-10)

```sql
DELETE FROM events WHERE event_id = %s AND organizer_id = %s;   -- ticket types go by CASCADE
```

**Input:** a draft "Evidence Draft To Delete" (event 5032) with one ticket type, then Delete.
**Result:** "Event deleted." Both the event and its ticket type are gone:

| Query | Result |
|---|---|
| `SELECT COUNT(*) FROM events WHERE event_id = 5032` | 0 |
| `SELECT COUNT(*) FROM ticket_types WHERE event_id = 5032` | 0 |

Event 5031 has tickets, so the page shows Delete greyed out: "Can't be deleted: 2 tickets sold. Cancel
the event instead." The route checks this too, and below it the database refuses a physical delete:

```
DELETE FROM events WHERE event_id = 5031;
ERROR 1451 (23000) at line 1: Cannot delete or update a parent row: a foreign key constraint fails
(`data_menders`.`tickets`, CONSTRAINT `tickets_ibfk_2` FOREIGN KEY (`ticket_type_id`)
REFERENCES `ticket_types` (`ticket_type_id`) ON DELETE RESTRICT)
```

The CASCADE from events reaches ticket_types, but the RESTRICT from tickets stops it. So the database
itself enforces "delete only if nothing was sold".

![Figure E-10: Delete greyed out with the reason on an event with tickets.](screenshots/events_delete_refused.png)

*Figure E-10: Delete greyed out with the reason on an event with tickets.*

![Figure E-11: MySQL: draft 5032 and its ticket type are gone after Delete in the app; a DELETE of event 5031 fails with error 1451.](screenshots/events_delete_db.png)

*Figure E-11: MySQL: draft 5032 and its ticket type are gone after Delete in the app; a DELETE of event 5031 fails with error 1451.*

**Cancel (logical delete)** runs in one transaction:

```sql
UPDATE events SET status = 'cancelled', cancelled_at = NOW()
WHERE event_id = %s AND status = 'published' AND start_time > NOW();
-- if this changed 0 rows (the event started meanwhile), everything is rolled back

UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = GREATEST(NOW(), o.created_at)
WHERE o.status = 'paid'
  AND EXISTS (SELECT 1 FROM tickets t
              JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
              WHERE t.order_id = o.order_id AND tt.event_id = %s);
```

**Input:** Cancel event on 5031. **Result:** "Event cancelled. 1 paid order(s) were cancelled and their
seats released."

| event_id | status | cancelled_at |
|---|---|---|
| 5031 | cancelled | 2026-12-21 16:58:06 |

| order_id | user_id | status | created_at | cancelled_at | tickets |
|---|---|---|---|---|---|
| 35041 | 2 | cancelled | 2026-12-21 16:57:59 | 2026-12-21 16:58:06 | 2 |

The event and its tickets are still stored, so the buyer's order history and the dashboards stay
correct. Cancelling is refused for drafts, for events that have started, and once a guest was checked in.

![Figure E-12: event 5031 after Cancel event.](screenshots/events_cancelled.png)

*Figure E-12: event 5031 after Cancel event.*

![Figure E-13: MySQL rows of the event and its order after the cancel.](screenshots/events_cancel_db.png)

*Figure E-13: MySQL rows of the event and its order after the cancel.*

### 4.3 Complex SQL Queries

| Query ID / purpose | Related FR ID | Tables / SQL techniques | Responsible member |
|---|---|---|---|
| Q-10: search with filters and paging | FR-12, NFR-05 | events, venues, event_categories, organizer_profiles, users, ticket_types / 5 JOINs, derived table with MIN, FULLTEXT `MATCH … AGAINST`, keyset paging | Mustafa Kerem Erten |
| Q-11: ticket types of an event with seats left and sales state | FR-12 | ticket_types, events, organizer_profiles, users, tickets, orders / LEFT JOIN with a condition on paid orders, COUNT, GROUP BY, CASE | Mustafa Kerem Erten |
| Q-12: organizer's events with tickets sold, revenue and "deletable" | FR-09, FR-10 | events, ticket_types, tickets, orders / LEFT JOINs, COUNT(DISTINCT), SUM, COALESCE, GROUP BY, conditional aggregation for the tab counts | Mustafa Kerem Erten |
| Q-13: published events in the next 7 days without a paid ticket | FR-20 | events, ticket_types, tickets, orders / nested NOT EXISTS | Mustafa Kerem Erten |
| Q-14: ticket types priced above their category's average | FR-11 | ticket_types, events / derived table with AVG and GROUP BY (correlated subquery on the event page) | Mustafa Kerem Erten |
| Q-15: city and category pairs with the most upcoming events | FR-12 | events, venues, event_categories / JOIN, GROUP BY, HAVING, ORDER BY | Mustafa Kerem Erten |

Changes from Milestone 2 are in section 2.5. In the file every input is a user variable (`organizer`,
`event_id`, …); in the application it is a `%s` parameter.

### 4.4 Complex Query Implementation and Evidence

#### Q-10: event search

Page: `/events/` (`index()`). Inputs: keyword, category, city, date range, maximum price, "on sale
now", sort and the keyset of the previous page. Only the chosen filters are added to the WHERE clause.

```sql
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, p.min_price
FROM events e
JOIN venues v              ON v.venue_id    = e.venue_id
JOIN event_categories c    ON c.category_id = e.category_id
JOIN organizer_profiles op ON op.user_id    = e.organizer_id AND op.status = 'approved'
JOIN users u               ON u.user_id     = op.user_id AND u.is_active = TRUE
LEFT JOIN (SELECT event_id, MIN(price) AS min_price
           FROM ticket_types WHERE sales_end > NOW() GROUP BY event_id) p ON p.event_id = e.event_id
WHERE e.status = 'published'
  AND e.start_time >= date_from AND e.start_time < date_to
  AND e.category_id = category
  AND v.city = city
  AND p.min_price <= max_price
  AND MATCH(e.title, e.description) AGAINST (keyword IN BOOLEAN MODE)
  AND (e.start_time, e.event_id) > (last_start, last_id)   -- only on later pages
ORDER BY e.start_time, e.event_id
LIMIT 20;
```

- The lowest price is computed per event in a derived table, only from ticket types that are still on sale.
- Events of suspended organizers or organizers who are no longer approved disappear through the joins.
- The keyword is first cleaned by `search_terms()`. Only letters, digits and `_` remain, words under
  3 letters are dropped, and each word gets `*` (so "rock" also finds "rocks"). The keyword is still
  bound as a parameter. `EXPLAIN` shows "Full-text index search on e using ft_events_text".
- Keyset paging continues after the last row shown instead of skipping rows with OFFSET. The
  application has one keyset per sort order (date, price, newest).

Output for `rock*`, Concert, İstanbul, until 2028-01-01, at most ₺300:

| event_id | title | start_time | venue | city | category | min_price |
|---|---|---|---|---|---|---|
| 11 | Winter Rock Night | 2027-12-11 20:00:00 | Mavi Sahne | İstanbul | Concert | 250.00 |

![Figure E-14: the search page with the same filters (Q-10), route `/events/`, function `index()`.](screenshots/events_search.png)

*Figure E-14: the search page with the same filters (Q-10), route `/events/`, function `index()`.*

#### Q-11: ticket types of an event

Page: `/events/<id>` (`detail()`). Input: the event's id.

```sql
SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota,
       tt.quota - COUNT(o.order_id) AS remaining,
       CASE WHEN e.status = 'cancelled' THEN 'cancelled'
            WHEN e.status = 'draft'     THEN 'not_published'
            WHEN op.status <> 'approved' OR u.is_active = FALSE THEN 'unavailable'
            WHEN NOW() < tt.sales_start THEN 'not_started'
            WHEN NOW() > tt.sales_end   THEN 'closed'
            WHEN tt.quota - COUNT(o.order_id) <= 0 THEN 'sold_out'
            ELSE 'on_sale' END AS sale_state
FROM ticket_types tt
JOIN events e              ON e.event_id = tt.event_id
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users u               ON u.user_id  = op.user_id
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = event_id
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end,
         e.status, op.status, u.is_active
ORDER BY tt.price;
```

The paid condition is in the ON clause of the LEFT JOIN, not in WHERE. A ticket of a cancelled order
then gives a NULL `order_id`, which COUNT does not count, and a type without tickets still appears with
all its seats.

Output for event 11:

| ticket_type_id | name | price | quota | remaining | sale_state |
|---|---|---|---|---|---|
| 22 | Student | 250.00 | 20 | 15 | on_sale |
| 21 | Standard | 350.00 | 60 | 50 | on_sale |
| 23 | VIP | 700.00 | 10 | 0 | sold_out |

![Figure E-15: event 11 on its page: seats left and sales state, VIP sold out (Q-11); route `/events/<id>`, function `detail()`.](screenshots/events_detail_q11.png)

*Figure E-15: event 11 on its page: seats left and sales state, VIP sold out (Q-11); route `/events/<id>`, function `detail()`.*

#### Q-12: the organizer's events

Page: `/events/mine` (`mine()`). Inputs: the organizer's id, the tab, the title search and the page.

```sql
SELECT e.event_id, e.title, e.start_time, e.status,
       COUNT(DISTINCT tt.ticket_type_id) AS type_count,
       COUNT(o.order_id) AS tickets_sold,
       COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price END), 0) AS revenue,
       (COUNT(t.ticket_id) = 0) AS deletable
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
WHERE e.organizer_id = organizer
  AND e.status = 'published' AND e.start_time > NOW()        -- the "Upcoming" tab
GROUP BY e.event_id, e.title, e.start_time, e.status
ORDER BY e.start_time, e.event_id
LIMIT 20 OFFSET 20;                                         -- page 2

SELECT COALESCE(SUM(status = 'published' AND start_time > NOW()), 0)  AS upcoming,
       COALESCE(SUM(status = 'published' AND start_time <= NOW()), 0) AS past,
       COALESCE(SUM(status = 'draft'), 0)                             AS drafts,
       COALESCE(SUM(status = 'cancelled'), 0)                         AS cancelled,
       COUNT(*)                                                       AS `all`
FROM events WHERE organizer_id = organizer;
```

The join gives one row per ticket, so ticket types are counted with DISTINCT. `tickets_sold` counts
only paid tickets, while `deletable` counts every ticket, because a ticket of a cancelled order also
blocks the delete (it stays in the buyer's history).

Output for the example organizer of the query file, all tabs, newest first (first 3 of 20 rows), and
the tab counts:

| event_id | title | start_time | status | type_count | tickets_sold | revenue | deletable |
|---|---|---|---|---|---|---|---|
| 1268 | Ceramics Meetup | 2027-12-19 14:30:00 | published | 2 | 0 | 0.00 | 1 |
| 1275 | Hands-on Chess | 2027-12-18 18:00:00 | published | 2 | 0 | 0.00 | 1 |
| 160 | Ankara Summer Festival | 2027-12-18 10:30:00 | published | 2 | 19 | 13490.00 | 0 |

| upcoming | past | drafts | cancelled | all |
|---|---|---|---|---|
| 162 | 109 | 16 | 21 | 308 |

#### Q-13: events in the next 7 days without a sale

Page: `/events/mine`, yellow box above the tabs. Input: the organizer's id.

```sql
SELECT e.event_id, e.title, e.start_time
FROM events e
WHERE e.organizer_id = organizer AND e.status = 'published'
  AND e.start_time BETWEEN NOW() AND NOW() + INTERVAL 7 DAY
  AND NOT EXISTS (SELECT 1
                  FROM ticket_types tt
                  JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                  JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
                  WHERE tt.event_id = e.event_id);
```

The inner query looks for one paid ticket of the event; NOT EXISTS keeps the events where there is none.

Output for the same organizer on 21 Dec 2026: no rows at first, because the only event in the next 7 days,
İzmir Dance Festival (25 Dec), has 13 tickets. After "Evidence Pottery Evening" was published for
26 Dec 20:00 without sales, the box showed it: "Starting within 7 days without any sale: Evidence
Pottery Evening (26 Dec 20:00)".

![Figure E-16: My events with the tab counts (Q-12) and the box for an event within 7 days without a sale (Q-13); route `/events/mine`, function `mine()`.](screenshots/events_my_events.png)

*Figure E-16: My events with the tab counts (Q-12) and the box for an event within 7 days without a sale (Q-13); route `/events/mine`, function `mine()`.*

#### Q-14: ticket types above their category's average

Query file (whole site):

```sql
SELECT e.title, tt.name, tt.price
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
JOIN (SELECT e2.category_id, AVG(tt2.price) AS avg_price
      FROM ticket_types tt2
      JOIN events e2 ON e2.event_id = tt2.event_id
      WHERE e2.status = 'published'
      GROUP BY e2.category_id) a ON a.category_id = e.category_id
WHERE e.status = 'published'
  AND tt.price > a.avg_price
ORDER BY e.title, tt.price DESC;
```

On the event page (one event, 1–3 types) the same question is a correlated subquery in Q-11's select
list. That runs the subquery for those few rows only:

```sql
(tt.price > (SELECT AVG(tt2.price) FROM ticket_types tt2
             JOIN events e2 ON e2.event_id = tt2.event_id
             WHERE e2.category_id = e.category_id AND e2.status = 'published')) AS premium
```

Output: 3,805 rows on the full data; the first two:

| title | name | price |
|---|---|---|
| A Midsummer Night's Dream | VIP | 1160.00 |
| A Midsummer Night's Dream | VIP | 510.00 |

On event 5031 the VIP type at ₺1,500 was marked "Premium" (concert average ₺492.11), and the mark was
gone after the price was changed to ₺400 (section 4.2, operation U).

#### Q-15: popular city and category pairs

Page: `/events/`, "Popular now" links above the results (top 6). Input: the minimum number of events (2).

```sql
SELECT v.city, c.name AS category, COUNT(*) AS upcoming_events
FROM events e
JOIN venues v           ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE e.status = 'published' AND e.start_time > NOW()
GROUP BY v.city, c.name
HAVING COUNT(*) >= min_events
ORDER BY upcoming_events DESC;
```

Output: 88 pairs; the first three:

| city | category | upcoming_events |
|---|---|---|
| İstanbul | Conference | 67 |
| İstanbul | Festival | 63 |
| İstanbul | Cinema | 62 |

## 5. Flask Architecture and Application Documentation

### 5.1 Technology Stack and Project Structure

**Stack** (`requirements.txt`, the same for the whole team):

| Part | Technology |
|---|---|
| Language and framework | Python 3.11+, Flask 3.1.3 with Jinja2 templates |
| DBMS | MySQL 8.4.13, InnoDB |
| Database driver | mysql-connector-python 26.10.0, raw parameterized SQL, no ORM, no SQLite |
| Configuration | python-dotenv 1.2.3 (`.env`, not in Git; `.env.example` shows the keys) |
| Tests | pytest 9.1.1 |
| Front end | Bootstrap 5 classes from the shared `base.html`, plus `app/static/css/events.css` and `app/static/js/events.js` for my pages |

**Project structure.** The application factory in `app/__init__.py` registers one blueprint per module
(`auth`, `admin`, `events`, `tickets`, `social`, `main`). The parts of the tree that belong to my module:

```
app/
  __init__.py                     registers events_bp with url_prefix="/events"
  db.py                           shared helpers: get_db(), query(), execute(), transaction()
  events/routes.py                blueprint "events": all routes, checks and SQL of this module
  templates/events/               index, detail, mine, form, ticket_types, ticket_type_form,
                                  _ticket_type_fields, _ui (macros shared by these pages)
  static/css/events.css           styles of the events pages
  static/js/events.js             form helpers: fill buttons, duration, character counters, copy link
sql/
  schema.sql                      CREATE TABLE events, ticket_types (with the other modules' tables)
  data.sql                        events section: events 1-30, ticket types 1-60
  generated_events_data.sql       events 31-5030, ticket types 61-10440 (demo dataset)
  events_crud.sql, events_queries.sql
scripts/generate_events_data.py   writes sql/generated_events_data.sql
tests/test_events_module.py       25 tests
```

| Part | File |
|---|---|
| Blueprint `events`, prefix `/events` | `app/events/routes.py` |
| Pages | `app/templates/events/`: `index`, `detail`, `mine`, `form`, `ticket_types`, `ticket_type_form`, `_ticket_type_fields`, `_ui` (shared macros) |
| Raw SQL | `sql/events_crud.sql`, `sql/events_queries.sql` |
| Data generator | `scripts/generate_events_data.py` → `sql/generated_events_data.sql` |
| Tests | `tests/test_events_module.py` (25 tests) |

### 5.2 Database Connectivity and Raw SQL Integration

**Connection.** `app/config.py` reads `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD` and `DB_NAME` from
the `.env` file; no password is in the code. `app/db.py` (shared by the team) opens one connection per
request and closes it when the request ends:

```python
def get_db():
    if "db" not in g:
        cfg = current_app.config
        g.db = mysql.connector.connect(
            host=cfg["DB_HOST"], port=cfg["DB_PORT"],
            user=cfg["DB_USER"], password=cfg["DB_PASSWORD"],   # from .env
            database=cfg["DB_NAME"], charset="utf8mb4", autocommit=False)
    return g.db

def query(sql, params=(), one=False):
    cur = get_db().cursor(dictionary=True)
    try:
        cur.execute(sql, params)                 # values always travel as params
        return cur.fetchone() if one else cur.fetchall()
    finally:
        cur.close()
```

My routes read with `query()` and change data only inside `transaction()` (below). The SQL of each
operation is in section 4.

**Parameters.** All SQL is written by hand and gets its values as `%s` parameters (NFR-06). Only fixed fragments
are joined into the SQL text: the conditions of the chosen filters, and the ORDER BY and keyset of one
of the three sorts in `SEARCH_SORTS`. A sort name that is not in that list falls back to "date", so
nothing the user types becomes SQL.

```python
conditions = ["e.status = 'published'", "e.start_time >= %s"]
params = [max(date_from, now) if date_from else now]     # a past "from" date shows no past events
if category:
    conditions.append("e.category_id = %s")
    params.append(category)
terms = search_terms(keyword)                              # letters and digits only, see Q-10
if terms:
    conditions.append("MATCH(e.title, e.description) AGAINST (%s IN BOOLEAN MODE)")
    params.append(terms)
```

Every change runs in `_tx()`. It first commits the read snapshot that the login check left open, then
uses `transaction()` of `app/db.py`, which commits at the end and rolls back on any exception:

```python
contextmanager
def _tx():
    get_db().commit()
    with transaction() as cur:
        yield cur
```

Locks are always taken in the same order: account (`FOR SHARE`), then venues in ascending id
(`FOR UPDATE`), then the event, then its ticket types. The venue module takes the same order, so a
capacity change and a new ticket type cannot both pass their checks, and no deadlock occurs. Locking
the venue row also serializes two requests that try to book the same slot.

Error handling:

- A broken rule raises `EventRuleError`. The form opens again with the message (HTTP 400), and nothing is stored.
- CHECK violations (3819) and duplicate names (1062) become messages, not an HTTP 500.
- A DELETE that hits the RESTRICT key (`IntegrityError`) shows "cancel it instead".

### 5.3 Routes, Pages and Database Operations

| Route / method | View function / page | FR ID / role | DB operation / query ID |
|---|---|---|---|
| `/events/` (GET) | `index` / `index.html` | FR-12, NFR-05 / everyone | SELECT / Q-10, Q-15 |
| `/events/<id>` (GET) | `detail` / `detail.html` | FR-12 / everyone; drafts only for the organizer and admin | SELECT / Q-11, Q-14, capacity, ticket counts, related events |
| `/events/<id>/calendar.ics` (GET) | `calendar` / file download | FR-12 / everyone who can see the event | SELECT event |
| `/events/mine` (GET) | `mine` / `mine.html` | FR-09, FR-10, FR-20 / organizer | SELECT / Q-12, Q-13 |
| `/events/new` (GET, POST) | `create` / `form.html` | FR-09 / organizer | Transaction: INSERT events (`?copy=<id>` fills the form from an own event) |
| `/events/<id>/edit` (GET, POST) | `edit` / `form.html` | FR-09 / the event's organizer | Transaction: UPDATE events |
| `/events/<id>/publish` (POST) | `publish` / redirect | FR-09 / the event's organizer | Transaction: UPDATE events |
| `/events/<id>/cancel` (POST) | `cancel` / redirect | FR-10 / the event's organizer | Transaction: UPDATE events, orders |
| `/events/<id>/delete` (POST) | `delete` / redirect to My events | FR-10 / the event's organizer | Transaction: DELETE events (CASCADE ticket_types) |
| `/events/<id>/ticket-types` (GET, POST) | `ticket_types` / `ticket_types.html` | FR-11 / the event's organizer | SELECT; transaction: INSERT ticket_types |
| `/events/<id>/ticket-types/<tt>/edit` (GET, POST) | `ticket_type_edit` / `ticket_type_form.html` | FR-11 / the event's organizer | Transaction: UPDATE ticket_types |
| `/events/<id>/ticket-types/<tt>/delete` (POST) | `ticket_type_delete` / redirect | FR-11 / the event's organizer | Transaction: DELETE ticket_types |

### 5.4 Web Interface and Integrated Application Flow

1. The organizer opens "New event", fills in the form and saves. `create()` checks the place and time
   and inserts a draft, then redirects to the ticket types page.
2. On that page the organizer adds ticket types. The page shows how many seats of the venue are used on
   the event date. Then they press "Publish the event".
3. Visitors find the event with the search (Q-10) or the "Popular now" links (Q-15). The event page
   shows the seats left (Q-11) and "Premium" prices (Q-14). "Buy tickets" leads to the ticketing module,
   and "Save" and "Follow" to the social module.
4. On My events the organizer follows the sales (Q-12) and sees the events of the next 7 days without
   a sale (Q-13). From there they can edit, duplicate, cancel or delete an event.
5. Every form is sent with POST and answered with a redirect. A refresh does not send it again.

**How the parts work together.** A Jinja form (for example `form.html`) posts to a view function. The
view reads and checks the fields in Python (`_read_event_form()`), runs the raw SQL in one transaction
and redirects. The next GET page runs its SELECTs and passes the rows to the template, which only
displays them. Messages from refused rules come back through Flask's `flash()` or on the form itself.
The screenshots of the CRUD steps are in section 4.2 (E-1 to E-13) and of the query pages in
section 4.4 (E-14 to E-16).

### 5.5 Authentication and Authorization

Login, registration, password hashing and the session (HttpOnly cookie, 30 minutes without activity)
belong to the accounts module and are documented in its part. My routes use its decorator, and every
write repeats the check against the database, because a role in the session could be out of date:

```python
bp.route("/new", methods=["GET", "POST"])
role_required("organizer")            # accounts module: other roles get 403, guests go to the login page
def create():
    ...
    with _tx() as cur:
        _check_organizer(cur)          # still active, role organizer, profile approved (FOR SHARE)
        ...

bp.before_request
def protect_event_forms():             # CSRF: every POST must carry the session's token
    if request.method == "POST":
        token = session.get("events_csrf", "")
        submitted = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token.encode(), submitted.encode()):
            abort(403)
```

Allowed and denied access, checked with the Flask test client on the final code:

| Request | Response |
|---|---|
| Guest opens `/events/mine` or `/events/new` | 302 to the login page |
| Attendee or admin opens `/events/new` | 403 |
| Organizer edits, publishes, cancels or deletes another organizer's event | 403 (`_lock_own_event` compares `organizer_id`) |
| Anyone but the organizer or the admin opens a draft | 404 |
| Organizer whose account was suspended or whose approval was revoked sends a form | 403 (`_check_organizer` reads the account again, `FOR SHARE`) |
| POST without the CSRF token of the session | 403 |

Allowed access is shown in section 4.2: the organizer creates, edits, cancels and deletes their own
events (E-1 to E-13).

![Figure E-17: an attendee opens `/events/new` and gets the access denied page (403).](screenshots/events_forbidden.png)

*Figure E-17: an attendee opens `/events/new` and gets the access denied page (403).*

## 6. Setup Instructions, Challenges, and Report Quality

### 6.1 Setup and Run Instructions

The same steps are in `README.md`. Prerequisites: Python 3.11 or later, MySQL 8.4.13 (the server
used for this report), Git.

```bash
# 1. clone
git clone https://github.com/Demir-Demirtas/Database-Systems-Team-Project.git
cd Database-Systems-Team-Project

# 2. virtual environment and packages
python -m venv venv
venv\Scripts\activate                 # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

# 3. configuration without secrets in Git
copy .env.example .env                # macOS/Linux: cp .env.example .env
#    then set DB_PASSWORD (your MySQL password) and a random SECRET_KEY in .env

# 4. database: schema, then the base data (the tests use this)
mysql -u root -p --default-character-set=utf8mb4 < sql/schema.sql
mysql -u root -p --default-character-set=utf8mb4 data_menders < sql/data.sql

# 5. optional: the full demo dataset, in this order, after step 4
mysql -u root -p --default-character-set=utf8mb4 data_menders < sql/generated_users_data.sql
mysql -u root -p --default-character-set=utf8mb4 data_menders < sql/generated_venues_data.sql
mysql -u root -p --default-character-set=utf8mb4 data_menders < sql/generated_events_data.sql
mysql -u root -p --default-character-set=utf8mb4 data_menders < sql/generated_orders_data.sql
mysql -u root -p --default-character-set=utf8mb4 data_menders < sql/generated_social_data.sql

# 6. run, then open http://127.0.0.1:5000/events/
python run.py
```

**Verification.**

1. Open `/events/`: the search lists upcoming published events.
2. Log in as an organizer account of the sample data and open "My events". Then create an event, add a ticket type, publish it
   and find it on the search page.
3. Run the tests. They create their own rows, remove them at the end and restore every row they
   change. They pass on the base data and on the full dataset:

```bash
python -m pytest tests/test_events_module.py -v      # 25 passed
python -m pytest -q                                   # whole team suite: 163 passed
```

### 6.2 Final Data Population

| Table | Source / method | Actual rows | Script / consistency notes |
|---|---|---|---|
| events | Sample data, written by hand | 30 (22 published, 4 cancelled, 4 draft) | `sql/data.sql`. Events 1–10 are in the past, 11–30 upcoming. |
| ticket_types | Sample data | 60 | 1–3 per event, total quota at most 100 per event |
| events | Generated bulk data | 5,000 (IDs 31–5030) | `scripts/generate_events_data.py`, standard library only, fixed seed. It writes `sql/generated_events_data.sql` and reads the venues, capacities and categories from the other data files. |
| ticket_types | Generated bulk data | 10,380 (IDs 61–10440) | same script |

With the full demo dataset there are 5,030 events (4,419 published, 312 draft, 299 cancelled) and
10,440 ticket types; 35,040 orders and 99,707 tickets refer to them. The generated rows follow the
rules of the application. A check of each rule on MySQL returned 0 rows:

- the events belong to approved, active organizers and are created after the approval
- the venues and categories are active
- the quota fits the capacity on the event date
- `created_at <= sales_start < sales_end <= start_time`
- drafts are upcoming, and cancelled events were cancelled before their start
- no two events that are not cancelled overlap at one venue

### 6.3 Challenges and Solutions

| Challenge | Solution / design decision | Result / remaining limitation |
|---|---|---|
| **Slow Q-14 on the full data.** The correlated subquery computed the category average again for each of the ~10,000 ticket types. | The averages are computed once in a derived table and joined. The event page keeps the correlated form for its 1–3 rows. | 17.7 s → 62 ms, with the same rows. |
| **Search input broke the SQL.** `%%%` reached MATCH as a syntax error (MySQL 1064) and gave HTTP 500. | `search_terms()` keeps only letters, digits and `_`, and the result is still a parameter. A test sends `%%%`, `(`, `--`, `ab.com` and an SQL fragment. | Always HTTP 200; "İstanbul" still finds 123 events. |
| **One venue, two events at once.** Nothing stopped it, and the generated data had such pairs. | Overlap check on create, edit and publish, with the venue row locked `FOR UPDATE` so that two requests cannot take the same slot. The generator moves clashing events to a free venue of the same size, preferring the same city. | 0 overlapping pairs. Back-to-back events are allowed, and a cancelled event frees its slot. |
| **Edits after an admin deactivated a category or venue.** The form could not even save a new title. | The event keeps its own inactive category and venue for title edits. A new date there, or a move to another inactive one, is refused, and so is publishing into an inactive category. | Tested in both directions. |
| **Stale data and lock order.** Every request starts a read snapshot (login check), so a check could see old data. The venue module locks the same rows. | `_tx()` commits the old snapshot first. All checks use locking reads, in the order account → venues → event → ticket types. | The rule held with two MySQL sessions adding seats at the same moment: the second waits and is then refused. |
| **Cancel at the moment of the start.** The event UPDATE could change 0 rows while the orders were still cancelled. | The route checks the row count of the event UPDATE and raises, so the whole transaction is rolled back. | A test moves the start into the past between the check and the UPDATE: nothing changes. |
| **"Why can't I delete this event?"** Delete failed for events with tickets of cancelled orders, which the sold counter does not show. | Delete is greyed out with the reason, counting paid tickets and tickets of cancelled orders separately. | The rule (FK RESTRICT) is unchanged. Now it is explained. |

**Remaining limitations.** A venue is booked only for the event's own start and end time, with no time
before or after for setting up the stage. An event takes place at one venue only. The search finds
whole words of 3 or more letters (prefix match), not parts of words.

#### Performance on the full dataset (NFR-05)

MySQL 8.4.13 and Flask on a laptop, 5,030 events, 35,040 orders and 99,707 tickets. Flask test client,
query and page rendering, median of 7 requests, logged in as an organizer with 308 events
(21 Dec 2026):

| Page | Median |
|---|---|
| Search, no filters (Q-10, Q-15) | 97 ms |
| Search with a keyword | 71 ms |
| Search with city, category and maximum price | 73 ms |
| Search with a date range | 72 ms |
| Search sorted by price | 97 ms |
| Search, a later page (keyset) | 96 ms |
| Event page, event 11 (Q-11, Q-14) | 22 ms |
| My events, Upcoming tab (Q-12, Q-13) | 34 ms |
| My events, All tab | 47 ms |

All are far below the one-second target. The search does not read tickets, and the event page reads
only the tickets of one event.

#### Tests

`tests/test_events_module.py` has 25 tests, and all pass. The whole team suite passes in one run on the
same database (163 passed).

| Group | Tests |
|---|---|
| Search: upcoming only, keyword and hostile input, filters and keyset paging, out-of-range prices, past "from" date, "on sale now", every sort pages through each event once | 7 |
| Event page: draft visibility, links to the social and ticketing modules, calendar download | 3 |
| My events: tabs, title search and pages; Duplicate only from own events | 2 |
| Access control and CSRF | 2 |
| Life cycle and rules: create → types → publish → cancel → delete, form validation, capacity on the event date, sales end by the start, sold-event rules, venue double booking, edit after deactivation, publish needs an active category | 8 |
| Cancel rules: past event, after check-in, start passing during the cancel | 3 |

![Figure E-18: the events tests on the full dataset, and the result of the whole team suite.](screenshots/events_tests.png)

*Figure E-18: the events tests on the full dataset, and the result of the whole team suite.*

## 7. Individual Contributions

| Member / student ID | GitHub username | Tables / FR IDs | Implemented work / query IDs |
|---|---|---|---|
| Mustafa Kerem Erten / 150240712 | `kerem-erten` | events, ticket_types / FR-09, FR-10, FR-11, FR-12, NFR-05, NFR-06 | Event and ticket type CRUD with the capacity, sales period and venue overlap rules; search, event page and My events; Q-10, Q-11, Q-12, Q-13, Q-14, Q-15; sample and generated events data; `sql/events_crud.sql`, `sql/events_queries.sql`; `tests/test_events_module.py` |

Done in Milestone 4 (commits by `kerem-erten` since the Milestone 3 report):

| Commit | Date | Change |
|---|---|---|
| `ace1468`, `6ff36a6`, `99d7049` | 2026-12-11 | Cancel refused after check-in; out-of-range price filters ignored; tests and CRUD script |
| `c66cb40`, `2f2fb8a` | 2026-12-11 | A past "from" date no longer lists past events; test |
| `bff2493` … `fa1629b` (10 commits) | 2026-12-18 | Usability overhaul: sorting, quick filters, My events tabs and pages, calendar download, Duplicate, seat bars, capacity use on the ticket types page; tests |
| `52f737d`, `bcab2a7` | 2026-12-18 | Q-12 as used by My events; generated events spread over all organizers |
| `41569e4`, `2c4e800`, `9d233da`, `3d19268` | 2026-12-18 | Q-14 with a derived table (17.7 s → 62 ms); example values of Q-10 and Q-13 |
| `1284b78` | 2026-12-21 | Search with `%`, editing after deactivation, venue double booking; tests |
| `3006134` | 2026-12-21 | Generator moves overlapping events to free venues |
| `cdfebc5` | 2026-12-21 | Disabled Delete button with the reason |
| `1430f7c` | 2026-12-21 | Publishing into an inactive category refused; cancel rolled back if the event started meanwhile; tests |

Also this document.
