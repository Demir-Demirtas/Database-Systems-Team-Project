# Local Event Discovery & Ticketing Platform

BBF 302E Database Systems — Term Project, Fall 2026 · Team **Data Menders**

A Flask web application where organizers publish local events and ticket types, and
attendees search events, buy tickets, follow organizers and save favorites.
Database: MySQL 8.4 with raw, parameterized SQL (no ORM).

## Team and modules

| Member | Module (blueprint) | Requirements | Tables |
|---|---|---|---|
| Demir Demirtaş (leader) | `auth` | FR-01 – FR-04, NFR-01, NFR-02 | users, organizer_profiles |
| Ufuk Talha Can Güngör | `admin` | FR-05 – FR-08, NFR-03, NFR-04 | venues, event_categories |
| Mustafa Kerem Erten | `events` | FR-09 – FR-12, NFR-05, NFR-06 | events, ticket_types |
| Salih Yiğit Dönmez | `tickets` | FR-13 – FR-16, NFR-07, NFR-08 | orders, tickets |
| Bünyamin Tokdemir | `social` + shared templates | FR-17 – FR-20, NFR-09, NFR-10 | follows, favorites |

## Project structure

```
app/
  __init__.py        application factory, registers blueprints
  config.py          settings read from .env
  db.py              raw SQL helpers: query(), execute(), transaction()
  auth/              login, register, logout, role decorators
  admin/ events/ tickets/ social/ main/
  templates/         Jinja2 templates (base.html is shared by all pages)
  static/css/
sql/
  schema.sql         creates the database and all tables
  data.sql           sample data, one section per member (see "Sample data ID plan")
  <module>_crud.sql  CRUD statements of each module, runnable in the MySQL client
  <module>_queries.sql  complex queries planned in Milestone 2
scripts/
  create_user.py     creates a user with a hashed password (e.g., the first admin)
run.py               starts the development server
```

## Setup

Requirements: Python 3.11+, MySQL Server 8.4 (any 8.0.31+ works).

```bash
# 1. Clone and enter the project
git clone <repo-url>
cd <repo-folder>

# 2. Virtual environment and packages
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 3. Configuration
cp .env.example .env              # Windows: copy .env.example .env
# edit .env: set DB_PASSWORD and a random SECRET_KEY

# 4. Database
mysql -u root -p < sql/schema.sql
mysql -u root -p data_menders < sql/data.sql

# 5. First admin account
python scripts/create_user.py admin@example.com "Admin" admin

# 6. Run
python run.py                     # http://127.0.0.1:5000
```

To reset the database at any time, run step 4 again (schema.sql drops and recreates it).

## Writing SQL

Use the helpers in `app/db.py`; never put user input into SQL with f-strings or `+`.

```python
from app.db import query, execute, transaction

rows = query("SELECT * FROM events WHERE city = %s", (city,))
one  = query("SELECT * FROM users WHERE user_id = %s", (uid,), one=True)
new_id = execute("INSERT INTO event_categories (name) VALUES (%s)", (name,))

with transaction() as cur:           # several statements, all or nothing
    cur.execute("SELECT ... FOR UPDATE", (...))
    cur.execute("INSERT ...", (...))
```

Protect routes with the decorators in `app/auth/decorators.py`:

```python
from app.auth.decorators import login_required, role_required

@bp.route("/new")
@role_required("organizer", "admin")
def new_event(): ...
```

## Sample data ID plan

`sql/data.sql` has one section per member, in the order the tables must be loaded.
Write your rows only in your own section and use explicit IDs from the ranges below,
so every section can reference the others without guessing.

| Order | Table | IDs | Rules | Owner |
|---|---|---|---|---|
| 1 | users | 1–40 | 1 admin · 3, 4, 9, 10 organizers · 2 and 11–40 active attendees · 5 pending applicant · 6 rejected applicant · 7 deactivated · 8 deleted | Demir |
| 1 | organizer_profiles | 3, 4, 9, 10 approved · 5 pending · 6 rejected | Only approved organizers own events and can be followed | Demir |
| 2 | venues | 1–10 | `created_by` ∈ {3, 4, 9, 10} | Ufuk |
| 2 | event_categories | 1–8 | All active | Ufuk |
| 3 | events | 1–30 | `organizer_id` ∈ {3, 4, 9, 10}, `venue_id` 1–10, `category_id` 1–8; past and upcoming events, several statuses; `created_at` in the past | Mustafa |
| 3 | ticket_types | 1–60 | 1–3 per event; total quota of an event ≤ venue capacity | Mustafa |
| 4 | orders | 1–40 | `user_id` ∈ {2, 11–40}; some cancelled | Yiğit |
| 4 | tickets | 1–80 | Only ticket types of published events; sold tickets ≤ quota | Yiğit |
| 5 | follows, favorites | — | Active users only (not 7 or 8); favorites on events 1–30 | Bünyamin |

Users 7 and 8 are special test cases: do not reference them in other sections.
Every row must satisfy the constraints in `schema.sql`; check with a fresh load:

```bash
mysql -u root -p < sql/schema.sql
mysql -u root -p data_menders < sql/data.sql
```

### SQL files per module

Put the raw SQL of your module in `sql/` so it can be run and shown without Flask:

- `sql/<module>_crud.sql` — at least one INSERT, SELECT, UPDATE and DELETE on your tables,
  runnable in the MySQL client and leaving the sample data unchanged at the end
  (example: `sql/accounts_crud.sql`).
- `sql/<module>_queries.sql` — the complex queries planned in Milestone 2
  (examples: `sql/accounts_queries.sql`, `sql/social_queries.sql`).

## Git workflow

The repository is used to evaluate individual contribution, so:

- Commit from **your own GitHub account**; never commit someone else's code for them.
- Check that `git config user.email` matches the e-mail on your GitHub account.
- Work on a branch named after your module (`auth`, `admin`, `events`, `tickets`, `social`),
  then open a pull request into `main`.
- Commit small and often with clear messages, e.g. `Add ticket purchase transaction`.
- Never commit `.env` (it contains your database password); it is already in `.gitignore`.
- Add your tables to your own section of `sql/schema.sql` and `sql/data.sql`.
