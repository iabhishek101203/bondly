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
from apps.wallet.models import Wallet, WalletOperation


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

    @patch('apps.users.authentication.verify_firebase_token')
    def test_existing_user_syncs_missing_verified_identity_fields(self, mock_verify):
        user = make_user(name='', firebase_uid='sync_identity_uid')
        mock_verify.return_value = {
            'uid': user.firebase_uid,
            'email': 'synced@example.com',
            'name': 'Synced Name',
            'phone_number': '+91 9876543210',
        }
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION='Bearer fake-valid-token')
        response = client.get('/api/users/me/')

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.email, 'synced@example.com')
        self.assertEqual(user.name, 'Synced Name')
        self.assertEqual(user.phone, '+91 9876543210')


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

    def test_put_me_rejects_blank_name(self):
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'name': '   '}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, 'Test User')

    def test_put_me_rejects_invalid_phone(self):
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'phone': 'not-a-phone'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, '')

    def test_put_me_accepts_valid_phone(self):
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'phone': '+91 98765-43210'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, '+91 98765-43210')

    def test_put_me_initializes_listener_role_once(self):
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'role': 'listener'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'listener')
        self.assertTrue(self.user.role_initialized)

    def test_put_me_cannot_self_assign_speaker_role(self):
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'role': 'speaker'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'listener')
        self.assertFalse(self.user.role_initialized)

    def test_put_me_rejects_unknown_role_value(self):
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'role': 'administrator'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertFalse(self.user.role_initialized)

    def test_initialized_role_resend_is_idempotent(self):
        self.user.role_initialized = True
        self.user.save(update_fields=['role_initialized'])
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'role': 'listener'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'listener')

    def test_admin_action_grants_speaker_access(self):
        from django.contrib.admin.sites import AdminSite
        from apps.users.admin import BondlyUserAdmin

        model_admin = BondlyUserAdmin(BondlyUser, AdminSite())
        model_admin.grant_speaker_access(
            MagicMock(), BondlyUser.objects.filter(pk=self.user.pk)
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'speaker')
        self.assertTrue(self.user.role_initialized)

    def test_admin_granted_speaker_cannot_be_changed_by_client(self):
        from django.contrib.admin.sites import AdminSite
        from apps.users.admin import BondlyUserAdmin

        model_admin = BondlyUserAdmin(BondlyUser, AdminSite())
        model_admin.grant_speaker_access(
            MagicMock(), BondlyUser.objects.filter(pk=self.user.pk)
        )
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'role': 'listener'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'speaker')

    def test_initialized_role_cannot_be_changed(self):
        self.user.role_initialized = True
        self.user.save(update_fields=['role_initialized'])
        response = self.client.put(
            '/api/users/me/',
            data=json.dumps({'role': 'speaker'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_get_user_by_uid(self):
        other = make_user(firebase_uid='uid_other_002', name='Other User')
        response = self.client.get(f'/api/users/{other.firebase_uid}/')
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data['name'], 'Other User')
        self.assertNotIn('email', data)
        self.assertNotIn('phone', data)
        self.assertNotIn('kyc_status', data)

    def test_speaker_request_marks_pending_without_granting_speaker_role(self):
        first = self.client.post('/api/users/me/speaker-request/')
        self.assertEqual(first.status_code, 201)
        data = first.json()['data']
        self.assertEqual(data['role'], 'listener')
        self.assertEqual(data['speaker_application_status'], 'pending')

        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'listener')
        self.assertTrue(self.user.role_initialized)
        self.assertEqual(self.user.speaker_application_status, 'pending')

        # Idempotent retry
        second = self.client.post('/api/users/me/speaker-request/')
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()['data']['speaker_application_status'], 'pending')

    def test_get_nonexistent_user_returns_404(self):
        response = self.client.get('/api/users/does_not_exist/')
        self.assertEqual(response.status_code, 404)


# ── Daily Reward Tests ─────────────────────────────────────────────────

class DailyRewardTest(TestCase):

    def setUp(self):
        self.user = make_user()
        Wallet.objects.create(user=self.user, status=Wallet.Status.ACTIVE)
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
        self.assertEqual(
            Wallet.objects.get(user=self.user).token_balance,
            10,
        )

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

    def test_claim_response_shape_matches_flutter_contract(self):
        response = self._claim()
        data = response.json()['data']
        self.assertEqual(
            set(data.keys()),
            {'already_claimed', 'tokens_awarded', 'streak',
             'base_tokens', 'bonus_tokens', 'wallet'},
        )
        wallet = data['wallet']
        self.assertEqual(wallet['status'], 'active')
        self.assertEqual(wallet['token_balance'], 10)

    def test_duplicate_claim_does_not_double_credit(self):
        self._claim()
        self._claim()

        wallet = Wallet.objects.get(user=self.user)
        self.assertEqual(wallet.token_balance, 10)
        self.assertEqual(
            DailyRewardLog.objects.filter(user=self.user).count(), 1,
        )
        self.assertEqual(
            WalletOperation.objects.filter(
                kind=WalletOperation.Kind.DAILY_REWARD
            ).count(), 1,
        )

    def test_claim_with_inactive_wallet_returns_409(self):
        wallet = Wallet.objects.get(user=self.user)
        wallet.status = Wallet.Status.PENDING_REVIEW
        wallet.save(update_fields=['status'])

        response = self._claim()

        self.assertEqual(response.status_code, 409)
        wallet.refresh_from_db()
        self.assertEqual(wallet.token_balance, 0)
        self.assertFalse(DailyRewardLog.objects.filter(user=self.user).exists())


class DailyRewardStatusTest(TestCase):
    """GET /api/users/rewards/daily/status/ — read-only reward summary."""

    def setUp(self):
        self.user = make_user()
        Wallet.objects.create(user=self.user, status=Wallet.Status.ACTIVE)
        self.client = auth_client(self.user)

    def _status(self):
        response = self.client.get('/api/users/rewards/daily/status/')
        self.assertEqual(response.status_code, 200)
        return response.json()['data']

    def test_status_before_any_claim(self):
        data = self._status()
        self.assertTrue(data['available'])
        self.assertFalse(data['already_claimed_today'])
        self.assertEqual(data['streak'], 1)
        self.assertEqual(data['today_reward_tokens'], 10)
        self.assertEqual(data['base_tokens'], 10)
        self.assertEqual(data['bonus_tokens'], 0)
        self.assertIsNone(data['last_claim_date'])
        self.assertEqual(data['wallet']['status'], 'active')
        self.assertEqual(data['wallet']['token_balance'], 0)

    def test_status_after_claim_marks_claimed(self):
        self.client.post('/api/users/rewards/daily/claim/')
        data = self._status()
        self.assertFalse(data['available'])
        self.assertTrue(data['already_claimed_today'])
        self.assertEqual(data['streak'], 1)
        self.assertEqual(data['last_claim_date'], date.today().isoformat())

    def test_status_is_stable_across_repeated_reads(self):
        # Simulates an app restart / screen reopen: fresh GET returns the
        # same claim availability without side effects.
        first = self._status()
        second = self._status()
        self.assertEqual(first, second)
        self.assertFalse(
            DailyRewardLog.objects.filter(user=self.user).exists(),
            msg='status must never create reward logs',
        )

    def test_status_projects_next_day_streak_and_reward(self):
        DailyRewardLog.objects.create(
            user=self.user,
            reward_date=date.today() - timedelta(days=1),
            tokens_awarded=10,
            streak_day=1,
        )
        data = self._status()
        self.assertTrue(data['available'])
        self.assertEqual(data['streak'], 2)
        self.assertEqual(data['today_reward_tokens'], 10)
        self.assertEqual(data['next_bonus_streak_day'], 3)

    def test_status_projects_third_day_bonus(self):
        DailyRewardLog.objects.create(
            user=self.user,
            reward_date=date.today() - timedelta(days=2),
            tokens_awarded=10, streak_day=1,
        )
        DailyRewardLog.objects.create(
            user=self.user,
            reward_date=date.today() - timedelta(days=1),
            tokens_awarded=10, streak_day=2,
        )
        data = self._status()
        self.assertEqual(data['streak'], 3)
        self.assertEqual(data['today_reward_tokens'], 35)
        self.assertEqual(data['bonus_tokens'], 25)

    def test_status_resets_streak_after_missed_day(self):
        DailyRewardLog.objects.create(
            user=self.user,
            reward_date=date.today() - timedelta(days=2),
            tokens_awarded=10, streak_day=5,
        )
        data = self._status()
        self.assertEqual(data['streak'], 1)
        self.assertEqual(data['today_reward_tokens'], 10)

    def test_status_with_inactive_wallet_reports_locked_balance(self):
        wallet = Wallet.objects.get(user=self.user)
        wallet.status = Wallet.Status.PENDING_REVIEW
        wallet.save(update_fields=['status'])

        data = self._status()
        self.assertEqual(data['wallet']['status'], 'pending_review')
        self.assertIsNone(data['wallet']['token_balance'])
