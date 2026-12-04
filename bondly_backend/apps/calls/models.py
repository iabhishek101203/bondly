"""
Calls models.

Architecture note:
  Individual call records live in Firestore at users/{uid}/calls/.
  Django keeps a server-side ledger for:
    - Agora channel sessions (mapping channel → participants)
    - Token deduction audit (listener paid X tokens for the call)
    - Revenue / earnings reconciliation
"""

from django.db import models
from apps.users.models import BondlyUser


class CallSession(models.Model):
    """
    One row per Agora channel/call session.
    Created when Django issues an Agora token.
    Updated when the call ends.
    """

    class CallType(models.TextChoices):
        AUDIO = 'audio', 'Audio'
        VIDEO = 'video', 'Video'

    class CallStatus(models.TextChoices):
        ACTIVE    = 'active',    'Active'
        COMPLETED = 'completed', 'Completed'
        MISSED    = 'missed',    'Missed'
        FAILED    = 'failed',    'Failed'

    # Agora channel name — must be unique per session
    channel_name = models.CharField(max_length=128, unique=True, db_index=True)

    caller   = models.ForeignKey(BondlyUser, on_delete=models.SET_NULL, null=True, related_name='outgoing_calls')
    callee   = models.ForeignKey(BondlyUser, on_delete=models.SET_NULL, null=True, related_name='incoming_calls')
    call_type = models.CharField(max_length=10, choices=CallType.choices, default=CallType.AUDIO)
    status    = models.CharField(max_length=12, choices=CallStatus.choices, default=CallStatus.ACTIVE)

    # Timing
    started_at   = models.DateTimeField(auto_now_add=True)
    ended_at     = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.IntegerField(default=0)

    # Tokens
    tokens_deducted  = models.IntegerField(default=0)   # deducted from listener
    tokens_earned    = models.IntegerField(default=0)    # credited to speaker (50%)

    # Firestore call doc ID for cross-reference
    firestore_call_id = models.CharField(max_length=128, blank=True, default='')

    class Meta:
        db_table = 'call_sessions'
        verbose_name = 'Call Session'
        ordering = ['-started_at']

    def __str__(self):
        return f'{self.channel_name} | {self.caller} → {self.callee} [{self.status}]'
