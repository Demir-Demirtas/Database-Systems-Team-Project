"""Database helpers. All access is raw, parameterized SQL (no ORM).

Usage in a route:
    from app.db import query, execute

    events = query("SELECT * FROM events WHERE status = %s", ("published",))
    user = query("SELECT * FROM users WHERE user_id = %s", (user_id,), one=True)
    new_id = execute("INSERT INTO venues (name, city) VALUES (%s, %s)", (name, city))

Never build SQL with f-strings or + on user input (NFR-06). Always pass values
as the params tuple so the driver escapes them.

For several statements that must succeed or fail together (e.g., ticket purchase,
NFR-07), use the transaction() context manager:

    with transaction() as cur:
        cur.execute("SELECT quota FROM ticket_types WHERE ticket_type_id = %s FOR UPDATE", (tt_id,))
        ...
"""
from contextlib import contextmanager

import mysql.connector
from flask import current_app, g


def get_db():
    """Return the connection for the current request, opening it if needed."""
    if "db" not in g:
        cfg = current_app.config
        g.db = mysql.connector.connect(
            host=cfg["DB_HOST"],
            port=cfg["DB_PORT"],
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
            database=cfg["DB_NAME"],
            charset="utf8mb4",
            autocommit=False,
        )
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


def query(sql, params=(), one=False):
    """Run a SELECT and return rows as dicts (or a single dict / None)."""
    cur = get_db().cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        return cur.fetchone() if one else cur.fetchall()
    finally:
        cur.close()


def execute(sql, params=()):
    """Run INSERT / UPDATE / DELETE, commit, and return lastrowid (for inserts)."""
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


@contextmanager
def transaction():
    """Yield a dict cursor inside one transaction; commit on success, roll back on error."""
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
