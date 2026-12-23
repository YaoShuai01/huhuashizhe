import 'dart:io';
import 'dart:typed_data';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:image/image.dart' as img;
import 'package:permission_handler/permission_handler.dart';
import 'package:zxing2/qrcode.dart';

import '../../../core/theme/app_theme.dart';
import '../models/prescription_models.dart';
import '../services/prescription_store.dart';
import 'prescription_page.dart';

/// 扫描处方单二维码（主页右上角入口）
///
/// 用工程已有的 camera 插件拍照，再用纯 Dart 的 zxing2 解码。
/// 不引入 MLKit/CameraX 原生库：mobile_scanner 会带进 CameraX 1.3.3，
/// 与 camera_android_camerax 依赖的 CameraX 1.5.0-beta01 冲突，
/// 实测导致 MainActivity 启动时 CameraX 初始化 NPE 闪退。
class PrescriptionScanPage extends StatefulWidget {
  const PrescriptionScanPage({super.key});

  @override
  State<PrescriptionScanPage> createState() => _PrescriptionScanPageState();
}

class _PrescriptionScanPageState extends State<PrescriptionScanPage>
    with WidgetsBindingObserver {
  CameraController? _camera;
  bool _initializing = true;
  bool _decoding = false;
  bool _torchOn = false;
  String _error = '';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _startCamera();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _camera?.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final camera = _camera;
    if (camera == null || !camera.value.isInitialized) return;
    try {
      if (state == AppLifecycleState.inactive) {
        _camera = null;
        camera.dispose();
      } else if (state == AppLifecycleState.resumed) {
        _startCamera();
      }
    } catch (_) {}
  }

  Future<void> _startCamera() async {
    if (mounted) {
      setState(() {
        _initializing = true;
        _error = '';
      });
    }
    var status = await Permission.camera.status;
    if (!status.isGranted) status = await Permission.camera.request();
    if (!status.isGranted) {
      if (!mounted) return;
      setState(() {
        _initializing = false;
        _error = '需要相机权限才能扫描处方单二维码';
      });
      return;
    }
    try {
      final cameras = await availableCameras();
      if (cameras.isEmpty) {
        if (!mounted) return;
        setState(() {
          _initializing = false;
          _error = '设备没有可用的摄像头';
        });
        return;
      }
      final back =
          cameras.where((c) => c.lensDirection == CameraLensDirection.back);
      final desc = back.isNotEmpty ? back.first : cameras.first;
      final controller = CameraController(
        desc,
        ResolutionPreset.high,
        enableAudio: false,
      );
      await controller.initialize();
      if (!mounted) {
        await controller.dispose();
        return;
      }
      setState(() {
        _camera = controller;
        _initializing = false;
      });
    } catch (e) {
      debugPrint('[Scan] 相机启动失败: $e');
      if (!mounted) return;
      setState(() {
        _initializing = false;
        _error = '相机启动失败，请重试';
      });
    }
  }

  Future<void> _toggleTorch() async {
    final camera = _camera;
    if (camera == null) return;
    try {
      _torchOn = !_torchOn;
      await camera.setFlashMode(_torchOn ? FlashMode.torch : FlashMode.off);
      if (mounted) setState(() {});
    } catch (_) {
      _torchOn = false;
      if (mounted) setState(() {});
    }
  }

  Future<void> _capture() async {
    final camera = _camera;
    if (camera == null || _decoding || !camera.value.isInitialized) return;
    setState(() => _decoding = true);
    try {
      final file = await camera.takePicture();
      final bytes = await File(file.path).readAsBytes();
      final raw = _decodeQr(bytes);
      if (!mounted) return;
      if (raw == null) {
        _toast('没识别到二维码，请把处方单右上角二维码放进取景框再拍一张');
        return;
      }
      final data = PrescriptionData.tryParse(raw);
      if (data == null) {
        _toast('这不是处方单二维码');
        return;
      }
      _showResultSheet(data);
    } catch (e) {
      debugPrint('[Scan] 拍照识别失败: $e');
      if (mounted) _toast('识别失败，请重试');
    } finally {
      if (mounted) setState(() => _decoding = false);
    }
  }

  /// 纯 Dart 解码二维码：缩放后按 0/90/180/270 度依次尝试，兼容拍照方向
  String? _decodeQr(Uint8List bytes) {
    var image = img.decodeImage(bytes);
    if (image == null) return null;
    final maxSide = image.width > image.height ? image.width : image.height;
    if (maxSide > 1400) {
      final scale = 1400 / maxSide;
      image = img.copyResize(
        image,
        width: (image.width * scale).round(),
        height: (image.height * scale).round(),
      );
    }
    for (var turn = 0; turn < 4; turn++) {
      final current = turn == 0 ? image! : img.copyRotate(image!, angle: 90);
      final pixels = Int32List(current.width * current.height);
      var i = 0;
      for (final p in current) {
        pixels[i++] =
            (0xff << 24) | (p.r.toInt() << 16) | (p.g.toInt() << 8) | p.b.toInt();
      }
      try {
        final source =
            RGBLuminanceSource(current.width, current.height, pixels);
        final bitmap = BinaryBitmap(HybridBinarizer(source));
        return QRCodeReader().decode(bitmap).text;
      } catch (_) {
        // 换一个方向再试
      }
      image = current;
    }
    return null;
  }

  void _toast(String text) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(text),
        duration: const Duration(seconds: 2),
        behavior: SnackBarBehavior.floating,
      ),
    );
  }

  void _showResultSheet(PrescriptionData data) {
    final camera = _camera;
    try {
      camera?.pausePreview();
    } catch (_) {}

    void resume() {
      try {
        camera?.resumePreview();
      } catch (_) {}
    }

    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (sheetContext) => _PrescriptionShareSheet(
        data: data,
        onClose: () {
          Navigator.pop(sheetContext);
          resume();
        },
        onView: () {
          Navigator.pop(sheetContext);
          resume();
          Navigator.push(
            context,
            MaterialPageRoute(
              builder: (_) => PrescriptionPage(data: data, fromShare: true),
            ),
          );
        },
        onAddPreset: () {
          Navigator.pop(sheetContext);
          resume();
          context.push('/presets/form', extra: {
            '__prefill': true,
            'name': '${data.cropName}飞防预设（${data.id}）',
            'cropType': data.cropName,
            'operationType': '杀虫',
            'flightHeight': data.flightHeight,
            'flightSpeed': data.flightSpeed,
            'sprayVolume': data.sprayVolume,
            'sprayWidth': data.sprayWidth,
          });
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final camera = _camera;
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        title: const Text('识别处方单二维码', style: TextStyle(fontSize: 16)),
        actions: [
          IconButton(
            tooltip: _torchOn ? '关闭手电筒' : '手电筒',
            icon: Icon(
              _torchOn ? Icons.flashlight_on : Icons.flashlight_on_outlined,
            ),
            onPressed: _toggleTorch,
          ),
        ],
      ),
      body: _initializing
          ? const Center(
              child: CircularProgressIndicator(color: Colors.white),
            )
          : _error.isNotEmpty
              ? Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        _error,
                        textAlign: TextAlign.center,
                        style: const TextStyle(color: Colors.white, fontSize: 14),
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton(
                        onPressed: _startCamera,
                        style: OutlinedButton.styleFrom(
                          foregroundColor: Colors.white,
                          side: const BorderSide(color: Colors.white54),
                        ),
                        child: const Text('重试'),
                      ),
                    ],
                  ),
                )
              : Stack(
                  children: [
                    if (camera != null)
                      Center(child: CameraPreview(camera)),
                    Center(
                      child: Container(
                        width: 240,
                        height: 240,
                        decoration: BoxDecoration(
                          border: Border.all(color: Colors.white, width: 2),
                          borderRadius: BorderRadius.circular(16),
                        ),
                      ),
                    ),
                    Positioned(
                      left: 0,
                      right: 0,
                      bottom: 96,
                      child: Text(
                        '把处方单右上角二维码放进取景框\n点下方按钮拍照识别',
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          fontSize: 12,
                          height: 1.7,
                          color: Colors.white.withValues(alpha: 0.85),
                        ),
                      ),
                    ),
                    Positioned(
                      left: 0,
                      right: 0,
                      bottom: 32,
                      child: Center(
                        child: ElevatedButton.icon(
                          onPressed: _decoding ? null : _capture,
                          style: ElevatedButton.styleFrom(
                            backgroundColor: AppColors.primary,
                            foregroundColor: Colors.white,
                            padding: const EdgeInsets.symmetric(
                              horizontal: 28,
                              vertical: 14,
                            ),
                          ),
                          icon: _decoding
                              ? const SizedBox(
                                  width: 16,
                                  height: 16,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                    color: Colors.white,
                                  ),
                                )
                              : const Icon(Icons.qr_code_scanner, size: 20),
                          label: Text(_decoding ? '识别中...' : '拍照识别'),
                        ),
                      ),
                    ),
                  ],
                ),
    );
  }
}

/// 扫码结果：显示分享人 + 三个操作按钮
class _PrescriptionShareSheet extends StatelessWidget {
  final PrescriptionData data;
  final VoidCallback onClose;
  final VoidCallback onView;
  final VoidCallback onAddPreset;

  const _PrescriptionShareSheet({
    required this.data,
    required this.onClose,
    required this.onView,
    required this.onAddPreset,
  });

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: Container(
        margin: const EdgeInsets.all(12),
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(18),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.verified_outlined,
                    color: AppColors.primary, size: 22),
                const SizedBox(width: 8),
                const Expanded(
                  child: Text('识别到作业处方单',
                      style: TextStyle(
                          fontSize: 16, fontWeight: FontWeight.w700)),
                ),
                IconButton(
                  icon: const Icon(Icons.close, size: 20),
                  onPressed: onClose,
                ),
              ],
            ),
            const SizedBox(height: 4),
            Text('由「${data.sender}」分享给我',
                style: TextStyle(
                    fontSize: 12.5,
                    color: context.palette.textSecondary)),
            const SizedBox(height: 10),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: AppColors.primary.withValues(alpha: 0.06),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('${data.cropName} · ${data.growthStage}',
                      style: const TextStyle(
                          fontSize: 14, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 6),
                  Text(
                    '地块：${data.plotName}\n'
                    '位置：${data.plotLocation}\n'
                    '面积：${data.area.toStringAsFixed(1)} 亩 · 防治：${data.targets.join('、')}\n'
                    '处方编号：${data.id} · ${data.dateText}',
                    style: const TextStyle(fontSize: 12, height: 1.7),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () {
                      final added = PrescriptionStore.instance.addShared(data);
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(
                          content: Text(added ? '已添加到我的处方单' : '该处方单已在列表中'),
                          duration: const Duration(seconds: 2),
                          behavior: SnackBarBehavior.floating,
                        ),
                      );
                    },
                    icon: const Icon(Icons.library_add_outlined, size: 16),
                    label: const Text('添加到我的处方单',
                        style: TextStyle(fontSize: 12)),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: onView,
                    icon: const Icon(Icons.image_outlined, size: 16),
                    label: const Text('查看原图', style: TextStyle(fontSize: 12)),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: ElevatedButton.icon(
                    onPressed: onAddPreset,
                    icon: const Icon(Icons.flight_takeoff, size: 16),
                    label: const Text('添加飞行预设',
                        style: TextStyle(fontSize: 12)),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
