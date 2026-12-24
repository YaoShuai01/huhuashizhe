import 'dart:async';
import 'package:flutter/material.dart';
import 'package:fvp/fvp.dart' as fvp;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'core/accessibility/elder_care_controller.dart';
import 'core/accessibility/elder_care_reader.dart';
import 'core/accessibility/elder_care_scope.dart';
import 'core/layout/tablet_layout.dart';
import 'core/theme/app_theme.dart';
import 'core/router/app_router.dart';
import 'data/local_database.dart';
import 'features/auth/data/auth_session.dart';
import 'features/forum/data/forum_api_repository.dart';
import 'features/forum/forum_scope.dart';
import 'providers/device_provider.dart';
import 'providers/tablet_layout_provider.dart';
import 'providers/theme_provider.dart';
import 'providers/update_provider.dart';
import 'services/ai_suggestion_worker.dart';
import 'services/model_hotupdate_service.dart';
import 'services/schedule_service.dart';
import 'services/voice_service.dart';
import 'services/wifi_service.dart';
import 'widgets/update_dialog.dart';
import 'widgets/splash_page.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // 图传走 FVP(FFmpeg) 后端，低延迟播放飞控转发的裸 H.264
  // lowLatency: 1 只关 ffmpeg 缓冲、不设上限，播放器会无限攒帧 → 延时越积越高；
  // 2 才会限制缓冲时长并在落后时丢旧帧（实时流必需）
  fvp.registerWith(options: {'lowLatency': 2});
  // 启动初始化加固：本地数据或登录态异常时不阻断启动（v3.14.6 起）
  try {
    await LocalDatabase().init(); // 初始化本地数据持久化
    AuthSession.instance.restore(); // 恢复上次登录的账号
  } catch (e, stack) {
    debugPrint('启动初始化失败（继续进入首页）：$e\n$stack');
  }
  unawaited(VoiceService.instance.init()); // 语音播报预热（系统TTS，不阻塞启动）
  AiSuggestionWorker().start(); // 生长检测AI建议：启动离线补全监听
  // 模型热更新：联网后静默检查/下载新模型（不阻塞启动，可重入安全）
  unawaited(ModelHotupdateService.instance.checkAndDownload());
  // 轮协静默同步：已登录用户联网后自动拉取最新轮协并重排本地提醒
  unawaited(ScheduleService.instance.syncSilently());
  // 论坛：启动时静默拉取服务器帖子，失败不影响其他功能
  unawaited(defaultForumApiRepository.refresh().catchError((_) {}));
  runApp(
    ProviderScope(
      child: ForumScope(
        repository: defaultForumApiRepository,
        child: const HuHuaShiZheApp(),
      ),
    ),
  );
}

class HuHuaShiZheApp extends ConsumerStatefulWidget {
  const HuHuaShiZheApp({super.key});

  @override
  ConsumerState<HuHuaShiZheApp> createState() => _HuHuaShiZheAppState();
}

class _HuHuaShiZheAppState extends ConsumerState<HuHuaShiZheApp> {
  bool _showSplash = true;

  @override
  void initState() {
    super.initState();
    // 闪屏页显示1.5秒后切换到主应用
    Timer(const Duration(milliseconds: 1500), () {
      if (mounted) {
        setState(() => _showSplash = false);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    // 主题模式来自设置页开关；跟随系统时由 platformBrightness 决定明暗。
    final themeMode = ref.watch(themeModeProvider);
    // 平板布局开关（缺省关闭）；是否真正生效还要看屏幕方向与尺寸。
    final tabletLayoutEnabled = ref.watch(tabletLayoutEnabledProvider);

    // 闪屏和主界面共用同一个 MaterialApp，避免夜间启动时白底闪一下。
    if (_showSplash) {
      return MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: AppTheme.lightTheme,
        darkTheme: AppTheme.darkTheme,
        themeMode: themeMode,
        home: const SplashPage(),
      );
    }
    return ElderCareScope(
      controller: elderCareController,
      child: _UpdateChecker(
        child: MaterialApp.router(
          title: '云端田哨',
          debugShowCheckedModeBanner: false,
          theme: AppTheme.lightTheme,
          darkTheme: AppTheme.darkTheme,
          themeMode: themeMode,
          routerConfig: appRouter,
          builder: (context, child) {
            // 老年关怀模式：全局放大小字号，并开启长按板块朗读
            final elderCare = ElderCareScope.of(context);
            final mediaQuery = MediaQuery.of(context);
            final systemFactor = mediaQuery.textScaler.scale(16) / 16;
            final factor = systemFactor *
                (elderCare.enabled ? ElderCareController.textScaleFactor : 1.0);
            final content = MediaQuery(
              data: mediaQuery.copyWith(
                textScaler:
                    TextScaler.linear(factor.clamp(0.8, elderCare.enabled ? 1.6 : 1.2)),
              ),
              child: child!,
            );
            return LayoutScope(
              enabled: tabletLayoutEnabled,
              child: elderCare.enabled
                  ? ElderCareReader(child: content)
                  : content,
            );
          },
        ),
      ),
    );
  }
}

class _UpdateChecker extends ConsumerStatefulWidget {
  final Widget child;
  const _UpdateChecker({required this.child});

  @override
  ConsumerState<_UpdateChecker> createState() => _UpdateCheckerState();
}

class _UpdateCheckerState extends ConsumerState<_UpdateChecker> with WidgetsBindingObserver {
  /// 上一次无人机 WiFi 连接状态；null 表示尚未收到初始状态
  bool? _lastDroneConnected;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _checkUpdate();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // 应用从后台回到前台时自动刷新
    if (state == AppLifecycleState.resumed) {
      _checkUpdate();
      unawaited(ScheduleService.instance.syncSilently());
      // 后台期间定时器被挂起，回前台立即补拉一次消息提醒
      unawaited(defaultForumApiRepository.loadMessages().catchError((_) {}));
    }
  }

  void _checkUpdate() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        ref.read(updateProvider.notifier).checkForUpdate();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    ref.watch(updateProvider);
    ref.listen<UpdateState>(updateProvider, (prev, next) {
      // 检测到新版本时，使用根导航器的context弹出更新对话框。
      // 是否自动弹窗只看"这个版本是否已提示过"，不看状态迁移：
      // 回前台重查会刷新版本信息，服务器发了更新的版本时要能再次提示。
      if (next.status != UpdateStatus.updateAvailable) return;
      final notifier = ref.read(updateProvider.notifier);
      if (!notifier.shouldAutoPrompt()) return;
      notifier.markPrompted();
      // 延迟一帧确保MaterialApp已完全构建
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (rootNavigatorKey.currentContext != null && mounted) {
          UpdateDialog.show(rootNavigatorKey.currentContext!);
        }
      });
    });

    // 无人机 WiFi 连接成功播报：只在“未连接 → 已连接”时触发，
    // 打开遥控页或 App 启动时已连接都不会误播。
    ref.listen<AsyncValue<WifiStatus>>(deviceStatusProvider, (prev, next) {
      final status = next.valueOrNull;
      if (status == null) return;
      final connected = status.isConnected;
      if (_lastDroneConnected == false && connected) {
        VoiceService.instance.speak(
          '飞机连接成功',
          priority: VoicePriority.status,
          dedup: const Duration(seconds: 10),
        );
      }
      _lastDroneConnected = connected;
    });
    return widget.child;
  }
}