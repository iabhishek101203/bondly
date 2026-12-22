"""
Payments API views — Razorpay integration.

Endpoints
─────────
POST /api/payments/create-order/   → create Razorpay order, return order_id to Flutter
POST /api/payments/verify/         → client-side verify after SDK returns (HMAC check)
POST /api/payments/webhook/        → Razorpay server webhook (HMAC verified, credits tokens)
GET  /api/payments/history/        → current user's payment history

Security:
  RAZORPAY_KEY_SECRET never leaves Django.
  Token balance is updated in Firestore only after HMAC verification.
  Idempotency: razorpay_payment_id is unique — duplicate calls are safe.
"""

import hashlib
import hmac
import logging
from django.db import IntegrityError

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response

from .models import Payment, RazorpayWebhookEvent
from .serializers import (
    PaymentSerializer,
    CreateOrderSerializer,
    VerifyPaymentSerializer,
    CancelPaymentSerializer,
)
from .catalog import TOKEN_PACKAGES
from apps.users.models import BondlyUser
from apps.wallet.services import WalletService

logger = logging.getLogger(__name__)


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response({'success': True, 'data': data, 'message': message}, status=status_code)


def _error(message, errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message, 'errors': errors or {}}, status=status_code)


def _get_razorpay_client():
    """Lazily create a Razorpay client. Raises if credentials missing."""
    key_id     = settings.RAZORPAY_KEY_ID
    key_secret = settings.RAZORPAY_KEY_SECRET
    if not key_id or not key_secret:
        raise ValueError('RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET must be set in .env')
    import razorpay
    return razorpay.Client(auth=(key_id, key_secret))


def _verify_razorpay_signature(order_id: str, payment_id: str, signature: str) -> bool:
    """HMAC-SHA256 signature verification as per Razorpay docs."""
    key_secret = settings.RAZORPAY_KEY_SECRET
    if not key_secret:
        return False
    message = f'{order_id}|{payment_id}'.encode()
    expected = hmac.new(key_secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


class GatewayPaymentPending(Exception):
    """Raised when Razorpay reports the payment is authorized/created, not yet captured."""


class GatewayPaymentFailed(Exception):
    """Raised when Razorpay reports the payment has failed."""


def _gateway_payment_matches(payment, payment_id):
    """Confirm the SDK callback references a captured, correctly priced order."""
    razorpay_payment = _get_razorpay_client().payment.fetch(payment_id)
    if (
        razorpay_payment.get('id') != payment_id
        or razorpay_payment.get('order_id') != payment.razorpay_order_id
        or razorpay_payment.get('amount') != payment.amount_paise
        or razorpay_payment.get('currency') != 'INR'
    ):
        return False

    rz_status = razorpay_payment.get('status')
    if rz_status == 'captured':
        return True
    if rz_status in ('created', 'authorized'):
        raise GatewayPaymentPending('Payment is pending capture confirmation.')
    if rz_status == 'failed':
        raise GatewayPaymentFailed('Payment failed at Razorpay.')
    return False


# ── POST /api/payments/create-order/ ─────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def create_order(request):
    """
    Create a Razorpay order and return the order_id to Flutter.
    Flutter passes this to the Razorpay checkout SDK.
    """
    user: BondlyUser = request.user

    serializer = CreateOrderSerializer(data=request.data)
    if not serializer.is_valid():
        return _error('Invalid order data.', errors=serializer.errors)

    data = serializer.validated_data
    package = TOKEN_PACKAGES.get(data['package_id'])
    if package is None:
        return _error('Unknown token package.')

    created = False
    try:
        client = _get_razorpay_client()
        with transaction.atomic():
            user = BondlyUser.objects.select_for_update().get(pk=user.pk)
            existing_key = Payment.objects.filter(
                idempotency_key=data['idempotency_key']
            ).first()
            if existing_key is not None:
                if existing_key.user_id != user.pk:
                    return _error(
                        'Idempotency key belongs to another user.',
                        status_code=status.HTTP_409_CONFLICT,
                    )
            payment = Payment.objects.filter(
                user=user, idempotency_key=data['idempotency_key']
            ).first()
            if payment is None:
                rz_order = client.order.create({
                    'amount': package['amount_paise'],
                    'currency': 'INR',
                    'receipt': f'bondly_{user.firebase_uid[:8]}_{data["idempotency_key"][:20]}',
                    'notes': {
                        'firebase_uid': user.firebase_uid,
                        'package_id': data['package_id'],
                    },
                })
                rz_order_id = str(rz_order.get('id') or '').strip()
                if not rz_order_id:
                    raise ValueError('Razorpay did not return an order ID.')
                if isinstance(rz_order, dict) and hasattr(client.order, 'fetch'):
                    fetched_order = client.order.fetch(rz_order_id)
                    if isinstance(fetched_order, dict) and (
                        str(fetched_order.get('id') or '') != rz_order_id
                        or fetched_order.get('amount') != package['amount_paise']
                        or fetched_order.get('currency') != 'INR'
                    ):
                        raise ValueError('Razorpay order did not match the server package.')
                payment = Payment.objects.create(
                    user=user,
                    razorpay_order_id=rz_order_id,
                    package_id=data['package_id'],
                    tokens=package['tokens'],
                    bonus_tokens=package['bonus_tokens'],
                    amount_paise=package['amount_paise'],
                    idempotency_key=data['idempotency_key'],
                    status=Payment.Status.CREATED,
                )
                created = True
            elif payment.package_id != data['package_id']:
                return _error('Idempotency key belongs to a different package.', status_code=status.HTTP_409_CONFLICT)
    except ValueError as exc:
        return _error(str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    except Payment.DoesNotExist:
        return _error('Payment order could not be created.', status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    except Exception as exc:
        logger.error('Razorpay order creation failed: %s', exc)
        return _error('Payment service unavailable.', status_code=status.HTTP_503_SERVICE_UNAVAILABLE)

    logger.info(
        'Payment order ready: order=%s user=%s',
        payment.razorpay_order_id, user.firebase_uid,
    )

    return _success(
        data={
            'order_id':    payment.razorpay_order_id,
            'amount':      payment.amount_paise,
            'currency':    'INR',
            'key_id':      settings.RAZORPAY_KEY_ID,   # public key only — safe to send
            'payment_id':  payment.id,                  # Django record ID
        },
        message='Order created.',
        status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


# ── POST /api/payments/verify/ ───────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def verify_payment(request):
    """
    Client-side payment verification called by Flutter after Razorpay SDK success.
    Verifies the HMAC signature and credits tokens to Firestore.
    Idempotent: safe to call multiple times for the same payment.
    """
    user: BondlyUser = request.user

    serializer = VerifyPaymentSerializer(data=request.data)
    if not serializer.is_valid():
        return _error('Invalid payment data.', errors=serializer.errors)

    data = serializer.validated_data
    order_id   = data['razorpay_order_id']
    payment_id = data['razorpay_payment_id']
    signature  = data['razorpay_signature']

    # Find the Django payment record
    try:
        payment = Payment.objects.get(razorpay_order_id=order_id, user=user)
    except Payment.DoesNotExist:
        return _error('Payment order not found.', status_code=status.HTTP_404_NOT_FOUND)

    # Already processed — idempotent response
    if payment.status == Payment.Status.COMPLETED and payment.tokens_credited:
        if payment.razorpay_payment_id != payment_id:
            return _error(
                'Order was already completed for another payment.',
                status_code=status.HTTP_409_CONFLICT,
            )
        return _success(
            data={
                'tokens_awarded': payment.total_tokens,
                'already_processed': True,
            },
            message=f'+{payment.total_tokens} tokens already credited.',
        )

    # Verify HMAC signature and the captured amount at Razorpay.
    if not _verify_razorpay_signature(order_id, payment_id, signature):
        logger.warning('Invalid Razorpay signature: order=%s user=%s', order_id, user.firebase_uid)
        return _error('Payment signature verification failed.', status_code=status.HTTP_400_BAD_REQUEST)

    try:
        if not _gateway_payment_matches(payment, payment_id):
            return _error('Razorpay payment is not captured for this order.', status_code=status.HTTP_400_BAD_REQUEST)
    except GatewayPaymentPending as exc:
        with transaction.atomic():
            locked = Payment.objects.select_for_update().get(pk=payment.pk)
            if not locked.tokens_credited and locked.status == Payment.Status.CREATED:
                locked.status = Payment.Status.PENDING
                if not locked.razorpay_payment_id:
                    locked.razorpay_payment_id = payment_id
                locked.save(update_fields=['status', 'razorpay_payment_id'])
        return _success(
            data={
                'status': 'pending',
                'pending': True,
                'tokens_awarded': 0,
            },
            message=str(exc),
            status_code=status.HTTP_202_ACCEPTED,
        )
    except GatewayPaymentFailed as exc:
        with transaction.atomic():
            locked = Payment.objects.select_for_update().get(pk=payment.pk)
            if not locked.tokens_credited and locked.status != Payment.Status.COMPLETED:
                locked.status = Payment.Status.FAILED
                if not locked.razorpay_payment_id:
                    locked.razorpay_payment_id = payment_id
                locked.save(update_fields=['status', 'razorpay_payment_id'])
        return _error(str(exc), status_code=status.HTTP_400_BAD_REQUEST)
    except Exception:
        logger.exception('Could not verify captured Razorpay payment %s.', payment_id)
        return _error(
            'Payment verification service unavailable.',
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    try:
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=payment.pk)
            if payment.tokens_credited:
                return _success(data={
                    'tokens_awarded': payment.total_tokens,
                    'already_processed': True,
                }, message='Payment already credited.')
            if payment.razorpay_payment_id and payment.razorpay_payment_id != payment_id:
                return _error(
                    'Order is already associated with another payment.',
                    status_code=status.HTTP_409_CONFLICT,
                )
            duplicate = Payment.objects.filter(
                razorpay_payment_id=payment_id
            ).exclude(pk=payment.pk).first()
            if duplicate:
                return _error(
                    'Payment ID is already associated with another order.',
                    status_code=status.HTTP_409_CONFLICT,
                )
            payment.razorpay_payment_id = payment_id
            payment.razorpay_signature = signature
            WalletService.credit_payment(payment=payment)
            payment.status = Payment.Status.COMPLETED
            payment.tokens_credited = True
            payment.completed_at = timezone.now()
            payment.save(update_fields=[
                'razorpay_payment_id', 'razorpay_signature', 'status',
                'tokens_credited', 'completed_at',
            ])
    except Exception:
        logger.exception('Wallet credit failed for payment %s.', payment_id)
        return _error(
            'Verified payment could not be credited. Contact support with payment ID: ' + payment_id,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    logger.info(
        'Payment verified: order=%s payment=%s tokens=%d user=%s',
        order_id, payment_id, payment.total_tokens, user.firebase_uid
    )

    return _success(
        data={
            'tokens_awarded':    payment.total_tokens,
            'already_processed': False,
        },
        message=f'🎉 +{payment.total_tokens} tokens added to your wallet!',
    )


# ── POST /api/payments/cancel/ ───────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def cancel_payment(request):
    """Record a client cancellation/SDK failure for an existing order."""
    serializer = CancelPaymentSerializer(data=request.data)
    if not serializer.is_valid():
        return _error('Invalid cancellation data.', errors=serializer.errors)

    order_id = serializer.validated_data['razorpay_order_id']
    try:
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(
                razorpay_order_id=order_id,
                user=request.user,
            )
            if (
                payment.status in (Payment.Status.CREATED, Payment.Status.PENDING)
                and not payment.razorpay_payment_id
                and not payment.tokens_credited
            ):
                payment.status = Payment.Status.CANCELLED
                payment.save(update_fields=['status'])
    except Payment.DoesNotExist:
        return _error(
            'Payment order not found.',
            status_code=status.HTTP_404_NOT_FOUND,
        )

    return _success(
        data={'status': payment.status},
        message='Payment cancelled.' if payment.status == Payment.Status.CANCELLED
        else 'Payment cannot be cancelled after payment authorization or capture.',
    )


# ── POST /api/payments/webhook/ ──────────────────────────────────────

@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def razorpay_webhook(request):
    """
    Razorpay server-to-server webhook.
    Configured in Razorpay Dashboard → Webhooks.
    URL: https://YOUR_DOMAIN/api/payments/webhook/
    Events: payment.captured

    This is the authoritative token-crediting path.     The /verify/ endpoint is an authenticated fallback when webhooks are delayed.
    """
    webhook_secret = settings.RAZORPAY_WEBHOOK_SECRET

    if not webhook_secret:
        logger.error('Razorpay webhook secret is not configured.')
        return Response({'error': 'Webhook verification is not configured.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    raw_body = request.body
    sig_header = request.META.get('HTTP_X_RAZORPAY_SIGNATURE', '')
    expected = hmac.new(
        webhook_secret.encode(), raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, sig_header):
        logger.warning('Invalid Razorpay webhook signature')
        return Response({'error': 'Invalid signature'}, status=status.HTTP_400_BAD_REQUEST)

    event = request.data.get('event', '')
    payload     = request.data.get('payload', {})
    payment_obj = payload.get('payment', {}).get('entity', {})
    order_id    = payment_obj.get('order_id', '')
    payment_id  = payment_obj.get('id', '')
    event_id = request.META.get('HTTP_X_RAZORPAY_EVENT_ID', '').strip()

    if event_id:
        existing_event = RazorpayWebhookEvent.objects.filter(event_id=event_id).first()
        if existing_event:
            return Response(
                {'received': True, 'already_processed': True},
                status=status.HTTP_200_OK,
            )

    if event == 'payment.authorized':
        if order_id:
            with transaction.atomic():
                locked = Payment.objects.select_for_update().filter(razorpay_order_id=order_id).first()
                if event_id:
                    try:
                        RazorpayWebhookEvent.objects.create(
                            event_id=event_id,
                            event=event,
                            payment=locked,
                            payload=payload,
                        )
                    except IntegrityError:
                        return Response(
                            {'received': True, 'already_processed': True},
                            status=status.HTTP_200_OK,
                        )
                if locked and not locked.tokens_credited and locked.status == Payment.Status.CREATED:
                    locked.status = Payment.Status.PENDING
                    if payment_id and not locked.razorpay_payment_id:
                        locked.razorpay_payment_id = payment_id
                    locked.save(update_fields=['status', 'razorpay_payment_id'])
        elif event_id:
            try:
                with transaction.atomic():
                    RazorpayWebhookEvent.objects.create(
                        event_id=event_id,
                        event=event,
                        payload=payload,
                    )
            except IntegrityError:
                return Response(
                    {'received': True, 'already_processed': True},
                    status=status.HTTP_200_OK,
                )
        return Response({'received': True, 'status': 'pending'}, status=status.HTTP_200_OK)

    if event == 'payment.failed':
        if order_id:
            with transaction.atomic():
                locked = Payment.objects.select_for_update().filter(razorpay_order_id=order_id).first()
                if event_id:
                    try:
                        RazorpayWebhookEvent.objects.create(
                            event_id=event_id,
                            event=event,
                            payment=locked,
                            payload=payload,
                        )
                    except IntegrityError:
                        return Response(
                            {'received': True, 'already_processed': True},
                            status=status.HTTP_200_OK,
                        )
                if locked and not locked.tokens_credited and locked.status != Payment.Status.COMPLETED:
                    locked.status = Payment.Status.FAILED
                    if payment_id and not locked.razorpay_payment_id:
                        locked.razorpay_payment_id = payment_id
                    locked.save(update_fields=['status', 'razorpay_payment_id'])
        elif event_id:
            try:
                with transaction.atomic():
                    RazorpayWebhookEvent.objects.create(
                        event_id=event_id,
                        event=event,
                        payload=payload,
                    )
            except IntegrityError:
                return Response(
                    {'received': True, 'already_processed': True},
                    status=status.HTTP_200_OK,
                )
        return Response({'received': True, 'status': 'failed'}, status=status.HTTP_200_OK)

    if event != 'payment.captured':
        # Acknowledge but ignore other events
        return Response({'received': True}, status=status.HTTP_200_OK)

    if not order_id or not payment_id:
        logger.error('Webhook missing order_id or payment_id.')
        return Response({'error': 'Missing data'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        payment = Payment.objects.get(razorpay_order_id=order_id)
    except Payment.DoesNotExist:
        logger.error('Webhook: payment not found for order %s', order_id)
        return Response({'error': 'Payment not found'}, status=status.HTTP_404_NOT_FOUND)

    if (
        payment_obj.get('amount') != payment.amount_paise
        or payment_obj.get('currency') != 'INR'
        or payment_obj.get('status') != 'captured'
    ):
        return Response({'error': 'Captured payment does not match order.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        if not _gateway_payment_matches(payment, payment_id):
            return Response(
                {'error': 'Razorpay capture verification failed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
    except GatewayPaymentPending:
        return Response(
            {'received': True, 'status': 'pending'},
            status=status.HTTP_202_ACCEPTED,
        )
    except GatewayPaymentFailed:
        return Response(
            {'received': True, 'status': 'failed'},
            status=status.HTTP_200_OK,
        )
    except Exception:
        logger.exception('Could not independently fetch captured payment %s.', payment_id)
        return Response(
            {'error': 'Payment verification service unavailable.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    try:
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=payment.pk)
            if event_id:
                try:
                    RazorpayWebhookEvent.objects.create(
                        event_id=event_id,
                        event=event,
                        payment=payment,
                        payload=payload,
                    )
                except IntegrityError:
                    return Response(
                        {'received': True, 'already_processed': True},
                        status=status.HTTP_200_OK,
                    )
            if payment.tokens_credited:
                if payment.razorpay_payment_id != payment_id:
                    return Response({'error': 'Order was credited for another payment.'}, status=status.HTTP_409_CONFLICT)
                return Response({'received': True, 'already_processed': True}, status=status.HTTP_200_OK)
            if payment.razorpay_payment_id and payment.razorpay_payment_id != payment_id:
                return Response({'error': 'Order is associated with another payment.'}, status=status.HTTP_409_CONFLICT)
            duplicate = Payment.objects.filter(
                razorpay_payment_id=payment_id
            ).exclude(pk=payment.pk).first()
            if duplicate:
                return Response(
                    {'error': 'Payment ID is associated with another order.'},
                    status=status.HTTP_409_CONFLICT,
                )
            payment.razorpay_payment_id = payment_id
            WalletService.credit_payment(payment=payment)
            payment.status = Payment.Status.COMPLETED
            payment.tokens_credited = True
            payment.completed_at = timezone.now()
            payment.save(update_fields=[
                'razorpay_payment_id', 'status', 'tokens_credited', 'completed_at',
            ])
    except Exception:
        logger.exception('Webhook wallet credit failed for order %s.', order_id)
        return Response({'error': 'Credit failed'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    logger.info('Webhook processed: order=%s tokens=%d', order_id, payment.total_tokens)
    return Response({'received': True}, status=status.HTTP_200_OK)


# ── GET /api/payments/history/ ───────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def payment_history(request):
    """Return the current user's payment history."""
    user: BondlyUser = request.user
    payments = Payment.objects.filter(user=user).order_by('-created_at')[:50]
    return _success(data=PaymentSerializer(payments, many=True).data)
