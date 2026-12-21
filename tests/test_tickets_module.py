"""Tests for the ticketing module (orders, tickets; FR-13 … FR-16, NFR-07, NFR-08) — owner: Salih Yiğit Dönmez.

What it checks
  1. The constraints of orders and tickets: CHECKs, foreign keys, UNIQUE codes and the RESTRICT rules.
  2. The ticketing sample data follows the README ID plan and is consistent (no overselling, no sales
     outside the sales period, check-ins only on paid tickets …).
  3. sql/orders_crud.sql runs and leaves the data unchanged; sql/orders_queries.sql returns what the
     design says (Q-T1 … Q-T4).
  4. The Flask routes: buying, my orders, cancelling and check-in, with their rules, login, role and
     CSRF checks.
  5. Simultaneous requests: the last seats are not sold twice, a ticket is checked in only once, and
     a mix of purchases, scans and cancellations gives no errors (NFR-07, NFR-08).

The route tests create their own events relative to NOW() (on sale, check-in open, draft, cancelled,
another organizer's), so the results do not depend on the day the tests are run.

Safety: everything runs in a throw-away database `data_menders_tickets_test` on a local server;
your `data_menders` database is not touched.

Usage (project root, virtual environment active, MySQL running, .env filled in):
    python -m pytest tests/test_tickets_module.py -v
"""
import os
import re
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import mysql.connector  # noqa: E402

from app.config import Config  # noqa: E402  (reads .env)

TEST_DB = "data_menders_tickets_test"
DEMO_PASSWORD = "DemoPass123!"
CODE = re.compile(r"[A-HJ-NP-Z2-9]{12}")
CHECK_FAILED, FK_CHILD, FK_PARENT, DUPLICATE, TOO_LONG = 3819, 1452, 1451, 1062, 1406


# ---------------------------------------------------------------- helpers
def connect(database=None, autocommit=True):
    return mysql.connector.connect(host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
                                   password=Config.DB_PASSWORD, database=database, autocommit=autocommit,
                                   charset="utf8mb4", collation="utf8mb4_unicode_ci")


def statements(sql_text):
    """Split an SQL file into statements (quotes respected, -- comments removed)."""
    parts, current, quote, i = [], [], None, 0
    while i < len(sql_text):
        ch = sql_text[i]
        if not quote and sql_text.startswith("--", i):
            end = sql_text.find("\n", i)
            i = len(sql_text) if end == -1 else end
            continue
        current.append(ch)
        if quote:
            if ch == "\\" and i + 1 < len(sql_text):
                current.append(sql_text[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == ";":
            parts.append("".join(current[:-1]))
            current = []
        i += 1
    parts.append("".join(current))
    return [s.strip() for s in parts if s.strip()]


def sql_file(name):
    with open(os.path.join(ROOT, "sql", name), encoding="utf-8") as f:
        return f.read().replace("data_menders", TEST_DB)


def run_script(cur, name):
    """Run a file; return every result set as a list of {column: value} rows."""
    results = []
    for stmt in statements(sql_file(name)):
        cur.execute(stmt)
        if cur.with_rows:
            cols = [d[0] for d in cur.description]
            results.append([dict(zip(cols, row)) for row in cur.fetchall()])
    return results


def value_of(results, column):
    """The value of a one-row result set that has this column (e.g. 'first_scan')."""
    for rows in results:
        if rows and column in rows[0]:
            return rows[0][column]
    raise KeyError(column)


def q(sql, params=()):
    """Run one statement on the test database (autocommit, so it sees the routes' commits)."""
    conn = connect(TEST_DB)
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        return cur.fetchall() if cur.with_rows else cur.rowcount
    finally:
        conn.close()


def one(sql, params=()):
    return q(sql, params)[0][0]


def error_of(cur, sql, params=()):
    try:
        cur.execute(sql, params)
    except mysql.connector.Error as exc:
        return exc.errno
    return None


def remaining(type_id):
    return one("""SELECT tt.quota - COUNT(o.order_id) FROM ticket_types tt
                  LEFT JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id
                  LEFT JOIN orders o  ON o.order_id = t.order_id AND o.status = 'paid'
                  WHERE tt.ticket_type_id = %s GROUP BY tt.quota""", (type_id,))


def order_count():
    return one("SELECT COUNT(*) FROM orders")


def messages(response):
    """The flash messages shown on a page, as (category, text) pairs."""
    html = response.get_data(as_text=True)
    return [(c, re.sub(r"\s+", " ", m).strip())
            for c, m in re.findall(r'class="alert alert-(\w+)[^"]*"[^>]*>(.*?)<button', html, re.S)]


def text_of(response):
    return " | ".join(m for _, m in messages(response))


# ---------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def db():
    if Config.DB_HOST not in ("localhost", "127.0.0.1", "::1"):
        pytest.skip("Runs only against a local MySQL server.")
    conn = connect()
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS {TEST_DB}")
    for stmt in statements(sql_file("schema.sql")):
        cur.execute(stmt)
    cur.execute(f"USE {TEST_DB}")
    for stmt in statements(sql_file("data.sql")):
        cur.execute(stmt)
    yield conn
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS {TEST_DB}")
    conn.close()


@pytest.fixture
def cur(db):
    """A cursor inside a transaction that is rolled back after the test."""
    conn = connect(TEST_DB, autocommit=False)
    c = conn.cursor()
    yield c
    conn.rollback()
    conn.close()


@pytest.fixture(scope="module")
def app(db):
    from app import create_app

    class TestConfig(Config):
        DB_NAME = TEST_DB
        TESTING = True
        SECRET_KEY = "tickets-tests"

    return create_app(TestConfig)


@pytest.fixture(scope="module")
def fx(db):
    """Test events and ticket types, placed relative to NOW() so the tests work on any day."""
    ids = {}

    def event(key, organizer, start, status="published"):
        cancelled_at = "NOW()" if status == "cancelled" else "NULL"
        q(f"""INSERT INTO events (organizer_id, venue_id, category_id, title, start_time, end_time,
                                  status, created_at, cancelled_at)
              VALUES (%s, 2, 1, %s, NOW() + INTERVAL {start}, NOW() + INTERVAL {start} + INTERVAL 3 HOUR,
                      %s, NOW() - INTERVAL 2 DAY, {cancelled_at})""", (organizer, f"Test {key}", status))
        ids[key] = one("SELECT MAX(event_id) FROM events")

    def ticket_type(key, event_key, name, price, quota, sales_from="NOW() - INTERVAL 1 DAY"):
        q(f"""INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
              SELECT event_id, %s, %s, %s, {sales_from}, start_time FROM events WHERE event_id = %s""",
          (name, price, quota, ids[event_key]))
        ids[key] = one("SELECT MAX(ticket_type_id) FROM ticket_types")

    event("SALE", 9, "10 DAY")                    # organizer 9, on sale
    ticket_type("STD", "SALE", "Standard", 100, 30)
    ticket_type("STU", "SALE", "Student", 50, 5)
    ticket_type("FREE", "SALE", "Free entry", 0, 20)
    ticket_type("LATER", "SALE", "Late release", 80, 10, "NOW() + INTERVAL 2 DAY")
    ticket_type("RACE", "SALE", "Last seats", 40, 4)
    event("OTHER", 10, "12 DAY")                  # another organizer's event
    ticket_type("OTHER_T", "OTHER", "General", 60, 50)
    event("DOOR", 9, "1 HOUR")                    # starts in 1 hour: check-in is open
    ticket_type("DOOR_T", "DOOR", "General", 75, 50)
    event("DRAFT", 9, "10 DAY", "draft")
    ticket_type("DRAFT_T", "DRAFT", "General", 10, 10)
    event("CANCELLED", 9, "10 DAY", "cancelled")
    ticket_type("CANC_T", "CANCELLED", "General", 10, 10)
    return ids


_EMAILS = {}


def login(app, uid):
    if uid not in _EMAILS:
        _EMAILS[uid] = one("SELECT email FROM users WHERE user_id = %s", (uid,))
    client = app.test_client()
    r = client.post("/auth/login", data={"email": _EMAILS[uid], "password": DEMO_PASSWORD})
    assert r.status_code == 302, f"demo login of user {uid} failed"
    return client


def csrf(client, path):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def page_fields(client, event_id):
    """The hidden fields of the buy page: after_order ("0" when the page is not shown) and the
    price_<id> fields (the prices the buyer sees)."""
    html = client.get(f"/tickets/buy/{event_id}").get_data(as_text=True)
    found = re.search(r'name="after_order" value="(\d+)"', html)
    prices = dict(re.findall(r'name="(price_\d+)" value="([^"]*)"', html))
    return (found.group(1) if found else "0"), prices


def form_marker(client, event_id):
    return page_fields(client, event_id)[0]


def buy_types(client, event_id, token, items, payment="credit_card", marker=None, prices=None):
    """items: {ticket_type_id: quantity as text}. Like a browser, it opens the buy page first
    (for its hidden fields). A given marker is sent instead of the page's, e.g. to send the same
    form twice; given prices ({ticket_type_id: text}) replace the ones on the page."""
    page_marker, data = page_fields(client, event_id)
    data.update({f"price_{k}": v for k, v in (prices or {}).items()})
    data.update({f"qty_{k}": v for k, v in items.items()})
    data.update(csrf_token=token, payment_method=payment, after_order=page_marker if marker is None else marker)
    return client.post(f"/tickets/buy/{event_id}", data=data, follow_redirects=True)


def last_order(uid):
    return one("SELECT MAX(order_id) FROM orders WHERE user_id = %s", (uid,))


def scan(client, event_id, token, code):
    return client.post(f"/tickets/checkin/{event_id}", data={"csrf_token": token, "code": code},
                       follow_redirects=True)


# ================================================================ 1. constraints
def test_orders_constraints(cur):
    ins = "INSERT INTO orders (user_id, payment_method, status, created_at, cancelled_at) VALUES (%s, %s, %s, %s, %s)"
    t = "2026-11-01 10:00:00"
    assert error_of(cur, ins, (2, "cash", "paid", t, None)) == CHECK_FAILED, "unknown payment method"
    assert error_of(cur, ins, (2, "credit_card", "refunded", t, None)) == CHECK_FAILED, "unknown status"
    assert error_of(cur, ins, (2, "credit_card", "paid", t, t)) == CHECK_FAILED, "paid with a cancel time"
    assert error_of(cur, ins, (2, "credit_card", "cancelled", t, None)) == CHECK_FAILED, "cancelled without time"
    assert error_of(cur, ins, (2, "credit_card", "cancelled", t, "2026-10-31 10:00:00")) == CHECK_FAILED, \
        "cancelled before it was placed"
    assert error_of(cur, ins, (99999, "credit_card", "paid", t, None)) == FK_CHILD, "unknown user"
    assert error_of(cur, ins, (2, "credit_card", "cancelled", t, "2026-11-02 10:00:00")) is None, "valid cancel"
    assert error_of(cur, "INSERT INTO orders (user_id, payment_method) VALUES (2, NULL)") == 1048, "NOT NULL"


@pytest.mark.parametrize("code, reason", [
    ("abcdefghjkmn", "lower case"),
    ("ABCDEFGHJKMO", "letter O"),
    ("ABCDEFGHJKMI", "letter I"),
    ("ABCDEFGHJKM0", "digit 0"),
    ("ABCDEFGHJKM1", "digit 1"),
    ("ABCDEFGHJKM", "11 characters"),
    ("ABCD-FGHJKMN", "a dash"),
])
def test_ticket_code_format(cur, code, reason):
    sql = "INSERT INTO tickets (order_id, ticket_type_id, ticket_code) VALUES (1, 19, %s)"
    assert error_of(cur, sql, (code,)) == CHECK_FAILED, reason


def test_tickets_constraints(cur):
    sql = "INSERT INTO tickets (order_id, ticket_type_id, ticket_code) VALUES (%s, %s, %s)"
    assert error_of(cur, sql, (1, 19, "ABCDEFGHJKMNP")) == TOO_LONG, "13 characters"
    assert error_of(cur, sql, (1, 19, "NZXNAJ5UHMKE")) == DUPLICATE, "a code is unique"
    assert error_of(cur, sql, (99999, 19, "TESTKEYS2345")) == FK_CHILD, "unknown order"
    assert error_of(cur, sql, (1, 99999, "TESTKEYS2346")) == FK_CHILD, "unknown ticket type"
    assert error_of(cur, sql, (1, 19, "TESTKEYS2347")) is None, "a valid ticket"


def test_history_cannot_be_deleted(cur):
    """RESTRICT: orders are cancelled, never deleted, so sales and check-in history stay."""
    assert error_of(cur, "DELETE FROM orders WHERE order_id = 1") == FK_PARENT, "order with tickets"
    assert error_of(cur, "DELETE FROM users WHERE user_id = 2") == FK_PARENT, "user with orders"
    assert error_of(cur, "DELETE FROM ticket_types WHERE ticket_type_id = 21") == FK_PARENT, "sold ticket type"
    assert error_of(cur, "DELETE FROM events WHERE event_id = 11") == FK_PARENT, "event with sold tickets"
    cur.execute("SELECT COUNT(*) FROM tickets WHERE order_id = 1")
    assert cur.fetchone()[0] == 2


# ================================================================ 2. sample data
SEED = "o.order_id <= 40"       # the sample rows of data.sql (route tests add more later)
DATA_RULES = {
    "order ids 1-40 and ticket ids 1-80":
        "SELECT (SELECT COUNT(*) FROM orders WHERE order_id <= 40) <> 40"
        " OR (SELECT COUNT(*) FROM tickets WHERE ticket_id <= 80) <> 80",
    "buyers are users 2 and 11-40":
        f"SELECT COUNT(*) FROM orders o WHERE {SEED} AND o.user_id <> 2 AND o.user_id NOT BETWEEN 11 AND 40",
    "buyers are active attendees":
        f"SELECT COUNT(*) FROM orders o JOIN users u ON u.user_id = o.user_id WHERE {SEED}"
        " AND (u.is_active = FALSE OR u.deleted_at IS NOT NULL OR u.role <> 'attendee')",
    "order after the buyer signed up":
        f"SELECT COUNT(*) FROM orders o JOIN users u ON u.user_id = o.user_id WHERE {SEED} AND o.created_at <= u.created_at",
    "no order in the future":
        f"SELECT COUNT(*) FROM orders o WHERE {SEED} AND (o.created_at > NOW() OR o.cancelled_at > NOW())",
    "every order has tickets":
        f"SELECT COUNT(*) FROM orders o WHERE {SEED} AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.order_id = o.order_id)",
    "one event per order":
        f"SELECT COUNT(*) FROM (SELECT t.order_id FROM tickets t JOIN orders o ON o.order_id = t.order_id"
        f" JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id WHERE {SEED}"
        " GROUP BY t.order_id HAVING COUNT(DISTINCT tt.event_id) > 1) x",
    "only published events":
        f"SELECT COUNT(*) FROM tickets t JOIN orders o ON o.order_id = t.order_id"
        f" JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id JOIN events e ON e.event_id = tt.event_id"
        f" WHERE {SEED} AND e.status <> 'published'",
    "bought inside the sales period":
        f"SELECT COUNT(*) FROM tickets t JOIN orders o ON o.order_id = t.order_id"
        f" JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id"
        f" WHERE {SEED} AND (o.created_at < tt.sales_start OR o.created_at > tt.sales_end)",
    "bought before the event, after it was created":
        f"SELECT COUNT(*) FROM tickets t JOIN orders o ON o.order_id = t.order_id"
        f" JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id JOIN events e ON e.event_id = tt.event_id"
        f" WHERE {SEED} AND (o.created_at >= e.start_time OR o.created_at <= e.created_at)",
    "cancelled before the event started":
        f"SELECT COUNT(*) FROM orders o JOIN tickets t ON t.order_id = o.order_id"
        f" JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id JOIN events e ON e.event_id = tt.event_id"
        f" WHERE {SEED} AND o.status = 'cancelled' AND o.cancelled_at >= e.start_time",
    "paid tickets never exceed the quota":
        "SELECT COUNT(*) FROM (SELECT tt.ticket_type_id FROM ticket_types tt"
        " JOIN tickets t ON t.ticket_type_id = tt.ticket_type_id"
        " JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'"
        " GROUP BY tt.ticket_type_id, tt.quota HAVING COUNT(*) > tt.quota) x",
    "at most 10 paid tickets per person for an event":
        "SELECT COUNT(*) FROM (SELECT o.user_id, tt.event_id FROM orders o"
        " JOIN tickets t ON t.order_id = o.order_id AND o.status = 'paid'"
        " JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id"
        " GROUP BY o.user_id, tt.event_id HAVING COUNT(*) > 10) x",
    "check-in only on paid tickets":
        "SELECT COUNT(*) FROM tickets t JOIN orders o ON o.order_id = t.order_id"
        " WHERE t.checked_in_at IS NOT NULL AND o.status <> 'paid'",
    "check-in after the purchase, in the check-in window":
        f"SELECT COUNT(*) FROM tickets t JOIN orders o ON o.order_id = t.order_id"
        f" JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id JOIN events e ON e.event_id = tt.event_id"
        f" WHERE {SEED} AND t.checked_in_at IS NOT NULL AND (t.checked_in_at <= o.created_at"
        " OR t.checked_in_at NOT BETWEEN e.start_time - INTERVAL 3 HOUR AND e.end_time)",
}


@pytest.mark.parametrize("rule", list(DATA_RULES))
def test_sample_data_rule(cur, rule):
    cur.execute(DATA_RULES[rule])
    assert cur.fetchone()[0] == 0, rule


# ---------------------------------------------------------------- 2b. bulk data (generated files)
BULK_DB = "data_menders_tickets_bulk_test"
BULK_FILES = ("data.sql", "generated_users_data.sql", "generated_venues_data.sql",
              "generated_events_data.sql", "generated_orders_data.sql")
BULK = "o.order_id > 40"        # the rows of sql/generated_orders_data.sql
# The same rules as for the sample data, on the bulk rows (the first three are about the small ID plan).
BULK_RULES = {name: sql.replace(SEED, BULK) for name, sql in list(DATA_RULES.items())[3:]}
BULK_RULES.update({
    "buyers are active generated users, not the event's organizer":
        f"SELECT COUNT(*) FROM orders o JOIN users u ON u.user_id = o.user_id"
        f" JOIN tickets t ON t.order_id = o.order_id JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id"
        f" JOIN events e ON e.event_id = tt.event_id WHERE {BULK} AND (u.user_id < 41 OR u.is_active = FALSE"
        " OR u.deleted_at IS NOT NULL OR u.role = 'admin' OR e.organizer_id = u.user_id)",
    "'free' exactly when the order total is 0":
        f"SELECT COUNT(*) FROM (SELECT o.order_id, o.payment_method, SUM(tt.price) AS total FROM orders o"
        f" JOIN tickets t ON t.order_id = o.order_id JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id"
        f" WHERE {BULK} GROUP BY o.order_id, o.payment_method HAVING (o.payment_method = 'free') <> (total = 0)) x",
    "1 to 4 tickets per order":
        f"SELECT COUNT(*) FROM (SELECT o.order_id FROM orders o JOIN tickets t ON t.order_id = o.order_id"
        f" WHERE {BULK} GROUP BY o.order_id HAVING COUNT(*) NOT BETWEEN 1 AND 4) x",
    "only the generated events":
        f"SELECT COUNT(*) FROM orders o JOIN tickets t ON t.order_id = o.order_id"
        f" JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id WHERE {BULK} AND tt.event_id < 31",
})


def _load_file(cur, name):
    """Run a big generated file statement by statement (its statements end with ';' at a line end)."""
    with open(os.path.join(ROOT, "sql", name), encoding="utf-8") as f:
        text = f.read().replace("data_menders", BULK_DB)
    for stmt in re.split(r";\s*\n", text):
        stmt = "\n".join(line for line in stmt.splitlines() if not line.lstrip().startswith("--")).strip()
        if stmt:
            cur.execute(stmt)
            if cur.with_rows:           # ANALYZE TABLE returns a result
                cur.fetchall()


@pytest.fixture(scope="module")
def bulk(db):
    if not os.path.exists(os.path.join(ROOT, "sql", "generated_orders_data.sql")):
        pytest.skip("sql/generated_orders_data.sql is not generated.")
    conn = connect()
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS {BULK_DB}")
    for stmt in statements(sql_file("schema.sql").replace(TEST_DB, BULK_DB)):
        cur.execute(stmt)
    cur.execute(f"USE {BULK_DB}")
    for stmt in statements(sql_file("data.sql").replace(TEST_DB, BULK_DB)):
        cur.execute(stmt)
    for name in BULK_FILES[1:]:
        _load_file(cur, name)
    yield cur
    cur.execute(f"DROP DATABASE IF EXISTS {BULK_DB}")
    conn.close()


@pytest.mark.parametrize("rule", list(BULK_RULES))
def test_bulk_data_rule(bulk, rule):
    bulk.execute(BULK_RULES[rule])
    assert bulk.fetchone()[0] == 0, rule


def test_bulk_data_volume(bulk):
    """The Milestone 2 plan: ~35,000 orders, ~100,000 tickets, ~7 % cancelled, ~85 % of past tickets used."""
    bulk.execute(f"""SELECT COUNT(*), SUM(o.status = 'cancelled') FROM orders o WHERE {BULK}""")
    orders, cancelled = bulk.fetchone()
    bulk.execute(f"""SELECT COUNT(*),
                            SUM(o.status = 'paid' AND e.start_time < '2026-12-09 18:00'),
                            SUM(t.checked_in_at IS NOT NULL)
                     FROM tickets t JOIN orders o ON o.order_id = t.order_id
                     JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                     JOIN events e ON e.event_id = tt.event_id WHERE {BULK}""")
    tickets, past_paid, checked_in = bulk.fetchone()
    assert orders == 35000 and 95000 <= tickets <= 105000, (orders, tickets)
    assert 0.05 <= cancelled / orders <= 0.09, cancelled
    assert 0.80 <= checked_in / past_paid <= 0.90, (checked_in, past_paid)


def test_bulk_pages_open_under_one_second(bulk):
    """NFR-05 right after loading the bulk files, for the busiest user, event and organizers."""
    from app import create_app

    class BulkConfig(Config):
        DB_NAME = BULK_DB
        TESTING = True
        SECRET_KEY = "tickets-tests"

    def first(sql):
        bulk.execute(sql + " ORDER BY COUNT(*) DESC LIMIT 1")
        return bulk.fetchone()

    sold = (" FROM tickets t JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id"
            " JOIN events e ON e.event_id = tt.event_id WHERE e.status = 'published'")
    buyer = first("SELECT user_id FROM orders GROUP BY user_id")[0]
    most_events = first("SELECT organizer_id FROM events WHERE status = 'published' GROUP BY organizer_id")[0]
    most_tickets = first("SELECT e.organizer_id" + sold + " GROUP BY e.organizer_id")[0]
    event_id, owner = first("SELECT e.event_id, e.organizer_id" + sold + " GROUP BY e.event_id, e.organizer_id")
    on_sale = first("SELECT e.event_id" + sold + " AND e.start_time > NOW() GROUP BY e.event_id")[0]

    app = create_app(BulkConfig)
    slow = []
    for uid, path in ((buyer, "/tickets/"), (2, f"/tickets/buy/{on_sale}"),
                      (most_events, "/tickets/checkin"), (most_tickets, "/tickets/checkin"),
                      (owner, f"/tickets/checkin/{event_id}")):
        bulk.execute("SELECT email FROM users WHERE user_id = %s", (uid,))
        client = app.test_client()
        client.post("/auth/login", data={"email": bulk.fetchone()[0], "password": DEMO_PASSWORD})
        start = time.perf_counter()
        status = client.get(path).status_code
        seconds = time.perf_counter() - start
        assert status == 200, (uid, path)
        if seconds >= 1:
            slow.append(f"user {uid} {path}: {seconds:.1f} s")
    assert not slow, slow


def test_sample_data_shape(cur):
    cur.execute("SELECT status, COUNT(*) FROM orders WHERE order_id <= 40 GROUP BY status")
    assert dict(cur.fetchall()) == {"paid": 35, "cancelled": 5}
    cur.execute("SELECT COUNT(*), COUNT(checked_in_at) FROM tickets t JOIN ticket_types tt "
                "ON tt.ticket_type_id = t.ticket_type_id JOIN orders o ON o.order_id = t.order_id "
                "WHERE tt.event_id = 10 AND o.status = 'paid'")
    assert cur.fetchone() == (18, 13), "event 10 (past): 18 valid tickets, 13 checked in"
    cur.execute("SELECT COUNT(*) FROM tickets WHERE ticket_id <= 80 AND REGEXP_LIKE(ticket_code, '^[A-HJ-NP-Z2-9]{12}$', 'c')")
    assert cur.fetchone()[0] == 80


# ================================================================ 3. SQL files
def test_crud_script_runs_and_leaves_data_unchanged(db):
    conn = connect(TEST_DB)
    cur = conn.cursor()
    cur.execute("CHECKSUM TABLE orders, tickets")
    before = cur.fetchall()
    results = run_script(cur, "orders_crud.sql")
    cur.execute("CHECKSUM TABLE orders, tickets")
    after = cur.fetchall()
    conn.close()
    assert before == after, "orders_crud.sql must delete its demo rows"
    assert value_of(results, "orders_left") == 0 and value_of(results, "tickets_left") == 0
    if value_of(results, "ticket_type_id") is not None:       # a ticket type was on sale today
        assert value_of(results, "cancelled_rows") == 1
        assert value_of(results, "mixed_event_order_refused") == 1
        assert value_of(results, "own_event_order_refused") == 1
        assert value_of(results, "scan_before_check_in_opens") == 0
        assert value_of(results, "scan_by_other_organizer") == 0
        assert value_of(results, "first_scan") == 1
        assert value_of(results, "second_scan") == 0
        assert value_of(results, "cancel_after_check_in") == 0


def test_queries_file(db):
    conn = connect(TEST_DB)
    cur = conn.cursor()
    q_t1, q_t2, q_t3, q_t4 = run_script(cur, "orders_queries.sql")

    rows = {r["event_id"]: r for r in q_t1}                           # organizer 4
    assert (rows[10]["orders"], rows[10]["cancelled_orders"]) == (10, 1)
    assert float(rows[10]["cancel_rate_pct"]) == 10.0 and float(rows[10]["refunded_amount"]) == 300.0
    assert (rows[14]["orders"], rows[14]["cancelled_orders"]) == (4, 0)
    assert all(r["orders"] == 0 for r in q_t1 if r["event_id"] not in (10, 14))

    totals = {r["order_id"]: float(r["total_amount"]) for r in q_t2}  # user 11
    assert totals[2] == 590.0 and totals[11] == 700.0
    cur.execute("SELECT COUNT(*) FROM orders WHERE user_id = 11")
    assert len(q_t2) == cur.fetchone()[0]

    assert len(q_t3) == 18 and sum(r["checked_in_at"] is not None for r in q_t3) == 13

    conn.close()
    assert [(r["event_id"], r["ticket_type"]) for r in q_t4] == [(11, "VIP")]   # organizer 9


# ================================================================ 4. routes
def test_guests_are_sent_to_login(app, fx):
    guest = app.test_client()
    for path in ("/tickets/", f"/tickets/buy/{fx['SALE']}", "/tickets/orders/1", "/tickets/checkin"):
        r = guest.get(path)
        assert r.status_code == 302 and "/auth/login" in r.headers["Location"], path


def test_my_orders_and_order_detail(app):
    c = login(app, 2)
    page = c.get("/tickets/").get_data(as_text=True)
    assert "Winter Rock Night" in page and "Late Night Laughs" in page
    assert "NZXNAJ5UHMKE" in c.get("/tickets/orders/1").get_data(as_text=True)
    assert c.get("/tickets/orders/2").status_code == 404, "another user's order is hidden"
    assert c.get("/tickets/orders/999999").status_code == 404


def test_buy_page(app, fx):
    c = login(app, 2)
    page = c.get(f"/tickets/buy/{fx['SALE']}").get_data(as_text=True)
    for key in ("STD", "STU", "FREE", "RACE"):
        assert f'name="qty_{fx[key]}"' in page, key
    assert f'name="qty_{fx["LATER"]}"' not in page, "sales of this type have not started"
    assert c.get(f"/tickets/buy/{fx['DRAFT']}").status_code == 404, "drafts are not public"
    assert c.get("/tickets/buy/999999").status_code == 404


def test_post_without_csrf_token_is_refused(app, fx):
    c = login(app, 2)
    n = order_count()
    r = c.post(f"/tickets/buy/{fx['SALE']}", data={f"qty_{fx['STD']}": "1", "payment_method": "credit_card"})
    assert r.status_code == 403 and order_count() == n


def test_buy_two_ticket_types_in_one_order(app, fx):
    c = login(app, 2)
    token = csrf(c, f"/tickets/buy/{fx['SALE']}")
    std, stu = remaining(fx["STD"]), remaining(fx["STU"])

    # The organizer changes the price while the buyer has the page open: nothing is booked.
    seen = {k[6:]: v for k, v in page_fields(c, fx["SALE"])[1].items()}
    n = order_count()
    q("UPDATE ticket_types SET price = 120 WHERE ticket_type_id = %s", (fx["STD"],))
    try:
        r = buy_types(c, fx["SALE"], token, {fx["STD"]: "2", fx["STU"]: "1"}, prices=seen)
        assert "the price changed from ₺100.00 to ₺120.00" in text_of(r) and order_count() == n
        assert 'name="price_%d" value="120.00"' % fx["STD"] in r.get_data(as_text=True), "the page shows the new price"
    finally:
        q("UPDATE ticket_types SET price = 100 WHERE ticket_type_id = %s", (fx["STD"],))
    assert "out of date" in text_of(c.post(f"/tickets/buy/{fx['SALE']}", follow_redirects=True, data={
        "csrf_token": token, "after_order": form_marker(c, fx["SALE"]), f"qty_{fx['STD']}": "1",
        "payment_method": "credit_card"})), "a form without the price fields is refused"
    assert order_count() == n

    r = buy_types(c, fx["SALE"], token, {fx["STD"]: "2", fx["STU"]: "1"})
    assert "Your tickets are booked" in text_of(r)
    order_id = last_order(2)
    tickets = q("SELECT ticket_code, ticket_type_id FROM tickets WHERE order_id = %s", (order_id,))
    assert sorted(t for _, t in tickets) == sorted([fx["STD"], fx["STD"], fx["STU"]])
    assert all(CODE.fullmatch(code) for code, _ in tickets) and len({c for c, _ in tickets}) == 3
    assert q("SELECT payment_method, status FROM orders WHERE order_id = %s", (order_id,))[0] == ("credit_card", "paid")
    assert (remaining(fx["STD"]), remaining(fx["STU"])) == (std - 2, stu - 1)
    for code, _ in tickets:
        assert code in r.get_data(as_text=True), "the order page shows the codes"


def test_free_tickets_are_stored_as_free(app, fx):
    c = login(app, 2)
    r = buy_types(c, fx["SALE"], csrf(c, f"/tickets/buy/{fx['SALE']}"), {fx["FREE"]: "2"}, payment="credit_card")
    assert "Your tickets are booked" in text_of(r)
    assert one("SELECT payment_method FROM orders WHERE order_id = %s", (last_order(2),)) == "free"


@pytest.mark.parametrize("items, payment, expected", [
    ({"STD": "1", "OTHER_T": "1"}, "credit_card", "must be for this event"),
    ({"OTHER_T": "1"}, "credit_card", "must be for this event"),
    ({"DRAFT_T": "1"}, "credit_card", "must be for this event"),
    ({999999: "1"}, "credit_card", "must be for this event"),
    ({"STD": "6", "STU": "5"}, "credit_card", "at most 10"),
    ({"STD": "0"}, "credit_card", "at least one"),
    ({}, "credit_card", "at least one"),
    ({"STD": "-1"}, "credit_card", "whole number"),
    ({"STD": "abc"}, "credit_card", "whole number"),
    ({"STD": "1.5"}, "credit_card", "whole number"),
    ({"STD": "١"}, "credit_card", "whole number"),             # a non-ASCII digit
    ({"STU": "6"}, "credit_card", "seat(s) left"),
    ({"LATER": "1"}, "credit_card", "not on sale"),
    ({"STD": "1"}, "free", "payment method"),
    ({"STD": "1"}, "", "payment method"),
    ({"STD": "1"}, "cash", "payment method"),
])
def test_invalid_purchases_are_refused(app, fx, items, payment, expected):
    c = login(app, 2)
    token = csrf(c, f"/tickets/buy/{fx['SALE']}")
    n = order_count()
    r = buy_types(c, fx["SALE"], token, {fx.get(k, k): v for k, v in items.items()}, payment)
    assert r.status_code == 200 and order_count() == n
    assert expected in text_of(r), text_of(r)


def test_who_can_buy(app, fx):
    own = login(app, 9)                                   # organizer of SALE
    page = own.get(f"/tickets/buy/{fx['SALE']}").get_data(as_text=True)
    assert "You organize this event" in page and "Buy tickets</button>" not in page
    n = order_count()
    r = buy_types(own, fx["SALE"], csrf(own, f"/tickets/buy/{fx['SALE']}"), {fx["STD"]: "1"})
    assert order_count() == n and "You organize this event" in text_of(r)

    for uid in (10, 1):                                   # another organizer and an admin
        c = login(app, uid)
        r = buy_types(c, fx["SALE"], csrf(c, f"/tickets/buy/{fx['SALE']}"), {fx["STD"]: "1"})
        assert "Your tickets are booked" in text_of(r), uid


def test_a_buy_form_books_only_once(app, fx):
    c = login(app, 23)
    token, marker = csrf(c, f"/tickets/buy/{fx['SALE']}"), form_marker(c, fx["SALE"])
    n = order_count()
    first = buy_types(c, fx["SALE"], token, {fx["STD"]: "1"}, marker=marker)
    again = buy_types(c, fx["SALE"], token, {fx["STD"]: "1"}, marker=marker)          # the same form sent again
    assert "Your tickets are booked" in text_of(first)
    assert "already placed" in text_of(again) and order_count() == n + 1
    assert again.request.path == f"/tickets/orders/{last_order(23)}", "shows the order of the first send"
    assert "Your tickets are booked" in text_of(buy_types(c, fx["SALE"], token, {fx["STD"]: "1"})), \
        "the page opened again can buy more"
    r = c.post(f"/tickets/buy/{fx['SALE']}", data={"csrf_token": token, f"qty_{fx['STD']}": "1",
                                                    "payment_method": "credit_card"}, follow_redirects=True)
    assert "out of date" in text_of(r) and order_count() == n + 2, "a form without the field is refused"


def test_one_person_has_at_most_10_tickets_for_an_event(app, fx):
    c = login(app, 25)
    token = csrf(c, f"/tickets/buy/{fx['SALE']}")
    assert "Your tickets are booked" in text_of(buy_types(c, fx["SALE"], token, {fx["STD"]: "4", fx["FREE"]: "3"}))
    n = order_count()
    r = buy_types(c, fx["SALE"], token, {fx["STD"]: "4"})
    assert "at most 10 tickets for an event" in text_of(r) and "buy 3 more" in text_of(r) and order_count() == n
    assert "You already have 7 tickets for this event" in c.get(f"/tickets/buy/{fx['SALE']}").get_data(as_text=True)
    assert "Your tickets are booked" in text_of(buy_types(c, fx["SALE"], token, {fx["FREE"]: "3"}))

    page = c.get(f"/tickets/buy/{fx['SALE']}").get_data(as_text=True)
    assert "the most one person can have" in page and "Buy tickets</button>" not in page
    assert "at most 10" in text_of(buy_types(c, fx["SALE"], token, {fx["FREE"]: "1"}))
    c.post(f"/tickets/orders/{last_order(25)}/cancel", data={"csrf_token": token})
    assert "Your tickets are booked" in text_of(buy_types(c, fx["SALE"], token, {fx["FREE"]: "1"})), \
        "a cancelled order does not count"
    assert "Your tickets are booked" in text_of(buy_types(c, fx["OTHER"], token, {fx["OTHER_T"]: "5"})), \
        "the limit is per event"


def test_events_that_cannot_be_bought(app, fx):
    c = login(app, 2)
    token = csrf(c, f"/tickets/buy/{fx['SALE']}")
    n = order_count()
    assert "already started" in text_of(buy_types(c, 10, token, {19: "1"}))           # past sample event
    assert "was cancelled" in text_of(buy_types(c, fx["CANCELLED"], token, {fx["CANC_T"]: "1"}))
    assert buy_types(c, fx["DRAFT"], token, {fx["DRAFT_T"]: "1"}).status_code == 404
    q("UPDATE users SET is_active = FALSE WHERE user_id = 10")                         # organizer suspended
    try:
        r = buy_types(c, fx["OTHER"], token, {fx["OTHER_T"]: "1"})
        assert "organizer is not active" in text_of(r)
    finally:
        q("UPDATE users SET is_active = TRUE WHERE user_id = 10")
    assert order_count() == n


def test_cancel_rules(app, fx):
    c = login(app, 2)
    token = csrf(c, f"/tickets/buy/{fx['SALE']}")
    before = remaining(fx["STD"])
    buy_types(c, fx["SALE"], token, {fx["STD"]: "2"})
    order_id = last_order(2)
    assert remaining(fx["STD"]) == before - 2

    other = login(app, 11)
    r = other.post(f"/tickets/orders/{order_id}/cancel", data={"csrf_token": csrf(other, f"/tickets/buy/{fx['SALE']}")})
    assert r.status_code == 404, "nobody can cancel someone else's order"

    r = c.post(f"/tickets/orders/{order_id}/cancel", data={"csrf_token": token}, follow_redirects=True)
    assert "was cancelled" in text_of(r)
    assert q("SELECT status, cancelled_at IS NOT NULL FROM orders WHERE order_id = %s", (order_id,))[0] == ("cancelled", 1)
    assert remaining(fx["STD"]) == before, "the seats are free again"
    assert one("SELECT COUNT(*) FROM tickets WHERE order_id = %s", (order_id,)) == 2, "tickets are kept"

    r = c.post(f"/tickets/orders/{order_id}/cancel", data={"csrf_token": token}, follow_redirects=True)
    assert "already cancelled" in text_of(r)
    r = c.post("/tickets/orders/1/cancel", data={"csrf_token": token}, follow_redirects=True)   # event 10 is over
    assert "cannot be cancelled" in text_of(r) or "can no longer be cancelled" in text_of(r)
    assert one("SELECT status FROM orders WHERE order_id = 1") == "paid"


def test_checkin_access(app, fx):
    assert login(app, 2).get("/tickets/checkin").status_code == 403, "attendee"
    assert login(app, 1).get(f"/tickets/checkin/{fx['DOOR']}").status_code == 403, "admin"
    other = login(app, 10)
    assert other.get(f"/tickets/checkin/{fx['DOOR']}").status_code == 403, "another organizer"
    own = login(app, 9)
    assert own.get("/tickets/checkin").status_code == 200
    assert own.get(f"/tickets/checkin/{fx['DOOR']}").status_code == 200
    assert own.get("/tickets/checkin/999999").status_code == 404


def test_checkin_rules(app, fx):
    buyer = login(app, 2)
    token = csrf(buyer, f"/tickets/buy/{fx['DOOR']}")
    buy_types(buyer, fx["DOOR"], token, {fx["DOOR_T"]: "3"})
    order_a = last_order(2)
    codes = [r[0] for r in q("SELECT ticket_code FROM tickets WHERE order_id = %s ORDER BY ticket_id", (order_a,))]
    second = login(app, 12)
    buy_types(second, fx["DOOR"], csrf(second, f"/tickets/buy/{fx['DOOR']}"), {fx["DOOR_T"]: "1"})
    order_b = last_order(12)
    cancelled_code = one("SELECT ticket_code FROM tickets WHERE order_id = %s", (order_b,))
    second.post(f"/tickets/orders/{order_b}/cancel", data={"csrf_token": csrf(second, f"/tickets/buy/{fx['DOOR']}")})
    buy_types(buyer, fx["SALE"], token, {fx["STD"]: "1"})
    sale_code = one("SELECT ticket_code FROM tickets WHERE order_id = %s", (last_order(2),))

    other = login(app, 10)
    r = other.post(f"/tickets/checkin/{fx['DOOR']}",
                   data={"csrf_token": csrf(other, f"/tickets/buy/{fx['SALE']}"), "code": codes[0]})
    assert r.status_code == 403
    assert one("SELECT checked_in_at FROM tickets WHERE ticket_code = %s", (codes[0],)) is None

    org = login(app, 9)
    tok = csrf(org, f"/tickets/checkin/{fx['DOOR']}")
    typed = " " + codes[0][:6].lower() + " " + codes[0][6:].lower() + " "            # spaces, lower case
    assert "checked in" in text_of(scan(org, fx["DOOR"], tok, typed))
    assert one("SELECT checked_in_at IS NOT NULL FROM tickets WHERE ticket_code = %s", (codes[0],)) == 1
    assert "already used" in text_of(scan(org, fx["DOOR"], tok, codes[0]))
    assert "was cancelled" in text_of(scan(org, fx["DOOR"], tok, cancelled_code))
    assert "unknown code" in text_of(scan(org, fx["DOOR"], tok, sale_code)), "same organizer, other event"
    assert "unknown code" in text_of(scan(org, fx["DOOR"], tok, "NZXNAJ5UHMKE")), "another organizer's event"
    assert "not a ticket code" in text_of(scan(org, fx["DOOR"], tok, "hello"))
    assert "check-in is open from" in text_of(scan(org, fx["SALE"], tok, sale_code)), "event in 10 days"
    assert one("SELECT checked_in_at FROM tickets WHERE ticket_code = %s", (sale_code,)) is None

    r = buyer.post(f"/tickets/orders/{order_a}/cancel", data={"csrf_token": token}, follow_redirects=True)
    assert "already used" in text_of(r)
    assert one("SELECT status FROM orders WHERE order_id = %s", (order_a,)) == "paid"

    page = org.get(f"/tickets/checkin/{fx['DOOR']}").get_data(as_text=True)
    assert codes[1] not in page and codes[1][-4:] in page, "codes are masked in the attendee list"
    assert "1 / 3" in page, "1 of the 3 valid tickets is in"


def test_checkin_list_shows_open_events_first(app, fx):
    """Open for check-in now, then upcoming (nearest first), then ended (latest first)."""
    for title, start in (("Order far", "30 DAY"), ("Order near", "5 DAY"),
                         ("Order long ago", "-9 DAY"), ("Order just ended", "-1 DAY")):
        q(f"""INSERT INTO events (organizer_id, venue_id, category_id, title, start_time, end_time, status, created_at)
              VALUES (10, 2, 1, %s, NOW() + INTERVAL {start}, NOW() + INTERVAL {start} + INTERVAL 1 HOUR,
                      'published', NOW() - INTERVAL 20 DAY)""", (title,))
    q("""INSERT INTO events (organizer_id, venue_id, category_id, title, start_time, end_time, status, created_at)
         VALUES (10, 2, 1, 'Order open', NOW() + INTERVAL 1 HOUR, NOW() + INTERVAL 2 HOUR, 'published',
                 NOW() - INTERVAL 20 DAY)""")
    page = login(app, 10).get("/tickets/checkin").get_data(as_text=True)
    expected = ["Open now", "Order open", "Upcoming", "Order near", "Order far",
                "Ended", "Order just ended", "Order long ago"]
    places = [page.find(f">{text}<") for text in expected]
    assert -1 not in places, dict(zip(expected, places))
    assert places == sorted(places), dict(zip(expected, places))


def test_cancellation_rates_for_organizer(app):
    page = login(app, 4).get("/tickets/checkin").get_data(as_text=True)
    assert "Cancellations" in page and "10.0 %" in page and "₺300.00" in page


def test_sold_out_types_for_organizer(app):
    """Q-T4 on the organizer's page: only their own, upcoming, published events with no seat left."""
    def event(title, organizer, start, status="published", sold=2, order_status="paid"):
        q(f"""INSERT INTO events (organizer_id, venue_id, category_id, title, start_time, end_time,
                                  status, created_at, cancelled_at)
              VALUES (%s, 2, 1, %s, NOW() + INTERVAL {start}, NOW() + INTERVAL {start} + INTERVAL 1 HOUR,
                      %s, NOW() - INTERVAL 20 DAY, IF(%s = 'cancelled', NOW(), NULL))""",
          (organizer, title, status, status))
        event_id = one("SELECT MAX(event_id) FROM events")
        q("""INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
             SELECT event_id, 'Balcony', 40, 2, created_at, start_time FROM events WHERE event_id = %s""", (event_id,))
        type_id = one("SELECT MAX(ticket_type_id) FROM ticket_types")
        q("""INSERT INTO orders (user_id, payment_method, status, created_at, cancelled_at)
             VALUES (2, 'credit_card', %s, NOW() - INTERVAL 15 DAY, IF(%s = 'cancelled', NOW(), NULL))""",
          (order_status, order_status))
        order_id = one("SELECT MAX(order_id) FROM orders")
        for i in range(sold):
            code = "SLD" + "".join(chr(ord("A") + int(d)) for d in f"{type_id:08d}") + "AB"[i]
            q("INSERT INTO tickets (order_id, ticket_type_id, ticket_code) VALUES (%s, %s, %s)",
              (order_id, type_id, code))
        return event_id

    listed = event("Full house", 9, "20 DAY")
    event("One seat left", 9, "20 DAY", sold=1)
    event("Seats given back", 9, "20 DAY", order_status="cancelled")
    event("Already held", 9, "-5 DAY")
    event("Called off", 9, "20 DAY", status="cancelled")
    event("Full but not mine", 10, "20 DAY")

    def section(uid, path="/tickets/checkin"):
        html = login(app, uid).get(path).get_data(as_text=True)
        found = re.search(r'<section id="sold-out">(.*?)</section>', html, re.S)
        return found.group(1) if found else ""

    own = section(9)
    assert "Full house" in own and "Balcony" in own
    assert f'href="/events/{listed}/ticket-types"' in own, "link to add another ticket type"
    for title in ("One seat left", "Seats given back", "Already held", "Called off", "Full but not mine"):
        assert title not in own, title
    assert "Full but not mine" in section(10) and "Full house" not in section(10)
    assert section(9, "/tickets/checkin?page=2") == "", "only on the first page"
    assert section(4) == "", "no box when nothing is sold out"


# ================================================================ 5. simultaneous requests
def _together(jobs):
    """Run the jobs at the same moment in threads; return their results."""
    barrier, results = threading.Barrier(len(jobs)), [None] * len(jobs)

    def run(i, job):
        barrier.wait()
        results[i] = job()

    threads = [threading.Thread(target=run, args=(i, job)) for i, job in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def test_last_seats_are_not_sold_twice(app, fx):
    seats = remaining(fx["RACE"])
    buyers = [u for u in range(11, 30) if u != 16][:seats + 3]        # 3 more buyers than seats
    clients = [login(app, u) for u in buyers]
    tokens = [csrf(c, f"/tickets/buy/{fx['SALE']}") for c in clients]
    responses = _together([lambda c=c, t=t: buy_types(c, fx["SALE"], t, {fx["RACE"]: "1"})
                           for c, t in zip(clients, tokens)])
    assert all(r.status_code == 200 for r in responses)
    assert sum("Your tickets are booked" in text_of(r) for r in responses) == seats
    assert remaining(fx["RACE"]) == 0, "sold out, not oversold"


@pytest.mark.parametrize("sales_end, start, message", [
    ("4 SECOND", "1 DAY", "The tickets are not on sale at the moment"),
    ("1 DAY", "4 SECOND", "This event has already started"),
], ids=["sales end", "event start"])
def test_deadline_passes_while_the_purchase_waits(app, fx, sales_end, start, message):
    """NOW() is the time a statement started, so a purchase that waits for a lock across the deadline
    has read "on sale". The times are checked again before the order is stored."""
    buyer = login(app, 25)
    token = csrf(buyer, f"/tickets/buy/{fx['SALE']}")
    q(f"""INSERT INTO events (organizer_id, venue_id, category_id, title, start_time, end_time, status, created_at)
          VALUES (9, 2, 1, 'Deadline', NOW() + INTERVAL {start}, NOW() + INTERVAL 2 DAY, 'published',
                  NOW() - INTERVAL 2 DAY)""")
    event_id = one("SELECT MAX(event_id) FROM events")
    q(f"""INSERT INTO ticket_types (event_id, name, price, quota, sales_start, sales_end)
          VALUES (%s, 'General', 40, 10, NOW() - INTERVAL 1 DAY, NOW() + INTERVAL {sales_end})""", (event_id,))
    type_id = one("SELECT MAX(ticket_type_id) FROM ticket_types")
    deadline = """SELECT NOW() > LEAST(e.start_time, tt.sales_end) FROM events e
                  JOIN ticket_types tt ON tt.event_id = e.event_id WHERE e.event_id = %s"""
    waiting = "SELECT COUNT(*) FROM information_schema.innodb_trx WHERE trx_query LIKE '%FROM ticket_types%FOR UPDATE'"
    n, result = order_count(), []

    blocker = connect(TEST_DB, autocommit=False)                       # another transaction holds the ticket type
    try:
        cur = blocker.cursor()
        cur.execute("SELECT 1 FROM ticket_types WHERE ticket_type_id = %s FOR UPDATE", (type_id,))
        cur.fetchall()
        thread = threading.Thread(target=lambda: result.append(buy_types(buyer, event_id, token, {type_id: "1"})))
        thread.start()
        while not one(waiting) and not one(deadline, (event_id,)):
            time.sleep(0.05)
        assert not one(deadline, (event_id,)), "the purchase must be waiting before the deadline"
        while not one(deadline, (event_id,)):
            time.sleep(0.1)
    finally:
        blocker.rollback()
        blocker.close()
    thread.join()
    assert message in text_of(result[0])
    assert order_count() == n, "no order after the deadline"
    q("DELETE FROM events WHERE event_id = %s", (event_id,))


def test_double_click_books_once(app, fx):
    """The same form sent three times at once (a double click, from three sessions of one user)."""
    clients = [login(app, 24) for _ in range(3)]
    tokens = [csrf(c, f"/tickets/buy/{fx['SALE']}") for c in clients]
    marker = form_marker(clients[0], fx["SALE"])
    n = order_count()
    responses = _together([lambda c=c, t=t: buy_types(c, fx["SALE"], t, {fx["STD"]: "2"}, marker=marker)
                           for c, t in zip(clients, tokens)])
    results = [text_of(r) for r in responses]
    assert order_count() == n + 1, results
    assert sum("Your tickets are booked" in m for m in results) == 1, results
    assert sum("already placed" in m for m in results) == 2, results


def test_simultaneous_scans_admit_once(app, fx):
    buyer = login(app, 13)
    buy_types(buyer, fx["DOOR"], csrf(buyer, f"/tickets/buy/{fx['DOOR']}"), {fx["DOOR_T"]: "1"})
    code = one("SELECT ticket_code FROM tickets WHERE order_id = %s", (last_order(13),))
    staff = [login(app, 9) for _ in range(4)]
    tokens = [csrf(c, f"/tickets/checkin/{fx['DOOR']}") for c in staff]
    responses = _together([lambda c=c, t=t: scan(c, fx["DOOR"], t, code) for c, t in zip(staff, tokens)])
    results = [text_of(r) for r in responses]
    assert sum("checked in" in m for m in results) == 1, results
    assert sum("already used" in m for m in results) == 3, results


def test_mixed_load_has_no_errors(app, fx):
    """Purchases, scans and cancellations on the same event at once: no HTTP 500, no broken state."""
    buyers = [login(app, u) for u in (17, 18, 19, 20, 21, 22)]
    buy_tokens = [csrf(c, f"/tickets/buy/{fx['DOOR']}") for c in buyers]
    for c, t in zip(buyers, buy_tokens):                               # one order each to start with
        buy_types(c, fx["DOOR"], t, {fx["DOOR_T"]: "2"})
    orders = [last_order(u) for u in (17, 18, 19, 20, 21, 22)]
    codes = [r[0] for r in q(f"SELECT ticket_code FROM tickets WHERE order_id IN ({', '.join(['%s'] * len(orders))})",
                             orders)]
    staff = [login(app, 9) for _ in range(3)]
    staff_tokens = [csrf(c, f"/tickets/checkin/{fx['DOOR']}") for c in staff]

    jobs = []
    for i, (c, t) in enumerate(zip(buyers, buy_tokens)):
        jobs.append(lambda c=c, t=t: buy_types(c, fx["DOOR"], t, {fx["DOOR_T"]: "1"}))
        jobs.append(lambda c=c, t=t, o=orders[i]: c.post(f"/tickets/orders/{o}/cancel", data={"csrf_token": t},
                                                         follow_redirects=True))
    for i, code in enumerate(codes):
        jobs.append(lambda c=staff[i % 3], t=staff_tokens[i % 3], code=code: scan(c, fx["DOOR"], t, code))
    responses = _together(jobs)

    assert all(r.status_code == 200 for r in responses), [r.status_code for r in responses]
    assert one("""SELECT COUNT(*) FROM tickets t JOIN orders o ON o.order_id = t.order_id
                  WHERE o.status = 'cancelled' AND t.checked_in_at IS NOT NULL""") == 0, \
        "a cancelled order never has a used ticket"
    for key in ("STD", "STU", "FREE", "RACE", "OTHER_T", "DOOR_T"):
        assert remaining(fx[key]) >= 0, key
