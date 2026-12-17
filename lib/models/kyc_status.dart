// lib/models/kyc_status.dart
//
// Authoritative KYC status snapshot sourced from Django
// (GET /api/kyc/status/). The Firestore `kycStatus` field is legacy and is
// no longer used for verification gating.

class KycStatusSnapshot {
  /// 'none' | 'pending' | 'approved' | 'rejected' (raw value preserved for
  /// any future backend states; only 'approved' ever unlocks withdrawals).
  final String status;
  final String rejectionReason;
  final DateTime? submittedAt;
  final DateTime? reviewedAt;

  const KycStatusSnapshot({
    required this.status,
    this.rejectionReason = '',
    this.submittedAt,
    this.reviewedAt,
  });

  bool get isApproved => status == 'approved';
  bool get isPending => status == 'pending';
  bool get isRejected => status == 'rejected';

  factory KycStatusSnapshot.fromJson(Map<String, dynamic> json) {
    return KycStatusSnapshot(
      status: (json['status'] as String?)?.trim().toLowerCase() ?? 'none',
      rejectionReason: json['rejection_reason'] as String? ?? '',
      submittedAt: DateTime.tryParse(json['submitted_at']?.toString() ?? ''),
      reviewedAt: DateTime.tryParse(json['reviewed_at']?.toString() ?? ''),
    );
  }
}

/// Withdrawal gate. Deliberately fail-closed: an unknown/null KYC status
/// (API failure, still loading) must never unlock withdrawals — only an
/// explicitly fetched 'approved' status plus an active wallet can.
bool canRequestWithdrawal({
  required KycStatusSnapshot? kycStatus,
  required bool walletActive,
}) {
  return kycStatus?.isApproved == true && walletActive;
}
