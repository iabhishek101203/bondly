// lib/screens/listener/listener_profile_screen.dart

import 'package:flutter/material.dart';
import '../../utils/colors.dart';
import '../../utils/avatar_utils.dart';
import '../../models/user_model.dart';
import '../../models/wallet_model.dart';
import '../../models/daily_reward.dart';
import '../../services/api_service.dart';
import '../../services/firestore_service.dart';
import '../add_tokens.dart';
import '../landing_screen.dart';

class ListenerProfileScreen extends StatefulWidget {
  final UserModel currentUser;
  const ListenerProfileScreen({super.key, required this.currentUser});

  @override
  State<ListenerProfileScreen> createState() => _ListenerProfileScreenState();
}

class _ListenerProfileScreenState extends State<ListenerProfileScreen> {
  late Future<WalletSnapshot> _walletFuture;
  // Streak comes from Django (GET /api/users/rewards/daily/status/), not the
  // legacy Firestore UserModel.streak field.
  late Future<DailyRewardStatus?> _rewardStatusFuture;

  @override
  void initState() {
    super.initState();
    _walletFuture = ApiService.instance.getWallet();
    _rewardStatusFuture = _loadRewardStatus();
  }

  Future<DailyRewardStatus?> _loadRewardStatus() async {
    try {
      final response = await ApiService.instance.getDailyRewardStatus();
      final data = response['data'];
      if (data is Map) {
        return DailyRewardStatus.fromJson(Map<String, dynamic>.from(data));
      }
    } on ApiException {
      // Streak display degrades to 0; the claim flow on the home screen
      // surfaces errors and retries on its own.
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final currentUser = widget.currentUser;
    return Scaffold(
      backgroundColor: const Color(0xFF0F0F1A),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(20),
          child: Column(
            children: [
              const SizedBox(height: 10),
              // Profile card
              Container(
                padding: const EdgeInsets.all(24),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.06),
                  borderRadius: BorderRadius.circular(24),
                  border: Border.all(color: Colors.white12),
                ),
                child: Column(
                  children: [
                    CircleAvatar(
                      radius: 44,
                      backgroundImage: NetworkImage(AvatarUtils.getAvatarUrl(currentUser.name)),
                    ),
                    const SizedBox(height: 12),
                    Text(currentUser.name,
                        style: const TextStyle(color: Colors.white, fontSize: 20, fontWeight: FontWeight.bold)),
                    const SizedBox(height: 4),
                    Text(currentUser.email,
                        style: const TextStyle(color: Colors.white54, fontSize: 13)),
                    const SizedBox(height: 12),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 6),
                      decoration: BoxDecoration(
                        color: AppColors.primaryPink.withValues(alpha: 0.15),
                        borderRadius: BorderRadius.circular(20),
                      ),
                      child: const Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text('🎧', style: TextStyle(fontSize: 14)),
                          SizedBox(width: 6),
                          Text('Listener', style: TextStyle(color: AppColors.primaryPink, fontWeight: FontWeight.bold, fontSize: 13)),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 16),

              SizedBox(
                width: double.infinity,
                child: OutlinedButton.icon(
                  onPressed: () => _editProfile(context),
                  icon: const Icon(Icons.edit_outlined, color: Colors.white70),
                  label: const Text('Edit Profile',
                      style: TextStyle(color: Colors.white)),
                  style: OutlinedButton.styleFrom(
                    side: const BorderSide(color: Colors.white24),
                    padding: const EdgeInsets.symmetric(vertical: 14),
                  ),
                ),
              ),
              const SizedBox(height: 16),

              // Token balance
              FutureBuilder<WalletSnapshot>(
                future: _walletFuture,
                builder: (context, snapshot) {
                  final wallet = snapshot.data;
                  final active = wallet?.isActive == true;
                  final label = snapshot.connectionState == ConnectionState.waiting
                      ? 'Loading'
                      : snapshot.hasError
                          ? 'Unavailable'
                          : active
                              ? '${wallet?.tokenBalance ?? 0}'
                              : 'Pending review';
                  return GestureDetector(
                    onTap: () async {
                      if (snapshot.hasError) {
                        setState(() => _walletFuture = ApiService.instance.getWallet());
                      } else if (active) {
                        await Navigator.push(context, MaterialPageRoute(
                          builder: (_) => AddTokenScreen(
                            currentBalance: wallet?.tokenBalance ?? 0,
                            userName: currentUser.name,
                          ),
                        ));
                        if (mounted) {
                          setState(() => _walletFuture = ApiService.instance.getWallet());
                        }
                      } else {
                        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
                          content: Text('Wallet access is pending balance review.'),
                          backgroundColor: Colors.orange,
                        ));
                      }
                    },
                    child: Container(
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                    gradient: const LinearGradient(
                      colors: [Color(0xFF1A1A2E), Color(0xFF2D1B4E)],
                    ),
                    borderRadius: BorderRadius.circular(20),
                    border: Border.all(color: const Color(0xFFFFAB00).withValues(alpha: 0.3)),
                  ),
                  child: Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: const Color(0xFFFFAB00).withValues(alpha: 0.15),
                          shape: BoxShape.circle,
                        ),
                        child: const Text('🪙', style: TextStyle(fontSize: 22)),
                      ),
                      const SizedBox(width: 16),
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text('Token Balance', style: TextStyle(color: Colors.white54, fontSize: 12)),
                          Text(label,
                              style: const TextStyle(color: Colors.white, fontSize: 24, fontWeight: FontWeight.bold)),
                        ],
                      ),
                      const Spacer(),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
                        decoration: BoxDecoration(
                          color: const Color(0xFFFFAB00),
                          borderRadius: BorderRadius.circular(20),
                        ),
                        child: Text(active ? 'Add Tokens' : 'Wallet status',
                            style: const TextStyle(color: Colors.black, fontWeight: FontWeight.bold, fontSize: 12)),
                      ),
                    ],
                  ),
                    ),
                  );
                },
              ),
              const SizedBox(height: 16),

              // Stats
              Row(
                children: [
                  _statCard('${currentUser.totalCalls}', 'Calls', '📞'),
                  const SizedBox(width: 12),
                  FutureBuilder<DailyRewardStatus?>(
                    future: _rewardStatusFuture,
                    builder: (context, snapshot) {
                      final streak = snapshot.data?.streak ?? 0;
                      final label = snapshot.connectionState ==
                              ConnectionState.waiting
                          ? '…'
                          : '$streak🔥';
                      return _statCard(label, 'Streak', '');
                    },
                  ),
                  const SizedBox(width: 12),
                  _statCard('${currentUser.favoriteUids.length}', 'Favorites', '❤️'),
                ],
              ),
              const SizedBox(height: 16),

              // Interests
              if (currentUser.interests.isNotEmpty)
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                    color: Colors.white.withValues(alpha: 0.06),
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text('My Interests', style: TextStyle(color: Colors.white, fontWeight: FontWeight.bold, fontSize: 15)),
                      const SizedBox(height: 12),
                      Wrap(
                        spacing: 8, runSpacing: 8,
                        children: currentUser.interests.map((i) => Container(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                          decoration: BoxDecoration(
                            color: AppColors.primaryPink.withValues(alpha: 0.15),
                            borderRadius: BorderRadius.circular(20),
                          ),
                          child: Text(i, style: const TextStyle(color: AppColors.primaryPink, fontSize: 12, fontWeight: FontWeight.w600)),
                        )).toList(),
                      ),
                    ],
                  ),
                ),
              const SizedBox(height: 16),

              // Sign out
              GestureDetector(
                onTap: () => _confirmSignOut(context),
                child: Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: Colors.red.withValues(alpha: 0.1),
                    borderRadius: BorderRadius.circular(16),
                    border: Border.all(color: Colors.red.withValues(alpha: 0.3)),
                  ),
                  child: const Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Icon(Icons.logout, color: Colors.redAccent, size: 20),
                      SizedBox(width: 10),
                      Text('Sign Out', style: TextStyle(color: Colors.redAccent, fontWeight: FontWeight.bold, fontSize: 15)),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 30),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _editProfile(BuildContext context) async {
    final controller = TextEditingController(text: widget.currentUser.name);
    final name = await showDialog<String>(
      context: context,
      builder: (_) => AlertDialog(
        title: const Text('Edit profile'),
        content: TextField(
          controller: controller,
          decoration: const InputDecoration(labelText: 'Display name'),
          maxLength: 200,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (!context.mounted || name == null || name.isEmpty) return;

    try {
      await ApiService.instance.updateMe({'name': name});
      await FirestoreService().updateProfile(name: name);
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Profile updated.')),
      );
    } on ApiException catch (e) {
      if (!context.mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.message), backgroundColor: Colors.redAccent),
      );
    }
  }

  Widget _statCard(String value, String label, String emoji) {
    return Expanded(
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 16),
        decoration: BoxDecoration(
          color: Colors.white.withValues(alpha: 0.06),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: Colors.white12),
        ),
        child: Column(
          children: [
            if (emoji.isNotEmpty) Text(emoji, style: const TextStyle(fontSize: 18)),
            Text(value, style: const TextStyle(color: Colors.white, fontSize: 20, fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            Text(label, style: const TextStyle(color: Colors.white38, fontSize: 11)),
          ],
        ),
      ),
    );
  }

  void _confirmSignOut(BuildContext context) {
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF1A1A2E),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
        title: const Text('Sign Out', style: TextStyle(color: Colors.white, fontWeight: FontWeight.bold)),
        content: const Text('Are you sure you want to sign out?', style: TextStyle(color: Colors.white70)),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel', style: TextStyle(color: Colors.white54)),
          ),
          ElevatedButton(
            onPressed: () async {
              Navigator.pop(context);
              await FirestoreService().signOut();
              if (context.mounted) {
                Navigator.pushAndRemoveUntil(
                  context,
                  MaterialPageRoute(builder: (_) => const LandingScreen()),
                  (route) => false,
                );
              }
            },
            style: ElevatedButton.styleFrom(
              backgroundColor: Colors.redAccent,
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
            ),
            child: const Text('Sign Out', style: TextStyle(color: Colors.white)),
          ),
        ],
      ),
    );
  }
}
