"""Verify actual MySQL constraints on the original local demo seed.

Run from the repository root: python tests/test_admin_constraints.py
Every test uses an independent transaction and rolls it back, even on failure.
Only pre-existing seed rows are targeted; no schema changes or inserts.
Requires a disposable local data_menders database and its original seed.
"""
from pathlib import Path
import sys
import unittest

import mysql.connector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import Config


class AdminConstraints(unittest.TestCase):
    def setUp(self):
        if Config.DB_HOST not in ("localhost", "127.0.0.1", "::1") or Config.DB_NAME != "data_menders":
            self.fail("Use only the local disposable data_menders database.")
        self.conn = mysql.connector.connect(
            host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
            password=Config.DB_PASSWORD, database=Config.DB_NAME,
            charset="utf8mb4", autocommit=False,
        )
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        self.cur = self.conn.cursor(buffered=True)
        self.addCleanup(self.cur.close)

    def rejected(self, sql, params, errno):
        with self.assertRaises(mysql.connector.Error) as caught:
            self.cur.execute(sql, params)
        self.assertEqual(caught.exception.errno, errno, str(caught.exception))
        print(f"\n  Expected MySQL error {errno}; observed {caught.exception.errno}.", flush=True)

    def venue_id(self):
        self.cur.execute("SELECT venue_id FROM venues ORDER BY venue_id LIMIT 1")
        row = self.cur.fetchone()
        self.assertIsNotNone(row, "Load the demo seed first.")
        return row[0]

    def category_id(self):
        self.cur.execute("SELECT category_id FROM event_categories ORDER BY category_id LIMIT 1")
        row = self.cur.fetchone()
        self.assertIsNotNone(row, "Load the demo seed first.")
        return row[0]

    def test_capacity_positive(self):
        self.rejected("UPDATE venue_capacities SET capacity = %s WHERE venue_id = %s", (0, self.venue_id()), 3819)

    def test_capacity_period_unique(self):
        self.cur.execute("SELECT venue_id, valid_from, capacity FROM venue_capacities ORDER BY venue_id, valid_from LIMIT 1")
        row = self.cur.fetchone()
        self.assertIsNotNone(row)
        self.rejected("INSERT INTO venue_capacities (venue_id, valid_from, capacity) VALUES (%s, %s, %s)", row, 1062)

    def test_capacity_venue_fk(self):
        self.rejected("INSERT INTO venue_capacities (venue_id, valid_from, capacity) VALUES (%s, %s, %s)", (-1, '2026-01-01', 100), 1452)

    def test_venue_name_not_blank(self):
        self.rejected("UPDATE venues SET name = %s WHERE venue_id = %s", ("   ", self.venue_id()), 3819)

    def test_venue_creator_fk(self):
        self.cur.execute("SELECT COUNT(*) FROM users WHERE user_id = %s", (-1,))
        self.assertEqual(self.cur.fetchone()[0], 0, "Expected unused user ID -1.")
        self.rejected("UPDATE venues SET created_by = %s WHERE venue_id = %s", (-1, self.venue_id()), 1452)

    def test_category_name_unique(self):
        self.cur.execute("SELECT category_id, name FROM event_categories ORDER BY category_id LIMIT 2")
        rows = self.cur.fetchall()
        self.assertEqual(len(rows), 2, "Need at least two categories.")
        self.rejected("UPDATE event_categories SET name = %s WHERE category_id = %s", (rows[1][1], rows[0][0]), 1062)

    def test_category_name_not_blank(self):
        self.rejected("UPDATE event_categories SET name = %s WHERE category_id = %s", ("   ", self.category_id()), 3819)

    def test_venue_delete_restricted(self):
        self.cur.execute("SELECT venue_id FROM events ORDER BY event_id LIMIT 1")
        row = self.cur.fetchone()
        self.assertIsNotNone(row, "Need an event referencing a venue.")
        self.rejected("DELETE FROM venues WHERE venue_id = %s", (row[0],), 1451)

    def test_category_delete_restricted(self):
        self.cur.execute("SELECT category_id FROM events ORDER BY event_id LIMIT 1")
        row = self.cur.fetchone()
        self.assertIsNotNone(row, "Need an event referencing a category.")
        self.rejected("DELETE FROM event_categories WHERE category_id = %s", (row[0],), 1451)


if __name__ == "__main__":
    unittest.main(verbosity=2)
