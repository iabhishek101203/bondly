from rest_framework import serializers
from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    amount_inr   = serializers.FloatField(read_only=True)
    total_tokens = serializers.IntegerField(read_only=True)

    class Meta:
        model  = Payment
        fields = [
            'id', 'razorpay_order_id', 'razorpay_payment_id',
            'package_id', 'tokens', 'bonus_tokens', 'total_tokens',
            'amount_paise', 'amount_inr',
            'status', 'tokens_credited',
            'created_at', 'completed_at',
        ]
        read_only_fields = fields


class CreateOrderSerializer(serializers.Serializer):
    """Validates the token package selection from Flutter."""
    package_id   = serializers.CharField(max_length=20)
    tokens       = serializers.IntegerField(min_value=1)
    bonus_tokens = serializers.IntegerField(min_value=0, default=0)
    amount_paise = serializers.IntegerField(min_value=100)  # min ₹1


class VerifyPaymentSerializer(serializers.Serializer):
    """Flutter sends these after Razorpay SDK success."""
    razorpay_order_id   = serializers.CharField(max_length=64)
    razorpay_payment_id = serializers.CharField(max_length=64)
    razorpay_signature  = serializers.CharField(max_length=256)
