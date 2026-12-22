"""
Bondly User models.

Data architecture decision
──────────────────────────
  Firebase Auth      → identity, email, phone (source of truth for login)
  Firestore          → real-time fields (isOnline, isLive, tokens, streak,
                        favorites, calls, rooms, gifts, chat)
  Django DB          → transactional / auditable fields that must be
                        server-verified: KYC status mirror, payment records,
                        withdrawal records, Agora token sessions.

BondlyUser in Django is intentionally lean — it mirrors only what the
backend needs to process securely (payments, withdrawals, KYC) plus
enough profile data to serve API responses.
"""

from django.db import models
from django.utils import timezone


class BondlyUser(models.Model):
    """
    One row per Firebase user.  Created automatically on first authenticated
    request to any endpoint.
    """

    class Role(models.TextChoices):
        LISTENER = 'listener', 'Listener'
        SPEAKER = 'speaker', 'Speaker'

    class KycStatus(models.TextChoices):
        NONE = 'none', 'Not Started'
        PENDING = 'pending', 'Pending Review'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    class SpeakerApplicationStatus(models.TextChoices):
        NONE = 'none', 'Not Requested'
        PENDING = 'pending', 'Pending Review'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    # ── Identity ─────────────────────────────────────────────────────
    firebase_uid = models.CharField(max_length=128, unique=True, db_index=True)
    email = models.EmailField(blank=True, default='')
    name = models.CharField(max_length=200, blank=True, default='')
    phone = models.CharField(max_length=20, blank=True, default='')

    # ── Role ─────────────────────────────────────────────────────────
    role = models.CharField(
        max_length=10, choices=Role.choices, default=Role.LISTENER
    )
    role_initialized = models.BooleanField(default=False)
    speaker_application_status = models.CharField(
        max_length=12,
        choices=SpeakerApplicationStatus.choices,
        default=SpeakerApplicationStatus.NONE,
    )

    # ── KYC status mirror (Firestore is primary; Django is audit record) ──
    kyc_status = models.CharField(
        max_length=10, choices=KycStatus.choices, default=KycStatus.NONE
    )

    # ── Timestamps ───────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Django auth fields (not used for login — Firebase handles auth)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    # Required for Django admin compatibility
    REQUIRED_FIELDS = []
    USERNAME_FIELD = 'firebase_uid'

    class Meta:
        db_table = 'bondly_users'
        verbose_name = 'Bondly User'
        verbose_name_plural = 'Bondly Users'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.name or self.email or self.firebase_uid}'

    @property
    def is_anonymous(self):
        return False

    @property
    def is_authenticated(self):
        return True

    @property
    def is_speaker(self):
        return self.role == self.Role.SPEAKER

    @property
    def is_listener(self):
        return self.role == self.Role.LISTENER

    @property
    def is_kyc_approved(self):
        return self.kyc_status == self.KycStatus.APPROVED


class DailyRewardLog(models.Model):
    """
    Server-side log of every daily reward claim.
    Prevents duplicate claims and provides an audit trail.
    The actual token increment still happens in Firestore (real-time);
    this table prevents double-claiming if Flutter retries.
    """
    user = models.ForeignKey(
        BondlyUser, on_delete=models.CASCADE, related_name='reward_logs'
    )
    reward_date = models.DateField()          # date of the claim (local TZ)
    tokens_awarded = models.IntegerField()
    streak_day = models.IntegerField()
    claimed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'daily_reward_logs'
        unique_together = [('user', 'reward_date')]  # one claim per user per day
        verbose_name = 'Daily Reward Log'

    def __str__(self):
        return f'{self.user} | {self.reward_date} | +{self.tokens_awarded}'
