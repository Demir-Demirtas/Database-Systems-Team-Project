"""Events module tests (FR-09 to FR-12) — owner: Mustafa Kerem Erten.

Runs against the local demo database (schema.sql + data.sql) through the Flask test client.
Temporary events are created with a unique title and deleted again; demo rows that a test
changes are restored. Run from the project root:  python -m pytest -q tests/test_events_module.py
"""
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.db import execute, query

PASSWORD = "DemoPass123!"
ORGANIZER = "mehmet.kaya@example.com"        # user 3
OTHER_ORGANIZER = "zeynep.demir@example.com"  # user 4
ORGANIZER_9 = "deniz.aydin@example.com"       # user 9, owns event 11 (has sold tickets)
ATTENDEE = "ayse.yilmaz@example.com"          # user 2


class EventsModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cfg = cls.app.config
        if cfg["DB_HOST"] not in ("localhost", "127.0.0.1", "::1") or cfg["DB_NAME"] != "data_menders":
            raise RuntimeError("Use only the local disposable data_menders database.")
        cls.app.config.update(TESTING=True)

    # -- helpers ------------------------------------------------------------
    def sql(self, statement, params=(), one=False):
        with self.app.app_context():
            return query(statement, params, one=one)

    def run_sql(self, statement, params=()):
        with self.app.app_context():
            return execute(statement, params)

    def login(self, email):
        client = self.app.test_client()
        response = client.post("/auth/login", data={"email": email, "password": PASSWORD})
        self.assertEqual(response.status_code, 302, email)
        client.get("/events/")                              # renders a page, creates the CSRF token
        with client.session_transaction() as s:
            token = s.get("events_csrf")
        if token is None:
            client.get("/events/new")                       # organizers only; attendees get 403 and no token
            with client.session_transaction() as s:
                token = s.get("events_csrf")
        client.csrf = token or ""
        return client

    def db_now(self):
        return self.sql("SELECT NOW() AS now", one=True)["now"].replace(second=0, microsecond=0)

    @staticmethod
    def dt(value):
        return value.strftime("%Y-%m-%dT%H:%M")

    def create_draft(self, client, venue_id=5, days=40):
        """Create a draft through the form; registers cleanup; returns event_id."""
        title = "Test event " + uuid4().hex[:10]
        start = self.db_now() + timedelta(days=days)
        response = client.post("/events/new", data={
            "csrf_token": client.csrf, "title": title, "description": "Created by the events tests.",
            "category_id": "1", "venue_id": str(venue_id),
            "start_time": self.dt(start), "end_time": self.dt(start + timedelta(hours=2))})
        row = self.sql("SELECT event_id FROM events WHERE title = %s", (title,), one=True)
        if row:
            self.addCleanup(self.run_sql, "DELETE FROM events WHERE event_id = %s", (row["event_id"],))
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:500])
        self.assertIsNotNone(row)
        return row["event_id"], start

    def add_type(self, client, event_id, start, name="Standard", quota=50, price="100.00"):
        return client.post(f"/events/{event_id}/ticket-types", data={
            "csrf_token": client.csrf, "name": name, "price": price, "quota": str(quota),
            "sales_start": self.dt(self.db_now()), "sales_end": self.dt(start)})

    # -- FR-12: search and event page --------------------------------------
    def test_search_lists_only_upcoming_published_events(self):
        client = self.app.test_client()
        page = client.get("/events/").get_data(as_text=True)
        ids = {int(i) for i in re.findall(r'href="/events/(\d+)"', page)}
        self.assertTrue(ids)
        marks = ", ".join(["%s"] * len(ids))
        rows = self.sql("SELECT event_id, status, start_time > NOW() AS upcoming FROM events "
                        "WHERE event_id IN (" + marks + ")", tuple(ids))
        self.assertTrue(all(r["status"] == "published" and r["upcoming"] for r in rows))

    def test_keyword_search_and_hostile_input(self):
        client = self.app.test_client()
        self.assertIn("Winter Rock Night", client.get("/events/?q=rock").get_data(as_text=True))
        for keyword in ("a@b.com", "(", "+", "--", "*", '"x', "ro", "'; DROP TABLE events; --", "x" * 300,
                        "%%%", "50%off", "\\\\", "rock'n'roll", "~~~", "<<>>", "{[|]}"):
            with self.subTest(keyword=keyword):
                self.assertEqual(client.get("/events/", query_string={"q": keyword}).status_code, 200)

    def test_filters_and_keyset_paging(self):
        client = self.app.test_client()
        page = client.get("/events/", query_string={"category": 1, "city": "İstanbul", "max_price": "300"})
        self.assertEqual(page.status_code, 200)
        self.assertIn("Winter Rock Night", page.get_data(as_text=True))
        later = client.get("/events/", query_string={"after_start": "2028-01-01T00:00", "after_id": 1})
        self.assertNotIn("Winter Rock Night", later.get_data(as_text=True))       # 11 Dec 2027 is before

    def test_event_page_visibility(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get("/events/11").status_code, 200)
        self.assertIn("was cancelled", anonymous.get("/events/25").get_data(as_text=True))
        self.assertEqual(anonymous.get("/events/27").status_code, 404)             # draft of organizer 9
        self.assertEqual(self.login(ATTENDEE).get("/events/27").status_code, 404)
        self.assertEqual(self.login(ORGANIZER_9).get("/events/27").status_code, 200)
        self.assertEqual(anonymous.get("/events/999999").status_code, 404)

    def test_event_page_links_to_social_and_tickets(self):
        """Save / Follow buttons (social module) and the organizer link on the event page."""
        client = self.login(ATTENDEE)
        was_saved = self.sql("SELECT created_at FROM favorites WHERE user_id = 2 AND event_id = 11", one=True)
        if was_saved:
            self.run_sql("DELETE FROM favorites WHERE user_id = 2 AND event_id = 11")
            self.addCleanup(self.run_sql, "INSERT INTO favorites (user_id, event_id, created_at) VALUES (2, 11, %s)",
                            (was_saved["created_at"],))
            self.addCleanup(self.run_sql, "DELETE FROM favorites WHERE user_id = 2 AND event_id = 11")
        else:
            self.addCleanup(self.run_sql, "DELETE FROM favorites WHERE user_id = 2 AND event_id = 11")
        page = client.get("/events/11").get_data(as_text=True)
        self.assertIn('href="/social/organizers/9"', page)
        self.assertIn('action="/social/favorites/11"', page)
        self.assertTrue('action="/social/follow/9"' in page or 'action="/social/unfollow/9"' in page)
        with client.session_transaction() as s:
            social_token = s["social_csrf"]
        response = client.post("/social/favorites/11", data={"csrf_token": social_token, "next": "/events/11"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/events/11"))
        self.assertIn("Saved", client.get("/events/11").get_data(as_text=True))
        # the purchase button appears only when the ticketing module provides tickets.buy
        has_buy = "tickets.buy" in self.app.view_functions
        self.assertEqual('href="/tickets/buy/11"' in page, has_buy)
        # no social buttons for a guest, and none on a cancelled event
        self.assertNotIn('action="/social/favorites/', self.app.test_client().get("/events/11").get_data(as_text=True))
        self.assertNotIn('action="/social/favorites/25"', client.get("/events/25").get_data(as_text=True))

    # -- access control and CSRF -------------------------------------------
    def test_access_control(self):
        self.assertEqual(self.app.test_client().get("/events/new").status_code, 302)
        self.assertEqual(self.login(ATTENDEE).get("/events/new").status_code, 403)
        self.assertEqual(self.login(ATTENDEE).get("/events/mine").status_code, 403)
        other = self.login(OTHER_ORGANIZER)
        self.assertEqual(other.get("/events/11/edit").status_code, 403)
        self.assertEqual(other.post("/events/11/cancel", data={"csrf_token": other.csrf}).status_code, 403)
        page = self.login(ORGANIZER).get("/events/mine").get_data(as_text=True)
        ids = {int(i) for i in re.findall(r'href="/events/(\d+)"', page)}
        marks = ", ".join(["%s"] * len(ids))
        owners = {r["organizer_id"] for r in self.sql(
            "SELECT organizer_id FROM events WHERE event_id IN (" + marks + ")", tuple(ids))}
        self.assertEqual(owners, {3})

    def test_csrf_required(self):
        client = self.login(ORGANIZER)
        self.assertEqual(client.post("/events/new", data={"title": "x"}).status_code, 403)
        self.assertEqual(client.post("/events/11/cancel", data={"csrf_token": "wrong"}).status_code, 403)

    # -- FR-09 / FR-10 / FR-11: full life cycle -----------------------------
    def test_create_add_types_publish_cancel_delete(self):
        client = self.login(ORGANIZER)
        event_id, start = self.create_draft(client)
        self.assertEqual(self.sql("SELECT status FROM events WHERE event_id=%s", (event_id,), one=True)["status"], "draft")
        # publishing without a ticket type is refused
        client.post(f"/events/{event_id}/publish", data={"csrf_token": client.csrf})
        self.assertEqual(self.sql("SELECT status FROM events WHERE event_id=%s", (event_id,), one=True)["status"], "draft")
        self.assertEqual(self.add_type(client, event_id, start).status_code, 302)
        self.assertEqual(self.add_type(client, event_id, start, name="Standard").status_code, 400)   # duplicate name
        client.post(f"/events/{event_id}/publish", data={"csrf_token": client.csrf})
        self.assertEqual(self.sql("SELECT status FROM events WHERE event_id=%s", (event_id,), one=True)["status"], "published")
        # the only ticket type of a published event cannot be removed
        type_id = self.sql("SELECT ticket_type_id FROM ticket_types WHERE event_id=%s", (event_id,), one=True)["ticket_type_id"]
        client.post(f"/events/{event_id}/ticket-types/{type_id}/delete", data={"csrf_token": client.csrf})
        self.assertIsNotNone(self.sql("SELECT 1 AS x FROM ticket_types WHERE ticket_type_id=%s", (type_id,), one=True))
        # cancel, then delete (no ticket was sold)
        client.post(f"/events/{event_id}/cancel", data={"csrf_token": client.csrf})
        row = self.sql("SELECT status, cancelled_at FROM events WHERE event_id=%s", (event_id,), one=True)
        self.assertEqual(row["status"], "cancelled")
        self.assertIsNotNone(row["cancelled_at"])
        client.post(f"/events/{event_id}/delete", data={"csrf_token": client.csrf})
        self.assertIsNone(self.sql("SELECT 1 AS x FROM events WHERE event_id=%s", (event_id,), one=True))

    def test_form_validation(self):
        client = self.login(ORGANIZER)
        start = self.db_now() - timedelta(days=1)
        base = {"csrf_token": client.csrf, "title": "Past " + uuid4().hex[:8], "category_id": "1", "venue_id": "5",
                "start_time": self.dt(start), "end_time": self.dt(start + timedelta(hours=1))}
        self.assertEqual(client.post("/events/new", data=base).status_code, 400)                      # in the past
        future = self.db_now() + timedelta(days=30)
        bad_order = dict(base, start_time=self.dt(future), end_time=self.dt(future - timedelta(hours=1)))
        self.assertEqual(client.post("/events/new", data=bad_order).status_code, 400)                 # end before start
        self.assertEqual(client.post("/events/new", data=dict(base, title="   ")).status_code, 400)   # blank title
        self.assertIsNone(self.sql("SELECT 1 AS x FROM events WHERE title=%s", (base["title"],), one=True))

    def test_capacity_on_event_date(self):
        client = self.login(ORGANIZER)
        event_id, start = self.create_draft(client, venue_id=5)          # venue 5 holds 250
        self.assertEqual(self.add_type(client, event_id, start, name="Big", quota=200).status_code, 302)
        too_many = self.add_type(client, event_id, start, name="Extra", quota=100)
        self.assertEqual(too_many.status_code, 400)
        self.assertIn("at most 50", too_many.get_data(as_text=True))
        # editing the quota above the capacity is refused too
        type_id = self.sql("SELECT ticket_type_id FROM ticket_types WHERE event_id=%s", (event_id,), one=True)["ticket_type_id"]
        response = client.post(f"/events/{event_id}/ticket-types/{type_id}/edit", data={
            "csrf_token": client.csrf, "name": "Big", "price": "100.00", "quota": "300",
            "sales_start": self.dt(self.db_now()), "sales_end": self.dt(start)})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.sql("SELECT quota FROM ticket_types WHERE ticket_type_id=%s", (type_id,), one=True)["quota"], 200)

    def test_sales_must_end_by_event_start(self):
        client = self.login(ORGANIZER)
        event_id, start = self.create_draft(client)
        response = client.post(f"/events/{event_id}/ticket-types", data={
            "csrf_token": client.csrf, "name": "Late", "price": "10", "quota": "5",
            "sales_start": self.dt(self.db_now()), "sales_end": self.dt(start + timedelta(hours=1))})
        self.assertEqual(response.status_code, 400)

    def test_sold_event_rules(self):
        """Event 11 (organizer 9) has paid tickets."""
        client = self.login(ORGANIZER_9)
        before = self.sql("SELECT title, start_time, venue_id FROM events WHERE event_id=11", one=True)
        self.addCleanup(self.run_sql, "UPDATE events SET title=%s WHERE event_id=11", (before["title"],))
        moved = before["start_time"] + timedelta(days=1)
        form = {"csrf_token": client.csrf, "title": before["title"], "description": "", "category_id": "1",
                "venue_id": str(before["venue_id"]), "start_time": self.dt(moved),
                "end_time": self.dt(moved + timedelta(hours=4))}
        self.assertEqual(client.post("/events/11/edit", data=form).status_code, 400)            # reschedule refused
        self.assertEqual(self.sql("SELECT start_time FROM events WHERE event_id=11", one=True)["start_time"], before["start_time"])
        same = dict(form, title=before["title"] + " (edited)", start_time=self.dt(before["start_time"]),
                    end_time=self.dt(self.sql("SELECT end_time FROM events WHERE event_id=11", one=True)["end_time"]))
        self.assertEqual(client.post("/events/11/edit", data=same).status_code, 302)            # title only: allowed
        # a ticket type with tickets cannot be edited or removed; the event cannot be deleted
        client.post("/events/11/ticket-types/21/delete", data={"csrf_token": client.csrf})
        self.assertIsNotNone(self.sql("SELECT 1 AS x FROM ticket_types WHERE ticket_type_id=21", one=True))
        client.post("/events/11/delete", data={"csrf_token": client.csrf})
        self.assertIsNotNone(self.sql("SELECT 1 AS x FROM events WHERE event_id=11", one=True))

    def test_max_price_out_of_range_is_ignored(self):
        """Values like 1e999 or inf used to reach MySQL and give HTTP 500."""
        client = self.app.test_client()
        for value in ("1e999", "inf", "Infinity", "-inf", "nan", "1e20", "-5", "100000000", "12abc"):
            with self.subTest(max_price=value):
                self.assertEqual(client.get("/events/", query_string={"max_price": value}).status_code, 200)
        # Event 11, Winter Rock Night, is on 11 Dec 2027; one day keeps it on the first page with any data.
        with_filter = client.get("/events/", query_string={"max_price": "99999999.99", "from": "2027-12-11T00:00",
                                                           "to": "2027-12-12T00:00"}).get_data(as_text=True)
        self.assertIn('href="/events/11"', with_filter)

    def test_past_from_date_shows_only_upcoming(self):
        """A "from" date in the past must not list events that have already started."""
        client = self.app.test_client()
        # The list is sorted by date, so past events would come first: none of the listed ones may have started.
        page = client.get("/events/", query_string={"from": "2020-01-01T00:00"}).get_data(as_text=True)
        ids = {int(i) for i in re.findall(r'href="/events/(\d+)"', page)}
        self.assertTrue(ids)
        started = self.sql("SELECT COUNT(*) AS n FROM events WHERE start_time <= NOW() AND event_id IN ("
                           + ", ".join(["%s"] * len(ids)) + ")", tuple(ids), one=True)["n"]
        self.assertEqual(started, 0)
        page = client.get("/events/", query_string={"from": "2020-01-01T00:00", "q": "winter", "category": "1",
                                                    "city": "İstanbul"}).get_data(as_text=True)
        self.assertIn('href="/events/11"', page)

    def test_cancel_refused_after_check_in(self):
        """Check-in opens 3 hours before the start; after a guest is in, the event cannot be cancelled."""
        ticket = self.sql("""SELECT t.ticket_id, t.order_id FROM tickets t
                             JOIN orders o ON o.order_id = t.order_id AND o.status = 'paid'
                             JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                             WHERE tt.event_id = 11 AND t.checked_in_at IS NULL LIMIT 1""", one=True)
        self.run_sql("UPDATE tickets SET checked_in_at = NOW() WHERE ticket_id = %s", (ticket["ticket_id"],))
        self.addCleanup(self.run_sql, "UPDATE tickets SET checked_in_at = NULL WHERE ticket_id = %s", (ticket["ticket_id"],))
        client = self.login(ORGANIZER_9)
        page = client.post("/events/11/cancel", data={"csrf_token": client.csrf}, follow_redirects=True)
        self.assertIn("checked in", page.get_data(as_text=True))
        self.assertEqual(self.sql("SELECT status FROM events WHERE event_id = 11", one=True)["status"], "published")
        self.assertEqual(self.sql("SELECT status FROM orders WHERE order_id = %s", (ticket["order_id"],), one=True)["status"], "paid")

    def test_past_event_cannot_be_cancelled(self):
        client = self.login(OTHER_ORGANIZER)                                # owns past event 10
        client.post("/events/10/cancel", data={"csrf_token": client.csrf})
        self.assertEqual(self.sql("SELECT status FROM events WHERE event_id=10", one=True)["status"], "published")
        paid = self.sql("""SELECT COUNT(*) AS n FROM orders o JOIN tickets t ON t.order_id = o.order_id
                           JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                           WHERE tt.event_id = 10 AND o.status = 'paid'""", one=True)["n"]
        self.assertGreater(paid, 0)

    # -- page overhaul: sorting, quick filters, tabs, calendar, duplicate -------------------
    def test_sorts_page_through_every_event_once(self):
        """Each sort keeps a keyset cursor of its own ORDER BY: following "Next page" lists
        every matching event exactly once, in the promised order."""
        client = self.app.test_client()
        expected = self.sql("""SELECT COUNT(*) AS n FROM events e
                               JOIN venues v ON v.venue_id = e.venue_id
                               JOIN organizer_profiles op ON op.user_id = e.organizer_id AND op.status = 'approved'
                               JOIN users u ON u.user_id = op.user_id AND u.is_active = TRUE
                               WHERE e.status = 'published' AND e.start_time >= NOW() AND v.city = %s""",
                            ("İstanbul",), one=True)["n"]
        for sort in ("date", "price", "newest"):
            with self.subTest(sort=sort):
                seen = []
                page = client.get("/events/", query_string={"city": "İstanbul", "sort": sort})
                for _ in range(200):
                    self.assertEqual(page.status_code, 200)
                    html = page.get_data(as_text=True)
                    seen += [int(i) for i in re.findall(r'class="ev-card" href="/events/(\d+)"', html)]
                    nxt = re.search(r'href="(/events/\?[^"]*pg=[^"]*)">Next page', html)
                    if not nxt:
                        break
                    page = client.get(nxt.group(1).replace("&amp;", "&"))
                self.assertEqual(len(seen), len(set(seen)))
                self.assertEqual(len(seen), expected)
        self.assertEqual(client.get("/events/?sort=DROP%20TABLE").status_code, 200)   # unknown sort = default

    def test_on_sale_filter_and_result_count(self):
        client = self.app.test_client()
        page = client.get("/events/", query_string={"on_sale": "1"}).get_data(as_text=True)
        self.assertIn("event", page)
        self.assertNotIn("Sales closed", page)
        self.assertNotIn("Sales open ", page)
        self.assertIn("found", page)

    def test_calendar_download(self):
        client = self.app.test_client()
        ics = client.get("/events/1/calendar.ics")
        self.assertEqual(ics.status_code, 200)
        self.assertTrue(ics.mimetype.startswith("text/calendar"))
        body = ics.get_data(as_text=True)
        self.assertIn("BEGIN:VEVENT", body)
        self.assertIn("SUMMARY:", body)
        draft = self.sql("SELECT event_id FROM events WHERE status <> 'published' LIMIT 1", one=True)
        if draft:
            self.assertEqual(client.get(f"/events/{draft['event_id']}/calendar.ics").status_code, 404)

    def test_my_events_tabs_search_and_pages(self):
        client = self.login(ORGANIZER)
        for tab in ("upcoming", "past", "drafts", "cancelled", "all", "nonsense"):
            with self.subTest(tab=tab):
                self.assertEqual(client.get("/events/mine", query_string={"tab": tab, "page": "999"}).status_code, 200)
        own = self.sql("SELECT title FROM events WHERE organizer_id = 3 ORDER BY event_id LIMIT 1", one=True)["title"]
        page = client.get("/events/mine", query_string={"tab": "all", "q": own}).get_data(as_text=True)
        self.assertIn(own, page)
        self.assertEqual(client.get("/events/mine", query_string={"q": "100%_\\"}).status_code, 200)

    def test_duplicate_prefills_only_own_events(self):
        client = self.login(ORGANIZER)
        own = self.sql("SELECT event_id, title FROM events WHERE organizer_id = 3 LIMIT 1", one=True)
        page = client.get("/events/new", query_string={"copy": own["event_id"]}).get_data(as_text=True)
        self.assertIn("Copied from", page)
        other = self.sql("SELECT event_id, title FROM events WHERE organizer_id <> 3 LIMIT 1", one=True)
        page = client.get("/events/new", query_string={"copy": other["event_id"]}).get_data(as_text=True)
        self.assertNotIn("Copied from", page)
        self.assertEqual(self.sql("SELECT COUNT(*) AS n FROM events WHERE title = %s AND organizer_id = 3",
                                  (other["title"],), one=True)["n"] if other["title"] != own["title"] else 0, 0)

    def test_edit_after_category_and_venue_were_deactivated(self):
        client = self.login(ORGANIZER)
        event_id, start = self.create_draft(client, venue_id=5)
        event = self.sql("SELECT * FROM events WHERE event_id = %s", (event_id,), one=True)
        self.run_sql("UPDATE event_categories SET is_active = FALSE WHERE category_id = 1")
        self.addCleanup(self.run_sql, "UPDATE event_categories SET is_active = TRUE WHERE category_id = 1")
        self.run_sql("UPDATE venues SET is_active = FALSE WHERE venue_id = 5")
        self.addCleanup(self.run_sql, "UPDATE venues SET is_active = TRUE WHERE venue_id = 5")
        page = client.get(f"/events/{event_id}/edit").get_data(as_text=True)
        self.assertEqual(page.count("(inactive)"), 2)                 # still listed and selected
        data = {"csrf_token": client.csrf, "title": event["title"] + " renamed", "description": "",
                "category_id": "1", "venue_id": "5",
                "start_time": self.dt(event["start_time"]), "end_time": self.dt(event["end_time"])}
        self.assertEqual(client.post(f"/events/{event_id}/edit", data=data).status_code, 302)
        moved = dict(data, start_time=self.dt(start + timedelta(days=1)), end_time=self.dt(start + timedelta(days=1, hours=2)))
        self.assertIn("Choose an active venue", client.post(f"/events/{event_id}/edit", data=moved).get_data(as_text=True))

    def test_venue_cannot_hold_two_events_at_once(self):
        client = self.login(ORGANIZER)
        event_id, start = self.create_draft(client, venue_id=5, days=45)
        clash = {"csrf_token": client.csrf, "title": "Clash " + uuid4().hex[:8], "description": "",
                 "category_id": "1", "venue_id": "5", "start_time": self.dt(start + timedelta(hours=1)),
                 "end_time": self.dt(start + timedelta(hours=3))}
        response = client.post("/events/new", data=clash)
        self.assertEqual(response.status_code, 400)
        self.assertIn("already has another event", response.get_data(as_text=True))
        later = dict(clash, start_time=self.dt(start + timedelta(hours=2)), end_time=self.dt(start + timedelta(hours=4)))
        self.assertEqual(client.post("/events/new", data=later).status_code, 302)    # starts when the first ends
        second = self.sql("SELECT event_id FROM events WHERE title = %s", (clash["title"],), one=True)["event_id"]
        self.addCleanup(self.run_sql, "DELETE FROM events WHERE event_id = %s", (second,))
        self.assertIn("already has another event",
                      client.post(f"/events/{second}/edit", data=clash).get_data(as_text=True))
        self.run_sql("UPDATE events SET status = 'cancelled', cancelled_at = NOW() WHERE event_id = %s", (event_id,))
        self.assertEqual(client.post(f"/events/{second}/edit", data=clash).status_code, 302)  # cancelled frees it

    def test_publish_needs_an_active_category(self):
        client = self.login(ORGANIZER)
        event_id, start = self.create_draft(client)                     # category 1
        self.assertEqual(self.add_type(client, event_id, start).status_code, 302)
        self.run_sql("UPDATE event_categories SET is_active = FALSE WHERE category_id = 1")
        self.addCleanup(self.run_sql, "UPDATE event_categories SET is_active = TRUE WHERE category_id = 1")
        page = client.post(f"/events/{event_id}/publish", data={"csrf_token": client.csrf},
                           follow_redirects=True).get_data(as_text=True)
        self.assertIn("Choose an active category", page)
        self.assertEqual(self.sql("SELECT status FROM events WHERE event_id = %s", (event_id,), one=True)["status"],
                         "draft")

    def test_cancel_changes_nothing_if_the_event_started_meanwhile(self):
        """The start passes between the check and the UPDATE: no order may be cancelled."""
        event = self.sql("SELECT start_time FROM events WHERE event_id = 13", one=True)
        paid = lambda: self.sql("""SELECT COUNT(*) AS n FROM orders o WHERE o.status = 'paid' AND EXISTS
                                   (SELECT 1 FROM tickets t JOIN ticket_types tt ON tt.ticket_type_id = t.ticket_type_id
                                    WHERE t.order_id = o.order_id AND tt.event_id = 13)""", one=True)["n"]
        before = paid()
        self.assertGreater(before, 0)
        client = self.login(ORGANIZER)
        self.run_sql("UPDATE events SET start_time = NOW() - INTERVAL 1 MINUTE WHERE event_id = 13")
        self.addCleanup(self.run_sql, "UPDATE events SET start_time = %s WHERE event_id = 13", (event["start_time"],))
        # The first check sees an earlier clock, as if the request had started a moment before the event.
        with mock.patch("app.events.routes._db_now", return_value=self.db_now() - timedelta(hours=1)):
            page = client.post("/events/13/cancel", data={"csrf_token": client.csrf},
                               follow_redirects=True).get_data(as_text=True)
        self.assertIn("already started", page)
        self.assertEqual(self.sql("SELECT status FROM events WHERE event_id = 13", one=True)["status"], "published")
        self.assertEqual(paid(), before)


if __name__ == "__main__":
    unittest.main()
