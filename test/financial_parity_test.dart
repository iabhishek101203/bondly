import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:bondly/models/gift_model.dart';
import 'package:bondly/models/user_model.dart';
import 'package:bondly/models/wallet_model.dart';

void main() {
  group('Financial consistency and catalog parity', () {
    test('GiftItem.all matches bondly_backend/apps/wallet/catalog.py exactly', () {
      final catalogFile = File('bondly_backend/apps/wallet/catalog.py');
      expect(catalogFile.existsSync(), isTrue);
      final content = catalogFile.readAsStringSync();

      final entryPattern = RegExp(
        r"'([a-z]+)'\s*:\s*\{'name':\s*'([^']+)',\s*'emoji':\s*'[^']+',\s*'tokens':\s*(\d+)\}",
      );
      final backendGifts = <String, Map<String, dynamic>>{};
      for (final match in entryPattern.allMatches(content)) {
        backendGifts[match.group(1)!] = {
          'name': match.group(2)!,
          'tokens': int.parse(match.group(3)!),
        };
      }

      expect(GiftItem.all.length, backendGifts.length);
      for (final gift in GiftItem.all) {
        expect(backendGifts.containsKey(gift.id), isTrue,
            reason: 'Gift ${gift.id} missing from backend catalog');
        expect(gift.name, backendGifts[gift.id]!['name']);
        expect(gift.tokens, backendGifts[gift.id]!['tokens']);
      }
    });

    test('WalletSnapshot formats INR consistently to 2 decimals', () {
      final snapshot = WalletSnapshot.fromJson({
        'status': 'active',
        'token_balance': 50,
        'earning_balance': 1,
        'total_withdrawn_tokens': 1000,
        'currency_per_token': '0.50',
        'minimum_withdrawal_tokens': 1000,
        'speaker_share_percent': 50,
      });

      expect(snapshot.formatInr(1), '₹0.50');
      expect(snapshot.formatInr(1000), '₹500.00');
      expect(snapshot.minimumWithdrawalInrLabel, '₹500.00');
      expect(snapshot.speakerSharePercent, 50);
    });

    test('UserModel never parses or exposes Firestore token/earnings fields', () {
      final user = UserModel.fromMap({
        'name': 'Test',
        'role': 'listener',
        'tokens': 999999,
        'earningTokens': 999999,
        'totalWithdrawn': 999999,
      }, 'uid_1');

      expect(user.toMap().containsKey('tokens'), isFalse);
      expect(user.toMap().containsKey('earningTokens'), isFalse);
      expect(user.toMap().containsKey('totalWithdrawn'), isFalse);
    });
  });
}
