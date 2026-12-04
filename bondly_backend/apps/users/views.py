"""
Users API views.

Endpoints
─────────
GET  /api/users/me/              → current user profile
PUT  /api/users/me/              → update current user profile
GET  /api/users/<firebase_uid>/  → any user's public profile
POST /api/users/rewards/daily/claim/  → claim daily reward (server-side dedup)
POST /api/calls/agora-token/     → generate Agora RTC token (in calls app)
"""

import logging
from datetime import date

from django.db import transaction, IntegrityError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import BondlyUser, DailyRewardLog
from .serializers import BondlyUserSerializer, UserUpdateSerializer

logger = logging.getLogger(__name__)


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response({'success': True, 'data': data, 'message': message}, status=status_code)


def _error(message, errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message, 'errors': errors or {}}, status=status_code)


# ── GET/PUT /api/users/me/ ────────────────────────────────────────────

@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def me(request):
    """Get or update the authenticated user's profile."""
    user: BondlyUser = request.user

    if request.method == 'GET':
        serializer = BondlyUserSerializer(user)
        return _success(data=serializer.data)

    # PUT
    serializer = UserUpdateSerializer(user, data=request.data, partial=True)
    if serializer.is_valid():
        serializer.save()
        return _success(
            data=BondlyUserSerializer(user).data,
            message='Profile updated.'
        )
    return _error('Invalid data.', errors=serializer.errors)


# ── GET /api/users/<uid>/ ─────────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def user_detail(request, firebase_uid: str):
    """Get another user's public profile (read-only)."""
    try:
        user = BondlyUser.objects.get(firebase_uid=firebase_uid)
    except BondlyUser.DoesNotExist:
        return _error('User not found.', status_code=status.HTTP_404_NOT_FOUND)
    serializer = BondlyUserSerializer(user)
    return _success(data=serializer.data)


# ── POST /api/users/rewards/daily/claim/ ──────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def claim_daily_reward(request):
    """
    Server-side daily reward claim with duplicate prevention.

    Business rules (mirroring Firestore logic):
    - 1 claim per calendar day (Asia/Kolkata timezone)
    - Base: 10 tokens
    - Streak bonus: +25 tokens every 3rd day
    - streak = consecutive days; resets to 1 if gap > 1 day

    Returns:
      tokens_awarded  : int
      streak          : int  (current streak after this claim)
      already_claimed : bool
      message         : str

    Note: The actual Firestore token increment is done by Flutter after
    receiving success from this endpoint, to keep Firestore as the
    real-time source of truth for token balances.
    """
    user: BondlyUser = request.user
    today = date.today()  # TIME_ZONE=Asia/Kolkata applied via USE_TZ

    # ── Check if already claimed today ───────────────────────────────
    existing = DailyRewardLog.objects.filter(user=user, reward_date=today).first()
    if existing:
        return _success(
            data={
                'already_claimed': True,
                'tokens_awarded': existing.tokens_awarded,
                'streak': existing.streak_day,
            },
            message='Daily reward already claimed today.',
            status_code=status.HTTP_200_OK,
        )

    # ── Calculate streak ──────────────────────────────────────────────
    from datetime import timedelta
    yesterday = today - timedelta(days=1)
    prev_log = DailyRewardLog.objects.filter(user=user).order_by('-reward_date').first()

    if prev_log and prev_log.reward_date == yesterday:
        new_streak = prev_log.streak_day + 1
    else:
        new_streak = 1

    # ── Calculate tokens ──────────────────────────────────────────────
    base_tokens = 10
    bonus_tokens = 25 if new_streak % 3 == 0 else 0
    total_tokens = base_tokens + bonus_tokens

    # ── Atomically write to DB ────────────────────────────────────────
    try:
        with transaction.atomic():
            DailyRewardLog.objects.create(
                user=user,
                reward_date=today,
                tokens_awarded=total_tokens,
                streak_day=new_streak,
            )
    except IntegrityError:
        # Race condition: another request already created the log
        existing = DailyRewardLog.objects.get(user=user, reward_date=today)
        return _success(
            data={
                'already_claimed': True,
                'tokens_awarded': existing.tokens_awarded,
                'streak': existing.streak_day,
            },
            message='Daily reward already claimed today.',
        )

    logger.info(
        'Daily reward claimed: user=%s streak=%d tokens=%d',
        user.firebase_uid, new_streak, total_tokens
    )

    message = f'🎉 +{total_tokens} tokens!'
    if bonus_tokens:
        message += f' Streak bonus +{bonus_tokens} for day {new_streak}!'

    return _success(
        data={
            'already_claimed': False,
            'tokens_awarded': total_tokens,
            'streak': new_streak,
            'base_tokens': base_tokens,
            'bonus_tokens': bonus_tokens,
        },
        message=message,
        status_code=status.HTTP_200_OK,
    )
