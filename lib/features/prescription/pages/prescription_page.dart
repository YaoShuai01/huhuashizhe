import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../models/prescription_models.dart';

/// 植保无人机作业处方单（A4 固定版式，整页缩放显示，可保存到相册）
class PrescriptionPage extends StatefulWidget {
  final PrescriptionData data;

  /// 他人分享的处方单（标题显示来源）
  final bool fromShare;

  /// 重新生成处方单（从病虫害记录进入时提供）
  final Future<PrescriptionData?> Function()? onRegenerate;

  const PrescriptionPage({
    super.key,
    required this.data,
    this.fromShare = false,
    this.onRegenerate,
  });

  @override
  State<PrescriptionPage> createState() => _PrescriptionPageState();
}

class _PrescriptionPageState extends State<PrescriptionPage> {
  static const MethodChannel _galleryChannel =
      MethodChannel('com.huhuashizhe/gallery');
  static const Color _green = Color(0xFF1B7F4C);
  static const double _pageW = 720;
  static const double _pageH = 1018;

  final GlobalKey _boundaryKey = GlobalKey();
  bool _saving = false;
  bool _regenerating = false;
  late PrescriptionData _data = widget.data;

  PrescriptionData get data => _data;

  bool get _hasArea => data.area > 0;

  Future<void> _save() async {
    if (_saving) return;
    setState(() => _saving = true);
    try {
      final boundary = _boundaryKey.currentContext?.findRenderObject()
          as RenderRepaintBoundary?;
      if (boundary == null) return;
      // A4 固定版式 720×1018，3 倍导出约 2160×3054，比例与示例一致
      final image = await boundary.toImage(pixelRatio: 3);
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

  Future<void> _regenerate() async {
    final callback = widget.onRegenerate;
    if (callback == null || _regenerating) return;
    setState(() => _regenerating = true);
    try {
      final next = await callback();
      if (next == null) {
        if (mounted) _toast('没有可用于重新生成的病虫害记录');
      } else if (mounted) {
        setState(() => _data = next);
        _toast('已按当前田块与天气重新生成');
      }
    } catch (e) {
      if (mounted) _toast('重新生成失败，请重试');
    } finally {
      if (mounted) setState(() => _regenerating = false);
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

  /// 放大二维码，方便两台手机现场扫码
  void _showLargeQr() {
    final width = MediaQuery.sizeOf(context).width;
    final qrSize = (width - 84).clamp(200.0, 300.0).toDouble();
    showDialog<void>(
      context: context,
      barrierColor: Colors.black87,
      builder: (ctx) => Dialog(
        backgroundColor: Colors.white,
        insetPadding: const EdgeInsets.all(18),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 18, 16, 10),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text('处方单二维码',
                  style:
                      TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
              const SizedBox(height: 10),
              QrImageView(
                data: data.toQrPayload(),
                size: qrSize,
                padding: EdgeInsets.zero,
                backgroundColor: Colors.white,
                errorCorrectionLevel: QrErrorCorrectLevel.L,
              ),
              const SizedBox(height: 8),
              const Text('请让对方用「识别处方单二维码」扫描',
                  style: TextStyle(fontSize: 11, color: Color(0xFF5E6B62))),
              const SizedBox(height: 2),
              Text(data.id,
                  style:
                      const TextStyle(fontSize: 9, color: Color(0xFF8C9C92))),
              TextButton(
                onPressed: () => Navigator.pop(ctx),
                child: const Text('关闭'),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF2E332F),
      appBar: AppBar(
        title: Text(widget.fromShare ? '查看处方单' : '作业处方单',
            style: const TextStyle(fontSize: 16)),
        actions: [
          if (widget.onRegenerate != null)
            TextButton.icon(
              onPressed: _regenerating ? null : _regenerate,
              // 主题前景色：浅色模式为白、深色模式为浅灰，避免按钮与 AppBar 同色隐形
              style: TextButton.styleFrom(
                foregroundColor: Theme.of(context).appBarTheme.foregroundColor ??
                    Colors.white,
              ),
              icon: _regenerating
                  ? const SizedBox(
                      width: 13,
                      height: 13,
                      child: CircularProgressIndicator(strokeWidth: 1.5))
                  : const Icon(Icons.refresh_rounded, size: 17),
              label: Text(_regenerating ? '生成中' : '重新生成',
                  style: const TextStyle(fontSize: 13)),
            ),
          TextButton.icon(
            onPressed: _saving ? null : _save,
            style: TextButton.styleFrom(
              foregroundColor: Theme.of(context).appBarTheme.foregroundColor ??
                  Colors.white,
            ),
            icon: _saving
                ? const SizedBox(
                    width: 13,
                    height: 13,
                    child: CircularProgressIndicator(strokeWidth: 1.5))
                : const Icon(Icons.download_rounded, size: 17),
            label: Text(_saving ? '保存中' : '保存',
                style: const TextStyle(fontSize: 13)),
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: Stack(
        children: [
          InteractiveViewer(
            minScale: 1,
            maxScale: 6,
            boundaryMargin: const EdgeInsets.all(40),
            child: Center(
              child: FittedBox(
                fit: BoxFit.contain,
                child: RepaintBoundary(
                  key: _boundaryKey,
                  child: SizedBox(
                    width: _pageW,
                    height: _pageH,
                    child: Container(
                      color: Colors.white,
                      padding: const EdgeInsets.fromLTRB(14, 14, 14, 10),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          _header(),
                          _section(1, '作业基本信息', 'BASIC INFORMATION'),
                          _basicInfo(),
                          _section(2, '药剂处方', 'MEDICATION'),
                          _medicineTable(),
                          const SizedBox(height: 5),
                          _facts(),
                          _section(3, '飞行与喷洒参数', 'FLIGHT PARAMETERS'),
                          _flightGrid(),
                          _section(4, '气象与作业条件', 'WEATHER'),
                          _weatherRow(),
                          _section(5, '用量与时长核算依据', 'CALCULATION'),
                          _formula(),
                          _section(6, '安全作业须知', 'SAFETY NOTICE'),
                          _bullets(data.safetyNotes),
                          _section(7, '补充说明', 'NOTES'),
                          _bullets(data.additionalNotes),
                          const Spacer(),
                        ],
                      ),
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
                child: const Text('双指放大 · 拖动查看',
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
    return SizedBox(
      height: 140,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                width: 40,
                height: 40,
                decoration: BoxDecoration(
                  color: _green,
                  borderRadius: BorderRadius.circular(7),
                ),
                child: const Icon(Icons.eco, color: Colors.white, size: 24),
              ),
              const SizedBox(height: 5),
              const Text('云端田哨 · 飞防服务平台',
                  style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      color: Color(0xFF31543F))),
              const Text('YUN DUAN TIAN SHAO · UAV SERVICE',
                  style: TextStyle(
                      fontSize: 5.5, color: Color(0xFF8C9C92))),
            ],
          ),
          const SizedBox(width: 12),
          const Expanded(
            child: Column(
              children: [
                SizedBox(height: 8),
                Text('植保无人机作业处方单',
                    style: TextStyle(
                        fontSize: 26,
                        fontWeight: FontWeight.w800,
                        letterSpacing: 2,
                        color: Color(0xFF1B2B22))),
                SizedBox(height: 3),
                Text('UAV SPRAYING OPERATION PRESCRIPTION',
                    style: TextStyle(
                        fontSize: 8,
                        letterSpacing: 2.2,
                        color: Color(0xFF7C8A80))),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              GestureDetector(
                onTap: _showLargeQr,
                child: QrImageView(
                  data: data.toQrPayload(),
                  size: 108,
                  // 留白即二维码静区，缺少静区时相机很难定位三个定位角
                  padding: const EdgeInsets.all(6),
                  backgroundColor: Colors.white,
                  errorCorrectionLevel: QrErrorCorrectLevel.L,
                ),
              ),
              const SizedBox(height: 2),
              Text('处方编号：${data.id}',
                  style:
                      const TextStyle(fontSize: 7, color: Color(0xFF5E6B62))),
              Text('开具日期：${data.dateTimeText}',
                  style:
                      const TextStyle(fontSize: 7, color: Color(0xFF5E6B62))),
              const Text('点击二维码放大供对方扫描',
                  style: TextStyle(fontSize: 6.5, color: _green)),
            ],
          ),
        ],
      ),
    );
  }

  // ==================== 分节标题 ====================

  Widget _section(int no, String title, String en) {
    return Container(
      margin: const EdgeInsets.only(top: 9, bottom: 4),
      padding: const EdgeInsets.only(bottom: 4),
      decoration: const BoxDecoration(
        border: Border(bottom: BorderSide(color: Color(0xFFBFD8C9))),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Text(no.toString().padLeft(2, '0'),
              style: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w800,
                  color: Color(0xFF6E8A79))),
          const SizedBox(width: 6),
          Text('$no、$title',
              style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w800,
                  color: _green)),
          const SizedBox(width: 8),
          Text(en,
              style: const TextStyle(
                  fontSize: 7.5,
                  letterSpacing: 0.8,
                  color: Color(0xFF9AAA9F))),
        ],
      ),
    );
  }

  // ==================== 一、基本信息 ====================

  Widget _basicInfo() {
    final hasPlot = data.plotName.isNotEmpty || data.plotLocation.isNotEmpty;
    // 无匹配田块时只显示农户与作物信息，不展示任何田块内容
    if (!hasPlot) {
      return Container(
        decoration: BoxDecoration(
          border: Border.all(color: const Color(0xFFDDE4DF)),
        ),
        child: Row(children: [
          _infoCell('农户/委托方', data.sender, flex: 10),
          _infoCell('联系电话', data.contact, flex: 10),
          _infoCell('作物信息', '${data.cropName} · ${data.growthStage}',
              flex: 12),
          _infoCell('防治对象', data.targets.join('、'), flex: 14, divider: false),
        ]),
      );
    }
    return Container(
      decoration: BoxDecoration(
        border: Border.all(color: const Color(0xFFDDE4DF)),
      ),
      child: Column(
        children: [
          Row(children: [
            _infoCell('农户/委托方', data.sender, flex: 10),
            _infoCell('联系电话', data.contact, flex: 10),
            _infoCell('地块名称', data.plotName.isEmpty ? '—' : data.plotName,
                flex: 9),
            _infoCell('地块位置', data.plotLocation, flex: 13, divider: false),
          ]),
          const Divider(height: 1, color: Color(0xFFE2E4E2)),
          Row(children: [
            _infoCell('作物信息', '${data.cropName} · ${data.growthStage}', flex: 11),
            _infoCell(
                '作业面积/详情',
                _hasArea
                    ? '${_num(data.area)} 亩 · ${data.areaNote}'
                    : '—',
                flex: 13),
            _infoCell('种植年份', data.plantYear.isEmpty ? '—' : data.plantYear,
                flex: 9),
            _infoCell('防治对象', data.targets.join('、'), flex: 11, divider: false),
          ]),
        ],
      ),
    );
  }

  Widget _infoCell(String label, String value,
      {int flex = 1, bool divider = true}) {
    return Expanded(
      flex: flex,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 6),
        decoration: BoxDecoration(
          border: divider
              ? const Border(right: BorderSide(color: Color(0xFFE2E4E2)))
              : null,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(label,
                style: const TextStyle(fontSize: 7.3, color: Color(0xFF8A9A90))),
            const SizedBox(height: 1),
            Text(value.isEmpty ? '—' : value,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                    fontSize: 10.2,
                    fontWeight: FontWeight.w600,
                    height: 1.3,
                    color: Color(0xFF26332B))),
          ],
        ),
      ),
    );
  }

  // ==================== 二、药剂处方表 ====================

  Widget _medicineTable() {
    const widths = [30.0, 150.0, 128.0, 32.0, 100.0, 60.0, 60.0, 130.0];
    const headers = ['序号', '药剂名称', '有效成分及含量', '剂型', '农药登记证号', '亩用量', '总用量', '备注'];
    return Container(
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
                  _tableCell(headers[i], widths[i],
                      bold: true, color: const Color(0xFF276B48)),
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
    );
  }

  Widget _tableCell(String text, double width,
      {bool bold = false, bool center = false, Color? color}) {
    return Container(
      width: width,
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 6),
      child: Text(
        text,
        textAlign: center ? TextAlign.center : TextAlign.left,
        style: TextStyle(
          fontSize: 9,
          height: 1.3,
          fontWeight: bold ? FontWeight.w700 : FontWeight.w400,
          color: color ?? const Color(0xFF3A463E),
        ),
      ),
    );
  }

  Widget _facts() {
    final facts = [
      '亩施液量 ${_num(data.sprayVolume)} L/亩',
      '总药量 ${_hasArea ? '${_num(data.totalVolume)} L' : '—'}',
      '计划喷施 ${data.plannedTimes} 次',
      '单次喷施 ${_hasArea ? '${_num(data.singleVolume)} L' : '—'}',
      '安全间隔期 ${data.intervalDays} 天',
      '现混现用 ${data.mixWindow}',
    ];
    return Wrap(
      spacing: 6,
      runSpacing: 3,
      children: [
        for (final f in facts)
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
            decoration: BoxDecoration(
              color: const Color(0xFFEAF4EE),
              borderRadius: BorderRadius.circular(2),
            ),
            child: Text(f,
                style:
                    const TextStyle(fontSize: 8.3, color: Color(0xFF276B48))),
          ),
      ],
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
          for (var i = 0; i < items.length; i += 4) ...[
            if (i > 0) const Divider(height: 1, color: Color(0xFFE2E4E2)),
            Row(
              children: [
                for (var j = 0; j < 4; j++)
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 7, vertical: 6),
                      child: i + j < items.length
                          ? Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(items[i + j][0],
                                    style: const TextStyle(
                                        fontSize: 7.3,
                                        color: Color(0xFF8A9A90))),
                                const SizedBox(height: 1),
                                Text(items[i + j][1],
                                    style: const TextStyle(
                                        fontSize: 10.2,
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
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 7),
      decoration: BoxDecoration(
        border: Border.all(color: const Color(0xFFE2E4E2)),
      ),
      child: Row(
        children: [
          for (var i = 0; i < items.length; i++)
            Expanded(
              flex: i == items.length - 1 ? 3 : 2,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(items[i][0],
                      style: const TextStyle(
                          fontSize: 7.3, color: Color(0xFF8A9A90))),
                  const SizedBox(height: 1),
                  Text(items[i][1],
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                          fontSize: 9.8,
                          fontWeight: FontWeight.w600,
                          color: i == items.length - 1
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
        : '本次记录未匹配到云种植中同作物的田块，暂不核算总药量与作业时长；表中亩用量与飞行参数可作为现场参考，建议先在云种植中圈地并种植对应作物后重新生成。';
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
      decoration: BoxDecoration(
        color: const Color(0xFFF3F8F5),
        borderRadius: BorderRadius.circular(3),
      ),
      child: Text(text,
          style: const TextStyle(
              fontSize: 8.8, height: 1.5, color: Color(0xFF3A463E))),
    );
  }

  // ==================== 六/七、须知（双栏） ====================

  Widget _bullets(List<String> items) {
    final rows = <Widget>[];
    for (var i = 0; i < items.length; i += 2) {
      rows.add(Padding(
        padding: const EdgeInsets.only(bottom: 3),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: _bullet(items[i])),
            const SizedBox(width: 12),
            Expanded(
              child: i + 1 < items.length
                  ? _bullet(items[i + 1])
                  : const SizedBox.shrink(),
            ),
          ],
        ),
      ));
    }
    return Column(children: rows);
  }

  Widget _bullet(String text) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          margin: const EdgeInsets.only(top: 3),
          width: 3,
          height: 3,
          decoration: const BoxDecoration(color: _green, shape: BoxShape.circle),
        ),
        const SizedBox(width: 5),
        Expanded(
          child: Text(text,
              style: const TextStyle(
                  fontSize: 8.8, height: 1.5, color: Color(0xFF3A463E))),
        ),
      ],
    );
  }

  static String _num(double v) {
    if (v == v.roundToDouble()) return v.toStringAsFixed(0);
    return v.toStringAsFixed(1);
  }
}
