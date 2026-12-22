"""Tests for KYC app: submission, status, duplicate prevention."""

import json
from unittest.mock import MagicMock
from django.test import TestCase
from django.utils import timezone as django_timezone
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
    'account_holder_name': 'Speaker Kumar',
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


class KycBankDetailValidationTest(TestCase):
    """Mandatory bank/identity fields: blank, whitespace, malformed, valid."""

    def setUp(self):
        self.user = make_speaker()
        self.client = auth_client(self.user)

    def _submit(self, payload):
        return self.client.post(
            '/api/kyc/submit/',
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_missing_mandatory_fields_returns_400(self):
        response = self._submit({'pan_number': 'ABCDE1234F'})
        self.assertEqual(response.status_code, 400)
        errors = response.json()['errors']
        for field in ['aadhar_last4', 'phone', 'account_holder_name', 'bank_name',
                      'bank_account_last4', 'ifsc_code']:
            self.assertIn(field, errors)

    def test_blank_and_whitespace_only_values_rejected(self):
        payload = {**KYC_PAYLOAD}
        payload['account_holder_name'] = '   '
        payload['bank_name'] = '    '
        payload['ifsc_code'] = ''
        response = self._submit(payload)
        self.assertEqual(response.status_code, 400)
        errors = response.json()['errors']
        self.assertIn('account_holder_name', errors)
        self.assertIn('bank_name', errors)
        self.assertIn('ifsc_code', errors)
        self.assertFalse(KycRequest.objects.filter(user=self.user).exists())

    def test_malformed_identity_and_bank_values_rejected(self):
        malformed = [
            ({**KYC_PAYLOAD, 'aadhar_last4': '12'}),
            ({**KYC_PAYLOAD, 'pan_number': '12345'}),
            ({**KYC_PAYLOAD, 'account_holder_name': '12345'}),
            ({**KYC_PAYLOAD, 'bank_account_last4': '12ab'}),
            ({**KYC_PAYLOAD, 'bank_account_number': '12345'}),
            ({**KYC_PAYLOAD, 'bank_account_number': '123456789012', 'bank_account_last4': '9999'}),
            ({**KYC_PAYLOAD, 'ifsc_code': 'HDFCXXXXXXX'}),
            ({**KYC_PAYLOAD, 'phone': '12'}),
            ({**KYC_PAYLOAD, 'upi_id': 'not-an-upi-id'}),
        ]
        for payload in malformed:
            response = self._submit(payload)
            self.assertEqual(response.status_code, 400,
                             msg=f'expected 400 for {payload}')

    def test_full_account_number_validated_and_masked_in_response(self):
        payload = {**KYC_PAYLOAD}
        payload.pop('bank_account_last4')
        payload['bank_account_number'] = '123456789012'
        response = self._submit(payload)
        self.assertEqual(response.status_code, 201)
        body = response.json()['data']
        self.assertEqual(body['bank_account_last4'], '9012')
        self.assertNotIn('bank_account_number', body)
        self.assertNotIn('123456789012', json.dumps(body))

    def test_valid_submission_normalizes_and_stores_masked_data(self):
        payload = {**KYC_PAYLOAD}
        payload['pan_number'] = ' abcde1234f '
        payload['ifsc_code'] = ' hdfc0001234 '
        response = self._submit(payload)
        self.assertEqual(response.status_code, 201)
        kyc = KycRequest.objects.get(user=self.user)
        self.assertEqual(kyc.pan_number, 'ABCDE1234F')
        self.assertEqual(kyc.ifsc_code, 'HDFC0001234')
        self.assertEqual(kyc.bank_account_last4, '5678')
        self.assertEqual(kyc.status, KycRequest.Status.PENDING)


class KycApprovalBankGuardTest(TestCase):
    """Staff cannot approve KYC records lacking mandatory bank details."""

    def setUp(self):
        self.user = make_speaker()

    def _admin(self):
        from django.contrib.admin.sites import AdminSite
        from apps.kyc.admin import KycRequestAdmin
        return KycRequestAdmin(KycRequest, AdminSite())

    def test_completeness_helper_detects_blank_fields(self):
        from apps.kyc.admin import _kyc_bank_details_complete
        complete = KycRequest.objects.create(
            user=self.user, status=KycRequest.Status.PENDING, **KYC_PAYLOAD,
        )
        blank_bank = KycRequest.objects.create(
            user=make_speaker(uid='uid_k_blankbank'), status=KycRequest.Status.PENDING,
            pan_number='ABCDE1234F',
        )
        self.assertTrue(_kyc_bank_details_complete(complete))
        self.assertFalse(_kyc_bank_details_complete(blank_bank))

    def test_save_model_blocks_approval_without_bank_details(self):
        from django.core.exceptions import ValidationError

        blank_bank = KycRequest.objects.create(
            user=self.user, status=KycRequest.Status.PENDING,
            pan_number='ABCDE1234F',
        )
        blank_bank.status = KycRequest.Status.APPROVED

        request = MagicMock()
        request.user.username = 'reviewer'
        form = MagicMock()
        form.changed_data = ['status']

        with self.assertRaises(ValidationError):
            self._admin().save_model(request, blank_bank, form, True)

        blank_bank.refresh_from_db()
        self.assertEqual(blank_bank.status, KycRequest.Status.PENDING)
        self.user.refresh_from_db()
        self.assertEqual(self.user.kyc_status, 'none')

    def test_save_model_blocks_approval_without_account_holder_or_valid_ifsc(self):
        from django.core.exceptions import ValidationError

        missing_holder = KycRequest.objects.create(
            user=self.user,
            status=KycRequest.Status.PENDING,
            pan_number='ABCDE1234F',
            account_holder_name='   ',
            bank_name='HDFC',
            bank_account_last4='5678',
            ifsc_code='INVALIDIFSC',
        )
        missing_holder.status = KycRequest.Status.APPROVED
        request = MagicMock()
        request.user.username = 'reviewer'
        form = MagicMock()
        form.changed_data = ['status']

        with self.assertRaises(ValidationError):
            self._admin().save_model(request, missing_holder, form, True)


class KycStatusTest(TestCase):

    def setUp(self):
        self.user = make_speaker()
        self.client = auth_client(self.user)

    def _get_status_data(self):
        response = self.client.get('/api/kyc/status/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        return response.json()['data']

    def test_status_none_when_no_request(self):
        data = self._get_status_data()
        self.assertEqual(data['status'], 'none')

    def test_status_payload_shape_matches_flutter_contract(self):
        # With a KYC request on file, the endpoint returns exactly the four
        # fields Flutter's KycStatusSnapshot.fromJson consumes.
        KycRequest.objects.create(user=self.user, status=KycRequest.Status.PENDING)
        data = self._get_status_data()
        self.assertEqual(
            set(data.keys()),
            {'status', 'rejection_reason', 'submitted_at', 'reviewed_at'},
        )

    def test_status_payload_without_request_omits_optional_fields(self):
        # The no-request branch returns only status + rejection_reason;
        # Flutter must parse missing submitted_at/reviewed_at as null.
        data = self._get_status_data()
        self.assertEqual(set(data.keys()), {'status', 'rejection_reason'})
        self.assertEqual(data['status'], 'none')

    def test_status_pending_after_submit(self):
        KycRequest.objects.create(user=self.user, status='pending')
        self.assertEqual(self._get_status_data()['status'], 'pending')

    def test_status_approved_after_admin_approval(self):
        kyc = KycRequest.objects.create(user=self.user, status=KycRequest.Status.PENDING)
        from apps.kyc.admin import _sync_user_kyc_status
        kyc.status = KycRequest.Status.APPROVED
        kyc.save()
        _sync_user_kyc_status(kyc)
        data = self._get_status_data()
        self.assertEqual(data['status'], 'approved')
        # Django stays the single source of truth for the mirror too.
        self.user.refresh_from_db()
        self.assertEqual(self.user.kyc_status, 'approved')

    def test_status_rejected_includes_reason(self):
        KycRequest.objects.create(
            user=self.user,
            status=KycRequest.Status.REJECTED,
            rejection_reason='PAN mismatch',
            reviewed_at=django_timezone.now(),
        )
        data = self._get_status_data()
        self.assertEqual(data['status'], 'rejected')
        self.assertEqual(data['rejection_reason'], 'PAN mismatch')
        self.assertIsNotNone(data['reviewed_at'])

    def test_status_is_scoped_to_requesting_user(self):
        other = make_speaker(uid='uid_k002')
        KycRequest.objects.create(user=other, status=KycRequest.Status.APPROVED)
        # self.user has no KYC request — must still read 'none'.
        self.assertEqual(self._get_status_data()['status'], 'none')
