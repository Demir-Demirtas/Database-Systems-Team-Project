"""FR-07 status and Q-05 integration tests on a local demo database.
Creates a temporary attendee, removes it after testing; other records are protected.
Run: python tests/test_admin_accounts.py
"""
from pathlib import Path
import sys
import unittest
from uuid import uuid4
from secrets import choice

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.db import execute, query
from werkzeug.security import generate_password_hash
from flask import template_rendered


class AdminAccounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        if cls.app.config['DB_HOST'] not in ('localhost', '127.0.0.1', '::1'):
            raise RuntimeError('Refusing to test a non-local database.')
        cls.app.config.update(TESTING=True)

    def setUp(self):
        self.admin = self.app.test_client()
        self.assertEqual(self.admin.post('/auth/login', data={'email': 'admin@example.com', 'password': 'DemoPass123!'}).status_code, 302)
        self.assertEqual(self.admin.get('/admin/categories/new').status_code, 200)
        with self.admin.session_transaction() as s:
            self.csrf = s['admin_csrf']
            self.admin_id = s['user_id']

    def state(self, uid):
        with self.app.app_context():
            return query('SELECT user_id, role, is_active, deleted_at FROM users WHERE user_id = %s', (uid,), one=True)

    def post_status(self, uid, active):
        return self.admin.post(f'/admin/users/{uid}/status', data={'csrf_token': self.csrf, 'active': str(active)})

    def test_suspend_reactivate_and_session(self):
        email = f'admin-test-{uuid4().hex}@example.invalid'
        password = 'Temporary-test-password!'
        with self.app.app_context():
            uid = execute('INSERT INTO users (email,password_hash,full_name) VALUES (%s,%s,%s)', (email, generate_password_hash(password), 'Temporary admin test attendee'))
        try:
            client = self.app.test_client()
            self.assertEqual(client.post('/auth/login', data={'email': email, 'password': password}).status_code, 302)
            self.assertEqual(self.post_status(uid, 0).status_code, 302)
            self.assertFalse(self.state(uid)['is_active'])
            self.assertEqual(self.state(uid)['role'], 'attendee')
            client.get('/')
            with client.session_transaction() as s:
                self.assertNotIn('user_id', s)
            self.assertEqual(client.post('/auth/login', data={'email': email, 'password': password}).status_code, 200)
            self.assertEqual(self.post_status(uid, 1).status_code, 302)
            self.assertTrue(self.state(uid)['is_active'])
            self.assertIsNone(self.state(uid)['deleted_at'])
            self.assertEqual(client.post('/auth/login', data={'email': email, 'password': password}).status_code, 302)
        finally:
            with self.app.app_context():
                execute('DELETE FROM users WHERE user_id = %s AND email = %s', (uid, email))

    def test_admin_protected(self):
        self.assertEqual(self.post_status(self.admin_id, 0).status_code, 302)
        self.assertTrue(self.state(self.admin_id)['is_active'])

    def test_deleted_protected(self):
        self.assertIsNotNone(self.state(8)['deleted_at'], 'Requires original deleted demo account.')
        before = self.state(8)
        self.assertEqual(self.post_status(8, 1).status_code, 302)
        self.assertEqual(self.state(8), before)

    def test_organizer_with_active_event_protected(self):
        with self.app.app_context():
            row = query("""SELECT u.user_id FROM users u JOIN events e ON e.organizer_id=u.user_id
                WHERE u.role='organizer' AND u.is_active=TRUE AND e.status='published' AND e.end_time>NOW()
                LIMIT 1""", one=True)
        if not row:
            self.skipTest('No active organizer with upcoming/ongoing published events in this seed/date.')
        uid = row['user_id']
        before = self.state(uid)
        try:
            self.assertEqual(self.post_status(uid, 0).status_code, 302)
            self.assertEqual(self.state(uid), before)
        finally:
            if not self.state(uid)['is_active']:
                with self.app.app_context():
                    execute('UPDATE users SET is_active=TRUE WHERE user_id=%s', (uid,))

    def test_paid_live_tickets_protect_account(self):
        # Dedicated fixtures: do not modify the team's existing events or orders.
        email = f'admin-ticket-test-{uuid4().hex}@example.invalid'
        def insert_fixture(sql, params, cleanup):
            with self.app.app_context():
                pk = execute(sql, params)
            def remove():
                with self.app.app_context():
                    execute(cleanup, (pk,))
            self.addCleanup(remove)
            return pk

        uid = insert_fixture(
            'INSERT INTO users (email,password_hash,full_name) VALUES (%s,%s,%s)',
            (email, generate_password_hash('Temporary-test-password!'), 'Temporary paid ticket attendee'),
            'DELETE FROM users WHERE user_id=%s')
        eid = insert_fixture(
            """INSERT INTO events (organizer_id,venue_id,category_id,title,start_time,end_time,status)
               VALUES (3,1,1,%s,NOW()+INTERVAL 2 DAY,NOW()+INTERVAL 2 DAY+INTERVAL 1 HOUR,'published')""",
            (f'Admin suspension test {uuid4().hex}',), 'DELETE FROM events WHERE event_id=%s')
        tid = insert_fixture(
            """INSERT INTO ticket_types (event_id,name,price,quota,sales_start,sales_end)
               VALUES (%s,'Test ticket',0,10,NOW()-INTERVAL 1 DAY,NOW()+INTERVAL 1 DAY)""",
            (eid,), 'DELETE FROM ticket_types WHERE ticket_type_id=%s')
        oid = insert_fixture(
            "INSERT INTO orders (user_id,payment_method,status) VALUES (%s,'free','paid')",
            (uid,), 'DELETE FROM orders WHERE order_id=%s')
        code = ''.join(choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(12))
        insert_fixture('INSERT INTO tickets (order_id,ticket_type_id,ticket_code) VALUES (%s,%s,%s)',
                       (oid,tid,code), 'DELETE FROM tickets WHERE ticket_id=%s')

        page = self.admin.get('/admin/users', query_string={'q': email})
        self.assertIn(b'Active tickets', page.data)
        self.assertEqual(self.post_status(uid, 0).status_code, 302)
        self.assertTrue(self.state(uid)['is_active'])
        with self.admin.session_transaction() as s:
            self.assertIn('paid tickets', str(s.get('_flashes', [])))

        # The protection also applies while the event is in progress.
        with self.app.app_context():
            execute("""UPDATE events SET created_at=NOW()-INTERVAL 2 DAY,
                       start_time=NOW()-INTERVAL 1 HOUR,end_time=NOW()+INTERVAL 1 HOUR
                       WHERE event_id=%s""", (eid,))
        self.assertEqual(self.post_status(uid, 0).status_code, 302)
        self.assertTrue(self.state(uid)['is_active'])

        # A paid ticket for an ended event must not block suspension.
        with self.app.app_context():
            execute("UPDATE events SET end_time=NOW()-INTERVAL 1 MINUTE WHERE event_id=%s", (eid,))
        self.assertEqual(self.post_status(uid, 0).status_code, 302)
        self.assertFalse(self.state(uid)['is_active'])
        self.assertEqual(self.post_status(uid, 1).status_code, 302)
        self.assertTrue(self.state(uid)['is_active'])

        # A cancelled order must not block suspension, even for a future event.
        with self.app.app_context():
            execute("""UPDATE events SET start_time=NOW()+INTERVAL 2 DAY,
                       end_time=NOW()+INTERVAL 2 DAY+INTERVAL 1 HOUR WHERE event_id=%s""", (eid,))
            execute("UPDATE orders SET status='cancelled',cancelled_at=NOW() WHERE order_id=%s", (oid,))
        self.assertEqual(self.post_status(uid, 0).status_code, 302)
        self.assertFalse(self.state(uid)['is_active'])
        self.assertEqual(self.post_status(uid, 1).status_code, 302)
        self.assertTrue(self.state(uid)['is_active'])

    def test_access_and_csrf(self):
        self.assertEqual(self.admin.post('/admin/users/0/status', data={'active':'0'}).status_code, 403)
        self.assertEqual(self.admin.get('/admin/users/0/status').status_code, 405)
        self.assertEqual(self.post_status(0, 'bad').status_code, 400)
        client = self.app.test_client()
        self.assertEqual(client.post('/auth/login', data={'email':'ayse.yilmaz@example.com','password':'DemoPass123!'}).status_code, 302)
        with client.session_transaction() as s:
            s['admin_csrf'] = 'test-only-token'
        self.assertEqual(client.post('/admin/users/0/status', data={'active':'0','csrf_token':'test-only-token'}).status_code, 403)
        self.assertEqual(client.get('/admin/users/audit').status_code, 403)

    def test_q05(self):
        captured = []
        def record(sender, template, context, **extra):
            captured.append(context)
        with template_rendered.connected_to(record, self.app):
            response = self.admin.get('/admin/users/audit')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(captured)
        self.assertFalse(captured[-1]['error'])
        self.assertEqual(captured[-1]['issues'], [], 'Q-05 returned inconsistencies')


if __name__ == '__main__':
    unittest.main(verbosity=2)
