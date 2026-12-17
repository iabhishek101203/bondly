// lib/models/daily_reward.dart
//
// Typed views over the Django daily-reward endpoints. All reward math
// (10 base tokens, +25 bonus every third day, duplicate protection, wallet
// crediting) stays server-side; these models only parse responses.

/// GET /api/users/rewards/daily/status/ → data payload.
class DailyRewardStatus {
  final bool available;
  final bool alreadyClaimedToday;
  final int streak;
  final int todayRewardTokens;
  final int baseTokens;
  final int bonusTokens;
  final int nextBonusStreakDay;
  final int bonusEveryStreakDays;
  final String? lastClaimDate;

  /// Wallet status echoed by the status endpoint ('active' | 'pending_review').
  final String? walletStatus;

  const DailyRewardStatus({
    required this.available,
    this.alreadyClaimedToday = false,
    this.streak = 0,
    this.todayRewardTokens = 0,
    this.baseTokens = 10,
    this.bonusTokens = 0,
    this.nextBonusStreakDay = 3,
    this.bonusEveryStreakDays = 3,
    this.lastClaimDate,
    this.walletStatus,
  });

  /// Fail-closed claim gate for the UI: a reward button is enabled only when
  /// the backend says the reward is available AND the wallet is active.
  /// Unknown/null wallet status (API hiccup, malformed payload) keeps the
  /// button disabled; the claim endpoint re-validates authoritatively anyway.
  bool get canClaim => available && walletStatus == 'active';

  factory DailyRewardStatus.fromJson(Map<String, dynamic> json) {
    final wallet = json['wallet'];
    return DailyRewardStatus(
      available: json['available'] as bool? ?? false,
      alreadyClaimedToday:
          json['already_claimed_today'] as bool? ?? ((json['available'] as bool?) == false),
      streak: (json['streak'] as num?)?.toInt() ?? 0,
      todayRewardTokens: (json['today_reward_tokens'] as num?)?.toInt() ?? 0,
      baseTokens: (json['base_tokens'] as num?)?.toInt() ?? 10,
      bonusTokens: (json['bonus_tokens'] as num?)?.toInt() ?? 0,
      nextBonusStreakDay: (json['next_bonus_streak_day'] as num?)?.toInt() ?? 3,
      bonusEveryStreakDays: (json['bonus_every_streak_days'] as num?)?.toInt() ?? 3,
      lastClaimDate: json['last_claim_date'] as String?,
      walletStatus: wallet is Map ? wallet['status'] as String? : null,
    );
  }
}

/// POST /api/users/rewards/daily/claim/ → data payload.
class DailyRewardClaimResult {
  final bool alreadyClaimed;
  final int tokensAwarded;
  final int streak;
  final int baseTokens;
  final int bonusTokens;

  /// Wallet snapshot echoed by the claim endpoint (token_balance is null
  /// while the wallet is pending review).
  final String? walletStatus;
  final int? walletTokenBalance;

  const DailyRewardClaimResult({
    required this.alreadyClaimed,
    this.tokensAwarded = 0,
    this.streak = 0,
    this.baseTokens = 0,
    this.bonusTokens = 0,
    this.walletStatus,
    this.walletTokenBalance,
  });

  factory DailyRewardClaimResult.fromJson(Map<String, dynamic> json) {
    final wallet = json['wallet'];
    return DailyRewardClaimResult(
      // Fail-closed default: an unreadable claim payload must never be
      // treated as a fresh success (no optimistic credit messaging).
      alreadyClaimed: json['already_claimed'] as bool? ?? true,
      tokensAwarded: (json['tokens_awarded'] as num?)?.toInt() ?? 0,
      streak: (json['streak'] as num?)?.toInt() ?? 0,
      baseTokens: (json['base_tokens'] as num?)?.toInt() ?? 0,
      bonusTokens: (json['bonus_tokens'] as num?)?.toInt() ?? 0,
      walletStatus: wallet is Map ? wallet['status'] as String? : null,
      walletTokenBalance: wallet is Map
          ? (wallet['token_balance'] as num?)?.toInt()
          : null,
    );
  }
}
