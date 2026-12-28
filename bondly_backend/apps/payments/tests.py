"""Tests for payments app: order creation, verification, idempotency."""

import hashlib
import hmac
import json
from unittest.mock import patch, MagicMock
from django.test import TestCase
from rest_framework.test import APIClient
from apps.users.models import BondlyUser
from apps.payments.models import Payment, RazorpayWebhookEvent
from apps.wallet.models import Wallet


def make_user(uid='uid_p001'):
    return BondlyUser.objects.create(
        firebase_uid=uid, name='Payer', email=f'{uid}@test.com', role='listener',
    )


def auth_client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


ORDER_PAYLOAD = {
    'package_id': 'popular',
    'idempotency_key': 'order-retry-1',
}


class CreateOrderTest(TestCase):

    def setUp(self):
        self.user = make_user()
        self.client = auth_client(self.user)

    @patch('apps.payments.views._get_razorpay_client')
    def test_create_order_returns_order_id(self, mock_client):
        rz = MagicMock()
        rz.order.create.return_value = {'id': 'order_test_abc123'}
        mock_client.return_value = rz

        response = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(ORDER_PAYLOAD),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()['data']
        self.assertEqual(data['order_id'], 'order_test_abc123')
        self.assertEqual(data['amount'], 19900)
        self.assertIn('key_id', data)  # public key sent — secret never sent

    @patch('apps.payments.views._get_razorpay_client')
    def test_payment_record_created(self, mock_client):
        rz = MagicMock()
        rz.order.create.return_value = {'id': 'order_test_xyz789'}
        mock_client.return_value = rz

        self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(ORDER_PAYLOAD),
            content_type='application/json',
        )
        self.assertTrue(Payment.objects.filter(
            user=self.user, razorpay_order_id='order_test_xyz789'
        ).exists())

    def test_invalid_payload_returns_400(self):
        response = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps({'package_id': 'x'}),  # missing required fields
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    @patch('apps.payments.views._get_razorpay_client')
    def test_client_cannot_choose_price_or_token_amount(self, mock_client):
        rz = MagicMock()
        rz.order.create.return_value = {'id': 'order_server_price'}
        mock_client.return_value = rz
        payload = {
            **ORDER_PAYLOAD,
            'tokens': 1,
            'bonus_tokens': 0,
            'amount_paise': 100,
        }

        response = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['data']['amount'], 19900)
        rz.order.create.assert_called_once()
        self.assertEqual(rz.order.create.call_args.args[0]['amount'], 19900)

    @patch('apps.payments.views._get_razorpay_client')
    def test_unknown_package_returns_400(self, mock_client):
        payload = {
            'package_id': 'does_not_exist',
            'idempotency_key': 'order-unknown-1',
        }

        response = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(payload),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Payment.objects.filter(user=self.user).exists())
        mock_client.assert_not_called()

    @patch('apps.payments.views._get_razorpay_client')
    def test_payment_record_persists_server_catalog_pricing(self, mock_client):
        rz = MagicMock()
        rz.order.create.return_value = {'id': 'order_elite_catalog'}
        mock_client.return_value = rz

        self.client.post(
            '/api/payments/create-order/',
            data=json.dumps({
                'package_id': 'elite',
                'idempotency_key': 'order-elite-1',
            }),
            content_type='application/json',
        )

        payment = Payment.objects.get(user=self.user, razorpay_order_id='order_elite_catalog')
        # Values must come from TOKEN_PACKAGES, never from the request.
        self.assertEqual(payment.package_id, 'elite')
        self.assertEqual(payment.tokens, 3000)
        self.assertEqual(payment.bonus_tokens, 700)
        self.assertEqual(payment.amount_paise, 149900)
        self.assertEqual(payment.total_tokens, 3700)
        self.assertEqual(rz.order.create.call_args.args[0]['amount'], 149900)

    @patch('apps.payments.views._get_razorpay_client')
    def test_order_retry_with_same_idempotency_key_reuses_order(self, mock_client):
        rz = MagicMock()
        rz.order.create.return_value = {'id': 'order_idempotent'}
        mock_client.return_value = rz

        first = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(ORDER_PAYLOAD),
            content_type='application/json',
        )
        second = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(ORDER_PAYLOAD),
            content_type='application/json',
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json()['data']['order_id'], second.json()['data']['order_id'])
        rz.order.create.assert_called_once()


class VerifyPaymentTest(TestCase):

    def setUp(self):
        self.user = make_user()
        self.client = auth_client(self.user)
        Wallet.objects.create(user=self.user, status=Wallet.Status.ACTIVE)
        self.payment = Payment.objects.create(
            user=self.user,
            razorpay_order_id='order_verify_001',
            package_id='basic',
            tokens=120,
            bonus_tokens=10,
            amount_paise=9900,
            status=Payment.Status.CREATED,
        )

    def _make_signature(self, order_id, payment_id, secret='test_secret'):
        msg = f'{order_id}|{payment_id}'.encode()
        return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()

    @patch('apps.payments.views._gateway_payment_matches', return_value=True)
    @patch('apps.payments.views._verify_razorpay_signature', return_value=True)
    def test_valid_payment_credits_wallet_once(self, mock_signature, mock_gateway):
        payload = {
            'razorpay_order_id': 'order_verify_001',
            'razorpay_payment_id': 'pay_test_111',
            'razorpay_signature': 'valid',
        }

        response = self.client.post(
            '/api/payments/verify/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.COMPLETED)
        self.assertTrue(self.payment.tokens_credited)
        wallet = Wallet.objects.get(user=self.user)
        self.assertEqual(wallet.token_balance, self.payment.total_tokens)
        duplicate = self.client.post(
            '/api/payments/verify/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        wallet.refresh_from_db()
        self.assertEqual(duplicate.status_code, 200)
        self.assertTrue(duplicate.json()['data']['already_processed'])
        self.assertEqual(wallet.token_balance, self.payment.total_tokens)

    @patch('apps.payments.views._verify_razorpay_signature', return_value=True)
    def test_already_credited_returns_success_idempotent(self, mock_signature):
        self.payment.status = Payment.Status.COMPLETED
        self.payment.tokens_credited = True
        self.payment.razorpay_payment_id = 'pay_test_222'
        self.payment.save()

        response = self.client.post(
            '/api/payments/verify/',
            data=json.dumps({
                'razorpay_order_id': 'order_verify_001',
                'razorpay_payment_id': 'pay_test_222',
                'razorpay_signature': 'valid',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['data']['already_processed'])

    @patch('apps.payments.views._verify_razorpay_signature', return_value=False)
    def test_bad_signature_does_not_credit_or_fail_payment(self, mock_signature):
        response = self.client.post(
            '/api/payments/verify/',
            data=json.dumps({
                'razorpay_order_id': 'order_verify_001',
                'razorpay_payment_id': 'pay_test_333',
                'razorpay_signature': 'invalid_signature',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.CREATED)
        self.assertFalse(self.payment.tokens_credited)

    @patch('apps.payments.views._get_razorpay_client')
    @patch('apps.payments.views._verify_razorpay_signature', return_value=True)
    def test_authorized_payment_marks_pending_without_credit(self, mock_sig, mock_client):
        rz = MagicMock()
        rz.payment.fetch.return_value = {
            'id': 'pay_auth_001',
            'order_id': 'order_verify_001',
            'amount': 9900,
            'currency': 'INR',
            'status': 'authorized',
        }
        mock_client.return_value = rz

        response = self.client.post(
            '/api/payments/verify/',
            data=json.dumps({
                'razorpay_order_id': 'order_verify_001',
                'razorpay_payment_id': 'pay_auth_001',
                'razorpay_signature': 'valid',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.json()['data']['pending'])
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertFalse(self.payment.tokens_credited)
        self.assertEqual(Wallet.objects.get(user=self.user).token_balance, 0)

    @patch('apps.payments.views._get_razorpay_client')
    @patch('apps.payments.views._verify_razorpay_signature', return_value=True)
    def test_failed_gateway_payment_marks_failed_without_credit(self, mock_sig, mock_client):
        rz = MagicMock()
        rz.payment.fetch.return_value = {
            'id': 'pay_fail_001',
            'order_id': 'order_verify_001',
            'amount': 9900,
            'currency': 'INR',
            'status': 'failed',
        }
        mock_client.return_value = rz

        response = self.client.post(
            '/api/payments/verify/',
            data=json.dumps({
                'razorpay_order_id': 'order_verify_001',
                'razorpay_payment_id': 'pay_fail_001',
                'razorpay_signature': 'valid',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.FAILED)
        self.assertFalse(self.payment.tokens_credited)
        self.assertEqual(Wallet.objects.get(user=self.user).token_balance, 0)
    def test_cancel_marks_order_cancelled(self):
        response = self.client.post(
            '/api/payments/cancel/',
            data=json.dumps({'razorpay_order_id': 'order_verify_001'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.CANCELLED)

    def test_cancel_cannot_change_authorized_or_captured_payment(self):
        self.payment.status = Payment.Status.PENDING
        self.payment.razorpay_payment_id = 'pay_already_authorized'
        self.payment.save(update_fields=['status', 'razorpay_payment_id'])

        response = self.client.post(
            '/api/payments/cancel/',
            data=json.dumps({'razorpay_order_id': 'order_verify_001'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(response.json()['data']['status'], Payment.Status.PENDING)

    def test_wrong_order_id_is_not_owned(self):
        response = self.client.post(
            '/api/payments/verify/',
            data=json.dumps({
                'razorpay_order_id': 'order_wrong',
                'razorpay_payment_id': 'pay_test_wrong',
                'razorpay_signature': 'invalid',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 404)

    @patch('apps.payments.views._gateway_payment_matches', return_value=True)
    @patch('apps.payments.views._verify_razorpay_signature', return_value=True)
    def test_duplicate_payment_id_cannot_be_assigned_to_two_orders(
        self, mock_signature, mock_gateway,
    ):
        other = Payment.objects.create(
            user=self.user,
            razorpay_order_id='order_verify_002',
            package_id='basic',
            tokens=120,
            bonus_tokens=10,
            amount_paise=9900,
        )
        payload = {
            'razorpay_order_id': 'order_verify_001',
            'razorpay_payment_id': 'pay_duplicate_1',
            'razorpay_signature': 'valid',
        }
        first = self.client.post(
            '/api/payments/verify/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        self.assertEqual(first.status_code, 200)

        payload['razorpay_order_id'] = 'order_verify_002'
        second = self.client.post(
            '/api/payments/verify/',
            data=json.dumps(payload),
            content_type='application/json',
        )
        self.assertEqual(second.status_code, 409)
        other.refresh_from_db()
        self.assertFalse(other.tokens_credited)


class WebhookTest(TestCase):

    def setUp(self):
        self.user = make_user(uid='uid_wh_001')
        Wallet.objects.create(user=self.user, status=Wallet.Status.ACTIVE)
        self.payment = Payment.objects.create(
            user=self.user,
            razorpay_order_id='order_wh_001',
            package_id='basic',
            tokens=120,
            bonus_tokens=10,
            amount_paise=9900,
            status=Payment.Status.CREATED,
        )
        self.secret = 'wh_test_secret_123'

    def _post_webhook(self, body_dict, secret=None, signature=None, event_id=None):
        raw = json.dumps(body_dict).encode('utf-8')
        if signature is None and secret:
            signature = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return self.client.post(
            '/api/payments/webhook/',
            data=raw,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=signature or '',
            HTTP_X_RAZORPAY_EVENT_ID=event_id or '',
        )

    def test_unset_webhook_secret_fails_closed_with_503(self):
        with self.settings(RAZORPAY_WEBHOOK_SECRET=''):
            resp = self._post_webhook({'event': 'payment.captured'})
        self.assertEqual(resp.status_code, 503)

    def test_invalid_webhook_signature_rejected_with_400(self):
        with self.settings(RAZORPAY_WEBHOOK_SECRET=self.secret):
            resp = self._post_webhook({'event': 'payment.captured'}, signature='bad-sig')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Wallet.objects.get(user=self.user).token_balance, 0)

    @patch('apps.payments.views._gateway_payment_matches', return_value=True)
    def test_captured_webhook_credits_once_and_blocks_duplicate(self, mock_gateway):
        body = {
            'event': 'payment.captured',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_111',
                        'order_id': 'order_wh_001',
                        'amount': 9900,
                        'currency': 'INR',
                        'status': 'captured',
                    }
                }
            },
        }
        with self.settings(RAZORPAY_WEBHOOK_SECRET=self.secret):
            first = self._post_webhook(body, secret=self.secret)
            second = self._post_webhook(body, secret=self.secret)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()['already_processed'])
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.COMPLETED)
        self.assertTrue(self.payment.tokens_credited)
        self.assertEqual(Wallet.objects.get(user=self.user).token_balance, 130)

    def test_webhook_amount_mismatch_rejected_without_credit(self):
        body = {
            'event': 'payment.captured',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_tamper',
                        'order_id': 'order_wh_001',
                        'amount': 100,
                        'currency': 'INR',
                        'status': 'captured',
                    }
                }
            },
        }
        with self.settings(RAZORPAY_WEBHOOK_SECRET=self.secret):
            resp = self._post_webhook(body, secret=self.secret)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Wallet.objects.get(user=self.user).token_balance, 0)

    @patch('apps.payments.views._gateway_payment_matches', return_value=True)
    def test_duplicate_event_id_is_replay_safe(self, mock_gateway):
        body = {
            'event': 'payment.captured',
            'payload': {'payment': {'entity': {
                'id': 'pay_wh_event_1',
                'order_id': 'order_wh_001',
                'amount': 9900,
                'currency': 'INR',
                'status': 'captured',
            }}},
        }
        with self.settings(RAZORPAY_WEBHOOK_SECRET=self.secret):
            first = self._post_webhook(
                body, secret=self.secret, event_id='rz-event-unique-1',
            )
            second = self._post_webhook(
                body, secret=self.secret, event_id='rz-event-unique-1',
            )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()['already_processed'])
        self.assertEqual(RazorpayWebhookEvent.objects.count(), 1)
        self.assertEqual(Wallet.objects.get(user=self.user).token_balance, 130)

    @patch('apps.payments.views._gateway_payment_matches', return_value=True)
    def test_duplicate_payment_id_for_another_order_is_blocked(self, mock_gateway):
        other = Payment.objects.create(
            user=self.user,
            razorpay_order_id='order_wh_002',
            package_id='basic',
            tokens=120,
            bonus_tokens=10,
            amount_paise=9900,
        )
        body = {
            'event': 'payment.captured',
            'payload': {'payment': {'entity': {
                'id': 'pay_wh_duplicate',
                'order_id': 'order_wh_001',
                'amount': 9900,
                'currency': 'INR',
                'status': 'captured',
            }}},
        }
        with self.settings(RAZORPAY_WEBHOOK_SECRET=self.secret):
            first = self._post_webhook(body, secret=self.secret)
        self.assertEqual(first.status_code, 200)

        body['payload']['payment']['entity']['order_id'] = 'order_wh_002'
        with self.settings(RAZORPAY_WEBHOOK_SECRET=self.secret):
            second = self._post_webhook(body, secret=self.secret)
        self.assertEqual(second.status_code, 409)
        other.refresh_from_db()
        self.assertFalse(other.tokens_credited)

    def test_failed_and_authorized_webhooks_update_status_without_credit(self):
        auth_body = {
            'event': 'payment.authorized',
            'payload': {'payment': {'entity': {'id': 'pay_wh_auth', 'order_id': 'order_wh_001'}}},
        }
        fail_body = {
            'event': 'payment.failed',
            'payload': {'payment': {'entity': {'id': 'pay_wh_fail', 'order_id': 'order_wh_001'}}},
        }
        with self.settings(RAZORPAY_WEBHOOK_SECRET=self.secret):
            r1 = self._post_webhook(auth_body, secret=self.secret)
            self.payment.refresh_from_db()
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(self.payment.status, Payment.Status.PENDING)

            r2 = self._post_webhook(fail_body, secret=self.secret)
            self.payment.refresh_from_db()
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(self.payment.status, Payment.Status.FAILED)

        self.assertFalse(self.payment.tokens_credited)
        self.assertEqual(Wallet.objects.get(user=self.user).token_balance, 0)
