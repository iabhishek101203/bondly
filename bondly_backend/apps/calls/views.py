"""
Calls API views.

Endpoints
─────────
POST /api/calls/agora-token/   → generate Agora RTC token + create call session
POST /api/calls/<id>/end/      → end a call session, record duration & tokens
GET  /api/calls/recent/        → current user's recent call history (server mirror)
"""

import logging
import uuid
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import CallSession
from .serializers import CallSessionSerializer
from .agora_token import build_rtc_token, firebase_uid_to_agora_uid
from apps.users.models import BondlyUser

logger = logging.getLogger(__name__)


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response({'success': True, 'data': data, 'message': message}, status=status_code)


def _error(message, errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message, 'errors': errors or {}}, status=status_code)


# ── POST /api/calls/agora-token/ ─────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def get_agora_token(request):
    """
    Generate an Agora RTC token for a call session.

    Request body:
      callee_uid  : str   Firebase UID of the person being called
      call_type   : str   'audio' | 'video'  (default: 'audio')
      channel_name: str   (optional) pre-agreed channel name;
                          if omitted, Django generates a unique one

    Response:
      channel_name : str   unique Agora channel
      token        : str   Agora RTC token for the caller
      agora_uid    : int   Agora UID for the caller
      session_id   : int   Django CallSession PK for later /end/ call
      expires_in   : int   seconds until token expires (3600)
    """
    caller: BondlyUser = request.user
    callee_uid  = request.data.get('callee_uid', '')
    call_type   = request.data.get('call_type', 'audio')
    channel_name = request.data.get('channel_name', '')

    # Validate callee
    callee = None
    if callee_uid:
        try:
            callee = BondlyUser.objects.get(firebase_uid=callee_uid)
        except BondlyUser.DoesNotExist:
            return _error(f'Callee not found: {callee_uid}', status_code=status.HTTP_404_NOT_FOUND)

    # Generate unique channel name if not provided
    if not channel_name:
        short = str(uuid.uuid4()).replace('-', '')[:16]
        channel_name = f'bondly_{short}'

    # Generate Agora token for caller
    caller_agora_uid = firebase_uid_to_agora_uid(caller.firebase_uid)
    try:
        token = build_rtc_token(channel_name, caller_agora_uid, role='publisher')
    except ValueError as exc:
        return _error(str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE)

    # Create server-side call session record
    session = CallSession.objects.create(
        channel_name=channel_name,
        caller=caller,
        callee=callee,
        call_type=call_type if call_type in ('audio', 'video') else 'audio',
        status='active',
    )

    logger.info(
        'Agora token issued: channel=%s caller=%s callee=%s',
        channel_name, caller.firebase_uid, callee_uid or 'random'
    )

    return _success(
        data={
            'channel_name': channel_name,
            'token': token,
            'agora_uid': caller_agora_uid,
            'session_id': session.id,
            'expires_in': 3600,
        },
        message='Agora token generated.',
        status_code=status.HTTP_201_CREATED,
    )


# ── POST /api/calls/<id>/end/ ────────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def end_call(request, pk: int):
    """
    End a call session.

    Request body (all optional):
      duration_seconds  : int
      tokens_deducted   : int  (listener paid)
      tokens_earned     : int  (speaker earned)
      firestore_call_id : str  (Firestore doc ID for cross-reference)
    """
    try:
        session = CallSession.objects.get(pk=pk)
    except CallSession.DoesNotExist:
        return _error('Call session not found.', status_code=status.HTTP_404_NOT_FOUND)

    user: BondlyUser = request.user
    if session.caller_id != user.id and session.callee_id != user.id:
        return _error('You are not a participant of this call.', status_code=status.HTTP_403_FORBIDDEN)

    if session.status == 'completed':
        return _success(data=CallSessionSerializer(session).data, message='Call already ended.')

    duration   = request.data.get('duration_seconds', 0)
    deducted   = request.data.get('tokens_deducted', 0)
    earned     = request.data.get('tokens_earned', 0)
    fs_call_id = request.data.get('firestore_call_id', '')

    session.status           = 'completed' if int(duration) > 0 else 'missed'
    session.ended_at         = timezone.now()
    session.duration_seconds = int(duration)
    session.tokens_deducted  = int(deducted)
    session.tokens_earned    = int(earned)
    if fs_call_id:
        session.firestore_call_id = fs_call_id
    session.save()

    logger.info(
        'Call ended: session=%d status=%s duration=%ds tokens_deducted=%d',
        session.id, session.status, session.duration_seconds, session.tokens_deducted
    )
    return _success(data=CallSessionSerializer(session).data, message='Call ended.')


# ── GET /api/calls/recent/ ───────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def recent_calls(request):
    """
    Return the current user's 30 most recent call sessions.
    Includes both outgoing (caller) and incoming (callee) calls.
    """
    user: BondlyUser = request.user
    from django.db.models import Q
    sessions = (
        CallSession.objects
        .filter(Q(caller=user) | Q(callee=user))
        .select_related('caller', 'callee')
        .order_by('-started_at')[:30]
    )
    return _success(data=CallSessionSerializer(sessions, many=True).data)
