from rest_framework import serializers

from apps.wallet.constants import MINIMUM_WITHDRAWAL_TOKENS, tokens_to_inr
from .models import Withdrawal


class WithdrawalSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Withdrawal
        fields = [
            'id', 'token_amount', 'inr_amount',
            'status', 'failure_reason', 'transaction_ref',
            'account_holder_name', 'bank_name', 'bank_account_last4',
            'ifsc_code', 'upi_id',
            'requested_at', 'processed_at',
        ]
        read_only_fields = fields


class WithdrawalRequestSerializer(serializers.Serializer):
    """Validates data Flutter sends when requesting a withdrawal."""
    token_amount = serializers.IntegerField(min_value=MINIMUM_WITHDRAWAL_TOKENS)
    idempotency_key = serializers.CharField(max_length=160)

    def validate_token_amount(self, value):
        min_inr = tokens_to_inr(MINIMUM_WITHDRAWAL_TOKENS)
        if tokens_to_inr(value) < min_inr:
            raise serializers.ValidationError(
                f'Minimum withdrawal is ₹{min_inr:.0f} ({MINIMUM_WITHDRAWAL_TOKENS} tokens).'
            )
        return value
