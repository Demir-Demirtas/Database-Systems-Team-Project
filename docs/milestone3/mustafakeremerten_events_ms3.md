# Milestone 3: Events module (events, ticket_types)

Mustafa Kerem Erten, team Data Menders
Requirements: FR-09, FR-10, FR-11, FR-12, NFR-05, NFR-06

## 1. What was implemented

| Part | Files |
|---|---|
| Tables and constraints | `sql/schema.sql` (events, ticket_types) |
| Sample data | `sql/data.sql`, events section (30 events, 60 ticket types) |
| Raw SQL scripts | `sql/events_crud.sql`, `sql/events_queries.sql` |
| Flask routes | `app/events/routes.py` (blueprint `events`, prefix `/events`) |
| Pages | `app/templates/events/` (index, detail, mine, form, ticket_types, ticket_type_form, `_ticket_type_fields`) |
| Bulk demo data | `scripts/generate_events_data.py` → `sql/generated_events_data.sql` (5,000 events, 10,380 ticket types) |
| Tests | `tests/test_events_module.py` |

## 2. Database implementation

`events` has a surrogate key and three foreign keys: `organizer_id` → `organizer_profiles` (only approved organizers have a profile), `venue_id` → `venues` and `category_id` → `event_categories`, all ON DELETE RESTRICT. `ticket_types.event_id` → `events` is ON DELETE CASCADE, so deleting an unsold draft removes its ticket types, while the RESTRICT key from `tickets` makes the database refuse to delete anything that has been sold.

CHECK constraints enforced by MySQL:
- events: `end_time > start_time`, `created_at <= start_time`, non-blank title, status in draft / published / cancelled (case sensitive), `cancelled_at` set exactly for cancelled events and never before `created_at`
- ticket_types: non-blank name, `price >= 0`, `quota > 0`, `sales_end > sales_start`, UNIQUE (event_id, name)

Indexes for the search (NFR-05): (status, start_time), category_id, venue_id, (organizer_id, start_time) and a FULLTEXT index on (title, description).

Rules that span tables are checked in the routes inside one transaction: the sales period ends by the event start, and the total quota of an event fits the venue's capacity on the event date (`venue_capacities`, latest `valid_from <= start_time`).

## 3. Sample data

30 events (IDs 1–30) by organizers 3, 4, 9 and 10 at venues 1–10, following the team's ID plan. Events 1–10 are in the past and 11–30 upcoming; 22 are published, 4 cancelled and 4 draft. Each event has 1–3 ticket types (60 in total) with a total quota of at most 100, which fits every venue. Every event is created after its organizer was approved and before its sales start. The data loads without errors together with the other sections, and the orders and tickets of the ticketing module refer to these ticket types without any quota or sales-period violation.

**Bulk data for the search and performance checks.** `scripts/generate_events_data.py` (standard library only, fixed seed, so every run gives the same file) writes `sql/generated_events_data.sql` with 5,000 more events (IDs 31–5030) and 10,380 ticket types (IDs 61–10440). It reads the venues, their capacities and the categories from `sql/data.sql` and `sql/generated_venues_data.sql`, so it is loaded after both, only into a demo database:

```
mysql -u root -p data_menders < sql/generated_venues_data.sql
mysql -u root -p data_menders < sql/generated_events_data.sql
```

The generated rows follow the same rules as the application: the events are spread over all 69 approved, active organizers (the demo organizers 3, 4, 9 and 10 get about 300 each, the others 7–204), each created at least a day after its organizer was approved, and never by an organizer who buys tickets for it in the ticketing data; only active venues and categories; the total quota of each event fits the venue capacity on its date; `created_at <= sales_start < sales_end <= start_time`; drafts are upcoming and cancelled events were cancelled before they started. After loading all generated data, a check of these rules on MySQL found no violation (0 rows each). The mix is 4,397 published (1,253 of them past), 308 draft and 295 cancelled events.

**Search speed with 5,030 events (NFR-05).** Measured through the Flask test client with all generated data loaded (5,030 events, 35,041 orders, 99,709 tickets; query and page rendering, median of 7 runs): search without filters 93 ms, with a keyword 64 ms, with city, category and maximum price 70 ms, with a date range 70 ms, a later page 94 ms; an event page 21 ms; "My events" of the organizer with the most events (344) 39 ms, all tabs 54 ms. This is far below the one-second target. `EXPLAIN` shows the keyword search using the FULLTEXT index (`ft_events_text`). The search does not read tickets, and the event page reads only the tickets of one event.

## 4. Routes and the SQL they run

| Route | Method | Who | What happens in the database |
|---|---|---|---|
| `/events/` | GET | everyone | Q-10 search: published, upcoming events of approved, active organizers; optional filters (keyword, category, city, date range, maximum price) are added only when used; keyset paging (20 per page); Q-15 "popular now" |
| `/events/<id>` | GET | everyone | Event, venue, category, organizer; Q-11 ticket types with remaining seats and sales state; Q-14 "Premium" badge; capacity on the event date. Drafts only for their organizer. Links to the other modules: "Buy tickets" (ticketing, shown when a type is on sale and the purchase page exists), "Save" and "Follow" (social, using its shared button macros), and the organizer's page |
| `/events/mine` | GET | organizer | Q-12 own events with ticket types, tickets sold, revenue and "deletable"; Q-13 warning for events in the next 7 days without sales |
| `/events/new` | GET, POST | organizer | INSERT a draft at an active venue and category; refused if the venue has no capacity for that date |
| `/events/<id>/edit` | GET, POST | owner | UPDATE; date, venue and category can change only while no ticket exists, with capacity and sales periods checked again |
| `/events/<id>/publish` | POST | owner | UPDATE draft → published; needs a future start, at least one ticket type and a total quota within the capacity |
| `/events/<id>/cancel` | POST | owner | One transaction: event → cancelled, its paid orders → cancelled (`cancelled_at = GREATEST(NOW(), created_at)`); only for an upcoming published event with no checked-in ticket (check-in opens 3 hours before the start) |
| `/events/<id>/delete` | POST | owner | DELETE only when no ticket exists; otherwise the user is asked to cancel |
| `/events/<id>/ticket-types` | GET, POST | owner | List types with tickets sold; INSERT a type if its sales end by the event start and the quota fits the capacity |
| `/events/<id>/ticket-types/<tt>/edit` | GET, POST | owner | UPDATE only while the type has no tickets; capacity checked again |
| `/events/<id>/ticket-types/<tt>/delete` | POST | owner | DELETE only without tickets; a published event keeps at least one type |

Every value is passed as a `%s` parameter (NFR-06); only fixed SQL fragments are joined, for example in the search:

```python
conditions = ["e.status = 'published'", "e.start_time >= %s"]
params = [date_from or _db_now()]
if category:
    conditions.append("e.category_id = %s")
    params.append(category)
terms = search_terms(keyword)          # removes FULLTEXT operators, keeps words of 3+ letters
if terms:
    conditions.append("MATCH(e.title, e.description) AGAINST (%s IN BOOLEAN MODE)")
    params.append(terms)
...
rows = query("SELECT ... WHERE " + " AND ".join(conditions) + " ORDER BY e.start_time, e.event_id LIMIT %s",
             tuple(params) + (PAGE_SIZE + 1,))
```

Adding a ticket type, with the locking order agreed with the venue module (account, then venue, then event, then ticket types):

```python
with _tx() as cur:
    _check_organizer(cur)                          # active organizer with an approved profile (FOR SHARE)
    event, _ = _lock_own_event(cur, event_id)      # venue row FOR UPDATE, then the event row FOR UPDATE
    other = sum(t["quota"] for t in _quota_rows(cur, event_id))   # ticket types FOR UPDATE
    _check_type_against_event(cur, event, values, other, _db_now(cur))
    cur.execute("INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end) "
                "VALUES (%s, %s, %s, %s, %s, %s)", (...))
```

```sql
-- capacity of the venue on the event date (inside _check_type_against_event)
SELECT capacity FROM venue_capacities
WHERE venue_id = %s AND valid_from <= %s          -- the event's start time
ORDER BY valid_from DESC LIMIT 1 FOR SHARE;
```

Cancelling an event:

```sql
UPDATE events SET status = 'cancelled', cancelled_at = NOW()
WHERE event_id = %s AND status = 'published' AND start_time > NOW();

UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = GREATEST(NOW(), o.created_at)
WHERE o.status = 'paid'
  AND EXISTS (SELECT 1 FROM tickets t
              JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
              WHERE t.order_id = o.order_id AND tt.event_id = %s);
```

## 5. Design decisions

- **Fresh data in transactions.** Every request first reads the user's role, and the connection is not in autocommit mode, so a read snapshot is already open. The write routes commit it away before their transaction and use locking reads (FOR UPDATE / FOR SHARE) for every check.
- **Same lock order as venue management.** Account → venue(s) in ascending id → event → ticket types. Then a capacity change and a new ticket type cannot both pass their checks at the same time, and both modules take these locks in the same order.
- **Errors become messages.** Rule violations, duplicate names (1062) and CHECK violations (3819) are shown on the form or as a message instead of an HTTP 500 (tested with invalid forms and hostile search input).
- **CSRF.** Every form of the blueprint carries a session token, checked on each POST (same approach as the admin module).
- **Search input.** Characters that are FULLTEXT operators would change the search or cause MySQL error 1064, so they are removed before the keyword is bound as a parameter.

## 6. Testing

`tests/test_events_module.py` runs through the Flask test client against the local demo database. Temporary events are deleted again and changed demo rows are restored. The 15 tests cover:

- search shows only upcoming published events, keyword search, hostile keywords such as `a@b.com`, `(`, `--` or an SQL fragment, filters and keyset paging
- draft visibility, the cancelled-event page, 404 for unknown events
- access control (guest, attendee, another organizer) and CSRF
- the full life cycle: create draft, publish refused without ticket types, add type, duplicate name refused, publish, last type of a published event cannot be removed, cancel, delete
- form validation (past start, end before start, blank title)
- capacity on the event date for adding and editing ticket types, sales ending after the event start
- an event with sold tickets: rescheduling refused, title change allowed, sold ticket type and event cannot be removed
- a past event cannot be cancelled, and neither can an event with a checked-in ticket
- out-of-range price filters such as `1e999` or `inf` are ignored instead of causing an error
- the links to the social module (organizer page, Save, Follow) and that the "Buy tickets" link appears only when the ticketing module provides its purchase page

Result on MySQL with the team's current main (including the social module): the events tests pass (15 passed), and the whole team suite passes in one run (149 passed). `sql/events_crud.sql` and `sql/events_queries.sql` also run without errors and leave the sample data unchanged.

## 7. Screenshots

Taken from the running application with the demo data, logged in as organizer 3 (Mehmet Kaya).

**Search** (`/events/`, Q-10 and Q-15): filters, "popular now" pairs, upcoming published events with their lowest price.

![Search page](screenshots/events_search.jpg)

**Event page** (`/events/11`, Q-11 and Q-14): seats left and sales state per ticket type, VIP sold out, "Premium" for prices above the category average, venue capacity on the event date; the organizer link and the "Save" and "Follow" buttons of the social module.

![Event page](screenshots/events_event_page.jpg)

**My events** (`/events/mine`, Q-12): status, ticket types, tickets sold, revenue and whether the event can still be deleted.

![My events](screenshots/events_my_events.jpg)

**Ticket types** (`/events/13/ticket-types`, FR-11): seats used against the capacity on the event date; types with sold tickets are locked.

![Ticket types](screenshots/events_ticket_types.jpg)

**New event** (`/events/new`, FR-09): the event is created as a draft.

![New event](screenshots/events_new_event.jpg)

## 8. Contribution (commits by kerem-erten)

| Commit | Date | Change |
|---|---|---|
| ebb498b | 2026-11-30 | Events sample data, CRUD and query scripts |
| c2d7a2c | 2026-12-01 | User variables instead of %s placeholders in the SQL scripts |
| 08c59ba | 2026-12-02 | FULLTEXT search and keyset paging; old data generator removed |
| 42804de | 2026-12-08 | Edge cases from the review: cancel, publish, ticket types, search, new CHECKs, re-dated sample events |
| e754d9f | 2026-12-09 | Ticket-type quotas against the venue capacity on the event date |
| 23e3b04 | 2026-12-09 | Flask routes and pages of the events module |
| b0de2bb | 2026-12-09 | Tests of the events module |
| 517130c | 2026-12-09 | This Milestone 3 report with screenshots |
| "Link event page to social and ticketing" | 2026-12-10 | Save, Follow and Buy tickets on the event page; organizer link; test |
| "Add bulk events data generator" | 2026-12-10 | 5,000 generated events and 10,380 ticket types for the search and performance checks |

The last two hashes are shown by `git log --author=kerem-erten`.

