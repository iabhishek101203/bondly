"""
KYC models.

Architecture note:
  Flutter submits KYC details directly to Firestore (kyc_requests collection).
  Django maintains a server-side mirror for:
    - Admin review workflow (approve / reject via Django admin)
    - Writing back kycStatus to Firestore after admin action
    - Audit trail independent of Firestore

  Sensitive identity data (Aadhar, PAN, bank account) is stored here
  only as masked/partial values, matching what Flutter already sends to Firestore.
  Never store full Aadhar or full bank account numbers in plain text.
"""

from django.db import models
from apps.users.models import BondlyUser


class KycRequest(models.Model):

    class Status(models.TextChoices):
        PENDING  = 'pending',  'Pending Review'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    user = models.OneToOneField(
        BondlyUser,
        on_delete=models.CASCADE,
        related_name='kyc_request',
    )

    # Identity — store masked / last-4 only (never full numbers)
    aadhar_last4 = models.CharField(max_length=4, blank=True, default='')
    pan_number   = models.CharField(max_length=10, blank=True, default='')  # PAN is non-sensitive (public ID)
    phone        = models.CharField(max_length=20, blank=True, default='')

    # Bank — store masked
    account_holder_name = models.CharField(max_length=120, blank=True, default='')
    bank_name        = models.CharField(max_length=100, blank=True, default='')
    bank_account_last4 = models.CharField(max_length=4,  blank=True, default='')
    ifsc_code        = models.CharField(max_length=11,  blank=True, default='')
    upi_id           = models.CharField(max_length=50,  blank=True, default='')

    # Firestore document ID for cross-reference
    firestore_kyc_id = models.CharField(max_length=128, blank=True, default='')

    status           = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    rejection_reason = models.TextField(blank=True, default='')

    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_at  = models.DateTimeField(null=True, blank=True)
    reviewed_by  = models.CharField(max_length=100, blank=True, default='')  # admin username

    class Meta:
        db_table   = 'kyc_requests'
        verbose_name = 'KYC Request'
        ordering   = ['-submitted_at']

    def __str__(self):
        return f'KYC {self.user} [{self.status}]'
