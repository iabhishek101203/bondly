"""
Withdrawals Admin — process speaker payouts.
"""

import logging
from django.contrib import admin
from django.utils import timezone
from .models import Withdrawal
from apps.wallet.services import WalletError, WalletService

logger = logging.getLogger(__name__)


@admin.register(Withdrawal)
class WithdrawalAdmin(admin.ModelAdmin):
    list_display  = ['id', 'user', 'token_amount', 'inr_amount_display',
                     'status', 'bank_name', 'upi_id', 'requested_at', 'processed_at']
    list_filter   = ['status']
    search_fields = ['user__name', 'user__firebase_uid', 'user__email',
                     'transaction_ref', 'upi_id']
    readonly_fields = ['requested_at', 'user', 'token_amount', 'inr_amount',
                       'status', 'wallet_operation', 'idempotency_key',
                       'account_holder_name', 'bank_name', 'bank_account_last4',
                       'ifsc_code', 'upi_id']
    ordering = ['-requested_at']

    fieldsets = (
        ('Request', {
            'fields': ('user', 'token_amount', 'inr_amount')
        }),
        ('Bank Details', {
            'fields': ('account_holder_name', 'bank_name', 'bank_account_last4', 'ifsc_code', 'upi_id'),
        }),
        ('Processing', {
            'fields': ('status', 'transaction_ref', 'failure_reason',
                       'processed_at', 'processed_by'),
        }),
        ('Metadata', {
            'fields': ('firestore_withdrawal_id', 'requested_at'),
        }),
    )

    def inr_amount_display(self, obj):
        return f'₹{obj.inr_amount:.0f}'
    inr_amount_display.short_description = 'Amount (INR)'

    actions = ['mark_processing', 'mark_completed', 'mark_failed']

    @admin.action(description='⏳ Mark as Processing')
    def mark_processing(self, request, queryset):
        updated = queryset.filter(status=Withdrawal.Status.PENDING).update(
            status=Withdrawal.Status.PROCESSING,
            processed_at=timezone.now(),
            processed_by=request.user.username,
        )
        self.message_user(request, f'{updated} withdrawal(s) marked as Processing.')

    @admin.action(description='✅ Mark as Completed')
    def mark_completed(self, request, queryset):
        eligible = queryset.filter(status=Withdrawal.Status.PROCESSING)
        completed_count = 0
        for w in eligible:
            try:
                WalletService.complete_withdrawal(
                    withdrawal=w, processed_by=request.user.username
                )
                completed_count += 1
            except WalletError:
                logger.warning(
                    'Invalid withdrawal completion skipped: id=%s admin=%s',
                    w.pk,
                    request.user.username,
                )
        self.message_user(request, f'{completed_count} withdrawal(s) marked as Completed.')

    @admin.action(description='❌ Mark as Failed')
    def mark_failed(self, request, queryset):
        eligible = queryset.filter(status__in=[
            Withdrawal.Status.PENDING,
            Withdrawal.Status.PROCESSING,
        ])
        for w in eligible:
            WalletService.fail_withdrawal(
                withdrawal=w,
                processed_by=request.user.username,
                reason='Marked failed by admin.',
            )
        self.message_user(request, f'{eligible.count()} withdrawal(s) marked as Failed.')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
