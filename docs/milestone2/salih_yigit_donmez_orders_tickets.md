# Milestone 2: Ticketing module (orders, tickets)

- Responsible member: Salih Yiğit Dönmez (150230051)
- Requirements covered: FR-13, FR-14, FR-15, FR-16, NFR-07, NFR-08
- Tables: `orders`, `tickets` (SQL in `sql/schema.sql`, section "Salih Yiğit Dönmez")

The sections are numbered like the sections of `BBF302E_Milestone2_Template.docx`, and each table has the same columns as the template table, so the rows can be copied into the document as they are.
IDs with a letter (DR-T1, Q-T1) are temporary; the person merging the document can renumber them.

## 2. Entity Identification and Completeness

| Entity | Purpose / information represented | Related FR ID(s) |
|---|---|---|
| Order | One checkout by an attendee. It records the buyer, the purchase time, the payment method (there is no real payment, as set in the Milestone 1 scope) and whether the order is still paid or was cancelled. An order groups one or more tickets of a single event. | FR-13, FR-14, FR-15 |
| Ticket | A single admission ticket inside an order. It records the ticket type, which gives the event and the price, a unique 12-character code that cannot be guessed, and the time the ticket was checked in at the entrance. | FR-13, FR-14, FR-15, FR-16 |

## 3. Relationships and Cardinality Correctness

### 3.1 ER diagram (ticketing part)

The ticketing part of the ER diagram in Mermaid (crow's foot) notation, for the member who draws the team diagram.
`USERS`, `TICKET_TYPES` and `EVENTS` belong to other members, so only the columns used here are shown.

```mermaid
erDiagram
    USERS ||--o{ ORDERS : places
    ORDERS ||--|{ TICKETS : contains
    TICKET_TYPES ||--o{ TICKETS : "issued as"
    EVENTS ||--o{ TICKET_TYPES : offers

    USERS {
        int user_id PK
        varchar full_name
        varchar email
    }
    ORDERS {
        int order_id PK
        int user_id FK
        varchar payment_method
        varchar status
        datetime created_at
        datetime cancelled_at
    }
    TICKETS {
        int ticket_id PK
        int order_id FK
        int ticket_type_id FK
        char ticket_code UK
        datetime checked_in_at
    }
    TICKET_TYPES {
        int ticket_type_id PK
        int event_id FK
        decimal price
        int quota
        datetime sales_start
        datetime sales_end
    }
    EVENTS {
        int event_id PK
        datetime start_time
    }
```

### 3.2 Relationship details

| Entity A | Relationship | Entity B | Cardinality | Explanation |
|---|---|---|---|---|
| User | places | Order | 1:N | An attendee can place many orders, and each order has exactly one buyer. Participation is mandatory for Order, since an order cannot exist without a buyer, and optional for User, since most users have no orders yet. |
| Order | contains | Ticket | 1:N | An order has one or more tickets, and each ticket belongs to exactly one order. Participation is mandatory on both sides: tickets are only created inside an order, and the purchase transaction never commits an order without at least one ticket (NFR-07). |
| Ticket Type | is issued as | Ticket | 1:N | A ticket type (e.g., "Student" for one event) is issued as many tickets, and each ticket has exactly one type. Participation is mandatory for Ticket and optional for Ticket Type, because a new type has no sales yet. Tickets in paid orders can never exceed the type's quota (NFR-07). |
| Order | includes | Ticket Type | M:N | One order can include several ticket types (e.g., 2 Standard + 1 Student), and one ticket type is sold in many orders. The Ticket entity resolves this as the associative entity between Order and Ticket Type. Each individual ticket is its own row instead of one row with a quantity, because every ticket needs its own code and check-in state (FR-13, FR-16). |

Business rules that come with these relationships:
- All tickets of an order belong to the same event, so the whole order can be cancelled "before the event starts" (FR-15). The purchase transaction checks this.
- The "user attends event" relationship is derived through Order → Ticket → Ticket Type → Event and is not stored separately.

## 4. Data Requirements

| Data Req. ID | Data requirement / information needed | Related FR ID(s) | Relevant entities |
|---|---|---|---|
| DR-T1 | Store each order with the attendee who placed it, the date and time of purchase, the payment method, its status (paid or cancelled) and, if it was cancelled, the cancellation time. | FR-13, FR-14, FR-15 | Order, User |
| DR-T2 | Store every individual ticket with its order, its ticket type (which gives the event and price) and a unique, randomly generated 12-character code. | FR-13, NFR-08 | Ticket, Order, Ticket Type |
| DR-T3 | For each ticket type, get the number of seats sold and remaining (quota minus tickets in paid orders). To accept or refuse a purchase, the ticket type's sales period and the event's start time must also be readable. | FR-12, FR-13, FR-15, NFR-07 | Ticket, Order, Ticket Type, Event |
| DR-T4 | Store whether and when each ticket was checked in, so a used ticket is rejected when it is scanned again. | FR-16, NFR-08 | Ticket |
| DR-T5 | For each of an attendee's orders, get the event (title, start time), the number of tickets, the total amount and whether the event is upcoming or past. This is used to list orders and to check the cancellation deadline. | FR-14, FR-15 | Order, Ticket, Ticket Type, Event |
| DR-T6 | For each event, get the attendee list (name, e-mail, ticket type, check-in status) and the check-in rate. | FR-16, FR-20 | User, Order, Ticket, Ticket Type, Event |
| DR-T7 | Give the organizer and admin dashboards their sales data: tickets sold and revenue by ticket type, category and month. | FR-08, FR-20 | Order, Ticket, Ticket Type, Event |

## 5. ER-to-Relational Schema Mapping and Table Planning

| ER component / relationship | Resulting table(s) | Mapping explanation / design decision |
|---|---|---|
| Order (strong entity) | orders | Own table with the surrogate key `order_id` (INT AUTO_INCREMENT). |
| User places Order (1:N) | users, orders | `user_id` is added as a foreign key on the N side (`orders.user_id → users.user_id`), NOT NULL because participation is mandatory. ON DELETE RESTRICT keeps the purchase history: when a user with orders deletes their account (FR-03), the accounts module anonymizes the row instead of deleting it (personal data removed, `is_active = FALSE`, `deleted_at` set), so their orders and the sales figures stay intact. |
| Ticket (associative entity) | tickets | Own table with the surrogate key `ticket_id`. `ticket_code` is a second candidate key (UNIQUE). It is not the primary key because it is a secret value (NFR-08) and should not be copied into other tables or URLs. |
| Order contains Ticket (1:N) | orders, tickets | `order_id` is a NOT NULL foreign key in `tickets`, with ON DELETE CASCADE because a ticket cannot exist without its order. |
| Ticket Type issued as Ticket (1:N) | ticket_types, tickets | `ticket_type_id` is a NOT NULL foreign key in `tickets` with ON DELETE RESTRICT. Once tickets are sold, the DBMS refuses to delete the ticket type, or the event through its ticket types, so FR-10 and FR-11 are enforced by the database (NFR-03). |
| Order includes Ticket Type (M:N) | tickets | `tickets` is the junction table, with the two foreign keys `order_id` and `ticket_type_id`. There is no composite key on (order_id, ticket_type_id), because one order can contain several tickets of the same type. |
| Derived attributes | None (computed by queries) | Order total, ticket price, ticket state (valid / used / cancelled) and remaining seats are not stored. Each of them is determined by other stored data, so storing it would add a transitive dependency and break 3NF (NFR-03). A stored value could also become inconsistent, for example a seat counter that no longer matches the actual number of tickets. |

### 5.1 Planned table overview

| # | Table name | Purpose | Related table(s) | Responsible member |
|---|---|---|---|---|
| 7 | orders | Stores ticket purchase orders: buyer, purchase time, payment method and paid/cancelled status. | users, tickets | Salih Yiğit Dönmez |
| 8 | tickets | Stores each individual ticket with its order, ticket type, unique code and check-in time. It also resolves the M:N between orders and ticket types. | orders, ticket_types | Salih Yiğit Dönmez |

## 6. Attributes, Keys, and Data Types

### Table 7: orders

Purpose: Stores ticket purchase orders placed by attendees. Responsible member: Salih Yiğit Dönmez

| Column | SQL data type | PK / FK (reference) | Nullability / Uniqueness / Other Constraints |
|---|---|---|---|
| order_id | INT | PK | NOT NULL, AUTO_INCREMENT |
| user_id | INT | FK → users(user_id) | NOT NULL, ON DELETE RESTRICT |
| payment_method | VARCHAR(20) | - | NOT NULL, CHECK IN ('credit_card', 'debit_card', 'bank_transfer', 'free') |
| status | VARCHAR(20) | - | NOT NULL, DEFAULT 'paid', CHECK IN ('paid', 'cancelled') |
| created_at | DATETIME | - | NOT NULL, DEFAULT CURRENT_TIMESTAMP |
| cancelled_at | DATETIME | - | NULL, set only when the order is cancelled |

Table-level constraints:
- `CHECK ((status = 'paid' AND cancelled_at IS NULL) OR (status = 'cancelled' AND cancelled_at IS NOT NULL))`: a paid order has no cancellation time, and a cancelled order always has one.
- `CHECK (cancelled_at IS NULL OR cancelled_at >= created_at)`

### Table 8: tickets

Purpose: Stores every individual ticket sold, with its unique code and check-in time. Responsible member: Salih Yiğit Dönmez

| Column | SQL data type | PK / FK (reference) | Nullability / Uniqueness / Other Constraints |
|---|---|---|---|
| ticket_id | INT | PK | NOT NULL, AUTO_INCREMENT |
| order_id | INT | FK → orders(order_id) | NOT NULL, ON DELETE CASCADE |
| ticket_type_id | INT | FK → ticket_types(ticket_type_id) | NOT NULL, ON DELETE RESTRICT |
| ticket_code | CHAR(12) | - (candidate key) | NOT NULL, UNIQUE, CHECK: exactly 12 characters from `A–Z` and `2–9`, without the look-alikes O, I, 0 and 1 |
| checked_in_at | DATETIME | - | NULL while the ticket is unused; set once at the entrance |

### Integrity rules and design decisions

- To prevent overselling (NFR-07), a purchase runs in one transaction. It locks the requested `ticket_types` rows with `SELECT … FOR UPDATE`, counts the tickets of those types in paid orders, and checks the quota, the sales period (`sales_start ≤ NOW() ≤ sales_end`) and that the event has not started. Only then does it insert the order and its tickets. If any step fails, the whole transaction is rolled back and no partial order remains.
- Ticket codes (NFR-08) are generated with Python's `secrets` module from a 32-character alphabet. That gives 32¹² ≈ 2⁶⁰ possible codes, with no relation to the ticket ID or to other tickets. `UNIQUE` prevents duplicates, and a code that collides is regenerated.
- A ticket can be checked in only once (NFR-08), because check-in is a single conditional `UPDATE … SET checked_in_at = NOW() WHERE ticket_code = ? AND checked_in_at IS NULL AND <order is paid>`. If two staff members scan the same code at the same time, InnoDB's row lock makes the second UPDATE re-read the row; it affects 0 rows, and that scan is rejected.
- Cancelling an order (FR-15) sets `status = 'cancelled'` and `cancelled_at`, and the rows stay for history. The seats become available again without any extra step, since sold counts include only paid orders.
- The price is not copied into `tickets`. FR-11 forbids editing a ticket type once it has sales, so `ticket_types.price` is always the price that was paid, and a copy would be redundant.

## 7. Data Population Planning

| Table / entity | Source or generation method | Estimated rows | Relationship / realism considerations |
|---|---|---|---|
| orders | Realistically generated sample data from a Python script (Faker, plus `random` with a fixed seed), written as INSERT statements into `sql/data.sql` (NFR-04). Generated after users, events and ticket types. | ~35,000 | Each order belongs to an existing attendee and to one event. `created_at` falls inside the ticket type's sales period and before the event starts. About 7% of orders are cancelled, with `cancelled_at` between `created_at` and the event start. Payment methods vary, and 'free' is used only when all prices are 0. |
| tickets | Same script, generated together with each order. | ~100,000 (the volume NFR-05 requires for performance tests) | 1 to 4 tickets per order (mostly 1 or 2), all from the same event. Tickets in paid orders never exceed a type's quota. Codes come from `secrets` and are unique. About 85% of valid tickets for past events are checked in, with `checked_in_at` between the event's start and end. Tickets for future events and tickets in cancelled orders are never checked in. |

## 8. CRUD Operation Planning

| Operation / scenario | C / R / U / D | User role | Affected tables | Related FR ID(s) | Database Interaction / Description |
|---|---|---|---|---|---|
| Buy tickets | C | Attendee | orders, tickets (reads ticket_types, events) | FR-13, NFR-07, NFR-08 | In one transaction, lock the requested ticket types (`SELECT … FOR UPDATE`) and check that the event is published and has not started, the sales period is open, and sold + requested ≤ quota. Then INSERT one `orders` row, and one `tickets` row with a random code for each ticket. COMMIT, or ROLLBACK and show an error message if anything fails. |
| List my orders and tickets | R | Attendee | orders, tickets, ticket_types, events | FR-14 | SELECT the user's orders joined to their tickets, ticket types and event, grouped per order (ticket count, total) and split into upcoming and past by `events.start_time`. |
| View order detail / ticket codes | R | Attendee | orders, tickets, ticket_types | FR-14 | SELECT one order with its tickets and codes, only if `orders.user_id` is the logged-in user (otherwise HTTP 403, NFR-02). |
| Cancel an order | U | Attendee | orders | FR-15 | UPDATE `status = 'cancelled'`, `cancelled_at = NOW()` only if the order belongs to the user, is still paid, its event has not started and none of its tickets is checked in. The seats are freed automatically, because only paid orders are counted. |
| Remaining seats of an event | R | Guest, Attendee | ticket_types, tickets, orders | FR-12, FR-13 | Aggregate query giving quota − tickets in paid orders for each ticket type (Q-T1). Used on the event page and before a purchase. |
| Attendee list of an event | R | Organizer | users, orders, tickets, ticket_types, events | FR-16 | SELECT the attendees and the check-in status of the paid tickets of an event that belongs to the logged-in organizer (Q-T3). |
| Check in a ticket | U | Organizer | tickets (reads orders, ticket_types) | FR-16, NFR-08 | One conditional UPDATE sets `checked_in_at = NOW()` for the code if it belongs to this event, its order is paid and it is not checked in yet. 0 affected rows means the ticket is rejected, and a follow-up SELECT finds the reason: unknown code, cancelled, or already used at a given time. |
| Delete orders / tickets | D | - | orders, tickets | FR-15 | The app does not physically delete orders. Cancellation works as a logical delete, so sales history and the dashboards (FR-08, FR-20) stay correct. If an order is ever deleted (e.g., in a data reset), ON DELETE CASCADE removes its tickets. |

## 9. Complex Query Planning

| Query ID / purpose | Related FR ID(s) | Tables involved | Planned techniques / expected result |
|---|---|---|---|
| Q-T1: Remaining seats per ticket type of an event | FR-12, FR-13 | ticket_types, tickets, orders | LEFT JOIN so that types with no sales still appear, join condition `status = 'paid'`, COUNT, GROUP BY. Returns each type's name, price, quota and remaining seats (quota − sold). |
| Q-T2: An attendee's orders split into upcoming and past | FR-14 | orders, tickets, ticket_types, events | 4-table JOIN, COUNT and SUM for the ticket count and order total, GROUP BY order, CASE on `start_time > NOW()`. Returns one row per order with the event, the total and 'upcoming' or 'past', newest first. |
| Q-T3: Attendee list and check-in rate of an event | FR-16, FR-20 | users, orders, tickets, ticket_types | Multi-table JOIN filtered by event and paid status. A second aggregate gives sold tickets, checked-in tickets and the check-in rate `COUNT(checked_in_at) / COUNT(*)` for each ticket type. |
| Q-T4: Sold-out ticket types of upcoming events | FR-12, FR-13 | ticket_types, events, tickets, orders | Correlated (nested) subquery: ticket types where quota ≤ (SELECT COUNT of tickets in paid orders of that type), limited to events with `start_time > NOW()`. Returns the event title and ticket type name, used to show "Sold out". |

### Appendix: draft SQL (for Milestone 3, not required by the template)

```sql
-- Q-T1  remaining seats per ticket type
SELECT tt.ticket_type_id, tt.name, tt.price, tt.quota,
       tt.quota - COUNT(o.order_id) AS remaining
FROM ticket_types tt
LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders  o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE tt.event_id = %s
GROUP BY tt.ticket_type_id, tt.name, tt.price, tt.quota;

-- Q-T2  my orders, upcoming / past
SELECT o.order_id, o.created_at, o.status, e.event_id, e.title, e.start_time,
       COUNT(*) AS ticket_count, SUM(tt.price) AS total_amount,
       CASE WHEN e.start_time > NOW() THEN 'upcoming' ELSE 'past' END AS period
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
WHERE o.user_id = %s
GROUP BY o.order_id, o.created_at, o.status, e.event_id, e.title, e.start_time
ORDER BY e.start_time DESC;

-- Q-T3  attendee list of an event
SELECT u.full_name, u.email, tt.name AS ticket_type, t.ticket_id, t.checked_in_at
FROM tickets t
JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
JOIN users u         ON u.user_id = o.user_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE tt.event_id = %s
ORDER BY u.full_name;

-- Q-T4  sold-out ticket types of upcoming events
SELECT e.title, tt.name, tt.quota
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE e.start_time > NOW()
  AND tt.quota <= (SELECT COUNT(*)
                   FROM tickets t JOIN orders o ON o.order_id = t.order_id
                   WHERE t.ticket_type_id = tt.ticket_type_id AND o.status = 'paid');

-- Check-in (NFR-08): exactly one of two simultaneous scans succeeds
UPDATE tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
SET t.checked_in_at = NOW()
WHERE t.ticket_code = %s AND tt.event_id = %s
  AND o.status = 'paid' AND t.checked_in_at IS NULL;

-- Cancel order (FR-15)
UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = NOW()
WHERE o.order_id = %s AND o.user_id = %s AND o.status = 'paid'
  AND NOT EXISTS (SELECT 1
                  FROM tickets t
                  JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                  JOIN events e        ON e.event_id = tt.event_id
                  WHERE t.order_id = o.order_id
                    AND (e.start_time <= NOW() OR t.checked_in_at IS NOT NULL));
```

## 10.2 Milestone 1 Scope Changes (ticketing part)

No significant changes. Clarifications made during the design:
- An order contains tickets of a single event, which FR-15 needs ("cancel before the event starts").
- The order total, ticket price and ticket state are calculated by queries and not stored (3NF, NFR-03).
- The application never physically deletes orders or tickets; cancelling is a status change.

## Notes for the team (not part of the template)

1. ER diagram: paste the Mermaid code from Section 3.1 into mermaid.live to get the ticketing part as an image.
2. Table numbers: 7 and 8 follow the order in `schema.sql` (Demir 1-2, Ufuk 3-4, Mustafa 5-6, me 7-8, Bünyamin 9-10).
