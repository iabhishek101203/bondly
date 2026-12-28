"""
Withdrawals models.

Security rules:
  - Django reserves earnings atomically when the request is accepted.
  - A failed payout refunds the reserved earnings exactly once.
  - Admin completion records withdrawn totals in the wallet ledger.

States:
  PENDING    → just submitted
  PROCESSING → admin has initiated the bank transfer
  COMPLETED  → transfer confirmed
  FAILED     → transfer failed (reason stored)
  CANCELLED  → user or admin cancelled before processing
"""

from django.db import models
from apps.users.models import BondlyUser
from apps.wallet.models import WalletOperation


class Withdrawal(models.Model):

    class Status(models.TextChoices):
        PENDING    = 'pending',    'Pending'
        PROCESSING = 'processing', 'Processing'
        COMPLETED  = 'completed',  'Completed'
        FAILED     = 'failed',     'Failed'
        CANCELLED  = 'cancelled',  'Cancelled'

    user = models.ForeignKey(
        BondlyUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='withdrawals',
    )

    token_amount = models.IntegerField()               # tokens being withdrawn
    inr_amount   = models.DecimalField(max_digits=10, decimal_places=2)  # ₹ value

    status         = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    failure_reason = models.TextField(blank=True, default='')

    # Bank / UPI details captured at request time (from KYC record)
    account_holder_name = models.CharField(max_length=120, blank=True, default='')
    bank_name          = models.CharField(max_length=100, blank=True, default='')
    bank_account_last4 = models.CharField(max_length=4,  blank=True, default='')
    ifsc_code          = models.CharField(max_length=11, blank=True, default='')
    upi_id             = models.CharField(max_length=50, blank=True, default='')

    # Transaction reference assigned when payout is processed
    transaction_ref = models.CharField(max_length=128, blank=True, default='')

    # Firestore withdrawal doc ID for cross-reference
    firestore_withdrawal_id = models.CharField(max_length=128, blank=True, default='')
    idempotency_key = models.CharField(max_length=160)
    wallet_operation = models.OneToOneField(
        WalletOperation, on_delete=models.PROTECT, related_name='withdrawal'
    )

    requested_at  = models.DateTimeField(auto_now_add=True)
    processed_at  = models.DateTimeField(null=True, blank=True)
    processed_by  = models.CharField(max_length=100, blank=True, default='')  # admin username

    class Meta:
        db_table   = 'withdrawals'
        verbose_name = 'Withdrawal'
        ordering   = ['-requested_at']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'idempotency_key'],
                name='uniq_withdrawal_user_idempotency',
            ),
        ]

    def __str__(self):
        return f'{self.user} | ₹{self.inr_amount} | {self.status}'
