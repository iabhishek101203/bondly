// lib/screens/call_screen.dart

import 'dart:async';
import 'package:flutter/material.dart';
import 'package:agora_rtc_engine/agora_rtc_engine.dart';
import 'package:permission_handler/permission_handler.dart';
import '../utils/colors.dart';
import '../utils/avatar_utils.dart';
import '../models/user_model.dart';
import '../services/api_service.dart';
import '../services/firestore_service.dart';

class CallScreen extends StatefulWidget {
  final UserModel otherUser;
  final bool isVideo;
  final bool isOutgoing;
  final int? sessionId;

  const CallScreen({
    super.key,
    required this.otherUser,
    required this.isVideo,
    required this.isOutgoing,
    this.sessionId,
  });

  @override
  State<CallScreen> createState() => _CallScreenState();
}

class _CallScreenState extends State<CallScreen> {
  RtcEngine? _engine;
  final FirestoreService _fs = FirestoreService();
  final ApiService _api = ApiService.instance;

  bool _engineInitialized = false;
  bool _localJoined = false;
  bool _remoteJoined = false;
  int? _remoteUid;
  bool _muted = false;
  bool _videoOff = false;
  bool _speakerOn = true;
  bool _ended = false;
  String? _errorMessage;

  int? _sessionId;
  String? _channelName;
  int _secs = 0;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _initAgora();
  }

  @override
  void dispose() {
    _timer?.cancel();
    if (!_ended && _sessionId != null) {
      _ended = true;
      unawaited(
        _api
            .endCall(
              _sessionId!,
              reason: _remoteJoined ? 'completed' : 'abandoned',
            )
            .catchError((_) => <String, dynamic>{}),
      );
    }
    if (_engineInitialized && _engine != null) {
      unawaited(_engine!.leaveChannel());
      unawaited(_engine!.release());
    }
    super.dispose();
  }

  Future<void> _initAgora() async {
    try {
      final permissions = widget.isVideo
          ? [Permission.microphone, Permission.camera]
          : [Permission.microphone];
      final statuses = await permissions.request();
      final micGranted = statuses[Permission.microphone]?.isGranted ?? false;
      final camGranted =
          !widget.isVideo || (statuses[Permission.camera]?.isGranted ?? false);
      if (!micGranted || !camGranted) {
        if (mounted) {
          setState(() => _errorMessage =
              'Microphone${widget.isVideo ? ' and camera permissions are' : ' permission is'} required for calls.');
        }
        return;
      }

      final tokenResponse = widget.sessionId != null
          ? await _api.joinCall(widget.sessionId!)
          : await _api.getAgoraToken(
              calleeUid: widget.otherUser.uid,
              callType: widget.isVideo ? 'video' : 'audio',
            );

      final data = Map<String, dynamic>.from(tokenResponse['data'] as Map);
      final appId = (data['app_id'] as String? ?? '').trim();
      final token = data['token'] as String? ?? '';
      final channelName = data['channel_name'] as String? ?? '';
      final agoraUid = (data['agora_uid'] as num?)?.toInt() ?? 0;
      _sessionId = (data['session_id'] as num?)?.toInt();
      _channelName = channelName;

      if (appId.isEmpty || token.isEmpty || channelName.isEmpty || _sessionId == null) {
        if (mounted) {
          setState(() => _errorMessage =
              'Call service is not configured yet. Please try again later.');
        }
        return;
      }

      final engine = createAgoraRtcEngine();
      _engine = engine;
      await engine.initialize(RtcEngineContext(appId: appId));
      _engineInitialized = true;

      engine.registerEventHandler(RtcEngineEventHandler(
        onJoinChannelSuccess: (_, __) {
          if (mounted) setState(() => _localJoined = true);
        },
        onUserJoined: (_, uid, __) {
          if (mounted) {
            setState(() {
              _remoteUid = uid;
              _remoteJoined = true;
            });
          }
          _startTimer();
        },
        onRequestToken: (_) {
          if (_sessionId == null) return;
          unawaited(_renewAgoraToken());
        },
        onUserOffline: (_, __, ___) {
          if (mounted) {
            setState(() {
              _remoteUid = null;
              _remoteJoined = false;
            });
          }
          unawaited(_endCall(reason: 'completed'));
        },
        onConnectionLost: (_) {
          unawaited(_endCall(reason: _remoteJoined ? 'disconnected' : 'abandoned'));
        },
        onError: (_, __) {
          if (mounted && !_remoteJoined) {
            setState(() => _errorMessage = 'Call connection failed.');
          }
        },
      ));

      if (widget.isVideo) {
        await engine.enableVideo();
        await engine.startPreview();
      } else {
        await engine.disableVideo();
      }
      await engine.setEnableSpeakerphone(_speakerOn);

      await engine.joinChannel(
        token: token,
        channelId: channelName,
        uid: agoraUid,
        options: const ChannelMediaOptions(
          clientRoleType: ClientRoleType.clientRoleBroadcaster,
          channelProfile: ChannelProfileType.channelProfileCommunication,
        ),
      );
    } on ApiException catch (e) {
      if (mounted) setState(() => _errorMessage = e.message);
    } catch (e) {
      if (mounted) setState(() => _errorMessage = 'Unable to start call: $e');
    }
  }

  void _startTimer() {
    if (_timer != null) return;
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _secs++);
    });
  }

  Future<void> _renewAgoraToken() async {
    if (_sessionId == null || _engine == null) return;
    try {
      final response = await _api.joinCall(_sessionId!);
      final data = Map<String, dynamic>.from(response['data'] as Map);
      final token = data['token'] as String? ?? '';
      if (token.isNotEmpty) {
        await _engine!.renewToken(token);
      }
    } catch (_) {
      if (mounted) {
        setState(() => _errorMessage =
            'Call authentication expired. Please restart the call.');
      }
    }
  }

  String get _timerLabel {
    final m = (_secs ~/ 60).toString().padLeft(2, '0');
    final s = (_secs % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  Future<void> _endCall({String? reason}) async {
    if (_ended) return;
    _ended = true;
    _timer?.cancel();

    final effectiveReason =
        reason ?? (_remoteJoined ? 'completed' : 'abandoned');

    if (_sessionId != null) {
      try {
        await _api.endCall(_sessionId!, reason: effectiveReason);
      } catch (_) {}
    }

    try {
      await _fs.logCall(
        otherUserUid: widget.otherUser.uid,
        otherUserName: widget.otherUser.name,
        isVideo: widget.isVideo,
        durationSeconds: _secs,
        isMissed: !_remoteJoined || _secs < 3,
      );
    } catch (_) {}

    if (_engineInitialized && _engine != null) {
      try {
        await _engine!.leaveChannel();
      } catch (_) {}
    }
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    if (_errorMessage != null) {
      return Scaffold(
        backgroundColor: Colors.black,
        body: SafeArea(
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.call_end_rounded, color: Colors.redAccent, size: 52),
                  const SizedBox(height: 16),
                  Text(
                    _errorMessage!,
                    textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white, fontSize: 15),
                  ),
                  const SizedBox(height: 24),
                  ElevatedButton(
                    onPressed: () => Navigator.pop(context),
                    style: ElevatedButton.styleFrom(
                      backgroundColor: AppColors.primaryPink,
                      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
                    ),
                    child: const Text('Close', style: TextStyle(color: Colors.white)),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }

    return Scaffold(
      backgroundColor: Colors.black,
      body: Stack(
        children: [
          _buildRemoteView(),
          if (widget.isVideo && _localJoined && _engine != null) _buildLocalPreview(),
          _buildTopInfo(),
          Positioned(bottom: 0, left: 0, right: 0, child: _buildControls()),
        ],
      ),
    );
  }

  Widget _buildRemoteView() {
    if (!widget.isVideo) {
      return Container(
        decoration: const BoxDecoration(
          gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter,
              colors: [Color(0xFF1A0A0F), Color(0xFF2D0A1A)]),
        ),
        child: Center(child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
          CircleAvatar(radius: 70, backgroundImage: NetworkImage(AvatarUtils.getAvatarUrl(widget.otherUser.name))),
          const SizedBox(height: 20),
          Text(widget.otherUser.name, style: const TextStyle(fontSize: 24, fontWeight: FontWeight.bold, color: Colors.white)),
          const SizedBox(height: 12),
          _statusLabel(),
        ])),
      );
    }
    if (_remoteJoined && _remoteUid != null && _engine != null && _channelName != null) {
      return SizedBox.expand(
        child: AgoraVideoView(
          controller: VideoViewController.remote(
            rtcEngine: _engine!,
            canvas: VideoCanvas(uid: _remoteUid),
            connection: RtcConnection(channelId: _channelName!),
          ),
        ),
      );
    }
    return Container(
      decoration: const BoxDecoration(
        gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter,
            colors: [Color(0xFF1A0A0F), Color(0xFF2D0A1A)]),
      ),
      child: Center(child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
        CircleAvatar(radius: 60, backgroundImage: NetworkImage(AvatarUtils.getAvatarUrl(widget.otherUser.name))),
        const SizedBox(height: 20),
        Text(widget.otherUser.name, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold, color: Colors.white)),
        const SizedBox(height: 12),
        _statusLabel(),
      ])),
    );
  }

  Widget _statusLabel() {
    if (_remoteJoined) return Text(_timerLabel, style: const TextStyle(fontSize: 18, color: Colors.white70, letterSpacing: 1));
    return Row(mainAxisAlignment: MainAxisAlignment.center, children: [
      const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white54)),
      const SizedBox(width: 10),
      Text(widget.isOutgoing ? 'Calling…' : 'Connecting…', style: const TextStyle(fontSize: 16, color: Colors.white70)),
    ]);
  }

  Widget _buildLocalPreview() {
    return Positioned(
      top: 80, right: 16,
      child: Container(
        width: 110, height: 160,
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: Colors.white30, width: 1.5),
        ),
        clipBehavior: Clip.hardEdge,
        child: _videoOff
            ? Container(color: Colors.grey.shade900,
                child: const Center(child: Icon(Icons.videocam_off, color: Colors.white54, size: 28)))
            : AgoraVideoView(controller: VideoViewController(
                rtcEngine: _engine!, canvas: const VideoCanvas(uid: 0))),
      ),
    );
  }

  Widget _buildTopInfo() {
    return Positioned(
      top: 0, left: 0, right: 0,
      child: Container(
        padding: EdgeInsets.only(top: MediaQuery.of(context).padding.top + 12, left: 16, right: 16, bottom: 16),
        decoration: BoxDecoration(
          gradient: LinearGradient(begin: Alignment.topCenter, end: Alignment.bottomCenter,
              colors: [Colors.black.withValues(alpha: 0.6), Colors.transparent]),
        ),
        child: Row(children: [
          IconButton(
            onPressed: _endCall,
            icon: const Icon(Icons.arrow_back_ios_new_rounded, color: Colors.white, size: 20),
          ),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.center, children: [
            Text(widget.otherUser.name, style: const TextStyle(color: Colors.white, fontSize: 16, fontWeight: FontWeight.bold)),
            if (_remoteJoined) Text(_timerLabel, style: const TextStyle(color: Colors.white70, fontSize: 13)),
          ])),
          const SizedBox(width: 48),
        ]),
      ),
    );
  }

  Widget _buildControls() {
    return Container(
      padding: EdgeInsets.only(left: 24, right: 24, top: 24, bottom: MediaQuery.of(context).padding.bottom + 32),
      decoration: BoxDecoration(
        gradient: LinearGradient(begin: Alignment.bottomCenter, end: Alignment.topCenter,
            colors: [Colors.black.withValues(alpha: 0.85), Colors.transparent]),
      ),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Row(mainAxisAlignment: MainAxisAlignment.spaceEvenly, children: [
          _ctrlBtn(icon: _muted ? Icons.mic_off : Icons.mic, label: _muted ? 'Unmute' : 'Mute',
              active: _muted, onTap: () async {
                if (!_engineInitialized || _engine == null) return;
                _muted = !_muted;
                await _engine!.muteLocalAudioStream(_muted);
                if (mounted) setState(() {});
              }),
          if (widget.isVideo)
            _ctrlBtn(icon: _videoOff ? Icons.videocam_off : Icons.videocam, label: _videoOff ? 'Start Video' : 'Stop Video',
                active: _videoOff, onTap: () async {
                  if (!_engineInitialized || _engine == null) return;
                  _videoOff = !_videoOff;
                  await _engine!.muteLocalVideoStream(_videoOff);
                  if (mounted) setState(() {});
                }),
          _ctrlBtn(icon: _speakerOn ? Icons.volume_up : Icons.volume_off, label: _speakerOn ? 'Speaker' : 'Earpiece',
              active: !_speakerOn, onTap: () async {
                if (!_engineInitialized || _engine == null) return;
                _speakerOn = !_speakerOn;
                await _engine!.setEnableSpeakerphone(_speakerOn);
                if (mounted) setState(() {});
              }),
          if (widget.isVideo)
            _ctrlBtn(icon: Icons.flip_camera_ios, label: 'Flip', active: false,
                onTap: () async {
                  if (!_engineInitialized || _engine == null) return;
                  await _engine!.switchCamera();
                }),
        ]),
        const SizedBox(height: 28),
        GestureDetector(
          onTap: () => _endCall(),
          child: Container(
            width: 72, height: 72,
            decoration: const BoxDecoration(
              color: Colors.redAccent, shape: BoxShape.circle,
              boxShadow: [BoxShadow(color: Colors.red, blurRadius: 16, spreadRadius: 2)],
            ),
            child: const Icon(Icons.call_end_rounded, color: Colors.white, size: 32),
          ),
        ),
      ]),
    );
  }

  Widget _ctrlBtn({required IconData icon, required String label, required bool active, required VoidCallback onTap}) {
    return GestureDetector(
      onTap: onTap,
      child: Column(children: [
        AnimatedContainer(
          duration: const Duration(milliseconds: 200),
          width: 56, height: 56,
          decoration: BoxDecoration(
            color: active ? Colors.white : Colors.white.withValues(alpha: 0.15),
            shape: BoxShape.circle,
          ),
          child: Icon(icon, color: active ? AppColors.primaryPink : Colors.white, size: 24),
        ),
        const SizedBox(height: 6),
        Text(label, style: const TextStyle(color: Colors.white70, fontSize: 11)),
      ]),
    );
  }
}
