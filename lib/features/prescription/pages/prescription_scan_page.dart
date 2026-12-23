import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../../../core/theme/app_theme.dart';
import '../models/prescription_models.dart';
import '../services/prescription_store.dart';
import 'prescription_page.dart';

/// 扫描处方单二维码（主页右上角入口）
class PrescriptionScanPage extends StatefulWidget {
  const PrescriptionScanPage({super.key});

  @override
  State<PrescriptionScanPage> createState() => _PrescriptionScanPageState();
}

class _PrescriptionScanPageState extends State<PrescriptionScanPage> {
  final MobileScannerController _controller = MobileScannerController(
    detectionSpeed: DetectionSpeed.noDuplicates,
    formats: const [BarcodeFormat.qrCode],
  );
  bool _handling = false;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _onDetect(BarcodeCapture capture) {
    if (_handling) return;
    final raw = capture.barcodes.isEmpty
        ? null
        : capture.barcodes.first.rawValue;
    if (raw == null || raw.isEmpty) return;
    final data = PrescriptionData.tryParse(raw);
    if (data == null) {
      _handling = true;
      _toast('未识别到处方单，请对准处方单右上角二维码');
      Future.delayed(const Duration(seconds: 2), () {
        if (mounted) _handling = false;
      });
      return;
    }
    _handling = true;
    _showResultSheet(data);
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
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (sheetContext) => _PrescriptionShareSheet(
        data: data,
        onClose: () {
          Navigator.pop(sheetContext);
          if (mounted) setState(() => _handling = false);
        },
        onView: () {
          Navigator.pop(sheetContext);
          if (!mounted) return;
          setState(() => _handling = false);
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
          setState(() => _handling = false);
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
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        title: const Text('识别处方单二维码', style: TextStyle(fontSize: 16)),
        actions: [
          IconButton(
            tooltip: '手电筒',
            icon: const Icon(Icons.flashlight_on_outlined),
            onPressed: () => _controller.toggleTorch(),
          ),
        ],
      ),
      body: Stack(
        children: [
          MobileScanner(
            controller: _controller,
            onDetect: _onDetect,
          ),
          // 取景框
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
            bottom: 40,
            child: Text(
              '将处方单右上角二维码放入框内\n识别后可直接查看并添加到我的处方单',
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontSize: 12, height: 1.7, color: Colors.white.withValues(alpha: 0.85)),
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
