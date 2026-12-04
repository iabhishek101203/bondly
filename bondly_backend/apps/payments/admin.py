from django.contrib import admin
from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display  = ['id', 'user', 'package_id', 'tokens', 'bonus_tokens',
                     'amount_inr', 'status', 'tokens_credited', 'created_at']
    list_filter   = ['status', 'tokens_credited', 'package_id']
    search_fields = ['user__name', 'user__firebase_uid', 'user__email',
                     'razorpay_order_id', 'razorpay_payment_id']
    readonly_fields = ['razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature',
                       'created_at', 'completed_at', 'tokens_credited']
    ordering = ['-created_at']

    def amount_inr(self, obj):
        return f'₹{obj.amount_paise / 100:.0f}'
    amount_inr.short_description = 'Amount (INR)'
