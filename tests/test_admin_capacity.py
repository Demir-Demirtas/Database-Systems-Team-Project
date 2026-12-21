"""Effective-dated capacity integration tests. Run only on local demo DB.
Temporary venue/event fixtures are deleted, and Q08 history checks roll back.
Run: python tests/test_admin_capacity.py
"""
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.db import execute, query, get_db
from app.admin.report_queries import Q08


class AdminCapacity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cfg = cls.app.config
        if cfg['DB_HOST'] not in ('localhost', '127.0.0.1', '::1') or cfg['DB_NAME'] != 'data_menders':
            raise RuntimeError('Use only the local disposable data_menders database.')
        cls.app.config.update(TESTING=True)

    def db_query(self, sql, params=(), one=False):
        with self.app.app_context():
            return query(sql, params, one=one)

    def db_execute(self, sql, params=()):
        with self.app.app_context():
            return execute(sql, params)

    def login(self, email):
        client = self.app.test_client()
        self.assertEqual(client.post('/auth/login', data={'email': email, 'password': 'DemoPass123!'}).status_code, 302)
        return client

    def setUp(self):
        self.admin = self.login('admin@example.com')
        self.assertEqual(self.admin.get('/admin/venues/new').status_code, 200)
        with self.admin.session_transaction() as s:
            self.csrf = s['admin_csrf']

    def create_fixture(self):
        name = 'Temporary capacity test ' + uuid4().hex
        response = self.admin.post('/admin/venues/new', data={'csrf_token': self.csrf, 'name': name,
                     'address': 'Test Street', 'city': 'Istanbul', 'capacity': '200'})
        row = self.db_query('SELECT venue_id FROM venues WHERE name=%s', (name,), one=True)
        if row:
            self.addCleanup(self.db_execute, 'DELETE FROM venues WHERE venue_id=%s', (row['venue_id'],))
        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(row)
        vid = row['venue_id']
        caps = self.db_query('SELECT capacity FROM venue_capacities WHERE venue_id=%s', (vid,))
        self.assertEqual(caps, [{'capacity': 200}])
        return vid

    def now(self):
        return self.db_query('SELECT NOW() AS now', one=True)['now'].replace(second=0, microsecond=0)

    def schedule(self, vid, when, cap):
        return self.admin.post(f'/admin/venues/{vid}/capacities', data={
            'csrf_token': self.csrf, 'valid_from': when.strftime('%Y-%m-%dT%H:%M'), 'capacity': str(cap)})

    def period_count(self, vid):
        return self.db_query('SELECT COUNT(*) AS n FROM venue_capacities WHERE venue_id=%s', (vid,), one=True)['n']

    def test_initial_and_future_periods(self):
        vid = self.create_fixture()
        when = self.now() + timedelta(days=1)
        self.assertEqual(self.schedule(vid, when, 300).status_code, 302)
        self.assertEqual(self.period_count(vid), 2)
        self.assertEqual(self.schedule(vid, when, 450).status_code, 400)
        self.assertEqual(self.schedule(vid, self.now()-timedelta(days=1), 100).status_code, 400)
        self.assertEqual(self.schedule(vid, when+timedelta(days=2), 0).status_code, 400)
        self.assertEqual(self.period_count(vid), 2)
        current = self.db_query('SELECT capacity FROM venue_capacities WHERE venue_id=%s AND valid_from<=NOW() ORDER BY valid_from DESC LIMIT 1', (vid,), one=True)
        self.assertEqual(current['capacity'], 200)
        self.assertEqual(self.admin.get(f'/admin/venues/{vid}/capacities').status_code, 200)

    def test_quota_and_period_boundary(self):
        vid = self.create_fixture()
        now = self.now()
        start = now + timedelta(days=5)
        eid = self.db_execute('''INSERT INTO events (organizer_id,venue_id,category_id,title,start_time,end_time,status)
            VALUES (3,%s,1,'Temporary capacity test event',%s,%s,'published')''', (vid,start,start+timedelta(hours=2)))
        self.addCleanup(self.db_execute, 'DELETE FROM events WHERE event_id=%s', (eid,))
        self.db_execute('''INSERT INTO ticket_types (event_id,name,price,quota,sales_start,sales_end)
            VALUES (%s,'Standard',20,120,%s,%s)''', (eid,now,start))
        # Before an event, an unsafe period is rejected; the event-start boundary is inclusive.
        self.assertEqual(self.schedule(vid, start-timedelta(days=1), 100).status_code, 400)
        self.assertEqual(self.schedule(vid, start, 100).status_code, 400)
        self.assertEqual(self.period_count(vid), 1)
        self.assertEqual(self.schedule(vid, start, 150).status_code, 302)
        # The next period begins at event start, so an earlier short period may be smaller.
        self.assertEqual(self.schedule(vid, start-timedelta(days=1), 100).status_code, 302)
        # No period may begin in the middle of a published event.
        self.assertEqual(self.schedule(vid, start+timedelta(hours=1), 90).status_code, 400)
        self.assertEqual(self.period_count(vid), 3)


    def location_details(self, vid):
        return self.db_query(
            "SELECT name, address, city FROM venues WHERE venue_id=%s",
            (vid,), one=True
        )

    def location_event(self, vid, status, start, end):
        now = self.now()
        created = min(now, start) - timedelta(days=1)
        eid = self.db_execute("""
            INSERT INTO events
            (organizer_id, venue_id, category_id, title, start_time,
             end_time, status, created_at, cancelled_at)
            VALUES (3,%s,1,'Temporary location test',%s,%s,%s,%s,%s)
        """, (vid, start, end, status, created,
              now if status == 'cancelled' else None))
        self.addCleanup(
            self.db_execute, 'DELETE FROM events WHERE event_id=%s', (eid,)
        )
        if status == 'published':
            self.db_execute("""
                INSERT INTO ticket_types
                (event_id,name,price,quota,sales_start,sales_end)
                VALUES (%s,'Standard',20,10,%s,%s)
            """, (eid, created, start))

    def location_edit(self, vid, form, client=None):
        client = client or self.admin
        with client.session_transaction() as s:
            token = s['admin_csrf']
        return client.post(
            f'/admin/venues/{vid}/edit',
            data={**form, 'csrf_token': token}
        )

    def test_venue_location_protection(self):
        now = self.now()
        for start in (now + timedelta(days=2), now - timedelta(hours=1)):
            with self.subTest(start=start):
                vid = self.create_fixture()
                self.location_event(
                    vid, 'published', start, start + timedelta(hours=3)
                )
                before = self.location_details(vid)

                for change in (
                    {'address': 'Changed Street'},
                    {'city': 'Ankara'},
                    {'name': 'Rejected Rename', 'address': 'Other Street'},
                ):
                    response = self.location_edit(vid, {**before, **change})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(
                        b'Its address and city cannot be changed.',
                        response.data
                    )
                    self.assertEqual(self.location_details(vid), before)

                renamed = {**before, 'name': 'Allowed Rename'}
                self.assertEqual(
                    self.location_edit(vid, renamed).status_code, 302
                )
                self.assertEqual(self.location_details(vid), renamed)

    def test_venue_location_allowed_without_live_events(self):
        now = self.now()
        for status in (None, 'published', 'draft', 'cancelled'):
            with self.subTest(status=status):
                vid = self.create_fixture()
                if status is not None:
                    start = (
                        now - timedelta(days=2)
                        if status == 'published'
                        else now + timedelta(days=2)
                    )
                    self.location_event(
                        vid, status, start, start + timedelta(hours=2)
                    )

                form = {
                    **self.location_details(vid),
                    'address': 'New Street',
                    'city': 'Ankara'
                }
                self.assertEqual(
                    self.location_edit(vid, form).status_code, 302
                )
                self.assertEqual(self.location_details(vid), form)

    def test_venue_location_organizer_owner(self):
        vid = self.create_fixture()
        self.db_execute(
            'UPDATE venues SET created_by=3 WHERE venue_id=%s', (vid,)
        )
        start = self.now() + timedelta(days=2)
        self.location_event(
            vid, 'published', start, start + timedelta(hours=2)
        )
        organizer = self.login('mehmet.kaya@example.com')
        self.assertEqual(
            organizer.get(f'/admin/venues/{vid}/edit').status_code, 200
        )
        before = self.location_details(vid)
        self.assertEqual(
            self.location_edit(
                vid, {**before, 'city': 'Ankara'}, organizer
            ).status_code, 400
        )
        self.assertEqual(self.location_details(vid), before)

    def test_authorization_and_csrf(self):
        organizer = self.login('mehmet.kaya@example.com')
        self.assertEqual(organizer.get('/admin/venues/1/capacities').status_code, 200)
        self.assertEqual(organizer.get('/admin/venues/2/capacities').status_code, 403)
        with organizer.session_transaction() as s:
            token = s['admin_csrf']
        data = {'csrf_token': token, 'valid_from': (self.now()+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'), 'capacity': '100'}
        self.assertEqual(organizer.post('/admin/venues/2/capacities', data=data).status_code, 403)
        attendee = self.login('ayse.yilmaz@example.com')
        self.assertEqual(attendee.get('/admin/venues/1/capacities').status_code, 403)
        self.assertEqual(self.admin.post('/admin/venues/1/capacities', data={}).status_code, 403)

    def test_all_seed_events_have_capacity(self):
        row = self.db_query('''SELECT COUNT(*) AS n FROM events e WHERE NOT EXISTS (
            SELECT 1 FROM venue_capacities vc WHERE vc.venue_id=e.venue_id AND vc.valid_from<=e.start_time)''', one=True)
        self.assertEqual(row['n'], 0)

    def test_q08_historical_capacity(self):
        # On original seed, select a published past event with paid ticket sales.
        # Insert a later period only inside this transaction; the original Q08
        # result must not change. Then test the inclusive effective-time boundary.
        with self.app.app_context():
            conn = get_db()
            cur = conn.cursor(dictionary=True, buffered=True)
            try:
                cur.execute('''SELECT e.event_id,e.venue_id,e.start_time, COUNT(o.order_id) AS sold
                    FROM events e JOIN ticket_types tt ON tt.event_id=e.event_id
                    JOIN tickets t ON t.ticket_type_id=tt.ticket_type_id
                    JOIN orders o ON o.order_id=t.order_id AND o.status='paid'
                    WHERE e.status='published' AND e.start_time < NOW()
                    GROUP BY e.event_id,e.venue_id,e.start_time ORDER BY e.event_id LIMIT 1''')
                event = cur.fetchone()
                self.assertIsNotNone(event, 'Original seed with paid past event required.')
                vid,start = event['venue_id'],event['start_time']
                cur.execute('SELECT venue_id FROM venues WHERE venue_id=%s FOR UPDATE', (vid,))
                cur.fetchall()
                cur.execute('SELECT capacity FROM venue_capacities WHERE venue_id=%s AND valid_from<=%s ORDER BY valid_from DESC LIMIT 1', (vid,start))
                old = cur.fetchone()['capacity']
                end = start+timedelta(seconds=1)
                def result():
                    cur.execute(Q08, (start,end))
                    return next(r for r in cur.fetchall() if r['venue_id']==vid)
                before = result()
                self.assertEqual(before['missing_capacity_count'], 0)
                self.assertEqual(before['event_count'], 1, 'Seed event start must be unique per venue.')
                self.assertLessEqual(abs(float(before['avg_occupancy_pct']) - 100*event['sold']/old), 0.00500001)
                cur.execute('INSERT INTO venue_capacities (venue_id,valid_from,capacity) VALUES (%s,%s,%s)', (vid,end,old*2))
                self.assertEqual(result(), before)
                cur.execute('INSERT INTO venue_capacities (venue_id,valid_from,capacity) VALUES (%s,%s,%s)', (vid,start,old*2))
                self.assertLessEqual(abs(float(result()['avg_occupancy_pct']) - 100*event['sold']/(old*2)), 0.00500001)
            finally:
                conn.rollback()
                cur.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
