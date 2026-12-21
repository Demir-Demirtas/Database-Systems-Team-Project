# Milestone 4: Ticketing module (orders, tickets)

Responsible member: Salih Yiğit Dönmez (150230051, GitHub `yigitdonmez`) · FR-13 to FR-16, NFR-07, NFR-08 · branch `tickets`

This is my part of the team's final report. The section numbers are those of the Milestone 4
template. Q-16 to Q-19 are called Q-T1 to Q-T4 in my SQL files. The outputs below come from the
application on the sample data (`schema.sql` and `data.sql`).

## 2.4 ER-to-relational mapping and final schema

| ER component | Resulting table(s) | Mapping explanation |
|---|---|---|
| Order (strong entity) | `orders` | One row per purchase. Surrogate key `order_id`. |
| Ticket (strong entity) | `tickets` | One row per seat. Surrogate key `ticket_id`; `ticket_code` is a second candidate key (UNIQUE). |
| User places Order (1:N) | `users`, `orders` | `orders.user_id` is a NOT NULL foreign key, because every order has exactly one buyer. ON DELETE RESTRICT. |
| Order contains Ticket (1:N) | `orders`, `tickets` | `tickets.order_id` is a NOT NULL foreign key, ON DELETE RESTRICT. That an order has at least one ticket cannot be written as a constraint; the purchase transaction inserts both together. |
| Ticket Type is issued as Ticket (1:N) | `ticket_types`, `tickets` | `tickets.ticket_type_id` is a NOT NULL foreign key, ON DELETE RESTRICT, so a type that has tickets cannot be deleted. |
| Derived attributes (order total, seats left, ticket state) | none | Calculated by queries and not stored. |

`tickets` also connects orders and ticket types: one order can contain several types and one type is
sold in many orders. It is not a plain junction table, because each ticket has its own code and
check-in time, and an order can contain several tickets of the same type.

```sql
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
```

## 2.5 Changes from previous milestones

| Component | Previous version | Final version | Reason |
|---|---|---|---|
| `tickets.order_id` (M2) | ON DELETE CASCADE | ON DELETE RESTRICT | Orders are never deleted. With CASCADE, one wrong DELETE would also remove the tickets and their check-in history. |
| Who can buy (M2) | Attendees | Any active user, but not for an event they organize | Organizers and admins also go to events. Buying for one's own event would distort the sales figures. |
| Purchase limits (M2) | None | 1 to 10 tickets per order, at most 10 per person and event | One person cannot buy up a quota. |
| Purchase form (M2) | A form sent twice created two orders, and a price change was not noticed | A form books only once, and the buyer pays only the price shown on the page | Double clicks and price changes while the page is open. |
| Check-in (M2) | Only `checked_in_at IS NULL` was written out | Own event, paid order, not used, and from 3 hours before the start until the end | M2 feedback: the conditions were not stated. |
| Q-16 (M2) | Remaining seats per ticket type | Cancellation rate and refunded amount per event | The old query repeated Q-11. |
| Q-18 (M2) | Attendee list with the check-in rate | Attendee list, only for the event's organizer | The rate is in Q-23. |
| Q-19 (M3) | Only in `sql/orders_queries.sql`, for all events | On `/tickets/checkin`, for the organizer's own events | The organizer sees which types are sold out and can add another type. |
| Bulk data file (M3) | Only INSERT statements | Ends with `ANALYZE TABLE` | Pages were slow right after loading (section 6.3). |
| Sample order 1 (M3) | Placed on 2026-09-06 | Placed on 2026-09-08 | The sales start of event 10 moved to 2026-09-07. |

## 3. Normalization

### 3.1 Functional dependencies and keys

| Relation | Candidate key(s) | Functional dependencies |
|---|---|---|
| orders | `order_id` | `order_id → user_id, payment_method, status, created_at, cancelled_at`<br>`cancelled_at → status` (from a CHECK, see 3.2) |
| tickets | `ticket_id`, `ticket_code` | `ticket_id → order_id, ticket_type_id, ticket_code, checked_in_at`<br>`ticket_code → ticket_id, order_id, ticket_type_id, checked_in_at` |

Prime attributes: `order_id` in orders; `ticket_id` and `ticket_code` in tickets.

Dependencies that do **not** hold, from the business rules:

- `user_id, created_at → order_id`: nothing stops one user from placing two orders in the same second (for two events).
- `order_id → ticket_type_id`: one order can contain several ticket types.
- `order_id, ticket_type_id → ticket_id`: one order can contain several tickets of the same type.
- `user_id → payment_method`: a user can pay differently each time.

### 3.2 Normal form analysis

| Relation | Normal form | Justification |
|---|---|---|
| orders | 2NF; 3NF and BCNF except for `cancelled_at → status`, a controlled redundancy | 1NF: every column holds one value. 2NF: the key is one column, so there is no partial dependency. The only determinant that is not a key is `cancelled_at`. |
| tickets | BCNF | 1NF: one row per ticket, no list of codes in an order. 2NF: both candidate keys are one column. BCNF: the only determinants are `ticket_id` and `ticket_code`, and both are candidate keys. |

**`cancelled_at → status`.** The CHECK constraint says that an order is `cancelled` exactly when
`cancelled_at` is set. So `status` can be derived from `cancelled_at`, and read strictly this is the
transitive dependency `order_id → cancelled_at → status`. We keep `status` on purpose:

- The usual danger of such a dependency is that the two values stop matching. Here the DBMS refuses
  that: a paid order with a cancel time and a cancelled order without one are both rejected with
  error 3819 (`test_orders_constraints`).
- Queries of all modules filter with `status = 'paid'`, which says what is meant.
- Full BCNF needs no new table: dropping `status` and testing `cancelled_at IS NULL` is enough, and
  no information is lost.

**Values that are not stored.** Storing them would add dependencies that break 3NF:

| Value | Depends on | Calculated in |
|---|---|---|
| Order total | the prices of the order's ticket types | Q-17 |
| Price of a ticket | `ticket_type_id → price` | join with `ticket_types` |
| Event of an order | `ticket_type_id → event_id` | join with `ticket_types` |
| Seats left | quota and paid tickets of the type | buy page, Q-19 |

The price is not copied into `tickets` because a ticket type cannot be changed once it has tickets
(FR-11). `ticket_types.price` is therefore always the price that was paid.

### 3.3 Normalization process

The two tables came directly from the ER diagram, so no existing table had to be split. To show why
the design has two tables, this is what one table for sales would look like:

```
SALE(ticket_id, ticket_code, checked_in_at,
     order_id, user_id, payment_method, status, created_at, cancelled_at,
     ticket_type_id, type_name, price, quota, event_id)
Candidate keys: ticket_id, ticket_code
```

| Problem dependency | Why it is a problem | Step | Result |
|---|---|---|---|
| `order_id → user_id, payment_method, status, created_at, cancelled_at` | `order_id` is not a key of SALE. The buyer is repeated on each ticket, and cancelling an order would have to change several rows. | Move these attributes to their own relation, keep `order_id` | **orders**(<u>order_id</u>, user_id, payment_method, status, created_at, cancelled_at) |
| `ticket_type_id → type_name, price, quota, event_id` | `ticket_type_id` is not a key of SALE. The price is repeated on each ticket, and a type without sales could not be stored. | Move these attributes to their own relation, keep `ticket_type_id` | **ticket_types**(<u>ticket_type_id</u>, event_id, name, price, quota, …) |
| none left | Only the candidate keys are determinants. | | **tickets**(<u>ticket_id</u>, ticket_code, order_id, ticket_type_id, checked_in_at) |

- **Lossless join.** In each step the shared attribute is the key of the new relation: `order_id` in
  orders and `ticket_type_id` in ticket_types. Joining the three tables gives exactly the rows of SALE.
- **Dependency preservation.** Each dependency in the table can be checked inside one relation. One
  business rule cannot: all tickets of an order are for one event (`order_id → event_id`). `order_id`
  and `event_id` are in different tables, so the purchase transaction checks it, and the test
  `test_sample_data_rule[one event per order]` checks it on the data.

## 4. SQL queries and CRUD

### 4.1 CRUD operations

| Operation / FR ID | C/R/U/D | Role / route | Tables | Responsible member |
|---|---|---|---|---|
| Buy tickets / FR-13 | C | Logged-in user, not the event's organizer / `POST /tickets/buy/<event_id>` | orders, tickets (reads users, events, ticket_types) | Salih Yiğit Dönmez |
| My orders, order page / FR-14 | R | Order owner / `GET /tickets/`, `GET /tickets/orders/<order_id>` | orders, tickets, ticket_types, events, venues | Salih Yiğit Dönmez |
| Attendee list / FR-16 | R | The event's organizer / `GET /tickets/checkin/<event_id>` | tickets, orders, users, ticket_types, events | Salih Yiğit Dönmez |
| Check in a ticket / FR-16 | U | The event's organizer / `POST /tickets/checkin/<event_id>` | tickets (reads orders, ticket_types, events) | Salih Yiğit Dönmez |
| Cancel an order / FR-15 | D (logical) | Order owner / `POST /tickets/orders/<order_id>/cancel` | orders (reads tickets, ticket_types, events) | Salih Yiğit Dönmez |

**Why the delete is logical.** An order is a financial record. If its rows were removed, the refunded
amount and the cancellation rate (Q-16) could not be calculated, and the sales and check-in history
would be lost. Cancelling therefore marks the order as deleted: its tickets are no longer valid, its
seats are for sale again, and it no longer counts in sales. A physical DELETE is not applicable for
this module, and the database refuses it with the RESTRICT foreign key (section 4.2, operation D).

### 4.2 CRUD implementation and evidence

All operations below were done through the application, as user 2 (attendee) and organizer 9. The
rows shown are the database contents after each step. Source: `app/tickets/routes.py`; the same SQL
with session variables is in `sql/orders_crud.sql`.

#### C: buy tickets (FR-13, NFR-07, NFR-08)

Everything runs in one transaction in `_place_order()`:

```sql
-- 1. lock the buyer, so two purchases of one person run one after the other
SELECT is_active FROM users WHERE user_id = %s FOR UPDATE;

-- 2. lock the event: it cannot be cancelled or edited during the purchase
SELECT e.event_id, e.organizer_id, e.status, (e.start_time > NOW()) AS upcoming,
       (op.status = 'approved' AND org.is_active = TRUE) AS organizer_ok
FROM events e
JOIN organizer_profiles op ON op.user_id = e.organizer_id
JOIN users org             ON org.user_id = e.organizer_id
WHERE e.event_id = %s
FOR SHARE OF e;

-- 3. the buyer's tickets for this event, and their newest order for it
SELECT COUNT(CASE WHEN o.status = 'paid' THEN 1 END) AS held, MAX(o.order_id) AS last_order_id
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE o.user_id = %s AND tt.event_id = %s;

-- 4. lock the chosen ticket types; a second buyer of the same type waits here
SELECT ticket_type_id, event_id, name, price, quota,
       (NOW() BETWEEN sales_start AND sales_end) AS on_sale
FROM ticket_types
WHERE ticket_type_id IN (%s, %s)
ORDER BY ticket_type_id
FOR UPDATE;

-- 5. count the sold seats with a locking read, which sees the latest committed rows
SELECT t.ticket_type_id, COUNT(*) AS sold
FROM tickets t
JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE t.ticket_type_id IN (%s, %s)
GROUP BY t.ticket_type_id
FOR SHARE;

-- 6. check the times again: steps 2 and 4 may have waited for a lock past the deadline
SELECT MIN(e.start_time > NOW()) AS upcoming,
       MIN(NOW() BETWEEN tt.sales_start AND tt.sales_end) AS on_sale
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE tt.ticket_type_id IN (%s, %s)
FOR SHARE;

-- 7. one order, and one row per ticket
INSERT INTO orders (user_id, payment_method) VALUES (%s, %s);
INSERT INTO tickets (order_id, ticket_type_id, ticket_code) VALUES (%s, %s, %s);
```

**Input:** 2 Standard (₺350) and 1 Student (₺250) for event 11, credit card.
**Expected:** one order, three tickets with different codes, three seats fewer.
**Result:** "Your tickets are booked. Show the codes below at the entrance."

| order_id | user_id | payment_method | status | created_at | cancelled_at |
|---|---|---|---|---|---|
| 41 | 2 | credit_card | paid | 2026-12-20 22:53:53 | NULL |

| ticket_id | order_id | ticket_type_id | ticket_code | checked_in_at |
|---|---|---|---|---|
| 81 | 41 | 21 | 7YPYKFCC55EQ | NULL |
| 82 | 41 | 21 | TQQHLVQ8ZLWT | NULL |
| 83 | 41 | 22 | G8GXZDBGXARC | NULL |

| Seats left of event 11 | Before | After buying | After cancelling |
|---|---|---|---|
| Standard (60) | 50 | 48 | 50 |
| Student (20) | 15 | 14 | 15 |
| VIP (10) | 0 | 0 | 0 |

**Validation and failure.** If a rule fails, an exception leaves the `transaction()` block and
everything is rolled back, so there is never an order without tickets. Examples, each with no new
row in `orders`:

| Input | Message |
|---|---|
| 1 ticket of the sold-out VIP type | "VIP: only 0 seat(s) left." |
| 11 tickets | "An order can have at most 10 tickets." |
| The same form sent twice | "This order was already placed, so it was not booked again." |
| The price changed while the page was open | "the price changed from … to …. Check the new total and buy again." |

#### R: my orders, order page and attendee list (FR-14, FR-16)

The order list is Q-17 and the attendee list is Q-18 (section 4.4). The tickets on the order page:

```sql
SELECT t.ticket_id, t.ticket_code, t.checked_in_at, tt.name AS ticket_type, tt.price
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE o.order_id = %s AND o.user_id = %s
ORDER BY t.ticket_id;
```

The `user_id` condition is part of the query. Another user who opens `/tickets/orders/41` gets 404,
so they do not even learn that the order exists.

#### U: check in a ticket (FR-16, NFR-08)

One conditional UPDATE decides whether the ticket is admitted. The number of hours is the constant
`CHECKIN_OPENS_HOURS`.

```sql
UPDATE tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
SET t.checked_in_at = NOW()
WHERE t.ticket_code = %s AND tt.event_id = %s AND e.organizer_id = %s
  AND o.status = 'paid' AND t.checked_in_at IS NULL
  AND NOW() BETWEEN e.start_time - INTERVAL 3 HOUR AND e.end_time;
```

**Input:** the code of ticket 84. Its event was created in the application one hour before the
start, so check-in was open.

| Step | Message | `checked_in_at` in the database |
|---|---|---|
| Before | | NULL |
| First scan | "DXSA2RX6CTHA: checked in. Ayşe Yılmaz, General." (1 row changed) | 2026-12-20 22:54:15 |
| Second scan | "DXSA2RX6CTHA: already used at 20 Dec 2026, 22:54." (0 rows changed) | unchanged |
| Code `ABC` | "That is not a ticket code: 12 characters, letters and the digits 2–9." | unchanged |
| Unknown code | "ABCDEFGHJKLM: unknown code for this event." | unchanged |

Two people scanning the same code at the same moment cannot both admit it: the second UPDATE waits
for the row lock and then finds `checked_in_at` already set.

#### D: cancel an order, logical delete (FR-15)

```sql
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

**Input:** order 41 from operation C.
**Result:** "Your order was cancelled and its seats were released."

| order_id | user_id | payment_method | status | created_at | cancelled_at |
|---|---|---|---|---|---|
| 41 | 2 | credit_card | cancelled | 2026-12-20 22:53:53 | 2026-12-20 22:53:59 |

The three tickets are still stored, and the seats are for sale again (last column of the seats table
above). No counter has to be updated, because only tickets of paid orders count as sold.

| Refused case | Response |
|---|---|
| Cancel again | "This order is already cancelled." |
| A ticket of the order was used | "A ticket of this order was already used, so the order cannot be cancelled." |
| The event has started | "The event has already started, so the order can no longer be cancelled." |
| Another user's order | 404 |

A physical delete is refused by the database:

```
DELETE FROM orders WHERE order_id = 41;
ERROR 1451 (23000): Cannot delete or update a parent row: a foreign key constraint fails
(... FOREIGN KEY (`order_id`) REFERENCES `orders` (`order_id`) ON DELETE RESTRICT)
```

### 4.3 Complex SQL queries

| Query ID / purpose | Related FR ID | Tables / SQL techniques | Responsible member |
|---|---|---|---|
| Q-16: cancellation rate and refunded amount per event | FR-15, FR-20 | events, ticket_types, tickets, orders / LEFT JOIN, `COUNT(DISTINCT CASE …)`, NULLIF, COALESCE, GROUP BY | Salih Yiğit Dönmez |
| Q-17: a user's orders, upcoming and past, with the total | FR-14 | orders, tickets, ticket_types, events / JOIN, COUNT, SUM, CASE, GROUP BY | Salih Yiğit Dönmez |
| Q-18: attendee list of an event | FR-16 | tickets, orders, users, ticket_types, events / 5-table JOIN, ownership filter | Salih Yiğit Dönmez |
| Q-19: sold-out ticket types of an organizer's upcoming events | FR-12, FR-13 | ticket_types, events, tickets, orders / correlated subquery with COUNT | Salih Yiğit Dönmez |

Changes from Milestone 2 are in section 2.5. All four can be run without Flask from
`sql/orders_queries.sql`; `test_queries_file` checks their results.

### 4.4 Complex query implementation and evidence

#### Q-16: cancellation rate and refunded amount per event

Page: `/tickets/checkin`, table "Cancellations" (`checkin_events()`). Input: the organizer's id.

```sql
SELECT e.event_id, e.title, e.start_time, e.status,
       COUNT(DISTINCT o.order_id)                                       AS orders,
       COUNT(DISTINCT CASE WHEN o.status = 'cancelled' THEN o.order_id END) AS cancelled_orders,
       ROUND(100 * COUNT(DISTINCT CASE WHEN o.status = 'cancelled' THEN o.order_id END)
                 / NULLIF(COUNT(DISTINCT o.order_id), 0), 1)            AS cancel_rate_pct,
       COALESCE(SUM(CASE WHEN o.status = 'cancelled' THEN tt.price END), 0) AS refunded_amount
FROM events e
LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
LEFT JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
LEFT JOIN orders o        ON o.order_id = t.order_id
WHERE e.organizer_id = @organizer_id AND e.status IN ('published', 'cancelled')
GROUP BY e.event_id, e.title, e.start_time, e.status
ORDER BY cancel_rate_pct IS NULL, cancel_rate_pct DESC, e.start_time;
```

The join gives one row per ticket. An order with three tickets appears three times, so orders are
counted with DISTINCT. The refund is the sum of ticket prices, so there every row counts. NULLIF
avoids a division by zero for events without orders; the page leaves those events out with HAVING.

Output for organizer 4 (first 3 of 7 rows):

| event_id | title | orders | cancelled_orders | cancel_rate_pct | refunded_amount |
|---|---|---|---|---|---|
| 10 | Late Night Laughs | 10 | 1 | 10.0 | 300.00 |
| 14 | Winter Light Festival | 4 | 0 | 0.0 | 0.00 |
| 2 | Beginner Pottery Workshop | 0 | 0 | NULL | 0.00 |

#### Q-17: a user's orders

Page: `/tickets/` (`index()`). Input: the logged-in user's id.

```sql
SELECT o.order_id, o.created_at, o.status, o.payment_method,
       e.event_id, e.title, e.start_time,
       COUNT(*)       AS ticket_count,
       SUM(tt.price)  AS total_amount,
       CASE WHEN e.start_time > NOW() THEN 'upcoming' ELSE 'past' END AS period
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
WHERE o.user_id = @user_id
GROUP BY o.order_id, o.created_at, o.status, o.payment_method,
         e.event_id, e.title, e.start_time
ORDER BY e.start_time DESC, o.order_id DESC;
```

The tickets of an order are grouped into one row, and the total is calculated from their prices. The
page adds the venue, shows upcoming orders first, and reads 20 orders per page with LIMIT and OFFSET.

Output for user 11:

| order_id | title | status | ticket_count | total_amount | period |
|---|---|---|---|---|---|
| 11 | Winter Rock Night | paid | 2 | 700.00 | upcoming |
| 2 | Late Night Laughs | paid | 3 | 590.00 | past |

#### Q-18: attendee list of an event

Page: `/tickets/checkin/<event_id>` (`checkin()`). Input: the event's id and the organizer's id.

```sql
SELECT u.full_name, u.email, tt.name AS ticket_type,
       t.ticket_id, t.ticket_code, t.checked_in_at
FROM tickets t
JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
JOIN users u         ON u.user_id = o.user_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
WHERE tt.event_id = @past_event_id AND e.organizer_id = @organizer_id
ORDER BY u.full_name, t.ticket_id;
```

Only tickets of paid orders are valid, so cancelled orders are left out in the join. The organizer
condition stops one organizer from reading another organizer's guests. The page masks the codes,
because a full code is enough to enter.

Output for event 10: 18 valid tickets, 13 of them checked in. First 3 rows:

| full_name | ticket_type | ticket_id | ticket_code | checked_in_at |
|---|---|---|---|---|
| Ahmet Yıldız | Standard | 3 | JET79ZTRYZKG | NULL |
| Ahmet Yıldız | Standard | 4 | YSSC7Q896NP2 | 2026-10-17 20:37:00 |
| Ahmet Yıldız | Student | 5 | S7A8UP7DFV6A | NULL |

#### Q-19: sold-out ticket types

Page: `/tickets/checkin`, table "Sold-out ticket types" (`checkin_events()`). Input: the organizer's id.

```sql
SELECT e.event_id, e.title, e.start_time, tt.name AS ticket_type, tt.quota
FROM ticket_types tt
JOIN events e ON e.event_id = tt.event_id
WHERE e.organizer_id = @sold_out_organizer_id
  AND e.status = 'published'
  AND e.start_time > NOW()
  AND tt.quota <= (SELECT COUNT(*)
                   FROM tickets t
                   JOIN orders o ON o.order_id = t.order_id
                   WHERE t.ticket_type_id = tt.ticket_type_id
                     AND o.status = 'paid')
ORDER BY e.start_time, e.event_id, tt.ticket_type_id;
```

The subquery is correlated: for each ticket type it counts that type's paid tickets and compares
them with the quota. When an order is cancelled, the count drops and the type leaves the list. A
type with sales cannot be changed (FR-11), so each row links to the page where the organizer can add
another ticket type if the venue still has room.

Output for organizer 9:

| event_id | title | start_time | ticket_type | quota |
|---|---|---|---|---|
| 11 | Winter Rock Night | 2027-12-11 20:00:00 | VIP | 10 |

## 5. Flask architecture (ticketing part)

### 5.1 Files

| Part | File |
|---|---|
| Blueprint `tickets`, prefix `/tickets` | `app/tickets/routes.py` |
| Pages | `app/templates/tickets/`: `index`, `order`, `buy`, `checkin_events`, `checkin`, `_macros` |
| Raw SQL | `sql/orders_crud.sql`, `sql/orders_queries.sql` |
| Data generators | `scripts/generate_orders_data.py`, `scripts/generate_bulk_orders_data.py` |
| Tests | `tests/test_tickets_module.py` (84 tests) |

### 5.2 Transactions and raw SQL

All SQL is written by hand and gets its values as `%s` parameters (NFR-06). Only two things are put
into the SQL text: the list of `%s` marks for the chosen ticket types, and the constant
`CHECKIN_OPENS_HOURS`. Neither comes from the user.

Purchase, cancel and check-in use `transaction()` of `app/db.py`, which commits at the end and rolls
back on any exception. `_fresh_transaction()` first closes the read snapshot that the login check
left open:

```python
@contextmanager
def _fresh_transaction():
    get_db().commit()
    with transaction() as cur:
        yield cur
```

The end of the purchase, after all checks:

```python
cur.execute(INSERT_ORDER, (uid, method))
order_id = cur.lastrowid
for type_id in ids:
    for _ in range(items[type_id]):
        _insert_ticket(cur, order_id, type_id)
return order_id
```

Error handling:

- A broken rule raises `PurchaseError`; the page opens again with the message and nothing is stored.
- Deadlock and lock timeout (1213, 1205) show "Many people are doing this at the same moment. Please try again."
- A ticket code that already exists (1062) is generated again, up to 5 times.

### 5.3 Routes

| Route / method | View function / page | FR ID / role | DB operation / query ID |
|---|---|---|---|
| `/tickets/` (GET) | `index` / `index.html` | FR-14 / logged-in user | SELECT / Q-17 |
| `/tickets/orders/<order_id>` (GET) | `order` / `order.html` | FR-14 / order owner | SELECT order and its tickets |
| `/tickets/orders/<order_id>/cancel` (POST) | `cancel` / redirect to the order | FR-15 / order owner | Transaction: UPDATE orders |
| `/tickets/buy/<event_id>` (GET) | `buy` / `buy.html` | FR-12, FR-13 / logged-in user | SELECT event, ticket types and seats left |
| `/tickets/buy/<event_id>` (POST) | `buy` / redirect to the order | FR-13, NFR-07, NFR-08 / logged-in user, not the event's organizer | Transaction: INSERT orders, tickets |
| `/tickets/checkin` (GET) | `checkin_events` / `checkin_events.html` | FR-16, FR-20 / approved organizer | SELECT own events / Q-16, Q-19 |
| `/tickets/checkin/<event_id>` (GET) | `checkin` / `checkin.html` | FR-16 / the event's organizer | SELECT / Q-18 and the entry count |
| `/tickets/checkin/<event_id>` (POST) | `checkin` / redirect to the same page | FR-16, NFR-08 / the event's organizer | Transaction: UPDATE tickets |

### 5.4 Application flow

1. The attendee opens an event and goes to the buy page. `buy()` reads the ticket types and seats
   left, and `buy.html` shows them with a number field for each type.
2. The form is sent with POST. `_read_quantities()` checks the input and `_place_order()` runs the
   transaction.
3. The browser is redirected to the order page, which shows the ticket codes. A refresh there does
   not send the form again.
4. The organizer chooses the event on `/tickets/checkin` and enters a code. `_scan()` runs the
   UPDATE and the page shows whether the ticket is admitted.
5. On the same page the organizer sees the sold-out ticket types (Q-19) and the cancellations (Q-16).

### 5.5 Authorization

Login, passwords and sessions belong to the accounts module. The ticketing routes use its
`login_required` and `role_required("organizer")`, and add their own checks:

| Request | Response |
|---|---|
| Guest opens `/tickets/` | 302 to `/auth/login?next=/tickets/` |
| Attendee or admin opens `/tickets/checkin` | 403 |
| Organizer opens the check-in of another organizer's event | 403 |
| User opens or cancels another user's order | 404 |
| POST without a CSRF token | 403 |
| Organizer buys tickets for their own event | Refused: "You organize this event, so you cannot buy tickets for it." |

## 6. Setup, data and challenges

### 6.1 Setup notes for this module

The setup steps are in `README.md`. The tests of this module need only a running MySQL server and the
`.env` file. They build their own databases and drop them at the end, so `data_menders` is not changed:

```bash
python -m pytest tests/test_tickets_module.py -v
```

The check-in of a new event can be tried on any day, only with the application:

1. As an approved organizer, create an event that starts in about one hour.
2. Add a ticket type whose sales have already started, and publish the event.
3. As an attendee, buy a ticket for it and copy the code.
4. As the organizer, enter the code on `/tickets/checkin/<event_id>`. Entering it again is refused.

### 6.2 Final data population

| Table | Source / method | Actual rows | Script / consistency notes |
|---|---|---|---|
| orders | Generated sample data | 40 | `scripts/generate_orders_data.py` (fixed seed), in `sql/data.sql` |
| tickets | Generated sample data | 80 | same script |
| orders | Generated bulk data | 35,000 (2,487 cancelled) | `scripts/generate_bulk_orders_data.py` (fixed seed), writes `sql/generated_orders_data.sql` |
| tickets | Generated bulk data | 99,627 (48,635 checked in) | same script |

With the full demo dataset there are 35,040 orders and 99,707 tickets. The rules of the application
are also checked on the data, 15 on the sample rows and 16 on the bulk rows. For example: no more
paid tickets than the quota, sales only inside the sales period, all tickets of an order for one
event, and check-ins only for paid orders.

### 6.3 Challenges and solutions

| Challenge | Solution / design decision | Result / remaining limitation |
|---|---|---|
| **Overselling (NFR-07).** Two buyers could take the last seat at the same time. Locking the ticket type was not enough: in REPEATABLE READ, the waiting buyer still counted the seats from an old snapshot. | The sold seats are counted with a locking read (`FOR SHARE`), and the old snapshot is closed before the transaction starts. | 7 buyers for the last 4 seats: exactly 4 succeed. Buyers of the same ticket type wait for each other for a moment. |
| **Deadlock.** The limit of 10 tickets per person first used a locking read on `orders`. It also locked index gaps next to other users' orders, and parallel purchases ended in a deadlock. | The purchase first locks the buyer's own `users` row; the count after that is a plain read. All operations take locks in the same order: buyer, event, ticket types, order, tickets. | No deadlock in the parallel tests. If one still happens, the user is asked to try again. |
| **Double click.** A form sent twice created two orders. | The form carries the buyer's newest order id. If a newer order for the event exists, the form was already used. | The same form sent three times at once creates one order. |
| **Price change.** An organizer could change the price while a buyer had the page open. | The form carries the prices the buyer saw, and the transaction compares them with the current ones. | Nothing is booked at a price the buyer did not see. |
| **Deadline during a purchase.** `NOW()` is the time a statement started. A purchase that waited for a lock while the sale ended or the event started was still accepted. | The transaction checks both times again just before it inserts the order, when it already holds all the locks. | A purchase held until after the deadline is refused and nothing is stored. |
| **One ticket used twice (NFR-08).** | Check-in is one conditional UPDATE that changes 1 row or 0 rows. | 4 people scanning one ticket at once: 1 admitted, 3 "already used". |
| **Slow pages after loading the full data (NFR-05).** The organizer's check-in page took about 5 seconds, once 9.6 seconds. MySQL's statistics still described the small sample data (80 tickets instead of 99,707), so it read the whole tickets table for each event instead of using the index. | `generated_orders_data.sql` now ends with `ANALYZE TABLE`, which refreshes the statistics. | All ticketing pages open in under 0.2 seconds. A test loads the full data and fails if a page needs 1 second or more. |

**Remaining limitations.** Payments are simulated, as defined in the scope of Milestone 1. A single
ticket of an order cannot be returned; only the whole order can be cancelled.

#### Performance on the full dataset (NFR-05)

MySQL 8.4 and Flask on a laptop, 35,040 orders and 99,707 tickets, 15 requests per page after one
warm-up request. The users, events and organizers with the most rows were chosen.

| Page | Median | Slowest |
|---|---|---|
| My orders (Q-17) | 62 ms | 67 ms |
| Order page | 60 ms | 74 ms |
| Buy page | 50 ms | 61 ms |
| Check-in list, organizer with the most events (Q-16, Q-19) | 76 ms | 86 ms |
| Check-in list, organizer with the most tickets (Q-16, Q-19) | 82 ms | 166 ms |
| Attendee list (Q-18) | 56 ms | 59 ms |
| One purchase (single measurement) | 57 ms | |

#### Tests

`tests/test_tickets_module.py` has 84 tests, and all pass:

| Group | Tests |
|---|---|
| Constraints of orders and tickets | 10 |
| Sample data rules | 16 |
| Bulk data rules, volume and page speed | 18 |
| SQL files | 2 |
| Routes, rules and access | 32 |
| Simultaneous requests | 6 |

## 7. Individual contribution

| Member / student ID | GitHub username | Tables / FR IDs | Implemented work / query IDs |
|---|---|---|---|
| Salih Yiğit Dönmez / 150230051 | `yigitdonmez` | orders, tickets / FR-13, FR-14, FR-15, FR-16, NFR-07, NFR-08 | Ticket purchase, my orders, cancellation, check-in and attendee list; Q-16, Q-17, Q-18, Q-19; sample and bulk data of orders and tickets; `tests/test_tickets_module.py` |

Done in Milestone 4: Q-19 on the organizer's page, the speed problem after loading the full data and
its test, the ticket pages on the team's new theme (the check-in list shows events that are open for
check-in first), and this document.

## Figures

Files are in `docs/milestone4/screenshots/`. T-1 to T-11 come from one run on the sample data, so their
codes and times match the rows in section 4.2. T-7 was taken after order 41 was cancelled, so event 11
has 15 orders, 3 of them cancelled.

| Figure | Page | Shows | Section | File |
|---|---|---|---|---|
| T-1 | `/tickets/buy/11`, attendee | Seats left, VIP sold out, 2 Standard and 1 Student chosen | 4.2 C | [`tickets_buy.png`](screenshots/tickets_buy.png) |
| T-2 | Order page after buying | Success message and three ticket codes | 4.2 C | [`tickets_order_booked.png`](screenshots/tickets_order_booked.png) |
| T-3 | `/tickets/buy/11`, more than 10 tickets | Refused purchase | 4.2 C | [`tickets_buy_refused.png`](screenshots/tickets_buy_refused.png) |
| T-4 | `/tickets/` | Upcoming and past orders with totals (Q-17) | 4.4 | [`tickets_my_orders.png`](screenshots/tickets_my_orders.png) |
| T-5 | Order page after cancelling | Cancel message and cancelled tickets | 4.2 D | [`tickets_order_cancelled.png`](screenshots/tickets_order_cancelled.png) |
| T-6 | MySQL client | The cancelled order is still stored, and DELETE is refused with error 1451 | 4.2 D | [`tickets_logical_delete.png`](screenshots/tickets_logical_delete.png) |
| T-7 | `/tickets/checkin`, organizer 9 | Events grouped by check-in state, sold-out ticket types (Q-19) and cancellations (Q-16) | 4.4 | [`tickets_checkin_events.png`](screenshots/tickets_checkin_events.png) |
| T-8 | `/tickets/checkin/10`, organizer 4 | Attendee list with masked codes (Q-18) | 4.4 | [`tickets_attendees.png`](screenshots/tickets_attendees.png) |
| T-9 | Check-in of a new event, first scan | Ticket admitted | 4.2 U | [`tickets_checkin_ok.png`](screenshots/tickets_checkin_ok.png) |
| T-10 | The same code again | "already used" | 4.2 U | [`tickets_checkin_used.png`](screenshots/tickets_checkin_used.png) |
| T-11 | `/tickets/checkin` as an attendee | Access denied (403) | 5.5 | [`tickets_forbidden.png`](screenshots/tickets_forbidden.png) |
| T-12 | Terminal | 84 passed tests | 6.3 | [`tickets_tests.png`](screenshots/tickets_tests.png) |
