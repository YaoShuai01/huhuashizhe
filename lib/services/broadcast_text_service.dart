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
/// 发布后无需发版即可在下次点击播报时生效。离线时使用最近一次缓存或默认文案。
class BroadcastTextService {
  BroadcastTextService._() {
    textNotifier.value = LocalDatabase().get(_cacheKey) ?? defaultText;
  }

  static final BroadcastTextService instance = BroadcastTextService._();

  /// 默认文案（服务器未配置/未拉取到时使用）
  static const String defaultText = '检测到双霉病，检测到双霉病，已记录';
  static const String _cacheKey = 'broadcast_text';

  final ValueNotifier<String> textNotifier = ValueNotifier(defaultText);
  Timer? _timer;
  bool _fetching = false;

  String get text => textNotifier.value;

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
        final text = (map is Map ? map['text'] : null) as String?;
        if (text != null && text.trim().isNotEmpty) {
          textNotifier.value = text.trim();
          LocalDatabase().set(_cacheKey, text.trim());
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
