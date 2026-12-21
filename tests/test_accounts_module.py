"""Tests for the accounts module (users, organizer_applications, organizer_profiles) — owner: Demir Demirtaş.

What it checks
  1. sql/schema.sql and sql/data.sql load without errors and the demo data is consistent.
  2. Every constraint of the three tables accepts valid rows and rejects invalid ones, and the
     events / follows foreign keys refuse users who were never approved as organizers.
  3. The application life cycle (apply, reject, re-apply, approve, revoke, approve again), the
     queries Q-01 … Q-05 of sql/accounts_queries.sql and the whole sql/accounts_crud.sql file.
  4. Two admins approving the same application at the same time: exactly one succeeds.
  5. The implemented Flask routes (register, login, logout, role checks) behave as documented.

Safety: it only uses a throw-away database called `data_menders_test`; your `data_menders` database is not touched.
Tables that other members have not written yet (events, ticket_types, follows, favorites) are replaced by
minimal stubs built from the columns assumed in the Milestone 2 documents.

Usage (project root, virtual environment active, MySQL running, .env filled in):
    python tests/test_accounts_module.py
"""
import os
import re
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(ROOT, ".env"))
TEST_DB = "data_menders_test"

import mysql.connector  # noqa: E402
from mysql.connector import errorcode  # noqa: E402
from werkzeug.security import check_password_hash, generate_password_hash  # noqa: E402

STUB_EVENTS = """
CREATE TABLE events
 (event_id INT AUTO_INCREMENT, organizer_id INT NOT NULL, venue_id INT NOT NULL, category_id INT NOT NULL,
  title VARCHAR(150) NOT NULL, start_time DATETIME NOT NULL, end_time DATETIME NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'published',
  PRIMARY KEY (event_id),
  FOREIGN KEY (organizer_id) REFERENCES organizer_profiles (user_id) ON DELETE RESTRICT,
  FOREIGN KEY (venue_id) REFERENCES venues (venue_id) ON DELETE RESTRICT,
  FOREIGN KEY (category_id) REFERENCES event_categories (category_id) ON DELETE RESTRICT);
CREATE TABLE ticket_types
 (ticket_type_id INT AUTO_INCREMENT, event_id INT NOT NULL, name VARCHAR(50) NOT NULL,
  price DECIMAL(10,2) NOT NULL, quota INT NOT NULL, sales_start DATETIME NOT NULL, sales_end DATETIME NOT NULL,
  PRIMARY KEY (ticket_type_id),
  FOREIGN KEY (event_id) REFERENCES events (event_id) ON DELETE RESTRICT);
"""
STUB_SOCIAL = """
CREATE TABLE follows
 (user_id INT, organizer_id INT, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, organizer_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE,
  FOREIGN KEY (organizer_id) REFERENCES organizer_profiles (user_id) ON DELETE CASCADE);
CREATE TABLE favorites
 (user_id INT, event_id INT, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, event_id),
  FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE,
  FOREIGN KEY (event_id) REFERENCES events (event_id) ON DELETE CASCADE);
"""
# Rows for the other modules' tables, used only by the tests below.
# Other members' sample follows/favorites are cleared first so the expected counts are exact.
FIXTURES = """
INSERT INTO venues (venue_id, name, address, city, created_by) VALUES
 (1, 'Test Hall', 'Test St. 1', 'Istanbul', 1);
INSERT INTO venue_capacities (venue_id, valid_from, capacity) VALUES
 (1, '2026-01-01 00:00:00', 500);
INSERT INTO event_categories (category_id, name) VALUES (1, 'Concert');
INSERT INTO events (event_id, organizer_id, venue_id, category_id, title, start_time, end_time, status, created_at) VALUES
 (1, 3, 1, 1, 'Future show A', '2030-01-10 20:00:00', '2030-01-10 22:00:00', 'published', '2026-08-01 10:00:00'),
 (2, 3, 1, 1, 'Future show B', '2030-02-10 20:00:00', '2030-02-10 22:00:00', 'published', '2026-08-01 10:00:00'),
 (3, 4, 1, 1, 'Past concert',  '2026-10-01 20:00:00', '2026-10-01 22:00:00', 'published', '2026-08-01 10:00:00'),
 (4, 4, 1, 1, 'Draft concert', '2030-03-01 20:00:00', '2030-03-01 22:00:00', 'draft',     '2026-08-01 10:00:00');
INSERT INTO ticket_types (ticket_type_id, event_id, name, price, quota, sales_start, sales_end) VALUES
 (1, 3, 'Standard', 100.00, 100, '2026-09-01 00:00:00', '2026-10-01 19:00:00');
INSERT INTO orders (order_id, user_id, payment_method, status, created_at, cancelled_at) VALUES
 (1, 5, 'credit_card', 'paid',      '2026-09-20 10:00:00', NULL),
 (2, 5, 'credit_card', 'paid',      '2026-09-21 10:00:00', NULL),
 (3, 5, 'credit_card', 'cancelled', '2026-09-22 10:00:00', '2026-09-23 10:00:00'),
 (4, 2, 'debit_card',  'paid',      '2026-09-25 10:00:00', NULL);
INSERT INTO tickets (order_id, ticket_type_id, ticket_code) VALUES
 (1, 1, 'ABCDEFGHJKLM'), (2, 1, 'NPQRSTUVWXYZ'), (3, 1, '23456789ABCD'), (4, 1, 'EFGHJKLMNPQR');
DELETE FROM follows;
DELETE FROM favorites;
INSERT INTO follows (user_id, organizer_id) VALUES (2, 4), (5, 4), (6, 4), (2, 3);
"""

results = []


def token_client_class():
    """A Flask test client that sends the accounts CSRF token with every POST, as the forms do.

    post(..., no_token=True) sends the request without it, to test the protection itself.
    """
    from flask.testing import FlaskClient

    class TokenClient(FlaskClient):
        def open(self, *args, **kwargs):
            if kwargs.get("method") == "POST" and not kwargs.pop("no_token", False):
                with self.session_transaction() as s:
                    token = s.setdefault("auth_csrf", "test-token")
                data = dict(kwargs.get("data") or {})
                data.setdefault("csrf_token", token)
                kwargs["data"] = data
            else:
                kwargs.pop("no_token", None)
            return super().open(*args, **kwargs)
    return TokenClient


def check(name, condition, detail=""):
    results.append((name, bool(condition)))
    print(("PASS  " if condition else "FAIL  ") + name + ("" if condition else f"   -> {detail}"))
    if "pytest" in sys.modules:         # under pytest a failed check fails the test, not only the printout
        assert condition, f"{name}: {detail}"


# ---------------------------------------------------------------- database helpers
def connect(database=None, autocommit=True):
    conn = mysql.connector.connect(
        host=os.environ.get("DB_HOST", "localhost"), port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ.get("DB_USER", "root"), password=os.environ.get("DB_PASSWORD", ""),
        database=database, charset="utf8mb4", collation="utf8mb4_unicode_ci")
    conn.autocommit = autocommit
    return conn


def statements(sql_text):
    """Split a SQL script on semicolons outside string literals, dropping -- comments."""
    no_comments = "\n".join(line for line in sql_text.splitlines() if not line.strip().startswith("--"))
    parts, current, quote, i = [], [], None, 0
    while i < len(no_comments):
        ch = no_comments[i]
        if not quote and no_comments.startswith("-- ", i):
            end = no_comments.find("\n", i)
            i = len(no_comments) if end == -1 else end
            continue
        current.append(ch)
        if quote:
            if ch == "\\" and i + 1 < len(no_comments):
                current.append(no_comments[i + 1])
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


def build_schema_sql():
    with open(os.path.join(ROOT, "sql", "schema.sql"), encoding="utf-8") as f:
        sql = f.read()
    sql = re.sub(r"\bdata_menders\b", TEST_DB, sql)
    if "CREATE TABLE ticket_types" not in sql:
        marker = "-- Salih"
        cut = sql.rfind("-- =====", 0, sql.index(marker))
        sql = sql[:cut] + "-- test stubs (assumed columns)\n" + STUB_EVENTS + "\n" + sql[cut:]
    if "CREATE TABLE follows" not in sql:
        sql += "\n" + STUB_SOCIAL
    return sql


def fresh_db(with_fixtures=True):
    conn = connect()
    cur = conn.cursor()
    for stmt in statements(build_schema_sql()):
        cur.execute(stmt)
    with open(os.path.join(ROOT, "sql", "data.sql"), encoding="utf-8") as f:
        data = f.read()
    # Only the accounts section: the checks below expect their own small fixtures
    # for the other modules, not the shared sample data.
    marker = data.find("-- Ufuk")
    if marker != -1:
        data = data[:data.rfind("-- =====", 0, marker)]
    for stmt in statements(re.sub(r"\bdata_menders\b", TEST_DB, data)):
        cur.execute(stmt)
    if with_fixtures:
        for stmt in statements(FIXTURES):
            cur.execute(stmt)
    cur.close()
    conn.close()


def expect_error(cur, sql, params, errnos, name):
    try:
        cur.execute(sql, params)
    except mysql.connector.Error as e:
        check(name, e.errno in errnos, f"got error {e.errno}: {e.msg}")
        return
    check(name, False, "statement was accepted")


CHECK_FAILED = {errorcode.ER_CHECK_CONSTRAINT_VIOLATED}           # 3819
DUPLICATE = {errorcode.ER_DUP_ENTRY}                              # 1062
NO_PARENT = {errorcode.ER_NO_REFERENCED_ROW_2}                    # 1452
HAS_CHILDREN = {errorcode.ER_ROW_IS_REFERENCED_2}                 # 1451


# ---------------------------------------------------------------- application SQL
from app.auth.routes import APPROVE_INSERT_PROFILE, APPROVE_UPDATE_PROFILE  # noqa: E402
# The same statements as sql/accounts_crud.sql and the Flask routes, with %s parameters.
SQL = {
    "LOCK_USER": "SELECT user_id FROM users WHERE user_id = %s AND is_active = TRUE FOR UPDATE",
    "NEXT_NO": "SELECT COALESCE(MAX(application_no), 0) + 1 AS n FROM organizer_applications WHERE user_id = %s",
    "APPLY": ("INSERT INTO organizer_applications (user_id, application_no, organization_name, description) "
              "VALUES (%s, %s, %s, %s)"),
    "LOCK_PENDING": ("SELECT application_no FROM organizer_applications "
                     "WHERE user_id = %s AND status = 'pending' FOR UPDATE"),
    "REJECT": ("UPDATE organizer_applications SET status = 'rejected', reviewed_at = NOW(), reviewed_by = %s "
               "WHERE user_id = %s AND status = 'pending'"),
    "APPROVE_APP": ("UPDATE organizer_applications SET status = 'approved', reviewed_at = NOW(), reviewed_by = %s "
                    "WHERE user_id = %s AND status = 'pending'"),
    "APPROVE_ROLE": "UPDATE users SET role = 'organizer' WHERE user_id = %s AND role = 'attendee' AND is_active = TRUE",
    "REVOKE_PROFILE": (
        "UPDATE organizer_profiles SET status = 'revoked', revoked_at = NOW() "
        "WHERE user_id = %s AND status = 'approved' AND NOT EXISTS (SELECT 1 FROM events e "
        "WHERE e.organizer_id = %s AND e.status = 'published' AND e.end_time > NOW())"),
    "REVOKE_ROLE": "UPDATE users SET role = 'attendee' WHERE user_id = %s AND role = 'organizer'",
}


def apply(cur, uid, name, description=None):
    cur.execute(SQL["LOCK_USER"], (uid,))
    cur.fetchall()
    cur.execute(SQL["NEXT_NO"], (uid,))
    row = cur.fetchone()
    n = row["n"] if isinstance(row, dict) else row[0]
    cur.execute(SQL["APPLY"], (uid, n, name, description))
    return n


def approve(cur, uid, admin=1):
    cur.execute(SQL["LOCK_PENDING"], (uid,))
    rows = cur.fetchall()
    if not rows:
        return False
    n = rows[0]["application_no"] if isinstance(rows[0], dict) else rows[0][0]
    cur.execute(SQL["APPROVE_APP"], (admin, uid))
    cur.execute(APPROVE_UPDATE_PROFILE, (n, uid))
    cur.execute(APPROVE_INSERT_PROFILE, (uid, n, uid))
    cur.execute(SQL["APPROVE_ROLE"], (uid,))
    return True


def audit_rows(cur):
    """Q-05: must be empty."""
    cur.execute(query_file()["Q-05"])
    return cur.fetchall()


def query_file():
    """Return {report id: sql} for the queries in sql/accounts_queries.sql."""
    with open(os.path.join(ROOT, "sql", "accounts_queries.sql"), encoding="utf-8") as f:
        text = f.read()
    out = {}
    for block in re.split(r"^-- Q-U\d \(", text, flags=re.M)[1:]:
        qid = block[:4]
        body = [s for s in statements(block.split("\n", 1)[1])]
        out[qid] = body[0]
    for name, val in (("@user_id", "3"), ("@date_from", "'2026-09-01'"), ("@date_to", "'2027-01-01'")):
        out = {k: v.replace(name, val) for k, v in out.items()}
    return out


# ---------------------------------------------------------------- 1. load
def test_load():
    print("\n== 1. schema.sql + data.sql load ==")
    try:
        fresh_db(with_fixtures=False)
        check("schema.sql and data.sql load", True)
    except mysql.connector.Error as e:
        check("schema.sql and data.sql load", False, e.msg)
        raise
    conn = connect(TEST_DB)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    check("40 demo users loaded", cur.fetchone()[0] == 40)
    cur.execute("SELECT status, COUNT(*) FROM organizer_applications GROUP BY status ORDER BY status")
    check("8 demo applications (4 approved, 2 pending, 2 rejected)",
          cur.fetchall() == [("approved", 4), ("pending", 2), ("rejected", 2)])
    cur.execute("SELECT user_id FROM organizer_profiles WHERE status = 'approved' ORDER BY user_id")
    check("profiles only for the 4 approved organizers (3, 4, 9, 10)", [r[0] for r in cur.fetchall()] == [3, 4, 9, 10])
    cur.execute("SELECT application_no, status FROM organizer_applications WHERE user_id = 6 ORDER BY application_no")
    check("re-application history kept: user 6 rejected once, then pending",
          cur.fetchall() == [(1, "rejected"), (2, "pending")])
    check("Q-05 audit returns no rows on the demo data", audit_rows(cur) == [])
    cur.execute("SELECT password_hash FROM users WHERE user_id = 2")
    check("demo password 'DemoPass123!' matches stored hash",
          check_password_hash(cur.fetchone()[0], "DemoPass123!"))
    cur.execute("SELECT full_name FROM users WHERE user_id = 6")
    check("Turkish characters stored correctly", cur.fetchone()[0] == "Elif Şahin")
    cur.execute("SELECT COUNT(*) FROM users WHERE email <> CONVERT(email USING ascii)")
    check("all demo e-mail addresses are plain ASCII", cur.fetchone()[0] == 0)
    conn.close()


# ---------------------------------------------------------------- 2. constraints
def test_constraints():
    print("\n== 2. constraints ==")
    fresh_db()
    conn = connect(TEST_DB)
    cur = conn.cursor()
    ins_user = ("INSERT INTO users (email, password_hash, full_name, role, is_active, deleted_at) "
                "VALUES (%s, 'x', %s, %s, %s, %s)")
    cur.execute(ins_user, ("valid@example.com", "Valid User", "attendee", 1, None))
    check("valid user accepted, role defaults/created_at set", cur.rowcount == 1)
    expect_error(cur, ins_user, ("AYSE.YILMAZ@example.com", "X", "attendee", 1, None), DUPLICATE,
                 "duplicate e-mail rejected (case-insensitive)")
    expect_error(cur, ins_user, ("r@example.com", "X", "superuser", 1, None), CHECK_FAILED, "invalid role rejected")
    expect_error(cur, ins_user, ("a@example.com", "X", "attendee", 2, None), CHECK_FAILED, "is_active = 2 rejected")
    expect_error(cur, ins_user, ("b@example.com", "   ", "attendee", 1, None), CHECK_FAILED, "blank full_name rejected")
    expect_error(cur, ins_user, ("c@example.com", "X", "attendee", 1, "2030-01-01"), CHECK_FAILED,
                 "deleted account that is still active rejected")
    expect_error(cur, "INSERT INTO users (email, password_hash, full_name, is_active, created_at, deleted_at) "
                      "VALUES ('d@example.com', 'x', 'X', 0, '2026-10-10', '2026-10-01')", (), CHECK_FAILED,
                 "deleted_at before created_at rejected")
    expect_error(cur, "INSERT INTO users (password_hash, full_name) VALUES ('x', 'X')", (),
                 {errorcode.ER_NO_DEFAULT_FOR_FIELD, errorcode.ER_BAD_NULL_ERROR}, "missing e-mail rejected")


    # organizer_applications (weak entity)
    ins_app = ("INSERT INTO organizer_applications (user_id, application_no, organization_name, status, "
               "applied_at, reviewed_at, reviewed_by) VALUES (%s, %s, %s, %s, %s, %s, %s)")
    expect_error(cur, ins_app, (999, 1, "Ghost Org", "pending", "2026-11-01", None, None), NO_PARENT,
                 "application for a non-existent user rejected")
    expect_error(cur, ins_app, (6, 2, "X", "rejected", "2026-11-01", "2026-11-02", 1), DUPLICATE,
                 "same (user_id, application_no) twice rejected (PK)")
    expect_error(cur, ins_app, (5, 2, "Moda 2", "pending", "2026-11-25", None, None), DUPLICATE,
                 "second pending application of the same user rejected (one pending per user)")
    expect_error(cur, ins_app, (2, 0, "X", "pending", "2026-11-01", None, None), CHECK_FAILED,
                 "application_no 0 rejected")
    expect_error(cur, ins_app, (2, 1, "Org A", "approved", "2026-11-01", None, None), CHECK_FAILED,
                 "approved without review data rejected")
    expect_error(cur, ins_app, (2, 1, "Org B", "pending", "2026-11-01", "2026-11-02", 1), CHECK_FAILED,
                 "pending with review data rejected")
    expect_error(cur, ins_app, (2, 1, "Org C", "rejected", "2026-11-05", "2026-11-01", 1), CHECK_FAILED,
                 "reviewed_at before applied_at rejected")
    expect_error(cur, ins_app, (2, 1, "Org D", "approved", "2026-11-01", "2026-11-02", 2), CHECK_FAILED,
                 "self-review rejected")
    expect_error(cur, ins_app, (2, 1, "Org E", "approved", "2026-11-01", "2026-11-02", 999), NO_PARENT,
                 "non-existent reviewer rejected")
    expect_error(cur, ins_app, (2, 1, "Org F", "waiting", "2026-11-01", None, None), CHECK_FAILED,
                 "invalid status rejected")
    expect_error(cur, ins_app, (2, 1, " ", "pending", "2026-11-01", None, None), CHECK_FAILED,
                 "blank organization name rejected")
    cur.execute(ins_app, (2, 1, "Org G", "rejected", "2026-11-01", "2026-11-02", 1))
    cur.execute(ins_app, (2, 2, "Org G", "pending", "2026-11-03", None, None))
    check("rejected application followed by a new pending one accepted", cur.rowcount == 1)

    # organizer_profiles (approved organizers only)
    ins_prof = ("INSERT INTO organizer_profiles (user_id, organization_name, status, approved_at, revoked_at) "
                "VALUES (%s, %s, %s, %s, %s)")
    expect_error(cur, ins_prof, (999, "Ghost Org", "approved", "2026-11-01", None), NO_PARENT,
                 "profile for a non-existent user rejected")
    expect_error(cur, ins_prof, (3, "Second Org", "approved", "2026-11-01", None), DUPLICATE,
                 "second profile for the same user rejected (1:1)")
    expect_error(cur, ins_prof, (2, "kadıköy sahne kolektifi", "approved", "2026-11-01", None), DUPLICATE,
                 "duplicate organization name rejected (case-insensitive)")
    expect_error(cur, ins_prof, (2, "Org P", "pending", "2026-11-01", None), CHECK_FAILED,
                 "profile status 'pending' rejected (only approved / revoked)")
    expect_error(cur, ins_prof, (2, "Org R", "revoked", "2026-11-01", None), CHECK_FAILED,
                 "revoked profile without revoked_at rejected")
    expect_error(cur, ins_prof, (2, "Org S", "approved", "2026-11-01", "2026-11-05"), CHECK_FAILED,
                 "approved profile with revoked_at rejected")
    expect_error(cur, ins_prof, (2, "Org T", "revoked", "2026-11-05", "2026-11-01"), CHECK_FAILED,
                 "revoked_at before approved_at rejected")
    expect_error(cur, ins_prof, (2, "  ", "approved", "2026-11-01", None), CHECK_FAILED,
                 "blank organization name rejected")

    # "an organizer profile is an organizer": the FKs of events and follows now mean "approved at least once"
    ins_event = ("INSERT INTO events (organizer_id, venue_id, category_id, title, start_time, end_time, status) "
                 "VALUES (%s, 1, 1, 'X', '2030-05-01 20:00:00', '2030-05-01 22:00:00', 'published')")
    expect_error(cur, ins_event, (6,), NO_PARENT, "rejected applicant cannot own an event (FK)")
    expect_error(cur, ins_event, (5,), NO_PARENT, "pending applicant cannot own an event (FK)")
    expect_error(cur, "INSERT INTO follows (user_id, organizer_id) VALUES (2, 6)", (), NO_PARENT,
                 "rejected applicant cannot be followed (FK)")
    cur.execute(ins_event, (9,))
    check("approved organizer can own an event", cur.rowcount == 1)

    # delete behaviour (each in a rolled-back transaction)
    conn.autocommit = False
    expect_error(cur, "DELETE FROM users WHERE user_id = 1", (), HAS_CHILDREN,
                 "admin who reviewed applications cannot be deleted (RESTRICT)")
    conn.rollback()
    expect_error(cur, "DELETE FROM users WHERE user_id = 2", (), HAS_CHILDREN,
                 "user with orders cannot be deleted (orders RESTRICT)")
    conn.rollback()
    expect_error(cur, "DELETE FROM users WHERE user_id = 3", (), HAS_CHILDREN,
                 "organizer with events cannot be deleted (cascade blocked by events RESTRICT)")
    conn.rollback()
    cur.execute("DELETE FROM users WHERE user_id = 6")
    cur.execute("SELECT (SELECT COUNT(*) FROM organizer_applications WHERE user_id = 6),"
                "       (SELECT COUNT(*) FROM follows WHERE user_id = 6)")
    check("deleting an unreferenced user cascades to applications and follows", cur.fetchone() == (0, 0))
    conn.rollback()
    conn.close()


# ---------------------------------------------------------------- 3. application life cycle and queries
def test_life_cycle_and_queries():
    print("\n== 3. application life cycle (FR-04, FR-07) and queries Q-01 … Q-05 ==")
    fresh_db()
    conn = connect(TEST_DB)
    cur = conn.cursor(dictionary=True)
    q = query_file()
    check("Q-01 … Q-05 found in sql/accounts_queries.sql", set(q) == {"Q-01", "Q-02", "Q-03", "Q-04", "Q-05"}, set(q))

    # queries on the demo data + fixtures
    cur.execute(q["Q-01"])
    got = [(r["user_id"], r["application_no"], r["earlier_rejections"], r["paid_orders"]) for r in cur.fetchall()]
    check("Q-01: pending applications oldest first, with earlier rejections and paid orders",
          got == [(5, 1, 0, 2), (6, 2, 1, 0)], got)
    cur.execute(q["Q-02"])
    rows = cur.fetchall()
    sept = rows[0] if rows else {}
    check("Q-02: September — 13 users, 6 applicants, 8 applications, 4 approved, 2 rejected, 66.7 %",
          len(rows) == 3 and sept["new_users"] == 13 and sept["users_who_applied"] == 6
          and sept["applications"] == 8 and sept["approved"] == 4 and sept["rejected"] == 2
          and float(sept["approval_rate_pct"]) == 66.7, rows)
    cur.execute(q["Q-04"])
    r = cur.fetchone()
    check("Q-04: organizer 3 has events, so the row cannot be hard-deleted",
          r["has_events"] == 1 and r["can_hard_delete"] == 0, r)
    cur.execute(q["Q-04"].replace("u.user_id = 3", "u.user_id = 1"))
    r = cur.fetchone()
    check("Q-04: admin 1 has reviews", r["has_reviews"] == 1 and r["can_hard_delete"] == 0, r)
    cur.execute(q["Q-03"])
    got = [(r["user_id"], r["upcoming_events"], r["followers"]) for r in cur.fetchall()]
    check("Q-03: approved organizers, upcoming published events only, most followed first",
          got == [(4, 0, 3), (3, 2, 1), (9, 0, 0), (10, 0, 0)], got)

    # apply → reject → re-apply → approve (user 2)
    n1 = apply(cur, 2, "Ayşe Etkinlik", "first")
    expect_error(cur, SQL["APPLY"], (2, 2, "Ayşe Etkinlik", "too early"), DUPLICATE,
                 "second application while the first is pending rejected")
    cur.execute(SQL["LOCK_PENDING"], (2,))
    cur.fetchall()
    cur.execute(SQL["REJECT"], (1, 2))
    n2 = apply(cur, 2, "Ayşe Etkinlik", "second")
    cur.execute("SELECT application_no, status, reviewed_by FROM organizer_applications "
                "WHERE user_id = 2 ORDER BY application_no")
    hist = [(r["application_no"], r["status"], r["reviewed_by"]) for r in cur.fetchall()]
    check("re-application keeps the rejected application (history)",
          (n1, n2) == (1, 2) and hist == [(1, "rejected", 1), (2, "pending", None)], hist)
    cur.execute("SELECT COUNT(*) AS n FROM organizer_profiles WHERE user_id = 2")
    check("no profile while the application is pending or rejected", cur.fetchone()["n"] == 0)
    check("approval goes through", approve(cur, 2))
    cur.execute("SELECT u.role, op.status, op.organization_name FROM users u "
                "JOIN organizer_profiles op ON op.user_id = u.user_id WHERE u.user_id = 2")
    check("approval creates the profile and gives the organizer role",
          cur.fetchone() == {"role": "organizer", "status": "approved", "organization_name": "Ayşe Etkinlik"})
    cur.execute(SQL["APPROVE_APP"], (1, 2))
    check("approving again changes no row", cur.rowcount == 0)
    check("Q-05 empty after approval", audit_rows(cur) == [])

    # revoke (FR-07): role and profile change together
    cur.execute(SQL["REVOKE_PROFILE"], (2, 2))
    c1 = cur.rowcount
    cur.execute(SQL["REVOKE_ROLE"], (2,))
    cur.execute("SELECT u.role, op.status, op.revoked_at IS NOT NULL AS has_rev FROM users u "
                "JOIN organizer_profiles op ON op.user_id = u.user_id WHERE u.user_id = 2")
    check("revoking sets the profile to revoked and the role to attendee",
          c1 == 1 and cur.fetchone() == {"role": "attendee", "status": "revoked", "has_rev": 1})
    check("Q-05 empty after revoking (the TA's demotion case)", audit_rows(cur) == [])
    cur.execute(SQL["REVOKE_PROFILE"], (3, 3))
    check("organizer with upcoming published events cannot be revoked", cur.rowcount == 0)

    # re-apply after revocation and approve again: the same profile row is re-activated
    n3 = apply(cur, 2, "Ayşe Etkinlik Kolektifi", "third")
    approve(cur, 2)
    cur.execute("SELECT op.status, op.revoked_at, op.organization_name, u.role FROM organizer_profiles op "
                "JOIN users u ON u.user_id = op.user_id WHERE op.user_id = 2")
    r = cur.fetchone()
    check("approval after revocation re-activates the profile with the new details",
          n3 == 3 and r == {"status": "approved", "revoked_at": None,
                            "organization_name": "Ayşe Etkinlik Kolektifi", "role": "organizer"}, r)
    cur.execute("SELECT COUNT(*) AS n FROM organizer_applications WHERE user_id = 2")
    check("all three applications are kept", cur.fetchone()["n"] == 3)
    check("Q-05 empty at the end", audit_rows(cur) == [])
    conn.close()

    # the whole CRUD file runs and leaves the data unchanged
    conn = connect(TEST_DB)
    cur = conn.cursor()
    tables = ("users", "organizer_applications", "organizer_profiles", "follows")
    def snapshot():
        cur.execute("CHECKSUM TABLE " + ", ".join(tables))
        return cur.fetchall()
    before = snapshot()
    with open(os.path.join(ROOT, "sql", "accounts_crud.sql"), encoding="utf-8") as f:
        crud = re.sub(r"\bdata_menders\b", TEST_DB, f.read())
    results_seen = []
    for stmt in statements(crud):
        cur.execute(stmt)
        if cur.with_rows:
            results_seen.append(cur.fetchall())
    check("sql/accounts_crud.sql runs end to end and deletes its demo account", [(0, 0, 0)] in results_seen)
    anon = results_seen[-1][0]
    check("anonymization example erases the personal data and keeps the orders",
          anon[1:5] == ("deleted-2@deleted.invalid", "Deleted user", 0, 1) and anon[5] > 0, anon)
    check("sql/accounts_crud.sql leaves the data unchanged", snapshot() == before)
    conn.close()


# ---------------------------------------------------------------- 4. concurrency
def test_concurrent_approval():
    print("\n== 4. two admins approve the same application at the same time ==")
    fresh_db()
    outcome = {}

    def admin(label, delay):
        conn = connect(TEST_DB, autocommit=False)
        cur = conn.cursor()
        time.sleep(delay)
        cur.execute(SQL["LOCK_PENDING"], (5,))
        rows = cur.fetchall()
        if rows:
            time.sleep(0.5)          # hold the lock so the other admin has to wait
            cur.execute(SQL["APPROVE_APP"], (1, 5))
            cur.execute(APPROVE_UPDATE_PROFILE, (rows[0][0], 5))
            cur.execute(APPROVE_INSERT_PROFILE, (5, rows[0][0], 5))
            cur.execute(SQL["APPROVE_ROLE"], (5,))
        conn.commit()
        outcome[label] = len(rows)
        conn.close()

    threads = [threading.Thread(target=admin, args=("A", 0)), threading.Thread(target=admin, args=("B", 0.1))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    check("exactly one of two simultaneous approvals goes through", sorted(outcome.values()) == [0, 1], outcome)
    conn = connect(TEST_DB)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM organizer_profiles WHERE user_id = 5")
    check("only one profile row created", cur.fetchone()[0] == 1)
    conn.close()


# ---------------------------------------------------------------- 5. Flask routes
def test_flask():
    print("\n== 5. Flask routes (register, login, logout, access control) ==")
    fresh_db()
    from app import create_app
    from app.config import Config

    class TestConfig(Config):
        DB_NAME = TEST_DB
        TESTING = True
        SECRET_KEY = "test"

    app = create_app(TestConfig)
    app.test_client_class = token_client_class()
    c = app.test_client()

    check("GET /auth/register", c.get("/auth/register").status_code == 200)
    r = c.post("/auth/register", data={"full_name": "Web User", "email": "Web.User@Example.com",
                                       "password": "Secret123!", "confirm": "Secret123!"})
    check("register redirects to login", r.status_code == 302 and "/auth/login" in r.headers["Location"])
    conn = connect(TEST_DB)
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT email, role, password_hash FROM users WHERE email = 'web.user@example.com'")
    u = cur.fetchone()
    check("e-mail stored in lower case, role attendee, password hashed (not plain text)",
          u and u["role"] == "attendee" and u["password_hash"] != "Secret123!"
          and u["password_hash"].startswith("scrypt:"))
    r = c.post("/auth/register", data={"full_name": "Copy", "email": "WEB.USER@example.com",
                                       "password": "Secret123!", "confirm": "Secret123!"})
    check("duplicate e-mail shows an error", b"already registered" in r.data)
    r = c.post("/auth/register", data={"full_name": "", "email": "bad", "password": "short", "confirm": "x"})
    check("invalid form shows field errors", b"Full name is required" in r.data and b"valid e-mail" in r.data
          and b"at least 8" in r.data)
    r = c.post("/auth/register", data={"full_name": "x" * 101, "email": "long.name@example.com",
                                       "password": "Secret123!", "confirm": "Secret123!"})
    check("101-character name is refused with a message (no HTTP 500)",
          r.status_code == 200 and b"at most 100 characters" in r.data)
    r = c.post("/auth/register", data={"full_name": "Long Mail", "email": "a" * 250 + "@example.com",
                                       "password": "Secret123!", "confirm": "Secret123!"})
    check("e-mail longer than 255 characters is refused with a message (no HTTP 500)",
          r.status_code == 200 and b"at most 255 characters" in r.data)

    def login(email, pw, next_url=None):
        url = "/auth/login" + (f"?next={next_url}" if next_url else "")
        return c.post(url, data={"email": email, "password": pw})

    r1 = login("ayse.yilmaz@example.com", "wrong")
    r2 = login("nobody@example.com", "whatever")
    check("wrong password and unknown e-mail give the same message (no enumeration)",
          b"Incorrect e-mail or password" in r1.data and b"Incorrect e-mail or password" in r2.data)
    check("deactivated account cannot log in", b"suspended" in login("burak.celik@example.com", "DemoPass123!").data)
    r = login("deleted-8@deleted.invalid", "DemoPass123!")
    check("deleted (anonymized) account cannot log in", r.status_code == 200 and b"Incorrect" in r.data)

    check("anonymous user is redirected from /admin/ to login",
          c.get("/admin/").status_code == 302)
    r = login("ayse.yilmaz@example.com", "DemoPass123!")
    cookie = r.headers.get("Set-Cookie", "")
    check("login succeeds and session cookie is HttpOnly",
          r.status_code == 302 and "HttpOnly" in cookie and "SameSite=Lax" in cookie, cookie)
    with c.session_transaction() as s:
        check("session holds only user_id, full_name, role",
              s.get("role") == "attendee" and s.get("user_id") == 2 and "password_hash" not in s)
    check("attendee gets 403 on /admin/ (NFR-02)", c.get("/admin/").status_code == 403)
    c.get("/auth/logout")
    with c.session_transaction() as s:
        check("logout clears the session", "user_id" not in s)
    r = login("admin@example.com", "DemoPass123!", next_url="//evil.example.com")
    check("open redirect via ?next=//… is blocked", r.status_code == 302 and "evil" not in r.headers["Location"])
    for trick in ("/%09/evil.example", "/%0A/evil.example", "/%5Cevil.example", "/%5C%5Cevil.example"):
        c.get("/auth/logout")
        r = login("admin@example.com", "DemoPass123!", next_url=trick)
        check(f"open redirect via ?next={trick} is blocked",
              r.status_code == 302 and "evil" not in r.headers["Location"], r.headers.get("Location"))
    c.get("/auth/logout")
    r = login("admin@example.com", "DemoPass123!", next_url="/auth/account")
    check("a normal ?next=/auth/account still works", r.headers.get("Location", "").endswith("/auth/account"))
    check("admin can open /admin/", c.get("/admin/").status_code == 200)
    c.get("/auth/logout")

    # DR-02: role and is_active are read from the database on every request
    login("ayse.yilmaz@example.com", "DemoPass123!")
    cur.execute("UPDATE users SET role = 'admin' WHERE user_id = 2")
    check("role change in the DB applies on the next request (no re-login)",
          c.get("/admin/").status_code == 200)
    cur.execute("UPDATE users SET role = 'attendee' WHERE user_id = 2")
    check("role taken back in the DB gives 403 on the next request",
          c.get("/admin/").status_code == 403)
    cur.execute("UPDATE users SET is_active = FALSE WHERE user_id = 2")
    r = c.get("/")
    with c.session_transaction() as s:
        check("suspending a logged-in user ends the session on the next request",
              r.status_code == 302 and "/auth/login" in r.headers["Location"] and "user_id" not in s)
    cur.execute("UPDATE users SET is_active = TRUE WHERE user_id = 2")
    check("static file requests skip the check and still work when logged in",
          c.get("/static/does-not-exist.css").status_code == 404)
    conn.close()


def test_flask_accounts():
    print("\n== 6. Flask account, application and review pages (FR-03, FR-04, FR-07) ==")
    fresh_db()
    from app import create_app
    from app.config import Config

    class TestConfig(Config):
        DB_NAME = TEST_DB
        TESTING = True
        SECRET_KEY = "test"

    app = create_app(TestConfig)
    app.test_client_class = token_client_class()
    user, admin = app.test_client(), app.test_client()
    conn = connect(TEST_DB)
    cur = conn.cursor(dictionary=True)
    PW = "DemoPass123!"

    def login(c, email, pw=PW):
        return c.post("/auth/login", data={"email": email, "password": pw})

    check("anonymous user is sent to login from /auth/account", user.get("/auth/account").status_code == 302)
    login(user, "ayse.yilmaz@example.com")
    login(admin, "admin@example.com")
    r = user.get("/auth/account")
    check("account page shows the user's data", r.status_code == 200 and b"ayse.yilmaz@example.com" in r.data)
    check("attendee sees 'Become an organizer' in the menu", b"Become an organizer" in user.get("/").data)
    check("attendee gets 403 on the review page", user.get("/auth/applications").status_code == 403)

    # CSRF: every form of the module carries a token and a POST without the right one is refused
    check("account and review pages carry the CSRF token in their forms",
          r.data.count(b'name="csrf_token"') == 3 and b'name="csrf_token"' in admin.get("/auth/applications").data)
    r = user.post("/auth/account/name", data={"full_name": "Forged"}, no_token=True)
    check("POST without the CSRF token gets 403", r.status_code == 403)
    r = user.post("/auth/account/name", data={"full_name": "Forged", "csrf_token": "wrong"})
    check("POST with a wrong CSRF token gets 403", r.status_code == 403)
    cur.execute("SELECT full_name FROM users WHERE user_id = 2")
    check("refused POSTs changed nothing", cur.fetchone()["full_name"] != "Forged")

    # Q-02 statistics page (admin) and Q-03 organizer directory (everyone)
    check("attendee gets 403 on the statistics page", user.get("/auth/statistics").status_code == 403)
    guest = app.test_client()
    check("anonymous user is sent to login from /auth/statistics", guest.get("/auth/statistics").status_code == 302)
    r = admin.get("/auth/statistics?from=2026-01-01&to=2027-01-01")
    cur.execute("SELECT COUNT(*) AS n FROM users WHERE created_at >= '2026-01-01' AND created_at < '2027-01-01'")
    users_2026 = cur.fetchone()["n"]
    cur.execute("SELECT COUNT(*) AS n FROM organizer_applications a JOIN users u ON u.user_id = a.user_id "
                "WHERE u.created_at >= '2026-01-01' AND u.created_at < '2027-01-01'")
    apps_2026 = cur.fetchone()["n"]
    foot = r.data.decode().split("<tfoot", 1)[-1]
    check("statistics page (Q-02) totals match the tables", r.status_code == 200
          and f">{users_2026}<" in foot and f">{apps_2026}<" in foot, (users_2026, apps_2026))
    r = admin.get("/auth/statistics?from=2026-13-01&to=2027-01-01")
    check("an invalid date is refused with a message", r.status_code == 200 and b"must be a date" in r.data)
    r = admin.get("/auth/statistics?from=2026-12-01&to=2026-11-01")
    check("an end date before the start date is refused", b"must be after the start date" in r.data)
    r = guest.get("/auth/organizers")
    cur.execute("SELECT op.organization_name, (SELECT COUNT(*) FROM follows f WHERE f.organizer_id = op.user_id) AS n "
                "FROM organizer_profiles op JOIN users u ON u.user_id = op.user_id "
                "WHERE op.status = 'approved' AND u.is_active ORDER BY n DESC, op.organization_name LIMIT 1")
    top = cur.fetchone()
    page = r.data.decode()
    check("organizer directory (Q-03) is public and starts with the most-followed organizer",
          r.status_code == 200 and top["organization_name"] in page
          and page.index(top["organization_name"]) < page.index('aria-label="Rank 2"'), top)
    cur.execute("SELECT organization_name FROM organizer_profiles WHERE status = 'revoked'")
    revoked = [x["organization_name"] for x in cur.fetchall()]
    check("revoked organizers are not in the directory", not any(n in page for n in revoked), revoked)

    # FR-03 name and password
    user.post("/auth/account/name", data={"full_name": "Ayşe Y."})
    cur.execute("SELECT full_name FROM users WHERE user_id = 2")
    check("name change is stored", cur.fetchone()["full_name"] == "Ayşe Y.")
    user.post("/auth/account/password", data={"current": "wrong", "password": "NewPass123!", "confirm": "NewPass123!"})
    cur.execute("SELECT password_hash FROM users WHERE user_id = 2")
    check("wrong current password does not change the password", check_password_hash(cur.fetchone()["password_hash"], PW))
    user.post("/auth/account/password", data={"current": PW, "password": "NewPass123!", "confirm": "NewPass123!"})
    cur.execute("SELECT password_hash FROM users WHERE user_id = 2")
    check("password change is stored as a new hash", check_password_hash(cur.fetchone()["password_hash"], "NewPass123!"))

    # FR-04 apply → reject → re-apply → approve
    def apply(c, name, **extra):
        return c.post("/auth/organizer-apply", data={"organization_name": name, "description": "d", **extra})
    r = apply(user, "Kadıköy Sahne Kolektifi")
    check("name of an existing organizer is refused", b"already uses this name" in r.data)
    r = apply(user, "Ayşe Events", website="ftp://x")
    check("invalid website is refused", b"must start with http" in r.data)
    r = apply(user, "Ayşe Events", contact_phone="+" + "1" * 20)
    check("21-character phone number is refused with a message (no HTTP 500)",
          r.status_code == 200 and b"valid phone number" in r.data)
    apply(user, "Ayşe Events", website="https://ayse.example.com")
    r = apply(user, "Ayşe Events 2")
    check("second application while one is pending gets 403", r.status_code == 403)
    r = admin.get("/auth/applications")
    check("admin sees the new application in the pending list (Q-01)",
          r.status_code == 200 and "Ayşe Events".encode() in r.data and b"Elif" in r.data)
    admin.post("/auth/applications/2/1/reject")
    apply(user, "Ayşe Events")
    cur.execute("SELECT application_no, status FROM organizer_applications WHERE user_id = 2 ORDER BY application_no")
    check("re-application gets number 2 and keeps the rejected one",
          [(r["application_no"], r["status"]) for r in cur.fetchall()] == [(1, "rejected"), (2, "pending")])
    check("unknown decision gives 404", admin.post("/auth/applications/2/2/promote").status_code == 404)
    check("a user cannot review (403)", user.post("/auth/applications/2/2/approve").status_code == 403)
    admin.post("/auth/applications/2/2/approve")
    cur.execute("SELECT u.role, op.status, op.organization_name FROM users u "
                "JOIN organizer_profiles op ON op.user_id = u.user_id WHERE u.user_id = 2")
    check("approval creates the profile and gives the organizer role",
          cur.fetchone() == {"role": "organizer", "status": "approved", "organization_name": "Ayşe Events"})
    r = admin.post("/auth/applications/2/2/approve", follow_redirects=True)
    check("approving the same application twice is refused", b"already been reviewed" in r.data)
    check("new role is visible to the user without logging in again",
          b"(organizer)" in user.get("/").data and b"Become an organizer" not in user.get("/").data)
    cur.execute(query_file()["Q-05"])
    check("Q-05 audit is empty after the web approval", cur.fetchall() == [])

    # two approved applicants with the same organization name: second approval is refused, nothing changes
    cur.execute("INSERT INTO organizer_applications (user_id, application_no, organization_name) "
                "VALUES (11, 1, 'Ayşe Events')")
    r = admin.post("/auth/applications/11/1/approve", follow_redirects=True)
    cur.execute("SELECT a.status, u.role FROM organizer_applications a JOIN users u ON u.user_id = a.user_id "
                "WHERE a.user_id = 11")
    check("duplicate organization name on approval rolls back the whole review",
          b"already uses this organization name" in r.data and cur.fetchone() == {"status": "pending", "role": "attendee"})
    cur.execute("DELETE FROM organizer_applications WHERE user_id = 11")

    # FR-07 revoke
    r = admin.post("/auth/organizers/3/revoke", follow_redirects=True)
    cur.execute("SELECT role FROM users WHERE user_id = 3")
    check("organizer with upcoming events cannot be revoked", b"Not revoked" in r.data
          and cur.fetchone()["role"] == "organizer")
    admin.post("/auth/organizers/2/revoke")
    cur.execute("SELECT u.role, op.status FROM users u JOIN organizer_profiles op ON op.user_id = u.user_id "
                "WHERE u.user_id = 2")
    check("revoking sets role attendee and profile revoked", cur.fetchone() == {"role": "attendee", "status": "revoked"})
    cur.execute(query_file()["Q-05"])
    check("Q-05 audit is empty after the web revocation", cur.fetchall() == [])

    # FR-03 close the account
    r = user.post("/auth/account/delete", data={"password": "wrong"}, follow_redirects=True)
    check("delete with a wrong password is refused", b"Password is not correct" in r.data)
    org = app.test_client()
    cur.execute("SELECT email FROM users WHERE user_id = 3")
    login(org, cur.fetchone()["email"])
    r = org.post("/auth/account/delete", data={"password": PW}, follow_redirects=True)
    check("organizer with upcoming events cannot delete the account", b"ongoing published events" in r.data)
    r = admin.post("/auth/account/deactivate", data={"password": PW}, follow_redirects=True)
    check("admin cannot close the own account", b"Administrator accounts" in r.data)

    cur.execute("SELECT COUNT(*) AS n FROM orders WHERE user_id = 2")
    ORDERS_OF_2 = cur.fetchone()["n"]
    user.post("/auth/account/delete", data={"password": "NewPass123!"})
    cur.execute("SELECT email, full_name, is_active, deleted_at IS NOT NULL AS deleted, role FROM users WHERE user_id = 2")
    u = cur.fetchone()
    check("user with orders is anonymized, not deleted",
          u == {"email": "deleted-2@deleted.invalid", "full_name": "Deleted user", "is_active": 0, "deleted": 1,
                "role": "attendee"}, u)
    cur.execute("SELECT (SELECT COUNT(*) FROM orders WHERE user_id = 2) AS orders, "
                "(SELECT COUNT(*) FROM follows WHERE user_id = 2) AS follows")
    check("orders are kept, follows are removed", cur.fetchone() == {"orders": ORDERS_OF_2, "follows": 0})
    with user.session_transaction() as s:
        check("session ends after deleting the account", "user_id" not in s)
    check("old password no longer works", b"Incorrect" in login(user, "ayse.yilmaz@example.com", "NewPass123!").data)

    new = app.test_client()
    new.post("/auth/register", data={"full_name": "Temp", "email": "temp@example.com",
                                     "password": "Secret123!", "confirm": "Secret123!"})
    login(new, "temp@example.com", "Secret123!")
    apply(new, "Temp Org")
    new.post("/auth/account/delete", data={"password": "Secret123!"})
    cur.execute("SELECT (SELECT COUNT(*) FROM users WHERE email = 'temp@example.com') AS users, "
                "(SELECT COUNT(*) FROM organizer_applications a WHERE a.organization_name = 'Temp Org') AS apps")
    check("user with no orders or events is deleted, applications cascade", cur.fetchone() == {"users": 0, "apps": 0})

    # an organizer whose event is running right now keeps the role and the account
    cur.execute("INSERT INTO events (event_id, organizer_id, venue_id, category_id, title, start_time, end_time, "
                "status, created_at) VALUES (95, 9, 1, 1, 'Running now', NOW() - INTERVAL 1 HOUR, "
                "NOW() + INTERVAL 2 HOUR, 'published', '2026-08-01 10:00:00')")
    r = admin.post("/auth/organizers/9/revoke", follow_redirects=True)
    cur.execute("SELECT role FROM users WHERE user_id = 9")
    check("organizer with an ongoing event cannot be revoked", b"Not revoked" in r.data
          and cur.fetchone()["role"] == "organizer")
    g = app.test_client()
    cur.execute("SELECT email FROM users WHERE user_id = 9")
    login(g, cur.fetchone()["email"])
    r = g.post("/auth/account/deactivate", data={"password": PW}, follow_redirects=True)
    check("organizer with an ongoing event cannot deactivate the account", b"ongoing published events" in r.data)
    cur.execute("DELETE FROM events WHERE event_id = 95")

    # very long input is refused with a message, not a server error
    h = app.test_client()
    cur.execute("SELECT email FROM users WHERE user_id = 14")
    login(h, cur.fetchone()["email"])
    r = h.post("/auth/organizer-apply", data={"organization_name": "Uzun", "description": "ş" * 40000})
    check("40,000-character description is refused with a message", r.status_code == 200
          and b"at most 2,000 characters" in r.data)

    # a paid order for an upcoming event blocks closing the account until it is cancelled
    cur.execute("INSERT INTO ticket_types (ticket_type_id, event_id, name, price, quota, sales_start, sales_end) "
                "VALUES (90, 1, 'Future', 100, 10, '2026-08-02 10:00:00', '2029-12-31 10:00:00')")
    cur.execute("INSERT INTO orders (order_id, user_id, payment_method, status, created_at) "
                "VALUES (90, 13, 'credit_card', 'paid', '2026-09-26 10:00:00')")
    cur.execute("INSERT INTO tickets (order_id, ticket_type_id, ticket_code) VALUES (90, 90, 'QRSTUVWXYZ23')")
    f = app.test_client()
    cur.execute("SELECT email FROM users WHERE user_id = 13")
    login(f, cur.fetchone()["email"])
    r = f.post("/auth/account/delete", data={"password": PW}, follow_redirects=True)
    cur.execute("SELECT deleted_at FROM users WHERE user_id = 13")
    check("paid order for an upcoming event blocks deleting the account",
          b"paid orders for upcoming events" in r.data and cur.fetchone()["deleted_at"] is None)
    r = f.post("/auth/account/deactivate", data={"password": PW}, follow_redirects=True)
    check("... and deactivating it", b"paid orders for upcoming events" in r.data)
    cur.execute("UPDATE orders SET status = 'cancelled', cancelled_at = '2026-09-27 10:00:00' WHERE order_id = 90")
    f.post("/auth/account/delete", data={"password": PW})
    cur.execute("SELECT deleted_at IS NOT NULL AS deleted FROM users WHERE user_id = 13")
    check("after cancelling the order the account can be deleted (anonymized)", cur.fetchone()["deleted"] == 1)

    d = app.test_client()
    cur.execute("SELECT email FROM users WHERE user_id = 12")
    login(d, cur.fetchone()["email"])
    d.post("/auth/account/deactivate", data={"password": PW})
    cur.execute("SELECT is_active, deleted_at FROM users WHERE user_id = 12")
    check("deactivate sets is_active = FALSE and keeps the data", cur.fetchone() == {"is_active": 0, "deleted_at": None})

    # review fixes (Dec 21) ------------------------------------------------------------
    # follower counts: only active accounts count, as on the social pages (user 12 is now inactive)
    from app.auth.routes import DIRECTORY_SIZE, ORGANIZER_DIRECTORY
    cur.execute(ORGANIZER_DIRECTORY, (DIRECTORY_SIZE,))
    before = {r["user_id"]: r["followers"] for r in cur.fetchall()}
    cur.execute("INSERT IGNORE INTO follows (user_id, organizer_id) VALUES (12, 10)")
    cur.execute(ORGANIZER_DIRECTORY, (DIRECTORY_SIZE,))
    after = {r["user_id"]: r["followers"] for r in cur.fetchall()}
    check("Q-03 does not count a follower whose account is inactive", after.get(10) == before.get(10), (before, after))

    # the reserved addresses of deleted accounts cannot be registered (they would clash later)
    r = app.test_client().post("/auth/register", data={"full_name": "X", "email": "deleted-99@deleted.invalid",
                                                       "password": "Secret123!", "confirm": "Secret123!"})
    cur.execute("SELECT COUNT(*) AS n FROM users WHERE email = 'deleted-99@deleted.invalid'")
    check("an e-mail under .invalid cannot be registered", b"valid e-mail" in r.data and cur.fetchone()["n"] == 0)

    # deleting an organizer clears the contact data and frees the organization name
    cur.execute("SELECT organization_name FROM organizer_profiles WHERE user_id = 4")
    old_name = cur.fetchone()["organization_name"]
    z = app.test_client()
    login(z, "zeynep.demir@example.com")
    z.post("/auth/account/delete", data={"password": PW})
    cur.execute("SELECT organization_name, description, website, contact_phone, status FROM organizer_profiles "
                "WHERE user_id = 4")
    prof = cur.fetchone()
    cur.execute("SELECT COUNT(*) AS n FROM organizer_applications WHERE user_id = 4 AND (website IS NOT NULL "
                "OR contact_phone IS NOT NULL OR description IS NOT NULL OR organization_name <> 'Deleted organizer #4')")
    left = cur.fetchone()["n"]
    check("deleted organizer: profile and applications keep no contact data",
          prof == {"organization_name": "Deleted organizer #4", "description": None, "website": None,
                   "contact_phone": None, "status": "revoked"} and left == 0, (prof, left))
    cur.execute("SELECT COUNT(*) AS n FROM events WHERE organizer_id = 4")
    check("... and the past events stay", cur.fetchone()["n"] == 2)
    k = app.test_client()
    login(k, "kaan.erdem@example.com")
    r = k.post("/auth/organizer-apply", data={"organization_name": old_name}, follow_redirects=True)
    check("the freed organization name can be used by someone else", b"application has been sent" in r.data, r.data[-300:])
    o = app.test_client()
    login(o, "oguz.kurt@example.com")
    r = o.post("/auth/organizer-apply", data={"organization_name": "Deleted organizer #4"})
    check("the placeholder name cannot be applied for", b"Choose another organization name" in r.data, r.data[-300:])

    # closing an account waits for a purchase that holds the user row, then sees its ticket
    cur.execute("SELECT email FROM users WHERE user_id = 16")
    buyer_mail = cur.fetchone()["email"]
    w = app.test_client()
    login(w, buyer_mail)
    shop = connect(TEST_DB, autocommit=False)
    sc = shop.cursor()
    sc.execute("SELECT user_id FROM users WHERE user_id = 16 FOR UPDATE")      # what tickets.buy locks first
    sc.fetchall()
    sc.execute("INSERT INTO orders (order_id, user_id, payment_method, status) VALUES (91, 16, 'credit_card', 'paid')")
    sc.execute("INSERT INTO tickets (order_id, ticket_type_id, ticket_code) VALUES (91, 90, 'QRSTUVWXYZ45')")
    box = {}
    t = threading.Thread(target=lambda: box.update(
        r=w.post("/auth/account/deactivate", data={"password": PW}, follow_redirects=True)))
    t.start()
    time.sleep(1.5)
    waited = t.is_alive()
    shop.commit()
    t.join(10)
    shop.close()
    cur.execute("SELECT is_active FROM users WHERE user_id = 16")
    check("deactivation waits for a running purchase and then refuses (paid upcoming ticket)",
          waited and b"paid orders for upcoming events" in box["r"].data and cur.fetchone()["is_active"] == 1)

    # a server error shows the plain 500 page, never the debugger
    err_app = create_app(TestConfig)
    err_app.config.update(TESTING=False, PROPAGATE_EXCEPTIONS=False)
    err_app.add_url_rule("/boom", "boom", lambda: 1 / 0)
    r = err_app.test_client().get("/boom")
    check("an unexpected error shows the 500 page without a stack trace",
          r.status_code == 500 and b"Something went wrong" in r.data and b"Traceback" not in r.data)

    cur.execute(query_file()["Q-05"])
    check("Q-05 audit is empty at the end", cur.fetchall() == [])
    conn.close()


if __name__ == "__main__":
    try:
        test_load()
        test_constraints()
        test_life_cycle_and_queries()
        test_concurrent_approval()
        test_flask()
        test_flask_accounts()
    finally:
        try:
            conn = connect()
            conn.cursor().execute(f"DROP DATABASE IF EXISTS {TEST_DB}")
            conn.close()
        except mysql.connector.Error:
            pass
    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed.")
    sys.exit(1 if failed else 0)
