class WalletSnapshot {
  static const double defaultCurrencyPerToken = 0.50;
  static const int defaultMinimumWithdrawalTokens = 1000;
  static const int defaultSpeakerSharePercent = 50;

  final String status;
  final int? tokenBalance;
  final int? earningBalance;
  final int? totalWithdrawnTokens;
  final double currencyPerToken;
  final int minimumWithdrawalTokens;
  final int speakerSharePercent;

  const WalletSnapshot({
    required this.status,
    required this.tokenBalance,
    required this.earningBalance,
    required this.totalWithdrawnTokens,
    required this.currencyPerToken,
    this.minimumWithdrawalTokens = defaultMinimumWithdrawalTokens,
    this.speakerSharePercent = defaultSpeakerSharePercent,
  });

  bool get isActive => status == 'active';

  double tokensToInr(int tokens) => tokens * currencyPerToken;

  String formatInr(int tokens) => '₹${tokensToInr(tokens).toStringAsFixed(2)}';

  String get minimumWithdrawalInrLabel => formatInr(minimumWithdrawalTokens);

  factory WalletSnapshot.fromJson(Map<String, dynamic> json) {
    return WalletSnapshot(
      status: json['status'] as String? ?? 'pending_review',
      tokenBalance: (json['token_balance'] as num?)?.toInt(),
      earningBalance: (json['earning_balance'] as num?)?.toInt(),
      totalWithdrawnTokens: (json['total_withdrawn_tokens'] as num?)?.toInt(),
      currencyPerToken:
          double.tryParse(json['currency_per_token']?.toString() ?? '') ??
              defaultCurrencyPerToken,
      minimumWithdrawalTokens:
          (json['minimum_withdrawal_tokens'] as num?)?.toInt() ??
              defaultMinimumWithdrawalTokens,
      speakerSharePercent:
          (json['speaker_share_percent'] as num?)?.toInt() ??
              defaultSpeakerSharePercent,
    );
  }
}

class WalletTransaction {
  final int id;
  final String kind;
  final int tokenDelta;
  final int earningDelta;
  final int withdrawnDelta;
  final int tokenBalanceAfter;
  final int earningBalanceAfter;
  final String createdAt;
  final Map<String, dynamic> metadata;

  const WalletTransaction({
    required this.id,
    required this.kind,
    required this.tokenDelta,
    required this.earningDelta,
    required this.withdrawnDelta,
    required this.tokenBalanceAfter,
    required this.earningBalanceAfter,
    required this.createdAt,
    required this.metadata,
  });

  factory WalletTransaction.fromJson(Map<String, dynamic> json) {
    return WalletTransaction(
      id: (json['id'] as num).toInt(),
      kind: json['kind'] as String? ?? '',
      tokenDelta: (json['token_delta'] as num?)?.toInt() ?? 0,
      earningDelta: (json['earning_delta'] as num?)?.toInt() ?? 0,
      withdrawnDelta: (json['withdrawn_delta'] as num?)?.toInt() ?? 0,
      tokenBalanceAfter: (json['token_balance_after'] as num?)?.toInt() ?? 0,
      earningBalanceAfter: (json['earning_balance_after'] as num?)?.toInt() ?? 0,
      createdAt: json['created_at'] as String? ?? '',
      metadata: Map<String, dynamic>.from(
        json['metadata'] as Map? ?? const {},
      ),
    );
  }
}
