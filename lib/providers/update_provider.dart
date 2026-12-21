import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../services/update_service.dart';

final updateServiceProvider = Provider<UpdateService>((ref) => UpdateService());
final updateProvider =
    StateNotifierProvider<UpdateNotifier, UpdateState>(UpdateNotifier.new);

enum UpdateStatus { idle, checking, updateAvailable, downloading, downloaded, error, upToDate, noRelease }

class UpdateState {
  final UpdateStatus status;
  final double progress;
  final UpdateInfo? updateInfo;
  final String errorMessage;

  /// 是否处于后台下载模式（进度条显示在版本信息页，不弹对话框）
  final bool background;

  const UpdateState({
    this.status = UpdateStatus.idle,
    this.progress = 0,
    this.updateInfo,
    this.errorMessage = '',
    this.background = false,
  });

  UpdateState copyWith({
    UpdateStatus? status,
    double? progress,
    UpdateInfo? updateInfo,
    String? errorMessage,
    bool? background,
  }) {
    return UpdateState(
      status: status ?? this.status,
      progress: progress ?? this.progress,
      updateInfo: updateInfo ?? this.updateInfo,
      errorMessage: errorMessage ?? this.errorMessage,
      background: background ?? this.background,
    );
  }
}

class UpdateNotifier extends StateNotifier<UpdateState> {
  final Ref ref;

  /// 已经自动弹窗提示过的版本号。
  ///
  /// 只用来给自动弹窗去重：同一个版本不重复打扰，
  /// 但每次检查都必须重新向服务器要最新版本，不能把版本信息冻结在首次提示的那一版，
  /// 否则跳了几个版本的用户会被要求先装中间版本、再装最新版本。
  String? _promptedVersion;

  UpdateNotifier(this.ref) : super(const UpdateState());

  /// 当前拿到的版本是否还没自动提示过
  bool shouldAutoPrompt() {
    final version = state.updateInfo?.versionName ?? '';
    return version.isNotEmpty && version != _promptedVersion;
  }

  /// 记录当前版本已自动提示过
  void markPrompted() {
    final version = state.updateInfo?.versionName ?? '';
    if (version.isNotEmpty) _promptedVersion = version;
  }

  Future<void> checkForUpdate() async {
    // 下载进行中/正在检查时跳过，避免打断下载进度或并发请求
    if (state.status == UpdateStatus.downloading ||
        state.status == UpdateStatus.checking) {
      return;
    }

    // 已有待处理版本（待更新/已下载）时不切到 checking，避免正在显示的弹窗闪一下；
    // 但依然要重新查询服务器，保证拿到的始终是线上最新版本
    final pending = state.status == UpdateStatus.updateAvailable ||
        state.status == UpdateStatus.downloaded;
    if (!pending) {
      state = state.copyWith(status: UpdateStatus.checking);
    }

    final service = ref.read(updateServiceProvider);
    final (result, info) = await service.checkForUpdate();
    switch (result) {
      case CheckResult.hasUpdate:
        final latest = info?.versionName ?? '';
        if (state.status == UpdateStatus.downloaded &&
            latest == state.updateInfo?.versionName) {
          // 已下载的就是线上最新版，保持"下载完成"状态，不重复下载
          return;
        }
        state = state.copyWith(
          status: UpdateStatus.updateAvailable,
          updateInfo: info,
        );
      case CheckResult.upToDate:
        if (pending) return;
        state = state.copyWith(status: UpdateStatus.upToDate, updateInfo: info);
      case CheckResult.noRelease:
        if (pending) return;
        state = state.copyWith(status: UpdateStatus.noRelease);
      case CheckResult.networkError:
        // 网络抖动时保留已提示的更新信息，不清空、不打断用户
        if (pending) return;
        state = state.copyWith(
          status: UpdateStatus.error,
          errorMessage: '网络连接失败，请检查网络后重试',
        );
    }
  }

  /// 开始下载。[background]=true 时进入后台模式：
  /// 下载继续进行，进度显示在版本信息页，完成后仍自动拉起系统安装器
  Future<void> startDownload({bool background = false}) async {
    final info = state.updateInfo;
    if (info == null || info.downloadUrl.isEmpty) {
      state = state.copyWith(
        status: UpdateStatus.error,
        errorMessage: '未找到下载资源，请稍后重试',
      );
      return;
    }

    state = state.copyWith(
      status: UpdateStatus.downloading,
      progress: 0,
      background: background,
    );

    final service = ref.read(updateServiceProvider);
    final success = await service.downloadUpdate(
      info.downloadUrl,
      (received, total) {
        if (total > 0) {
          state = state.copyWith(progress: received / total);
        }
      },
    );

    if (success) {
      state = state.copyWith(status: UpdateStatus.downloaded, progress: 1.0);
      // 下载完成后自动拉起系统安装器，无需用户点击
      await service.installUpdate(service.downloadPath);
    } else {
      state = state.copyWith(
        status: UpdateStatus.error,
        errorMessage: '下载失败：服务器暂不可用，请稍后重试或切换网络',
      );
    }
  }

  /// 下载中切换为后台模式：下载继续，进度条显示在版本信息页
  void switchToBackground() {
    if (state.status == UpdateStatus.downloading) {
      state = state.copyWith(background: true);
    }
  }

  void dismiss() {
    state = const UpdateState();
  }

  void reset() {
    state = const UpdateState();
  }
}
