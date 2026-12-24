import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../models/prescription_models.dart';

/// 植保无人机作业处方单（全屏展示，可保存到手机相册）
class PrescriptionPage extends StatefulWidget {
  final PrescriptionData data;

  /// 他人分享的处方单（标题显示来源）
  final bool fromShare;

  const PrescriptionPage({
    super.key,
    required this.data,
    this.fromShare = false,
  });

  @override
  State<PrescriptionPage> createState() => _PrescriptionPageState();
}

class _PrescriptionPageState extends State<PrescriptionPage> {
  static const MethodChannel _galleryChannel =
      MethodChannel('com.huhuashizhe/gallery');
  static const Color _green = Color(0xFF1B7F4C);

  final GlobalKey _boundaryKey = GlobalKey();
  bool _saving = false;

  PrescriptionData get data => widget.data;

  bool get _hasArea => data.area > 0;

  Future<void> _save() async {
    if (_saving) return;
    setState(() => _saving = true);
    try {
      final boundary = _boundaryKey.currentContext?.findRenderObject()
          as RenderRepaintBoundary?;
      if (boundary == null) return;
      // 长图限制最大纹理高度，避免部分机型保存失败
      final ratio = (4096 / boundary.size.height).clamp(1.0, 2.0);
      final image = await boundary.toImage(pixelRatio: ratio);
      final bytesData = await image.toByteData(format: ui.ImageByteFormat.png);
      if (bytesData == null) return;
      final bytes = bytesData.buffer.asUint8List();
      final dir = await getTemporaryDirectory();
      final file = File('${dir.path}/rx_${data.id}.png');
      await file.writeAsBytes(bytes, flush: true);
      await _galleryChannel.invokeMethod('saveImageToGallery', {
        'path': file.path,
        'displayName': '处方单_${data.id}.png',
      });
      if (mounted) _toast('已保存到系统相册（Pictures/护花使者）');
    } catch (e) {
      if (mounted) _toast('保存失败，请重试');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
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

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFFEFEFEF),
      appBar: AppBar(
        title: Text(widget.fromShare ? '查看处方单' : '作业处方单',
            style: const TextStyle(fontSize: 16)),
        actions: [
          TextButton.icon(
            onPressed: _saving ? null : _save,
            icon: _saving
                ? const SizedBox(
                    width: 14,
                    height: 14,
                    child: CircularProgressIndicator(
                        strokeWidth: 1.6, color: Colors.white))
                : const Icon(Icons.download_rounded,
                    color: Colors.white, size: 18),
            label: Text(_saving ? '保存中' : '保存',
                style: const TextStyle(color: Colors.white, fontSize: 14)),
          ),
        ],
      ),
      body: Stack(
        children: [
          InteractiveViewer(
            constrained: false,
            minScale: 1,
            maxScale: 5,
            boundaryMargin: const EdgeInsets.all(20),
            child: SizedBox(
              width: MediaQuery.sizeOf(context).width - 20,
              child: Padding(
                padding: const EdgeInsets.all(10),
                child: RepaintBoundary(
                  key: _boundaryKey,
                  child: Container(
                    width: double.infinity,
                    color: Colors.white,
                    padding: const EdgeInsets.fromLTRB(14, 16, 14, 14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        _header(),
                        const SizedBox(height: 10),
                        const Divider(height: 1, color: Color(0xFFE2E4E2)),
                        const SizedBox(height: 10),
                        _section('一', '作业基本信息', 'BASIC INFORMATION'),
                        _basicInfo(),
                        _section('二', '药剂处方', 'MEDICATION'),
                        _medicineTable(),
                        const SizedBox(height: 8),
                        _wrapFacts([
                          '亩施液量 ${_num(data.sprayVolume)} L/亩',
                          '总药量 ${_hasArea ? '${_num(data.totalVolume)} L' : '—'}',
                          '计划喷施 ${data.plannedTimes} 次',
                          '单次喷施 ${_hasArea ? '${_num(data.singleVolume)} L' : '—'}',
                          '安全间隔期 ${data.intervalDays} 天',
                          '现混现用 ${data.mixWindow}',
                        ]),
                        _section('三', '飞行与喷洒参数', 'FLIGHT PARAMETERS'),
                        _flightGrid(),
                        _section('四', '气象与作业条件', 'WEATHER'),
                        _weatherRow(),
                        _section('五', '用量与时长核算依据', 'CALCULATION'),
                        _formula(),
                        _section('六', '安全作业须知', 'SAFETY NOTICE'),
                        _bullets(data.safetyNotes),
                        _section('七', '补充说明', 'NOTES'),
                        _bullets(data.additionalNotes),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
          Positioned(
            right: 14,
            bottom: 14,
            child: IgnorePointer(
              child: Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  color: Colors.black.withValues(alpha: 0.45),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: const Text('双指缩放 · 拖动查看',
                    style: TextStyle(fontSize: 10, color: Colors.white)),
              ),
            ),
          ),
        ],
      ),
    );
  }

  // ==================== 页头 ====================

  Widget _header() {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: 40,
          height: 40,
          decoration: BoxDecoration(
            color: _green,
            borderRadius: BorderRadius.circular(8),
          ),
          child: const Icon(Icons.eco, color: Colors.white, size: 24),
        ),
        const SizedBox(width: 10),
        const Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('云植田哨 · 植保无人机作业处方单',
                  style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w800,
                      color: Color(0xFF1B2B22))),
              SizedBox(height: 2),
              Text('UAV SPRAYING OPERATION PRESCRIPTION',
                  style: TextStyle(
                      fontSize: 8,
                      letterSpacing: 0.6,
                      color: Color(0xFF7C8A80))),
            ],
          ),
        ),
        const SizedBox(width: 8),
        Column(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            QrImageView(
              data: data.toQrPayload(),
              size: 64,
              padding: EdgeInsets.zero,
              backgroundColor: Colors.white,
              errorCorrectionLevel: QrErrorCorrectLevel.M,
            ),
            const SizedBox(height: 3),
            Text('处方编号：${data.id}',
                style: const TextStyle(fontSize: 7.5, color: Color(0xFF5E6B62))),
            Text('开具日期：${data.dateTimeText}',
                style: const TextStyle(fontSize: 7.5, color: Color(0xFF5E6B62))),
            const Text('扫码查看电子处方',
                style: TextStyle(fontSize: 7, color: Color(0xFF1B7F4C))),
          ],
        ),
      ],
    );
  }

  // ==================== 分节标题 ====================

  Widget _section(String no, String title, String en) {
    return Container(
      margin: const EdgeInsets.only(top: 14, bottom: 8),
      padding: const EdgeInsets.only(bottom: 5),
      decoration: const BoxDecoration(
        border: Border(bottom: BorderSide(color: Color(0xFFBFD8C9), width: 1)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Text('$no、',
              style: const TextStyle(
                  fontSize: 13, fontWeight: FontWeight.w800, color: _green)),
          Text(title,
              style: const TextStyle(
                  fontSize: 13, fontWeight: FontWeight.w800, color: _green)),
          const SizedBox(width: 6),
          Text(en,
              style: const TextStyle(
                  fontSize: 7.5,
                  letterSpacing: 0.5,
                  color: Color(0xFF9AAA9F))),
        ],
      ),
    );
  }

  // ==================== 一、基本信息 ====================

  Widget _basicInfo() {
    return Container(
      decoration: BoxDecoration(
        border: Border.all(color: const Color(0xFFE2E4E2)),
      ),
      child: Column(
        children: [
          Row(children: [
            _infoCell('农户/委托方', data.sender),
            _infoCell('联系电话', data.contact),
            _infoCell('地块名称', data.plotName),
          ]),
          const Divider(height: 1, color: Color(0xFFE2E4E2)),
          Row(children: [
            _infoCell('地块位置', data.plotLocation, flex: 2),
            _infoCell('作物信息', '${data.cropName} · ${data.growthStage}'),
          ]),
          const Divider(height: 1, color: Color(0xFFE2E4E2)),
          Row(children: [
            _infoCell(
                '作业面积/详情',
                _hasArea
                    ? '${_num(data.area)} 亩 · ${data.areaNote}'
                    : '—'),
            _infoCell('种植年份', data.plantYear),
            _infoCell('防治对象', data.targets.join('、')),
          ]),
        ],
      ),
    );
  }

  Widget _infoCell(String label, String value, {int flex = 1}) {
    return Expanded(
      flex: flex,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(label,
                style: const TextStyle(fontSize: 8, color: Color(0xFF8A9A90))),
            const SizedBox(height: 2),
            Text(value.isEmpty ? '—' : value,
                style: const TextStyle(
                    fontSize: 10.5,
                    fontWeight: FontWeight.w600,
                    color: Color(0xFF26332B),
                    height: 1.35)),
          ],
        ),
      ),
    );
  }

  // ==================== 二、药剂处方表 ====================

  Widget _medicineTable() {
    // 固定版式宽度后整体缩放到屏幕宽度，手机端无需左右滑动即可看全表
    const widths = [26.0, 130.0, 110.0, 34.0, 92.0, 56.0, 56.0, 116.0];
    const headers = ['序号', '药剂名称', '有效成分及含量', '剂型', '农药登记证号', '亩用量', '总用量', '备注'];

    return FittedBox(
      fit: BoxFit.fitWidth,
      alignment: Alignment.topLeft,
      child: Container(
        width: 620,
        decoration: BoxDecoration(
          border: Border.all(color: const Color(0xFFDDE4DF)),
        ),
        child: Column(
          children: [
            Container(
              color: const Color(0xFFEAF4EE),
              child: Row(
                children: [
                  for (var i = 0; i < headers.length; i++)
                    _tableCell(headers[i], widths[i], bold: true),
                ],
              ),
            ),
            for (var i = 0; i < data.meds.length; i++) ...[
              const Divider(height: 1, color: Color(0xFFE7ECE8)),
              Row(
                crossAxisAlignment: CrossAxisAlignment.center,
                children: [
                  _tableCell('${i + 1}', widths[0], center: true),
                  _tableCell(data.meds[i].name, widths[1], bold: true,
                      color: _green),
                  _tableCell(data.meds[i].ingredient, widths[2]),
                  _tableCell(data.meds[i].form, widths[3], center: true),
                  _tableCell(data.meds[i].regNo, widths[4], center: true),
                  _tableCell(
                      '${_num(data.meds[i].dosePerMu)} ${data.meds[i].doseUnit}',
                      widths[5],
                      center: true),
                  _tableCell(
                      _hasArea
                          ? '${_num(data.meds[i].total)} ${data.meds[i].totalUnit}'
                          : '—',
                      widths[6],
                      center: true),
                  _tableCell(data.meds[i].note, widths[7]),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _tableCell(String text, double width,
      {bool bold = false, bool center = false, Color? color}) {
    return Container(
      width: width,
      padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 7),
      child: Text(
        text,
        textAlign: center ? TextAlign.center : TextAlign.left,
        style: TextStyle(
          fontSize: 9,
          height: 1.35,
          fontWeight: bold ? FontWeight.w700 : FontWeight.w400,
          color: color ?? const Color(0xFF3A463E),
        ),
      ),
    );
  }

  // ==================== 三、飞行参数 ====================

  Widget _flightGrid() {
    final items = <List<String>>[
      ['飞行高度', '${_num(data.flightHeight)} m'],
      ['飞行速度', '${_num(data.flightSpeed)} m/s'],
      ['亩施液量', '${_num(data.sprayVolume)} L/亩'],
      ['有效幅宽', '${_num(data.sprayWidth)} m'],
      ['风场修正', data.windCorrection],
      ['航点数量', _hasArea ? '${data.waypoints} 个' : '—'],
      ['预计作业时长', _hasArea ? '${data.estimatedMinutes} 分钟' : '—'],
      ['航线模式', data.routeMode],
      ['作业编号', data.taskNo],
    ];
    return Container(
      decoration: BoxDecoration(
        border: Border.all(color: const Color(0xFFE2E4E2)),
      ),
      child: Column(
        children: [
          for (var i = 0; i < items.length; i += 3) ...[
            if (i > 0) const Divider(height: 1, color: Color(0xFFE2E4E2)),
            Row(
              children: [
                for (var j = 0; j < 3; j++)
                  Expanded(
                    child: Padding(
                      padding:
                          const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
                      child: i + j < items.length
                          ? Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(items[i + j][0],
                                    style: const TextStyle(
                                        fontSize: 8,
                                        color: Color(0xFF8A9A90))),
                                const SizedBox(height: 2),
                                Text(items[i + j][1],
                                    style: const TextStyle(
                                        fontSize: 10.5,
                                        fontWeight: FontWeight.w600,
                                        color: Color(0xFF26332B))),
                              ],
                            )
                          : const SizedBox.shrink(),
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  // ==================== 四、气象 ====================

  Widget _weatherRow() {
    final safe = data.flyVerdict.startsWith('适宜');
    final items = <List<String>>[
      ['气温', '${data.temp.toStringAsFixed(0)}℃'],
      ['相对湿度', '${data.humidity}%'],
      ['风速', '${data.windSpeed.toStringAsFixed(1)} m/s'],
      ['风向', data.windDir],
      ['适飞判定', data.flyVerdict],
    ];
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
      decoration: BoxDecoration(
        border: Border.all(color: const Color(0xFFE2E4E2)),
      ),
      child: Wrap(
        spacing: 18,
        runSpacing: 8,
        children: [
          for (final item in items)
            SizedBox(
              width: 92,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(item[0],
                      style: const TextStyle(
                          fontSize: 8, color: Color(0xFF8A9A90))),
                  const SizedBox(height: 2),
                  Text(item[1],
                      style: TextStyle(
                          fontSize: 10,
                          fontWeight: FontWeight.w600,
                          color: item[0] == '适飞判定'
                              ? (safe ? _green : const Color(0xFFC0392B))
                              : const Color(0xFF26332B))),
                ],
              ),
            ),
        ],
      ),
    );
  }

  // ==================== 五、核算 ====================

  Widget _formula() {
    final text = _hasArea
        ? '总药量 = 亩施液量 ${_num(data.sprayVolume)} L/亩 × 作业面积 ${_num(data.area)} 亩 = ${_num(data.totalVolume)} L；'
            '单次喷施 = 总药量 ÷ ${data.plannedTimes} 次 = ${_num(data.singleVolume)} L；'
            '作业时长 ≈ 作业面积 ${_num(data.area)} × 667 ÷（飞行速度 ${_num(data.flightSpeed)} m/s × 有效幅宽 ${_num(data.sprayWidth)} m × 60）+ 转弯 2 分钟 ≈ ${data.estimatedMinutes} 分钟。'
            '以上参数已结合${data.weatherZone}当前气象（${data.temp.toStringAsFixed(0)}℃、湿度 ${data.humidity}%、风速 ${data.windSpeed.toStringAsFixed(1)} m/s）修正。'
        : '本次记录未匹配到云种植中同作物的田块，暂不核算总药量与作业时长；表中亩用量与飞行参数仍可作为现场参考，建议先在云种植中圈地并种植对应作物后重新生成。';
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(8),
      decoration: BoxDecoration(
        color: const Color(0xFFF3F8F5),
        borderRadius: BorderRadius.circular(4),
      ),
      child: Text(text,
          style: const TextStyle(
              fontSize: 9, height: 1.65, color: Color(0xFF3A463E))),
    );
  }

  // ==================== 六/七、须知 ====================

  Widget _bullets(List<String> items) {
    return Column(
      children: [
        for (final item in items)
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  margin: const EdgeInsets.only(top: 4),
                  width: 4,
                  height: 4,
                  decoration: const BoxDecoration(
                      color: _green, shape: BoxShape.circle),
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(item,
                      style: const TextStyle(
                          fontSize: 9,
                          height: 1.6,
                          color: Color(0xFF3A463E))),
                ),
              ],
            ),
          ),
      ],
    );
  }

  Widget _wrapFacts(List<String> facts) {
    return Wrap(
      spacing: 6,
      runSpacing: 4,
      children: [
        for (final f in facts)
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
            decoration: BoxDecoration(
              color: const Color(0xFFEAF4EE),
              borderRadius: BorderRadius.circular(3),
            ),
            child: Text(f,
                style: const TextStyle(fontSize: 8.5, color: Color(0xFF276B48))),
          ),
      ],
    );
  }

  static String _num(double v) {
    if (v == v.roundToDouble()) return v.toStringAsFixed(0);
    return v.toStringAsFixed(1);
  }
}
