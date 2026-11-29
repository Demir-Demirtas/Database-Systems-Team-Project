# Milestone 2 Social Module

## 1. Team and Project Information

| Field | Details |
|---|---|
| Team name | Data Menders |
| Project topic | Local Event Discovery & Ticketing Platform |
| Team leader | Demir Demirtaş |
| Team members | Demir Demirtaş; Ufuk Talha Can Güngör; Mustafa Kerem Erten; Salih Yiğit Dönmez; Bünyamin Tokdemir |
| Responsible member | Bünyamin Tokdemir |
| Module | Social features — FR-17–FR-20 |
| GitHub repository URL | https://github.com/Demir-Demirtas/Database-Systems-Team-Project |

## 2. Entity Identification and Completeness

| Entity | Purpose / information represented | Related FR ID(s) |
|---|---|---|
| Follow | Records a user's follow relationship with an organizer and its creation time; supports the personalized feed and follower counts. | FR-17, FR-19, FR-20 |
| Favorite | Records a user's saved event and its creation time; supports saved lists, recommendations and event interest counts. | FR-18, FR-19, FR-20 |

Both are associative entities. Feed and dashboard results are calculated from existing tables rather than stored separately.

## 3. Relationships and Cardinality Correctness

### 3.1 ER Diagram

Parent entities show the keys relevant to this module; both social entities show all attributes.

```mermaid
erDiagram
    USERS ||--o| ORGANIZER_PROFILES : has
    USERS ||--o{ FOLLOWS : initiates
    ORGANIZER_PROFILES ||--o{ FOLLOWS : receives
    USERS ||--o{ FAVORITES : saves
    EVENTS ||--o{ FAVORITES : receives
    ORGANIZER_PROFILES ||--o{ EVENTS : organizes

    USERS {
        int user_id PK
    }
    ORGANIZER_PROFILES {
        int user_id PK,FK
    }
    EVENTS {
        int event_id PK
        int organizer_id FK
    }
    FOLLOWS {
        int user_id PK,FK
        int organizer_id PK,FK
        datetime created_at
    }
    FAVORITES {
        int user_id PK,FK
        int event_id PK,FK
        datetime created_at
    }
```

### 3.2 Relationship Details

| Entity A | Relationship | Entity B | Cardinality | Explanation |
|---|---|---|---|---|
| User | has | Organizer Profile | 1:0..1 | A user may have one profile; every profile belongs to exactly one user. |
| User | initiates | Follow | 1:N | A user may have zero or many follows; each follow requires one user. |
| Organizer Profile | receives | Follow | 1:N | An organizer may have zero or many followers; each follow requires one organizer. |
| User | follows | Organizer Profile | M:N | Resolved by follows, with one row per user–organizer pair. |
| User | saves | Favorite | 1:N | A user may have zero or many favorites; each favorite requires one user. |
| Event | receives | Favorite | 1:N | An event may have zero or many favorites; each favorite requires one event. |
| User | favorites | Event | M:N | Resolved by favorites, with one row per user–event pair. |
| Organizer Profile | organizes | Event | 1:N | An organizer may have zero or many events; each event requires one organizer. |

Participation is mandatory for each junction row and optional for its parents. Deleting a parent cascades to its social rows; removing a social row leaves its parents intact. Account deactivation and event cancellation preserve relationships. Other tables' restrictive FKs may prevent parent deletion where purchase history exists.

## 4. Data Requirements

| Data Req. ID | Data requirement / information needed | Related FR ID(s) | Relevant entities |
|---|---|---|---|
| DR-S1 | Store unique user–organizer pairs and creation times; retrieve followed organizers. | FR-17 | Follow, User, Organizer Profile |
| DR-S2 | Store unique user–event pairs and creation times; retrieve saved event details and status. | FR-18 | Favorite, User, Event, Venue, Organizer Profile |
| DR-S3 | Retrieve upcoming published events from followed, approved, active organizers. | FR-19 | Follow, Event, Organizer Profile, User, Venue, Event Category |
| DR-S4 | Retrieve events in categories represented by saved events, excluding saved events and followed organizers. | FR-19 | Favorite, Follow, Event, Event Category, Organizer Profile, User |
| DR-S5 | Retrieve sales, revenue, remaining seats and check-in rates for the organizer's events, including zero-sales cases. | FR-20 | Event, Ticket Type, Ticket, Order |
| DR-S6 | Retrieve active-user follower and event-favorite counts. | FR-20 | Follow, Favorite, User, Event |

## 5. ER-to-Relational Schema Mapping and Table Planning

| ER component / relationship | Resulting table(s) | Mapping explanation / design decision |
|---|---|---|
| User follows Organizer Profile (M:N) | follows | Two mandatory FKs form the composite PK (user_id, organizer_id). The target references organizer_profiles(user_id). |
| User favorites Event (M:N) | favorites | Two mandatory FKs form the composite PK (user_id, event_id). No surrogate key is needed. |
| Relationship creation time | follows, favorites | created_at depends on the complete relationship key. Removing and recreating a relationship produces a new timestamp. |
| Feed and dashboard | Existing related tables | Joins, subqueries and aggregates derive results without additional tables. |

Both junction tables satisfy 3NF: their only non-key attribute depends on the complete key, with no transitive dependency. Parent details remain in their respective tables.

### 5.1 Planned Table Overview

| # | Table name | Purpose | Related table(s) | Responsible member |
|---|---|---|---|---|
| 9 | follows | User-to-organizer follow relationships. | users, organizer_profiles | Bünyamin Tokdemir |
| 10 | favorites | User-to-event saved relationships. | users, events | Bünyamin Tokdemir |

Together with users, organizer_profiles, venues, event_categories, events, ticket_types, orders and tickets, these complete the project's ten related tables.

## 6. Attributes, Keys, and Data Types

### Table 9 follows

Purpose: Stores organizer follows. Responsible member: Bünyamin Tokdemir.

| Column | SQL data type | PK / FK (reference) | Nullability / Uniqueness / Other Constraints |
|---|---|---|---|
| user_id | INT | Composite PK; FK → users(user_id) | NOT NULL; ON DELETE CASCADE. |
| organizer_id | INT | Composite PK; FK → organizer_profiles(user_id) | NOT NULL; ON DELETE CASCADE. |
| created_at | DATETIME | — | NOT NULL; DEFAULT CURRENT_TIMESTAMP. |

PRIMARY KEY (user_id, organizer_id) prevents duplicate follows, and the table-level CHECK (user_id <> organizer_id) prevents an organizer from following themselves. INDEX idx_follows_organizer (organizer_id) supports follower counts and reverse lookup.

### Table 10 favorites

Purpose: Stores saved events. Responsible member: Bünyamin Tokdemir.

| Column | SQL data type | PK / FK (reference) | Nullability / Uniqueness / Other Constraints |
|---|---|---|---|
| user_id | INT | Composite PK; FK → users(user_id) | NOT NULL; ON DELETE CASCADE. |
| event_id | INT | Composite PK; FK → events(event_id) | NOT NULL; ON DELETE CASCADE. |
| created_at | DATETIME | — | NOT NULL; DEFAULT CURRENT_TIMESTAMP. |

PRIMARY KEY (user_id, event_id) prevents duplicate favorites. INDEX idx_favorites_event (event_id) supports event counts; INDEX idx_favorites_user_created (user_id, created_at, event_id) supports newest-first saved lists.

Both tables use InnoDB. All IDs are signed INT, matching their parent keys. ON UPDATE uses the default restrictive behavior. Individual FK columns are not unique; only each pair is unique.

The application checks current account activity, organizer approval, event visibility and relationship ownership. Active users may follow approved active organizers and save published events. Saved past/cancelled events remain visible; drafts and unavailable organizers are excluded from discovery. Users may remove their own relationships even when a target becomes unavailable.

## 7. Data Population Planning

| Table / entity | Source or generation method | Estimated rows | Relationship / realism considerations |
|---|---|---|---|
| follows | Generated with Python random and a fixed seed, using existing parent IDs. | Approximately 10,000, bounded by available unique pairs. | Sample active users and approved active organizers without duplicate pairs or self-follows. Include users with no follows and organizers with varying popularity. |
| favorites | Same method after event population. | Approximately 20,000, bounded by available unique pairs. | Sample published events and active users. Include overlapping preferences, unsaved events and users with no favorites. |

Load users and organizer profiles first, then venues/categories, events/ticket types, orders/tickets and social rows. Creation times follow both parent creation dates and organizer approval where applicable, and precede the dataset snapshot. Use a consistent timezone. Cancellation examples retain favorites created before cancellation. No public dataset is required.

## 8. CRUD Operation Planning

| Operation / scenario | C / R / U / D | User role | Affected tables | Related FR ID(s) | Database Interaction / Description |
|---|---|---|---|---|---|
| Follow organizer | C | Active registered user | follows; users, organizer_profiles | FR-17 | Check account/organizer eligibility; INSERT the authenticated user's pair. Duplicate pairs leave the existing row unchanged; a self-follow is rejected by the CHECK. |
| List followed organizers | R | Relationship owner | follows, organizer_profiles, users | FR-17 | SELECT the user's follows with organizer details and current status. |
| Unfollow organizer | D | Relationship owner | follows | FR-17 | DELETE by authenticated user_id and organizer_id. |
| Save event | C | Active registered user | favorites; events, organizer_profiles, users | FR-18 | Check publication and organizer eligibility; INSERT the authenticated user's pair. |
| List saved events | R | Relationship owner | favorites, events, venues, organizer_profiles, users | FR-18 | SELECT saved events and status, ordered newest first with pagination. |
| Remove saved event | D | Relationship owner | favorites | FR-18 | DELETE by authenticated user_id and event_id. |
| Update relationship | U not applicable | — | follows, favorites | FR-17, FR-18 | Relationships have no editable attributes; replacing a target uses DELETE and CREATE. |
| View personalized feed | R | Active registered user | follows, favorites, events, venues, event_categories, organizer_profiles, users | FR-19 | Retrieve followed-organizer events and category recommendations using Q-S1 and Q-S3. |
| View organizer dashboard | R | Active approved organizer | events, ticket_types, tickets, orders, follows, favorites, users | FR-20 | Filter by authenticated organizer ID; calculate sales and interest separately using Q-S4–Q-S6. |

All access uses parameterized SQL. Ownership comes from the authenticated session. Lists use 20-row pages with deterministic ordering.

## 9. Complex Query Planning

| Query ID / purpose | Related FR ID(s) | Tables involved | Planned techniques / expected result |
|---|---|---|---|
| Q-S1 Upcoming followed-organizer events | FR-17, FR-19 | follows, organizer_profiles, users, events, venues, event_categories | JOIN, activity/approval/publication/date filters, ORDER BY, LIMIT/OFFSET; one row per eligible event. |
| Q-S2 Saved events with status | FR-18 | favorites, events, organizer_profiles, users, venues | JOIN and ownership filtering; newest-first saved list including past/cancelled events. |
| Q-S3 Related-category recommendations | FR-19 | favorites, follows, events, event_categories, organizer_profiles, users | EXISTS and NOT EXISTS; upcoming public events sharing saved categories, excluding saved events and followed organizers. |
| Q-S4 Organizer sales and check-ins | FR-20 | events, ticket_types, tickets, orders | LEFT JOIN, conditional SUM, COUNT, GROUP BY, COALESCE, NULLIF; sales, revenue, remaining seats and check-in percentage per event/type, preserving zero-sales rows. |
| Q-S5 Event interest and organizer followers | FR-20 | events, favorites, follows, users | Separate COUNT subqueries; active-user favorite and follower totals without multiplying rows. |
| Q-S6 Upcoming events without retained sales | FR-20 | events, ticket_types, tickets, orders | NOT EXISTS over paid orders; returns events with no paid tickets, including cancelled-orders-only cases. |

Revenue sums ticket type prices for paid orders, relying on the project's price freeze after any sale. Cancelled orders contribute neither sales, revenue nor check-ins. Q-S4 filters paid orders in the LEFT JOIN and counts matched order IDs, preserving zero-sales rows. Check-in percentage is NULL when no paid tickets exist. Social counts are calculated separately to prevent inflated sales totals.

## 10. Additional Design Information

### 10.1 Relational DBMS Selection

MySQL 8.4 with InnoDB supports the required foreign keys, composite keys, transactions, indexes and aggregate queries. Flask accesses it through mysql-connector-python using raw parameterized SQL. No ORM or SQLite is used.

### 10.2 Milestone 1 Scope Changes

The assigned four features and two tables are retained. Composite keys, timestamps, deletion rules and dashboard metrics refine the design. Category-based recommendations are proposed as a refinement of FR-19; no additional table is introduced. Following, saving favorites and the personal feed are available to every logged-in user (attendees, organizers and admins), not only to attendees as listed in Milestone 1.

## 11. Pre-Submission Checklist

- [x] Both social entities are identified and linked to functional requirements.
- [x] The module ER diagram includes attributes, keys and cardinalities.
- [x] Data requirements and relational mappings are documented.
- [x] Both owned tables have complete column definitions and constraints.
- [x] Data population, CRUD operations and complex queries are planned.
- [x] DBMS selection and scope refinements are stated.
- [x] Guidance, example placeholders and implementation notes are removed.
