"""Tests for calls app: Agora token generation, participant auth, server billing, idempotency."""

import json
import hmac
import hashlib
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.calls.models import CallSession
from apps.calls.agora_token import firebase_uid_to_agora_uid
from apps.users.models import BondlyUser
from apps.wallet.models import Wallet, WalletOperation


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

    @patch('apps.calls.views.build_rtc_token', return_value='stub-token-abc')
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
        self.assertIn('app_id', data)
        self.assertNotIn('app_certificate', data)
        self.assertEqual(data['token'], 'stub-token-abc')
        self.assertFalse(data['call_billing_enabled'])
        mock_build.assert_called_once()

    @patch('apps.calls.views.build_rtc_token', return_value='stub-token-xyz')
    def test_call_session_created_in_db(self, mock_build):
        response = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': self.callee.firebase_uid}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(CallSession.objects.filter(caller=self.caller).exists())

    @patch('apps.calls.views.build_rtc_token', return_value='stub')
    def test_token_for_unknown_callee_returns_404(self, mock_build):
        response = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': 'nonexistent_uid'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 404)
        mock_build.assert_not_called()

    @patch('apps.calls.views.build_rtc_token', return_value='stub')
    def test_cannot_call_self_or_omit_callee(self, mock_build):
        missing = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'call_type': 'audio'}),
            content_type='application/json',
        )
        self.assertEqual(missing.status_code, 400)

        self_call = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': self.caller.firebase_uid}),
            content_type='application/json',
        )
        self.assertEqual(self_call.status_code, 400)
        mock_build.assert_not_called()

    @override_settings(DEBUG=False, AGORA_APP_ID='', AGORA_APP_CERTIFICATE='')
    def test_missing_agora_credentials_fails_closed_with_503(self):
        response = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': self.callee.firebase_uid}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(CallSession.objects.filter(caller=self.caller).exists())

    @override_settings(DEBUG=True, AGORA_APP_ID='', AGORA_APP_CERTIFICATE='')
    def test_debug_mode_never_returns_stub_token(self):
        response = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': self.callee.firebase_uid}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(CallSession.objects.filter(caller=self.caller).exists())

    @override_settings(
        AGORA_APP_ID='0123456789abcdef0123456789abcdef',
        AGORA_APP_CERTIFICATE='fedcba9876543210fedcba9876543210',
    )
    def test_token_builder_called_when_credentials_configured(self):
        response = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': self.callee.firebase_uid, 'call_type': 'video'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()['data']
        self.assertEqual(data['app_id'], '0123456789abcdef0123456789abcdef')
        self.assertTrue(data['token'])
        self.assertNotIn('stub-agora-token', data['token'])
        self.assertNotIn('fedcba9876543210fedcba9876543210', json.dumps(data))

    @patch('apps.calls.views.build_rtc_token', return_value='callee-token')
    def test_callee_can_join_and_stranger_is_blocked(self, mock_build):
        session = CallSession.objects.create(
            channel_name='bondly_join_test',
            caller=self.caller,
            callee=self.callee,
            call_type='audio',
            status=CallSession.CallStatus.INITIATED,
        )
        stranger = make_user(uid='uid_join_stranger')
        stranger_resp = auth_client(stranger).post(f'/api/calls/{session.id}/join/')
        self.assertEqual(stranger_resp.status_code, 403)

        callee_resp = auth_client(self.callee).post(f'/api/calls/{session.id}/join/')
        self.assertEqual(callee_resp.status_code, 200)
        self.assertEqual(callee_resp.json()['data']['token'], 'callee-token')
        session.refresh_from_db()
        self.assertEqual(session.status, CallSession.CallStatus.INITIATED)
        self.assertIsNone(session.connected_at)
        self.assertIsNone(session.callee_joined_at)

    def test_connect_endpoint_never_marks_session_connected(self):
        session = CallSession.objects.create(
            channel_name='bondly_connect_test',
            caller=self.caller,
            callee=self.callee,
            call_type='audio',
            status=CallSession.CallStatus.INITIATED,
        )
        response = self.client.post(f'/api/calls/{session.id}/connect/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['data']['connection_verified'])
        session.refresh_from_db()
        self.assertIsNone(session.connected_at)
        self.assertEqual(session.status, CallSession.CallStatus.INITIATED)


class CallEndTest(TestCase):

    def setUp(self):
        self.caller = make_user(uid='uid_ce_caller')
        self.callee = make_user(uid='uid_ce_callee', role='speaker')
        self.caller_wallet = Wallet.objects.create(
            user=self.caller, status=Wallet.Status.ACTIVE, token_balance=100,
        )
        self.callee_wallet = Wallet.objects.create(
            user=self.callee, status=Wallet.Status.ACTIVE, earning_balance=0,
        )
        self.session = CallSession.objects.create(
            channel_name='bondly_testchannel',
            caller=self.caller,
            callee=self.callee,
            call_type='audio',
            status=CallSession.CallStatus.ACTIVE,
            connected_at=timezone.now() - timedelta(seconds=90),
            caller_joined_at=timezone.now() - timedelta(seconds=100),
            callee_joined_at=timezone.now() - timedelta(seconds=90),
        )
        self.client = auth_client(self.caller)

    def test_caller_ends_call_with_billing_disabled_uses_server_duration(self):
        # Client attempts to supply fake duration/tokens; server must ignore them.
        response = self.client.post(
            f'/api/calls/{self.session.id}/end/',
            data=json.dumps({
                'duration_seconds': 9999,
                'tokens_deducted': 500,
                'tokens_earned': 500,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, CallSession.CallStatus.COMPLETED)
        self.assertGreaterEqual(self.session.duration_seconds, 89)
        self.assertLessEqual(self.session.duration_seconds, 100)
        self.assertEqual(self.session.tokens_deducted, 0)
        self.assertEqual(self.session.tokens_earned, 0)
        self.assertEqual(self.session.billing_status, CallSession.BillingStatus.DISABLED)

    def test_stranger_cannot_end_call(self):
        stranger = make_user(uid='uid_stranger')
        client = auth_client(stranger)
        response = client.post(f'/api/calls/{self.session.id}/end/')
        self.assertEqual(response.status_code, 403)

    @override_settings(
        CALL_BILLING_ENABLED=True,
        CALL_AUDIO_TOKENS_PER_MIN=10,
        CALL_VIDEO_TOKENS_PER_MIN=20,
    )
    def test_billing_enabled_charges_server_rate_and_is_idempotent(self):
        # Client end requests must not charge; only Agora channel destruction
        # is allowed to settle billing.
        first = self.client.post(
            f'/api/calls/{self.session.id}/end/',
            data=json.dumps({'tokens_deducted': 1, 'duration_seconds': 1}),
            content_type='application/json',
        )
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.json()['data']['already_ended'])
        self.assertTrue(first.json()['data']['awaiting_agora_callback'])

        self.session.refresh_from_db()
        self.caller_wallet.refresh_from_db()
        self.callee_wallet.refresh_from_db()
        self.assertEqual(self.session.tokens_deducted, 0)
        self.assertEqual(self.session.tokens_earned, 0)
        self.assertFalse(WalletOperation.objects.filter(
            idempotency_key=f'call:{self.session.pk}'
        ).exists())

        # Duplicate client end retries remain awaiting callback.
        second = auth_client(self.callee).post(f'/api/calls/{self.session.id}/end/')
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()['data']['awaiting_agora_callback'])
        self.caller_wallet.refresh_from_db()
        self.callee_wallet.refresh_from_db()
        self.assertEqual(self.caller_wallet.token_balance, 100)
        self.assertEqual(self.callee_wallet.earning_balance, 0)

    @override_settings(
        CALL_BILLING_ENABLED=True,
        CALL_AUDIO_TOKENS_PER_MIN=10,
    )
    @patch('apps.calls.views.build_rtc_token', return_value='stub')
    def test_insufficient_balance_blocks_call_initiation(self, mock_build):
        self.caller_wallet.token_balance = 5
        self.caller_wallet.save(update_fields=['token_balance'])
        response = self.client.post(
            '/api/calls/agora-token/',
            data=json.dumps({'callee_uid': self.callee.firebase_uid, 'call_type': 'audio'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 409)
        mock_build.assert_not_called()

    @override_settings(
        CALL_BILLING_ENABLED=True,
        CALL_AUDIO_TOKENS_PER_MIN=10,
    )
    def test_abandoned_unconnected_call_charges_zero(self):
        unconnected = CallSession.objects.create(
            channel_name='bondly_abandoned',
            caller=self.caller,
            callee=self.callee,
            call_type='audio',
            status=CallSession.CallStatus.INITIATED,
            connected_at=None,
        )
        response = self.client.post(
            f'/api/calls/{unconnected.id}/end/',
            data=json.dumps({'reason': 'abandoned'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        unconnected.refresh_from_db()
        self.assertEqual(unconnected.status, CallSession.CallStatus.ABANDONED)
        self.assertEqual(unconnected.duration_seconds, 0)
        self.assertEqual(unconnected.tokens_deducted, 0)
        self.caller_wallet.refresh_from_db()
        self.assertEqual(self.caller_wallet.token_balance, 100)

    def test_rejected_unconnected_call_is_missed(self):
        unconnected = CallSession.objects.create(
            channel_name='bondly_rejected',
            caller=self.caller,
            callee=self.callee,
            call_type='audio',
            status=CallSession.CallStatus.INITIATED,
        )
        response = auth_client(self.callee).post(
            f'/api/calls/{unconnected.id}/end/',
            data=json.dumps({'reason': 'rejected'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        unconnected.refresh_from_db()
        self.assertEqual(unconnected.status, CallSession.CallStatus.MISSED)
        self.assertEqual(unconnected.duration_seconds, 0)

    def test_failed_unconnected_call_is_failed(self):
        unconnected = CallSession.objects.create(
            channel_name='bondly_failed',
            caller=self.caller,
            callee=self.callee,
            call_type='audio',
            status=CallSession.CallStatus.INITIATED,
        )
        response = auth_client(self.caller).post(
            f'/api/calls/{unconnected.id}/end/',
            data=json.dumps({'reason': 'failed'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        unconnected.refresh_from_db()
        self.assertEqual(unconnected.status, CallSession.CallStatus.FAILED)
        self.assertEqual(unconnected.duration_seconds, 0)

    @override_settings(
        CALL_BILLING_ENABLED=True,
        CALL_AUDIO_TOKENS_PER_MIN=10,
    )
    def test_mid_call_insufficient_balance_settles_safely_without_negative(self):
        # Client end requests cannot settle billing, even if the caller balance is low.
        self.caller_wallet.token_balance = 12
        self.caller_wallet.save(update_fields=['token_balance'])

        response = self.client.post(f'/api/calls/{self.session.id}/end/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['data']['awaiting_agora_callback'])
        self.session.refresh_from_db()
        self.caller_wallet.refresh_from_db()
        self.callee_wallet.refresh_from_db()
        self.assertEqual(self.session.billing_status, CallSession.BillingStatus.DISABLED)
        self.assertEqual(self.session.tokens_deducted, 0)
        self.assertEqual(self.session.tokens_earned, 0)
        self.assertEqual(self.caller_wallet.token_balance, 12)
        self.assertEqual(self.callee_wallet.earning_balance, 0)


class AgoraNotificationsTest(TestCase):

    def setUp(self):
        self.caller = make_user(uid='uid_notify_caller')
        self.callee = make_user(uid='uid_notify_callee', role='speaker')
        self.session = CallSession.objects.create(
            channel_name='bondly_notify_channel',
            caller=self.caller,
            callee=self.callee,
            call_type='audio',
            status=CallSession.CallStatus.INITIATED,
        )
        self.secret = 'test-agora-notification-secret'

    def _post_event(self, notice_id, event_type, uid, ts, extra=None):
        body = {
            'noticeId': notice_id,
            'productId': 1,
            'eventType': event_type,
            'notifyMs': 1770000000000,
            'sid': 'agora-session-id',
            'payload': {
                'channelName': self.session.channel_name,
                'uid': uid,
                'ts': ts,
                **(extra or {}),
            },
        }
        raw = json.dumps(body).encode('utf-8')
        signature = hmac.new(
            self.secret.encode('utf-8'),
            raw,
            hashlib.sha256,
        ).hexdigest()
        client = APIClient()
        return client.post(
            '/api/calls/agora-notifications/',
            data=raw,
            content_type='application/json',
            HTTP_AGORA_SIGNATURE_V2=signature,
        )

    @override_settings(AGORA_CUSTOMER_SECRET='')
    def test_unsigned_notification_is_rejected(self):
        body = json.dumps({
            'noticeId': 'unsigned-event',
            'eventType': 107,
            'payload': {'channelName': self.session.channel_name},
        }).encode('utf-8')
        response = APIClient().post(
            '/api/calls/agora-notifications/',
            data=body,
            content_type='application/json',
            HTTP_AGORA_SIGNATURE_V2='anything',
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(AGORA_CUSTOMER_SECRET='test-agora-notification-secret')
    def test_join_events_require_both_participants_before_connected(self):
        caller_uid = firebase_uid_to_agora_uid(self.caller.firebase_uid)
        callee_uid = firebase_uid_to_agora_uid(self.callee.firebase_uid)

        caller_join = self._post_event(
            'notice-caller-join', 107, caller_uid, 1770000000,
        )
        self.assertEqual(caller_join.status_code, 200)
        self.session.refresh_from_db()
        self.assertIsNone(self.session.connected_at)
        self.assertEqual(self.session.status, CallSession.CallStatus.INITIATED)

        callee_join = self._post_event(
            'notice-callee-join', 107, callee_uid, 1770000060,
        )
        self.assertEqual(callee_join.status_code, 200)
        self.session.refresh_from_db()
        self.assertIsNotNone(self.session.connected_at)
        self.assertIsNotNone(self.session.caller_joined_at)
        self.assertIsNotNone(self.session.callee_joined_at)
        self.assertEqual(self.session.status, CallSession.CallStatus.ACTIVE)

    @override_settings(AGORA_CUSTOMER_SECRET='test-agora-notification-secret')
    def test_millisecond_join_timestamp_is_normalized_without_untrusted_fallback(self):
        caller_uid = firebase_uid_to_agora_uid(self.caller.firebase_uid)
        callee_uid = firebase_uid_to_agora_uid(self.callee.firebase_uid)

        self._post_event(
            'notice-millis-caller', 107, caller_uid, 1770000000000,
        )
        self._post_event(
            'notice-millis-callee', 107, callee_uid, 1770000060000,
        )

        self.session.refresh_from_db()
        self.assertIsNotNone(self.session.connected_at)
        self.assertGreaterEqual(
            int(self.session.connected_at.timestamp()),
            1770000060,
        )

    @override_settings(AGORA_CUSTOMER_SECRET='test-agora-notification-secret')
    def test_invalid_join_timestamp_does_not_mark_participant_connected(self):
        caller_uid = firebase_uid_to_agora_uid(self.caller.firebase_uid)

        response = self._post_event(
            'notice-invalid-timestamp', 107, caller_uid, 999999999999999999999,
        )

        self.assertEqual(response.status_code, 200)
        self.session.refresh_from_db()
        self.assertIsNone(self.session.caller_joined_at)
        self.assertIsNone(self.session.connected_at)

    @override_settings(AGORA_CUSTOMER_SECRET='test-agora-notification-secret')
    def test_duplicate_join_notification_is_replay_safe(self):
        caller_uid = firebase_uid_to_agora_uid(self.caller.firebase_uid)
        first = self._post_event(
            'notice-replay-join', 107, caller_uid, 1770000000,
        )
        second = self._post_event(
            'notice-replay-join', 107, caller_uid, 1770000000,
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()['already_processed'])
        self.assertEqual(
            CallSession.objects.get(pk=self.session.pk).agora_events.count(),
            1,
        )

    @override_settings(
        AGORA_CUSTOMER_SECRET='test-agora-notification-secret',
        CALL_BILLING_ENABLED=False,
    )
    def test_leave_event_ends_and_records_server_duration(self):
        caller_uid = firebase_uid_to_agora_uid(self.caller.firebase_uid)
        callee_uid = firebase_uid_to_agora_uid(self.callee.firebase_uid)
        self._post_event('notice-call-caller', 107, caller_uid, 1770000000)
        self._post_event('notice-call-callee', 107, callee_uid, 1770000060)
        left = self._post_event(
            'notice-call-destroyed', 102, callee_uid, 1770000150,
        )
        self.assertEqual(left.status_code, 200)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, CallSession.CallStatus.COMPLETED)
        self.assertEqual(self.session.duration_seconds, 90)
        self.assertEqual(self.session.billing_status, CallSession.BillingStatus.DISABLED)

    @override_settings(
        AGORA_CUSTOMER_SECRET='test-agora-notification-secret',
        CALL_BILLING_ENABLED=True,
    )
    def test_individual_leave_event_does_not_settle_active_call(self):
        caller_uid = firebase_uid_to_agora_uid(self.caller.firebase_uid)
        callee_uid = firebase_uid_to_agora_uid(self.callee.firebase_uid)
        self._post_event('notice-participant-caller', 107, caller_uid, 1770000000)
        self._post_event('notice-participant-callee', 107, callee_uid, 1770000060)

        left = self._post_event(
            'notice-participant-left', 108, callee_uid, 1770000150,
        )

        self.assertEqual(left.status_code, 200)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, CallSession.CallStatus.ACTIVE)
        self.assertEqual(self.session.tokens_deducted, 0)
        self.assertFalse(WalletOperation.objects.filter(
            idempotency_key=f'call:{self.session.pk}'
        ).exists())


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
