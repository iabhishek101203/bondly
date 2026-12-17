"""
Rooms models.

Architecture note:
  Firestore is the real-time source of truth for room state (isLive,
  participants, gifts).  Django stores an audit record of each room session
  so that analytics, earnings reconciliation, and moderation tooling has a
  server-side trail that Flutter clients cannot tamper with.
"""

from django.db import models
from apps.users.models import BondlyUser


class Room(models.Model):
    """
    Mirrors a Firestore room document for server-side audit / analytics.
    Created when a speaker starts a room via POST /api/rooms/
    Updated when the room ends via POST /api/rooms/<id>/end/
    """

    class Category(models.TextChoices):
        CHAT    = 'chat',    'Chat'
        FUN     = 'fun',     'Fun'
        SINGING = 'singing', 'Singing'
        GAMES   = 'games',   'Games'

    # Firestore document ID — kept in sync.
    # Uniqueness applies to non-empty IDs only: rooms are routinely created
    # through POST /api/rooms/ before a Firestore room document exists, so
    # multiple rows may legitimately carry the blank default. Mirrors the
    # payments app's conditional unique constraint pattern.
    firestore_id = models.CharField(max_length=128, blank=True, default='')

    host = models.ForeignKey(
        BondlyUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='hosted_rooms',
    )
    title    = models.CharField(max_length=200)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.CHAT)
    is_live  = models.BooleanField(default=True)

    # Snapshots updated when room ends
    peak_participants   = models.IntegerField(default=0)
    total_gifts_tokens  = models.IntegerField(default=0)   # raw tokens gifted
    speaker_earned_tokens = models.IntegerField(default=0) # 50% share

    started_at = models.DateTimeField(auto_now_add=True)
    ended_at   = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'rooms'
        verbose_name = 'Room'
        ordering = ['-started_at']
        constraints = [
            models.UniqueConstraint(
                fields=['firestore_id'],
                condition=~models.Q(firestore_id=''),
                name='uniq_nonempty_rooms_firestore_id',
            ),
        ]

    def __str__(self):
        return f'{self.title} ({self.host})'

    @property
    def duration_minutes(self):
        if self.ended_at and self.started_at:
            return int((self.ended_at - self.started_at).total_seconds() / 60)
        return None
