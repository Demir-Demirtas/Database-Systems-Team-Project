"""Non-destructive smoke checks against the local M3 demo seed.
Run from the repository root: python tests/test_admin_smoke.py
No schema reload, INSERT, UPDATE or DELETE is expected. Only the CSRF
negative test sends a mutation request, with an invalid token and ID 0.
Requires original demo accounts and a running local MySQL server.
"""
from pathlib import Path
import sys
import unittest
from decimal import Decimal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app
from app.db import query
from flask import template_rendered


class AdminSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        if cls.app.config['DB_HOST'] not in ('localhost', '127.0.0.1', '::1'):
            raise RuntimeError('Refusing to test a non-local database.')
        cls.app.config.update(TESTING=True)
        cls.clients = {}
        for role, email in [('admin', 'admin@example.com'),
                            ('organizer', 'mehmet.kaya@example.com'),
                            ('attendee', 'ayse.yilmaz@example.com')]:
            client = cls.app.test_client()
            response = client.post('/auth/login', data={
                'email': email, 'password': 'DemoPass123!'
            })
            with client.session_transaction() as session:
                if response.status_code != 302 or session.get('role') != role:
                    raise RuntimeError(f'Demo login failed for {role}; check the seed.')
            cls.clients[role] = client

    def get_context(self, path, role='admin'):
        captured = []
        def record(sender, template, context, **extra):
            captured.append(context)
        with template_rendered.connected_to(record, self.app):
            response = self.clients[role].get(path)
        self.assertEqual(response.status_code, 200, path)
        self.assertTrue(captured, path)
        return captured[-1]

    def test_admin_pages(self):
        for path in ('/admin/', '/admin/categories', '/admin/venues',
                     '/admin/users', '/admin/reports', '/admin/venues/1'):
            with self.subTest(path=path):
                self.assertEqual(self.clients['admin'].get(path).status_code, 200)

    def test_attendee_denied(self):
        for path in ('/admin/', '/admin/categories', '/admin/venues',
                     '/admin/users', '/admin/reports'):
            with self.subTest(path=path):
                self.assertEqual(self.clients['attendee'].get(path).status_code, 403)

    def test_organizer_ownership(self):
        context = self.get_context('/admin/venues', 'organizer')
        self.assertTrue(context['rows'])
        self.assertTrue(all(r['created_by'] == 3 for r in context['rows']))
        self.assertEqual(self.clients['organizer'].get('/admin/venues/2/edit').status_code, 403)
        self.assertEqual(self.clients['organizer'].get('/admin/venues/1/edit').status_code, 200)
        self.assertEqual(self.clients['organizer'].get('/admin/users').status_code, 403)

    def test_anonymous_redirect(self):
        self.assertEqual(self.app.test_client().get('/admin/').status_code, 302)

    def test_mutation_csrf(self):
        client = self.clients['admin']
        self.assertEqual(client.post('/admin/categories/0/delete', data={}).status_code, 403)
        self.assertEqual(client.get('/admin/categories/0/delete').status_code, 405)

    def test_user_directory(self):
        context = self.get_context('/admin/users?role=organizer')
        self.assertTrue(context['rows'])
        self.assertTrue(all(r['role'] == 'organizer' for r in context['rows']))
        self.assertTrue(all('password_hash' not in r for r in context['rows']))
        context = self.get_context('/admin/users?status=inactive')
        self.assertTrue(all(not r['is_active'] and r['deleted_at'] is None for r in context['rows']))

    def test_report_totals(self):
        context = self.get_context('/admin/reports?date_from=2026-09-01&date_to=2027-07-01')
        categories, monthly = context['categories'], context['monthly']
        self.assertEqual(sum(r['tickets_sold'] for r in categories), sum(r['tickets_sold'] for r in monthly))
        self.assertEqual(sum((r['total_revenue'] for r in categories), Decimal(0)),
                         sum((r['total_revenue'] for r in monthly), Decimal(0)))
        with self.app.app_context():
            count = query("SELECT COUNT(*) AS n FROM events WHERE status = 'published' AND start_time >= %s AND start_time < %s", ('2026-09-01', '2027-07-01'), one=True)['n']
        self.assertEqual(sum(r['event_count'] for r in context['occupancy']), count)

    def test_report_invalid_range(self):
        response = self.clients['admin'].get('/admin/reports?date_from=2027-07-01&date_to=2026-09-01')
        self.assertEqual(response.status_code, 400)


if __name__ == '__main__':
    unittest.main(verbosity=2)
