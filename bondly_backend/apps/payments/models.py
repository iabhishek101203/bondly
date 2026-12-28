"""
Payments models.

Security rules:
  - Razorpay KEY_SECRET never goes to Flutter.
  - Token balance is only incremented AFTER webhook signature verification.
  - Idempotency: razorpay_payment_id is unique — duplicate webhooks are safe.

Flow:
  Flutter  →  POST /api/payments/create-order/  →  Razorpay order_id returned
  Flutter  →  Razorpay SDK checkout (user pays)
  Razorpay →  POST /api/payments/webhook/        →  Django verifies signature
                                                 →  marks payment COMPLETED
                                                 →  writes token credit to Firestore
  Flutter  →  POST /api/payments/verify/         →  final client-side confirmation
"""

import uuid

from django.db import models
from django.db.models import Q
from apps.users.models import BondlyUser


class Payment(models.Model):

    class Status(models.TextChoices):
        CREATED   = 'created',   'Order Created'
        PENDING   = 'pending',   'Pending'
        COMPLETED = 'completed', 'Completed'
        FAILED    = 'failed',    'Failed'
        CANCELLED = 'cancelled', 'Cancelled'
        REFUNDED  = 'refunded',  'Refunded'

    user = models.ForeignKey(
        BondlyUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='payments',
    )

    # Razorpay identifiers
    razorpay_order_id   = models.CharField(max_length=64, unique=True, db_index=True)
    razorpay_payment_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    razorpay_signature  = models.CharField(max_length=256, blank=True, default='')
    idempotency_key = models.CharField(
        max_length=160, unique=True, default=uuid.uuid4
    )

    # What the user is buying
    package_id    = models.CharField(max_length=20)   # e.g. 'popular', 'value'
    tokens        = models.IntegerField()              # base tokens purchased
    bonus_tokens  = models.IntegerField(default=0)     # bonus tokens
    amount_paise  = models.IntegerField()              # amount in paise (INR × 100)

    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.CREATED
    )

    # Set to True once tokens have been credited to Firestore (via webhook)
    tokens_credited = models.BooleanField(default=False)

    created_at   = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table   = 'payments'
        verbose_name = 'Payment'
        ordering   = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['razorpay_payment_id'],
                condition=~Q(razorpay_payment_id=''),
                name='uniq_nonempty_razorpay_payment_id',
            ),
        ]

    def __str__(self):
        return f'{self.user} | ₹{self.amount_paise // 100} | {self.status}'

    @property
    def total_tokens(self):
        return self.tokens + self.bonus_tokens

    @property
    def amount_inr(self):
        return self.amount_paise / 100


class RazorpayWebhookEvent(models.Model):
    event_id = models.CharField(max_length=128, unique=True, db_index=True)
    event = models.CharField(max_length=64)
    payment = models.ForeignKey(
        Payment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='webhook_events',
    )
    payload = models.JSONField(default=dict, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'razorpay_webhook_events'
        ordering = ['-received_at']
