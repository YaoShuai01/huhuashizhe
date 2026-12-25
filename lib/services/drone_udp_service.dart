import 'dart:async';
import 'dart:io';
import 'dart:convert';
import 'package:flutter/foundation.dart';

/// 无人机UDP通信服务
/// 通过WiFi连接ESP32-S3，使用UDP协议发送遥控指令
/// 协议格式: KEY:VALUE;KEY:VALUE;...\n
class DroneUdpService {
  static const String _droneIp = '192.168.4.1'; // ESP32 AP默认IP
  static const int _dronePort = 8888;
  static const int _sendIntervalMs = 20; // 50Hz发送频率
  static const int _keepAliveMs = 200; // 无变化时200ms发送一次保活

  RawDatagramSocket? _socket;
  Timer? _sendTimer;
  int _lastSendTime = 0;

  // 当前控制值
  int _pitch = 0;    // -100 ~ 100 (左摇杆Y: 前后移动)
  int _roll = 0;     // -100 ~ 100 (左摇杆X: 左右移动)
  int _throttle = 0; // -100 ~ 100 (右摇杆Y: 上下升降, sticky)
  int _yaw = 0;      // -100 ~ 100 (右摇杆X: 左右旋转)
  int _spray = 0;    // 喷洒: 0=关, 1~6=力度挡位
  int _sprayLevel = 3; // 当前选中的喷洒力度挡位 (1~6)
  bool _armed = false;

  bool _dirty = false; // 是否有未发送的变更

  // 飞行状态
  final ValueNotifier<DroneStatus> statusNotifier = ValueNotifier(DroneStatus.disconnected);
  final ValueNotifier<String> debugNotifier = ValueNotifier('未连接');
  final ValueNotifier<FlightState> flightStateNotifier = ValueNotifier(FlightState.landed);

  // 获取当前控制值
  int get pitch => _pitch;
  int get roll => _roll;
  int get throttle => _throttle;
  int get yaw => _yaw;
  int get spray => _spray;
  int get sprayLevel => _sprayLevel;
  bool get armed => _armed;

  /// 初始化UDP socket
  Future<void> init() async {
    try {
      _socket?.close();
      _socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
      debugNotifier.value = 'UDP已就绪，目标: $_droneIp:$_dronePort';
      statusNotifier.value = DroneStatus.ready;
    } catch (e) {
      debugNotifier.value = 'UDP初始化失败: $e';
      statusNotifier.value = DroneStatus.error;
      rethrow;
    }
  }

  /// 启动定时发送
  void startSending() {
    _sendTimer?.cancel();
    _sendTimer = Timer.periodic(const Duration(milliseconds: _sendIntervalMs), (_) {
      _sendLoop();
    });
    statusNotifier.value = DroneStatus.connected;
    debugNotifier.value = '已连接，发送中...';
  }

  /// 停止发送
  void stopSending() {
    _sendTimer?.cancel();
    _sendTimer = null;
    statusNotifier.value = DroneStatus.ready;
    debugNotifier.value = '已停止发送';
  }

  /// 发送循环
  void _sendLoop() {
    if (_socket == null) return;

    final now = DateTime.now().millisecondsSinceEpoch;
    final elapsed = now - _lastSendTime;

    if (_dirty || elapsed >= _keepAliveMs) {
      _sendCommand();
      _lastSendTime = now;
      _dirty = false;
    }
  }

  /// 画质档位 fps（10/20/30），由 VisionStreamService 注入
  int _videoFps = 30;
  void setVideoFps(int fps) {
    _videoFps = fps;
    _dirty = true;   // 立刻带出去一次
  }

  /// 构建并发送UDP指令
  void _sendCommand() {
    if (_socket == null) return;

    final cmd = 'ARM:${_armed ? 1 : 0};'
        'PIT:$_pitch;'
        'ROL:$_roll;'
        'THR:$_throttle;'
        'YAW:$_yaw;'
        'SPR:$_spray;'
        'VQ:$_videoFps\n';

    final data = utf8.encode(cmd);
    try {
      _socket!.send(data, InternetAddress(_droneIp), _dronePort);
    } catch (e) {
      debugNotifier.value = '发送失败: $e';
    }
  }

  /// 立即把当前状态发一包（不等 20ms 定时器，退出/上锁等关键动作必须用）
  void flush() {
    if (_socket == null) return;
    _sendCommand();
    _lastSendTime = DateTime.now().millisecondsSinceEpoch;
    _dirty = false;
  }

  /// 悬停保持：解锁、姿态回中、油门置定高中位（ALTHOLD 下 1500us = 0 爬升率）、关喷
  void enterHover() {
    _armed = true;
    _pitch = 0;
    _roll = 0;
    _yaw = 0;
    _throttle = 50;
    _spray = 0;
    _dirty = true;
    flush();
  }

  /// 定高模式缓降：油门 25% ≈ -1 m/s 下降
  void descend() {
    _throttle = 25;
    _dirty = true;
    flush();
  }

  /// 发送一次性指令（一键起降等）
  void _sendOneShot(String cmd) {
    if (_socket == null) return;
    final data = utf8.encode('$cmd\n');
    try {
      _socket!.send(data, InternetAddress(_droneIp), _dronePort);
    } catch (e) {
      debugNotifier.value = '发送失败: $e';
    }
  }

  /// 一键起飞
  void sendTakeoff() {
    _sendOneShot('TAKEOFF:1');
    _dirty = true;
  }

  /// 一键降落
  void sendLand() {
    _sendOneShot('LAND:1');
    _dirty = true;
  }

  // ========== 左摇杆：俯仰(前后) / 横滚(左右)，双轴回中 ==========
  void setPitch(int value) {
    _pitch = value.clamp(-100, 100);
    _dirty = true;
  }

  void setRoll(int value) {
    _roll = value.clamp(-100, 100);
    _dirty = true;
  }

  // ========== 右摇杆：油门(上下, sticky) / 偏航(旋转, 回中) ==========
  void setThrottle(int value) {
    _throttle = value.clamp(-100, 100);
    _dirty = true;
  }

  void setYaw(int value) {
    _yaw = value.clamp(-100, 100);
    _dirty = true;
  }

  /// 喷洒开关：打开用当前力度挡位，关闭置0
  void toggleSpray() {
    _spray = (_spray == 0) ? _sprayLevel : 0;
    _dirty = true;
  }

  /// 直接设置喷洒挡位 (0=关, 1~6=力度)
  void setSpray(int level) {
    _spray = level.clamp(0, 6);
    _dirty = true;
  }

  /// 切换喷洒力度挡位 (1~6)，正在喷洒时实时生效
  void setSprayLevel(int level) {
    _sprayLevel = level.clamp(1, 6);
    if (_spray > 0) {
      _spray = _sprayLevel; // 喷洒中实时切换力度
    }
    _dirty = true;
  }

  /// 解锁/上锁
  void setArmed(bool value) {
    _armed = value;
    _dirty = true;
    if (!_armed) {
      _throttle = 0;
      _pitch = 0;
      _roll = 0;
      _yaw = 0;
      _spray = 0;
      flightStateNotifier.value = FlightState.landed;
    }
  }

  void toggleArmed() {
    setArmed(!_armed);
  }

  // ===== 飞控 HTTP API（手机需连接无人机 WiFi）=====

  Future<Map<String, dynamic>?> _httpGet(String path) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 3);
    try {
      final req = await client.getUrl(Uri.parse('http://$_droneIp$path'));
      final res = await req.close().timeout(const Duration(seconds: 5));
      final text = await res.transform(utf8.decoder).join();
      if (res.statusCode != 200) return null;
      final decoded = jsonDecode(text);
      return decoded is Map<String, dynamic> ? decoded : null;
    } catch (_) {
      return null;
    } finally {
      client.close(force: true);
    }
  }

  /// 陀螺仪零偏校准：必须处于上锁状态，且保持飞机静止约 2 秒
  Future<bool> calibrateGyro() async {
    final r = await _httpGet('/api/gyrocal');
    return r != null && r['ok'] == 1;
  }

  /// 加速度计水平校准：上锁状态、飞机放在真正水平的面上静止约 2 秒。
  /// 漂移的头号病因就是没做过这一步——角度模式的"水平零点"是歪的，
  /// 飞机会持续往一边修正，表现为起飞后往固定方向漂
  Future<bool> calibrateAccel() async {
    final r = await _httpGet('/api/accelcal');
    return r != null && r['ok'] == 1;
  }

  /// 读取前后/左右/旋转微调（水平单位 0.1 度，旋转单位 0.1 度/秒）
  Future<Map<String, int>?> getTrim() async {
    final r = await _httpGet('/api/trimget');
    if (r == null || r['ok'] != 1) return null;
    return {
      'roll': (r['r'] as num).toInt(),
      'pitch': (r['p'] as num).toInt(),
      'yaw': (r['y'] as num? ?? 0).toInt(),
    };
  }

  /// 设置飞行微调（水平 ±100 = ±10 度，旋转 ±100 = ±10 度/秒），飞控立即写入 NVS
  /// 只发送本次变化的轴，缺省轴由飞控沿用当前值，避免每次多一次读取往返
  Future<Map<String, int>?> setTrim({int? roll, int? pitch, int? yaw}) async {
    final q = <String>[];
    if (roll != null) q.add('r=$roll');
    if (pitch != null) q.add('p=$pitch');
    if (yaw != null) q.add('y=$yaw');
    if (q.isEmpty) return null;
    final r = await _httpGet('/api/trim?${q.join('&')}');
    if (r == null || r['ok'] != 1) return null;
    return {
      'roll': (r['r'] as num).toInt(),
      'pitch': (r['p'] as num).toInt(),
      'yaw': (r['y'] as num? ?? 0).toInt(),
    };
  }

  /// 清除无人机微调数据（归零）
  Future<bool> clearTrim() async {
    final r = await _httpGet('/api/trimclear');
    return r != null && r['ok'] == 1;
  }

  /// 停止发送并关闭 socket；notifier 保留，可再次 init 复用
  void stop() {
    _sendTimer?.cancel();
    _sendTimer = null;
    _socket?.close();
    _socket = null;
    _dirty = false;
    statusNotifier.value = DroneStatus.disconnected;
    debugNotifier.value = '已断开';
  }

  /// 释放资源
  void dispose() {
    _sendTimer?.cancel();
    _socket?.close();
    _socket = null;
    statusNotifier.dispose();
    debugNotifier.dispose();
    flightStateNotifier.dispose();
  }
}

enum DroneStatus {
  disconnected,
  ready,
  connected,
  error,
}

enum FlightState {
  landed,     // 已降落
  takingOff,  // 起飞中
  flying,     // 飞行中
  landing,    // 降落中
}