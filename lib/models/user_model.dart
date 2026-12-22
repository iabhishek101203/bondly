// lib/models/user_model.dart

class UserModel {
  final String uid;
  final String name;
  final String email;
  final String phone;
  final String role;        // 'listener' | 'speaker'
  final String gender;      // 'male' | 'female' | 'other'
  final String preference;  // 'male' | 'female' | 'any'
  final String kycStatus;   // 'none' | 'pending' | 'approved' | 'rejected'
  final List<String> interests;
  final bool isOnline;
  final bool isLive;
  final bool isFavoriteSpeaker;
  final double rating;
  final int totalCalls;
  final int totalMinutes;
  final List<String> favoriteUids;
  final int followers;
  final String? currentRoomId;

  UserModel({
    required this.uid,
    required this.name,
    this.email = '',
    this.phone = '',
    this.role = 'listener',
    this.gender = 'other',
    this.preference = 'any',
    this.kycStatus = 'none',
    this.interests = const [],
    this.isOnline = false,
    this.isLive = false,
    this.isFavoriteSpeaker = false,
    this.rating = 0.0,
    this.totalCalls = 0,
    this.totalMinutes = 0,
    this.favoriteUids = const [],
    this.followers = 0,
    this.currentRoomId,
  });

  bool get isSpeaker => role == 'speaker';
  bool get isListener => role == 'listener';
  bool get isKycApproved => kycStatus == 'approved';

  factory UserModel.fromMap(Map<String, dynamic> map, String id) {
    return UserModel(
      uid: id,
      name: map['name'] ?? '',
      email: map['email'] ?? '',
      phone: map['phone'] ?? '',
      role: map['role'] ?? 'listener',
      gender: map['gender'] ?? 'other',
      preference: map['preference'] ?? 'any',
      kycStatus: map['kycStatus'] ?? 'none',
      interests: List<String>.from(map['interests'] ?? []),
      isOnline: map['isOnline'] ?? false,
      isLive: map['isLive'] ?? false,
      isFavoriteSpeaker: map['isFavoriteSpeaker'] ?? false,
      rating: (map['rating'] ?? 0.0).toDouble(),
      totalCalls: (map['totalCalls'] ?? 0) as int,
      totalMinutes: (map['totalMinutes'] ?? 0) as int,
      favoriteUids: List<String>.from(map['favoriteUids'] ?? []),
      followers: (map['followers'] ?? 0) as int,
      currentRoomId: map['currentRoomId'],
    );
  }

  Map<String, dynamic> toMap() => {
    'name': name, 'email': email, 'phone': phone,
    'role': role, 'gender': gender, 'preference': preference,
    'interests': interests, 'isOnline': isOnline,
    'isLive': isLive, 'isFavoriteSpeaker': isFavoriteSpeaker,
    'rating': rating, 'totalCalls': totalCalls, 'totalMinutes': totalMinutes,
    'favoriteUids': favoriteUids, 'followers': followers,
  };
}
