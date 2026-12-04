from rest_framework import serializers
from .models import KycRequest


class KycRequestSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.name', read_only=True)
    user_uid  = serializers.CharField(source='user.firebase_uid', read_only=True)

    class Meta:
        model  = KycRequest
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


class KycSubmitSerializer(serializers.Serializer):
    """Validates the data Flutter sends when submitting KYC."""
    aadhar_last4       = serializers.CharField(max_length=4,   required=False, allow_blank=True)
    pan_number         = serializers.CharField(max_length=10,  required=False, allow_blank=True)
    phone              = serializers.CharField(max_length=20,  required=False, allow_blank=True)
    bank_name          = serializers.CharField(max_length=100, required=False, allow_blank=True)
    bank_account_last4 = serializers.CharField(max_length=4,   required=False, allow_blank=True)
    ifsc_code          = serializers.CharField(max_length=11,  required=False, allow_blank=True)
    upi_id             = serializers.CharField(max_length=50,  required=False, allow_blank=True)
    firestore_kyc_id   = serializers.CharField(max_length=128, required=False, allow_blank=True)
