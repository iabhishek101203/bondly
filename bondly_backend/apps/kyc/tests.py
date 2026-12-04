"""Tests for KYC app: submission, status, duplicate prevention."""

import json
from django.test import TestCase
from rest_framework.test import APIClient
from apps.users.models import BondlyUser
from apps.kyc.models import KycRequest


def make_speaker(uid='uid_k001'):
    return BondlyUser.objects.create(
        firebase_uid=uid, name='KYC Speaker',
        email=f'{uid}@test.com', role='speaker',
    )


def auth_client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


KYC_PAYLOAD = {
    'aadhar_last4': '1234',
    'pan_number': 'ABCDE1234F',
    'phone': '9876543210',
    'bank_name': 'HDFC',
    'bank_account_last4': '5678',
    'ifsc_code': 'HDFC0001234',
    'upi_id': 'speaker@upi',
}


class KycSubmitTest(TestCase):

    def setUp(self):
        self.user = make_speaker()
        self.client = auth_client(self.user)

    def test_submit_kyc_creates_record(self):
        response = self.client.post(
            '/api/kyc/submit/',
            data=json.dumps(KYC_PAYLOAD),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(KycRequest.objects.filter(user=self.user).exists())
        self.user.refresh_from_db()
        self.assertEqual(self.user.kyc_status, 'pending')

    def test_resubmit_after_rejection_allowed(self):
        KycRequest.objects.create(
            user=self.user,
            status=KycRequest.Status.REJECTED,
            **{k: v for k, v in KYC_PAYLOAD.items()},
        )
        response = self.client.post(
            '/api/kyc/submit/',
            data=json.dumps(KYC_PAYLOAD),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)  # update, not create

    def test_already_approved_returns_409(self):
        KycRequest.objects.create(
            user=self.user,
            status=KycRequest.Status.APPROVED,
        )
        response = self.client.post(
            '/api/kyc/submit/',
            data=json.dumps(KYC_PAYLOAD),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 409)


class KycStatusTest(TestCase):

    def setUp(self):
        self.user = make_speaker()
        self.client = auth_client(self.user)

    def test_status_none_when_no_request(self):
        response = self.client.get('/api/kyc/status/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['status'], 'none')

    def test_status_pending_after_submit(self):
        KycRequest.objects.create(user=self.user, status='pending')
        response = self.client.get('/api/kyc/status/')
        self.assertEqual(response.json()['data']['status'], 'pending')
