"""Tests for calls app: Agora token generation, call sessions, recent calls."""

import json
from unittest.mock import patch
from django.test import TestCase
from rest_framework.test import APIClient
from apps.users.models import BondlyUser
from apps.calls.models import CallSession


def make_user(uid='uid_c001', role='listener'):
    return BondlyUser.objects.create(
        firebase_uid=uid, name='Caller', email=f'{uid}@test.com', role=role,
    )


def auth_client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


class AgoraTokenTest(TestCase):

    def setUp(self):
        self.caller = make_user(uid='uid_c_caller')
        self.callee = make_user(uid='uid_c_callee', role='speaker')
        self.client = auth_client(self.caller)

    @patch('apps.calls.agora_token.build_rtc_token', return_value='stub-token-abc')
    def test_token_generated_for_valid_request(self, mock_build):
        response = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': self.callee.firebase_uid, 'call_type': 'audio'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()['data']
        self.assertIn('token', data)
        self.assertIn('channel_name', data)
        self.assertIn('session_id', data)
        self.assertEqual(data['token'], 'stub-token-abc')

    @patch('apps.calls.agora_token.build_rtc_token', return_value='stub-token-xyz')
    def test_call_session_created_in_db(self, mock_build):
        self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': self.callee.firebase_uid}),
            content_type='application/json',
        )
        self.assertTrue(CallSession.objects.filter(caller=self.caller).exists())

    @patch('apps.calls.agora_token.build_rtc_token', return_value='stub')
    def test_token_for_unknown_callee_returns_404(self, mock_build):
        response = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': 'nonexistent_uid'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 404)


class CallEndTest(TestCase):

    def setUp(self):
        self.caller = make_user(uid='uid_ce_caller')
        self.callee = make_user(uid='uid_ce_callee', role='speaker')
        self.session = CallSession.objects.create(
            channel_name='bondly_testchannel',
            caller=self.caller,
            callee=self.callee,
            call_type='audio',
            status='active',
        )
        self.client = auth_client(self.caller)

    def test_caller_can_end_call(self):
        response = self.client.post(
            f'/api/calls/{self.session.id}/end/',
            data=json.dumps({'duration_seconds': 120, 'tokens_deducted': 20}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, 'completed')
        self.assertEqual(self.session.duration_seconds, 120)

    def test_stranger_cannot_end_call(self):
        stranger = make_user(uid='uid_stranger')
        client = auth_client(stranger)
        response = client.post(f'/api/calls/{self.session.id}/end/')
        self.assertEqual(response.status_code, 403)


class RecentCallsTest(TestCase):

    def setUp(self):
        self.user = make_user(uid='uid_rc001')
        self.other = make_user(uid='uid_rc002', role='speaker')
        self.client = auth_client(self.user)

    def test_recent_calls_returns_list(self):
        CallSession.objects.create(
            channel_name='ch1', caller=self.user, callee=self.other,
            call_type='audio', status='completed', duration_seconds=90,
        )
        response = self.client.get('/api/calls/recent/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['data']), 1)

    def test_empty_recent_calls(self):
        response = self.client.get('/api/calls/recent/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'], [])
