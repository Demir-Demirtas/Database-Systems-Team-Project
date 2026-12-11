# Milestone 3: Ticketing module (orders, tickets)

Responsible member: Salih Yiğit Dönmez (GitHub `yigitdonmez`) · FR-13 – FR-16, NFR-07, NFR-08 · branch `tickets`

This is my part of the team's Milestone 3 report. Section numbers in brackets refer to the
Milestone 3 template. Query numbers: Q-T1 … Q-T4 in my files are Q-16 … Q-19 in the team report.

## 1. What was implemented

| Part | Files |
|---|---|
| Tables and constraints [2, 3] | `sql/schema.sql` (orders, tickets) |
| Sample data [4] | `sql/data.sql`, orders and tickets section, written by `scripts/generate_orders_data.py`; the M2 volume (35,000 orders, ~100,000 tickets) in `sql/generated_orders_data.sql`, written by `scripts/generate_bulk_orders_data.py` |
| Raw SQL scripts [6] | `sql/orders_crud.sql` (C/R/U/D demo with every rule), `sql/orders_queries.sql` (Q-16 … Q-19) |
| Flask routes [7] | `app/tickets/routes.py` (blueprint `tickets`, prefix `/tickets`) |
| Pages | `app/templates/tickets/` (index, order, buy, checkin_events, checkin, `_macros`) and the "My Tickets" link in `base.html` |
| Tests | `tests/test_tickets_module.py` (79 tests) |

## 2. Database implementation [2, 3]

Both tables are implemented as approved in Milestone 2, with one change: `tickets.order_id` is now
ON DELETE RESTRICT instead of CASCADE (section 5). Status: **Implemented**.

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

| Table / column | Key or constraint | Business rule |
|---|---|---|
| orders.order_id, tickets.ticket_id | PK, AUTO_INCREMENT | Surrogate keys. |
| orders.user_id | FK → users, RESTRICT | Every order has one buyer. A user with orders is anonymized by the accounts module, not deleted, so purchase history and sales figures stay. |
| orders.payment_method | CHECK IN (...) | Only the supported methods; there is no real payment (M1 scope). |
| orders.status, cancelled_at | two CHECKs | A paid order has no cancel time; a cancelled order always has one, and it is not before the order time. |
| tickets.order_id | FK → orders, **RESTRICT** | Orders are cancelled, never deleted (FR-15), so a ticket's history (sale, check-in) cannot be lost by a DELETE. |
| tickets.ticket_type_id | FK → ticket_types, RESTRICT | A ticket type with sold tickets, and through it the event, cannot be deleted (FR-10, FR-11). |
| tickets.ticket_code | UNIQUE + CHECK (12 characters, A–Z and 2–9 without O, I, 0, 1) | Every ticket has its own code, which cannot be guessed (NFR-08). Case-sensitive check (`'c'`). |
| tickets.checked_in_at | NULL until the ticket is used | A ticket is admitted once (NFR-08). |

Rules that need other tables or the current time cannot be CHECK constraints. They are enforced in
the SQL of the routes, inside transactions (section 4):

- Quota: tickets in paid orders never exceed the type's quota (NFR-07).
- Sales period: a type can be bought only between `sales_start` and `sales_end`.
- Event status: only published events that have not started; the organizer must be approved and active.
- No buying tickets for your own event: organizers and admins may buy, but not for an event they organize.
- One event per order, 1 – 10 tickets per order, and `'free'` only when the total is 0.
- One person holds at most 10 tickets (in paid orders) for an event, so a quota cannot be bought up with many small orders.
- A buy form books only once: a double click or a form sent again does not create a second order.
- The buyer pays the price shown on the page: if the organizer changed it while the page was open, nothing is booked.
- Cancel only before the event starts and only if no ticket of the order was used.
- Check-in only by the event's own organizer, only for paid orders, and only from 3 hours before the start until the end of the event.

### Database structure evidence [2.3]

Output of the MySQL 8.4 client on the `data_menders` database, after loading `schema.sql` and `data.sql`.

| Figure | Command | Shows | File |
|---|---|---|---|
| T-11 | `DESCRIBE orders;` | The 6 columns of **orders** with their types, NOT NULL, the primary key (`PRI`), the foreign key column `user_id` (`MUL`), and the defaults `'paid'` and `CURRENT_TIMESTAMP`. | `screenshots/tickets_orders_describe.png` |
| T-12 | `DESCRIBE tickets;` | The 5 columns of **tickets**: the primary key, the two foreign key columns, `ticket_code CHAR(12)` with its UNIQUE key (`UNI`), and `checked_in_at`, which may be NULL. | `screenshots/tickets_tickets_describe.png` |
| T-13 | `SHOW CREATE TABLE tickets\G` | The table as MySQL stores it: both foreign keys are `ON DELETE RESTRICT` (the M2 change, section 5), and the ticket-code CHECK is case-sensitive (`'c'`). | `screenshots/tickets_show_create_table.png` |

### Constraint verification [3.3]

From `tests/test_tickets_module.py` (`test_orders_constraints`, `test_ticket_code_format`,
`test_tickets_constraints`, `test_history_cannot_be_deleted`). Each runs in a transaction on a
throw-away copy and is rolled back.

| Test | SQL | Expected | Actual |
|---|---|---|---|
| Unknown payment method | `INSERT INTO orders (...) VALUES (2, 'cash', 'paid', ...)` | rejected | 3819 Check constraint violated |
| Unknown status | `... 'refunded' ...` | rejected | 3819 |
| Paid with a cancel time | `status = 'paid', cancelled_at = <time>` | rejected | 3819 |
| Cancelled without a time | `status = 'cancelled', cancelled_at = NULL` | rejected | 3819 |
| Cancelled before it was placed | `cancelled_at < created_at` | rejected | 3819 |
| Unknown buyer | `user_id = 99999` | rejected | 1452 FK fails |
| No payment method | `payment_method = NULL` | rejected | 1048 Column cannot be null |
| Valid cancelled order | `cancelled_at > created_at` | accepted | inserted |
| Bad ticket codes | lower case, with O / I / 0 / 1, 11 characters, with a dash (7 cases) | rejected | 3819 for each |
| 13-character code | `'ABCDEFGHJKMNP'` | rejected | 1406 Data too long |
| Duplicate code | an existing code `NZXNAJ5UHMKE` | rejected | 1062 Duplicate entry |
| Unknown order / ticket type | `order_id = 99999`, `ticket_type_id = 99999` | rejected | 1452 |
| Delete an order with tickets | `DELETE FROM orders WHERE order_id = 1` | rejected | 1451 (RESTRICT), both tickets still there |
| Delete a user with orders | `DELETE FROM users WHERE user_id = 2` | rejected | 1451 |
| Delete a sold ticket type | `DELETE FROM ticket_types WHERE ticket_type_id = 21` | rejected | 1451 |
| Delete an event with sold tickets | `DELETE FROM events WHERE event_id = 11` | rejected | 1451 |

## 3. Sample data [4]

| Table | Method | Inserted rows |
|---|---|---|
| orders | `scripts/generate_orders_data.py`, Python `random` with the fixed seed 150230051 | 40 (order_id 1 – 40) |
| tickets | same script | 80 (ticket_id 1 – 80) |

The script prints explicit `INSERT … VALUES` rows, which are pasted into the orders/tickets section
of `data.sql`, so `data.sql` stays a plain SQL file. Because the seed is fixed, running it again gives
exactly the same rows (checked: all 122 generated lines are in `data.sql`).

```bash
python scripts/generate_orders_data.py > orders.sql
```

What the data contains:

- 40 orders by 31 different buyers: 35 paid, 5 cancelled. Payment methods: 27 credit card, 10 debit card,
  3 bank transfer.
- 1 – 4 tickets per order (11 × 1, 20 × 2, 7 × 3, 2 × 4); 4 orders mix two ticket types of the same event.
- 5 events and 9 ticket types: event 10 (past, 20 tickets, 13 checked in) and events 11 – 14 (upcoming).
  The VIP type of event 11 is sold out (10 / 10), so the "Sold out" state can be shown.
- Order times are from 2026-09-06 to 2026-11-29.

Consistency rules the data follows. Each is a separate test (`test_sample_data_rule`) and returns 0
violating rows:

- Buyers are only the active attendees 2 and 11 – 40 (README ID plan); every order is after the buyer signed up and not in the future.
- Every order has at least one ticket, and all tickets of an order are for one event.
- Tickets exist only for published events, and were bought inside the sales period, after the event was created and before it started.
- Cancelled orders were cancelled before the event started.
- Paid tickets never exceed a type's quota.
- Check-ins only exist for tickets of paid orders, after the purchase, inside the check-in window.
- Nobody holds more than 10 paid tickets for one event.

### Bulk data: the Milestone 2 volume

`data.sql` stays small, so every module's demo rows fit the shared ID plan and the tests stay fast.
The volume planned in M2 for NFR-05 is a separate file, like the other members' bulk files. It is
loaded only into a demo database, after their files, because it uses their users and events:

```bash
python scripts/generate_bulk_orders_data.py        # writes sql/generated_orders_data.sql
mysql -u root -p data_menders < sql/generated_orders_data.sql
```

| Table | Method | Inserted rows |
|---|---|---|
| orders | `scripts/generate_bulk_orders_data.py`, fixed seed 150230051, no database connection needed | 35,000 (order_id 41 – 35,040), 2,487 cancelled (7.1 %) |
| tickets | same script | 99,627 (ticket_id 81 – 99,707), 48,635 checked in |

The script reads the users from `generated_users_data.sql` and the events and ticket types from
`generated_events_data.sql`, so its rows always match them. It uses only the generated rows (users
41 and up, events 31 and up), so `data.sql` is not affected. Every row follows the rules of the
sample data above, and also:

- Buyers are active, not deleted users (attendees and organizers), never the event's own organizer.
- 1 – 4 tickets per order, a fifth of the orders mix two types of the event; `'free'` exactly when the total is 0.
- Order times are inside the sales period of every type of the order, before the event and before
  the cut-off 2026-12-09 18:00 that all generated files use.
- About 85 % of the paid tickets of events that already took place are checked in.

M2 said "1 – 4 tickets per order, mostly 1 or 2" and "~100,000 tickets". With 35,000 orders these do
not fit together (mostly 1 or 2 gives about 65,000 tickets), so the mix was changed to 15 % / 20 % /
30 % / 35 % for 1 / 2 / 3 / 4 tickets to reach the ticket volume that NFR-05 asks for.

The test `test_bulk_data_rule` loads all generated files into a throw-away database and runs the
rules on the 35,000 orders (17 tests, section 6). The queries of the module were timed on that
database (MySQL 8.4, laptop, best of 3 runs; the busiest user, event and organizer):

| Query | Time |
|---|---|
| My orders, Q-17 (user with the most orders) | 3 ms |
| Ticket types and seats left of an event | 7 ms |
| Attendee list, Q-18 (event with the most tickets) | 13 ms |
| Cancellations per event, Q-16 (organizer with ~1,250 events) | 280 ms |
| Check-in result of one code | 1 ms |

Every ticketing page opened in under 0.4 s with the Flask app on that database, and a purchase
worked as usual (NFR-05: under 1 second).

## 4. Routes and the SQL they run [6, 7]

All SQL is raw and parameterized with `%s` (NFR-06). Every POST form carries a CSRF token, which is
checked in `protect_ticket_forms()`. Lists show 20 rows per page (NFR-05).

| Route | Method | View function | FR | Who | DB operation | Status |
|---|---|---|---|---|---|---|
| `/tickets/` | GET | `index()` | FR-14 | logged-in user | Q-17: own orders, upcoming first, 20 per page | Implemented |
| `/tickets/orders/<order_id>` | GET | `order()` | FR-14 | owner | one order + its ticket codes; 404 for another user's order | Implemented |
| `/tickets/orders/<order_id>/cancel` | POST | `cancel()` | FR-15 | owner | transaction: conditional UPDATE `status = 'cancelled'` | Implemented |
| `/tickets/buy/<event_id>` | GET | `buy()` | FR-12, FR-13 | logged-in user | ticket types with seats left (quota − paid tickets) and sales state | Implemented |
| `/tickets/buy/<event_id>` | POST | `buy()` → `_place_order()` | FR-13, NFR-07, NFR-08 | logged-in user (not the event's organizer) | transaction: lock, check, INSERT order + tickets | Implemented |
| `/tickets/checkin` | GET | `checkin_events()` | FR-16, FR-20 | approved organizer | own published events with check-in state + Q-16 (cancellations) | Implemented |
| `/tickets/checkin/<event_id>` | GET | `checkin()` | FR-16 | that event's organizer | Q-18 (attendee list, codes masked) + entry count | Implemented |
| `/tickets/checkin/<event_id>` | POST | `checkin()` → `_scan()` | FR-16, NFR-08 | that event's organizer | transaction: one conditional UPDATE `checked_in_at = NOW()` | Implemented |

### Purchase transaction (FR-13, NFR-07)

`_place_order()` runs everything in one transaction. Any failed rule raises an exception, the
transaction is rolled back (`app/db.py`, `transaction()`), and no partial order remains.

```python
def _place_order(uid, event_id, items, method, after_order):
    with _fresh_transaction() as cur:
        buyer = _one(cur, BUYER, (uid,))                     # 1. buyer's users row, FOR UPDATE
        ...                                                  #    inactive account: 403
        event = _one(cur, LOCK_EVENT, (event_id,))          # 2. event row, FOR SHARE
        if event is None or event["status"] == "draft":
            abort(404)
        if event["organizer_id"] == uid:
            raise PurchaseError("You organize this event, so you cannot buy tickets for it.")
        ...                                                  #    cancelled / started / organizer not active
        mine = _one(cur, BUYER_HOLDINGS, (uid, event_id))    # 3. buyer's paid tickets and newest order
        if mine["last_order_id"] is not None and mine["last_order_id"] > after_order:
            raise AlreadyOrdered(mine["last_order_id"])      #    this form was already sent
        cur.execute(LOCK_TYPES.format(marks=marks), ids)     # 4. ticket types, FOR UPDATE, in id order
        if <a type is missing or belongs to another event>:
            raise PurchaseError("All tickets of an order must be for this event. ...")
        cur.execute(SOLD_COUNTS.format(marks=marks), ids)    # 5. sold seats, FOR SHARE (latest data)
        for type_id in ids:                                  #    sales period and seats left
            ...
        if mine["held"] + sum(items.values()) > MAX_TICKETS_PER_EVENT:
            raise PurchaseError("One person can have at most 10 tickets for an event. ...")
        if <a price differs from the one the buyer saw on the page>:
            raise PurchaseError("Standard: the price changed from ₺100.00 to ₺120.00. ...")
        cur.execute(INSERT_ORDER, (uid, method))             # 6. the order ...
        for type_id in ids:
            for _ in range(items[type_id]):
                _insert_ticket(cur, order_id, type_id)       #    ... and one row per ticket
        return order_id                                      # 7. COMMIT
```

```sql
-- 4. lock the requested ticket types; a second buyer of the same type waits here
SELECT ticket_type_id, event_id, name, price, quota,
       (NOW() BETWEEN sales_start AND sales_end) AS on_sale
FROM ticket_types
WHERE ticket_type_id IN (%s, %s)
ORDER BY ticket_type_id
FOR UPDATE;

-- 5. count the sold seats with a locking read
SELECT t.ticket_type_id, COUNT(*) AS sold
FROM tickets t
JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
WHERE t.ticket_type_id IN (%s, %s)
GROUP BY t.ticket_type_id
FOR SHARE;
```

These details matter for correctness:

- **Fresh data.** Under InnoDB's REPEATABLE READ, a plain SELECT reads from the snapshot taken at the
  first read of the transaction. A buyer who waited for the lock in step 4 could then count the seats
  from an old snapshot and miss the tickets that the previous buyer just committed. The sold count is
  therefore a locking read (`FOR SHARE`), which always sees the latest committed rows. For the same
  reason, `_fresh_transaction()` commits the snapshot left open by the login check before the
  transaction starts. A concurrency test showed overselling without these two steps, and none with them.
- **One person, one purchase at a time.** Step 1 locks the buyer's own `users` row, so two purchases
  of the same person (a double click, two tabs) run one after the other. It is the first statement
  of the transaction, so the snapshot is taken after the other purchase has committed, and step 3 is
  a plain SELECT that already sees its order. This gives two rules:
  - *A form books only once.* The buy page puts the buyer's newest order id into a hidden field
    (`after_order`). If the buyer already has an order for this event with a higher id, the form was
    used before; the user is sent to that order ("This order was already placed") and nothing is booked
    again. The button is also disabled after the first click, but the server does not rely on that.
  - *At most 10 tickets per person and event* (paid orders), checked after the seats.
- **The price the buyer saw.** The events module lets an organizer change the price of a ticket type
  that has no sales yet. The buy page therefore also sends the price of each type it showed (hidden
  `price_<id>` fields), and the transaction compares it with the locked row. If it differs, nothing
  is booked and the page opens again with the new price and the message "the price changed from …
  to …". Prices of types that already have sales cannot change, so existing orders keep their total.

  A first version counted these tickets with a locking read (`FOR SHARE`) instead. On the `orders`
  index by user, that also locks the gaps next to other users' rows, and inserting the order of the
  neighbouring user then waited for it, which caused a deadlock in the "last seats" test. With the
  plain read after the user lock, the deadlock is gone and all tests pass.
- **Ticket codes (NFR-08).** `_new_code()` uses Python's `secrets` module: 12 characters from 32
  symbols, 32¹² = 2⁶⁰ possible codes, unrelated to the ticket id. If a code is already used, the
  UNIQUE constraint raises error 1062 and a new code is generated.

Locks are always taken in the same order (buyer → event → ticket types → order → tickets; the buyer
row only in a purchase) in purchase, cancel and check-in, so two requests cannot wait for each other. If MySQL still reports a deadlock
or lock timeout (1213, 1205), the user sees "Please try again" instead of an error page.

### Check-in (FR-16, NFR-08)

One conditional UPDATE decides whether a ticket is admitted. It updates 1 row (admitted) or 0 rows
(rejected); two staff members scanning the same code at once cannot both get 1, because the second
UPDATE waits for the first one's row lock and then finds `checked_in_at` already set.

```sql
UPDATE tickets t
JOIN orders o        ON o.order_id = t.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
JOIN events e        ON e.event_id = tt.event_id
SET t.checked_in_at = NOW()
WHERE t.ticket_code = %s AND tt.event_id = %s
  AND e.organizer_id = %s                                     -- only the event's own organizer
  AND o.status = 'paid'                                       -- cancelled orders are not valid
  AND t.checked_in_at IS NULL                                 -- only once
  AND NOW() BETWEEN e.start_time - INTERVAL 3 HOUR AND e.end_time   -- check-in window
```

If 0 rows changed, a second SELECT (with the same organizer filter) gives the reason: unknown code,
order cancelled, already used at a given time, or check-in not open. Another organizer only ever sees
"unknown code", so they learn nothing about other events' tickets.

Application flow (FR-16): `POST /tickets/checkin/11` → `role_required("organizer")` → the profile must
still be `approved` (else 403) → the event must belong to the session user (else 403; unknown event
404) → `_scan()` normalizes the code (spaces and dashes removed, upper case) and checks its format →
transaction: lock event, ticket type and order, conditional UPDATE → flash message → redirect to the
same page (so a browser refresh does not scan again).

### Cancel (FR-15)

```sql
UPDATE orders o
SET o.status = 'cancelled', o.cancelled_at = NOW()
WHERE o.order_id = %s AND o.user_id = %s AND o.status = 'paid'
  AND NOT EXISTS (SELECT 1
                  FROM tickets t
                  JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                  JOIN events e        ON e.event_id = tt.event_id
                  WHERE t.order_id = o.order_id
                    AND (e.start_time <= NOW() OR t.checked_in_at IS NOT NULL))
```

The rows stay (logical delete). The seats are free again at once, because sold seats only count
tickets of paid orders. No stored counter has to be updated.

### Complex queries (Q-T1 … Q-T4 = report Q-16 … Q-19)

| ID | Purpose | Techniques | Where it runs |
|---|---|---|---|
| Q-16 | Cancellation rate and refunded amount per event of an organizer (FR-15, FR-20) | 4-table LEFT JOIN, `COUNT(DISTINCT CASE …)`, `NULLIF` against division by zero, `COALESCE`, GROUP BY | `/tickets/checkin` (Cancellations table) |
| Q-17 | A user's orders, upcoming and past, with ticket count and total (FR-14) | 4-table JOIN, COUNT, SUM, CASE on `start_time > NOW()`, GROUP BY | `/tickets/` |
| Q-18 | Attendee list of an event, only for its organizer (FR-16) | 5-table JOIN with the paid filter in ON, ownership filter | `/tickets/checkin/<event_id>` |
| Q-19 | Sold-out ticket types of upcoming events (FR-12, FR-13) | correlated subquery `quota <= (SELECT COUNT(*) …)` | `sql/orders_queries.sql`; on the buy page the same rule appears per type as "Sold out" |

Expected results on the sample data (checked by `test_queries_file`): Q-16 gives event 10 with 10
orders, 1 cancelled (10.0 %), ₺300.00 refunded; Q-17 for user 11 gives orders 2 (₺590) and 11 (₺700);
Q-18 for event 10 gives 18 valid tickets, 13 checked in; Q-19 lists the VIP type of event 11.

`sql/orders_crud.sql` runs the same SQL with session variables and shows every rule at work: a
valid purchase, an order with two ticket types, a refused order mixing two events, a refused order
for one's own event, a scan before the window opens (0 rows), a scan by another organizer (0 rows),
the first scan (1 row) and the second scan (0 rows), and a refused cancel after check-in. It deletes
its own rows at the end, so the data is unchanged.

## 5. Changes since Milestone 2

| Component | M2 design | Implemented | Reason |
|---|---|---|---|
| `tickets.order_id` | ON DELETE CASCADE | ON DELETE RESTRICT | Orders are never deleted (FR-15). With CASCADE, a mistaken `DELETE FROM orders` would also remove the tickets and their check-in history. Now the DBMS refuses it (1451). |
| Who can buy | Attendees | Any active user (attendee, organizer, admin), but not for an event they organize | Organizers and admins also go to events. Buying tickets for one's own event would distort sales figures. |
| Check-in conditions | Only `checked_in_at IS NULL` was written out | All conditions are in the UPDATE: own organizer, paid order, not used, inside the window | M2 feedback (−0.25): the paid and own-event conditions were not stated. |
| Check-in window | Not defined | From 3 hours before the start until the end of the event | A ticket for next month's event should not be scannable today. |
| Order size | Not limited | 1 – 10 tickets per order, at most 10 per person and event over all paid orders; `'free'` only when the total is 0 (set automatically) | Prevents one person from buying up a quota, in one request or in many small ones; keeps the payment method meaningful. |
| Double submit | Not covered | The buy form carries the buyer's newest order id; a form that was already used does not book again | A double click or a resent form would otherwise create two orders and take twice the seats. |
| Price change during a purchase | Not covered | The buy form carries the prices the buyer saw; a different current price stops the purchase | The buyer would otherwise pay a new price without noticing it. |
| Q-16 (Q-T1) | Remaining seats per ticket type | Cancellation rate and refunded amount per event | The old query repeated Q-11 (events module). |
| Q-18 (Q-T3) | Attendee list + check-in rate per type | Attendee list only, filtered by the event's organizer | The check-in rate is Q-23 (organizer dashboard, social module). The organizer filter stops one organizer from reading another's attendee list. |
| Attendee list | Full codes | Codes masked (`••••••••` + last 4 characters) | A code is enough to enter; anyone who sees the screen could otherwise use it. |
| Sample data | ~35,000 orders, ~100,000 tickets, in `data.sql` | 40 orders and 80 tickets in `data.sql`; 35,000 orders and 99,627 tickets in `generated_orders_data.sql` | The small set keeps the shared ID plan and fast tests; the M2 volume is a separate demo file like the other members' (section 3). The ticket mix per order changed to reach ~100,000 tickets. |

## 6. Testing

`python -m pytest tests/test_tickets_module.py -v` builds `data_menders_tickets_test` from
`schema.sql` and `data.sql`, runs 79 tests and drops the database at the end. For the bulk tests it
builds a second database, `data_menders_tickets_bulk_test`, from all files (also dropped at the end).
It never touches `data_menders`. The route tests create their own events relative to `NOW()` (on sale,
check-in open, draft, cancelled, another organizer's), so the results do not depend on the date.

- **Constraints (10 tests):** the table in section 2.
- **Sample data (16 tests):** the 15 consistency rules in section 3, and the expected shape (35 paid / 5 cancelled, 18 valid tickets for event 10 with 13 checked in, all 80 codes valid).
- **Bulk data (17 tests):** the same rules on the 35,000 generated orders, plus: buyers are active generated users and never the event's organizer, `'free'` exactly when the total is 0, 1 – 4 tickets per order, only generated events; and the volume (35,000 orders, 95,000 – 105,000 tickets, 5 – 9 % cancelled, 80 – 90 % of past paid tickets checked in).
- **SQL files (2 tests):** `orders_crud.sql` runs, every demo result is as expected, and `CHECKSUM TABLE orders, tickets` is the same before and after; `orders_queries.sql` returns the values in section 4.
- **Routes (30 tests):**
  - Guests are redirected to login; another user's order gives 404; POST without a CSRF token gives 403.
  - An order with two ticket types gets unique, valid codes and lowers the seats left by the right amount; before that, the same order is refused when the price changed after the page was opened, and when the price fields are missing; a free order is stored as `'free'`.
  - 16 bad purchases are refused with no order created: other event's type, draft, unknown type, 11 tickets, 0, −1, "abc", 1.5, a non-ASCII digit, more than the seats left, sales not started, `'free'` for a paid ticket, missing or unknown payment method.
  - The organizer cannot buy for their own event; another organizer and an admin can. Past, cancelled and suspended-organizer events cannot be bought.
  - The same form sent twice books once and shows the first order; the page opened again can buy more; a form without the hidden field is refused.
  - 7 + 4 tickets for one event are refused ("you can buy 3 more"), 7 + 3 are accepted, then the page shows the limit; a cancelled order does not count; another event has its own limit.
  - Cancel frees the seats and keeps the tickets; nobody can cancel another user's order; second cancel, cancel after the start and cancel after check-in are refused.
  - Check-in: attendee and admin get 403, another organizer 403; lower case and spaces are accepted; used, cancelled, other-event, unknown and badly formatted codes and scans outside the window are refused; codes are masked in the list.
- **Simultaneous requests (4 tests, NFR-07, NFR-08):**
  - 7 buyers for the last 4 seats at the same moment: exactly 4 succeed, seats left = 0, never negative.
  - The same form sent three times at the same moment (a double click): one order, two "already placed".
  - 4 staff scan the same ticket at the same moment: 1 "checked in", 3 "already used".
  - 24 purchases, cancels and scans on one event at once: no HTTP 500, and no cancelled order has a used ticket.

Result: **79 passed** in about 65 seconds (figure T-14, `screenshots/tickets_test_module_1.png` and
`tickets_test_module_2.png`). The screenshots show each test by name, so every row of the constraint table in section 2 and every data
rule in section 3 can be matched to a passing test.

All tests of the project (`python -m pytest tests`, 146 tests with the other modules) also pass
with the changes of this module.

## 7. Screenshots

All figures of this section are in `docs/milestone3/screenshots/`.

**T-1 – T-10: Flask pages.** Taken from the running Flask app on a copy of the sample data. For T-9
and T-10, the start time of event 11 was moved to one hour from now in that copy. Check-in only
opens 3 hours before an event, and on the submission date no sample event is in that window.

| Figure | Page | Shows | File |
|---|---|---|---|
| T-1 | `/tickets/buy/11` as an attendee (user 2) | Ticket types, seats left (from paid tickets), VIP "Sold out", the buyer's tickets for the event ("can buy 9 more"), 2 Standard + 1 Student chosen with the live total | `screenshots/tickets_buy.jpg` |
| T-2 | Order page after buying | "Your tickets are booked", three 12-character codes, total ₺950.00 (computed) | `screenshots/tickets_order_booked.jpg` |
| T-3 | `/tickets/` (Q-17) | Upcoming and past orders with ticket count and total | `screenshots/tickets_my_orders.jpg` |
| T-4 | Refused purchase | 6 + 5 tickets: "An order can have at most 10 tickets", no order created | `screenshots/tickets_buy_refused.jpg` |
| T-5 | Cancelled order | Cancel message, cancel time, code crossed out | `screenshots/tickets_order_cancelled.jpg` |
| T-6 | `/tickets/buy/11` as its organizer (user 9) | "You organize this event", no order form | `screenshots/tickets_buy_own_event.jpg` |
| T-7 | `/tickets/checkin` as organizer 4 (Q-16) | Own events with check-in state, Cancellations table: 10.0 %, ₺300.00 | `screenshots/tickets_checkin_events.jpg` |
| T-8 | `/tickets/checkin/10` as organizer 4 (Q-18) | 13 / 18 checked in, attendee list with masked codes | `screenshots/tickets_attendees.jpg` |
| T-9 | Scan of a valid code (event 11, user 9) | "checked in", 1 / 28, check-in time in the list | `screenshots/tickets_checkin_ok.jpg` |
| T-10 | Same code scanned again | "already used at …", nothing changed | `screenshots/tickets_checkin_used.jpg` |

**T-11 – T-14: database structure and tests.**

| Figure | Source | Shows | File |
|---|---|---|---|
| T-11 | MySQL: `DESCRIBE orders;` | Columns, keys and defaults of orders (section 2) | `screenshots/tickets_orders_describe.png` |
| T-12 | MySQL: `DESCRIBE tickets;` | Columns, keys and the UNIQUE ticket code of tickets (section 2) | `screenshots/tickets_tickets_describe.png` |
| T-13 | MySQL: `SHOW CREATE TABLE tickets\G` | `ON DELETE RESTRICT` foreign keys and the ticket-code CHECK (section 2) | `screenshots/tickets_show_create_table.png` |
| T-14 | Terminal: `python -m pytest tests/test_tickets_module.py -v` | All 79 tests passed (section 6), in two parts: tests 1 – 44, and 45 – 79 with the result line | `screenshots/tickets_test_module_1.png`, `screenshots/tickets_test_module_2.png` |

## 8. Contribution [9]

GitHub: `yigitdonmez`, branch `tickets`.

Done in Milestone 3:
- orders and tickets tables with the RESTRICT change, and the sample data with its generator script
- `orders_crud.sql` and `orders_queries.sql`, rewritten for the new rules (one event per order, own-event check, check-in window, Q-16 and Q-18 changes)
- the tickets blueprint: buying, my orders, order detail, cancel, check-in, attendee list, cancellation rates
- concurrency fixes found by testing (locking reads for sold seats, fixed lock order, retry message)
- the per-person limit and the once-only buy form, with the buyer-row lock, and the check of the price the buyer saw
- the M2 data volume (`generate_bulk_orders_data.py`: 35,000 orders, 99,627 tickets) and its tests and query timings
- `tests/test_tickets_module.py` (79 tests)
- the page design of the ticket pages (ticket stubs, large check-in form, live total)

Left for Milestone 4:
- performance tests of the whole application on the bulk data, together with the other modules (NFR-05)
