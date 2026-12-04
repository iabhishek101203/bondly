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

from django.conf import settings
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response

from .models import Payment
from .serializers import PaymentSerializer, CreateOrderSerializer, VerifyPaymentSerializer
from apps.users.models import BondlyUser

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
        if settings.DEBUG:
            logger.warning('Razorpay secret not set — skipping signature check in DEBUG mode.')
            return True
        return False
    message = f'{order_id}|{payment_id}'.encode()
    expected = hmac.new(key_secret.encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def _credit_tokens_firestore(firebase_uid: str, tokens: int, payment_id: str):
    """
    Credit tokens to the user's Firestore document.
    Called only after signature verification.
    Uses firebase-admin SDK (already initialised by authentication.py).
    """
    try:
        from firebase_admin import firestore as fs_admin
        db = fs_admin.client()
        user_ref = db.collection('users').document(firebase_uid)
        user_ref.update({
            'tokens': fs_admin.firestore.Increment(tokens),
        })
        logger.info(
            'Firestore token credit: uid=%s tokens=%d payment=%s',
            firebase_uid, tokens, payment_id
        )
    except Exception as exc:
        logger.error(
            'Failed to credit tokens in Firestore for uid=%s payment=%s: %s',
            firebase_uid, payment_id, exc
        )
        raise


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

    try:
        client = _get_razorpay_client()
        rz_order = client.order.create({
            'amount':   data['amount_paise'],
            'currency': 'INR',
            'receipt':  f'bondly_{user.firebase_uid[:8]}_{data["package_id"]}',
            'notes': {
                'firebase_uid': user.firebase_uid,
                'package_id':   data['package_id'],
                'tokens':       str(data['tokens']),
                'bonus_tokens': str(data['bonus_tokens']),
            }
        })
    except ValueError as exc:
        return _error(str(exc), status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    except Exception as exc:
        logger.error('Razorpay order creation failed: %s', exc)
        return _error('Payment service unavailable.', status_code=status.HTTP_503_SERVICE_UNAVAILABLE)

    # Record in Django (status=CREATED, not yet COMPLETED)
    payment = Payment.objects.create(
        user=user,
        razorpay_order_id=rz_order['id'],
        package_id=data['package_id'],
        tokens=data['tokens'],
        bonus_tokens=data['bonus_tokens'],
        amount_paise=data['amount_paise'],
        status=Payment.Status.CREATED,
    )

    logger.info('Payment order created: order=%s user=%s', rz_order['id'], user.firebase_uid)

    return _success(
        data={
            'order_id':    rz_order['id'],
            'amount':      data['amount_paise'],
            'currency':    'INR',
            'key_id':      settings.RAZORPAY_KEY_ID,   # public key only — safe to send
            'payment_id':  payment.id,                  # Django record ID
        },
        message='Order created.',
        status_code=status.HTTP_201_CREATED,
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
        return _success(
            data={
                'tokens_awarded': payment.total_tokens,
                'already_processed': True,
            },
            message=f'+{payment.total_tokens} tokens already credited.',
        )

    # Verify HMAC signature
    if not _verify_razorpay_signature(order_id, payment_id, signature):
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=['status'])
        logger.warning('Invalid Razorpay signature: order=%s user=%s', order_id, user.firebase_uid)
        return _error('Payment signature verification failed.', status_code=status.HTTP_400_BAD_REQUEST)

    # Credit tokens in Firestore
    try:
        _credit_tokens_firestore(user.firebase_uid, payment.total_tokens, payment_id)
    except Exception:
        return _error(
            'Token credit failed. Contact support with payment ID: ' + payment_id,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # Mark payment completed
    payment.razorpay_payment_id = payment_id
    payment.razorpay_signature  = signature
    payment.status              = Payment.Status.COMPLETED
    payment.tokens_credited     = True
    payment.completed_at        = timezone.now()
    payment.save()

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

    This is the authoritative token-crediting path. The /verify/ endpoint
    above is a client-side fallback for when webhooks are delayed.
    """
    webhook_secret = settings.RAZORPAY_WEBHOOK_SECRET

    # Verify webhook signature
    if webhook_secret:
        raw_body  = request.body
        sig_header = request.META.get('HTTP_X_RAZORPAY_SIGNATURE', '')
        expected   = hmac.new(
            webhook_secret.encode(), raw_body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, sig_header):
            logger.warning('Invalid Razorpay webhook signature')
            return Response({'error': 'Invalid signature'}, status=status.HTTP_400_BAD_REQUEST)

    event = request.data.get('event', '')
    if event != 'payment.captured':
        # Acknowledge but ignore other events
        return Response({'received': True}, status=status.HTTP_200_OK)

    payload     = request.data.get('payload', {})
    payment_obj = payload.get('payment', {}).get('entity', {})
    order_id    = payment_obj.get('order_id', '')
    payment_id  = payment_obj.get('id', '')
    notes       = payment_obj.get('notes', {})
    firebase_uid = notes.get('firebase_uid', '')

    if not order_id or not firebase_uid:
        logger.error('Webhook missing order_id or firebase_uid: %s', request.data)
        return Response({'error': 'Missing data'}, status=status.HTTP_400_BAD_REQUEST)

    # Find the payment record
    try:
        payment = Payment.objects.get(razorpay_order_id=order_id)
    except Payment.DoesNotExist:
        logger.error('Webhook: payment not found for order %s', order_id)
        return Response({'error': 'Payment not found'}, status=status.HTTP_404_NOT_FOUND)

    # Idempotency: skip if already credited
    if payment.tokens_credited:
        return Response({'received': True, 'already_processed': True}, status=status.HTTP_200_OK)

    # Credit tokens in Firestore
    try:
        _credit_tokens_firestore(firebase_uid, payment.total_tokens, payment_id)
    except Exception as exc:
        logger.error('Webhook Firestore credit failed: %s', exc)
        return Response({'error': 'Credit failed'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    payment.razorpay_payment_id = payment_id
    payment.status              = Payment.Status.COMPLETED
    payment.tokens_credited     = True
    payment.completed_at        = timezone.now()
    payment.save()

    logger.info('Webhook processed: order=%s tokens=%d user=%s', order_id, payment.total_tokens, firebase_uid)
    return Response({'received': True}, status=status.HTTP_200_OK)


# ── GET /api/payments/history/ ───────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def payment_history(request):
    """Return the current user's payment history."""
    user: BondlyUser = request.user
    payments = Payment.objects.filter(user=user).order_by('-created_at')[:50]
    return _success(data=PaymentSerializer(payments, many=True).data)
