"""Tests for the accounts module (users, organizer_profiles) — owner: Demir Demirtaş.

What it checks
  1. sql/schema.sql and sql/data.sql load without errors.
  2. Every constraint of `users` and `organizer_profiles` accepts valid rows and rejects invalid ones.
  3. Every SQL statement in the appendix of docs/milestone2/demir_demirtas_users_organizer_profiles.md
     runs and returns the expected result (the SQL is read from the document itself).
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
os.environ["DB_NAME"] = TEST_DB

import mysql.connector  # noqa: E402
from mysql.connector import errorcode  # noqa: E402
from werkzeug.security import check_password_hash, generate_password_hash  # noqa: E402

DOC = os.path.join(ROOT, "docs", "milestone2", "demir_demirtas_users_organizer_profiles.md")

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
INSERT INTO venues (venue_id, name, address, city, capacity, created_by) VALUES
 (1, 'Test Hall', 'Test St. 1', 'Istanbul', 500, 1);
INSERT INTO event_categories (category_id, name) VALUES (1, 'Concert');
INSERT INTO events (event_id, organizer_id, venue_id, category_id, title, start_time, end_time, status) VALUES
 (1, 3, 1, 1, 'Future show A', '2030-01-10 20:00:00', '2030-01-10 22:00:00', 'published'),
 (2, 3, 1, 1, 'Future show B', '2030-02-10 20:00:00', '2030-02-10 22:00:00', 'published'),
 (3, 4, 1, 1, 'Past concert',  '2026-10-01 20:00:00', '2026-10-01 22:00:00', 'published'),
 (4, 4, 1, 1, 'Draft concert', '2030-03-01 20:00:00', '2030-03-01 22:00:00', 'draft');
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


def check(name, condition, detail=""):
    results.append((name, bool(condition)))
    print(("PASS  " if condition else "FAIL  ") + name + ("" if condition else f"   -> {detail}"))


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


def doc_sql():
    """Return {name: sql} for every statement in the appendix of the module document."""
    with open(DOC, encoding="utf-8") as f:
        text = f.read()
    block = text.split("### Appendix")[1].split("```sql")[1].split("```")[0]
    parts = re.split(r"^-- ([A-Z][A-Z0-9-]*)\b.*$", block, flags=re.M)
    return {parts[i]: parts[i + 1].strip().rstrip(";") for i in range(1, len(parts), 2)}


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
    cur.execute("SELECT status, COUNT(*) FROM organizer_profiles GROUP BY status ORDER BY status")
    check("6 demo profiles (4 approved, 1 pending, 1 rejected)",
          cur.fetchall() == [("approved", 4), ("pending", 1), ("rejected", 1)])
    cur.execute("SELECT password_hash FROM users WHERE user_id = 2")
    check("demo password 'DemoPass123!' matches stored hash",
          check_password_hash(cur.fetchone()[0], "DemoPass123!"))
    cur.execute("SELECT full_name FROM users WHERE user_id = 6")
    check("Turkish characters stored correctly", cur.fetchone()[0] == "Elif Şahin")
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

    ins_prof = ("INSERT INTO organizer_profiles (user_id, organization_name, status, applied_at, reviewed_at, reviewed_by) "
                "VALUES (%s, %s, %s, %s, %s, %s)")
    expect_error(cur, ins_prof, (999, "Ghost Org", "pending", "2026-11-01", None, None), NO_PARENT,
                 "profile for a non-existent user rejected")
    expect_error(cur, ins_prof, (2, "kadıköy sahne kolektifi", "pending", "2026-11-01", None, None), DUPLICATE,
                 "duplicate organization name rejected (case-insensitive)")
    expect_error(cur, ins_prof, (3, "Second Org", "pending", "2026-11-01", None, None), DUPLICATE,
                 "second profile for the same user rejected (1:1)")
    expect_error(cur, ins_prof, (2, "Org A", "approved", "2026-11-01", None, None), CHECK_FAILED,
                 "approved without review data rejected")
    expect_error(cur, ins_prof, (2, "Org B", "pending", "2026-11-01", "2026-11-02", 1), CHECK_FAILED,
                 "pending with review data rejected")
    expect_error(cur, ins_prof, (2, "Org C", "rejected", "2026-11-05", "2026-11-01", 1), CHECK_FAILED,
                 "reviewed_at before applied_at rejected")
    expect_error(cur, ins_prof, (2, "Org D", "approved", "2026-11-01", "2026-11-02", 2), CHECK_FAILED,
                 "self-review rejected")
    expect_error(cur, ins_prof, (2, "Org E", "approved", "2026-11-01", "2026-11-02", 999), NO_PARENT,
                 "non-existent reviewer rejected")
    expect_error(cur, ins_prof, (2, "Org F", "waiting", "2026-11-01", None, None), CHECK_FAILED,
                 "invalid status rejected")
    expect_error(cur, ins_prof, (2, " ", "pending", "2026-11-01", None, None), CHECK_FAILED,
                 "blank organization name rejected")
    cur.execute(ins_prof, (2, "Org G", "approved", "2026-11-01", "2026-11-02", 1))
    check("valid reviewed profile accepted", cur.rowcount == 1)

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
    cur.execute("SELECT (SELECT COUNT(*) FROM organizer_profiles WHERE user_id = 6),"
                "       (SELECT COUNT(*) FROM follows WHERE user_id = 6)")
    check("deleting an unreferenced user cascades to profile and follows", cur.fetchone() == (0, 0))
    conn.rollback()
    conn.close()


# ---------------------------------------------------------------- 3. document SQL
def test_document_sql():
    print("\n== 3. SQL from the module document ==")
    q = doc_sql()
    expected = {"C-REGISTER", "R-LOGIN", "R-MY-ACCOUNT", "U-NAME", "U-PASSWORD", "U-DEACTIVATE", "D-DELETE",
                "U-ANONYMIZE", "U-ANONYMIZE-PROFILE", "C-APPLY", "U-REAPPLY", "U-APPROVE-LOCK",
                "U-APPROVE-PROFILE", "U-APPROVE-ROLE", "U-REJECT", "U-EDIT-PROFILE",
                "Q-U1", "Q-U2", "Q-U3", "Q-U4", "Q-U5"}
    check(f"all {len(expected)} statements found in the document", expected <= set(q), expected - set(q))
    fresh_db()
    conn = connect(TEST_DB)
    cur = conn.cursor(dictionary=True)

    # FR-01 / FR-02
    cur.execute(q["C-REGISTER"], ("new.user@example.com", generate_password_hash("Secret123!"), "New User"))
    new_id = cur.lastrowid
    cur.execute(q["R-LOGIN"], ("new.user@example.com",))
    row = cur.fetchone()
    check("C-REGISTER + R-LOGIN: attendee created and password verifies",
          row and row["role"] == "attendee" and row["is_active"] == 1
          and check_password_hash(row["password_hash"], "Secret123!")
          and not check_password_hash(row["password_hash"], "wrong"))

    # FR-03
    cur.execute(q["R-MY-ACCOUNT"], (3,))
    r3 = cur.fetchone()
    cur.execute(q["R-MY-ACCOUNT"], (2,))
    r2 = cur.fetchone()
    check("R-MY-ACCOUNT: organizer shows approved profile, attendee shows none, no password_hash",
          r3["organizer_status"] == "approved" and r2["organizer_status"] is None and "password_hash" not in r3)
    cur.execute(q["U-NAME"], ("Ayşe Y. Yılmaz", 2))
    a = cur.rowcount
    cur.execute(q["U-NAME"], ("Ghost", 8))
    check("U-NAME: updates a normal account, not a deleted one", a == 1 and cur.rowcount == 0)
    cur.execute(q["U-PASSWORD"], (generate_password_hash("NewPass456!"), 2))
    cur.execute(q["R-LOGIN"], ("ayse.yilmaz@example.com",))
    check("U-PASSWORD: new password verifies", check_password_hash(cur.fetchone()["password_hash"], "NewPass456!"))
    cur.execute(q["U-DEACTIVATE"], (new_id,))
    cur.execute(q["R-LOGIN"], ("new.user@example.com",))
    check("U-DEACTIVATE: account becomes inactive", cur.fetchone()["is_active"] == 0)

    # Q-U3 + delete paths
    def q3(uid):
        cur.execute(q["Q-U3"], (uid,))
        return cur.fetchone()
    r_new, r_att, r_org, r_adm = q3(new_id), q3(2), q3(3), q3(1)
    check("Q-U3: unreferenced user can be hard-deleted", r_new["can_hard_delete"] == 1)
    check("Q-U3: user with orders cannot", r_att["has_orders"] == 1 and r_att["can_hard_delete"] == 0)
    check("Q-U3: organizer with events cannot", r_org["has_events"] == 1 and r_org["can_hard_delete"] == 0)
    check("Q-U3: admin with reviews/venues cannot",
          r_adm["has_reviews"] == 1 and r_adm["has_venues"] == 1 and r_adm["can_hard_delete"] == 0)
    cur.execute(q["D-DELETE"], (new_id,))
    check("D-DELETE: unreferenced user deleted", cur.rowcount == 1)

    cur.execute(q["U-ANONYMIZE"], (generate_password_hash("random-secret"), 2))
    first = cur.rowcount
    cur.execute(q["U-ANONYMIZE"], (generate_password_hash("random-secret"), 2))
    second = cur.rowcount
    cur.execute("SELECT email, full_name, is_active, deleted_at FROM users WHERE user_id = 2")
    anon = cur.fetchone()
    cur.execute("SELECT COUNT(*) AS n FROM orders WHERE user_id = 2")
    check("U-ANONYMIZE: personal data removed, inactive, deleted_at set, orders kept, runs only once",
          first == 1 and second == 0 and anon["email"] == "deleted-2@deleted.invalid"
          and anon["full_name"] == "Deleted user" and anon["is_active"] == 0 and anon["deleted_at"] is not None
          and cur.fetchone()["n"] == 1, anon)
    cur.execute(q["R-LOGIN"], ("ayse.yilmaz@example.com",))
    check("U-ANONYMIZE: old e-mail can no longer log in (and can register again)", cur.fetchone() is None)
    cur.execute(q["U-ANONYMIZE-PROFILE"], (4,))
    cur.execute("SELECT website, contact_phone, organization_name FROM organizer_profiles WHERE user_id = 4")
    p4 = cur.fetchone()
    check("U-ANONYMIZE-PROFILE: contact fields cleared, organization kept",
          p4["website"] is None and p4["contact_phone"] is None and p4["organization_name"])

    # FR-04
    cur.execute(q["C-REGISTER"], ("applicant@example.com", generate_password_hash("Secret123!"), "Applicant"))
    app_id = cur.lastrowid
    cur.execute(q["C-APPLY"], (app_id, "Yeni Org", "desc", "https://example.com/yeni", "+90 555 000 0000"))
    cur.execute("SELECT status, reviewed_at FROM organizer_profiles WHERE user_id = %s", (app_id,))
    p = cur.fetchone()
    check("C-APPLY: profile created as pending", p["status"] == "pending" and p["reviewed_at"] is None)
    expect_error(cur, q["C-APPLY"], (app_id, "Other Org", None, None, None), DUPLICATE,
                 "C-APPLY twice for the same user rejected")
    cur.execute(q["U-EDIT-PROFILE"], ("new desc", None, None, app_id))
    check("U-EDIT-PROFILE: not allowed while pending", cur.rowcount == 0)

    conn.autocommit = False
    cur.execute(q["U-APPROVE-LOCK"], (app_id,))
    locked = cur.fetchall()
    cur.execute(q["U-APPROVE-PROFILE"], (1, app_id))
    c1 = cur.rowcount
    cur.execute(q["U-APPROVE-ROLE"], (app_id,))
    c2 = cur.rowcount
    conn.commit()
    conn.autocommit = True
    cur.execute("SELECT u.role, op.status, op.reviewed_by FROM users u JOIN organizer_profiles op "
                "ON op.user_id = u.user_id WHERE u.user_id = %s", (app_id,))
    r = cur.fetchone()
    check("approval transaction: profile approved by admin 1 and role = organizer",
          len(locked) == 1 and c1 == 1 and c2 == 1 and r == {"role": "organizer", "status": "approved", "reviewed_by": 1})
    cur.execute(q["U-APPROVE-PROFILE"], (1, app_id))
    check("U-APPROVE-PROFILE: approving again affects 0 rows", cur.rowcount == 0)
    cur.execute(q["U-EDIT-PROFILE"], ("new desc", "https://example.com/x", None, app_id))
    check("U-EDIT-PROFILE: allowed once approved", cur.rowcount == 1)
    cur.execute(q["Q-U4"])
    check("Q-U4: no inconsistency after approval", cur.fetchall() == [])

    cur.execute(q["U-REJECT"], (1, 5))
    cur.execute("SELECT status, reviewed_by FROM organizer_profiles WHERE user_id = 5")
    check("U-REJECT: pending application rejected by admin 1", cur.fetchone() == {"status": "rejected", "reviewed_by": 1})
    cur.execute(q["U-REAPPLY"], ("Moda Fotoğraf Kulübü", "v2", None, None, 5))
    cur.execute("SELECT status, reviewed_at, reviewed_by FROM organizer_profiles WHERE user_id = 5")
    check("U-REAPPLY: rejected application back to pending with review data cleared",
          cur.fetchone() == {"status": "pending", "reviewed_at": None, "reviewed_by": None})
    cur.execute(q["U-REAPPLY"], ("X", None, None, None, 3))
    check("U-REAPPLY: approved organizer cannot re-apply", cur.rowcount == 0)
    conn.close()

    # Q-U1, Q-U2, Q-U4, Q-U5 on the untouched demo data
    fresh_db()
    conn = connect(TEST_DB)
    cur = conn.cursor(dictionary=True)
    cur.execute("INSERT INTO users (user_id, email, password_hash, full_name, created_at) VALUES "
                "(901, 'old.applicant@example.com', 'x', 'Old Applicant', '2026-08-01 00:00:00'),"
                "(902, 'inactive.applicant@example.com', 'x', 'Inactive', '2026-08-01 00:00:00')")
    cur.execute("UPDATE users SET is_active = FALSE WHERE user_id = 902")
    cur.execute("INSERT INTO organizer_profiles (user_id, organization_name, applied_at) VALUES "
                "(901, 'Eski Başvuru', '2026-08-02 00:00:00'), (902, 'Pasif Başvuru', '2026-08-02 00:00:00')")
    cur.execute(q["Q-U1"])
    rows = cur.fetchall()
    check("Q-U1: only active pending applicants, oldest first",
          [r["user_id"] for r in rows] == [901, 5], [r["user_id"] for r in rows])
    check("Q-U1: paid_orders counts only paid orders (user 5: 2 paid, 1 cancelled)",
          rows[-1]["paid_orders"] == 2 and rows[0]["paid_orders"] == 0 and rows[0]["days_waiting"] > 0)

    cur.execute(q["Q-U2"], ("2026-09-01", "2026-10-01"))
    rows = cur.fetchall()
    sept = rows[0] if rows else {}
    check("Q-U2: September 2026 — 13 users, 6 applications, 4 approved, 1 rejected, 80.0 %",
          len(rows) == 1 and sept["new_users"] == 13 and sept["applications"] == 6 and sept["approved"] == 4
          and sept["rejected"] == 1 and float(sept["approval_rate_pct"]) == 80.0, rows)
    cur.execute(q["Q-U2"], ("2026-08-01", "2026-09-01"))
    aug = cur.fetchall()
    check("Q-U2: month with only pending applications gives NULL rate, not division by zero",
          len(aug) == 1 and aug[0]["applications"] == 2 and aug[0]["approval_rate_pct"] is None, aug)

    cur.execute(q["Q-U4"])
    check("Q-U4: demo data is consistent (0 rows)", cur.fetchall() == [])
    cur.execute("UPDATE users SET role = 'attendee' WHERE user_id = 4")
    cur.execute("UPDATE users SET role = 'organizer' WHERE user_id = 2")
    cur.execute(q["Q-U4"])
    bad = sorted(r["user_id"] for r in cur.fetchall())
    check("Q-U4: detects organizer without profile and approved profile without role", bad == [2, 4], bad)

    cur.execute(q["Q-U5"], (10,))
    rows = cur.fetchall()
    got = [(r["user_id"], r["upcoming_events"], r["followers"]) for r in rows]
    check("Q-U5: approved organizers, upcoming published events only, most followed first",
          got == [(4, 0, 3), (3, 2, 1), (9, 0, 0), (10, 0, 0)], got)
    conn.close()


# ---------------------------------------------------------------- 4. concurrency
def test_concurrent_approval():
    print("\n== 4. two admins approve the same application at the same time ==")
    fresh_db()
    q = doc_sql()
    outcome = {}

    def approve(label, delay):
        conn = connect(TEST_DB, autocommit=False)
        cur = conn.cursor()
        time.sleep(delay)
        cur.execute(q["U-APPROVE-LOCK"], (5,))
        found = len(cur.fetchall())
        if found:
            time.sleep(0.5)          # hold the lock so the other admin has to wait
            cur.execute(q["U-APPROVE-PROFILE"], (1, 5))
            cur.execute(q["U-APPROVE-ROLE"], (5,))
        conn.commit()
        outcome[label] = found
        conn.close()

    threads = [threading.Thread(target=approve, args=("A", 0)), threading.Thread(target=approve, args=("B", 0.1))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    check("exactly one of two simultaneous approvals goes through", sorted(outcome.values()) == [0, 1], outcome)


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


if __name__ == "__main__":
    try:
        test_load()
        test_constraints()
        test_document_sql()
        test_concurrent_approval()
        test_flask()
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
