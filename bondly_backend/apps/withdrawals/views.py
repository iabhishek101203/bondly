"""
Withdrawals API views.

Endpoints
─────────
POST /api/withdrawals/request/  → speaker requests a withdrawal (requires approved KYC)
GET  /api/withdrawals/history/  → current speaker's withdrawal history
"""

import logging
from decimal import Decimal

from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Withdrawal
from .serializers import WithdrawalSerializer, WithdrawalRequestSerializer
from apps.users.models import BondlyUser
from apps.kyc.models import KycRequest

logger = logging.getLogger(__name__)


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response({'success': True, 'data': data, 'message': message}, status=status_code)


def _error(message, errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message, 'errors': errors or {}}, status=status_code)


def _get_kyc_bank_details(user: BondlyUser) -> dict:
    """Pull bank details from the user's approved KYC record."""
    try:
        kyc = KycRequest.objects.get(user=user, status=KycRequest.Status.APPROVED)
        return {
            'bank_name':          kyc.bank_name,
            'bank_account_last4': kyc.bank_account_last4,
            'ifsc_code':          kyc.ifsc_code,
            'upi_id':             kyc.upi_id,
        }
    except KycRequest.DoesNotExist:
        return {}


# ── POST /api/withdrawals/request/ ───────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def request_withdrawal(request):
    """
    Create a withdrawal request record in Django.

    Pre-conditions:
      - User must be a speaker
      - KYC must be approved
      - Flutter has already deducted earningTokens in Firestore
        (via FirestoreService.requestWithdrawal) before calling this endpoint.

    This endpoint records the admin-facing payout request so the finance
    team can process the bank transfer.
    """
    user: BondlyUser = request.user

    # ── Role check ───────────────────────────────────────────────────
    if not user.is_speaker:
        return _error('Only speakers can request withdrawals.', status_code=status.HTTP_403_FORBIDDEN)

    # ── KYC check ────────────────────────────────────────────────────
    if not user.is_kyc_approved:
        return _error(
            'KYC verification required before withdrawals.',
            status_code=status.HTTP_403_FORBIDDEN,
        )

    serializer = WithdrawalRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return _error('Invalid withdrawal data.', errors=serializer.errors)

    data = serializer.validated_data
    token_amount = data['token_amount']
    inr_amount   = Decimal(str(token_amount * 0.5))
    fs_wid       = data.get('firestore_withdrawal_id', '')

    # ── Pull bank details from KYC record ────────────────────────────
    bank_details = _get_kyc_bank_details(user)

    # ── Create withdrawal record atomically ───────────────────────────
    with transaction.atomic():
        withdrawal = Withdrawal.objects.create(
            user=user,
            token_amount=token_amount,
            inr_amount=inr_amount,
            firestore_withdrawal_id=fs_wid,
            **bank_details,
        )

    logger.info(
        'Withdrawal requested: id=%d user=%s tokens=%d inr=%.2f',
        withdrawal.id, user.firebase_uid, token_amount, inr_amount,
    )

    return _success(
        data=WithdrawalSerializer(withdrawal).data,
        message=f'Withdrawal of ₹{inr_amount:.0f} requested. Processing within 24 hours.',
        status_code=status.HTTP_201_CREATED,
    )


# ── GET /api/withdrawals/history/ ────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def withdrawal_history(request):
    """Return the current speaker's withdrawal history."""
    user: BondlyUser = request.user
    withdrawals = Withdrawal.objects.filter(user=user).order_by('-requested_at')[:50]
    return _success(data=WithdrawalSerializer(withdrawals, many=True).data)
