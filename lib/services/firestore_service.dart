// lib/services/firestore_service.dart

import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import '../models/user_model.dart';
import '../models/room_model.dart';
import '../models/call_model.dart';

class FirestoreService {
  final FirebaseFirestore _db = FirebaseFirestore.instance;
  final FirebaseAuth _auth = FirebaseAuth.instance;

  String get _uid {
    final user = _auth.currentUser;
    if (user == null) throw Exception('No signed-in user found.');
    return user.uid;
  }

  // ── User ──────────────────────────────────────────────────────────

  Stream<UserModel?> getCurrentUserStream() {
    return _db.collection('users').doc(_uid).snapshots().map((snap) {
      if (snap.exists) return UserModel.fromMap(snap.data()!, snap.id);
      return null;
    });
  }

  Stream<UserModel?> getUserStream(String uid) {
    return _db.collection('users').doc(uid).snapshots().map((snap) {
      if (snap.exists) return UserModel.fromMap(snap.data()!, snap.id);
      return null;
    });
  }

  Future<UserModel?> getUser(String uid) async {
    final snap = await _db.collection('users').doc(uid).get();
    if (snap.exists) return UserModel.fromMap(snap.data()!, snap.id);
    return null;
  }

  Future<void> createOrUpdateUser({
    required String name,
    String? email,
    String? phone,
    String role = 'listener',
    String gender = 'other',
    String preference = 'any',
    List<String> interests = const [],
  }) async {
    final ref = _db.collection('users').doc(_uid);
    final snap = await ref.get();
    if (!snap.exists) {
      await ref.set({
        'name': name,
        'email': email ?? '',
        'phone': phone ?? '',
        'role': role,
        'gender': gender,
        'preference': preference,
        'interests': interests,
        'isOnline': true,
        'isLive': false,
        'isFavoriteSpeaker': false,
        'rating': 0.0,
        'totalCalls': 0,
        'totalMinutes': 0,
        'favoriteUids': [],
        'followers': 0,
        'createdAt': FieldValue.serverTimestamp(),
      });
    } else {
      await ref.update({'isOnline': true});
    }
  }

  Future<void> setOnlineStatus(bool isOnline) async {
    try { await _db.collection('users').doc(_uid).update({'isOnline': isOnline}); }
    catch (_) {}
  }

  Future<void> updateProfile({String? name, List<String>? interests}) async {
    final updates = <String, dynamic>{};
    if (name != null) updates['name'] = name;
    if (interests != null) updates['interests'] = interests;
    if (updates.isNotEmpty) await _db.collection('users').doc(_uid).update(updates);
  }

  // ── Speakers Feed (for listeners) ─────────────────────────────────

  /// Returns live speakers filtered by listener's preference
  Stream<List<UserModel>> getLiveSpeakers({String preference = 'any'}) {
    Query query = _db.collection('users')
        .where('role', isEqualTo: 'speaker')
        .where('isLive', isEqualTo: true);

    if (preference != 'any') {
      query = query.where('gender', isEqualTo: preference);
    }

    return query.limit(20).snapshots().map((snap) =>
        snap.docs.map((d) => UserModel.fromMap(d.data() as Map<String, dynamic>, d.id)).toList());
  }

  /// Returns online speakers (not necessarily live)
  Stream<List<UserModel>> getOnlineSpeakers({String preference = 'any'}) {
    Query query = _db.collection('users')
        .where('role', isEqualTo: 'speaker')
        .where('isOnline', isEqualTo: true);

    if (preference != 'any') {
      query = query.where('gender', isEqualTo: preference);
    }

    return query.limit(30).snapshots().map((snap) =>
        snap.docs.map((d) => UserModel.fromMap(d.data() as Map<String, dynamic>, d.id))
            .where((u) => u.uid != _uid).toList());
  }

  // ── Online Users (connect screen) ─────────────────────────────────

  Stream<List<UserModel>> getOnlineUsers() {
    return _db.collection('users').where('isOnline', isEqualTo: true).limit(20)
        .snapshots().map((snap) => snap.docs
            .map((d) => UserModel.fromMap(d.data(), d.id))
            .where((u) => u.uid != _uid).toList());
  }

  // ── Favorites ──────────────────────────────────────────────────────

  Stream<List<UserModel>> getFavoriteSpeakers() {
    return _db.collection('users')
        .where('isFavoriteSpeaker', isEqualTo: true)
        .orderBy('rating', descending: true)
        .limit(10)
        .snapshots()
        .map((snap) => snap.docs.map((d) => UserModel.fromMap(d.data(), d.id)).toList());
  }

  Stream<List<UserModel>> getMyFavorites() {
    return _db.collection('users').doc(_uid).snapshots().asyncMap((snap) async {
      if (!snap.exists) return [];
      final favUids = List<String>.from(snap.data()?['favoriteUids'] ?? []);
      if (favUids.isEmpty) return [];
      final results = await Future.wait(favUids.map((uid) => getUser(uid)));
      return results.whereType<UserModel>().toList();
    });
  }

  Future<void> toggleFavorite(String targetUid) async {
    final ref = _db.collection('users').doc(_uid);
    final snap = await ref.get();
    final favs = List<String>.from(snap.data()?['favoriteUids'] ?? []);
    if (favs.contains(targetUid)) {
      await ref.update({'favoriteUids': FieldValue.arrayRemove([targetUid])});
    } else {
      await ref.update({'favoriteUids': FieldValue.arrayUnion([targetUid])});
    }
  }

  Future<bool> isFavorite(String targetUid) async {
    final snap = await _db.collection('users').doc(_uid).get();
    final favs = List<String>.from(snap.data()?['favoriteUids'] ?? []);
    return favs.contains(targetUid);
  }

  // ── Live Rooms ──────────────────────────────────────────────────────

  Stream<List<RoomModel>> getLiveRooms({String? category}) {
    Query query = _db.collection('rooms').where('isLive', isEqualTo: true);
    if (category != null) query = query.where('category', isEqualTo: category);
    return query.snapshots().map((snap) =>
        snap.docs.map((d) => RoomModel.fromMap(d.data() as Map<String, dynamic>, d.id)).toList());
  }

  Future<String> createRoom({
    required String title,
    required String category,
  }) async {
    final me = await getUser(_uid);
    final ref = await _db.collection('rooms').add({
      'speakerUid': _uid,
      'speakerName': me?.name ?? 'Speaker',
      'title': title,
      'category': category,
      'participants': 0,
      'isLive': true,
      'totalGiftsReceived': 0,
      'startedAt': FieldValue.serverTimestamp(),
    });
    await _db.collection('users').doc(_uid).update({
      'isLive': true,
      'currentRoomId': ref.id,
    });
    return ref.id;
  }

  Future<void> endRoom(String roomId) async {
    await _db.collection('rooms').doc(roomId).update({'isLive': false});
    await _db.collection('users').doc(_uid).update({
      'isLive': false,
      'currentRoomId': null,
    });
  }

  Future<void> joinRoom(String roomId) async {
    await _db.collection('rooms').doc(roomId).update({
      'participants': FieldValue.increment(1),
    });
  }

  Future<void> leaveRoom(String roomId) async {
    await _db.collection('rooms').doc(roomId).update({
      'participants': FieldValue.increment(-1),
    });
  }

  /// Stream of recent gifts in a room (for live gift animations)
  Stream<List<Map<String, dynamic>>> getRoomGifts(String roomId) {
    return _db.collection('rooms').doc(roomId).collection('gifts')
        .orderBy('timestamp', descending: true).limit(20)
        .snapshots()
        .map((snap) => snap.docs.map((d) => d.data()).toList());
  }

  // ── Call History ────────────────────────────────────────────────────

  Stream<List<CallModel>> getCallHistory() {
    return _db.collection('users').doc(_uid).collection('calls')
        .orderBy('timestamp', descending: true).limit(30)
        .snapshots()
        .map((snap) => snap.docs.map((d) => CallModel.fromMap(d.data(), d.id)).toList());
  }

  Future<void> logCall({
    required String otherUserUid,
    required String otherUserName,
    required bool isVideo,
    required int durationSeconds,
    required bool isMissed,
  }) async {
    await _db.collection('users').doc(_uid).collection('calls').add({
      'otherUserUid': otherUserUid,
      'otherUserName': otherUserName,
      'isVideo': isVideo,
      'durationSeconds': durationSeconds,
      'isMissed': isMissed,
      'timestamp': FieldValue.serverTimestamp(),
    });
    await _db.collection('users').doc(_uid).update({
      'totalCalls': FieldValue.increment(1),
      if (!isMissed) 'totalMinutes': FieldValue.increment((durationSeconds / 60).ceil()),
    });
  }

  // ── Sign Out ────────────────────────────────────────────────────────

  Future<void> signOut() async {
    await setOnlineStatus(false);
    await _auth.signOut();
  }
}
