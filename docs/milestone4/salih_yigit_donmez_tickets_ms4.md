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
