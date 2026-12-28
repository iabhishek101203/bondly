import logging
from datetime import datetime

from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .constants import (
    CURRENCY_PER_TOKEN,
    MINIMUM_WITHDRAWAL_TOKENS,
    SPEAKER_REVENUE_SHARE_PERCENT,
)
from .models import WalletOperation, WalletTransaction
from .services import WalletNotActive, WalletService

logger = logging.getLogger(__name__)


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response(
        {'success': True, 'data': data, 'message': message},
        status=status_code,
    )


def _error(message, status_code=status.HTTP_400_BAD_REQUEST):
    return Response(
        {'success': False, 'data': None, 'message': message},
        status=status_code,
    )


def _wallet_data(wallet):
    spendable = wallet.status == wallet.Status.ACTIVE
    return {
        'status': wallet.status,
        'token_balance': wallet.token_balance if spendable else None,
        'earning_balance': wallet.earning_balance if spendable else None,
        'total_withdrawn_tokens': wallet.total_withdrawn_tokens if spendable else None,
        'currency_per_token': f'{CURRENCY_PER_TOKEN:.2f}',
        'minimum_withdrawal_tokens': MINIMUM_WITHDRAWAL_TOKENS,
        'speaker_share_percent': SPEAKER_REVENUE_SHARE_PERCENT,
    }


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def wallet_detail(request):
    wallet = WalletService.get_wallet(request.user)
    return _success(data=_wallet_data(wallet))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def initialize_wallet(request):
    """Activate only recent Firebase signups; legacy balances require review."""
    wallet = WalletService.get_wallet(request.user)
    cutoff = settings.WALLET_SIGNUP_BONUS_FROM
    if not cutoff or wallet.status == wallet.Status.ACTIVE:
        return _success(data=_wallet_data(wallet))

    try:
        from firebase_admin import auth as firebase_auth
        from apps.users.authentication import _get_firebase_app

        _get_firebase_app()
        firebase_user = firebase_auth.get_user(request.user.firebase_uid)
        created_at = firebase_user.user_metadata.creation_timestamp
        created_at = datetime.fromtimestamp(
            created_at / 1000, tz=timezone.get_current_timezone()
        )
        cutoff_date = datetime.fromisoformat(cutoff)
        if timezone.is_naive(cutoff_date):
            cutoff_date = timezone.make_aware(cutoff_date)
    except Exception:
        logger.exception('Could not verify signup date for wallet initialization.')
        return _error(
            'Wallet initialization could not verify the account creation date.',
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if created_at >= cutoff_date:
        wallet = WalletService.activate_signup_bonus(
            user=request.user, tokens=settings.WALLET_SIGNUP_BONUS_TOKENS
        )
    return _success(data=_wallet_data(wallet))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def transaction_history(request):
    wallet = WalletService.get_wallet(request.user)
    transactions = WalletTransaction.objects.filter(wallet=wallet).select_related(
        'operation'
    )[:50]
    return _success(data=[
        {
            'id': transaction.pk,
            'kind': transaction.operation.kind,
            'token_delta': transaction.token_delta,
            'earning_delta': transaction.earning_delta,
            'withdrawn_delta': transaction.withdrawn_delta,
            'token_balance_after': transaction.token_balance_after,
            'earning_balance_after': transaction.earning_balance_after,
            'reference_id': transaction.operation.reference_id,
            'metadata': transaction.operation.metadata,
            'created_at': transaction.created_at.isoformat(),
        }
        for transaction in transactions
    ])


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def send_gift(request):
    from apps.users.models import BondlyUser
    from .serializers import GiftRequestSerializer
    from .services import InsufficientBalance, InvalidGift, WalletError

    serializer = GiftRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return _error('Invalid gift request.', status.HTTP_400_BAD_REQUEST)
    data = serializer.validated_data
    try:
        speaker = BondlyUser.objects.get(firebase_uid=data['speaker_uid'])
    except BondlyUser.DoesNotExist:
        return _error('Speaker not found.', status.HTTP_404_NOT_FOUND)

    gift_key = f"gift:{request.user.pk}:{data['idempotency_key']}"
    existing = WalletOperation.objects.filter(idempotency_key=gift_key).first()
    if existing is None:
        try:
            is_live = _is_live_room_for_speaker(data['room_id'], speaker.firebase_uid)
        except Exception:
            logger.exception('Firestore unavailable while verifying live room %s.', data['room_id'])
            return _error(
                'Live room verification is temporarily unavailable.',
                status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if not is_live:
            return _error('The selected speaker is not live in this room.', status.HTTP_400_BAD_REQUEST)

    try:
        operation = WalletService.send_gift(
            sender=request.user,
            speaker=speaker,
            gift_id=data['gift_id'],
            idempotency_key=data['idempotency_key'],
            room_id=data['room_id'],
        )
    except InsufficientBalance as exc:
        return _error(str(exc), status.HTTP_409_CONFLICT)
    except (InvalidGift, WalletNotActive, WalletError) as exc:
        return _error(str(exc), status.HTTP_400_BAD_REQUEST)

    try:
        published = _publish_gift(operation)
    except Exception:
        logger.exception('Gift %s committed; live event publication failed.', operation.pk)
        published = False

    wallet = WalletService.get_wallet(request.user)
    return _success(data={
        'operation_id': operation.pk,
        'animation_published': published,
        'wallet': _wallet_data(wallet),
    }, message='Gift sent.')


def _is_live_room_for_speaker(room_id, speaker_uid):
    from firebase_admin import firestore as fs_admin

    room = fs_admin.client().collection('rooms').document(room_id).get()
    data = room.to_dict() if room.exists else None
    return bool(
        data and data.get('isLive') is True
        and data.get('speakerUid') == speaker_uid
    )


def _publish_gift(operation):
    from firebase_admin import firestore as fs_admin

    if operation.firestore_published:
        return True
    metadata = operation.metadata
    db = fs_admin.client()
    room_ref = db.collection('rooms').document(metadata['room_id'])
    event_ref = room_ref.collection('gifts').document(f'wallet-{operation.pk}')
    transaction = db.transaction()

    @fs_admin.transactional
    def publish(firestore_transaction):
        if firestore_transaction.get(event_ref).exists:
            return
        firestore_transaction.set(event_ref, {
            'fromUid': operation.user.firebase_uid,
            'fromName': operation.user.name,
            'toUid': operation.counterparty.firebase_uid,
            'giftId': metadata['gift_id'],
            'giftName': metadata['gift_name'],
            'giftEmoji': metadata['gift_emoji'],
            'tokens': metadata['tokens'],
            'timestamp': fs_admin.SERVER_TIMESTAMP,
            'walletOperationId': str(operation.pk),
        })
        firestore_transaction.update(
            room_ref,
            {'totalGiftsReceived': fs_admin.Increment(metadata['tokens'])},
        )

    publish(transaction)
    WalletOperation.objects.filter(pk=operation.pk).update(firestore_published=True)
    return True
