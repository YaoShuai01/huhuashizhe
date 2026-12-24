import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// ESP32-P4 图传 → 本机 HTTP 中转（协议与 tools/live_view.py 完全一致）。
///
/// 链路：P4（采集+H264）→ SPI → S3 协处理器 → WiFi → 本机
///   P4 与 S3 走 ESP-Hosted，S3 作为网卡；两者连飞控 AP（HuHuaShiZhe-Drone）。
///
/// 协议（16 字节头，小端）：
///   magic(2)=0xCAFE | frame_id(4) | frag_idx(2) | frag_total(2) |
///   frame_bytes(4) | chunk_bytes(2)
/// 分片 1472 字节；最后一片（idx = frag_total-1）是 XOR 校验片，
/// 可恢复任意 1 片丢失（实测分片丢 1.3%，缺 1 片整帧作废 → 整帧丢 8.7%，FEC 后 0%）。
///
/// 本类重组出完整帧后，通过 127.0.0.1 的 HTTP 流交给 FVP 解码。
class H264UdpRelay {
  H264UdpRelay({String? initialIp, this.onBoardIp})
    : _cachedIp = initialIp,
      _boardIp = initialIp;

  /// 发现（或地址变更）时回调，供调用方持久化缓存
  final void Function(String ip)? onBoardIp;

  static const int udpPort = 5000; // P4 的 UDP 服务端口
  static const int _hdrLen = 16;
  static const int _segMax = 1472;
  // 队列只保留最新一帧，HTTP 端消费慢时直接覆盖旧帧。
  // FVP/MDK 的 setBufferRange(drop:true) 只丢「非关键帧」，而 P4 是 GOP=1
  // 每帧都是 IDR，MDK 没有可丢的帧 → 缓冲只增不减，延迟越跑越大。
  // 必须在帧级丢旧帧，送到解码器的永远是最新帧，延迟有硬上限。
  static const int _magic = 0xCAFE;

  RawDatagramSocket? _udp;
  HttpServer? _http;
  Timer? _hello;
  Timer? _statsTimer;
  HttpResponse? _client;

  final List<Uint8List> _queue = [];

  // 分片重组：按 frame_id 并发收集（UDP 会乱序，不能假定一次只有一帧在途）
  final Map<int, _Frame> _frags = {};

  String? _boardIp; // 发现的 P4 地址
  String? _cachedIp; // 上次成功的地址，reset 后优先试它
  int _lastHvMs = 0; // 最近一次收到 HV 包的时间（ms）
  // P4 超过这么久没发包就认为它掉线/换了 IP，恢复扫描。
  // 原 3 秒容易因 WiFi 抖动误判重扫；5 秒宽限更稳。
  static const int _boardStaleMs = 5000;

  /// 启动/reset 后给缓存 IP 的首包宽限（期间不扫全网段）
  static const int _cachedGraceMs = 2500;

  /// 近端候选：DHCP 通常先发 .2~.16，短扫一轮比 253 包全发快且安静
  static const List<String> _nearTargets = [
    '192.168.4.2',
    '192.168.4.3',
    '192.168.4.4',
    '192.168.4.5',
    '192.168.4.6',
    '192.168.4.7',
    '192.168.4.8',
    '192.168.4.9',
    '192.168.4.10',
    '192.168.4.11',
    '192.168.4.12',
    '192.168.4.13',
    '192.168.4.14',
    '192.168.4.15',
    '192.168.4.16',
  ];
  static final List<String> _fullTargets = List.unmodifiable([
    for (int i = 2; i <= 254; i++) '192.168.4.$i',
  ]);

  int _sweepCount = 0; // 扫描轮数
  int _sweepStage = 0; // 0=未扫 1=近端已扫 2+=全段已扫（退避中）
  int _fullMisses = 0; // 全段连续未命中次数（决定退避时长）
  int _nextSweepMs = 0; // 下一次允许扫描的时刻
  int _lastHelloMs = 0; // 单播 HELLO 节流（已发现时 1 秒一次）

  int droppedNals = 0;
  int fecRecovered = 0;
  int missingSegDrops = 0;
  int queueDrops = 0;
  int receivedBytes = 0;
  int nalCount = 0;
  int rxBytes = 0;
  int rxPackets = 0;
  int packetsPerSec = 0;
  int bytesPerSec = 0;
  int _lastBytes = 0;
  int _lastPackets = 0;
  bool wifiLockHeld = false;

  static const MethodChannel _wifiChannel = MethodChannel(
    'com.huhuashizhe/wifi',
  );

  String get localUrl => 'http://127.0.0.1:${_http!.port}/live.h264';

  /// 最近 3 秒是否收到 P4 的视频包（白名单判断自动回退）
  bool get hasSignal =>
      _lastHvMs > 0 && DateTime.now().millisecondsSinceEpoch - _lastHvMs < 3000;
  String? get boardIp => _boardIp;

  /// 加载页实时显示，便于判断是没收到数据还是解码问题
  String get statsText =>
      '入 ${(bytesPerSec / 1024).toStringAsFixed(0)} KB/s · '
      '${(bytesPerSec * 8 / 1000).toStringAsFixed(0)} kbps · '
      '包 $packetsPerSec/s\n'
      '帧 $nalCount · FEC 恢复 $fecRecovered · 丢 $droppedNals'
      '（凑不齐 $missingSegDrops / 队列 $queueDrops）· '
      'WiFi锁 ${wifiLockHeld ? '开' : '关'} · '
      'P4 ${_boardIp ?? '未发现'}';

  Future<void> start() async {
    // 关掉手机 WiFi 省电，否则下行被 DTIM 缓冲限制在 2Mbps 左右，图传必然丢帧
    try {
      wifiLockHeld =
          await _wifiChannel.invokeMethod<bool>('acquireWifiLock') == true;
    } catch (_) {
      wifiLockHeld = false;
    }
    _http = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    _http!.listen(_handle, onError: (Object _) {});
    _udp = await RawDatagramSocket.bind(InternetAddress.anyIPv4, udpPort);
    _udp!.listen(_onSocket);
    if (_cachedIp != null) {
      // 给缓存 IP 一个首包宽限期：直接命中就不用扫全网段
      _lastHvMs =
          DateTime.now().millisecondsSinceEpoch -
          _boardStaleMs +
          _cachedGraceMs;
    }
    _hello = Timer.periodic(
      const Duration(milliseconds: 250),
      (_) => _sendHello(),
    );
    _statsTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      bytesPerSec = rxBytes - _lastBytes;
      _lastBytes = rxBytes;
      packetsPerSec = rxPackets - _lastPackets;
      _lastPackets = rxPackets;
    });
    _sendHello();
  }

  Future<void> dispose() async {
    _hello?.cancel();
    _hello = null;
    _statsTimer?.cancel();
    _statsTimer = null;
    _client = null;
    _udp?.close();
    _udp = null;
    try {
      await _http?.close(force: true);
    } catch (_) {}
    _http = null;
    _queue.clear();
    try {
      await _wifiChannel.invokeMethod('releaseWifiLock');
    } catch (_) {}
    wifiLockHeld = false;
  }

  /// 切回前台时调用：丢掉所有积压，从最新帧重新开始。
  ///
  /// app 切到后台时 Dart isolate 被系统降频/暂停，但内核 UDP 缓冲还在收包。
  /// 切回时如果不清理，几百毫秒到几秒的旧帧会一次性涌进来，
  /// 表现为「画面延迟突然变长好几秒」。
  void reset() {
    _frags.clear();
    _queue.clear();
    // P4 可能已经掉线重连换了 IP（DHCP 漂移），先试缓存 IP 再回退扫描
    _boardIp = _cachedIp;
    _lastHvMs =
        _cachedIp != null
            ? DateTime.now().millisecondsSinceEpoch -
                _boardStaleMs +
                _cachedGraceMs
            : 0;
    _sweepStage = 0;
    _fullMisses = 0;
    _nextSweepMs = 0;
    _lastHelloMs = 0;
    // 把内核缓冲里积压的数据报全部读掉丢弃
    final s = _udp;
    if (s != null) {
      int drained = 0;
      while (s.receive() != null) {
        drained++;
        if (drained > 20000) break; // 防御：避免极端情况死循环
      }
      if (drained > 0) {
        debugPrint('[H264Relay] reset: 丢弃 $drained 个积压包');
      }
    }
  }

  /// HELLO：P4 收到就记录本机地址，之后单播发视频过来。
  ///
  /// 本机 IP 不固定（飞控 AP 的 DHCP），所以先全网段扫一遍。
  /// live_view.py 是命令行传 P4 的 IP；这里改成主动发现，免去手输。
  /// 扫描分三档：缓存 IP → 近端 .2~.16 → 全段 .2~.254，全段连续
  /// 未命中时按 1s/2s/4s 退避，避免每秒 253 个包持续打满 AP。
  void _sendHello() {
    final s = _udp;
    if (s == null) return;
    final now = DateTime.now().millisecondsSinceEpoch;
    final hello = Uint8List.fromList(const [0x48]); // "H"
    try {
      final ip = _boardIp;
      final stale = ip != null && now - _lastHvMs > _boardStaleMs;
      if (ip != null && !stale) {
        // 已发现：每秒单播一次 HELLO 保持 P4 记录本机地址（250ms tick 节流）
        if (now - _lastHelloMs >= 1000) {
          _lastHelloMs = now;
          s.send(hello, InternetAddress(ip), udpPort);
        }
        return;
      }
      if (ip != null) {
        // 超时宽限：继续向旧 IP 试一次（可能只是短暂丢包）
        if (now - _lastHelloMs >= 1000) {
          _lastHelloMs = now;
          try {
            s.send(hello, InternetAddress(ip), udpPort);
          } catch (_) {}
        }
      }
      if (now < _nextSweepMs) return;
      final List<String> targets;
      if (_sweepStage == 0) {
        targets = _nearTargets;
        _sweepStage = 1;
        _nextSweepMs = now + 300;
      } else {
        targets = _fullTargets;
        _fullMisses++;
        final delay =
            _fullMisses >= 3 ? 4000 : (_fullMisses == 2 ? 2000 : 1000);
        _nextSweepMs = now + delay;
      }
      for (final t in targets) {
        s.send(hello, InternetAddress(t), udpPort);
      }
      _sweepCount++;
      if (_sweepCount == 5 || (_sweepCount > 5 && _sweepCount % 5 == 0)) {
        debugPrint(
          '[H264Relay] 扫描 192.168.4.x 未发现 P4（第 $_sweepCount 轮），'
          '请确认 P4 已连飞控 AP',
        );
      }
    } catch (_) {}
  }

  /// 是否是 P4 的 HV 视频心跳包（16 字节头 + 至少 1 字节载荷，magic=0xCAFE）。
  /// 不能用一个包是否"能收到"来判断对方是 P4：HELLO 扫描会命中手机自己的
  /// IP（192.168.4.x），自己发的 1 字节 HELLO 会回到本机 socket。
  bool _isHvPacket(Uint8List d) {
    if (d.length < _hdrLen + 1) return false;
    return ByteData.sublistView(d).getUint16(0, Endian.little) == _magic;
  }

  void _onSocket(RawSocketEvent event) {
    if (event != RawSocketEvent.read) return;
    final s = _udp;
    if (s == null) return;
    Datagram? dg;
    while ((dg = s.receive()) != null) {
      // 只把真正符合 HV 协议的对端锁成 P4。之前收到任何包（含自己发的
      // HELLO）就锁定，手机 IP 通常就在 192.168.4.2~254 的扫描段里，
      // 于是 _boardIp 被锁成手机自己，之后不再全网段扫描，P4 永远收不到
      // HELLO → 一帧都收不到，界面上所有统计都是 0。
      if (_isHvPacket(dg!.data)) {
        final from = dg.address.address;
        _lastHvMs = DateTime.now().millisecondsSinceEpoch;
        _sweepStage = 0;
        _fullMisses = 0;
        _nextSweepMs = 0;
        _sweepCount = 0;
        if (_boardIp != from) {
          _boardIp = from;
          _cachedIp = from;
          debugPrint('[H264Relay] 发现 P4: $_boardIp');
          onBoardIp?.call(from);
        }
        _onPacket(dg.data);
      }
    }
  }

  void _onPacket(Uint8List d) {
    if (!_isHvPacket(d)) return;

    final bd = ByteData.sublistView(d);

    final fid = bd.getUint32(2, Endian.little);
    final fi = bd.getUint16(6, Endian.little);
    final ft = bd.getUint16(8, Endian.little);
    final fb = bd.getUint32(10, Endian.little);
    final cb = bd.getUint16(14, Endian.little);
    if (ft < 2 || fb == 0 || fb > 1000000 || cb == 0) return;
    if (d.length < _hdrLen + cb) return;

    rxBytes += cb;
    rxPackets++;

    final fr = _frags.putIfAbsent(fid, () => _Frame(ft, fb));
    if (fr.done) return;
    if (fr.parts.containsKey(fi)) return; // 重复分片
    fr.parts[fi] = Uint8List.sublistView(d, _hdrLen, _hdrLen + cb);

    // 数据片数 = ft - 1（最后一片是 XOR 校验片）
    final nd = ft - 1;
    if (fr.isComplete && !fr.done) {
      _finish(fid, fr, recovered: false);
    } else if (fr.parts.length == ft - 1 && fr.parts.containsKey(nd)) {
      // 缺 1 个数据片，用校验片恢复
      final miss = <int>[];
      for (int i = 0; i < nd; i++) {
        if (!fr.parts.containsKey(i)) miss.add(i);
      }
      if (miss.length == 1) {
        _recoverXor(fr, miss[0], nd, fb);
        if (fr.isComplete) _finish(fid, fr, recovered: true);
      } else if (miss.length > 1) {
        fr.done = true;
        _frags.remove(fid);
        droppedNals++;
        missingSegDrops++;
      }
    }

    // 防止长期凑不齐的残帧堆积
    if (_frags.length > 24) {
      final oldest = _frags.keys.reduce((a, b) => a < b ? a : b);
      final f = _frags.remove(oldest);
      if (f != null && !f.done) {
        droppedNals++;
        missingSegDrops++;
      }
    }
  }

  /// XOR 恢复：校验片 = 所有数据片按字节异或（数据片不足 _segMax 的补 0）。
  void _recoverXor(_Frame fr, int missing, int nd, int frameBytes) {
    final fec = fr.parts[nd]!;
    final rl = _segMax;
    final acc = Uint8List(rl)..setRange(0, fec.length, fec);
    for (int i = 0; i < nd; i++) {
      if (i == missing) continue;
      final p = fr.parts[i];
      if (p == null) continue;
      for (int k = 0; k < p.length && k < rl; k++) {
        acc[k] ^= p[k];
      }
    }
    // 最后一片的真实长度 = 总长 - 前面所有整片
    final isLast = (missing == nd - 1);
    final realLen = isLast ? (frameBytes - (nd - 1) * _segMax) : rl;
    fr.parts[missing] = Uint8List.sublistView(acc, 0, realLen.clamp(0, rl));
    fecRecovered++;
  }

  void _finish(int fid, _Frame fr, {required bool recovered}) {
    fr.done = true;
    _frags.remove(fid);

    receivedBytes += fr.frameBytes;
    nalCount++;
    // 帧级丢旧：只保留最新一帧，覆盖掉还没被 HTTP 端取走的旧帧。
    if (_queue.isNotEmpty) {
      _queue.clear();
      droppedNals++;
      queueDrops++;
    }
    _queue.add(fr.assemble());
  }

  Future<void> _handle(HttpRequest req) async {
    final res = req.response;
    if (req.uri.path != '/live.h264') {
      res.statusCode = HttpStatus.notFound;
      await res.close();
      return;
    }
    // 播放器重连时新连接顶掉旧连接
    final old = _client;
    _client = res;
    if (old != null) {
      try {
        await old.close();
      } catch (_) {}
    }

    res.statusCode = 200;
    res.headers.contentType = ContentType('video', 'h264');
    res.headers.set('Cache-Control', 'no-cache');
    res.bufferOutput = false;
    try {
      while (identical(_client, res)) {
        if (_queue.isEmpty) {
          await Future<void>.delayed(const Duration(milliseconds: 10));
          continue;
        }
        // 取最新帧：若积压多帧只发最后一张（旧帧已在 _finish 丢弃，
        // 这里再取末尾兜底，确保送到解码器的永远是最新画面）。
        final frame = _queue.removeLast();
        _queue.clear();
        res.add(frame);
        await res.flush();
      }
    } catch (_) {
      // 播放器断开
    } finally {
      if (identical(_client, res)) _client = null;
      try {
        await res.close();
      } catch (_) {}
    }
  }
}

/// 一帧的分片收集状态
class _Frame {
  _Frame(this.total, this.frameBytes);

  final int total; // 总分片数（含 1 个 XOR 校验片）
  final int frameBytes; // 整帧字节数
  final Map<int, Uint8List> parts = {};
  bool done = false;

  int get dataCount => total - 1;

  /// 数据片是否全部到齐
  bool get isComplete {
    for (int i = 0; i < dataCount; i++) {
      if (!parts.containsKey(i)) return false;
    }
    return true;
  }

  /// 拼出整帧
  Uint8List assemble() {
    final out = Uint8List(frameBytes);
    int off = 0;
    for (int i = 0; i < dataCount; i++) {
      final p = parts[i]!;
      final n = (frameBytes - off) < p.length ? (frameBytes - off) : p.length;
      if (n <= 0) break;
      out.setRange(off, off + n, p);
      off += n;
    }
    return out;
  }
}
