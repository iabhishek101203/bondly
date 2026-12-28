"""Tests for deployment readiness: Neon DATABASE_URL parsing and health check."""

from unittest.mock import patch

from django.test import TestCase

from bondly_backend.settings import parse_database_url


class DatabaseUrlParserTests(TestCase):

    def test_parses_neon_pooled_url_with_sslmode_and_encoded_password(self):
        url = (
            'postgresql://bondly_user:p%40ss%23word%2F1@ep-cool-pooler.ap-southeast-1.aws.neon.tech:5432'
            '/neondb?sslmode=require&channel_binding=require'
        )
        cfg = parse_database_url(url)
        self.assertEqual(cfg['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual(cfg['NAME'], 'neondb')
        self.assertEqual(cfg['USER'], 'bondly_user')
        self.assertEqual(cfg['PASSWORD'], 'p@ss#word/1')
        self.assertEqual(cfg['HOST'], 'ep-cool-pooler.ap-southeast-1.aws.neon.tech')
        self.assertEqual(cfg['PORT'], '5432')
        self.assertEqual(cfg['OPTIONS']['sslmode'], 'require')
        self.assertTrue(cfg['CONN_HEALTH_CHECKS'])

    def test_forces_sslmode_require_when_omitted(self):
        cfg = parse_database_url('postgres://u:p@db.example.com/bondly')
        self.assertEqual(cfg['NAME'], 'bondly')
        self.assertEqual(cfg['PORT'], '5432')
        self.assertEqual(cfg['OPTIONS']['sslmode'], 'require')

    def test_invalid_url_raises_value_error(self):
        with self.assertRaises(ValueError):
            parse_database_url('mysql://u:p@host/db')
        with self.assertRaises(ValueError):
            parse_database_url('postgres://u:p@host/')


class HealthCheckTests(TestCase):

    def test_health_check_returns_200_when_db_ok(self):
        response = self.client.get('/health/')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['status'], 'ok')
        self.assertEqual(body['database'], 'ok')

    @patch('bondly_backend.urls.connection.ensure_connection', side_effect=RuntimeError('db down'))
    def test_health_check_returns_503_when_db_unavailable(self, mock_conn):
        response = self.client.get('/health/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['status'], 'unhealthy')
