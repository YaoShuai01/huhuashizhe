import 'dart:io';
import 'dart:isolate';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:image/image.dart' as img;
import 'package:image_picker/image_picker.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:zxing2/qrcode.dart';

import '../../../core/theme/app_theme.dart';
import '../models/prescription_models.dart';
import '../services/prescription_store.dart';
import 'prescription_page.dart';

/// 扫描处方单二维码（主页右上角入口）
///
/// 使用系统相机 + 纯 Dart 二维码解码（zxing2），不依赖 Google MLKit，
/// 避免部分国产机型在启动时因 MLKit 初始化闪退。
class PrescriptionScanPage extends StatefulWidget {
  const PrescriptionScanPage({super.key});

  @override
  State<PrescriptionScanPage> createState() => _PrescriptionScanPageState();
}

class _PrescriptionScanPageState extends State<PrescriptionScanPage> {
  CameraController? _controller;
  bool _initializing = true;
  bool _torch = false;
  bool _handling = false;
  bool _decoding = false;
  String? _error;
  DateTime _lastDecode = DateTime.fromMillisecondsSinceEpoch(0);
  int _attempt = 0;
  bool _warnedWrongCode = false;

  @override
  void initState() {
    super.initState();
    _startCamera();
  }

  Future<void> _startCamera() async {
    var status = await Permission.camera.status;
    if (!status.isGranted) status = await Permission.camera.request();
    if (!status.isGranted) {
      if (mounted) {
        setState(() {
          _initializing = false;
          _error = '需要相机权限才能扫描二维码';
        });
      }
      return;
    }
    try {
      final cameras = await availableCameras();
      if (cameras.isEmpty) {
        if (mounted) {
          setState(() {
            _initializing = false;
            _error = '设备无可用摄像头';
          });
        }
        return;
      }
      final back =
          cameras.where((c) => c.lensDirection == CameraLensDirection.back);
      final desc = back.isNotEmpty ? back.first : cameras.first;
      // 优先 1080p：二维码在画面里占的像素更多，小二维码也能解出来
      CameraController? controller;
      for (final preset in const [
        ResolutionPreset.veryHigh,
        ResolutionPreset.high,
      ]) {
        final candidate = CameraController(
          desc,
          preset,
          imageFormatGroup: ImageFormatGroup.yuv420,
          enableAudio: false,
        );
        try {
          await candidate.initialize();
          controller = candidate;
          break;
        } catch (e) {
          debugPrint('[PrescriptionScan] $preset 启动失败: $e');
          await candidate.dispose();
        }
      }
      if (controller == null) {
        if (mounted) {
          setState(() {
            _initializing = false;
            _error = '摄像头启动失败，请重试';
          });
        }
        return;
      }
      if (!mounted) {
        await controller.dispose();
        return;
      }
      setState(() {
        _controller = controller;
        _initializing = false;
      });
      try {
        await controller.startImageStream(_onFrame);
      } catch (e) {
        debugPrint('[PrescriptionScan] 图像流启动失败: $e');
        if (mounted) setState(() => _error = '相机预览启动失败，请重试');
      }
    } catch (e) {
      debugPrint('[PrescriptionScan] 摄像头启动失败: $e');
      if (mounted) {
        setState(() {
          _initializing = false;
          _error = '摄像头启动失败，请重试';
        });
      }
    }
  }

  void _onFrame(CameraImage image) {
    if (_handling || _decoding) return;
    final now = DateTime.now();
    if (now.difference(_lastDecode).inMilliseconds < 300) return;
    _lastDecode = now;
    if (image.planes.isEmpty) return;

    // 每 4 帧里 3 帧只解取景框附近区域（更快、更稳），第 4 帧解整幅兜底
    final fullFrame = _attempt++ % 4 == 0;
    final job = _extractGray(image, fullFrame: fullFrame);
    if (job == null) return;

    _decoding = true;
    Isolate.run(() => _decodeQrFrame(job)).then((text) {
      _decoding = false;
      if (!mounted || text == null || text.isEmpty || _handling) return;
      final data = PrescriptionData.tryParse(text);
      if (data == null) {
        if (!_warnedWrongCode) {
          _warnedWrongCode = true;
          _toast('识别到二维码，但不是处方单');
        }
        return;
      }
      _handling = true;
      _controller?.stopImageStream();
      _showResultSheet(data);
    }).catchError((Object e) {
      _decoding = false;
    });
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

  Future<void> _toggleTorch() async {
    final controller = _controller;
    if (controller == null) return;
    try {
      await controller.setFlashMode(_torch ? FlashMode.off : FlashMode.torch);
      setState(() => _torch = !_torch);
    } catch (_) {}
  }

  /// 从手机相册选择图片并识别二维码
  Future<void> _pickFromGallery() async {
    if (_handling) return;
    try {
      final picked = await ImagePicker().pickImage(source: ImageSource.gallery);
      if (picked == null) return;
      _handling = true;
      setState(() {});
      final path = picked.path;
      String? text;
      try {
        // isolate 只接收路径字符串，避免跨 isolate 传递 XFile 失败
        text = await Isolate.run(() => _decodeQrFile(path));
      } catch (e) {
        debugPrint('[PrescriptionScan] isolate 解码失败，改主线程: $e');
        text = _decodeQrFile(path);
      }
      if (!mounted) return;
      if (text == null || text.isEmpty) {
        _toast('图片中未识别到处方单二维码，请选择清晰的照片');
        setState(() => _handling = false);
        return;
      }
      final data = PrescriptionData.tryParse(text);
      if (data == null) {
        _toast('识别到的二维码不是处方单');
        setState(() => _handling = false);
        return;
      }
      _controller?.stopImageStream();
      _showResultSheet(data);
    } catch (e) {
      debugPrint('[PrescriptionScan] 相册识别失败: $e');
      if (mounted) {
        _toast('读取图片失败，请重试');
        setState(() => _handling = false);
      }
    }
  }

  void _showResultSheet(PrescriptionData data) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (sheetContext) => _PrescriptionShareSheet(
        data: data,
        onClose: () {
          Navigator.pop(sheetContext);
          _resumeScan();
        },
        onView: () {
          Navigator.pop(sheetContext);
          if (!mounted) return;
          _resumeScan();
          Navigator.push(
            context,
            MaterialPageRoute(
              builder: (_) => PrescriptionPage(data: data, fromShare: true),
            ),
          );
        },
        onAddPreset: () {
          Navigator.pop(sheetContext);
          if (!mounted) return;
          _resumeScan();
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

  void _resumeScan() {
    if (!mounted) return;
    setState(() => _handling = false);
    final controller = _controller;
    if (controller != null && !controller.value.isStreamingImages) {
      controller.startImageStream(_onFrame);
    }
  }

  @override
  void dispose() {
    final controller = _controller;
    _controller = null;
    if (controller != null) {
      if (controller.value.isStreamingImages) {
        controller.stopImageStream();
      }
      controller.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        title: const Text('识别处方单二维码', style: TextStyle(fontSize: 16)),
        actions: [
          IconButton(
            tooltip: '手电筒',
            icon: Icon(_torch
                ? Icons.flashlight_on
                : Icons.flashlight_on_outlined),
            onPressed: _toggleTorch,
          ),
        ],
      ),
      body: Stack(
        fit: StackFit.expand,
        children: [
          if (_error != null)
            Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(Icons.no_photography_outlined,
                        color: Colors.white54, size: 40),
                    const SizedBox(height: 12),
                    Text(_error!,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                            fontSize: 13, color: Colors.white70)),
                    const SizedBox(height: 16),
                    OutlinedButton(
                      onPressed: () {
                        setState(() {
                          _error = null;
                          _initializing = true;
                        });
                        _startCamera();
                      },
                      child: const Text('重新尝试',
                          style: TextStyle(color: Colors.white)),
                    ),
                  ],
                ),
              ),
            )
          else if (_initializing || _controller == null)
            const Center(
              child: CircularProgressIndicator(color: Colors.white),
            )
          else
            CameraPreview(_controller!),
          // 取景框
          if (_error == null)
            Center(
              child: Container(
                width: 240,
                height: 240,
                decoration: BoxDecoration(
                  border: Border.all(
                      color: _handling ? Colors.greenAccent : Colors.white,
                      width: 2),
                  borderRadius: BorderRadius.circular(16),
                ),
              ),
            ),
          Positioned(
            left: 0,
            right: 0,
            bottom: 96,
            child: Center(
              child: OutlinedButton.icon(
                onPressed: _pickFromGallery,
                icon: const Icon(Icons.photo_library_outlined,
                    size: 16, color: Colors.white),
                label: const Text('从相册选择',
                    style: TextStyle(color: Colors.white, fontSize: 12.5)),
                style: OutlinedButton.styleFrom(
                  minimumSize: const Size(132, 38),
                  backgroundColor: Colors.black.withValues(alpha: 0.35),
                  side: BorderSide(
                      color: Colors.white.withValues(alpha: 0.7)),
                ),
              ),
            ),
          ),
          Positioned(
            left: 0,
            right: 0,
            bottom: 40,
            child: Text(
              '把二维码放进框内，尽量靠近让四角占满取景框\n识别不到时，请点开对方处方单右上角二维码放大再扫',
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontSize: 12,
                  height: 1.7,
                  color: Colors.white.withValues(alpha: 0.85)),
            ),
          ),
        ],
      ),
    );
  }
}

/// 相机帧中的灰度数据（已按取景区域裁剪，行紧密排列）
class _QrFrame {
  final Uint8List gray;
  final int width;
  final int height;

  const _QrFrame(this.gray, this.width, this.height);
}

/// 从相机帧提取灰度；[fullFrame] 为 false 时只取画面中心 72% 区域
_QrFrame? _extractGray(CameraImage image, {required bool fullFrame}) {
  final w = image.width;
  final h = image.height;
  if (w <= 0 || h <= 0) return null;

  var cw = w;
  var ch = h;
  var x0 = 0;
  var y0 = 0;
  if (!fullFrame) {
    final side = math.max(1, (math.min(w, h) * 0.72).round());
    cw = side;
    ch = side;
    x0 = (w - side) ~/ 2;
    y0 = (h - side) ~/ 2;
  }

  final plane = image.planes.first;
  final stride = plane.bytesPerRow;
  final bytes = plane.bytes;

  // 多数安卓机为 yuv420：plane0 即亮度分量，直接按行搬运
  if (image.format.group != ImageFormatGroup.bgra8888) {
    if (stride < x0 + cw) return null;
    final out = Uint8List(cw * ch);
    var o = 0;
    for (var y = 0; y < ch; y++) {
      final start = (y0 + y) * stride + x0;
      if (start + cw > bytes.length) return null;
      out.setRange(o, o + cw, bytes, start);
      o += cw;
    }
    return _QrFrame(out, cw, ch);
  }

  // 兜底：BGRA 帧按加权公式转灰度
  if (stride < (x0 + cw) * 4) return null;
  final out = Uint8List(cw * ch);
  var o = 0;
  for (var y = 0; y < ch; y++) {
    var p = (y0 + y) * stride + x0 * 4;
    if (p + cw * 4 > bytes.length) return null;
    for (var x = 0; x < cw; x++) {
      final b = bytes[p];
      final g = bytes[p + 1];
      final r = bytes[p + 2];
      out[o++] = (77 * r + 150 * g + 29 * b) >> 8;
      p += 4;
    }
  }
  return _QrFrame(out, cw, ch);
}

/// 在后台 isolate 中解码二维码
String? _decodeQrFrame(_QrFrame frame) {
  try {
    final pixels = Int32List(frame.gray.length);
    for (var i = 0; i < frame.gray.length; i++) {
      final v = frame.gray[i];
      pixels[i] = 0xFF000000 | (v << 16) | (v << 8) | v;
    }
    final source = RGBLuminanceSource(frame.width, frame.height, pixels);
    final bitmap = BinaryBitmap(HybridBinarizer(source));
    final hints = DecodeHints()..put(DecodeHintType.tryHarder);
    final result = QRCodeReader().decode(bitmap, hints: hints);
    return result.text;
  } catch (_) {
    return null;
  }
}

/// 从相册图片中解码二维码（后台 isolate）
String? _decodeQrFile(String path) {
  try {
    final bytes = File(path).readAsBytesSync();
    var image = img.decodeImage(bytes);
    if (image == null) return null;
    image = img.bakeOrientation(image);
    if (image.width > 1800) {
      // 最近邻缩放会把二维码模块边缘放大成锯齿，改用平均插值保留边缘层次
      image = img.copyResize(image,
          width: 1800, interpolation: img.Interpolation.average);
    }
    final pixels = Int32List(image.width * image.height);
    var i = 0;
    for (var y = 0; y < image.height; y++) {
      for (var x = 0; x < image.width; x++) {
        final p = image.getPixel(x, y);
        pixels[i++] = (0xFF << 24) |
            (p.r.toInt() << 16) |
            (p.g.toInt() << 8) |
            p.b.toInt();
      }
    }
    final source = RGBLuminanceSource(image.width, image.height, pixels);
    final bitmap = BinaryBitmap(HybridBinarizer(source));
    final hints = DecodeHints()..put(DecodeHintType.tryHarder);
    return QRCodeReader().decode(bitmap, hints: hints).text;
  } catch (e) {
    debugPrint('[PrescriptionScan] 图片解码失败: $e');
    return null;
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
