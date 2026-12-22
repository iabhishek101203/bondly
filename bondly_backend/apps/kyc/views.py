"""
KYC API views.

Endpoints
─────────
POST /api/kyc/submit/    → speaker submits KYC (mirrors Firestore write)
GET  /api/kyc/status/    → current user's KYC status
"""

import logging
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import KycRequest
from .serializers import KycRequestSerializer, KycSubmitSerializer
from apps.users.models import BondlyUser

logger = logging.getLogger(__name__)


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response({'success': True, 'data': data, 'message': message}, status=status_code)


def _error(message, errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message, 'errors': errors or {}}, status=status_code)


# ── POST /api/kyc/submit/ ────────────────────────────────────────────

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def submit_kyc(request):
    """
    Create or update the KYC request mirror in Django.
    Flutter calls this AFTER successfully writing to Firestore.

    If a KYC request already exists:
    - If approved  → return 409 (already approved)
    - If pending   → allow re-submission (update fields)
    - If rejected  → allow re-submission (new attempt)
    """
    user: BondlyUser = request.user

    serializer = KycSubmitSerializer(data=request.data)
    if not serializer.is_valid():
        return _error('Invalid KYC data.', errors=serializer.errors)

    data = serializer.validated_data

    existing = KycRequest.objects.filter(user=user).first()

    if existing and existing.status == KycRequest.Status.APPROVED:
        return _error(
            'KYC already approved.',
            status_code=status.HTTP_409_CONFLICT,
        )

    if existing:
        # Re-submission — update the record and reset to pending
        for field, val in data.items():
            if field == 'firestore_kyc_id' and not val:
                continue
            setattr(existing, field, val)
        existing.status = KycRequest.Status.PENDING
        existing.rejection_reason = ''
        existing.reviewed_at = None
        existing.save()
        kyc = existing
        created = False
    else:
        kyc = KycRequest.objects.create(user=user, **{k: v for k, v in data.items() if v})
        created = True

    # Sync kycStatus on the BondlyUser record
    user.kyc_status = BondlyUser.KycStatus.PENDING
    user.save(update_fields=['kyc_status'])

    logger.info('KYC submitted: user=%s created=%s', user.firebase_uid, created)
    return _success(
        data=KycRequestSerializer(kyc).data,
        message='KYC submitted. Under review within 24 hours.',
        status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


# ── GET /api/kyc/status/ ─────────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def kyc_status(request):
    """Return the current user's KYC status."""
    user: BondlyUser = request.user
    kyc = KycRequest.objects.filter(user=user).first()

    if not kyc:
        return _success(data={'status': 'none', 'rejection_reason': ''})

    return _success(data={
        'status': kyc.status,
        'rejection_reason': kyc.rejection_reason,
        'submitted_at': kyc.submitted_at.isoformat() if kyc.submitted_at else None,
        'reviewed_at':  kyc.reviewed_at.isoformat()  if kyc.reviewed_at  else None,
    })
