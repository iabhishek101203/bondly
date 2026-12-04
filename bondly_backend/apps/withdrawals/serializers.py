from rest_framework import serializers
from .models import Withdrawal


class WithdrawalSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Withdrawal
        fields = [
            'id', 'token_amount', 'inr_amount',
            'status', 'failure_reason', 'transaction_ref',
            'bank_name', 'bank_account_last4', 'ifsc_code', 'upi_id',
            'requested_at', 'processed_at',
        ]
        read_only_fields = fields


class WithdrawalRequestSerializer(serializers.Serializer):
    """Validates data Flutter sends when requesting a withdrawal."""
    token_amount            = serializers.IntegerField(min_value=1000)  # min 1000 tokens = ₹500
    firestore_withdrawal_id = serializers.CharField(max_length=128, required=False, allow_blank=True)

    def validate_token_amount(self, value):
        inr = value * 0.5
        if inr < 500:
            raise serializers.ValidationError('Minimum withdrawal is ₹500 (1000 tokens).')
        return value
