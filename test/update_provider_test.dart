// 更新检查回归测试：跨版本时必须直接拿到服务器上的最新版本，
// 不能把版本信息冻结在首次提示的那一版（否则 3.13.2 会先被要求升到 3.13.3）。
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:huhuashizhe/providers/update_provider.dart';
import 'package:huhuashizhe/services/update_service.dart';

class _FakeUpdateService extends UpdateService {
  _FakeUpdateService(this.version);

  /// 模拟服务器当前的最新版本
  String version;
  int checkCalls = 0;

  @override
  Future<(CheckResult, UpdateInfo?)> checkForUpdate() async {
    checkCalls++;
    return (
      CheckResult.hasUpdate,
      UpdateInfo(
        versionName: version,
        versionCode: 1,
        releaseNotes: '测试',
        downloadUrl: 'http://example.com/app.apk',
        publishedAt: DateTime(2026, 1, 1),
      ),
    );
  }
}

void main() {
  group('UpdateNotifier 跨版本检查', () {
    test('服务器连发多版时，再次检查直接拿到最新版而不是首次提示的旧版', () async {
      final fake = _FakeUpdateService('3.13.3');
      final container = ProviderContainer(
        overrides: [updateServiceProvider.overrideWithValue(fake)],
      );
      addTearDown(container.dispose);

      final notifier = container.read(updateProvider.notifier);

      // 3.13.2 时检查，服务器最新是 3.13.3
      await notifier.checkForUpdate();
      expect(container.read(updateProvider).updateInfo?.versionName, '3.13.3');
      expect(notifier.shouldAutoPrompt(), isTrue);

      // 用户点了「下次再说」，只关弹窗，不重新检查
      notifier.markPrompted();

      // 服务器又发了 3.13.4，再次检查必须直接看到 3.13.4
      fake.version = '3.13.4';
      await notifier.checkForUpdate();
      expect(container.read(updateProvider).updateInfo?.versionName, '3.13.4');
      // 新版本还没提示过，需要再次自动弹窗
      expect(notifier.shouldAutoPrompt(), isTrue);
    });

    test('同一版本只自动提示一次，回前台重查不会重复弹窗', () async {
      final fake = _FakeUpdateService('3.13.4');
      final container = ProviderContainer(
        overrides: [updateServiceProvider.overrideWithValue(fake)],
      );
      addTearDown(container.dispose);

      final notifier = container.read(updateProvider.notifier);
      await notifier.checkForUpdate();
      notifier.markPrompted();
      expect(notifier.shouldAutoPrompt(), isFalse);

      await notifier.checkForUpdate();
      expect(container.read(updateProvider).status, UpdateStatus.updateAvailable);
      expect(notifier.shouldAutoPrompt(), isFalse);
      // 已经提示过的版本也应该重新查服务器，而不是直接跳过
      expect(fake.checkCalls, 2);
    });
  });
}
