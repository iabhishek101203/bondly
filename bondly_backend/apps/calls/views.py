"""
Calls API views.

Endpoints
─────────
POST /api/calls/agora-token/   → generate Agora RTC token + create call session
POST /api/calls/<id>/join/     → issue Agora token for callee/participant on existing session
POST /api/calls/<id>/connect/  → mark call connected when remote user joins channel
POST /api/calls/<id>/end/      → end call using server timestamps & settle wallet billing
GET  /api/calls/recent/        → current user's recent call history (server mirror)
"""

import logging
import uuid
import hashlib
import hmac
import json
from datetime import datetime
from rest_framework.permissions import AllowAny
from django.views.decorators.csrf import csrf_exempt
from django.utils.dateparse import parse_datetime
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import CallSession, AgoraCallEvent
from .serializers import CallSessionSerializer
from .agora_token import TOKEN_EXPIRY_SECONDS, build_rtc_token, firebase_uid_to_agora_uid
from apps.users.models import BondlyUser
from apps.wallet.services import InsufficientBalance, WalletNotActive, WalletService

logger = logging.getLogger(__name__)

ENDED_STATUSES = {
    CallSession.CallStatus.COMPLETED,
    CallSession.CallStatus.MISSED,
    CallSession.CallStatus.ABANDONED,
    CallSession.CallStatus.FAILED,
}


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response({'success': True, 'data': data, 'message': message}, status=status_code)


def _error(message, errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message, 'errors': errors or {}}, status=status_code)


def _rate_for_call_type(call_type: str) -> int:
    if call_type == CallSession.CallType.VIDEO:
        return settings.CALL_VIDEO_TOKENS_PER_MIN
    return settings.CALL_AUDIO_TOKENS_PER_MIN


def _is_participant(session: CallSession, user: BondlyUser) -> bool:
    return session.caller_id == user.id or session.callee_id == user.id


def _token_payload(session: CallSession, token: str, agora_uid: int) -> dict:
    return {
        'app_id': settings.AGORA_APP_ID,
        'channel_name': session.channel_name,
        'token': token,
        'agora_uid': agora_uid,
        'session_id': session.id,
        'expires_in': TOKEN_EXPIRY_SECONDS,
        'call_billing_enabled': settings.CALL_BILLING_ENABLED,
        'rate_tokens_per_min': _rate_for_call_type(session.call_type),
    }


# ── POST /api/calls/agora-token/ ─────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def get_agora_token(request):
    """
    Generate an Agora RTC token and create (or join) a server-tracked CallSession.
    Never exposes AGORA_APP_CERTIFICATE to Flutter.
    """
    caller: BondlyUser = request.user
    callee_uid = (request.data.get('callee_uid') or '').strip()
    call_type = (request.data.get('call_type') or 'audio').strip().lower()
    session_id = request.data.get('session_id')
    channel_name = (request.data.get('channel_name') or '').strip()

    if call_type not in (CallSession.CallType.AUDIO, CallSession.CallType.VIDEO):
        return _error('Invalid call_type. Must be audio or video.')

    # Existing session join flow by session_id or channel_name
    if session_id is not None or channel_name:
        try:
            if session_id is not None:
                session = CallSession.objects.get(pk=session_id)
            else:
                session = CallSession.objects.get(channel_name=channel_name)
        except CallSession.DoesNotExist:
            if session_id is not None:
                return _error('Call session not found.', status_code=status.HTTP_404_NOT_FOUND)
            session = None

        if session is not None:
            if not _is_participant(session, caller):
                return _error('You are not a participant of this call.', status_code=status.HTTP_403_FORBIDDEN)
            if session.status in ENDED_STATUSES:
                return _error('Call session has already ended.', status_code=status.HTTP_409_CONFLICT)

            agora_uid = firebase_uid_to_agora_uid(caller.firebase_uid)
            try:
                token = build_rtc_token(session.channel_name, agora_uid, role='publisher')
            except ValueError as exc:
                return _error(str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
            return _success(
                data=_token_payload(session, token, agora_uid),
                message='Agora token generated.',
                status_code=status.HTTP_200_OK,
            )

    if not callee_uid:
        return _error('callee_uid is required.')
    if callee_uid == caller.firebase_uid:
        return _error('You cannot initiate a call to yourself.')

    try:
        callee = BondlyUser.objects.get(firebase_uid=callee_uid)
    except BondlyUser.DoesNotExist:
        return _error(f'Callee not found: {callee_uid}', status_code=status.HTTP_404_NOT_FOUND)

    # Pre-call wallet check when billing is enabled
    if settings.CALL_BILLING_ENABLED:
        caller_wallet = WalletService.get_wallet(caller)
        if caller_wallet.status != caller_wallet.Status.ACTIVE:
            return _error(
                'Wallet is locked until opening balance is reviewed.',
                status_code=status.HTTP_409_CONFLICT,
            )
        min_rate = _rate_for_call_type(call_type)
        if caller_wallet.token_balance < min_rate:
            return _error(
                f'Insufficient tokens. At least {min_rate} tokens required to start a {call_type} call.',
                status_code=status.HTTP_409_CONFLICT,
            )

    if not channel_name:
        short = str(uuid.uuid4()).replace('-', '')[:16]
        channel_name = f'bondly_{short}'

    caller_agora_uid = firebase_uid_to_agora_uid(caller.firebase_uid)
    try:
        token = build_rtc_token(channel_name, caller_agora_uid, role='publisher')
    except ValueError as exc:
        return _error(str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE)

    session = CallSession.objects.create(
        channel_name=channel_name,
        caller=caller,
        callee=callee,
        call_type=call_type,
        status=CallSession.CallStatus.INITIATED,
        billing_status=(
            CallSession.BillingStatus.NOT_APPLICABLE
            if settings.CALL_BILLING_ENABLED
            else CallSession.BillingStatus.DISABLED
        ),
    )

    logger.info(
        'Agora token issued: session=%d channel=%s caller=%s callee=%s',
        session.id, channel_name, caller.firebase_uid, callee_uid,
    )

    return _success(
        data=_token_payload(session, token, caller_agora_uid),
        message='Agora token generated.',
        status_code=status.HTTP_201_CREATED,
    )


# ── POST /api/calls/<id>/join/ ───────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def join_call(request, pk: int):
    """Issue a participant-scoped Agora token. It never marks the call connected."""
    user: BondlyUser = request.user
    with transaction.atomic():
        try:
            session = CallSession.objects.select_for_update().get(pk=pk)
        except CallSession.DoesNotExist:
            return _error('Call session not found.', status_code=status.HTTP_404_NOT_FOUND)

        if not _is_participant(session, user):
            return _error('You are not a participant of this call.', status_code=status.HTTP_403_FORBIDDEN)
        if session.status in ENDED_STATUSES:
            return _error('Call session has already ended.', status_code=status.HTTP_409_CONFLICT)

        agora_uid = firebase_uid_to_agora_uid(user.firebase_uid)
        try:
            token = build_rtc_token(session.channel_name, agora_uid, role='publisher')
        except ValueError as exc:
            return _error(str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE)

    return _success(
        data=_token_payload(session, token, agora_uid),
        message='Agora token issued. Connection is confirmed only by Agora Notifications.',
    )


# ── POST /api/calls/<id>/connect/ ────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def connect_call(request, pk: int):
    """Compatibility endpoint: return evidence status but never mutate connection state."""
    user: BondlyUser = request.user
    with transaction.atomic():
        try:
            session = CallSession.objects.select_for_update().get(pk=pk)
        except CallSession.DoesNotExist:
            return _error('Call session not found.', status_code=status.HTTP_404_NOT_FOUND)

        if not _is_participant(session, user):
            return _error('You are not a participant of this call.', status_code=status.HTTP_403_FORBIDDEN)
        if session.status in ENDED_STATUSES:
            return _error('Call session has already ended.', status_code=status.HTTP_409_CONFLICT)

    data = CallSessionSerializer(session).data
    data['connection_verified'] = (
        session.connected_at is not None
        and session.caller_joined_at is not None
        and session.callee_joined_at is not None
    )
    return _success(
        data=data,
        message='Call connection status.',
    )


def _secure_compare(value: str, signature: str) -> bool:
    return hmac.compare_digest(value or '', signature or '')


def _verify_agora_notification_signature(request) -> bool:
    secret = (settings.AGORA_CUSTOMER_SECRET or '').strip()
    if not secret:
        return False

    body = request.body
    signature_v2 = request.headers.get('Agora-Signature-V2', '').strip()
    signature_v1 = request.headers.get('Agora-Signature', '').strip()

    if signature_v2:
        expected = hmac.new(
            secret.encode('utf-8'), body, hashlib.sha256
        ).hexdigest()
        if _secure_compare(expected, signature_v2):
            return True
    if signature_v1:
        expected = hmac.new(
            secret.encode('utf-8'), body, hashlib.sha1
        ).hexdigest()
        if _secure_compare(expected, signature_v1):
            return True
    return False


def _agora_event_datetime(payload: dict):
    ts = payload.get('ts')
    try:
        ts_int = int(ts)
    except (TypeError, ValueError):
        return None
    if ts_int <= 0:
        return None
    if ts_int >= 10_000_000_000:
        ts_int //= 1000
    try:
        return datetime.fromtimestamp(
            ts_int,
            tz=timezone.get_current_timezone(),
        )
    except (OverflowError, OSError, ValueError):
        return None


def _uid_matches_session(session: CallSession, uid):
    try:
        numeric_uid = int(uid)
    except (TypeError, ValueError):
        return None
    if session.caller and numeric_uid == firebase_uid_to_agora_uid(session.caller.firebase_uid):
        return 'caller'
    if session.callee and numeric_uid == firebase_uid_to_agora_uid(session.callee.firebase_uid):
        return 'callee'
    return None


def _settle_verified_call(session: CallSession, ended_at):
    if session.status in ENDED_STATUSES:
        return
    if not session.connected_at:
        session.status = CallSession.CallStatus.MISSED
        session.ended_at = ended_at
        session.duration_seconds = 0
        session.billing_status = CallSession.BillingStatus.DISABLED
        session.save(update_fields=[
            'status', 'ended_at', 'duration_seconds', 'billing_status',
        ])
        return

    raw_seconds = max(
        0,
        int((ended_at - session.connected_at).total_seconds()),
    )
    session.duration_seconds = raw_seconds
    session.ended_at = ended_at
    session.status = CallSession.CallStatus.COMPLETED

    if not settings.CALL_BILLING_ENABLED:
        session.billing_status = CallSession.BillingStatus.DISABLED
        session.save()
        return

    if raw_seconds <= 0:
        session.billing_status = CallSession.BillingStatus.NOT_APPLICABLE
        session.save()
        return

    rate = _rate_for_call_type(session.call_type)
    billable_minutes = (raw_seconds + 59) // 60
    gross_tokens = billable_minutes * rate
    try:
        operation, charged, earned = WalletService.charge_call(
            session=session,
            gross_tokens=gross_tokens,
            allow_partial=True,
        )
    except WalletNotActive:
        session.billing_status = CallSession.BillingStatus.INSUFFICIENT
        session.save()
        return

    session.tokens_deducted = charged
    session.tokens_earned = earned
    session.wallet_operation = operation
    if charged == 0:
        session.billing_status = CallSession.BillingStatus.INSUFFICIENT
    elif charged < gross_tokens:
        session.billing_status = CallSession.BillingStatus.PARTIAL
    else:
        session.billing_status = CallSession.BillingStatus.SETTLED
    session.save()


@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def agora_notifications(request):
    """
    Authenticated Agora Channel Event Notification callback.
    """
    if not _verify_agora_notification_signature(request):
        logger.warning('Invalid Agora Notifications signature')
        return Response(
            {'success': False, 'message': 'Invalid signature.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        body = json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return Response(
            {'success': False, 'message': 'Invalid JSON.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    notice_id = str(body.get('noticeId') or '').strip()
    if not notice_id:
        return Response(
            {'success': False, 'message': 'noticeId is required.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    existing = AgoraCallEvent.objects.filter(notice_id=notice_id).first()
    if existing:
        return Response(
            {'success': True, 'already_processed': True},
            status=status.HTTP_200_OK,
        )

    event_type = body.get('eventType')
    try:
        event_type = int(event_type)
    except (TypeError, ValueError):
        return Response(
            {'success': False, 'message': 'Invalid eventType.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    payload = body.get('payload') or {}
    if not isinstance(payload, dict):
        payload = {}
    channel_name = str(payload.get('channelName') or '').strip()

    session = None
    if channel_name:
        session = CallSession.objects.filter(channel_name=channel_name).first()

    event, event_created = AgoraCallEvent.objects.get_or_create(
        notice_id=notice_id,
        defaults={
            'event_type': event_type,
            'sid': str(body.get('sid') or ''),
            'notify_ms': body.get('notifyMs'),
            'payload': payload,
            'session': session,
        },
    )
    if not event_created:
        return Response(
            {'success': True, 'already_processed': True},
            status=status.HTTP_200_OK,
        )

    if session is None:
        event.processed = True
        event.save(update_fields=['processed'])
        return Response({'success': True, 'processed': False}, status=status.HTTP_200_OK)

    if event_type in (103, 105, 107):
        participant = _uid_matches_session(session, payload.get('uid'))
        account = str(payload.get('account') or '').strip()
        if participant is None and account:
            if account == session.caller.firebase_uid:
                participant = 'caller'
            elif account == session.callee.firebase_uid:
                participant = 'callee'

        if participant:
            joined_at = _agora_event_datetime(payload)
            if joined_at is not None:
                if participant == 'caller':
                    session.caller_joined_at = (
                        session.caller_joined_at
                        if session.caller_joined_at and session.caller_joined_at <= joined_at
                        else joined_at
                    )
                else:
                    session.callee_joined_at = (
                        session.callee_joined_at
                        if session.callee_joined_at and session.callee_joined_at <= joined_at
                        else joined_at
                    )

            if session.caller_joined_at and session.callee_joined_at:
                connected_at = max(
                    session.caller_joined_at,
                    session.callee_joined_at,
                )
                if session.connected_at is None:
                    session.connected_at = connected_at
                if session.status == CallSession.CallStatus.INITIATED:
                    session.status = CallSession.CallStatus.ACTIVE
            session.save()

    elif event_type in (104, 106, 108, 102):
        participant = _uid_matches_session(session, payload.get('uid'))
        if event_type == 102:
            participant = 'channel'
        if participant:
            with transaction.atomic():
                session = CallSession.objects.select_for_update().get(pk=session.pk)
                if session.status not in ENDED_STATUSES:
                    if event_type == 102:
                        left_at = _agora_event_datetime(payload)
                        if left_at is not None:
                            _settle_verified_call(session, left_at)
        event.processed = True
        event.save(update_fields=['processed'])
        return Response({'success': True, 'processed': True}, status=status.HTTP_200_OK)

    event.processed = True
    event.save(update_fields=['processed'])
    return Response({'success': True, 'processed': True}, status=status.HTTP_200_OK)


# ── POST /api/calls/<id>/end/ ────────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def end_call(request, pk: int):
    """
    End a call session idempotently using trusted server-side timestamps.
    Client-supplied duration or token billing values are ignored.
    """
    user: BondlyUser = request.user
    reason = (request.data.get('reason') or '').strip().lower()
    fs_call_id = (request.data.get('firestore_call_id') or '').strip()

    with transaction.atomic():
        try:
            session = CallSession.objects.select_for_update().get(pk=pk)
        except CallSession.DoesNotExist:
            return _error('Call session not found.', status_code=status.HTTP_404_NOT_FOUND)

        if not _is_participant(session, user):
            return _error('You are not a participant of this call.', status_code=status.HTTP_403_FORBIDDEN)

        if session.status in ENDED_STATUSES:
            data = CallSessionSerializer(session).data
            data['already_ended'] = True
            return _success(data=data, message='Call already ended.')

        now = timezone.now()
        session.ended_at = now
        if fs_call_id:
            session.firestore_call_id = fs_call_id

        if settings.CALL_BILLING_ENABLED and session.connected_at is not None:
            # Client end requests are not trustworthy Agora duration evidence.
            # Preserve the active call until the authenticated channel
            # destruction callback performs the final settlement.
            session.save(update_fields=['ended_at', 'firestore_call_id'])
            data = CallSessionSerializer(session).data
            data['already_ended'] = False
            data['awaiting_agora_callback'] = True
            return _success(
                data=data,
                message='End requested; awaiting Agora callback for final billing.',
            )

        if session.connected_at is not None:
            raw_seconds = int((now - session.connected_at).total_seconds())
            duration_seconds = max(0, raw_seconds)
            session.duration_seconds = duration_seconds
            session.status = CallSession.CallStatus.COMPLETED
        else:
            session.duration_seconds = 0
            if reason in ('rejected', 'missed'):
                session.status = CallSession.CallStatus.MISSED
            elif reason in ('failed', 'disconnected'):
                session.status = CallSession.CallStatus.FAILED
            else:
                session.status = CallSession.CallStatus.ABANDONED

        if (
            settings.CALL_BILLING_ENABLED
            and session.status == CallSession.CallStatus.COMPLETED
            and session.duration_seconds > 0
            and session.caller_joined_at is not None
            and session.callee_joined_at is not None
        ):
            rate = _rate_for_call_type(session.call_type)
            billable_minutes = (session.duration_seconds + 59) // 60
            gross_tokens = billable_minutes * rate
            try:
                operation, charged, earned = WalletService.charge_call(
                    session=session,
                    gross_tokens=gross_tokens,
                    allow_partial=True,
                )
            except WalletNotActive:
                operation, charged, earned = None, 0, 0
                session.billing_status = CallSession.BillingStatus.INSUFFICIENT
            else:
                session.tokens_deducted = charged
                session.tokens_earned = earned
                session.wallet_operation = operation
                if charged == 0:
                    session.billing_status = CallSession.BillingStatus.INSUFFICIENT
                elif charged < gross_tokens:
                    session.billing_status = CallSession.BillingStatus.PARTIAL
                else:
                    session.billing_status = CallSession.BillingStatus.SETTLED
        else:
            session.tokens_deducted = 0
            session.tokens_earned = 0
            session.billing_status = (
                CallSession.BillingStatus.NOT_APPLICABLE
                if settings.CALL_BILLING_ENABLED
                else CallSession.BillingStatus.DISABLED
            )

        session.save()

    logger.info(
        'Call ended: session=%d status=%s duration=%ds tokens_deducted=%d billing=%s',
        session.id, session.status, session.duration_seconds,
        session.tokens_deducted, session.billing_status,
    )
    data = CallSessionSerializer(session).data
    data['already_ended'] = False
    return _success(data=data, message='Call ended.')


# ── GET /api/calls/recent/ ───────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def recent_calls(request):
    """
    Return the current user's 30 most recent call sessions.
    Includes both outgoing (caller) and incoming (callee) calls.
    """
    user: BondlyUser = request.user
    sessions = (
        CallSession.objects
        .filter(Q(caller=user) | Q(callee=user))
        .select_related('caller', 'callee')
        .order_by('-started_at')[:30]
    )
    return _success(data=CallSessionSerializer(sessions, many=True).data)
