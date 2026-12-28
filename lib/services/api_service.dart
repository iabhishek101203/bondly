// lib/services/api_service.dart
//
// Single HTTP client for all Django backend calls.
// Every request automatically attaches the Firebase ID token.
// Never hardcodes secrets — base URL is configured via a constant.

import 'dart:convert';
import 'dart:async';
import 'dart:math';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import '../models/wallet_model.dart';

// ── Base URL ─────────────────────────────────────────────────────────
// Must be set at build time via --dart-define=BONDLY_API_URL=...
// For Flutter Web running locally, use http://localhost:8000
// For Android emulator, use http://10.0.2.2:8000
// For physical device with ADB reverse, use http://127.0.0.1:8000
// For physical device on same network, use http://<host-ip>:8000
// For production, use https://YOUR_DOMAIN
const String _kBaseUrl = String.fromEnvironment(
  'BONDLY_API_URL',
  defaultValue: '',
);

/// Validates that API URL is configured and not a placeholder.
/// Throws [StateError] if URL is missing or invalid.
String get _validatedBaseUrl {
  if (_kBaseUrl.isEmpty) {
    throw StateError(
      'BONDLY_API_URL must be set at build time. '
      'Example: flutter run --dart-define=BONDLY_API_URL=http://10.0.2.2:8000'
    );
  }
  // Allow localhost/127.0.0.1 in debug mode only
  if (kDebugMode) {
    return _kBaseUrl;
  }
  // In release mode, require HTTPS
  if (!_kBaseUrl.startsWith('https://')) {
    throw StateError(
      'BONDLY_API_URL must use HTTPS in release builds. '
      'Current value: $_kBaseUrl'
    );
  }
  return _kBaseUrl;
}

/// Builds the JSON body for POST /api/payments/create-order/.
///
/// Contract (matches apps/payments/serializers.py::CreateOrderSerializer):
/// only `package_id` and `idempotency_key` are sent. The server prices the
/// order and token credit exclusively from its own catalog
/// (apps/payments/catalog.py) — Flutter must never send amounts or token
/// counts for a purchase.
Map<String, dynamic> buildCreateOrderRequestBody({
  required String packageId,
  required String idempotencyKey,
}) {
  return {
    'package_id': packageId,
    'idempotency_key': idempotencyKey,
  };
}

class ApiException implements Exception {
  final int statusCode;
  final String message;
  final Map<String, dynamic> errors;

  const ApiException({
    required this.statusCode,
    required this.message,
    this.errors = const {},
  });

  @override
  String toString() => 'ApiException($statusCode): $message';
}

class ApiService {
  ApiService._();
  static final ApiService instance = ApiService._();

  final http.Client _http = http.Client();

  static String newIdempotencyKey() {
    final random = Random.secure();
    return List.generate(16, (_) => random.nextInt(256))
        .map((byte) => byte.toRadixString(16).padLeft(2, '0'))
        .join();
  }

  // ── Firebase Token ──────────────────────────────────────────────────

  /// Returns the current user's Firebase ID token.
  /// Throws [ApiException] if no user is signed in.
  Future<String> _getIdToken({bool forceRefresh = false}) async {
    final user = FirebaseAuth.instance.currentUser;
    if (user == null) {
      throw const ApiException(statusCode: 401, message: 'Not signed in.');
    }
    final token = await user.getIdToken(forceRefresh);
    return token ?? (throw const ApiException(statusCode: 401, message: 'Could not get ID token.'));
  }

  // ── Core Request ────────────────────────────────────────────────────

  Future<Map<String, dynamic>> _request(
    String method,
    String path, {
    Map<String, dynamic>? body,
    bool requiresAuth = true,
  }) async {
    final uri = Uri.parse('$_validatedBaseUrl$path');
    final headers = <String, String>{
      'Content-Type': 'application/json',
      'Accept': 'application/json',
    };

    if (requiresAuth) {
      final token = await _getIdToken();
      headers['Authorization'] = 'Bearer $token';
    }

    http.Response response;
    var retriedAfterUnauthorized = false;
    while (true) {
      try {
        switch (method.toUpperCase()) {
          case 'GET':
            response = await _http.get(uri, headers: headers)
                .timeout(const Duration(seconds: 30));
          case 'POST':
            response = await _http.post(
              uri,
              headers: headers,
              body: body != null ? jsonEncode(body) : null,
            ).timeout(const Duration(seconds: 30));
          case 'PUT':
            response = await _http.put(
              uri,
              headers: headers,
              body: body != null ? jsonEncode(body) : null,
            ).timeout(const Duration(seconds: 30));
          case 'PATCH':
            response = await _http.patch(
              uri,
              headers: headers,
              body: body != null ? jsonEncode(body) : null,
            ).timeout(const Duration(seconds: 30));
          case 'DELETE':
            response = await _http.delete(uri, headers: headers)
                .timeout(const Duration(seconds: 30));
          default:
            throw ApiException(statusCode: 0, message: 'Unknown method: $method');
        }
      } on TimeoutException {
        throw const ApiException(
          statusCode: 408,
          message: 'Request timed out. Please try again.',
        );
      } catch (e) {
        if (e is ApiException) rethrow;
        debugPrint('[ApiService] Network error: $e');
        throw ApiException(statusCode: 0, message: 'Network error: $e');
      }

      if (
        requiresAuth &&
        response.statusCode == 401 &&
        !retriedAfterUnauthorized
      ) {
        retriedAfterUnauthorized = true;
        final refreshedToken = await _getIdToken(forceRefresh: true);
        headers['Authorization'] = 'Bearer $refreshedToken';
        continue;
      }
      break;
    }

    return _handleResponse(response);
  }

  Map<String, dynamic> _handleResponse(http.Response response) {
    Map<String, dynamic> json;
    try {
      json = jsonDecode(response.body) as Map<String, dynamic>;
    } catch (_) {
      json = {'success': false, 'message': response.body};
    }

    if (response.statusCode >= 200 && response.statusCode < 300) {
      return json;
    }

    final message = json['message'] as String? ?? 'Request failed.';
    final errors  = json['errors']  as Map<String, dynamic>? ?? {};

    switch (response.statusCode) {
      case 400: throw ApiException(statusCode: 400, message: message, errors: errors);
      case 408: throw ApiException(statusCode: 408, message: 'Request timed out. Please try again.');
      case 401: throw ApiException(statusCode: 401, message: 'Unauthorised. Please sign in again.');
      case 403: throw ApiException(statusCode: 403, message: message.isNotEmpty ? message : 'Forbidden.');
      case 404: throw ApiException(statusCode: 404, message: message.isNotEmpty ? message : 'Not found.');
      case 409: throw ApiException(statusCode: 409, message: message);
      case 500:
      case 502:
      case 503: throw ApiException(statusCode: response.statusCode, message: 'Server error. Please try again.');
      default:  throw ApiException(statusCode: response.statusCode, message: message);
    }
  }

  // ── Users ────────────────────────────────────────────────────────────

  /// GET /api/users/me/
  Future<Map<String, dynamic>> getMe() => _request('GET', '/api/users/me/');

  /// PUT /api/users/me/
  Future<Map<String, dynamic>> updateMe(Map<String, dynamic> data) =>
      _request('PUT', '/api/users/me/', body: data);

  /// POST /api/users/me/speaker-request/
  Future<Map<String, dynamic>> requestSpeakerAccess() =>
      _request('POST', '/api/users/me/speaker-request/');

  /// GET /api/users/`<uid>`/
  Future<Map<String, dynamic>> getUser(String firebaseUid) =>
      _request('GET', '/api/users/$firebaseUid/');

  // ── Daily Rewards ────────────────────────────────────────────────────

  /// POST /api/users/rewards/daily/claim/
  /// Returns: {already_claimed, tokens_awarded, streak, bonus_tokens}
  Future<Map<String, dynamic>> claimDailyReward() =>
      _request('POST', '/api/users/rewards/daily/claim/');

  /// GET /api/users/rewards/daily/status/
  /// Read-only: availability, streak, today's reward and wallet snapshot.
  Future<Map<String, dynamic>> getDailyRewardStatus() =>
      _request('GET', '/api/users/rewards/daily/status/');

  // ── Wallet ──────────────────────────────────────────────────────────

  Future<WalletSnapshot> getWallet() async {
    final response = await _request('GET', '/api/wallet/');
    return WalletSnapshot.fromJson(
      Map<String, dynamic>.from(response['data'] as Map),
    );
  }

  Future<Map<String, dynamic>> initializeWallet() =>
      _request('POST', '/api/wallet/initialize/');

  Future<List<WalletTransaction>> getWalletTransactions() async {
    final response = await _request('GET', '/api/wallet/transactions/');
    final items = response['data'] as List<dynamic>? ?? const [];
    return items
        .map((item) => WalletTransaction.fromJson(
              Map<String, dynamic>.from(item as Map),
            ))
        .toList();
  }

  Future<Map<String, dynamic>> sendGift({
    required String speakerUid,
    required String roomId,
    required String giftId,
    required String idempotencyKey,
  }) =>
      _request('POST', '/api/wallet/gifts/', body: {
        'speaker_uid': speakerUid,
        'room_id': roomId,
        'gift_id': giftId,
        'idempotency_key': idempotencyKey,
      });

  // ── Rooms ────────────────────────────────────────────────────────────

  /// GET /api/rooms/
  Future<Map<String, dynamic>> getLiveRooms() => _request('GET', '/api/rooms/');

  /// POST /api/rooms/
  Future<Map<String, dynamic>> createRoom({
    required String title,
    required String category,
    String firestoreId = '',
  }) =>
      _request('POST', '/api/rooms/', body: {
        'title': title,
        'category': category,
        'firestore_id': firestoreId,
      });

  /// POST /api/rooms/`<id>`/end/
  Future<Map<String, dynamic>> endRoom(
    int sessionId, {
    int peakParticipants = 0,
    int totalGiftsTokens = 0,
    int speakerEarnedTokens = 0,
  }) =>
      _request('POST', '/api/rooms/$sessionId/end/', body: {
        'peak_participants': peakParticipants,
        'total_gifts_tokens': totalGiftsTokens,
        'speaker_earned_tokens': speakerEarnedTokens,
      });

  // ── Calls / Agora ────────────────────────────────────────────────────

  /// POST /api/calls/agora-token/
  /// Returns: {channel_name, token, agora_uid, session_id, expires_in}
  Future<Map<String, dynamic>> getAgoraToken({
    String? calleeUid,
    String callType = 'audio',
    String? channelName,
  }) =>
      _request('POST', '/api/calls/agora-token/', body: {
        if (calleeUid != null) 'callee_uid': calleeUid,
        'call_type': callType,
        if (channelName != null) 'channel_name': channelName,
      });

  /// POST join endpoint for the call session ID.
  Future<Map<String, dynamic>> joinCall(int sessionId) =>
      _request('POST', '/api/calls/$sessionId/join/');

  /// POST connect status endpoint for the call session ID.
  /// Compatibility status endpoint; does not create connection evidence.
  Future<Map<String, dynamic>> connectCall(int sessionId) =>
      _request('POST', '/api/calls/$sessionId/connect/');

  /// POST /api/calls/`<id>`/end/
  Future<Map<String, dynamic>> endCall(
    int sessionId, {
    String reason = 'completed',
    String firestoreCallId = '',
  }) =>
      _request('POST', '/api/calls/$sessionId/end/', body: {
        'reason': reason,
        if (firestoreCallId.isNotEmpty)
          'firestore_call_id': firestoreCallId,
      });

  /// GET /api/calls/recent/
  Future<Map<String, dynamic>> getRecentCalls() =>
      _request('GET', '/api/calls/recent/');

  // ── KYC ──────────────────────────────────────────────────────────────

  /// POST /api/kyc/submit/
  Future<Map<String, dynamic>> submitKyc(Map<String, dynamic> kycData) =>
      _request('POST', '/api/kyc/submit/', body: kycData);

  /// GET /api/kyc/status/
  Future<Map<String, dynamic>> getKycStatus() =>
      _request('GET', '/api/kyc/status/');

  // ── Payments ─────────────────────────────────────────────────────────

  /// POST /api/payments/create-order/
  /// Body: {package_id, idempotency_key} — server prices the order and the
  /// token credit from apps/payments/catalog.py; no amounts are sent.
  /// Returns: {order_id, amount, currency, key_id, payment_id}
  Future<Map<String, dynamic>> createPaymentOrder({
    required String packageId,
    required String idempotencyKey,
  }) =>
      _request('POST', '/api/payments/create-order/', body:
          buildCreateOrderRequestBody(
        packageId: packageId,
        idempotencyKey: idempotencyKey,
      ));

  /// POST /api/payments/verify/
  Future<Map<String, dynamic>> verifyPayment({
    required String razorpayOrderId,
    required String razorpayPaymentId,
    required String razorpaySignature,
  }) =>
      _request('POST', '/api/payments/verify/', body: {
        'razorpay_order_id': razorpayOrderId,
        'razorpay_payment_id': razorpayPaymentId,
        'razorpay_signature': razorpaySignature,
      });

  Future<Map<String, dynamic>> cancelPayment({
    required String razorpayOrderId,
  }) =>
      _request('POST', '/api/payments/cancel/', body: {
        'razorpay_order_id': razorpayOrderId,
      });

  /// GET /api/payments/history/
  Future<Map<String, dynamic>> getPaymentHistory() =>
      _request('GET', '/api/payments/history/');

  // ── Withdrawals ──────────────────────────────────────────────────────

  /// POST /api/withdrawals/request/
  Future<Map<String, dynamic>> requestWithdrawal({
    required int tokenAmount,
    required String idempotencyKey,
  }) =>
      _request('POST', '/api/withdrawals/request/', body: {
        'token_amount': tokenAmount,
        'idempotency_key': idempotencyKey,
      });

  /// GET /api/withdrawals/history/
  Future<Map<String, dynamic>> getWithdrawalHistory() =>
      _request('GET', '/api/withdrawals/history/');
}
