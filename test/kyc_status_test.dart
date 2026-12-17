// Phase 1B tests: KYC status is sourced from Django and gating is fail-closed.
//
// Covers:
//   - Parsing of the exact GET /api/kyc/status/ response payload
//     (status / rejection_reason / submitted_at / reviewed_at).
//   - Approved status unlocks the withdrawal path; pending/rejected/none and
//     unknown statuses never do.
//   - API failure (null snapshot) does not accidentally treat the user as
//     approved, even with an active wallet.
//   - VerificationService exposes the typed fetch used by the screens
//     (compile-time contract pin).

import 'package:flutter_test/flutter_test.dart';

import 'package:bondly/models/kyc_status.dart';
import 'package:bondly/models/wallet_model.dart';
import 'package:bondly/services/verification_service.dart';

KycStatusSnapshot parseStatus(Map<String, dynamic> data) =>
    KycStatusSnapshot.fromJson(data);

void main() {
  group('KycStatusSnapshot.fromJson (GET /api/kyc/status/ payload)', () {
    test('maps the documented response fields', () {
      final snapshot = parseStatus({
        'status': 'pending',
        'rejection_reason': '',
        'submitted_at': '2026-12-16T10:00:00+05:30',
        'reviewed_at': null,
      });

      expect(snapshot.status, 'pending');
      expect(snapshot.isPending, isTrue);
      expect(snapshot.isApproved, isFalse);
      expect(snapshot.rejectionReason, '');
      expect(snapshot.submittedAt, isNotNull);
      expect(snapshot.reviewedAt, isNull);
    });

    test('approved maps to approved', () {
      final snapshot = parseStatus({
        'status': 'approved',
        'rejection_reason': '',
        'submitted_at': null,
        'reviewed_at': '2026-12-16T12:30:00+05:30',
      });
      expect(snapshot.isApproved, isTrue);
      expect(snapshot.reviewedAt, isNotNull);
    });

    test('rejected maps to rejected and keeps the reason', () {
      final snapshot = parseStatus({
        'status': 'rejected',
        'rejection_reason': 'PAN mismatch',
        'submitted_at': null,
        'reviewed_at': null,
      });
      expect(snapshot.isRejected, isTrue);
      expect(snapshot.isApproved, isFalse);
      expect(snapshot.rejectionReason, 'PAN mismatch');
    });

    test('none and missing fields default safely', () {
      final snapshot = parseStatus({'status': 'none'});
      expect(snapshot.status, 'none');
      expect(snapshot.isApproved, isFalse);
      expect(snapshot.rejectionReason, '');
    });

    test('normalizes casing/whitespace and keeps unknown statuses locked',
        () {
      final snapshot = parseStatus({
        'status': '  APPROVED  ',
        'rejection_reason': null,
      });
      expect(snapshot.isApproved, isTrue);

      final unknown = parseStatus({'status': 'super-verified'});
      expect(unknown.isApproved, isFalse,
          reason: 'unknown backend states must not unlock withdrawals');
    });

    test('null/absent status is treated as unknown, never approved', () {
      final snapshot = parseStatus({});
      expect(snapshot.isApproved, isFalse);
    });
  });

  group('withdrawal gate (canRequestWithdrawal)', () {
    test('approved KYC + active wallet unlocks', () {
      final kyc = parseStatus({'status': 'approved'});
      const wallet = WalletSnapshot(
        status: 'active',
        tokenBalance: 10,
        earningBalance: 5000,
        totalWithdrawnTokens: 0,
        currencyPerToken: 0.5,
      );
      expect(
        canRequestWithdrawal(kycStatus: kyc, walletActive: wallet.isActive),
        isTrue,
      );
    });

    test('pending, rejected and none never unlock even with active wallet',
        () {
      for (final status in ['pending', 'rejected', 'none']) {
        final kyc = parseStatus({'status': status});
        expect(
          canRequestWithdrawal(kycStatus: kyc, walletActive: true),
          isFalse,
          reason: 'status "$status" must not allow withdrawals',
        );
      }
    });

    test('API failure (null KYC snapshot) fails closed', () {
      expect(
        canRequestWithdrawal(kycStatus: null, walletActive: true),
        isFalse,
        reason: 'network/API failure must not be treated as approved',
      );
    });

    test('approved KYC with locked wallet does not unlock', () {
      final kyc = parseStatus({'status': 'approved'});
      expect(
        canRequestWithdrawal(kycStatus: kyc, walletActive: false),
        isFalse,
      );
    });
  });

  group('VerificationService contract pin', () {
    test('exposes the typed fetchKycStatus used by screens', () {
      final Future<KycStatusSnapshot> Function() method =
          VerificationService.instance.fetchKycStatus;
      expect(method, isNotNull);
    });
  });
}
