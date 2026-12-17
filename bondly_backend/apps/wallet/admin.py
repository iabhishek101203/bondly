from django.contrib import admin, messages
from django import forms

from .models import Wallet, WalletOperation, WalletReconciliation, WalletTransaction
from .services import WalletService


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ['user', 'status', 'token_balance', 'earning_balance', 'updated_at']
    list_filter = ['status']
    search_fields = ['user__firebase_uid', 'user__email']
    readonly_fields = [field.name for field in Wallet._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(WalletOperation)
class WalletOperationAdmin(admin.ModelAdmin):
    list_display = ['id', 'kind', 'user', 'counterparty', 'idempotency_key', 'created_at']
    list_filter = ['kind', 'firestore_published']
    search_fields = ['idempotency_key', 'reference_id', 'user__firebase_uid']
    readonly_fields = [field.name for field in WalletOperation._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(WalletTransaction)
class WalletTransactionAdmin(admin.ModelAdmin):
    list_display = ['id', 'wallet', 'operation', 'token_delta', 'earning_delta', 'created_at']
    readonly_fields = [field.name for field in WalletTransaction._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class WalletReconciliationForm(forms.ModelForm):
    class Meta:
        model = WalletReconciliation
        fields = ['wallet', 'opening_tokens', 'opening_earnings', 'source_reference']


@admin.register(WalletReconciliation)
class WalletReconciliationAdmin(admin.ModelAdmin):
    form = WalletReconciliationForm
    list_display = ['wallet', 'opening_tokens', 'opening_earnings', 'reviewed_by', 'reviewed_at']
    readonly_fields = ['reviewed_by', 'reviewed_at']

    def save_model(self, request, obj, form, change):
        try:
            reconciled = WalletService.reconcile_opening_balance(
                user=obj.wallet.user,
                tokens=obj.opening_tokens,
                earnings=obj.opening_earnings,
                source_reference=obj.source_reference,
                reviewer=request.user,
            )
        except Exception as exc:
            form.add_error(None, str(exc))
            raise
        obj.pk = reconciled.pk

    def has_change_permission(self, request, obj=None):
        return False
