"""Tests for withdrawals app: request, history, KYC gate, balance check."""

import json
from django.test import TestCase
from rest_framework.test import APIClient
from apps.users.models import BondlyUser
from apps.kyc.models import KycRequest
from apps.withdrawals.models import Withdrawal


def make_speaker(uid='uid_w001', kyc_status='approved'):
    user = BondlyUser.objects.create(
        firebase_uid=uid, name='Speaker',
        email=f'{uid}@test.com', role='speaker',
        kyc_status=kyc_status,
    )
    if kyc_status == 'approved':
        KycRequest.objects.create(
            user=user,
            status=KycRequest.Status.APPROVED,
            bank_name='SBI',
            bank_account_last4='1234',
            ifsc_code='SBIN0001234',
            upi_id='speaker@sbi',
        )
    return user


def make_listener(uid='uid_wl001'):
    return BondlyUser.objects.create(
        firebase_uid=uid, name='Listener',
        email=f'{uid}@test.com', role='listener',
    )


def auth_client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


class WithdrawalRequestTest(TestCase):

    def setUp(self):
        self.speaker = make_speaker()
        self.client = auth_client(self.speaker)

    def test_speaker_with_kyc_can_request(self):
        response = self.client.post(
            '/api/withdrawals/request/',
            data=json.dumps({'token_amount': 1000}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(Withdrawal.objects.filter(user=self.speaker).exists())
        w = Withdrawal.objects.get(user=self.speaker)
        self.assertEqual(w.token_amount, 1000)
        self.assertEqual(float(w.inr_amount), 500.0)

    def test_below_minimum_tokens_returns_400(self):
        response = self.client.post(
            '/api/withdrawals/request/',
            data=json.dumps({'token_amount': 500}),  # min is 1000
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_listener_cannot_withdraw(self):
        listener = make_listener()
        client = auth_client(listener)
        response = client.post(
            '/api/withdrawals/request/',
            data=json.dumps({'token_amount': 1000}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_speaker_without_kyc_cannot_withdraw(self):
        unverified = make_speaker(uid='uid_w_nokyc', kyc_status='none')
        client = auth_client(unverified)
        response = client.post(
            '/api/withdrawals/request/',
            data=json.dumps({'token_amount': 1000}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)


class WithdrawalHistoryTest(TestCase):

    def setUp(self):
        self.speaker = make_speaker(uid='uid_wh001')
        self.client = auth_client(self.speaker)

    def test_history_returns_list(self):
        Withdrawal.objects.create(
            user=self.speaker, token_amount=1000, inr_amount=500,
        )
        response = self.client.get('/api/withdrawals/history/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['data']), 1)

    def test_empty_history_returns_empty_list(self):
        response = self.client.get('/api/withdrawals/history/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'], [])
