# Local Event Discovery & Ticketing Platform

BBF 302E Database Systems — Term Project, Fall 2026 · Team **Data Menders**

A Flask web application where organizers publish local events and ticket types, and
attendees search events, buy tickets, follow organizers and save favorites.
Database: MySQL 8.4 with raw, parameterized SQL (no ORM).

## Team and modules

| Member | Module (blueprint) | Requirements | Tables |
|---|---|---|---|
| Demir Demirtaş (leader) | `auth` | FR-01 – FR-04, NFR-01, NFR-02 | users, organizer_applications, organizer_profiles |
| Ufuk Talha Can Güngör | `admin` | FR-05 – FR-08, NFR-03, NFR-04 | venues, venue_capacities, event_categories |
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
  photos.py          list of the theme photos (see Credits)
  templates/         Jinja2 templates (base.html is shared by all pages)
  static/            css/, js/, fonts/ (self-hosted fonts and their licences), photos/
sql/
  schema.sql         creates the database and all tables
  data.sql           sample data, one section per member (see "Sample data ID plan")
  generated_users_data.sql   optional extra users 41–3040 with organizer applications and profiles (demo only)
  generated_venues_data.sql  optional extra venues 11–200 and categories 9–12 (demo only)
  generated_events_data.sql  optional extra events 31–5030 and ticket types 61–10440 (demo only)
  generated_orders_data.sql  optional extra orders 41–35040 and tickets 81–99707 (demo only)
  generated_social_data.sql  optional extra follows and favorites of the generated users (demo only)
  <module>_crud.sql  CRUD statements of each module, runnable in the MySQL client
  <module>_queries.sql  complex queries Q-01 – Q-25 of each module, as used by the app pages
scripts/
  create_user.py     creates a user with a hashed password (e.g., an extra admin)
  generate_users_data.py   writes sql/generated_users_data.sql
  generate_venues_data.py  writes sql/generated_venues_data.sql
  generate_events_data.py  writes sql/generated_events_data.sql
  generate_orders_data.py  prints the orders/tickets section of sql/data.sql
  generate_bulk_orders_data.py  writes sql/generated_orders_data.sql
  generate_social_data.py  rewrites the follows/favorites section of sql/data.sql; --output writes sql/generated_social_data.sql
  download_photos.py       downloads the theme photos listed in app/photos.py into app/static/photos/
tests/               test_accounts_module.py, test_admin_*.py, test_events_module.py, test_social_module.py,
                     test_tickets_module.py (see "Tests")
docs/
  milestone2/        per-member Milestone 2 documents
  milestone3/        ER diagram (er_diagram.png, drawn by make_er.py) and design notes
  milestone4/        final per-member documents with screenshots, and the final Chen/EER diagram
                     (chen_er_diagram.png, drawn by make_chen_er.py)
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

# 5. Run
python run.py                     # http://127.0.0.1:5000
```

The debugger is off by default, so an error shows a plain "Something went wrong" page.
While developing, turn it on with `FLASK_DEBUG=1 python run.py`
(PowerShell: `$env:FLASK_DEBUG = "1"; python run.py`).

Windows PowerShell has no `<` redirection; use `source` instead, and activate the
virtual environment with `venv\Scripts\Activate.ps1` (run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first if it is blocked):

```powershell
mysql -u root -p -e "source sql/schema.sql"
mysql -u root -p data_menders -e "source sql/data.sql"
```

The sample data already contains demo accounts, all with the password `DemoPass123!`:
`admin@example.com` (admin), `mehmet.kaya@example.com` (organizer),
`ayse.yilmaz@example.com` (attendee). `scripts/create_user.py` is only needed for extra accounts.

To reset the database at any time, run step 4 again (schema.sql drops and recreates it).
After a schema change on `main`, every member must reset the database this way.

## Full demo dataset

`sql/data.sql` is the small base dataset that the tests use. For the demo, load the generated files on top
of it, in this order (each file depends on the ones before it; the whole load takes a few seconds):

```bash
mysql -u root -p < sql/schema.sql
mysql -u root -p data_menders < sql/data.sql
mysql -u root -p data_menders < sql/generated_users_data.sql     # users, applications, organizer profiles
mysql -u root -p data_menders < sql/generated_venues_data.sql    # venues, capacities, categories
mysql -u root -p data_menders < sql/generated_events_data.sql    # events, ticket types
mysql -u root -p data_menders < sql/generated_orders_data.sql    # orders, tickets
mysql -u root -p data_menders < sql/generated_social_data.sql    # follows, favorites
```

In Windows PowerShell use `source` for every file, with the character set so that Turkish letters load correctly:

```powershell
foreach ($f in "schema", "data", "generated_users_data", "generated_venues_data", "generated_events_data",
               "generated_orders_data", "generated_social_data") {
  if ($f -eq "schema") { mysql -u root -p --default-character-set=utf8mb4 -e "source sql/$f.sql" }
  else { mysql -u root -p --default-character-set=utf8mb4 data_menders -e "source sql/$f.sql" }
}
```

(If `mysql` is not found, use its full path, e.g. `& "C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe"`.)

Demo accounts (password `DemoPass123!` for all of them):

| Role | E-mail | Useful for |
|---|---|---|
| admin | `admin@example.com` | applications, statistics, venues, categories, users, reports |
| organizer | `mehmet.kaya@example.com` | my events, ticket types, check-in, dashboard, my venues |
| attendee | `ayse.yilmaz@example.com` | search, buying and cancelling tickets, feed, follows and saved events |

Every generated account has the same password; their e-mail addresses are in `sql/generated_users_data.sql`.
Reload only `schema.sql` and `data.sql` before running the tests (see Tests).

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
| 1 | organizer_applications | (user_id, application_no) | 3, 9, 10 approved #1 · 4 rejected #1, approved #2 · 5 pending #1 · 6 rejected #1, pending #2 | Demir |
| 1 | organizer_profiles | 3, 4, 9, 10 | Only approved organizers have a profile; only they own events and can be followed | Demir |
| 2 | venues | 1–10 | `created_by` ∈ {3, 4, 9, 10} | Ufuk |
| 2 | venue_capacities | (venue_id, valid_from) | One period per venue from 2026-01-01; capacity on an event's date = latest `valid_from` ≤ `start_time` | Ufuk |
| 2 | event_categories | 1–8 | All active | Ufuk |
| 3 | events | 1–30 | `organizer_id` ∈ {3, 4, 9, 10}, `venue_id` 1–10, `category_id` 1–8; past and upcoming events, several statuses; `created_at` in the past | Mustafa |
| 3 | ticket_types | 1–60 | 1–3 per event; total quota of an event ≤ the venue's capacity on the event's date | Mustafa |
| 4 | orders | 1–40 | `user_id` ∈ {2, 11–40}; some cancelled | Yiğit |
| 4 | tickets | 1–80 | Only ticket types of published events; sold tickets ≤ quota | Yiğit |
| 5 | follows, favorites | — | Active users only (not 7 or 8); favorites on events 1–30 | Bünyamin |

Users 5–8 are special test cases: do not reference them in other sections (5 and 6 are not organizers,
7 is deactivated, 8 is deleted). `sql/generated_users_data.sql` adds users 41–3040 (41 and 42 are
admins; about 65 approved organizers, pending/rejected/revoked application histories, deactivated and
anonymized accounts; password `DemoPass123!`); load it first, right after `data.sql`.
`sql/generated_venues_data.sql` adds venues 11–200 and categories
9–12; load it only into a demo database, after `data.sql`, never before running the tests.
`sql/generated_events_data.sql` adds events 31–5030 and ticket types 61–10440 at those venues; load it
after `generated_venues_data.sql`, also only into a demo database.
`sql/generated_orders_data.sql` adds orders 41–35040 and tickets 81–99707 (buyers are the active
generated users, only on the generated published events); load it after `generated_events_data.sql`.
`sql/generated_social_data.sql` adds 10,068 follows and 19,872 favorites of the generated attendees; load it
last, after `generated_orders_data.sql`. It is rebuilt from the files above with
`python scripts/generate_social_data.py --output sql/generated_social_data.sql --target-follows 10000 --target-favorites 20000`.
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

## Tests

Run against a local MySQL server, with the virtual environment active:

```bash
python -m pytest tests                    # all tests
python tests/test_accounts_module.py      # accounts module, with a readable report
```

`test_accounts_module.py` builds its own database `data_menders_test` and drops it at the end;
`test_social_module.py` does the same with `data_menders_social_test`, and `test_tickets_module.py`
with `data_menders_tickets_test` (and `data_menders_tickets_bulk_test`, loaded with every generated file).
The `test_admin_*.py` files and `test_events_module.py` use the database named in `.env`, loaded with
`schema.sql` and `data.sql`; after the tests, load the full demo dataset again (see "Full demo dataset").

The suite has 168 tests: accounts 6 test functions with 153 checks, administration 32
(`test_admin_*.py`), events 25, ticketing 84 and social 21.

## Credits

- Photos in `app/static/photos/`: [Unsplash](https://unsplash.com), free to use under the Unsplash License;
  the list with their sources is in `app/photos.py`, and `scripts/download_photos.py` downloads them again.
- Fonts: Bricolage Grotesque, Figtree and Martian Mono, self-hosted in `app/static/fonts/` under the
  SIL Open Font License 1.1 (licence files in the same folder).
- Bootstrap 5.3.3, loaded from a CDN (MIT License).

## Git workflow

The repository is used to evaluate individual contribution, so:

- Commit from **your own GitHub account**; never commit someone else's code for them.
- Check that `git config user.email` matches the e-mail on your GitHub account.
- Work on a branch named after your module (`auth`, `admin`, `events`, `tickets`, `social`),
  then open a pull request into `main`.
- Commit small and often with clear messages, e.g. `Add ticket purchase transaction`.
- Never commit `.env` (it contains your database password); it is already in `.gitignore`.
- Add your tables to your own section of `sql/schema.sql` and `sql/data.sql`.
