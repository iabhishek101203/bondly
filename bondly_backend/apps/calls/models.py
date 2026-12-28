"""
Calls models.

Architecture note:
  Django is the sole authority for Agora token issuance, call session
  timestamps, duration computation, and call billing via WalletService.
"""

from django.db import models
from apps.users.models import BondlyUser
from apps.wallet.models import WalletOperation


class CallSession(models.Model):
    """
    One row per Agora channel/call session.
    Created when Django issues an Agora token.
    Updated on connect and settled when the call ends.
    """

    class CallType(models.TextChoices):
        AUDIO = 'audio', 'Audio'
        VIDEO = 'video', 'Video'

    class CallStatus(models.TextChoices):
        INITIATED = 'initiated', 'Initiated'
        ACTIVE    = 'active',    'Active'
        COMPLETED = 'completed', 'Completed'
        MISSED    = 'missed',    'Missed'
        ABANDONED = 'abandoned', 'Abandoned'
        FAILED    = 'failed',    'Failed'

    class BillingStatus(models.TextChoices):
        DISABLED       = 'disabled',       'Billing disabled'
        NOT_APPLICABLE = 'not_applicable', 'Not applicable'
        SETTLED        = 'settled',        'Settled'
        PARTIAL        = 'partial',        'Partially settled'
        INSUFFICIENT   = 'insufficient',   'Insufficient balance'

    # Agora channel name — must be unique per session
    channel_name = models.CharField(max_length=128, unique=True, db_index=True)

    caller   = models.ForeignKey(BondlyUser, on_delete=models.SET_NULL, null=True, related_name='outgoing_calls')
    callee   = models.ForeignKey(BondlyUser, on_delete=models.SET_NULL, null=True, related_name='incoming_calls')
    call_type = models.CharField(max_length=10, choices=CallType.choices, default=CallType.AUDIO)
    status    = models.CharField(max_length=12, choices=CallStatus.choices, default=CallStatus.INITIATED)

    # Server-trusted timing
    started_at   = models.DateTimeField(auto_now_add=True)
    connected_at = models.DateTimeField(null=True, blank=True)
    ended_at     = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.IntegerField(default=0)
    caller_joined_at = models.DateTimeField(null=True, blank=True)
    callee_joined_at = models.DateTimeField(null=True, blank=True)

    # Tokens & billing audit
    tokens_deducted  = models.IntegerField(default=0)   # deducted from listener
    tokens_earned    = models.IntegerField(default=0)    # credited to speaker
    billing_status   = models.CharField(
        max_length=20,
        choices=BillingStatus.choices,
        default=BillingStatus.DISABLED,
    )
    wallet_operation = models.OneToOneField(
        WalletOperation,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='call_session',
    )

    # Firestore call doc ID for cross-reference
    firestore_call_id = models.CharField(max_length=128, blank=True, default='')

    class Meta:
        db_table = 'call_sessions'
        verbose_name = 'Call Session'
        ordering = ['-started_at']

    def __str__(self):
        return f'{self.channel_name} | {self.caller} → {self.callee} [{self.status}]'


class AgoraCallEvent(models.Model):
    """
    Idempotency and audit record for authenticated Agora Notifications.
    """

    notice_id = models.CharField(max_length=128, unique=True, db_index=True)
    event_type = models.IntegerField()
    sid = models.CharField(max_length=128, blank=True, default='')
    notify_ms = models.BigIntegerField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    session = models.ForeignKey(
        CallSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='agora_events',
    )
    processed = models.BooleanField(default=False)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'agora_call_events'
        ordering = ['-received_at']
