# Milestone 2 — Administration module (venues, event_categories)

**Responsible member:** Ufuk Talha Can Güngör (150240035)  
**Team:** Data Menders — Local Event Discovery & Ticketing Platform  
**Requirements covered:** FR-05, FR-06, FR-07, FR-08, NFR-03, NFR-04  
**Tables:** `venues`, `event_categories` (SQL: `sql/schema.sql`, section “Ufuk Talha Can Güngör”)  
**Revision:** 0.3 — aligned with the supplied schema and ticketing module design; for team integration.

Sections 2–10 below follow the corresponding sections and table headers of `BBF302E_Milestone2_Template.docx`. Local DR-A and Q-A identifiers can be renumbered when merging the team report. This is a module contribution, not the complete Ninova submission.

> **Confirmed from the supplied schema and ticketing design:** All IDs are signed `INT`; account availability is `users.is_active`; organizer approval is `organizer_profiles.status`; orders use `created_at`, `status` (`paid`/`cancelled`) and `cancelled_at`; tickets use `checked_in_at`. The ticketing design restricts every order to one event and derives ticket validity from its order and check-in time. Revenue is calculated from `ticket_types.price`, assuming FR-11 is enforced as a price freeze after any historical ticket sale.
>
> **Assumed columns from other modules** (to be confirmed with Mustafa):
> `events(event_id PK, organizer_id FK, venue_id FK, category_id FK, title, start_time DATETIME, end_time DATETIME, status)`; `organizer_id` is assumed to reference `organizer_profiles.user_id`; `status = 'published'` identifies eligible non-cancelled events.
> `ticket_types(ticket_type_id PK, event_id FK, name, price DECIMAL(10,2), quota INT, sales_start DATETIME, sales_end DATETIME)`.
> The incoming venue/category FKs and final event schema are not yet confirmed.

---

## 2. Entity Identification and Completeness

| Entity | Purpose / information represented | Related FR ID(s) |
|---|---|---|
| Venue | Stores physical event locations, address, city, maximum capacity, creator and availability for new events. Supports venue management, location-based discovery and occupancy reporting. | FR-06, FR-08, FR-09, FR-12 |
| Event Category | Stores reusable event classifications with unique names, optional descriptions and availability for new events. Supports categorization, discovery, reporting and recommendations. | FR-05, FR-08, FR-09, FR-12, FR-19 |

The administration module also reads User and Organizer Profile for account administration (FR-07), and Order, Ticket, Ticket Type and Event for reporting (FR-08). Those entities retain their respective owners. No separate dashboard or revenue entity is needed because the metrics can be computed from the transactional records.

---

## 3. Relationships and Cardinality Correctness

### 3.1 ER diagram (administration part)

```mermaid
erDiagram
    USERS ||--o{ VENUES : creates
    VENUES ||--o{ EVENTS : hosts
    EVENT_CATEGORIES ||--o{ EVENTS : classifies
    USERS {
        int user_id PK
    }
    VENUES {
        int venue_id PK
        varchar name
        varchar address
        varchar city
        int capacity
        int created_by FK
        boolean is_active
    }
    EVENT_CATEGORIES {
        int category_id PK
        varchar name UK
        text description
        boolean is_active
    }
    EVENTS {
        int event_id PK
        int venue_id FK
        int category_id FK
    }
```

Module-level Crow's Foot sketch. External entities show only the relevant identifiers; the Event attributes and relationships shown here must be confirmed with the events owner. The team's final ER diagram must include the full attributes and relationships of every entity. Exact data types for owned tables appear in Section 6.

### 3.2 Relationship details

| Entity A | Relationship | Entity B | Cardinality | Explanation |
|---|---|---|---|---|
| User | creates | Venue | 1:N | A user may create zero or many venues; every venue has exactly one creator. Participation is optional for User and mandatory for Venue. Implemented by `venues.created_by`. Creation is restricted to authorized admins/organizers by the application. |
| Venue | hosts | Event | 1:N | A venue may host zero or many events; each event must reference exactly one venue under the proposed model. Participation is optional for Venue and mandatory for Event. Confirm with the events owner. |
| Event Category | classifies | Event | 1:N | A category may classify zero or many events; each event must reference exactly one category under the proposed model. Participation is optional for Event Category and mandatory for Event. Confirm with the events owner. |

These three relationships do not require junction tables. Other modules resolve their many-to-many relationships (follows and favorites) using their own associative tables.

---

## 4. Data Requirements

| Data Req. ID | Data requirement / information needed | Related FR ID(s) | Relevant entities |
|---|---|---|---|
| DR-A1 | Store category IDs, unique names, optional descriptions and active flags; retrieve categories for management, event creation, discovery and recommendations. | FR-05, FR-08, FR-09, FR-12, FR-19 | Event Category, Event |
| DR-A2 | Store venue IDs, names, addresses, cities, positive capacities, creator IDs and active flags; retrieve venue details and published upcoming events. | FR-06, FR-08, FR-09, FR-12 | Venue, User, Event |
| DR-A3 | Retrieve user IDs, full names, email addresses, roles and active flags for searching and account administration; consult organizer approval status for role changes. Do not expose password hashes in admin lists. | FR-07 | User, Organizer Profile |
| DR-A4 | Retrieve order creation dates and paid/cancelled status, individual ticket IDs, ticket type prices, event and category references for sales counts and revenue. Revenue uses the ticket type price under the ticketing module’s FR-11 price immutability rule; only paid orders count. | FR-08 | Order, Ticket, Ticket Type, Event, Event Category |
| DR-A5 | Retrieve organizer IDs/names and event dates/statuses to rank organizer activity within a time interval. | FR-08 | Organizer Profile, Event |
| DR-A6 | Retrieve capacities, event IDs and qualifying ticket counts, including zero-sales events, to calculate sales-based occupancy. `checked_in_at` supports a separate attendance-based metric. | FR-08 | Venue, Event, Ticket Type, Ticket, Order |

---

## 5. ER-to-Relational Schema Mapping, Table Planning and Database Complexity

| ER component / relationship | Resulting table(s) | Mapping explanation / design decision |
|---|---|---|
| Venue | `venues` | Each venue becomes a row identified by `venue_id`; other location attributes remain here rather than being duplicated in Event. |
| Event Category | `event_categories` | Each category becomes a row identified by `category_id`; its non-null unique `name` is an alternate candidate key. |
| User creates Venue (1:N) | `users`, `venues` | Place the mandatory FK `created_by` on the many side, referencing `users(user_id)` (NOT NULL, ON DELETE RESTRICT). |
| Venue hosts Event (1:N) | `venues`, `events` | Proposed FK `events.venue_id` references `venues(venue_id)` (NOT NULL, ON DELETE RESTRICT); retain venue details in the parent table. |
| Event Category classifies Event (1:N) | `event_categories`, `events` | Proposed FK `events.category_id` references `event_categories(category_id)` (NOT NULL, ON DELETE RESTRICT); do not duplicate the category name in Event. |

### 5.1 Planned table overview

| # | Table name | Purpose | Related table(s) | Responsible member |
|---|---|---|---|---|
| 3 | venues | Stores event locations, current capacity, creator and availability. | users, events | Ufuk Talha Can Güngör |
| 4 | event_categories | Stores reusable event classifications and availability. | events | Ufuk Talha Can Güngör |

Numbers 3 and 4 follow the table order in the supplied `schema.sql`. The common team report must include all ten related tables, not just these two.

---

## 6. Attributes, Keys, and Data Types

### Table 3: venues

**Purpose:** Store physical event locations. **Responsible member:** Ufuk Talha Can Güngör.

| Column | SQL data type | PK / FK (reference) | Nullability / Uniqueness / Other Constraints |
|---|---|---|---|
| venue_id | INT | PK | NOT NULL, AUTO_INCREMENT |
| name | VARCHAR(150) | - | NOT NULL |
| address | VARCHAR(255) | - | NOT NULL |
| city | VARCHAR(100) | - | NOT NULL |
| capacity | INT | - | NOT NULL, CHECK (capacity > 0) |
| created_by | INT | FK → users(user_id) | NOT NULL, ON DELETE RESTRICT |
| is_active | BOOLEAN | - | NOT NULL, DEFAULT TRUE, CHECK (is_active IN (0, 1)) |

### Table 4: event_categories

**Purpose:** Store reusable event classifications. **Responsible member:** Ufuk Talha Can Güngör.

| Column | SQL data type | PK / FK (reference) | Nullability / Uniqueness / Other Constraints |
|---|---|---|---|
| category_id | INT | PK | NOT NULL, AUTO_INCREMENT |
| name | VARCHAR(100) | - | NOT NULL, UNIQUE |
| description | TEXT | - | NULL allowed |
| is_active | BOOLEAN | - | NOT NULL, DEFAULT TRUE, CHECK (is_active IN (0, 1)) |

### Integrity rules and design decisions

The two owned table definitions are in `sql/schema.sql`, section “Ufuk Talha Can Güngör”; Section 6 above describes those definitions without duplicating the DDL.

Both identifiers use signed `INT`, matching the existing team's convention. Drilling down to individual checks: PRIMARY KEY implies NOT NULL; `BOOLEAN` is a MySQL integer alias, so its CHECK restricts stored values to 0/1. The database's `utf8mb4_unicode_ci` collation provides case-insensitive name comparison for the category unique constraint. Venue names need not be globally unique. Blank-string validation for names/addresses/cities is planned at input validation; NOT NULL itself does not reject empty strings. Additional DB-side nonblank checks may be agreed later. No explicit ON UPDATE action is defined; MySQL's default restrictive behavior is sufficient for immutable IDs.

### Shared FK contracts (proposed; confirm before final merge)

| Child column | Referenced column | Type / nullability | Delete action |
|---|---|---|---|
| venues.created_by | users.user_id | INT, NOT NULL | RESTRICT (defined in SQL) |
| events.venue_id | venues.venue_id | INT, NOT NULL | RESTRICT (proposed) |
| events.category_id | event_categories.category_id | INT, NOT NULL | RESTRICT (proposed) |

### Integrity and business rules (NFR-03)

- Only admins manage categories. Admins and organizers may create venues; the proposed authorization policy allows organizers to modify/retire their own venues, with admins able to manage all. This policy needs team confirmation. Public users may view venue details and its published upcoming events.
- Physical deletion is allowed for unreferenced venues/categories. For referenced rows, the proposed incoming RESTRICT FKs prevent deletion; retire the row using `is_active = FALSE`. Keep historical associations intact. Inactive venues/categories cannot be selected for new events; retiring a venue/category does not silently cancel existing events.
- Venue capacity is positive. Proposed cross-table rule: the sum of ticket-type quotas for an event must not exceed its applicable capacity. Check capacity changes, event creation/venue changes and quota changes consistently in coordinated database transactions, with suitable locking and database-side enforcement where needed. This is not enforceable by an ordinary row-level CHECK alone.
- User management must follow the existing `users.is_active` flag. A false value disables login/access; it does not record whether the reason was suspension, self-deactivation or administrative removal. If distinct lifecycle states or irreversible logical deletion are required, agree a separate status/metadata design with the account owner. If physical deletion would violate FK restrictions or remove required historical data, block it or use an agreed account removal policy. An active flag alone is not permanent erasure.
- Changing roles must remain consistent with organizer-profile approval and authorization; a user cannot become an event organizer solely because a profile exists. Coordinate the applicable update rules with the account and events owners. Protect active sessions, not just future logins, when an account is disabled. Do not expose password hashes in administrative queries.
- Current cancellation semantics are order-level: `orders.status = 'cancelled'` means its tickets are no longer valid for sales/occupancy counting. `tickets.checked_in_at` represents check-in. Avoid physical deletion of historical orders, despite the ticket FK's ON DELETE CASCADE. Coordinate with the ticketing owner.
- Following Salih’s ticketing design, no separate purchase price or ticket status is stored in `tickets`. FR-11 restricts editing/removing a ticket type after sales. The reporting plan uses `ticket_types.price` and requires Mustafa to enforce price immutability once any ticket has been sold, including tickets in later-cancelled orders. If this rule changes, the team must revisit historical price storage. The ticketing plan also limits all tickets in an order to a single event, so an event cancellation can cancel its affected paid orders as a whole. Coordinate this cancellation policy with the events and ticketing owners.

### Preliminary normalization assessment

`venues`: The candidate key `venue_id` determines name, address, city, capacity, created_by and is_active. Each column is atomic for the intended model, the key is single-column, and no non-key determinant is assumed. Creator names/email addresses belong in `users`. Under these assumed dependencies the table is in 3NF.

`event_categories`: `category_id` and the unique non-null `name` are candidate keys. Each determines the remaining attributes. No partial dependency or non-key determinant is assumed. Under these dependencies the table is in 3NF.

Do not store current venue capacity or current category name redundantly in `events` (transitive dependencies from the foreign keys). An event-specific historical capacity, if needed, is a distinct event-time fact, not a duplicate of the current venue capacity. Full team normalization must be checked once all tables and functional dependencies are available.

---

## 7. Data Population Planning

| Table / entity | Source or generation method | Estimated rows | Relationship / realism considerations |
|---|---|---:|---|
| venues | Realistically generated fictional locations using Python Faker + random with a fixed seed and controlled city/capacity values, exported as INSERT statements into `sql/data.sql`. | 200 | Reference existing eligible admin/organizer users. Use realistic positive capacities. Include active unused venues, retired venues and venues hosting events with different sales levels. |
| event_categories | Curated category list (e.g., Concert, Workshop, Exhibition, Festival, Stand-up, Theatre), exported as INSERT statements into `sql/data.sql`. | 12 | Unique meaningful names. Include unused and inactive categories, without breaking historical references. |

Use reproducible fictional data; do not collect real personal data or store real credentials. These row counts are estimates. The team performance target in NFR-05 is 5,000 events and 100,000 tickets, not a claim that the data has already been generated. A smaller demonstration dataset may also be used. Coordinate counts with the other members (the ticketing module currently proposes approximately 35,000 orders and 100,000 tickets), including enough eligible creators, unique emails, valid organizer approvals, ticket quotas, past/future and zero-sales events and cancelled orders.

**NFR-04 setup plan:** `sql/schema.sql` creates parent tables before their dependent tables; `sql/data.sql` inserts parent rows before child rows. Proposed insertion groups: users and event_categories → organizer_profiles and venues → events → ticket_types, orders, follows and favorites → tickets. Recheck once external schemas are complete. Use the team's README and `.env.example` to document prerequisites, configuration and setup; do not commit secrets. The proposal's reproducible setup in under ten minutes is a target to verify during implementation. The supplied schema begins with `DROP DATABASE IF EXISTS data_menders`; run it only against an intended disposable development database after confirming the entire schema is complete. This design document does not claim execution or successful testing.

---

## 8. CRUD Operation Planning

| Operation / scenario | C / R / U / D | User role | Affected tables | Related FR ID(s) | Database Interaction / Description |
|---|---|---|---|---|---|
| Create category | C | Admin | event_categories | FR-05 | INSERT a validated unique name and optional description; active by default. |
| List/search categories | R | Admin | event_categories | FR-05 | SELECT name, description and active flag; optionally filter by name/availability. |
| Edit/reactivate category | U | Admin | event_categories | FR-05 | UPDATE validated name, description or active flag; preserve uniqueness. |
| Delete/retire category | D / U | Admin | event_categories, events | FR-05 | DELETE only if unreferenced (proposed RESTRICT); otherwise UPDATE is_active to FALSE and retain references. |
| Create venue | C | Admin, Organizer | venues, users | FR-06 | INSERT validated name, address, city and positive capacity with the authenticated creator ID. |
| View venue and upcoming events | R | All visitors | venues, events | FR-06 | SELECT venue details and published events with future start times; retain venues with no upcoming events using a separate query or LEFT JOIN. |
| Edit/reactivate venue | U | Admin, owning Organizer (proposed) | venues, events, ticket_types | FR-06 | UPDATE authorized fields; validate capacity against existing applicable event quotas before committing changes. |
| Delete/retire venue | D / U | Admin, owning Organizer (proposed) | venues, events | FR-06 | DELETE unreferenced venue or retire using UPDATE is_active = FALSE; preserve history and prevent new use. |
| List/search users | R | Admin | users | FR-07 | SELECT safe account fields, filter by name/email/role/is_active, exclude password_hash. |
| Change user role | U | Admin | users, organizer_profiles | FR-07 | UPDATE role after validating allowed transition and organizer approval; coordinate transaction with account owner if multiple tables change. |
| Suspend/reactivate account | U | Admin | users | FR-07 | UPDATE is_active to FALSE/TRUE; enforce disabled-account restrictions on access. |
| Delete user account | D / U | Admin | users, dependent tables | FR-07 | Check dependent records; physically DELETE only when safe. In line with the ticketing design, accounts with orders are deactivated (`is_active = FALSE`) rather than deleted; the same restriction applies to accounts referenced by `venues.created_by`. The flag cannot distinguish permanent removal from suspension; confirm lifecycle policy with the account owner. |
| View platform dashboard | R | Admin | orders, tickets, ticket_types, events, event_categories, venues, organizer_profiles | FR-08 | Execute read-only joined/aggregated queries described in Section 9; do not materialize redundant dashboard records. |

All operations will use parameterized raw SQL and role checks. Actual Flask routes, validation and database transaction implementations belong to the implementation milestone. Registration and organizer application review remain in the authentication module.

---

## 9. Complex Query Planning

| Query ID / purpose | Related FR ID(s) | Tables involved | Planned techniques / expected result |
|---|---|---|---|
| Q-A1: Monthly ticket sales and revenue by category | FR-08 | orders, tickets, ticket_types, events, event_categories | JOIN, WHERE, YEAR/MONTH, COUNT, SUM, GROUP BY. Include only orders.status = 'paid', group by order creation year/month and category ID/name, return category, ticket count and retained revenue. SUM(ticket_types.price), consistent with the ticketing design; FR-11 price immutability must be enforced by the events module. |
| Q-A2: Most active organizers | FR-08 | organizer_profiles, events | JOIN, date/status filtering, COUNT, GROUP BY, ORDER BY, LIMIT; return organizer ID/name and count of published non-cancelled events in the selected event-date interval, ranked by event count (definition proposed). |
| Q-A3: Venue occupancy rates | FR-08 | venues, events, ticket_types, tickets, orders | CTE/derived table, LEFT JOIN, conditional COUNT/SUM, AVG and GROUP BY. For each published non-cancelled event, count tickets on paid orders including zero-sales cases; divide by current venue capacity and multiply by 100 (current-capacity sales occupancy, not historical attendance). Average event-level percentages per venue; return venue ID/name, eligible event count and average occupancy. |
| Q-A4: Monthly platform performance | FR-08 | orders, tickets, ticket_types | JOIN, WHERE, YEAR/MONTH, COUNT(DISTINCT orders.order_id), COUNT, SUM, GROUP BY. Return paid order count, ticket count and retained revenue by order creation year/month. Use ticket type price under the same FR-11 rule as Q-A1; count an order only once when it contains multiple tickets. |

**Metric definitions:** Reports use retained sales grouped by `orders.created_at` as of report time, excluding cancelled orders, not a refund-date cash-flow ledger. This matches the currently supplied order-status model. Sales occupancy counts paid tickets, while actual attendance occupancy counts checked-in tickets on paid orders. A LEFT JOIN / conditional aggregation must not be turned into an accidental INNER JOIN by filtering away unmatched zero-sales records. For occupancy, use current `venues.capacity` only with a clearly disclosed current-capacity metric; if reporting historical occupancy accurately is required after capacity changes, agree an event-specific capacity snapshot with the events owner. Historical category changes can likewise change grouping unless a historical reporting policy is agreed.

### Appendix — draft SQL (for Milestone 3; not required in the template)

The following parameterized MySQL 8.4 queries are planning examples, not tested implementations. `%s` placeholders are for `mysql-connector-python`. Q-A1 and Q-A4 take a half-open order-date range `[from, to)`, and Q-A2 and Q-A3 take an event-start range. Q-A2–Q-A3 assume published events are represented by `status = 'published'`; adjust if the events module uses different status values. Q-A1 and Q-A4 assume FR-11 price immutability. Cancelled orders are excluded from retained revenue.

```sql
-- Q-A1: retained monthly ticket sales and revenue by category
SELECT YEAR(o.created_at) AS sale_year, MONTH(o.created_at) AS sale_month,
       c.category_id, c.name AS category_name,
       COUNT(t.ticket_id) AS tickets_sold, SUM(tt.price) AS revenue
FROM orders o
JOIN tickets t          ON t.order_id = o.order_id
JOIN ticket_types tt    ON tt.ticket_type_id = t.ticket_type_id
JOIN events e           ON e.event_id = tt.event_id
JOIN event_categories c ON c.category_id = e.category_id
WHERE o.status = 'paid'
  AND o.created_at >= %s AND o.created_at < %s
GROUP BY YEAR(o.created_at), MONTH(o.created_at), c.category_id, c.name
ORDER BY sale_year, sale_month, c.name;

-- Q-A2: most active organizers (by published events in date range)
SELECT op.user_id AS organizer_id, op.organization_name,
       COUNT(e.event_id) AS event_count
FROM organizer_profiles op
JOIN events e ON e.organizer_id = op.user_id
WHERE e.status = 'published'
  AND e.start_time >= %s AND e.start_time < %s
GROUP BY op.user_id, op.organization_name
ORDER BY event_count DESC, op.user_id
LIMIT %s;

-- Q-A3: mean event-level sales occupancy per venue, including zero sales
WITH event_sales AS (
  SELECT e.event_id, e.venue_id, v.capacity,
         COUNT(o.order_id) AS sold
  FROM events e
  JOIN venues v             ON v.venue_id = e.venue_id
  LEFT JOIN ticket_types tt ON tt.event_id = e.event_id
  LEFT JOIN tickets t       ON t.ticket_type_id = tt.ticket_type_id
  LEFT JOIN orders o        ON o.order_id = t.order_id AND o.status = 'paid'
  WHERE e.status = 'published'
    AND e.start_time >= %s AND e.start_time < %s
  GROUP BY e.event_id, e.venue_id, v.capacity
)
SELECT v.venue_id, v.name, COUNT(es.event_id) AS event_count,
       ROUND(AVG(100.0 * es.sold / es.capacity), 2) AS avg_occupancy_pct
FROM venues v
JOIN event_sales es ON es.venue_id = v.venue_id
GROUP BY v.venue_id, v.name
ORDER BY avg_occupancy_pct DESC, v.venue_id;

-- Q-A4: monthly retained platform sales and order count
SELECT YEAR(o.created_at) AS sale_year, MONTH(o.created_at) AS sale_month,
       COUNT(DISTINCT o.order_id) AS paid_orders,
       COUNT(t.ticket_id) AS tickets_sold, SUM(tt.price) AS revenue
FROM orders o
JOIN tickets t       ON t.order_id = o.order_id
JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
WHERE o.status = 'paid'
  AND o.created_at >= %s AND o.created_at < %s
GROUP BY YEAR(o.created_at), MONTH(o.created_at)
ORDER BY sale_year, sale_month;
```

Q-A3 intentionally counts matched paid-order IDs, not all tickets, and does not filter the joined order status in WHERE. A venue with no eligible events is excluded (occupancy is undefined for it); an eligible event with no sales contributes 0%. The denominator uses the current venue capacity; historical event capacity would require an agreed event-specific snapshot.

---

## 10. Additional Design Information

### 10.1 Relational DBMS Selection

**Selected DBMS:** MySQL 8.4 (InnoDB). Matches the repository README/schema convention and supports referential integrity, CHECK constraints, transactions, joins, aggregations and CTEs. Flask will communicate using parameterized raw SQL via `mysql-connector-python`. No ORM or SQLite is planned.

### 10.2 Milestone 1 Scope Changes

No new user-facing feature outside the Milestone 1 scope is proposed in this module. The creator FK, availability flags, safe deletion/retirement behavior and metric definitions refine the original requirements. The chosen signed INT types and MySQL 8.4 align with the team implementation convention. The single-event order rule and price freeze are aligned with the ticketing design. Organizer ownership permissions, distinct account lifecycle states, price enforcement, historical capacity and incoming Event FKs remain integration points; any significant agreed change must be explained in the final report.

---

## Notes for the team (not part of the template)

- Confirm `events.venue_id` and `events.category_id`, signed INT, mandatory participation and ON DELETE RESTRICT with the events owner; check all referenced columns and schema creation order.
- Confirm exact `events`/`ticket_types` identifiers, date/status columns and price semantics before finalizing Q-A1–Q-A4. No purchase_price or individual ticket status currently exists in the supplied schema.
- Mustafa — confirm FR-11 price immutability after any historical sale (including later cancellations) and the single-event order cancellation contract with Salih. The planned revenue queries rely on the price rule. Agree historical/current occupancy definition with the events owner.
- Agree user lifecycle, restricted deletion, organizer approval and venue permission policy with the authentication owner. The existing boolean is insufficient if the team needs to distinguish all account states.
- Coordinate reproducible data generation, FK order, valid quota/capacity scenarios and end-to-end schema/3NF verification under NFR-03–04. Do not run the incomplete destructive reset script yet.
- Merge these rows into the corresponding sections of the common template; complete the full ER diagram and all ten table definitions with the other members. Confirm actual repository changes and individual contributions. The final team report, not this module alone, must meet all eight Excellent rubric criteria.

**Sources:** Milestone 1 proposal (Sections 2.3, 4–7); Milestone 2 template (Sections 2–10); Project Rubric (Milestone 2, pp. 2–3); Project Guidelines Fall 2026 v4 (pp. 2–5); repository README and SQL schema excerpt supplied for integration; Salih’s Milestone 2 ticketing module design (Sections 3, 5–9, 10.2 and team notes). Final Ninova submission: November 22, 2026, 23:59, by the team leader only.
