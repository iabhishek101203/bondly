// lib/screens/home_screen.dart
// Routes to ListenerHome or SpeakerDashboard based on authoritative Django role

import 'package:flutter/material.dart';
import '../services/api_service.dart';
import '../services/firestore_service.dart';
import '../models/user_model.dart';
import 'listener/listener_home.dart';
import 'speaker/speaker_dashboard.dart';
import '../utils/colors.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final FirestoreService _firestoreService = FirestoreService();
  String? _authoritativeRole;
  bool _roleLoading = true;

  @override
  void initState() {
    super.initState();
    _firestoreService.setOnlineStatus(true);
    _loadAuthoritativeRole();
  }

  Future<void> _loadAuthoritativeRole() async {
    try {
      final response = await ApiService.instance.getMe();
      final data = response['data'];
      final role = data is Map ? data['role']?.toString() : null;
      if (mounted) {
        setState(() {
          _authoritativeRole = (role == 'speaker') ? 'speaker' : 'listener';
          _roleLoading = false;
        });
      }
    } catch (_) {
      // Fail closed to listener if backend role cannot be verified.
      if (mounted) {
        setState(() {
          _authoritativeRole = 'listener';
          _roleLoading = false;
        });
      }
    }
  }

  @override
  void dispose() {
    _firestoreService.setOnlineStatus(false);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return StreamBuilder<UserModel?>(
      stream: _firestoreService.getCurrentUserStream(),
      builder: (context, snapshot) {
        if (snapshot.connectionState == ConnectionState.waiting || _roleLoading) {
          return const Scaffold(
            backgroundColor: AppColors.background,
            body: Center(child: CircularProgressIndicator(color: AppColors.primaryPink)),
          );
        }

        final user = snapshot.data;
        if (user == null) {
          return const Scaffold(
            backgroundColor: AppColors.background,
            body: Center(child: CircularProgressIndicator(color: AppColors.primaryPink)),
          );
        }

        final effectiveRole = _authoritativeRole ?? 'listener';
        final routedUser = user.role == effectiveRole
            ? user
            : UserModel(
                uid: user.uid,
                name: user.name,
                email: user.email,
                phone: user.phone,
                role: effectiveRole,
                gender: user.gender,
                preference: user.preference,
                kycStatus: user.kycStatus,
                interests: user.interests,
                isOnline: user.isOnline,
                isLive: user.isLive,
                isFavoriteSpeaker: user.isFavoriteSpeaker,
                rating: user.rating,
                totalCalls: user.totalCalls,
                totalMinutes: user.totalMinutes,
                favoriteUids: user.favoriteUids,
                followers: user.followers,
                currentRoomId: user.currentRoomId,
              );

        // Route based on authoritative Django role
        if (routedUser.isSpeaker) {
          return SpeakerDashboard(currentUser: routedUser);
        } else {
          return ListenerHome(currentUser: routedUser);
        }
      },
    );
  }
}
