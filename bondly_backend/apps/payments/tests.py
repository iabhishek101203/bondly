"""Tests for payments app: order creation, verification, idempotency."""

import hashlib
import hmac
import json
from unittest.mock import patch, MagicMock
from django.test import TestCase
from rest_framework.test import APIClient
from apps.users.models import BondlyUser
from apps.payments.models import Payment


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
    'tokens': 300,
    'bonus_tokens': 40,
    'amount_paise': 19900,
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


class VerifyPaymentTest(TestCase):

    def setUp(self):
        self.user = make_user()
        self.client = auth_client(self.user)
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

    @patch('apps.payments.views.settings')
    @patch('apps.payments.views._credit_tokens_firestore')
    def test_valid_signature_completes_payment(self, mock_credit, mock_settings):
        mock_settings.RAZORPAY_KEY_SECRET = 'test_secret'
        mock_settings.DEBUG = False
        sig = self._make_signature('order_verify_001', 'pay_test_111')

        response = self.client.post(
            '/api/payments/verify/',
            data=json.dumps({
                'razorpay_order_id': 'order_verify_001',
                'razorpay_payment_id': 'pay_test_111',
                'razorpay_signature': sig,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        mock_credit.assert_called_once()
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.COMPLETED)
        self.assertTrue(self.payment.tokens_credited)

    @patch('apps.payments.views.settings')
    @patch('apps.payments.views._credit_tokens_firestore')
    def test_already_credited_returns_success_idempotent(self, mock_credit, mock_settings):
        mock_settings.RAZORPAY_KEY_SECRET = 'test_secret'
        self.payment.status = Payment.Status.COMPLETED
        self.payment.tokens_credited = True
        self.payment.save()
        sig = self._make_signature('order_verify_001', 'pay_test_222')

        response = self.client.post(
            '/api/payments/verify/',
            data=json.dumps({
                'razorpay_order_id': 'order_verify_001',
                'razorpay_payment_id': 'pay_test_222',
                'razorpay_signature': sig,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['data']['already_processed'])
        mock_credit.assert_not_called()  # no double-credit

    @patch('apps.payments.views._credit_tokens_firestore')
    def test_bad_signature_fails_payment(self, mock_credit):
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
        mock_credit.assert_not_called()
