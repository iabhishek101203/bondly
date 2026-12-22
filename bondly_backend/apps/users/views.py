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
from django.db import transaction, IntegrityError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import BondlyUser, DailyRewardLog
from .serializers import (
    BondlyUserSerializer,
    PublicBondlyUserSerializer,
    UserUpdateSerializer,
)
from apps.wallet.services import (
    WalletNotActive, WalletService, daily_reward_status,
)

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

    # PUT — trusted role policy:
    #   * A client may initialize its role exactly once, and only as the
    #     non-privileged 'listener' role (the legitimate registration flow).
    #   * The privileged 'speaker' role is never client-assignable; it is
    #     granted exclusively by trusted staff via Django admin.
    #   * After initialization, any role-changing request is rejected; an
    #     idempotent resend of the user's current role is ignored.
    with transaction.atomic():
        user = BondlyUser.objects.select_for_update().get(pk=user.pk)
        requested_role = request.data.get('role')
        if requested_role is not None:
            requested_role = str(requested_role).strip().lower()
            if requested_role not in BondlyUser.Role.values:
                return _error('Invalid role.', status_code=status.HTTP_400_BAD_REQUEST)
            if user.role_initialized and requested_role != user.role:
                return _error(
                    'Account role cannot be changed after initial setup.',
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            if user.role_initialized and requested_role == user.role:
                requested_role = None  # harmless resend of the established role
            elif requested_role == BondlyUser.Role.SPEAKER:
                logger.warning(
                    'Rejected client speaker-role self-assignment: user=%s',
                    user.firebase_uid,
                )
                return _error(
                    'Speaker access requires administrator approval.',
                    status_code=status.HTTP_403_FORBIDDEN,
                )
        serializer = UserUpdateSerializer(user, data=request.data, partial=True)
        if serializer.is_valid():
            if requested_role:
                user.role = requested_role
                user.role_initialized = True
                user.save(update_fields=['role', 'role_initialized', 'updated_at'])
                logger.info('Role initialized: user=%s role=%s',
                            user.firebase_uid, user.role)
            serializer.save()
            return _success(
                data=BondlyUserSerializer(user).data,
                message='Profile updated.'
            )
        return _error('Invalid data.', errors=serializer.errors)


# ── POST /api/users/me/speaker-request/ ───────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def request_speaker_access(request):
    """Submit a speaker onboarding request for staff review.

    Never grants the speaker role directly; ensures the account is initialized
    as a listener and marks speaker_application_status='pending' so staff can
    review and approve via Django admin.
    """
    with transaction.atomic():
        user = BondlyUser.objects.select_for_update().get(pk=request.user.pk)
        if user.is_speaker:
            return _success(
                data=BondlyUserSerializer(user).data,
                message='Speaker access is already active.',
            )
        if user.speaker_application_status == BondlyUser.SpeakerApplicationStatus.PENDING:
            return _success(
                data=BondlyUserSerializer(user).data,
                message='Speaker access request is already pending review.',
            )
        update_fields = ['speaker_application_status', 'updated_at']
        if not user.role_initialized:
            user.role = BondlyUser.Role.LISTENER
            user.role_initialized = True
            update_fields.extend(['role', 'role_initialized'])
        user.speaker_application_status = BondlyUser.SpeakerApplicationStatus.PENDING
        user.save(update_fields=update_fields)
        logger.info('Speaker access requested: user=%s', user.firebase_uid)
        return _success(
            data=BondlyUserSerializer(user).data,
            message='Speaker access request submitted for review.',
            status_code=status.HTTP_201_CREATED,
        )


# ── GET /api/users/<uid>/ ─────────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def user_detail(request, firebase_uid: str):
    """Get another user's public profile (read-only)."""
    try:
        user = BondlyUser.objects.get(firebase_uid=firebase_uid)
    except BondlyUser.DoesNotExist:
        return _error('User not found.', status_code=status.HTTP_404_NOT_FOUND)
    serializer = PublicBondlyUserSerializer(user)
    return _success(data=serializer.data)


# ── GET /api/users/rewards/daily/status/ ─────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def reward_status(request):
    """
    Read-only daily reward summary: claim availability, current/projected
    streak, today's reward (incl. third-day bonus) and the wallet snapshot.
    Performs no crediting and never mutates reward logs or the wallet.
    """
    user: BondlyUser = request.user
    data = daily_reward_status(user=user)
    wallet = WalletService.get_wallet(user)
    data['wallet'] = {
        'status': wallet.status,
        'token_balance': wallet.token_balance if wallet.status == wallet.Status.ACTIVE else None,
    }
    return _success(
        data=data,
        message="Today's reward is available." if data['available'] else
                "Today's reward has already been claimed.",
    )


# ── POST /api/users/rewards/daily/claim/ ──────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def claim_daily_reward(request):
    """
    Atomically record and credit one daily reward in the server wallet.
    """
    user: BondlyUser = request.user
    try:
        reward, operation, already_claimed = WalletService.claim_daily_reward(user=user)
    except IntegrityError:
        from django.utils import timezone
        reward = DailyRewardLog.objects.get(user=user, reward_date=timezone.localdate())
        operation = None
        already_claimed = True
    except WalletNotActive as exc:
        return _error(str(exc), status_code=status.HTTP_409_CONFLICT)

    tokens = reward.tokens_awarded
    streak = reward.streak_day
    logger.info('Daily reward: user=%s streak=%d tokens=%d duplicate=%s',
                user.firebase_uid, streak, tokens, already_claimed)

    wallet = WalletService.get_wallet(user)

    return _success(
        data={
            'already_claimed': already_claimed,
            'tokens_awarded': tokens,
            'streak': streak,
            'base_tokens': min(tokens, 10),
            'bonus_tokens': max(tokens - 10, 0),
            'wallet': {
                'status': wallet.status,
                'token_balance': wallet.token_balance if wallet.status == wallet.Status.ACTIVE else None,
            },
        },
        message='Daily reward already claimed today.' if already_claimed else f'+{tokens} tokens.',
        status_code=status.HTTP_200_OK,
    )
