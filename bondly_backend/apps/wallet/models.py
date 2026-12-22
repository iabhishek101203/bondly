from django.db import models
from django.db.models import Q

from apps.users.models import BondlyUser


class Wallet(models.Model):
    class Status(models.TextChoices):
        PENDING_REVIEW = 'pending_review', 'Pending opening-balance review'
        ACTIVE = 'active', 'Active'

    user = models.OneToOneField(
        BondlyUser, on_delete=models.CASCADE, related_name='wallet'
    )
    token_balance = models.PositiveBigIntegerField(default=0)
    earning_balance = models.PositiveBigIntegerField(default=0)
    total_withdrawn_tokens = models.PositiveBigIntegerField(default=0)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING_REVIEW
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'wallets'

    def __str__(self):
        return f'{self.user} | {self.status}'


class WalletOperation(models.Model):
    class Kind(models.TextChoices):
        OPENING_BALANCE = 'opening_balance', 'Opening balance'
        SIGNUP_BONUS = 'signup_bonus', 'Signup bonus'
        PAYMENT = 'payment', 'Verified payment'
        GIFT = 'gift', 'Gift'
        CALL_CHARGE = 'call_charge', 'Call charge'
        DAILY_REWARD = 'daily_reward', 'Daily reward'
        WITHDRAWAL_RESERVE = 'withdrawal_reserve', 'Withdrawal reservation'
        WITHDRAWAL_REFUND = 'withdrawal_refund', 'Withdrawal refund'
        WITHDRAWAL_COMPLETE = 'withdrawal_complete', 'Withdrawal completed'

    user = models.ForeignKey(
        BondlyUser, on_delete=models.PROTECT, related_name='wallet_operations'
    )
    counterparty = models.ForeignKey(
        BondlyUser, on_delete=models.PROTECT, null=True, blank=True,
        related_name='counterparty_wallet_operations'
    )
    kind = models.CharField(max_length=32, choices=Kind.choices)
    idempotency_key = models.CharField(max_length=255, unique=True)
    reference_id = models.CharField(max_length=128, blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    firestore_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'wallet_operations'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.kind} | {self.idempotency_key}'


class WalletTransaction(models.Model):
    operation = models.ForeignKey(
        WalletOperation, on_delete=models.PROTECT, related_name='entries'
    )
    wallet = models.ForeignKey(
        Wallet, on_delete=models.PROTECT, related_name='transactions'
    )
    token_delta = models.BigIntegerField(default=0)
    earning_delta = models.BigIntegerField(default=0)
    withdrawn_delta = models.BigIntegerField(default=0)
    token_balance_after = models.PositiveBigIntegerField()
    earning_balance_after = models.PositiveBigIntegerField()
    total_withdrawn_after = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'wallet_transactions'
        ordering = ['-created_at', '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['operation', 'wallet'], name='uniq_wallet_operation_entry'
            ),
            models.CheckConstraint(
                check=Q(token_balance_after__gte=0),
                name='wallet_tx_token_balance_nonnegative',
            ),
            models.CheckConstraint(
                check=Q(earning_balance_after__gte=0),
                name='wallet_tx_earning_balance_nonnegative',
            ),
            models.CheckConstraint(
                check=Q(total_withdrawn_after__gte=0),
                name='wallet_tx_withdrawn_total_nonnegative',
            ),
        ]

    def __str__(self):
        return f'{self.operation.kind} | wallet={self.wallet_id}'


class WalletReconciliation(models.Model):
    wallet = models.OneToOneField(
        Wallet, on_delete=models.PROTECT, related_name='reconciliation'
    )
    opening_tokens = models.PositiveBigIntegerField()
    opening_earnings = models.PositiveBigIntegerField()
    source_reference = models.CharField(max_length=255)
    reviewed_by = models.ForeignKey(
        'auth.User', on_delete=models.PROTECT, related_name='wallet_reconciliations'
    )
    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'wallet_reconciliations'
        ordering = ['-reviewed_at']

    def __str__(self):
        return f'{self.wallet.user} | reconciled {self.reviewed_at}'
