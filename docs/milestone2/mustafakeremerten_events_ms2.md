# Milestone 2: Data model for events and ticket types

Mustafa Kerem Erten, team Data Menders
Requirements: FR-09, FR-10, FR-11, FR-12, NFR-05, NFR-06
Tables: `events`, `ticket_types` (SQL in `sql/schema.sql`, data script in `scripts/generate_events_data.py`)

This document is my part of the team's Milestone 2 submission. It follows the order of the Milestone 2 instructions: data requirements, entities and relationships, relational mapping, attributes and keys, data population, CRUD operations, DBMS choice and complex queries. The tables of the other members are only mentioned where mine depend on them.

## 1. What my part of the system does

An organizer creates an event as a draft, adds ticket types to it (price, quota, sales period) and publishes it. Visitors search published events and open an event page that shows the ticket types and how many seats are left. An organizer can cancel a published event, or delete it if nothing was sold. The purchase of tickets belongs to Salih, but it depends on the data I define here, so the rules about quota, sales period and "no change after the first sale" are part of my model.

## 2. Data requirements

Each requirement is written with the functional requirement it comes from.

1. Events (FR-09). The system stores the organizer, venue and category of an event, its title, description, start and end time, and its status: draft, published or cancelled. The end must be after the start. The creation time and, for cancelled events, the cancellation time are also kept.
2. Deleting and cancelling (FR-10). It must be possible to tell whether any ticket was sold for an event. An event with sold tickets is never deleted, only cancelled, so that orders, dashboards and history stay correct.
3. Ticket types (FR-11). Each ticket type belongs to one event and has a name, a price of 0 or more, a quota above 0 and a sales start and end. Names are unique inside one event. A type with sold tickets cannot be changed, because the paid price is not copied into the ticket (Salih's design).
4. Search (FR-12, NFR-05). Published events must be searchable by keyword, category, city, date range and maximum price, in pages of 20, in under one second with 5,000 events and 100,000 tickets. The city comes from the venue and the lowest price from the ticket types.
5. Event page (FR-12). For one event: its details, venue, category, organizer, and for each ticket type the price, the quota and the remaining seats (quota minus tickets in paid orders).
6. Organizer view (FR-09, FR-10). An organizer sees their own events with status, number of ticket types, tickets sold and whether the event can still be deleted.
7. Data for other modules (FR-13, FR-15, FR-16, FR-18 to FR-20). Purchases need the quota and sales period, cancellation and check-in need the start time, and favorites and dashboards need the event data.
8. Safe access (NFR-06, NFR-02). All statements are parameterized, and every change to an event checks that it belongs to the logged-in organizer.

## 3. Entities, relationships and cardinalities

### Entities

Event is an event that an organizer publishes at a venue under one category. Ticket Type is one kind of ticket for one event, such as Standard, Student or VIP. Remaining seats, tickets sold and revenue are not entities or stored attributes, they are calculated from tickets and orders.

I considered a separate entity for the event status and one for the attendance of users at events. Status has three fixed values, so a column with a CHECK is enough. Attendance already exists through order, ticket and ticket type, so another table would only copy data.

### ER diagram

The diagram shows my entities and the entities they connect to.

```mermaid
erDiagram
    ORGANIZER_PROFILES ||--o{ EVENTS : organizes
    VENUES ||--o{ EVENTS : hosts
    EVENT_CATEGORIES ||--o{ EVENTS : classifies
    EVENTS ||--o{ TICKET_TYPES : offers
    TICKET_TYPES ||--o{ TICKETS : "issued as"

    ORGANIZER_PROFILES {
        int user_id PK
        varchar organization_name
    }
    VENUES {
        int venue_id PK
        varchar city
        int capacity
    }
    EVENT_CATEGORIES {
        int category_id PK
        varchar name
    }
    EVENTS {
        int event_id PK
        int organizer_id FK
        int venue_id FK
        int category_id FK
        varchar title
        text description
        datetime start_time
        datetime end_time
        varchar status
        datetime created_at
        datetime cancelled_at
    }
    TICKET_TYPES {
        int ticket_type_id PK
        int event_id FK
        varchar name
        decimal price
        int quota
        datetime sales_start
        datetime sales_end
    }
    TICKETS {
        int ticket_id PK
        int ticket_type_id FK
    }
```

### Relationships

| Relationship | Cardinality | Participation and meaning |
|---|---|---|
| Organizer profile organizes event | 1:N | Every event has exactly one organizer; an organizer may have no events yet. |
| Venue hosts event | 1:N | Every event takes place at exactly one venue; a venue may have no events. |
| Category classifies event | 1:N | Every event has exactly one category; a category may be empty. |
| Event offers ticket type | 1:N | A ticket type belongs to exactly one event. A draft may have no ticket type yet, but the application will not publish an event without one. |
| Ticket type is issued as ticket | 1:N | Modelled by Salih. A ticket type may have no tickets yet, and only then it can still be edited. |
| User attends event | M:N | Not a table of its own. It is resolved through orders and tickets, where ticket is the associative entity. |

My module has no 1:1 relationship. The one 1:1 relationship of the project (users and organizer_profiles) belongs to Demir.

Two rules cannot be written as a constraint in one table and are checked in the application: the sales period of a ticket type must end before the event starts, and the total quota of an event must not be above the venue capacity (the operation is refused and a warning message is shown).

## 4. Mapping to relational tables

The two entities become two tables, each with an auto-increment surrogate key. The 1:N relationships are mapped by putting a foreign key on the N side, and since participation of the N side is total, all of them are NOT NULL.

- `events.organizer_id` references `organizer_profiles(user_id)` and not `users`, so that the database guarantees that only users who have an organizer profile can own an event.
- `events.venue_id` and `events.category_id` reference venues and event_categories with ON DELETE RESTRICT, so a venue or category that is in use cannot be deleted by the admin pages (FR-05, FR-06).
- `ticket_types.event_id` references events with ON DELETE CASCADE, so deleting a draft event removes its ticket types. If any ticket was sold, the RESTRICT rule on `tickets.ticket_type_id` makes the whole DELETE fail. This means the database itself enforces "delete only if nothing was sold" (FR-10).
- The pair (event_id, name) is a candidate key of ticket_types and is declared UNIQUE. I kept a single-column primary key because the `tickets` table references it.
- The M:N relationship between users and events needs no table of its own, as explained above.
- Values that can be calculated are not stored: remaining seats, number sold, revenue, the cheapest price of an event, the city of an event and whether an event is upcoming or past. For example the city depends on the venue, so storing it in events would create a transitive dependency and break 3NF.

The planned tables are number 5 (events) and 6 (ticket_types) of the team's ten. They are listed with their related tables in the team document.

## 5. Attributes, keys and data types

### events

| Column | Type | Key | Constraints |
|---|---|---|---|
| event_id | INT | PK | AUTO_INCREMENT |
| organizer_id | INT | FK → organizer_profiles(user_id) | NOT NULL, ON DELETE RESTRICT |
| venue_id | INT | FK → venues(venue_id) | NOT NULL, ON DELETE RESTRICT |
| category_id | INT | FK → event_categories(category_id) | NOT NULL, ON DELETE RESTRICT |
| title | VARCHAR(150) | | NOT NULL |
| description | TEXT | | may be NULL |
| start_time | DATETIME | | NOT NULL |
| end_time | DATETIME | | NOT NULL, must be later than start_time |
| status | VARCHAR(20) | | NOT NULL, default 'draft', one of draft, published, cancelled |
| created_at | DATETIME | | NOT NULL, default current time |
| cancelled_at | DATETIME | | NULL unless the event is cancelled |

A CHECK makes `cancelled_at` required exactly when the status is 'cancelled'. Indexes: (status, start_time) for search and upcoming lists, category_id, venue_id, (organizer_id, start_time) for the organizer's list, and a FULLTEXT index on (title, description) for keyword search.

### ticket_types

| Column | Type | Key | Constraints |
|---|---|---|---|
| ticket_type_id | INT | PK | AUTO_INCREMENT |
| event_id | INT | FK → events(event_id) | NOT NULL, ON DELETE CASCADE |
| name | VARCHAR(50) | | NOT NULL |
| price | DECIMAL(10,2) | | NOT NULL, 0 or more |
| quota | INT | | NOT NULL, more than 0 |
| sales_start | DATETIME | | NOT NULL |
| sales_end | DATETIME | | NOT NULL, later than sales_start |

UNIQUE (event_id, name) also serves queries by event. An index on price supports the maximum price filter. DECIMAL is used for money so that sums have no rounding error.

All of these rules are enforced by the DBMS and not only in Python (NFR-03).

## 6. Data population

The sample data is generated, because no public dataset contains ticket types, quotas and sales periods. The script `scripts/generate_events_data.py` uses only the Python standard library and a fixed seed, so everyone gets the same data. It writes INSERT statements for `sql/data.sql`.

- About 5,000 events, the amount needed for the NFR-05 test. Titles are built from word lists for each category, and the duration depends on the category (a concert lasts a few hours, a festival a few days). Dates cover about 18 months so that past and upcoming events both exist. About 85% are published, 10% draft and 5% cancelled. Drafts are always in the future and a cancelled event is cancelled before it starts.
- About 10,500 ticket types, around two per event, from the names Standard, Student, Early Bird and VIP. Student is about 65% of the Standard price and VIP 2.5 times. Some events are free. The sum of the quotas of an event stays within the venue capacity, and sales start 2 to 8 weeks before the event.
- Order of loading: users, organizer_profiles, venues, event_categories, events, ticket_types, then Salih's orders and tickets. His script uses these events and ticket types, so no ticket is created above a quota or outside a sales period.

I ran the generator and checked its output (counts, status mix, no draft in the past, sales periods inside the event dates, no duplicate names).

## 7. CRUD operations

| Operation | Role | What happens in the database |
|---|---|---|
| Create event (C) | Organizer | INSERT into events with status 'draft' and the logged-in organizer as owner. Categories and venues for the form come from SELECT. |
| Edit event (U) | Owner | UPDATE the event WHERE it belongs to the organizer and is not cancelled. If 0 rows change, the request is refused (HTTP 403). |
| Publish event (U) | Owner | UPDATE status to 'published' only for a future draft that has at least one ticket type (EXISTS subquery). |
| Cancel event (U) | Owner | One transaction: set the event to 'cancelled', then set its paid orders to 'cancelled'. If either fails, both are rolled back. |
| Delete event (D) | Owner | DELETE only when no ticket exists. Ticket types go with it by CASCADE. If tickets exist, the foreign key refuses and the user is asked to cancel instead. |
| Add, edit, remove ticket type (C, U, D) | Owner | INSERT for a non-cancelled event of the organizer. UPDATE and DELETE only when no ticket exists for the type. Duplicate names, bad prices and bad dates are rejected by the constraints. |
| List my events (R) | Organizer | SELECT with counts of ticket types and sold tickets, 20 per page. |
| Search events (R) | Anyone | Parameterized SELECT with optional filters on published events, 20 per page. |
| Event page (R) | Anyone | One SELECT for the event, one aggregate for the ticket types and remaining seats. Drafts can only be opened by their organizer. |

## 8. Relational DBMS

The project uses MySQL 8.4 with the InnoDB engine, accessed with mysql-connector-python and raw SQL (no ORM, no SQLite). InnoDB gives foreign keys, CHECK constraints (MySQL 8.0.16 and later), transactions and row locks, and MySQL has FULLTEXT indexes for the keyword search.

## 9. Complex queries

| ID | Purpose | Techniques |
|---|---|---|
| Q-E1 | Event search with filters and paging (FR-12, NFR-05) | Join of events, venues and categories, a derived table with MIN(price) per event, FULLTEXT MATCH, LIMIT and OFFSET |
| Q-E2 | Ticket types of an event with remaining seats and sales state (FR-12) | LEFT JOIN with a condition on paid orders, COUNT, GROUP BY, CASE |
| Q-E3 | Organizer's events with tickets sold, revenue and "can be deleted" (FR-09, FR-10) | LEFT JOINs over four tables, GROUP BY, SUM, COUNT |
| Q-E4 | Events in the next 7 days without any sale (FR-20) | Nested query with NOT EXISTS |
| Q-E5 | Ticket types priced above the average of their category (FR-11) | Correlated subquery with AVG |
| Q-E6 | City and category pairs with the most upcoming events (FR-12) | Join, GROUP BY, HAVING, ORDER BY |

I ran all six on MySQL 8, together with the cancel transaction and the rejection of invalid data (wrong dates, bad status, negative price, zero quota, duplicate name, unknown organizer and deleting an event with tickets). All behaved as described above.

```sql
-- Q-E1 search (an optional condition is only added when its filter is used)
SELECT e.event_id, e.title, e.start_time, v.name AS venue, v.city,
       c.name AS category, p.min_price
FROM events e
JOIN venues v           ON v.venue_id    = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
LEFT JOIN (SELECT event_id, MIN(price) AS min_price
           FROM ticket_types GROUP BY event_id) p ON p.event_id = e.event_id
WHERE e.status = 'published' AND e.start_time >= %s
  AND (%s IS NULL OR e.start_time < %s)
  AND (%s IS NULL OR e.category_id = %s)
  AND (%s IS NULL OR v.city = %s)
  AND (%s IS NULL OR p.min_price <= %s)
  AND (%s IS NULL OR MATCH(e.title, e.description) AGAINST (%s IN NATURAL LANGUAGE MODE))
ORDER BY e.start_time
LIMIT 20 OFFSET %s;

-- Q-E2 remaining seats per ticket type
SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota,
       tt.quota - COUNT(o.order_id) AS remaining,
       CASE WHEN NOW() < tt.sales_start THEN 'not_started'
            WHEN NOW() > tt.sales_end   THEN 'closed'
            WHEN tt.quota - COUNT(o.order_id) <= 0 THEN 'sold_out'
            ELSE 'on_sale' END AS sale_state
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = %s
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota, tt.sales_start, tt.sales_end
ORDER BY tt.price;

-- Q-E3 organizer's events with sales
SELECT e.event_id, e.title, e.start_time, e.status,
       COUNT(DISTINCT tt.ticket_type_id) AS type_count,
       COUNT(o.order_id) AS tickets_sold,
       COALESCE(SUM(CASE WHEN o.order_id IS NOT NULL THEN tt.price END), 0) AS revenue,
       (COUNT(t.ticket_id) = 0) AS deletable
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
WHERE e.organizer_id = %s
GROUP BY e.event_id, e.title, e.start_time, e.status
ORDER BY e.start_time DESC
LIMIT 20 OFFSET %s;

-- Q-E4 published events in the next 7 days without a paid ticket
SELECT e.event_id, e.title, e.start_time
FROM events e
WHERE e.organizer_id = %s AND e.status = 'published'
  AND e.start_time BETWEEN NOW() AND NOW() + INTERVAL 7 DAY
  AND NOT EXISTS (SELECT 1 FROM ticket_types tt
                  JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                  JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
                  WHERE tt.event_id = e.event_id);

-- Q-E5 ticket types priced above the average of their category
SELECT e.title, tt.name, tt.price
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE tt.price > (SELECT AVG(tt2.price) FROM ticket_types tt2
                  JOIN events e2 ON e2.event_id = tt2.event_id
                  WHERE e2.category_id = e.category_id);

-- Q-E6 popular city and category pairs
SELECT v.city, c.name AS category, COUNT(*) AS upcoming_events
FROM events e
JOIN venues v           ON v.venue_id = e.venue_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE e.status = 'published' AND e.start_time > NOW()
GROUP BY v.city, c.name
HAVING COUNT(*) >= 5
ORDER BY upcoming_events DESC;
```

Statements that change data (they only act when nothing has been sold, and only for the owner):

```sql
-- edit a ticket type (FR-11)
UPDATE ticket_types tt
JOIN events e ON e.event_id = tt.event_id
SET tt.name = %s, tt.price = %s, tt.quota = %s, tt.sales_start = %s, tt.sales_end = %s
WHERE tt.ticket_type_id = %s AND e.organizer_id = %s AND e.status <> 'cancelled'
  AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.ticket_type_id = tt.ticket_type_id);

-- delete an event (FR-10)
DELETE FROM events
WHERE event_id = %s AND organizer_id = %s
  AND NOT EXISTS (SELECT 1 FROM ticket_types tt
                  JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                  WHERE tt.event_id = events.event_id);

-- cancel an event (FR-10): both statements in one transaction
UPDATE events SET status = 'cancelled', cancelled_at = NOW()
WHERE event_id = %s AND organizer_id = %s AND status = 'published';

UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = NOW()
WHERE o.status = 'paid'
  AND EXISTS (SELECT 1 FROM tickets t
              JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
              WHERE t.order_id = o.order_id AND tt.event_id = %s);
```
