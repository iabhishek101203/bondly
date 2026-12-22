import 'package:flutter/material.dart';

import '../../models/user_model.dart';
import '../../models/wallet_model.dart';
import '../../services/api_service.dart';

class SpeakerEarningsScreen extends StatefulWidget {
  final UserModel currentUser;
  final WalletSnapshot? wallet;
  final bool isLoading;
  final String? errorMessage;
  final Future<void> Function() onRefresh;

  const SpeakerEarningsScreen({
    super.key,
    required this.currentUser,
    required this.wallet,
    required this.isLoading,
    required this.errorMessage,
    required this.onRefresh,
  });

  @override
  State<SpeakerEarningsScreen> createState() => _SpeakerEarningsScreenState();
}

class _SpeakerEarningsScreenState extends State<SpeakerEarningsScreen> {
  late Future<List<WalletTransaction>> _transactionsFuture;
  late Future<Map<String, dynamic>> _withdrawalsFuture;

  @override
  void initState() {
    super.initState();
    _loadHistory();
  }

  void _loadHistory() {
    _transactionsFuture = ApiService.instance.getWalletTransactions();
    _withdrawalsFuture = ApiService.instance.getWithdrawalHistory();
  }

  Future<void> _refresh() async {
    await widget.onRefresh();
    if (mounted) setState(_loadHistory);
  }

  @override
  Widget build(BuildContext context) {
    final wallet = widget.wallet;
    final balance = wallet?.earningBalance;
    final active = wallet?.isActive == true;

    return Scaffold(
      backgroundColor: const Color(0xFF0F0F1A),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: _refresh,
          child: ListView(
            padding: const EdgeInsets.all(20),
            children: [
              Row(
                children: [
                  const Expanded(
                    child: Text(
                      'My Earnings 💰',
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 24,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                  IconButton(
                    onPressed: _refresh,
                    icon: const Icon(Icons.refresh, color: Colors.white70),
                  ),
                ],
              ),
              const SizedBox(height: 20),
              _buildBalanceCard(wallet, active, balance),
              const SizedBox(height: 24),
              _buildHowEarningsWork(),
              const SizedBox(height: 24),
              const Text(
                'Wallet Transactions',
                style: TextStyle(
                  color: Colors.white,
                  fontSize: 16,
                  fontWeight: FontWeight.bold,
                ),
              ),
              const SizedBox(height: 12),
              _buildTransactions(),
              const SizedBox(height: 24),
              const Text(
                'Withdrawal History',
                style: TextStyle(
                  color: Colors.white,
                  fontSize: 16,
                  fontWeight: FontWeight.bold,
                ),
              ),
              const SizedBox(height: 12),
              _buildWithdrawals(),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildBalanceCard(
    WalletSnapshot? wallet,
    bool active,
    int? balance,
  ) {
    final message = widget.isLoading
        ? 'Loading wallet...'
        : widget.errorMessage != null
            ? 'Wallet unavailable'
            : active
                ? wallet!.formatInr(balance ?? 0)
                : 'Pending opening-balance review';

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(24),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [Color(0xFF7E57C2), Color(0xFFE94057)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Column(
        children: [
          const Text(
            'Available Balance',
            style: TextStyle(color: Colors.white70, fontSize: 13),
          ),
          const SizedBox(height: 8),
          Text(
            message,
            textAlign: TextAlign.center,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 30,
              fontWeight: FontWeight.bold,
            ),
          ),
          if (active) ...[
            Text(
              '${balance ?? 0} tokens × ₹${wallet!.currencyPerToken.toStringAsFixed(2)}',
              style: const TextStyle(color: Colors.white60, fontSize: 13),
            ),
            const SizedBox(height: 16),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.15),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Text(
                'Total Withdrawn: ${wallet.formatInr(wallet.totalWithdrawnTokens ?? 0)}',
                style: const TextStyle(color: Colors.white, fontSize: 12),
              ),
            ),
          ],
          if (widget.errorMessage != null) ...[
            const SizedBox(height: 12),
            Text(
              widget.errorMessage!,
              style: const TextStyle(color: Colors.white70, fontSize: 12),
              textAlign: TextAlign.center,
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildHowEarningsWork() {
    final sharePct =
        widget.wallet?.speakerSharePercent ?? WalletSnapshot.defaultSpeakerSharePercent;
    final platformPct = 100 - sharePct;
    final rate = (widget.wallet?.currencyPerToken ?? WalletSnapshot.defaultCurrencyPerToken)
        .toStringAsFixed(2);
    final minWithdraw = widget.wallet?.minimumWithdrawalInrLabel ?? '₹500.00';
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.white12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'How Earnings Work 📊',
            style: TextStyle(
              color: Colors.white,
              fontWeight: FontWeight.bold,
              fontSize: 15,
            ),
          ),
          const SizedBox(height: 12),
          ...[
            '🎁  Listener sends a gift',
            '💰  You earn $sharePct% of its token value',
            '🏦  Bondly retains the remaining $platformPct%',
            '💵  1 token = ₹$rate',
            '📤  Minimum withdrawal: $minWithdraw',
          ].map(
            (line) => Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(
                line,
                style: const TextStyle(color: Colors.white70, fontSize: 13),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildTransactions() {
    return FutureBuilder<List<WalletTransaction>>(
      future: _transactionsFuture,
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snapshot.hasError) {
          return _historyError(snapshot.error.toString(), _refresh);
        }
        final transactions = snapshot.data ?? const [];
        if (transactions.isEmpty) return _emptyHistory('No wallet transactions yet.');
        return Column(
          children: transactions.map(_transactionTile).toList(),
        );
      },
    );
  }

  Widget _transactionTile(WalletTransaction transaction) {
    final giftName = transaction.metadata['gift_name'] as String?;
    final title = giftName ?? transaction.kind.replaceAll('_', ' ');
    final amount = transaction.earningDelta != 0
        ? transaction.earningDelta
        : transaction.tokenDelta;
    final sign = amount > 0 ? '+' : '';
    final createdAt = DateTime.tryParse(transaction.createdAt)?.toLocal();

    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.06),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.white12),
      ),
      child: Row(
        children: [
          const Icon(Icons.receipt_long, color: Colors.white60),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: const TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                Text(
                  createdAt == null ? '' : createdAt.toString().split('.').first,
                  style: const TextStyle(color: Colors.white54, fontSize: 11),
                ),
              ],
            ),
          ),
          Text(
            '$sign$amount',
            style: TextStyle(
              color: amount >= 0 ? Colors.greenAccent : Colors.orangeAccent,
              fontWeight: FontWeight.bold,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildWithdrawals() {
    return FutureBuilder<Map<String, dynamic>>(
      future: _withdrawalsFuture,
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snapshot.hasError) {
          return _historyError(snapshot.error.toString(), _refresh);
        }
        final response = snapshot.data;
        final withdrawals = response?['data'] as List<dynamic>? ?? const [];
        if (withdrawals.isEmpty) return _emptyHistory('No withdrawals yet.');
        return Column(
          children: withdrawals
              .map((item) => _withdrawalTile(
                    Map<String, dynamic>.from(item as Map),
                  ))
              .toList(),
        );
      },
    );
  }

  Widget _withdrawalTile(Map<String, dynamic> withdrawal) {
    final status = withdrawal['status'] as String? ?? 'pending';
    final amount = (withdrawal['inr_amount'] as num?)?.toDouble() ?? 0;
    final tokens = (withdrawal['token_amount'] as num?)?.toInt() ?? 0;
    final color = switch (status) {
      'completed' => Colors.green,
      'failed' || 'cancelled' => Colors.red,
      _ => Colors.orange,
    };

    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.06),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: Colors.white12),
      ),
      child: Row(
        children: [
          Icon(
            status == 'completed' ? Icons.check_circle : Icons.hourglass_top,
            color: color,
            size: 20,
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '₹${amount.toStringAsFixed(0)}',
                  style: const TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.bold,
                    fontSize: 15,
                  ),
                ),
                Text(
                  '$tokens tokens',
                  style: const TextStyle(color: Colors.white54, fontSize: 12),
                ),
              ],
            ),
          ),
          Text(
            status.toUpperCase(),
            style: TextStyle(color: color, fontSize: 11, fontWeight: FontWeight.bold),
          ),
        ],
      ),
    );
  }

  Widget _historyError(String message, VoidCallback retry) {
    return Column(
      children: [
        Text(message, style: const TextStyle(color: Colors.redAccent)),
        TextButton(onPressed: retry, child: const Text('Retry')),
      ],
    );
  }

  Widget _emptyHistory(String message) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.04),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Center(
        child: Text(
          message,
          style: const TextStyle(color: Colors.white54, fontSize: 14),
        ),
      ),
    );
  }
}
