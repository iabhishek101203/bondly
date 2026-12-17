"""Tests for payments app: order creation, verification, idempotency."""

import hashlib
import hmac
import json
from unittest.mock import patch, MagicMock
from django.test import TestCase
from rest_framework.test import APIClient
from apps.users.models import BondlyUser
from apps.payments.models import Payment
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
