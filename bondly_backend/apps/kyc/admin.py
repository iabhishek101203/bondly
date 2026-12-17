"""
KYC Admin — where admins approve or reject KYC requests.
On save, the admin action syncs kycStatus back to the BondlyUser record.
"""

import logging
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import KycRequest
from apps.users.models import BondlyUser

logger = logging.getLogger(__name__)


def _kyc_bank_details_complete(kyc: KycRequest) -> bool:
    """Mandatory payout fields must be present and non-blank."""
    return bool(
        (kyc.bank_name or '').strip()
        and (kyc.bank_account_last4 or '').strip()
        and (kyc.ifsc_code or '').strip()
    )


def _sync_user_kyc_status(kyc: KycRequest):
    """Keep BondlyUser.kyc_status in sync after admin changes KycRequest.status."""
    try:
        user = kyc.user
        status_map = {
            KycRequest.Status.PENDING:  BondlyUser.KycStatus.PENDING,
            KycRequest.Status.APPROVED: BondlyUser.KycStatus.APPROVED,
            KycRequest.Status.REJECTED: BondlyUser.KycStatus.REJECTED,
        }
        user.kyc_status = status_map.get(kyc.status, BondlyUser.KycStatus.NONE)
        user.save(update_fields=['kyc_status'])
        logger.info('KYC status synced to user %s → %s', user.firebase_uid, kyc.status)
    except Exception as exc:
        logger.error('Failed to sync KYC status: %s', exc)


@admin.register(KycRequest)
class KycRequestAdmin(admin.ModelAdmin):
    list_display  = ['user', 'status', 'pan_number', 'bank_name',
                     'submitted_at', 'reviewed_at', 'reviewed_by']
    list_filter   = ['status']
    search_fields = ['user__name', 'user__email', 'user__firebase_uid',
                     'pan_number', 'aadhar_last4']
    readonly_fields = ['submitted_at', 'user']
    ordering = ['-submitted_at']

    fieldsets = (
        ('User', {
            'fields': ('user',)
        }),
        ('Identity', {
            'fields': ('aadhar_last4', 'pan_number', 'phone'),
        }),
        ('Bank Details', {
            'fields': ('bank_name', 'bank_account_last4', 'ifsc_code', 'upi_id'),
        }),
        ('Review', {
            'fields': ('status', 'rejection_reason', 'reviewed_at', 'reviewed_by'),
        }),
        ('Metadata', {
            'fields': ('firestore_kyc_id', 'submitted_at'),
        }),
    )

    def save_model(self, request, obj, form, change):
        if change and 'status' in form.changed_data:
            obj.reviewed_at = timezone.now()
            obj.reviewed_by = request.user.username
        if obj.status == KycRequest.Status.APPROVED and not _kyc_bank_details_complete(obj):
            raise ValidationError(
                'Cannot approve KYC with missing mandatory bank details '
                '(bank name, account last-4, IFSC).'
            )
        super().save_model(request, obj, form, change)
        _sync_user_kyc_status(obj)

    # Quick-action buttons
    actions = ['approve_kyc', 'reject_kyc']

    @admin.action(description='✅ Approve selected KYC requests')
    def approve_kyc(self, request, queryset):
        approved = 0
        blocked = 0
        for kyc in queryset:
            if not _kyc_bank_details_complete(kyc):
                blocked += 1
                self.message_user(
                    request,
                    f'KYC for {kyc.user} lacks mandatory bank details; approval blocked.',
                    level=messages.ERROR,
                )
                continue
            kyc.status = KycRequest.Status.APPROVED
            kyc.reviewed_at = timezone.now()
            kyc.reviewed_by = request.user.username
            kyc.save()
            _sync_user_kyc_status(kyc)
            approved += 1
        self.message_user(request, f'{approved} KYC request(s) approved; {blocked} blocked.')

    @admin.action(description='❌ Reject selected KYC requests')
    def reject_kyc(self, request, queryset):
        for kyc in queryset:
            kyc.status = KycRequest.Status.REJECTED
            kyc.reviewed_at = timezone.now()
            kyc.reviewed_by = request.user.username
            kyc.save()
            _sync_user_kyc_status(kyc)
        self.message_user(request, f'{queryset.count()} KYC request(s) rejected.')
