import re

from rest_framework import serializers
from .models import KycRequest


# Masked / partial data only — never full account numbers.
AADHAR_LAST4_RE = re.compile(r'^\d{4}$')
PAN_RE = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]$')
BANK_ACCOUNT_LAST4_RE = re.compile(r'^\d{4}$')
IFSC_RE = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')
UPI_RE = re.compile(r'^[A-Za-z0-9._\-]{2,64}@[A-Za-z]{2,20}$')
PHONE_RE = re.compile(r'^\+?[0-9]{10,15}$')


def _clean(value):
    """Normalize inbound strings: strip surrounding/inner whitespace."""
    if value is None:
        return ''
    return re.sub(r'\s+', '', str(value))


class KycSubmitSerializer(serializers.Serializer):
    """Validates the data Flutter sends when submitting KYC.

    Security rules:
      * Mandatory identity/bank fields must be present, non-blank after
        whitespace stripping, and format-valid — whitespace-only values are
        rejected exactly like missing ones.
      * Only masked data is accepted (Aadhar/bank last-4); full account
        numbers are never a field of this contract.
      * `upi_id` is optional but must be well-formed when supplied.
    """

    aadhar_last4 = serializers.CharField(required=True, max_length=4)
    pan_number = serializers.CharField(required=True, max_length=10)
    phone = serializers.CharField(required=True, max_length=20)
    bank_name = serializers.CharField(required=True, max_length=100)
    bank_account_last4 = serializers.CharField(required=True, max_length=4)
    ifsc_code = serializers.CharField(required=True, max_length=11)
    upi_id = serializers.CharField(required=False, allow_blank=True, max_length=50)
    firestore_kyc_id = serializers.CharField(required=False, allow_blank=True, max_length=128)

    def validate_aadhar_last4(self, value):
        cleaned = _clean(value)
        if not AADHAR_LAST4_RE.fullmatch(cleaned):
            raise serializers.ValidationError('Aadhar last 4 digits are required.')
        return cleaned

    def validate_pan_number(self, value):
        cleaned = _clean(value).upper()
        if not PAN_RE.fullmatch(cleaned):
            raise serializers.ValidationError('PAN must match ABCDE1234F.')
        return cleaned

    def validate_phone(self, value):
        cleaned = _clean(value)
        if not PHONE_RE.fullmatch(cleaned):
            raise serializers.ValidationError('A valid phone number is required.')
        return cleaned

    def validate_bank_name(self, value):
        cleaned = str(value).strip()
        cleaned = re.sub(r'\s+', ' ', cleaned)
        if len(cleaned) < 2:
            raise serializers.ValidationError('Bank name is required.')
        return cleaned

    def validate_bank_account_last4(self, value):
        cleaned = _clean(value)
        if not BANK_ACCOUNT_LAST4_RE.fullmatch(cleaned):
            raise serializers.ValidationError('Bank account last 4 digits are required.')
        return cleaned

    def validate_ifsc_code(self, value):
        cleaned = _clean(value).upper()
        if not IFSC_RE.fullmatch(cleaned):
            raise serializers.ValidationError('IFSC must match SBIN0001234.')
        return cleaned

    def validate_upi_id(self, value):
        cleaned = str(value or '').strip()
        if not cleaned:
            return ''
        if not UPI_RE.fullmatch(cleaned):
            raise serializers.ValidationError('UPI ID must look like name@bank.')
        return cleaned


class KycRequestSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.name', read_only=True)
    user_uid = serializers.CharField(source='user.firebase_uid', read_only=True)

    class Meta:
        model = KycRequest
        fields = [
            'id', 'user_uid', 'user_name',
            'aadhar_last4', 'pan_number', 'phone',
            'bank_name', 'bank_account_last4', 'ifsc_code', 'upi_id',
            'status', 'rejection_reason',
            'submitted_at', 'reviewed_at',
        ]
        read_only_fields = [
            'id', 'user_uid', 'user_name', 'status',
            'rejection_reason', 'submitted_at', 'reviewed_at',
        ]
