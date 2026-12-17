// Phase 1C tests: daily reward parsing and UI gating.
//
// The reward rule itself (10 base, +25 every third day, duplicate lock,
// wallet crediting) lives only in Django — these tests pin the response
// contracts the Flutter screens consume and the fail-closed claim gate.

import 'package:flutter_test/flutter_test.dart';

import 'package:bondly/models/daily_reward.dart';
import 'package:bondly/services/api_service.dart';

void main() {
  group('DailyRewardStatus.fromJson (GET /api/users/rewards/daily/status/)', () {
    test('maps the documented payload', () {
      final status = DailyRewardStatus.fromJson({
        'available': true,
        'already_claimed_today': false,
        'streak': 2,
        'today_reward_tokens': 10,
        'base_tokens': 10,
        'bonus_tokens': 0,
        'next_bonus_streak_day': 3,
        'bonus_every_streak_days': 3,
        'last_claim_date': '2026-12-15',
        'wallet': {'status': 'active', 'token_balance': 40},
      });

      expect(status.available, isTrue);
      expect(status.alreadyClaimedToday, isFalse);
      expect(status.streak, 2);
      expect(status.todayRewardTokens, 10);
      expect(status.bonusTokens, 0);
      expect(status.nextBonusStreakDay, 3);
      expect(status.lastClaimDate, '2026-12-15');
      expect(status.walletStatus, 'active');
    });

    test('claimed-today payload parses and keeps streak', () {
      final status = DailyRewardStatus.fromJson({
        'available': false,
        'already_claimed_today': true,
        'streak': 3,
        'today_reward_tokens': 35,
        'base_tokens': 10,
        'bonus_tokens': 25,
        'next_bonus_streak_day': 6,
        'bonus_every_streak_days': 3,
        'last_claim_date': '2026-12-16',
        'wallet': {'status': 'active', 'token_balance': 35},
      });

      expect(status.available, isFalse);
      expect(status.alreadyClaimedToday, isTrue);
      expect(status.streak, 3);
      expect(status.todayRewardTokens, 35);
      expect(status.bonusTokens, 25);
    });

    test('missing wallet block and null balances degrade safely', () {
      final status = DailyRewardStatus.fromJson({
        'available': true,
        'streak': 1,
        'today_reward_tokens': 10,
      });

      expect(status.walletStatus, isNull);
      expect(status.canClaim, isFalse,
          reason: 'unknown wallet status must keep the claim button disabled');
      expect(status.lastClaimDate, isNull);
    });

    test('pending-review wallet disables claiming even when available',
        () {
      final status = DailyRewardStatus.fromJson({
        'available': true,
        'already_claimed_today': false,
        'streak': 1,
        'today_reward_tokens': 10,
        'wallet': {'status': 'pending_review', 'token_balance': null},
      });

      expect(status.canClaim, isFalse);
    });
  });

  group('canClaim gate', () {
    test('available reward + active wallet enables claim', () {
      final status = DailyRewardStatus.fromJson({
        'available': true,
        'wallet': {'status': 'active', 'token_balance': 0},
      });
      expect(status.canClaim, isTrue);
    });

    test('unavailable reward never claims', () {
      final status = DailyRewardStatus.fromJson({
        'available': false,
        'already_claimed_today': true,
        'wallet': {'status': 'active', 'token_balance': 10},
      });
      expect(status.canClaim, isFalse);
    });
  });

  group('DailyRewardClaimResult.fromJson (POST claim payload)', () {
    test('maps a successful claim including wallet echo', () {
      final result = DailyRewardClaimResult.fromJson({
        'already_claimed': false,
        'tokens_awarded': 35,
        'streak': 3,
        'base_tokens': 10,
        'bonus_tokens': 25,
        'wallet': {'status': 'active', 'token_balance': 45},
      });

      expect(result.alreadyClaimed, isFalse);
      expect(result.tokensAwarded, 35);
      expect(result.streak, 3);
      expect(result.bonusTokens, 25);
      expect(result.walletStatus, 'active');
      expect(result.walletTokenBalance, 45);
    });

    test('maps an already-claimed response with hidden balance', () {
      final result = DailyRewardClaimResult.fromJson({
        'already_claimed': true,
        'tokens_awarded': 10,
        'streak': 1,
        'base_tokens': 10,
        'bonus_tokens': 0,
        'wallet': {'status': 'pending_review', 'token_balance': null},
      });

      expect(result.alreadyClaimed, isTrue);
      expect(result.walletTokenBalance, isNull);
    });

    test('empty payload fails closed to already-claimed', () {
      final result = DailyRewardClaimResult.fromJson({});
      expect(result.alreadyClaimed, isTrue);
      expect(result.tokensAwarded, 0);
    });
  });

  group('ApiService contract pins', () {
    test('claim and status endpoints are wired with fixed signatures', () {
      final Future<Map<String, dynamic>> Function() claim =
          ApiService.instance.claimDailyReward;
      final Future<Map<String, dynamic>> Function() status =
          ApiService.instance.getDailyRewardStatus;

      expect(claim, isNotNull);
      expect(status, isNotNull);
    });
  });
}
