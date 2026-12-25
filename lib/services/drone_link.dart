import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

import 'drone_udp_service.dart';

/// App 级无人机链路：UDP 不随遥控页销毁而关闭，
/// 退出遥控页时切到"悬停保持"继续 200ms 保活发包。
///
/// 悬停原理：飞控 ALTHOLD 常开，油门通道 1500us（50%）表示 0 爬升率，
/// 姿态通道回中由 ANGLE 模式自稳 → 定高 + 水平姿态保持（会被风吹漂）。
class DroneLink {
  DroneLink._();

  static final DroneLink instance = DroneLink._();

  final DroneUdpService udp = DroneUdpService();

  /// 悬停状态，首页状态条监听
  final ValueNotifier<bool> hoveringNotifier = ValueNotifier(false);

  static const MethodChannel _hoverChannel =
      MethodChannel('com.huhuashizhe/hover_service');

  bool _started = false;
  bool get started => _started;
  bool get hovering => hoveringNotifier.value;

  /// 幂等启动 UDP 保活发送
  Future<void> ensureStarted() async {
    if (_started) return;
    await udp.init();
    udp.startSending();
    _started = true;
  }

  /// 进入悬停保持（飞行中退出遥控页）
  Future<void> enterHover() async {
    await ensureStarted();
    udp.enterHover();
    hoveringNotifier.value = true;
    await _startHoverService();
  }

  /// 重新接管遥控：停掉后台悬停服务，UDP 由遥控页继续控制
  Future<void> resumeControl() async {
    if (!hoveringNotifier.value) return;
    hoveringNotifier.value = false;
    await _stopHoverService();
  }

  /// 定高模式下缓降（油门 25% ≈ -1 m/s）
  void descend() {
    if (!_started) return;
    udp.descend();
  }

  /// 上锁并结束链路：发 ARM:0 后留 150ms 让包出去，再关 socket
  Future<void> disarmAndShutdown() async {
    if (_started) {
      udp.setArmed(false);
      udp.flush();
    }
    hoveringNotifier.value = false;
    await _stopHoverService();
    await Future<void>.delayed(const Duration(milliseconds: 150));
    shutdown();
  }

  /// 立即停止 UDP 与前台服务
  void shutdown() {
    hoveringNotifier.value = false;
    unawaited(_stopHoverService());
    if (!_started) return;
    _started = false;
    udp.stop();
  }

  Future<void> _startHoverService() async {
    if (!Platform.isAndroid) return;
    try {
      await _hoverChannel.invokeMethod<void>('start');
    } catch (e) {
      debugPrint('[DroneLink] 启动悬停前台服务失败: $e');
    }
  }

  Future<void> _stopHoverService() async {
    if (!Platform.isAndroid) return;
    try {
      await _hoverChannel.invokeMethod<void>('stop');
    } catch (e) {
      debugPrint('[DroneLink] 停止悬停前台服务失败: $e');
    }
  }
}
