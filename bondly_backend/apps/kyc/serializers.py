from rest_framework import serializers

from .models import KycRequest
from .validators import (
    AADHAR_LAST4_RE,
    BANK_ACCOUNT_LAST4_RE,
    BANK_ACCOUNT_NUMBER_RE,
    IFSC_RE,
    PAN_RE,
    PHONE_RE,
    UPI_RE,
    clean_compact,
    is_valid_account_holder_name,
    is_valid_bank_name,
    normalize_spaces,
)


class KycSubmitSerializer(serializers.Serializer):
    """Validates the data Flutter sends when submitting KYC.

    Security rules:
      * Mandatory identity/bank fields must be present, non-blank after
        whitespace stripping, and format-valid — whitespace-only values are
        rejected exactly like missing ones.
      * Only masked data is persisted (Aadhar/bank last-4); if a caller sends
        `bank_account_number`, it is validated (9-18 digits) and converted to
        `bank_account_last4` without ever storing or returning the full number.
      * `upi_id` is optional but must be well-formed when supplied.
    """

    aadhar_last4 = serializers.CharField(required=True, max_length=4)
    pan_number = serializers.CharField(required=True, max_length=10)
    phone = serializers.CharField(required=True, max_length=20)
    account_holder_name = serializers.CharField(required=True, max_length=120)
    bank_name = serializers.CharField(required=True, max_length=100)
    bank_account_last4 = serializers.CharField(required=True, max_length=4)
    bank_account_number = serializers.CharField(
        required=False, allow_blank=True, max_length=32, write_only=True,
    )
    ifsc_code = serializers.CharField(required=True, max_length=11)
    upi_id = serializers.CharField(required=False, allow_blank=True, max_length=50)
    firestore_kyc_id = serializers.CharField(required=False, allow_blank=True, max_length=128)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        data = kwargs.get('data')
        if isinstance(data, dict) and clean_compact(data.get('bank_account_number', '')):
            self.fields['bank_account_last4'].required = False
            self.fields['bank_account_last4'].allow_blank = True

    def validate_aadhar_last4(self, value):
        cleaned = clean_compact(value)
        if not AADHAR_LAST4_RE.fullmatch(cleaned):
            raise serializers.ValidationError('Aadhar last 4 digits are required.')
        return cleaned

    def validate_pan_number(self, value):
        cleaned = clean_compact(value).upper()
        if not PAN_RE.fullmatch(cleaned):
            raise serializers.ValidationError('PAN must match ABCDE1234F.')
        return cleaned

    def validate_phone(self, value):
        cleaned = clean_compact(value)
        if not PHONE_RE.fullmatch(cleaned):
            raise serializers.ValidationError('A valid phone number is required.')
        return cleaned

    def validate_account_holder_name(self, value):
        cleaned = normalize_spaces(value)
        if not is_valid_account_holder_name(cleaned):
            raise serializers.ValidationError('A valid account holder name is required.')
        return cleaned

    def validate_bank_name(self, value):
        cleaned = normalize_spaces(value)
        if not is_valid_bank_name(cleaned):
            raise serializers.ValidationError('Bank name is required.')
        return cleaned

    def validate_bank_account_last4(self, value):
        cleaned = clean_compact(value)
        if not cleaned:
            return ''
        if not BANK_ACCOUNT_LAST4_RE.fullmatch(cleaned):
            raise serializers.ValidationError('Bank account last 4 digits are required.')
        return cleaned

    def validate_bank_account_number(self, value):
        cleaned = clean_compact(value)
        if not cleaned:
            return ''
        if not BANK_ACCOUNT_NUMBER_RE.fullmatch(cleaned):
            raise serializers.ValidationError('Bank account number must be 9 to 18 digits.')
        return cleaned

    def validate_ifsc_code(self, value):
        cleaned = clean_compact(value).upper()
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

    def validate(self, attrs):
        account_number = attrs.pop('bank_account_number', '')
        last4 = attrs.get('bank_account_last4', '')

        if account_number:
            derived_last4 = account_number[-4:]
            if last4 and last4 != derived_last4:
                raise serializers.ValidationError({
                    'bank_account_last4': 'Bank account last 4 digits do not match account number.',
                })
            attrs['bank_account_last4'] = derived_last4
        elif not last4:
            raise serializers.ValidationError({
                'bank_account_last4': 'Bank account last 4 digits are required.',
            })
        return attrs


class KycRequestSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.name', read_only=True)
    user_uid = serializers.CharField(source='user.firebase_uid', read_only=True)

    class Meta:
        model = KycRequest
        fields = [
            'id', 'user_uid', 'user_name',
            'aadhar_last4', 'pan_number', 'phone',
            'account_holder_name', 'bank_name', 'bank_account_last4',
            'ifsc_code', 'upi_id',
            'status', 'rejection_reason',
            'submitted_at', 'reviewed_at',
        ]
        read_only_fields = [
            'id', 'user_uid', 'user_name', 'status',
            'rejection_reason', 'submitted_at', 'reviewed_at',
        ]
