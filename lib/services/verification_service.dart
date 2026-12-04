// lib/services/verification_service.dart
//
// KYC / identity verification service.
// Delegates to Django backend (Firebase-authenticated).
// The old version pointed at a dead localhost:5000 — now uses ApiService.

import 'api_service.dart';

class VerificationService {
  VerificationService._();
  static final VerificationService instance = VerificationService._();

  final ApiService _api = ApiService.instance;

  // ── KYC Status ──────────────────────────────────────────────────────

  /// Returns the current user's KYC status from Django.
  /// Response shape: {status: 'none'|'pending'|'approved'|'rejected', ...}
  Future<Map<String, dynamic>> getKycStatus() async {
    final response = await _api.getKycStatus();
    return response['data'] as Map<String, dynamic>;
  }

  // ── Submit KYC ──────────────────────────────────────────────────────

  /// Submits the KYC data to Django after Flutter writes to Firestore.
  /// [kycData] should contain the masked fields already validated by
  /// SpeakerKycScreen (aadhar_last4, pan_number, bank details, etc.)
  Future<Map<String, dynamic>> submitKyc(Map<String, dynamic> kycData) async {
    final response = await _api.submitKyc(kycData);
    return response['data'] as Map<String, dynamic>;
  }

  // ── Agora Token (Calls) ──────────────────────────────────────────────

  /// Request an Agora RTC token for a call session.
  /// Django generates it server-side — the Agora certificate never
  /// touches Flutter.
  ///
  /// Returns: {channel_name, token, agora_uid, session_id, expires_in}
  Future<Map<String, dynamic>> getAgoraToken({
    String? calleeUid,
    String callType = 'audio',
  }) async {
    final response = await _api.getAgoraToken(
      calleeUid: calleeUid,
      callType: callType,
    );
    return response['data'] as Map<String, dynamic>;
  }
}
