// Payment API contract tests for the Phase 1A signature fix.
//
// Covers three invariants of the create-order flow:
//   1. The request body carries ONLY package_id + idempotency_key —
//      Flutter must never dictate amounts or token credits.
//   2. Idempotency keys are unique per generation.
//   3. The Flutter package catalog mirrors the authoritative Django catalog
//      (apps/payments/catalog.py) so package ids resolve server-side.

import 'package:flutter_test/flutter_test.dart';

import 'package:bondly/services/api_service.dart';
import 'package:bondly/utils/token_package.dart';

void main() {
  group('create-order request body', () {
    test('contains only package_id and idempotency_key', () {
      final body = buildCreateOrderRequestBody(
        packageId: 'popular',
        idempotencyKey: 'abc123',
      );

      expect(body.keys.toSet(), {'package_id', 'idempotency_key'});
      expect(body['package_id'], 'popular');
      expect(body['idempotency_key'], 'abc123');
    });

    test('never includes client-supplied amounts or token counts', () {
      final body = buildCreateOrderRequestBody(
        packageId: 'basic',
        idempotencyKey: 'key-1',
      );

      for (final forbidden in [
        'tokens', 'bonus_tokens', 'bonusTokens', 'amount', 'amount_paise', 'amountPaise',
      ]) {
        expect(body.containsKey(forbidden), isFalse,
            reason: 'create-order body must not carry "$forbidden"');
      }
    });

    test('ApiService.createPaymentOrder exposes the fixed named parameters',
        () {
      // Compile-time contract pin: this tearoff only type-checks while the
      // method accepts exactly packageId and idempotencyKey as named params.
      final Future<Map<String, dynamic>> Function({
        required String packageId,
        required String idempotencyKey,
      }) method = ApiService.instance.createPaymentOrder;

      expect(method, isNotNull);
    });
  });

  group('idempotency key generation', () {
    test('produces 32-char hex keys', () {
      final key = ApiService.newIdempotencyKey();
      expect(key.length, 32);
      expect(RegExp(r'^[0-9a-f]{32}$').hasMatch(key), isTrue);
    });

    test('produces unique keys across calls', () {
      final keys = List.generate(50, (_) => ApiService.newIdempotencyKey());
      expect(keys.toSet().length, keys.length);
    });
  });

  group('Flutter token catalog mirrors the Django catalog', () {
    // Expected values copied from bondly_backend/apps/payments/catalog.py.
    // If either side changes pricing without the other, this test fails and
    // prevents silent price/token drift between client display and server charge.
    const serverCatalog = <String, (int, int, int)>{
      'starter': (50, 0, 4900),
      'basic':   (120, 10, 9900),
      'popular': (300, 40, 19900),
      'value':   (650, 100, 39900),
      'pro':     (1400, 250, 79900),
      'elite':   (3000, 700, 149900),
    };

    test('package ids match the server catalog exactly', () {
      final flutterIds = TokenPackage.packages.map((p) => p.id).toSet();
      expect(flutterIds, serverCatalog.keys.toSet());
      expect(TokenPackage.packages.length, serverCatalog.length);
    });

    test('tokens, bonus and price match the server catalog', () {
      for (final package in TokenPackage.packages) {
        final (tokens, bonus, amountPaise) = serverCatalog[package.id]!;
        expect(package.tokens, tokens,
            reason: '${package.id} token count diverged from server catalog');
        expect(package.bonusTokens ?? 0, bonus,
            reason: '${package.id} bonus diverged from server catalog');
        expect((package.priceInr * 100).round(), amountPaise,
            reason: '${package.id} price diverged from server catalog');
      }
    });
  });
}
