import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';

import '../core/constants/server_config.dart';
import '../data/local_database.dart';

/// 一键播报文本热更新服务
///
/// 电脑端发布工具 POST /schedule/admin/broadcast 把文本写到服务器静态目录
/// （webapps/ROOT/app/broadcast.json），手机端页面打开期间每 10 秒拉取一次，
/// 发布后无需发版即可生效。离线时使用最近一次缓存或默认文案。
///
/// 两个可编辑字段：
/// - [textNotifier]    播报内容：点击播报按钮朗读；识别时无论识别到什么都播这句
/// - [overlayNotifier] 左上角显示：识别界面左上角标签显示这段文字（空 = 显示真实识别结果）
/// - [warningNotifier] 预警列表显示：预警列表只显示这条写死内容（空 = 显示真实预警）
class BroadcastTextService {
  BroadcastTextService._() {
    textNotifier.value = LocalDatabase().get(_cacheKey) ?? defaultText;
    overlayNotifier.value = LocalDatabase().get(_overlayCacheKey) ?? '';
    warningNotifier.value = LocalDatabase().get(_warningCacheKey) ?? '';
  }

  static final BroadcastTextService instance = BroadcastTextService._();

  /// 默认播报文案（服务器未配置/未拉取到时使用）
  static const String defaultText = '检测到双霉病，检测到双霉病，已记录';
  static const String _cacheKey = 'broadcast_text';
  static const String _overlayCacheKey = 'broadcast_overlay';
  static const String _warningCacheKey = 'broadcast_warning';

  /// 播报内容
  final ValueNotifier<String> textNotifier = ValueNotifier(defaultText);

  /// 识别界面左上角显示文本（空 = 显示真实识别结果）
  final ValueNotifier<String> overlayNotifier = ValueNotifier('');

  /// 预警列表写死显示文本（空 = 显示真实预警）
  final ValueNotifier<String> warningNotifier = ValueNotifier('');

  Timer? _timer;
  bool _fetching = false;

  String get text => textNotifier.value;
  String get overlayText => overlayNotifier.value;
  String get warningText => warningNotifier.value;

  /// 预警列表最终显示文本：优先「预警列表显示」，未填则联动用「左上角显示」，
  /// 保证发布了演示内容后预警列表一定写死、不露出真实识别预警
  String get fixedWarningText =>
      warningText.isNotEmpty ? warningText : overlayText;

  /// 开始轮询（页面进入时调用；重复调用无副作用）
  void start() {
    if (_timer != null) return;
    _fetchOnce();
    _timer = Timer.periodic(const Duration(seconds: 10), (_) => _fetchOnce());
  }

  /// 停止轮询（页面退出时调用）
  void stop() {
    _timer?.cancel();
    _timer = null;
  }

  Future<void> _fetchOnce() async {
    if (_fetching) return;
    _fetching = true;
    HttpClient? client;
    try {
      client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
      final uri = Uri.parse(
          '$serverBaseUrl/app/broadcast.json?t=${DateTime.now().millisecondsSinceEpoch}');
      final req = await client.getUrl(uri);
      final res = await req.close().timeout(const Duration(seconds: 8));
      if (res.statusCode == 200) {
        final body = await res.transform(utf8.decoder).join();
        final map = jsonDecode(body);
        if (map is Map) {
          final text = (map['text'] as String?)?.trim();
          if (text != null && text.isNotEmpty) {
            textNotifier.value = text;
            LocalDatabase().set(_cacheKey, text);
          }
          final overlay = (map['overlay'] as String?)?.trim() ?? '';
          overlayNotifier.value = overlay;
          LocalDatabase().set(_overlayCacheKey, overlay);
          final warning = (map['warning'] as String?)?.trim() ?? '';
          warningNotifier.value = warning;
          LocalDatabase().set(_warningCacheKey, warning);
        }
      }
    } catch (_) {
      // 拉取失败保持现有文本（缓存/默认），不打断页面
    } finally {
      client?.close(force: true);
      _fetching = false;
    }
  }
}
