import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';

import '../data/local_database.dart';

/// 视觉板UDP图传客户端
///
/// 协议对应 esp32_vision/main/vision_udp.h：
/// 命令（文本）：VSTART/VSTOP/VSNAP/VINFO/VSET/VFLIP/VMIR → 端口8889
/// 帧数据（二进制，22字节头）：
///   [0-1]='H''V' [2]=type(1流/2照片) [3]=flags
///   [4-7]=photo_id [8-11]=frame_seq [12-13]=seg_idx [14-15]=seg_cnt
///   [16-19]=total_len [20-21]=seg_len [22+]=payload
/// UDP分段按 frame_seq 重组，收齐 seg_cnt 段拼出完整JPEG。
///
/// 地址发现：ESP32 softAP 不保证把手机的广播帧转发给其他客户端，
/// 因此发现阶段对飞控子网 192.168.4.2~.9 逐一单播探测（客户端间单播必达），
/// 收到板子应答后锁定其IP，之后所有命令单播直达；断流超时自动重新搜索。
class VisionStreamService {
  VisionStreamService({this.visionPort = 8889});

  final int visionPort;

  /// 近端候选（手机通常占 .2，视觉板在 .3~.9，按经验顺序）
  static const List<String> _sweepNear = [
    '192.168.4.3',
    '192.168.4.2',
    '192.168.4.4',
    '192.168.4.5',
    '192.168.4.6',
    '192.168.4.7',
    '192.168.4.8',
    '192.168.4.9',
  ];

  /// 远端候选：飞控 DHCP 池不保证只发到 .9，近端两轮无应答后扩到这里。
  static final List<String> _sweepFar = List.unmodifiable([
    for (int i = 10; i <= 30; i++) '192.168.4.$i',
  ]);

  static List<String> get _allTargets => [..._sweepNear, ..._sweepFar];

  static const String _ipCacheKey = 'vision_board_ip';

  /// 断流多久后重新搜索（秒）：原 9 秒对遥控场景太慢，4 秒足够覆盖抖动
  static const int _rescanAfterSec = 4;

  /// 仅探测模式（H.264 链路在用）时探活间隔（毫秒）
  static const int _probeIntervalMs = 1000;

  /// 推流画质档位：分辨率固定 1280x960，码率恒锁 1.8Mbps VBR，只改 fps。
  ///
  /// 三档取舍（GOP=1 每帧独立 IDR，丢帧不花屏）：
  ///   质量 10fps：每帧预算 22.5KB，画面最细腻
  ///   均衡 20fps：每帧预算 11.3KB，画质与跟手兼顾
  ///   快速 30fps：每帧预算 7.5KB，操控最跟手（默认）
  ///
  /// 下发方式：遥控 UDP 8888 包里带 `VQ:<fps>`。
  /// 飞控只存值，P4 每 500ms 主动问 "?VQ" 才回给它（P4 是 USB 主机）。
  static const List<(String, int)> profiles = [
    ('质量', 10),
    ('均衡', 20),
    ('快速', 30),
  ];

  /// 当前档位（默认均衡）
  int _profileIdx = 1;
  int get profileIndex => _profileIdx;
  String get profileLabel => profiles[_profileIdx].$1;

  /// 当前档位目标帧率
  int get profileFps => profiles[_profileIdx].$2;

  /// 旧 JPEG 视觉板用的 VSTART 参数（该链路是另一块板，与 P4 H.264 无关）。
  /// P4 H.264 链路不用 VSTART，画质档位走遥控 UDP 的 `VQ:<fps>`。
  String get _startCmd => 'VSTART 3 $profileFps 12';

  /// 切换画质档位。只改 fps，分辨率与码率不变。
  /// 值由遥控 UDP 服务随每次遥控包带出去（`VQ:<fps>`）。
  void setProfile(int index) {
    if (index < 0 || index >= profiles.length) return;
    _profileIdx = index;
    _onProfileChanged?.call(profiles[index].$2);
    statusNotifier.value =
        '切换画质：${profiles[index].$1}（${profiles[index].$2}fps）';
  }

  /// 由遥控服务注册：拿到 fps 后塞进 UDP 遥控包
  void Function(int fps)? _onProfileChanged;
  void bindProfileSink(void Function(int fps) sink) {
    _onProfileChanged = sink;
    sink(profiles[_profileIdx].$2);
  }

  // 画面翻转状态（下发到摄像头传感器，图传与拍照同步生效）
  bool _hmirror = false;
  bool _vflip = false;
  bool get hmirror => _hmirror;
  bool get vflip => _vflip;

  /// 设置翻转：必须在摄像头侧做，否则图传翻转了、拍照出来的图还是反的
  void setFlip({required bool hmirror, required bool vflip}) {
    _hmirror = hmirror;
    _vflip = vflip;
    _sendFlipState();
  }

  void _sendFlipState() {
    final ip = _boardIp;
    if (ip == null) return;
    _sendTo(ip, 'VFLIP ${_vflip ? 1 : 0}');
    _sendTo(ip, 'VMIR ${_hmirror ? 1 : 0}');
  }

  RawDatagramSocket? _socket;
  StreamSubscription<RawSocketEvent>? _sub;
  Timer? _keepAlive;

  // 发现状态
  int _sweepRound = 0; // 扫描轮数（近端 2 轮后扩远端）
  int _probeSkip = 0; // 连续空扫后的降频计数
  bool _discovering = true;
  bool _everGotFrame = false; // 本次连接后是否收到过画面
  String? _boardIp; // 已锁定的视觉板地址
  String? _cachedIp; // 上次成功的地址（优先探测）
  bool _autoStream = true; // false = 仅探测/保活，不下发 VSTART（H.264 模式让带宽）
  DateTime _lastFrameAt = DateTime.now();
  DateTime _lastVstartAt = DateTime.now(); // 最近一次发VSTART（防频发）
  DateTime _lastBoardSeenAt = DateTime.now(); // 最近一次收到板子应答/帧
  DateTime _lastProbeAt = DateTime.now();

  /// 是否已锁定视觉板（用于自动回退 JPEG）
  bool get boardLocked => _boardIp != null;
  String? get boardIp => _boardIp;

  // 分帧重组缓冲：key = frame_seq
  final Map<int, _PendingFrame> _pending = {};

  final ValueNotifier<String> statusNotifier = ValueNotifier('未启动');
  final ValueNotifier<int> fpsNotifier = ValueNotifier(0);

  /// 实时接收码率（KB/s），用于判断链路是否被码头堵塞
  final ValueNotifier<int> kbpsNotifier = ValueNotifier(0);
  final ValueNotifier<Uint8List?> frameNotifier = ValueNotifier(null);
  final ValueNotifier<Uint8List?> photoNotifier = ValueNotifier(null);
  final ValueNotifier<bool> streamingNotifier = ValueNotifier(false);

  int _fpsCount = 0;
  int _byteCount = 0;
  DateTime _fpsT0 = DateTime.now();

  bool get streaming => streamingNotifier.value;

  /// 初始化socket并开始图传
  ///
  /// [autoStream]=false 时只做发现与探活（不 VSTART），供 H.264 链路存在时
  /// 静默确认视觉板在线；需要 JPEG 画面时再调 [beginStreaming]。
  Future<void> start({bool autoStream = true}) async {
    _socket?.close();
    _sub?.cancel();
    _socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
    _socket!.broadcastEnabled = true;
    _sub = _socket!.listen((event) {
      if (event == RawSocketEvent.read) {
        // 一次事件内把接收缓冲里的包全部读空：高码率图传每秒上千个UDP包，
        // 一个事件只读一个包会积压溢出，导致大量分段丢失、整帧被弃
        Datagram? dg;
        while ((dg = _socket!.receive()) != null) {
          _onData(dg!);
        }
      }
    });
    _autoStream = autoStream;
    _discovering = true;
    _everGotFrame = false;
    _sweepRound = 0;
    _probeSkip = 0;
    _boardIp = null;
    _cachedIp = LocalDatabase().get(_ipCacheKey);
    final now = DateTime.now();
    _lastFrameAt = now;
    _lastBoardSeenAt = now;
    _lastProbeAt = now;
    streamingNotifier.value = true;
    statusNotifier.value = '正在搜索视觉板...';
    _keepAlive?.cancel();
    // 300ms 一拍并发探测：VINFO 无副作用（不触碰摄像头）。
    // 原实现 500ms 只探一个地址，最坏 4 秒才锁定；并发一轮 <1 秒。
    // 锁定地址后只发一次 VSTART（会重配传感器 PLL，严禁频发）。
    _keepAlive = Timer.periodic(const Duration(milliseconds: 300), (_) {
      if (!streamingNotifier.value) return;
      // 清理长时间未拼齐的残留分段（UDP丢段）
      final cutoff = DateTime.now().subtract(const Duration(seconds: 2));
      _pending.removeWhere((_, f) => f.createdAt.isBefore(cutoff));
      final nowT = DateTime.now();
      if (_discovering) {
        if (_probeSkip > 0) {
          _probeSkip--;
          return;
        }
        _probeRound();
        return;
      }
      if (!_autoStream) {
        // 仅探测/保活：已锁定板子每秒 VINFO 确认在线；掉线则回扫描
        if (nowT.difference(_lastProbeAt).inMilliseconds >= _probeIntervalMs) {
          _lastProbeAt = nowT;
          final ip = _boardIp;
          if (ip != null) _sendTo(ip, 'VINFO');
        }
        if (nowT.difference(_lastBoardSeenAt).inSeconds > _rescanAfterSec) {
          _discovering = true;
          _sweepRound = 0;
          _probeSkip = 0;
          statusNotifier.value = '视觉板掉线，重新搜索...';
        }
        return;
      }
      if (_everGotFrame) {
        // 之前出过画面：断流重新搜索（板子可能掉线重连换了IP）
        if (nowT.difference(_lastFrameAt).inSeconds > _rescanAfterSec) {
          _discovering = true;
          _sweepRound = 0;
          _probeSkip = 0;
          statusNotifier.value = '画面中断，重新搜索视觉板...';
        }
      } else {
        // 从未出过画面：板子应答正常，但帧没到达（大包传输受阻或摄像头无输出）
        // 每15秒单次重试VSTART（VSTART有重配传感器副作用，严禁频发）
        final ip = _boardIp;
        if (ip == null) return;
        if (nowT.difference(_lastVstartAt).inSeconds >= 15) {
          _lastVstartAt = nowT;
          _sendTo(ip, _startCmd);
        }
        if (nowT.difference(_lastFrameAt).inSeconds > 6) {
          statusNotifier.value = '板子已应答但画面未到达\n用手机浏览器打开 http://$ip/stream 验证';
        }
      }
    });
  }

  /// 并发一轮 VINFO 探测：缓存 IP 优先；先近端，两轮无应答再扩到远端 .10~.30
  void _probeRound() {
    final cached = _cachedIp;
    if (cached != null) {
      _sendTo(cached, 'VINFO');
    }
    final targets =
        _sweepRound < 2 ? _sweepNear : [..._sweepNear, ..._sweepFar];
    for (final t in targets) {
      _sendTo(t, 'VINFO');
    }
    _sweepRound++;
    final tail = cached != null ? '（优先 $cached）' : '';
    statusNotifier.value =
        '正在搜索视觉板... $tail第$_sweepRound轮 ${targets.length} 个地址';
    // 连续空扫后降频：每 5 拍（约 1.5 秒）才探一轮，避免长期占用网络
    if (_sweepRound >= 4) _probeSkip = 4;
  }

  /// 切到 JPEG 链路时调用：开始推流（未锁定时继续探测，锁定后自动 VSTART）
  void beginStreaming() {
    if (!streamingNotifier.value) {
      start(autoStream: true);
      return;
    }
    _autoStream = true;
    final ip = _boardIp;
    if (ip == null) {
      _discovering = true;
      _sweepRound = 0;
      _probeSkip = 0;
      return;
    }
    _everGotFrame = false;
    _lastFrameAt = DateTime.now();
    _launchStream(ip);
  }

  /// 切回 H.264 链路时调用：停止 S3 推流让出 WiFi 带宽，但保留 1 秒探活
  void stopStreaming() {
    _autoStream = false;
    final ip = _boardIp;
    if (ip != null) _sendTo(ip, 'VSTOP');
    _pending.clear();
    streamingNotifier.value = true;
    statusNotifier.value = ip != null ? '视觉板在线 $ip（待命，未推流）' : '正在搜索视觉板...';
    _lastProbeAt = DateTime.now();
  }

  void _launchStream(String ip) {
    _lastVstartAt = DateTime.now();
    statusNotifier.value = '已连接视觉板 $ip';
    _sendTo(ip, _startCmd);
    _sendFlipState();
  }

  /// 收到板子应答/帧时锁定来源 IP，并写盘缓存供下次启动优先探测
  void _lockBoard(String ip, {required bool startStream}) {
    final hadIp = _boardIp;
    _boardIp = ip;
    _discovering = false;
    _sweepRound = 0;
    _probeSkip = 0;
    _cachedIp = ip;
    _lastBoardSeenAt = DateTime.now();
    if (hadIp != ip) {
      LocalDatabase().set(_ipCacheKey, ip);
      debugPrint('[VisionStream] 视觉板 $ip');
    }
    if (startStream && _autoStream) {
      _launchStream(ip);
    } else {
      statusNotifier.value = '视觉板在线 $ip';
    }
  }

  /// 停止图传
  void stop() {
    _keepAlive?.cancel();
    sendCommand('VSTOP');
    streamingNotifier.value = false;
    statusNotifier.value = '已停止';
    _pending.clear();
  }

  /// 发送文本命令：已锁定地址则单播直达，否则对全部候选地址发送
  void sendCommand(String cmd) {
    final sock = _socket;
    if (sock == null) {
      statusNotifier.value = '未初始化';
      return;
    }
    if (!_discovering && _boardIp != null) {
      _sendTo(_boardIp!, cmd);
      return;
    }
    var sent = false;
    for (final t in _allTargets) {
      if (_sendTo(t, cmd)) sent = true;
    }
    if (!sent) {
      statusNotifier.value = '发送失败：请确认已连接 HuHuaShiZhe-Drone 热点';
    }
  }

  bool _sendTo(String ip, String cmd) {
    final sock = _socket;
    if (sock == null) return false;
    try {
      return sock.send(cmd.codeUnits, InternetAddress(ip), visionPort) > 0;
    } catch (_) {
      return false;
    }
  }

  /// 状态栏显示截断（应答文本可能较长）
  static String _clip(String text, [int max = 46]) =>
      text.length > max ? '${text.substring(0, max)}…' : text;

  /// 请求高清拍照（视觉板会暂停推流→换分辨率→回0x02帧→恢复）
  void requestSnapshot() {
    sendCommand('VSNAP');
    statusNotifier.value = '拍照中...';
  }

  void dispose() {
    if (streamingNotifier.value) {
      try {
        sendCommand('VSTOP');
      } catch (_) {}
    }
    _keepAlive?.cancel();
    _sub?.cancel();
    _socket?.close();
    statusNotifier.dispose();
    fpsNotifier.dispose();
    kbpsNotifier.dispose();
    frameNotifier.dispose();
    photoNotifier.dispose();
    streamingNotifier.dispose();
  }

  // ==================== 数据解析 ====================

  /// 与固件 send_segments 保持一致的参数
  static const int _fecGroup = 8; // 每8个数据段配1个XOR校验段
  static const int _segMax = 1400; // 单段数据上限

  /// 尝试组装完整JPEG：允许用FEC校验段恢复单个丢失分段。
  /// 720p一帧约65段，1%丢包时不做恢复整帧成功率仅约52%，恢复后可到95%以上。
  Uint8List? _tryAssemble(_PendingFrame f) {
    // 最多只差1段才可能靠FEC恢复，先快速排除绝大多数包
    if (f.segments.length < f.segCnt - 1) return null;

    int? missing;
    for (var i = 0; i < f.segCnt; i++) {
      if (!f.segments.containsKey(i)) {
        if (missing != null) return null; // 缺多于1段，放弃本帧
        missing = i;
      }
    }

    if (missing != null) {
      final group = missing ~/ _fecGroup;
      final fecData = f.fec[group];
      if (fecData == null) return null; // 该组校验段也没收到
      final gStart = group * _fecGroup;
      var gEnd = gStart + _fecGroup;
      if (gEnd > f.segCnt) gEnd = f.segCnt;

      // XOR 还原丢失段
      final rec = Uint8List(fecData.length);
      rec.setAll(0, fecData);
      for (var i = gStart; i < gEnd; i++) {
        if (i == missing) continue;
        final s = f.segments[i];
        if (s == null) return null;
        for (var k = 0; k < s.length; k++) {
          rec[k] ^= s[k];
        }
      }
      // 只有最后一个数据段可能是短段
      final len =
          (missing == f.segCnt - 1) ? f.totalLen - missing * _segMax : _segMax;
      final cut = (len > 0 && len < rec.length) ? len : rec.length;
      f.segments[missing] = Uint8List.sublistView(rec, 0, cut);
    }

    var total = 0;
    for (var i = 0; i < f.segCnt; i++) {
      final s = f.segments[i];
      if (s == null) return null;
      total += s.length;
    }
    final out = Uint8List(total);
    var off = 0;
    for (var i = 0; i < f.segCnt; i++) {
      final s = f.segments[i]!;
      out.setRange(off, off + s.length, s);
      off += s.length;
    }
    return out;
  }

  void _onData(Datagram dg) {
    final data = dg.data;
    final srcIp = dg.address.address;
    _byteCount += data.length;
    if (data.length < 22 || data[0] != 0x48 || data[1] != 0x56) {
      // 非帧数据：板子的文本应答（VOK/VERR开头）
      final text = utf8.decode(data, allowMalformed: true).trim();
      if (text.startsWith('VOK') || text.startsWith('VERR')) {
        // 锁 IP 只信 UDP 数据报来源地址：比解析应答里的 ip= 可靠，
        // 可靠，探测并发时也不会把应答错配给刚发的下一个地址。
        _lastBoardSeenAt = DateTime.now();
        if (srcIp.isNotEmpty && (_discovering || _boardIp != srcIp)) {
          _lockBoard(srcIp, startStream: true);
          return;
        }
        if (!_autoStream) {
          final ip = _boardIp;
          if (ip != null) statusNotifier.value = '视觉板在线 $ip';
          return;
        }
        statusNotifier.value = '视觉板: ${_clip(text)}';
      }
      return;
    }

    final bd = ByteData.sublistView(data);
    final type = data[2];
    final flags = data[3];
    final isFec = (flags & 0x02) != 0;
    final frameSeq = bd.getUint32(8, Endian.little);
    final segIdx = bd.getUint16(12, Endian.little);
    final segCnt = bd.getUint16(14, Endian.little);
    final totalLen = bd.getUint32(16, Endian.little);
    final segLen = bd.getUint16(20, Endian.little);
    if (segCnt == 0 || segCnt > 4096) return;
    if (data.length < 22 + segLen) return;

    final key = (type << 32) | frameSeq;
    final pending = _pending.putIfAbsent(
      key,
      () => _PendingFrame(segCnt, totalLen, DateTime.now()),
    );
    final payload = Uint8List.sublistView(data, 22, 22 + segLen);
    if (isFec) {
      pending.fec[segIdx] = payload; // 校验段：组号 → XOR数据
    } else {
      pending.segments[segIdx] = payload;
    }

    final jpeg = _tryAssemble(pending);
    if (jpeg == null) {
      // 清理过期未拼完的帧（UDP丢段）
      if (_pending.length > 6) {
        final cutoff = DateTime.now().subtract(const Duration(seconds: 1));
        _pending.removeWhere(
          (_, f) =>
              f.createdAt.isBefore(cutoff) && f.segments.length < f.segCnt,
        );
      }
      return;
    }
    _pending.remove(key);

    if (type == 1) {
      // 收到画面即视为已连通（应答可能丢包）：按帧来源锁定 IP。
      // 板子可能已在推流（收到帧），此处不再补发 VSTART，避免重配传感器黑屏。
      _lastBoardSeenAt = DateTime.now();
      if (srcIp.isNotEmpty && (_discovering || _boardIp != srcIp)) {
        _lockBoard(srcIp, startStream: false);
      }
      _everGotFrame = true;
      _lastFrameAt = DateTime.now();
      frameNotifier.value = jpeg;
      _fpsCount++;
      final now = DateTime.now();
      if (now.difference(_fpsT0).inMilliseconds >= 1000) {
        final ms = now.difference(_fpsT0).inMilliseconds;
        fpsNotifier.value = (_fpsCount * 1000 / ms).round();
        kbpsNotifier.value = (_byteCount * 1000 / ms / 1024).round();
        _fpsCount = 0;
        _byteCount = 0;
        _fpsT0 = now;
      }
      statusNotifier.value = '图传中';
    } else if (type == 2) {
      photoNotifier.value = jpeg;
      statusNotifier.value = '照片已接收';
    }
  }
}

class _PendingFrame {
  final int segCnt;
  final int totalLen;
  final DateTime createdAt;
  final Map<int, Uint8List> segments = {};
  final Map<int, Uint8List> fec = {}; // 组号 → XOR校验数据

  _PendingFrame(this.segCnt, this.totalLen, this.createdAt);
}
