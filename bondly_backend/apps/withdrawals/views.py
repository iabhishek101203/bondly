"""
Withdrawals API views.

Endpoints
─────────
POST /api/withdrawals/request/  → speaker requests a withdrawal (requires approved KYC)
GET  /api/withdrawals/history/  → current speaker's withdrawal history
"""

import logging

from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Withdrawal
from .serializers import WithdrawalSerializer, WithdrawalRequestSerializer
from apps.users.models import BondlyUser
from apps.kyc.models import KycRequest
from apps.kyc.validators import is_kyc_bank_details_valid, masked_bank_details
from apps.wallet.services import (
    DuplicateIdempotencyKey, InsufficientBalance, WalletError,
    WalletNotActive, WalletService,
)

logger = logging.getLogger(__name__)


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response({'success': True, 'data': data, 'message': message}, status=status_code)


def _error(message, errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message, 'errors': errors or {}}, status=status_code)


def _get_kyc_bank_details(user: BondlyUser):
    """Return payout bank details from the user's APPROVED KYC record.

    Completeness and format validity are verified independently of the KYC
    approval flag so that a legacy approved record with blank or malformed
    mandatory bank fields can never reach payout reservation. Only masked
    values (last-4, IFSC, bank name, holder name, UPI id) are returned;
    full account numbers are never stored, returned, or logged.
    """
    try:
        kyc = KycRequest.objects.get(user=user, status=KycRequest.Status.APPROVED)
    except KycRequest.DoesNotExist:
        return None

    if not is_kyc_bank_details_valid(kyc):
        logger.warning(
            'Approved KYC lacks valid mandatory bank details; withdrawal blocked: '
            'user=%s', user.firebase_uid,
        )
        return None
    return masked_bank_details(kyc)


# ── POST /api/withdrawals/request/ ───────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def request_withdrawal(request):
    """
    Reserve earnings and create a withdrawal record atomically.

    Pre-conditions:
      - User must be a speaker
      - KYC must be approved
      - Wallet funds are available in the server-side ledger.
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
    # ── Pull bank details from KYC record ────────────────────────────
    bank_details = _get_kyc_bank_details(user)
    if not bank_details:
        return _error(
            'Approved KYC bank details are unavailable.',
            status_code=status.HTTP_403_FORBIDDEN,
        )

    try:
        withdrawal, already_processed = WalletService.reserve_withdrawal(
            user=user,
            token_amount=data['token_amount'],
            idempotency_key=data['idempotency_key'],
            bank_details=bank_details,
        )
    except InsufficientBalance as exc:
        return _error(str(exc), status_code=status.HTTP_409_CONFLICT)
    except (DuplicateIdempotencyKey, WalletError, WalletNotActive) as exc:
        return _error(str(exc), status_code=status.HTTP_409_CONFLICT)

    logger.info(
        'Withdrawal requested: id=%d user=%s tokens=%d inr=%.2f',
        withdrawal.id, user.firebase_uid, withdrawal.token_amount, withdrawal.inr_amount,
    )

    return _success(
        data=WithdrawalSerializer(withdrawal).data,
        message='Withdrawal request already recorded.' if already_processed else (
            f'Withdrawal of ₹{withdrawal.inr_amount:.0f} requested.'
        ),
        status_code=status.HTTP_200_OK if already_processed else status.HTTP_201_CREATED,
    )


# ── GET /api/withdrawals/history/ ────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def withdrawal_history(request):
    """Return the current speaker's withdrawal history."""
    user: BondlyUser = request.user
    withdrawals = Withdrawal.objects.filter(user=user).order_by('-requested_at')[:50]
    return _success(data=WithdrawalSerializer(withdrawals, many=True).data)
