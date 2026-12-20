"""Tests for the social module (follows, favorites; FR-17 … FR-20) — owner: Bünyamin Tokdemir.

What it checks
  1. sql/schema.sql and sql/data.sql load, and the social sample rows follow the README ID plan
     and are consistent in time (no follow before approval, no favorite after an event started …).
  2. The constraints of follows and favorites: composite keys, foreign keys, the self-follow CHECK,
     NOT NULL, and ON DELETE CASCADE.
  3. sql/social_crud.sql runs and leaves the data unchanged; the six queries of
     sql/social_queries.sql return what the design says (Q-S1 … Q-S6).
  4. The Flask routes: feed, saved events, following, organizer page, dashboard; login, role and
     CSRF checks; ownership; paging; two simultaneous follows of the same organizer.
  5. sql/generated_social_data.sql: the generator rebuilds it byte for byte from the other generated
     files, and its rows follow the same rules as the sample data.

Safety: everything runs in throw-away databases `data_menders_social_test` and
`data_menders_social_bulk_test` on a local server;
your `data_menders` database is not touched.

Usage (project root, virtual environment active, MySQL running, .env filled in):
    python -m pytest tests/test_social_module.py -v
"""
import os
import re
import subprocess
import sys
import tempfile
import threading
from decimal import Decimal

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import mysql.connector  # noqa: E402
from mysql.connector import errorcode  # noqa: E402

from app.config import Config  # noqa: E402  (reads .env)

TEST_DB = "data_menders_social_test"
DEMO_PASSWORD = "DemoPass123!"
ATTENDEES = {2} | set(range(11, 41))


# ---------------------------------------------------------------- helpers
def connect(database=None, autocommit=True):
    return mysql.connector.connect(host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
                                   password=Config.DB_PASSWORD, database=database, autocommit=autocommit,
                                   charset="utf8mb4", collation="utf8mb4_unicode_ci")


_OPEN = []


def autocommit_cursor():
    """A cursor on the test database that sees the routes' commits (the connection is kept open)."""
    conn = connect(TEST_DB)
    _OPEN.append(conn)
    return conn.cursor()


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


def run_file(cur, name):
    """Run every statement of a file; return the rows of the last statement that returned rows."""
    last = None
    for stmt in statements(sql_file(name)):
        cur.execute(stmt)
        if cur.with_rows:
            last = cur.fetchall()
    return last


def scalar(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def error_of(cur, sql, params=()):
    try:
        cur.execute(sql, params)
    except mysql.connector.Error as exc:
        return exc.errno
    return None


def query_file():
    """Q-S1 … Q-S6 of sql/social_queries.sql as {id: sql}, with the @variables left in place."""
    text = sql_file("social_queries.sql")
    out = {}
    blocks = re.split(r"^-- (Q-S\d) \(", text, flags=re.M)
    for qid, body in zip(blocks[1::2], blocks[2::2]):
        out[qid] = statements(body.split("\n", 1)[1])[0]
    return out


# ---------------------------------------------------------------- fixtures
@pytest.fixture(scope="module")
def db():
    if Config.DB_HOST not in ("localhost", "127.0.0.1", "::1"):
        pytest.skip("Runs only against a local MySQL server.")
    conn = connect()
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS {TEST_DB}")
    run_file(cur, "schema.sql")
    cur.execute(f"USE {TEST_DB}")
    run_file(cur, "data.sql")
    yield conn
    for other in _OPEN:
        other.close()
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
        SECRET_KEY = "social-tests"

    return create_app(TestConfig)


def login(app, email):
    client = app.test_client()
    r = client.post("/auth/login", data={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 302, "demo login failed"
    return client


def csrf(client, path="/social/following"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


# ---------------------------------------------------------------- 1. sample data
def test_sample_data_follows_id_plan(cur):
    cur.execute("SELECT DISTINCT user_id FROM follows UNION SELECT DISTINCT user_id FROM favorites")
    users = {r[0] for r in cur.fetchall()}
    assert users <= ATTENDEES, f"only users 2 and 11-40 may follow or save: {sorted(users - ATTENDEES)}"
    cur.execute("SELECT DISTINCT organizer_id FROM follows")
    assert {r[0] for r in cur.fetchall()} <= {3, 4, 9, 10}
    assert scalar(cur, "SELECT COUNT(*) FROM follows") >= 60
    assert scalar(cur, "SELECT COUNT(*) FROM favorites") >= 120
    assert scalar(cur, "SELECT COUNT(*) FROM follows WHERE user_id = 11 AND organizer_id = 10") == 0


def test_sample_data_is_consistent_in_time(cur):
    assert scalar(cur, """SELECT COUNT(*) FROM follows f JOIN users u ON u.user_id = f.user_id
                          JOIN organizer_profiles op ON op.user_id = f.organizer_id
                          WHERE f.created_at <= u.created_at OR f.created_at <= op.approved_at
                             OR f.created_at > NOW()""") == 0
    assert scalar(cur, """SELECT COUNT(*) FROM favorites f JOIN users u ON u.user_id = f.user_id
                          JOIN events e ON e.event_id = f.event_id
                          WHERE f.created_at <= u.created_at OR f.created_at <= e.created_at
                             OR f.created_at >= e.start_time OR f.created_at >= COALESCE(e.cancelled_at, e.start_time)
                             OR f.created_at > NOW() OR e.status = 'draft'""") == 0
    assert scalar(cur, "SELECT COUNT(DISTINCT created_at) FROM favorites") > 100, "timestamps should differ"
    assert scalar(cur, """SELECT COUNT(*) FROM favorites f JOIN events e ON e.event_id = f.event_id
                          WHERE e.start_time > NOW() AND e.status = 'published'""") > 50


def test_demo_user_rows(cur):
    cur.execute("SELECT organizer_id FROM follows WHERE user_id = 2 ORDER BY organizer_id")
    assert [r[0] for r in cur.fetchall()] == [3, 4, 9]
    cur.execute("SELECT event_id FROM favorites WHERE user_id = 2 ORDER BY event_id")
    assert [r[0] for r in cur.fetchall()] == [2, 6, 11, 14, 17, 25]


# ---------------------------------------------------------------- 2. constraints
def test_constraints(cur):
    assert error_of(cur, "INSERT INTO follows (user_id, organizer_id) VALUES (2, 3)") == errorcode.ER_DUP_ENTRY
    assert error_of(cur, "INSERT INTO follows (user_id, organizer_id) VALUES (999, 3)") == errorcode.ER_NO_REFERENCED_ROW_2
    assert error_of(cur, "INSERT INTO follows (user_id, organizer_id) VALUES (2, 5)") == errorcode.ER_NO_REFERENCED_ROW_2
    assert error_of(cur, "INSERT INTO follows (user_id, organizer_id) VALUES (4, 4)") == 3819   # CHECK violated
    assert error_of(cur, "INSERT INTO follows (user_id, organizer_id) VALUES (NULL, 3)") == errorcode.ER_BAD_NULL_ERROR
    assert error_of(cur, "INSERT INTO favorites (user_id, event_id) VALUES (2, 11)") == errorcode.ER_DUP_ENTRY
    assert error_of(cur, "INSERT INTO favorites (user_id, event_id) VALUES (2, 9999)") == errorcode.ER_NO_REFERENCED_ROW_2
    assert error_of(cur, "INSERT INTO favorites (user_id, event_id, created_at) VALUES (2, 12, NULL)") == errorcode.ER_BAD_NULL_ERROR


def test_cascades(cur):
    cur.execute("INSERT INTO users (email, password_hash, full_name) VALUES ('cascade@example.com', 'x', 'Cascade')")
    uid = cur.lastrowid
    cur.execute("INSERT INTO follows (user_id, organizer_id) VALUES (%s, 3)", (uid,))
    cur.execute("INSERT INTO favorites (user_id, event_id) VALUES (%s, 12)", (uid,))
    cur.execute("DELETE FROM users WHERE user_id = %s", (uid,))
    assert scalar(cur, "SELECT COUNT(*) FROM follows WHERE user_id = %s", (uid,)) == 0
    assert scalar(cur, "SELECT COUNT(*) FROM favorites WHERE user_id = %s", (uid,)) == 0
    # deleting an unsold event removes its favorites; parents stay when a social row is removed
    cur.execute("INSERT INTO favorites (user_id, event_id) VALUES (13, 30)")
    cur.execute("DELETE FROM ticket_types WHERE event_id = 30")
    cur.execute("DELETE FROM events WHERE event_id = 30")
    assert scalar(cur, "SELECT COUNT(*) FROM favorites WHERE event_id = 30") == 0
    cur.execute("DELETE FROM follows WHERE user_id = 2 AND organizer_id = 3")
    assert scalar(cur, "SELECT COUNT(*) FROM users WHERE user_id IN (2, 3)") == 2


# ---------------------------------------------------------------- 3. SQL files
def test_crud_script_leaves_data_unchanged(db):
    conn = connect(TEST_DB)
    c = conn.cursor()
    before = (scalar(c, "SELECT COUNT(*) FROM follows"), scalar(c, "SELECT COUNT(*) FROM favorites"))
    assert run_file(c, "social_crud.sql") == [(1, 1)]
    assert (scalar(c, "SELECT COUNT(*) FROM follows"), scalar(c, "SELECT COUNT(*) FROM favorites")) == before
    conn.close()


@pytest.fixture
def q(cur):
    def run(qid, uid=2, org=3):
        cur.execute("SET @uid = %s, @org_id = %s", (uid, org))
        cur.execute(query_file()[qid])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    return run


def test_q_s1_feed_only_followed_upcoming(q, cur):
    rows = q("Q-S1")
    assert rows, "user 2 follows 3, 4 and 9, who have upcoming events"
    cur.execute("""SELECT e.event_id FROM events e WHERE e.organizer_id IN (3, 4, 9)
                   AND e.status = 'published' AND e.start_time > NOW() ORDER BY e.start_time, e.event_id LIMIT 20""")
    assert [r["event_id"] for r in rows] == [r[0] for r in cur.fetchall()]


def test_q_s2_keeps_unavailable_organizers(q, cur):
    assert len(q("Q-S2")) == 6
    cur.execute("UPDATE users SET is_active = FALSE WHERE user_id = 3")
    rows = q("Q-S2")
    assert len(rows) == 6, "saved events of a suspended organizer must stay removable"
    assert {r["event_id"] for r in rows if not r["organizer_available"]} == {17, 25}
    assert any(r["status"] == "cancelled" for r in rows)


def test_q_s3_recommendations(q):
    rows = q("Q-S3")
    assert [r["event_id"] for r in rows] == [12, 16, 20, 24]       # organizer 10, saved categories
    own = q("Q-S3", uid=3)
    assert all(r["organizer_id"] != 3 for r in own), "own events are never recommended"


def test_q_s4_paid_only_and_zero_rows(q, cur):
    rows = q("Q-S4", org=3)
    cur.execute("SELECT COUNT(*) FROM ticket_types tt JOIN events e ON e.event_id = tt.event_id WHERE e.organizer_id = 3")
    assert len(rows) == cur.fetchone()[0], "every ticket type appears, also without sales"
    for r in rows:
        paid = scalar(cur, """SELECT COUNT(*) FROM tickets t JOIN orders o ON o.order_id = t.order_id
                              AND o.status = 'paid' WHERE t.ticket_type_id = %s""", (r["ticket_type_id"],))
        assert r["tickets_sold"] == paid
        assert r["retained_revenue"] == paid * r["price"]
        assert r["remaining_seats"] == r["quota"] - paid
        assert (r["check_in_pct"] is None) == (paid == 0)


def test_q_s5_counts_not_multiplied(q, cur):
    rows = q("Q-S5", org=3)
    followers = scalar(cur, """SELECT COUNT(*) FROM follows f JOIN users u ON u.user_id = f.user_id
                               AND u.is_active WHERE f.organizer_id = 3""")
    for r in rows:
        assert r["active_user_followers"] == followers
        assert r["active_user_favorites"] == scalar(cur, """SELECT COUNT(*) FROM favorites f JOIN users u
            ON u.user_id = f.user_id AND u.is_active WHERE f.event_id = %s""", (r["event_id"],))


def test_q_s6_saved_but_not_bought(q, cur):
    """Q-S6 against an independent count: active savers of each upcoming event, split by paid ticket."""
    converted_somewhere = False
    for org in (3, 4, 9, 10):
        cur.execute("""SELECT f.event_id, f.user_id FROM favorites f
                       JOIN users u ON u.user_id = f.user_id AND u.is_active
                       JOIN events e ON e.event_id = f.event_id
                       WHERE e.organizer_id = %s AND e.status = 'published' AND e.start_time > NOW()""", (org,))
        saved = cur.fetchall()
        cur.execute("""SELECT DISTINCT tt.event_id, o.user_id FROM tickets t
                       JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                       JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'""")
        bought = set(cur.fetchall())
        expected = {}
        for event_id, user_id in saved:
            total, with_ticket = expected.get(event_id, (0, 0))
            expected[event_id] = (total + 1, with_ticket + ((event_id, user_id) in bought))
        expected = {e: v for e, v in expected.items() if v[0] > v[1]}           # HAVING: someone has not bought
        rows = q("Q-S6", org=org)
        assert {r["event_id"]: (r["savers"], int(r["savers_with_ticket"])) for r in rows} == expected
        assert [r["savers_without_ticket"] for r in rows] == sorted((r["savers_without_ticket"] for r in rows),
                                                                    reverse=True)
        for r in rows:
            assert r["conversion_pct"] == round(Decimal(100) * int(r["savers_with_ticket"]) / r["savers"], 1)
            converted_somewhere |= int(r["savers_with_ticket"]) > 0
    assert converted_somewhere, "the sample data should include savers who also bought a ticket"


# ---------------------------------------------------------------- 4. Flask routes
def test_guest_access(app):
    client = app.test_client()
    for path in ("/social/feed", "/social/favorites", "/social/following", "/social/dashboard"):
        assert client.get(path).status_code == 302, path
    page = client.get("/social/organizers/3")
    assert page.status_code == 200 and "Log in to follow" in page.get_data(as_text=True)
    assert client.get("/social/organizers/5").status_code == 404      # pending applicant, no profile


def test_pages_render_for_demo_user(app):
    client = login(app, "ayse.yilmaz@example.com")
    feed = client.get("/social/feed").get_data(as_text=True)
    assert "Winter Rock Night" in feed and "Watercolor Painting Workshop" in feed   # Q-S1 + Q-S3
    saved = client.get("/social/favorites").get_data(as_text=True)
    assert "Printmaking Exhibition" in saved and "Cancelled" in saved
    assert client.get("/social/following").status_code == 200
    assert client.get("/social/feed?page=abc").status_code == 200


def test_follow_unfollow_and_csrf(app, db):
    client = login(app, "merve.aksoy@example.com")          # user 12
    c = autocommit_cursor()
    token = csrf(client)
    assert client.post("/social/follow/9").status_code == 403, "missing CSRF token"
    already = scalar(c, "SELECT COUNT(*) FROM follows WHERE user_id = 12 AND organizer_id = 9")
    r = client.post("/social/follow/9", data={"csrf_token": token}, follow_redirects=True)
    assert r.status_code == 200
    assert scalar(c, "SELECT COUNT(*) FROM follows WHERE user_id = 12 AND organizer_id = 9") == 1
    if not already:
        assert "now following" in r.get_data(as_text=True)
    r = client.post("/social/follow/9", data={"csrf_token": token}, follow_redirects=True)
    assert "already follow" in r.get_data(as_text=True)
    assert client.post("/social/follow/5", data={"csrf_token": token}).status_code == 404
    client.post("/social/unfollow/9", data={"csrf_token": token})
    assert scalar(c, "SELECT COUNT(*) FROM follows WHERE user_id = 12 AND organizer_id = 9") == 0
    if already:
        client.post("/social/follow/9", data={"csrf_token": token})


def test_organizer_cannot_follow_self(app):
    client = login(app, "mehmet.kaya@example.com")          # organizer 3
    r = client.post("/social/follow/3", data={"csrf_token": csrf(client)}, follow_redirects=True)
    assert "cannot follow yourself" in r.get_data(as_text=True)


def test_save_rules_and_ownership(app, db):
    client = login(app, "emre.dogan@example.com")           # user 13
    c = autocommit_cursor()
    token = csrf(client)
    c.execute("DELETE FROM favorites WHERE user_id = 13 AND event_id = 12")
    r = client.post("/social/favorites/12", data={"csrf_token": token}, follow_redirects=True)
    assert "saved to your favorites" in r.get_data(as_text=True)
    for event_id in (27, 1, 4):                              # draft, past, cancelled
        r = client.post(f"/social/favorites/{event_id}", data={"csrf_token": token}, follow_redirects=True)
        assert "Only upcoming" in r.get_data(as_text=True) or "already" in r.get_data(as_text=True)
        assert scalar(c, "SELECT COUNT(*) FROM favorites WHERE user_id = 13 AND event_id = %s AND created_at > NOW() - INTERVAL 1 MINUTE",
                      (event_id,)) == 0
    assert client.post("/social/favorites/99999", data={"csrf_token": token}).status_code == 404
    # organizers cannot save their own events
    organizer = login(app, "mehmet.kaya@example.com")                      # organizer 3, event 17 is theirs
    r = organizer.post("/social/favorites/17", data={"csrf_token": csrf(organizer)}, follow_redirects=True)
    assert "other active organizers" in r.get_data(as_text=True)
    assert scalar(c, "SELECT COUNT(*) FROM favorites WHERE user_id = 3") == 0
    # removing someone else's favorite is impossible: the DELETE is keyed by the session user
    others = scalar(c, "SELECT COUNT(*) FROM favorites WHERE user_id = 2 AND event_id = 11")
    client.post("/social/favorites/11/remove", data={"csrf_token": token})
    assert scalar(c, "SELECT COUNT(*) FROM favorites WHERE user_id = 2 AND event_id = 11") == others == 1
    client.post("/social/favorites/12/remove", data={"csrf_token": token})
    assert scalar(c, "SELECT COUNT(*) FROM favorites WHERE user_id = 13 AND event_id = 12") == 0
    # open redirects are refused, also with a tab or a backslash (browsers ignore or turn them into "/"),
    # and a new line does not break the response
    for target in ("//evil.example", "/\t/evil.example", "/\\evil.example", "/x\r\nSet-Cookie: a=b"):
        r = client.post("/social/favorites/12/remove", data={"csrf_token": token, "next": target})
        assert r.status_code == 302 and r.headers["Location"].endswith("/social/favorites"), target


def test_saved_list_paging(app, db):
    conn = connect(TEST_DB)
    c = conn.cursor()
    c.execute("DELETE FROM favorites WHERE user_id = 14")
    c.execute("""INSERT INTO favorites (user_id, event_id, created_at)
                 SELECT 14, event_id, NOW() - INTERVAL event_id MINUTE FROM events WHERE status IN ('published', 'cancelled')""")
    total = scalar(c, "SELECT COUNT(*) FROM favorites WHERE user_id = 14")
    client = login(app, "buse.kilic@example.com")           # user 14
    first = client.get("/social/favorites").get_data(as_text=True)
    second = client.get("/social/favorites?page=2").get_data(as_text=True)
    assert total > 20 and "Next" in first and "Previous" in second
    assert second.count("list-group-item") == total - 20
    conn.close()


def test_dashboard_access_and_numbers(app, db):
    assert login(app, "ayse.yilmaz@example.com").get("/social/dashboard").status_code == 403   # attendee
    client = login(app, "mehmet.kaya@example.com")           # organizer 3
    html = client.get("/social/dashboard").get_data(as_text=True)
    assert "Jazz Evening with the Blue Notes" in html and "Acoustic Sunset Session" not in html   # own events only
    assert "Saved but not bought yet" in html and "Classical Piano Recital" in html                # Q-S6 box
    c = autocommit_cursor()
    revenue = scalar(c, """SELECT COALESCE(SUM(tt.price), 0) FROM tickets t JOIN orders o ON o.order_id = t.order_id
                           AND o.status = 'paid' JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                           JOIN events e ON e.event_id = tt.event_id WHERE e.organizer_id = 3""")
    assert "₺{:,.2f}".format(Decimal(revenue)) in html
    # a revoked organizer loses the dashboard even with a stale session
    c.execute("UPDATE organizer_profiles SET status = 'revoked', revoked_at = NOW() WHERE user_id = 3")
    try:
        assert client.get("/social/dashboard").status_code == 403
    finally:
        c.execute("UPDATE organizer_profiles SET status = 'approved', revoked_at = NULL WHERE user_id = 3")


def test_simultaneous_follows(app, db):
    c = autocommit_cursor()
    c.execute("DELETE FROM follows WHERE user_id = 15 AND organizer_id = 10")
    clients = [login(app, "kaan.erdem@example.com") for _ in range(2)]   # user 15, two tabs
    tokens = [csrf(cl) for cl in clients]
    barrier, codes = threading.Barrier(2), []

    def go(cl, tok):
        barrier.wait()
        codes.append(cl.post("/social/follow/10", data={"csrf_token": tok}).status_code)

    threads = [threading.Thread(target=go, args=(cl, tok)) for cl, tok in zip(clients, tokens)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert codes == [302, 302], "neither request may fail with HTTP 500"
    assert scalar(c, "SELECT COUNT(*) FROM follows WHERE user_id = 15 AND organizer_id = 10") == 1


# ---------------------------------------------------------------- 5. bulk file (sql/generated_social_data.sql)
BULK_DB = "data_menders_social_bulk_test"
BULK_TARGETS = ["--target-follows", "10000", "--target-favorites", "20000"]   # the Milestone 2 volume
PARENT_FILES = ("data.sql", "generated_users_data.sql", "generated_venues_data.sql",
                "generated_events_data.sql", "generated_orders_data.sql")
BULK_RULES = {
    "followers and savers are active, not deleted attendees, never users 5-8":
        """SELECT COUNT(*) FROM (SELECT user_id FROM follows UNION ALL SELECT user_id FROM favorites) x
           JOIN users u USING (user_id) WHERE u.role <> 'attendee' OR NOT u.is_active
           OR u.deleted_at IS NOT NULL OR u.user_id BETWEEN 5 AND 8""",
    "follows only of approved organizers, after sign-up and approval, before the snapshot":
        """SELECT COUNT(*) FROM follows f JOIN users u ON u.user_id = f.user_id
           JOIN organizer_profiles op ON op.user_id = f.organizer_id
           WHERE op.status <> 'approved' OR f.created_at <= u.created_at OR f.created_at <= op.approved_at
              OR f.created_at > '2026-12-08 22:00:00'""",
    "favorites only of published/cancelled events, saved before start and cancellation":
        """SELECT COUNT(*) FROM favorites f JOIN users u ON u.user_id = f.user_id
           JOIN events e ON e.event_id = f.event_id
           WHERE e.status = 'draft' OR f.created_at <= u.created_at OR f.created_at <= e.created_at
              OR f.created_at >= e.start_time OR f.created_at >= COALESCE(e.cancelled_at, e.start_time)""",
    "nobody saves their own event": "SELECT COUNT(*) FROM favorites f JOIN events e USING (event_id) WHERE e.organizer_id = f.user_id",
}


def _load_big_file(cur, name):
    """Run a generated file statement by statement (its statements end with ';' at a line end)."""
    with open(os.path.join(ROOT, "sql", name), encoding="utf-8") as f:
        text = f.read().replace("data_menders", BULK_DB)
    parts = statements(text) if name == "data.sql" else re.split(r";\s*\n", text)
    for stmt in parts:
        stmt = "\n".join(line for line in stmt.splitlines() if not line.lstrip().startswith("--")).strip()
        if stmt:
            cur.execute(stmt)
            if cur.with_rows:
                cur.fetchall()


@pytest.fixture(scope="module")
def bulk(db):
    """Parents of every generated file loaded, without the social bulk file yet."""
    needed = PARENT_FILES[1:] + ("generated_social_data.sql",)
    if not all(os.path.exists(os.path.join(ROOT, "sql", f)) for f in needed):
        pytest.skip("The generated data files are not all present.")
    conn = connect()
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS {BULK_DB}")
    for stmt in statements(sql_file("schema.sql").replace(TEST_DB, BULK_DB)):
        cur.execute(stmt)
    cur.execute(f"USE {BULK_DB}")
    for name in PARENT_FILES:
        _load_big_file(cur, name)
    yield cur
    cur.execute(f"DROP DATABASE IF EXISTS {BULK_DB}")
    conn.close()


def test_bulk_file_is_reproducible_and_consistent(bulk):
    # 1. The generator, run on the same parents, writes exactly the committed file.
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "generated_social_data.sql")
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "generate_social_data.py"),
                        "--db", BULK_DB, "--output", out, *BULK_TARGETS], check=True, capture_output=True)
        with open(out, encoding="utf-8") as f:
            regenerated = f.read()
    with open(os.path.join(ROOT, "sql", "generated_social_data.sql"), encoding="utf-8") as f:
        committed = f.read()
    assert regenerated == committed, ("re-run scripts/generate_social_data.py --output sql/generated_social_data.sql "
                                      + " ".join(BULK_TARGETS))
    # 2. It loads, adds the counts its header states, and every row follows the rules.
    before = (scalar(bulk, "SELECT COUNT(*) FROM follows"), scalar(bulk, "SELECT COUNT(*) FROM favorites"))
    _load_big_file(bulk, "generated_social_data.sql")
    header = re.search(r"-- (\d+) follows and (\d+) favorites", committed)
    assert (scalar(bulk, "SELECT COUNT(*) FROM follows") - before[0],
            scalar(bulk, "SELECT COUNT(*) FROM favorites") - before[1]) == (int(header[1]), int(header[2]))
    for rule, sql in BULK_RULES.items():
        assert scalar(bulk, sql) == 0, rule


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
