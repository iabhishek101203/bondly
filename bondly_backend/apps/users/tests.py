"""
Tests for users app: authentication, profile, daily rewards.

We mock Firebase token verification so no real Firebase project is needed.
"""

import json
from datetime import date, timedelta
from unittest.mock import patch, MagicMock

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.users.models import BondlyUser, DailyRewardLog


# ── Helpers ──────────────────────────────────────────────────────────

def make_user(firebase_uid='uid_test_001', name='Test User', role='listener'):
    return BondlyUser.objects.create(
        firebase_uid=firebase_uid,
        name=name,
        email=f'{firebase_uid}@test.com',
        role=role,
    )


def auth_client(user: BondlyUser) -> APIClient:
    """Return an APIClient that simulates a verified Firebase token for `user`."""
    client = APIClient()
    # Patch FirebaseAuthentication.authenticate to return our test user
    client.force_authenticate(user=user)
    return client


# ── Authentication Tests ──────────────────────────────────────────────

class FirebaseAuthenticationTest(TestCase):

    def test_unauthenticated_request_returns_403(self):
        client = APIClient()
        response = client.get('/api/users/me/')
        self.assertIn(response.status_code, [401, 403])

    @patch('apps.users.authentication._get_firebase_app')
    @patch('apps.users.authentication.verify_firebase_token')
    def test_valid_token_creates_user(self, mock_verify, mock_app):
        uid = 'new_firebase_uid_999'
        mock_verify.return_value = {
            'uid': uid,
            'email': 'newuser@bondly.com',
            'name': 'New User',
        }
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Bearer fake-valid-token')
        response = client.get('/api/users/me/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(BondlyUser.objects.filter(firebase_uid=uid).exists())

    @patch('apps.users.authentication.verify_firebase_token')
    def test_invalid_token_returns_401(self, mock_verify):
        from rest_framework.exceptions import AuthenticationFailed
        mock_verify.side_effect = AuthenticationFailed('bad token')
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Bearer bad-token')
        response = client.get('/api/users/me/')
        self.assertEqual(response.status_code, 401)

    def test_missing_bearer_returns_401(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Token notatoken')
        response = client.get('/api/users/me/')
        self.assertIn(response.status_code, [401, 403])


# ── User Profile Tests ─────────────────────────────────────────────────

class UserProfileTest(TestCase):

    def setUp(self):
        self.user = make_user()
        self.client = auth_client(self.user)

    def test_get_me_returns_profile(self):
        response = self.client.get('/api/users/me/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['data']['firebase_uid'], self.user.firebase_uid)
        self.assertEqual(data['data']['name'], self.user.name)

    def test_put_me_updates_name(self):
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'name': 'Updated Name'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, 'Updated Name')

    def test_put_me_updates_role(self):
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'role': 'speaker'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'speaker')

    def test_get_user_by_uid(self):
        other = make_user(firebase_uid='uid_other_002', name='Other User')
        response = self.client.get(f'/api/users/{other.firebase_uid}/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['name'], 'Other User')

    def test_get_nonexistent_user_returns_404(self):
        response = self.client.get('/api/users/does_not_exist/')
        self.assertEqual(response.status_code, 404)


# ── Daily Reward Tests ─────────────────────────────────────────────────

class DailyRewardTest(TestCase):

    def setUp(self):
        self.user = make_user()
        self.client = auth_client(self.user)

    def _claim(self):
        return self.client.post('/api/users/rewards/daily/claim/')

    def test_first_claim_awards_tokens(self):
        response = self._claim()
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertFalse(data['already_claimed'])
        self.assertEqual(data['tokens_awarded'], 10)   # base only on day 1
        self.assertEqual(data['streak'], 1)

    def test_duplicate_claim_same_day_rejected(self):
        self._claim()  # first claim
        response = self._claim()  # same day
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertTrue(data['already_claimed'])

    def test_streak_increases_on_consecutive_days(self):
        today = date.today()
        yesterday = today - timedelta(days=1)
        # Pre-seed yesterday's log
        DailyRewardLog.objects.create(
            user=self.user,
            reward_date=yesterday,
            tokens_awarded=10,
            streak_day=1,
        )
        response = self._claim()
        data = response.json()['data']
        self.assertFalse(data['already_claimed'])
        self.assertEqual(data['streak'], 2)

    def test_streak_resets_after_gap(self):
        two_days_ago = date.today() - timedelta(days=2)
        # Pre-seed a log from 2 days ago (gap of 1 day → streak resets)
        DailyRewardLog.objects.create(
            user=self.user,
            reward_date=two_days_ago,
            tokens_awarded=10,
            streak_day=5,
        )
        response = self._claim()
        data = response.json()['data']
        self.assertEqual(data['streak'], 1)  # reset to 1

    def test_3day_streak_awards_bonus(self):
        today = date.today()
        # Pre-seed 2 consecutive days
        DailyRewardLog.objects.create(
            user=self.user, reward_date=today - timedelta(days=2),
            tokens_awarded=10, streak_day=1,
        )
        DailyRewardLog.objects.create(
            user=self.user, reward_date=today - timedelta(days=1),
            tokens_awarded=10, streak_day=2,
        )
        response = self._claim()
        data = response.json()['data']
        self.assertEqual(data['streak'], 3)
        self.assertEqual(data['tokens_awarded'], 35)   # 10 base + 25 bonus
        self.assertEqual(data['bonus_tokens'], 25)
