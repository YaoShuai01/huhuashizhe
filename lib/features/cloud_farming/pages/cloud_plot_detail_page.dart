import 'dart:async';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path_provider/path_provider.dart';

import '../../../core/layout/tablet_layout.dart';
import '../models/cloud_models.dart';
import '../services/cloud_engine.dart';
import '../services/cloud_farm_controller.dart';
import '../widgets/cloud_map.dart';
import '../widgets/cloud_widgets.dart';

class CloudPlotDetailPage extends ConsumerStatefulWidget {
  final String plotId;

  const CloudPlotDetailPage({super.key, required this.plotId});

  @override
  ConsumerState<CloudPlotDetailPage> createState() => _CloudPlotDetailPageState();
}

class _CloudPlotDetailPageState extends ConsumerState<CloudPlotDetailPage> {
  bool _photo = false;
  /// 模拟植株叠加比例：0 = 纯照片，100 = 完整模拟层（默认 42%，打开即可见生长层）
  int _simMix = 42;
  int? _simDay;
  bool _playing = false;
  Timer? _playTimer;

  @override
  void dispose() {
    _playTimer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final c = ref.watch(cloudFarmProvider);
    final plot = c.plotById(widget.plotId);
    if (plot == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('田块详情')),
        body: const Center(child: Text('田块不存在')),
      );
    }
    final baseGrowth = c.growth(plot);
    final crop = CloudSeed.cropOf(plot.cropId);
    final simDay = _simDay;
    final g = (baseGrowth != null && crop != null && simDay != null)
        ? _growthAt(plot, crop, simDay)
        : baseGrowth;
    final preview =
        simDay != null && baseGrowth != null && simDay.round() != baseGrowth.day;
    final moisture = (g != null && preview)
        ? CloudEngine.moistureFor(
            soilKey: plot.soil,
            irrigationKey: plot.irrigation,
            lastWaterAt: plot.lastWaterAt,
            stageIdx: g.idx,
          )
        : c.moisture(plot);
    final advice = preview
        ? CloudEngine.waterAdvice(moisture, c.state.settings.moistureThreshold)
        : c.waterAdvice(plot);
    final alerts = c.alertsFor(plot.id);
    final hasPhoto = _hasPhoto(plot);

    return Scaffold(
      appBar: AppBar(
        title: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(plot.name),
            const SizedBox(height: 2),
            Text(
              crop != null
                  ? '${crop.name} · ${g?.stage.name ?? ''}期 · ${plot.area.toStringAsFixed(1)}亩'
                  : '${plot.area.toStringAsFixed(1)}亩 · 待种植',
              style: const TextStyle(fontSize: 10, color: Colors.white70),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: '返回 App 首页',
            onPressed: () => context.go('/home'),
            icon: const Icon(Icons.home_outlined),
          ),
          IconButton(
            tooltip: '拍照',
            onPressed: () => _pickPhoto(plot.id, ImageSource.camera),
            icon: const Icon(Icons.photo_camera_outlined),
          ),
          IconButton(
            tooltip: '地图',
            onPressed: () => context.go('/cloud-farm'),
            icon: const Icon(Icons.map_outlined),
          ),
          IconButton(
            tooltip: '删除田块',
            onPressed: () => _confirmDelete(plot),
            icon: const Icon(Icons.delete_outline, color: Colors.redAccent),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 26),
        children: [
          _scene(plot, g, crop, preview, hasPhoto),
          if (_photo) _photoToolbar(plot, hasPhoto),
          if (_photo && g != null) _simMixRow(),
          if (g != null) ...[
            const SizedBox(height: 10),
            _timelineCard(plot, g),
          ],
          const SizedBox(height: 12),
          if (g == null)
            _emptyPlanting(context, plot, c.location)
          else ...[
            _summaryCard(plot, g, preview),
            const SizedBox(height: 12),
            _metricsGrid(plot, g),
            const SizedBox(height: 12),
            _moistureCard(c, plot, moisture, advice, g, preview),
            const SizedBox(height: 12),
            _modelCard(plot, c.location),
            const SizedBox(height: 14),
            _actions(c, plot),
            if (alerts.isNotEmpty) ...[
              const CloudSectionHead(title: '田块提醒', sub: '按优先级排序'),
              for (final alert in alerts)
                CloudAlertCard(
                  alert: alert,
                  plotName: plot.name,
                  onDone: () {
                    if (alert.type == 'calibrate') {
                      _openCalibrate(c, plot);
                    } else {
                      c.handleAlert(alert);
                      _toast('${alert.actionText}已记录');
                    }
                  },
                  onSnooze: () {
                    c.snooze(alert.id);
                    _toast('已稍后提醒');
                  },
                ),
            ],
            CloudSectionHead(title: '农事记录', sub: '${plot.logs.length} 条'),
            _logs(plot),
          ],
        ],
      ),
    );
  }

  Widget _scene(
    CloudPlot plot,
    GrowthInfo? g,
    CropInfo? crop,
    bool preview,
    bool hasPhoto,
  ) {
    // 当前阶段对应的植株形态 + 阶段内进度（让叠层随日期逐日生长）
    final form = g == null ? 0 : _growthForm(g.stage.name);
    final inner = ((g?.stagePct ?? 0) / 100).clamp(0.0, 1.0);
    final photoPath = plot.photoPath;
    return ClipRRect(
      borderRadius: BorderRadius.circular(16),
      child: SizedBox(
        height: 188,
        child: Stack(
          children: [
            Positioned.fill(
              child: !_photo
                  ? CropScene(
                      stageIdx: form,
                      height: 188,
                      // 动态模式也按作物绘制，保证「动态 / 实景」形态一致
                      plantPainter: (canvas, base, unit, idx, sway) =>
                          _paintPlant(canvas, base, unit, idx, sway,
                              plot.cropId ?? 'rapeseed'),
                    )
                  : hasPhoto
                      ? Image.file(
                          File(photoPath!),
                          fit: BoxFit.cover,
                          errorBuilder: (_, __, ___) => MiniPlotMap(
                            polygon: plot.polygon,
                            zoom: 18,
                          ),
                        )
                      : MiniPlotMap(polygon: plot.polygon, zoom: 18),
            ),
            if (_photo && g != null && _simMix > 0)
              Positioned.fill(
                child: IgnorePointer(
                  child: Opacity(
                    opacity: (_simMix / 100).clamp(0.0, 1.0),
                    child: CustomPaint(
                      painter: _SceneOverlayPainter(
                        cropId: plot.cropId ?? 'rapeseed',
                        stageIdx: form,
                        inner: inner,
                      ),
                    ),
                  ),
                ),
              ),
            Positioned(
              top: 10,
              left: 10,
              right: 118,
              child: Align(
                alignment: Alignment.centerLeft,
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
                  decoration: BoxDecoration(
                    color: Colors.black.withValues(alpha: 0.45),
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(_photo ? Icons.layers_outlined : Icons.eco,
                          size: 12, color: Colors.white),
                      const SizedBox(width: 4),
                      Flexible(
                        child: Text(
                          g == null
                              ? '尚未选择作物'
                              : _photo
                                  ? '实景叠加 · 模拟${g.stage.name}期 · 第 ${g.day} 天'
                                  : '${g.stage.name}期 · 第 ${g.day} 天',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style:
                              const TextStyle(fontSize: 10, color: Colors.white),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
            if (_photo)
              Positioned(
                left: 10,
                bottom: 38,
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                  decoration: BoxDecoration(
                    color: Colors.black.withValues(alpha: 0.42),
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Text(
                    !hasPhoto
                        ? (_simMix > 0
                            ? '卫星底图 · 已叠加生长模拟，拍实景更直观'
                            : '卫星底图 · 拍照后在实景上叠加模拟')
                        : _simMix > 0
                            ? '我的实景照片 · 生长模拟已叠加'
                            : '我的实景照片 · 拖动滑杆叠加模拟',
                    style: const TextStyle(fontSize: 9, color: Colors.white),
                  ),
                ),
              ),
            if (preview || (_photo && g != null))
              Positioned(
                right: 10,
                bottom: 38,
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                  decoration: BoxDecoration(
                    color: Colors.white.withValues(alpha: 0.92),
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Text(
                    preview
                        ? '预览 · 第 ${g?.day ?? 0} 天'
                        : '生长 ${g?.pct.round() ?? 0}%',
                    style: TextStyle(
                      fontSize: 9,
                      fontWeight: FontWeight.w600,
                      color: Theme.of(context).colorScheme.primary,
                    ),
                  ),
                ),
              ),
            Positioned(
              top: 8,
              right: 8,
              child: Container(
                decoration: BoxDecoration(
                  color: Colors.black.withValues(alpha: 0.42),
                  borderRadius: BorderRadius.circular(20),
                ),
                child: Row(
                  children: [
                    _modeBtn('动态', !_photo, () => setState(() => _photo = false)),
                    _modeBtn('实景', _photo, () => setState(() => _photo = true)),
                  ],
                ),
              ),
            ),
            Positioned(
              left: 10,
              right: 10,
              bottom: 10,
              child: Row(
                children: [
                  CloudTag(
                    crop != null ? '${crop.name} ${crop.variety}' : '待种植',
                    color: Colors.white,
                  ),
                  const SizedBox(width: 6),
                  if (g != null)
                    CloudTag('${g.stage.name}期 · ${g.pct.round()}%',
                        color: Colors.white),
                  const Spacer(),
                  CloudTag('${plot.area.toStringAsFixed(1)} 亩', color: Colors.white),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _modeBtn(String text, bool active, VoidCallback onTap) {
    return Material(
      color: active ? Colors.white : Colors.transparent,
      borderRadius: BorderRadius.circular(20),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(20),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
          child: Text(
            text,
            style: TextStyle(
              fontSize: 10,
              fontWeight: FontWeight.w600,
              color: active ? const Color(0xFF1B2A1E) : Colors.white,
            ),
          ),
        ),
      ),
    );
  }

  /// 按指定天数推算阶段 / 进度 / 剩余天数（仅本页预览用）
  GrowthInfo _growthAt(CloudPlot plot, CropInfo crop, int day) {
    final d = day.clamp(0, crop.cycle).toInt();
    var idx = 0;
    for (var i = 0; i < crop.stages.length; i++) {
      if (d >= crop.stages[i].s) idx = i;
    }
    final stage = crop.stages[idx];
    final span = math.max(1, stage.e - stage.s);
    final inner = ((d - stage.s) / span).clamp(0.0, 1.0);
    final pct = plot.harvested
        ? 100.0
        : (stage.sp + (stage.ep - stage.sp) * inner + plot.pctOffset)
            .clamp(0.0, 100.0);
    final next = idx + 1 < crop.stages.length ? crop.stages[idx + 1] : null;
    return GrowthInfo(
      rawDay: d,
      day: d,
      cycle: crop.cycle,
      idx: idx,
      stage: stage,
      stages: crop.stages,
      crop: crop,
      pct: pct,
      next: next,
      daysLeft: math.max(0, crop.cycle - d),
      daysToNext: next == null ? 0 : math.max(0, next.s - d),
      stagePct: (inner * 100).round(),
    );
  }

  void _togglePlay(GrowthInfo g) {
    if (_playing) {
      _stopPlay();
      return;
    }
    var start = _simDay ?? g.day;
    if (start >= g.cycle) start = 0;
    setState(() {
      _simDay = start;
      _playing = true;
    });
    _playTimer = Timer.periodic(const Duration(milliseconds: 130), (timer) {
      if (!mounted) {
        timer.cancel();
        return;
      }
      final current = _simDay ?? 0;
      if (current >= g.cycle) {
        _stopPlay();
        return;
      }
      final next = current + 1;
      setState(() => _simDay = next);
      if (next >= g.cycle) _stopPlay();
    });
  }

  void _stopPlay() {
    _playTimer?.cancel();
    _playTimer = null;
    if (_playing) setState(() => _playing = false);
  }

  void _resetDay() {
    _stopPlay();
    setState(() => _simDay = null);
    _toast('已回到今天');
  }

  bool _hasPhoto(CloudPlot plot) {
    final path = plot.photoPath;
    if (path == null || path.isEmpty) return false;
    try {
      return File(path).existsSync();
    } catch (_) {
      return false;
    }
  }

  /// 实景模式下的照片入口：无照片时拍照 / 相册，有照片时更换 / 移除
  Widget _photoToolbar(CloudPlot plot, bool hasPhoto) {
    final primary = Theme.of(context).colorScheme.primary;
    final style = OutlinedButton.styleFrom(
      minimumSize: const Size(0, 34),
      padding: const EdgeInsets.symmetric(horizontal: 8),
      foregroundColor: primary,
    );
    final buttons = hasPhoto
        ? [
            OutlinedButton.icon(
              onPressed: () => _openShot(plot),
              icon: const Icon(Icons.swap_horiz, size: 15),
              label: const Text('更换照片', style: TextStyle(fontSize: 11.5)),
              style: style,
            ),
            OutlinedButton.icon(
              onPressed: () => _removePhoto(plot),
              icon: const Icon(Icons.delete_outline, size: 15),
              label: const Text('移除照片', style: TextStyle(fontSize: 11.5)),
              style: style,
            ),
          ]
        : [
            OutlinedButton.icon(
              onPressed: () => _pickPhoto(plot.id, ImageSource.camera),
              icon: const Icon(Icons.photo_camera_outlined, size: 15),
              label: const Text('拍照', style: TextStyle(fontSize: 11.5)),
              style: style,
            ),
            OutlinedButton.icon(
              onPressed: () => _pickPhoto(plot.id, ImageSource.gallery),
              icon: const Icon(Icons.photo_library_outlined, size: 15),
              label: const Text('从相册选择', style: TextStyle(fontSize: 11.5)),
              style: style,
            ),
          ];
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Row(
        children: [
          for (var i = 0; i < buttons.length; i++) ...[
            if (i > 0) const SizedBox(width: 8),
            Expanded(child: buttons[i]),
          ],
        ],
      ),
    );
  }

  Future<void> _pickPhoto(String plotId, ImageSource source) async {
    final fromCamera = source == ImageSource.camera;
    final controller = ref.read(cloudFarmProvider);
    try {
      final file = await ImagePicker().pickImage(
        source: source,
        maxWidth: 1600,
        imageQuality: 85,
      );
      if (file == null) return; // 用户取消
      // 相册/相机返回的是缓存文件，复制到 documents 目录避免被系统清理
      final docs = await getApplicationDocumentsDirectory();
      final photosDir = Directory('${docs.path}/huhuashizhe_data/photos');
      await photosDir.create(recursive: true);
      final saved = '${photosDir.path}/${plotId}_'
          '${DateTime.now().millisecondsSinceEpoch}.jpg';
      await file.saveTo(saved);
      controller.setPlotPhoto(plotId, saved);
      if (!mounted) return;
      setState(() {
        _photo = true;
        if (_simMix == 0) _simMix = 42; // 拍完即可见模拟叠加
      });
      _toast('实景照片已保存，已叠加生长模拟，可拖动滑杆调节');
    } on PlatformException {
      _toast(fromCamera ? '未获得相机权限，可改用相册' : '相册暂不可用，请稍后重试');
    } catch (_) {
      _toast(fromCamera ? '未获得相机权限，可改用相册' : '照片读取失败，请重试');
    }
  }

  void _removePhoto(CloudPlot plot) {
    ref.read(cloudFarmProvider).setPlotPhoto(plot.id, null);
    _toast('已移除实景照片');
  }

  /// 删除田块（文案对齐网页版删除弹层）
  Future<void> _confirmDelete(CloudPlot plot) async {
    final crop = CloudSeed.cropOf(plot.cropId);
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('删除田块'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('${plot.name} · ${plot.area.toStringAsFixed(1)} 亩',
                style: const TextStyle(fontSize: 12)),
            const SizedBox(height: 12),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.error_outline,
                    size: 15, color: Theme.of(ctx).colorScheme.error),
                const SizedBox(width: 6),
                const Expanded(
                  child: Text(
                    '删除后 GPS 边界、作物档案与生长记录都会移除，且无法恢复。',
                    style: TextStyle(fontSize: 12, height: 1.5),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                Icon(Icons.eco_outlined,
                    size: 14, color: Theme.of(ctx).colorScheme.primary),
                const SizedBox(width: 6),
                Text(
                  crop != null ? '${crop.name} · ${crop.variety}' : '当前为空闲田块',
                  style: const TextStyle(fontSize: 11.5),
                ),
              ],
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('取消'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            style: TextButton.styleFrom(
              foregroundColor: Theme.of(ctx).colorScheme.error,
            ),
            child: const Text('确认删除'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    ref.read(cloudFarmProvider).deletePlot(plot.id);
    if (context.canPop()) {
      context.pop();
    } else {
      context.go('/cloud-farm');
    }
  }

  Widget _simMixRow() {
    return Padding(
      padding: const EdgeInsets.fromLTRB(2, 6, 2, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.layers_outlined,
                  size: 13, color: Theme.of(context).colorScheme.primary),
              const SizedBox(width: 4),
              const Text('照片 ←→ 模拟',
                  style:
                      TextStyle(fontSize: 10.5, fontWeight: FontWeight.w600)),
              const Spacer(),
              Text('叠加 $_simMix%',
                  style: TextStyle(fontSize: 10, color: cloudHint(context))),
            ],
          ),
          SizedBox(
            height: 26,
            child: Row(
              children: [
                Text('照片',
                    style: TextStyle(fontSize: 10, color: cloudHint(context))),
                Expanded(
                  child: SliderTheme(
                    data: SliderTheme.of(context).copyWith(
                      trackHeight: 3,
                      thumbShape:
                          const RoundSliderThumbShape(enabledThumbRadius: 7),
                      overlayShape:
                          const RoundSliderOverlayShape(overlayRadius: 12),
                    ),
                    child: Slider(
                      value: _simMix.toDouble(),
                      min: 0,
                      max: 100,
                      onChanged: (v) => setState(() => _simMix = v.round()),
                    ),
                  ),
                ),
                Text('模拟',
                    style: TextStyle(fontSize: 10, color: cloudHint(context))),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _timelineCard(CloudPlot plot, GrowthInfo g) {
    final day = g.day;
    final cycle = g.cycle;
    return CloudCard(
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              CloudPillButton(
                text: _playing ? '暂停' : '播放',
                active: _playing,
                icon: _playing ? Icons.pause : Icons.play_arrow,
                onTap: () => _togglePlay(g),
              ),
              const SizedBox(width: 10),
              Text('第 $day 天',
                  style: const TextStyle(
                      fontSize: 14, fontWeight: FontWeight.w700)),
              Text(' / 共 $cycle 天',
                  style: TextStyle(fontSize: 10, color: cloudHint(context))),
              const Spacer(),
              CloudPillButton(
                text: '今天',
                active: _simDay == null,
                icon: Icons.today_outlined,
                onTap: _resetDay,
              ),
            ],
          ),
          SliderTheme(
            data: SliderTheme.of(context).copyWith(
              trackHeight: 4,
              thumbShape: const RoundSliderThumbShape(enabledThumbRadius: 8),
              overlayShape: const RoundSliderOverlayShape(overlayRadius: 14),
            ),
            child: Slider(
              value: day.toDouble().clamp(0, cycle.toDouble()).toDouble(),
              min: 0,
              max: cycle.toDouble(),
              label: '第 $day 天',
              onChanged: (v) {
                _stopPlay();
                setState(() => _simDay = v.round());
              },
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 2),
            child: Row(
              children: [
                Text('播种 0 天',
                    style: TextStyle(fontSize: 9.5, color: cloudHint(context))),
                const Spacer(),
                Text('成熟 $cycle 天',
                    style: TextStyle(fontSize: 9.5, color: cloudHint(context))),
              ],
            ),
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () => _openCloseup(plot, g),
                  icon: const Icon(Icons.eco_outlined, size: 15),
                  label: const Text('幼苗特写', style: TextStyle(fontSize: 11.5)),
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(0, 34),
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                    foregroundColor: Theme.of(context).colorScheme.primary,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () => _openShot(plot),
                  icon: const Icon(Icons.photo_camera_outlined, size: 15),
                  label: const Text('拍实景', style: TextStyle(fontSize: 11.5)),
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(0, 34),
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                    foregroundColor: Theme.of(context).colorScheme.primary,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(Icons.info_outline, size: 12, color: cloudHint(context)),
              const SizedBox(width: 4),
              Expanded(
                child: Text(
                  '拖动时间轴可查看任意一天，场景、阶段、进度与墒情按该天重算',
                  style: TextStyle(
                      fontSize: 9.5, height: 1.45, color: cloudHint(context)),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  void _openShot(CloudPlot plot) {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => _Sheet(
        title: '拍一张田地实景',
        subtitle: '云田会把发芽、长叶、开花的过程直接叠加到你的照片上',
        children: [
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: cloudSoft(
                  Theme.of(ctx).colorScheme.primary, ctx,
                  light: 0.06, dark: 0.14),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.photo_camera_outlined,
                    size: 20, color: Theme.of(ctx).colorScheme.primary),
                const SizedBox(width: 10),
                const Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('建议站在田边、顺垄拍摄',
                          style: TextStyle(
                              fontSize: 12, fontWeight: FontWeight.w700)),
                      SizedBox(height: 3),
                      Text(
                        '保持地平线在画面下三分之一，包含天空与土壤，叠加效果更自然。',
                        style: TextStyle(fontSize: 10.5, height: 1.5),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 10),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(Icons.info_outline, size: 13, color: cloudHint(ctx)),
              const SizedBox(width: 5),
              Expanded(
                child: Text(
                  '照片仅保存在本机，不会上传服务器，可随时更换或移除。',
                  style: TextStyle(
                      fontSize: 10.5, height: 1.5, color: cloudHint(ctx)),
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () {
                    Navigator.pop(ctx);
                    _pickPhoto(plot.id, ImageSource.camera);
                  },
                  icon: const Icon(Icons.photo_camera_outlined, size: 16),
                  label: const Text('拍照', style: TextStyle(fontSize: 12.5)),
                  style: OutlinedButton.styleFrom(
                      minimumSize: const Size(0, 40)),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: FilledButton.icon(
                  onPressed: () {
                    Navigator.pop(ctx);
                    _pickPhoto(plot.id, ImageSource.gallery);
                  },
                  icon: const Icon(Icons.photo_library_outlined, size: 16),
                  label:
                      const Text('从相册选择', style: TextStyle(fontSize: 12.5)),
                  style: FilledButton.styleFrom(
                      minimumSize: const Size(0, 40)),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  void _openCloseup(CloudPlot plot, GrowthInfo g) {
    final early = g.idx <= 2;
    final crop = g.crop;
    final labels = early
        ? const [
            ('子叶', '供幼苗初期光合，遇光后展开'),
            ('真叶', '带叶脉，决定后续长势'),
            ('根', '向下扎根吸收水分'),
            ('茎', '连接根与叶，逐日增高'),
          ]
        : [
            ('茎', '随生长加粗、拔高'),
            ('叶片', '叶脉清晰，叶色反映氮素'),
            (g.idx >= 5 ? '花果' : '新叶', g.idx >= 5 ? '进入生殖生长' : '持续分化'),
            ('根际', '土壤湿度影响吸收'),
          ];
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => _Sheet(
        title: '幼苗特写',
        subtitle: '${plot.name} · ${crop.name} · ${g.stage.name}期 · 第 ${g.day} 天',
        children: [
          AspectRatio(
            aspectRatio: 4 / 3,
            child: ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: LayoutBuilder(
                builder: (ctx, box) => Stack(
                  children: [
                    Positioned.fill(
                      child: CustomPaint(
                        painter: _CloseupPainter(
                          cropId: plot.cropId ?? 'rapeseed',
                          stageIdx: _growthForm(g.stage.name),
                        ),
                      ),
                    ),
                    _closeupLabel(
                        ctx,
                        box,
                        early ? '子叶' : '叶片',
                        early ? 0.12 : 0.10,
                        early ? 0.52 : 0.30),
                    _closeupLabel(
                        ctx,
                        box,
                        early ? '真叶' : (g.idx >= 5 ? '花果' : '新叶'),
                        early ? 0.62 : 0.64,
                        early ? 0.44 : 0.18),
                    _closeupLabel(
                        ctx, box, '茎', 0.46, early ? 0.68 : 0.52),
                    _closeupLabel(
                        ctx, box, early ? '根' : '根际', 0.54, 0.86),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 10),
          for (var i = 0; i < labels.length; i += 2)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(child: _closeupNote(ctx, labels[i])),
                  const SizedBox(width: 8),
                  Expanded(
                    child: i + 1 < labels.length
                        ? _closeupNote(ctx, labels[i + 1])
                        : const SizedBox.shrink(),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _closeupLabel(
      BuildContext ctx, BoxConstraints box, String text, double dx, double dy) {
    return Positioned(
      left: box.maxWidth * dx,
      top: box.maxHeight * dy,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
        decoration: BoxDecoration(
          color: Colors.black.withValues(alpha: 0.42),
          borderRadius: BorderRadius.circular(10),
        ),
        child: Text(text,
            style: const TextStyle(fontSize: 9, color: Colors.white)),
      ),
    );
  }

  Widget _closeupNote(BuildContext ctx, (String, String) item) {
    final primary = Theme.of(ctx).colorScheme.primary;
    return Container(
      padding: const EdgeInsets.all(8),
      decoration: BoxDecoration(
        color: cloudSoft(primary, ctx, light: 0.05, dark: 0.12),
        borderRadius: BorderRadius.circular(9),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(item.$1,
              style: TextStyle(
                  fontSize: 10.5,
                  fontWeight: FontWeight.w700,
                  color: primary)),
          const SizedBox(height: 2),
          Text(item.$2,
              style: TextStyle(
                  fontSize: 9.5, height: 1.45, color: cloudSubtle(ctx))),
        ],
      ),
    );
  }

  Widget _emptyPlanting(
      BuildContext context, CloudPlot plot, CloudLocation location) {
    return Column(
      children: [
        CloudCard(
          child: Column(
            children: [
              Icon(Icons.check_circle_outline,
                  size: 34, color: Theme.of(context).colorScheme.primary),
              const SizedBox(height: 8),
              const Text('田块已完成 1:1 建模',
                  style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700)),
              const SizedBox(height: 4),
              Text(
                '${plot.area.toStringAsFixed(1)} 亩 · 周长 ${CloudEngine.perimeterM(plot.polygon)}m · ${plot.buildSource}',
                style: TextStyle(fontSize: 11, color: cloudHint(context)),
              ),
              const SizedBox(height: 12),
              SizedBox(
                width: double.infinity,
                child: FilledButton(
                  onPressed: () => context.push('/cloud-farm/plant',
                      extra: {'plotId': plot.id}),
                  child: const Text('选择作物，开始云种植'),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _modelCard(plot, location),
        const SizedBox(height: 12),
        _logs(plot),
      ],
    );
  }

  Widget _summaryCard(CloudPlot plot, GrowthInfo g, bool preview) {
    final stage = g.stage;
    return CloudCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              CloudRing(pct: g.pct, size: 60, stroke: 5.5),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(
                          child: Text(
                            '${g.crop.name} · ${g.crop.variety}',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                                fontSize: 14, fontWeight: FontWeight.w700),
                          ),
                        ),
                        const SizedBox(width: 6),
                        CloudTag(g.stage.name, color: const Color(0xFFF59100)),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      '播种 ${CloudEngine.fmtDate(plot.plantedAt ?? DateTime.now())} · 第 ${g.day} 天 / 共 ${g.cycle} 天${preview ? ' · 预览中' : ''}',
                      style: TextStyle(fontSize: 10.5, color: cloudSubtle(context)),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      stage.tip,
                      style: TextStyle(
                          fontSize: 10.5, height: 1.45, color: cloudHint(context)),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          _stageTrack(g),
          const SizedBox(height: 7),
          Row(
            children: [
              Text(g.stage.name,
                  style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      color: Theme.of(context).colorScheme.primary)),
              const Spacer(),
              Text('${g.stagePct}% / 本阶段',
                  style: TextStyle(fontSize: 9.5, color: cloudHint(context))),
            ],
          ),
        ],
      ),
    );
  }

  Widget _stageTrack(GrowthInfo g) {
    final primary = Theme.of(context).colorScheme.primary;
    return Row(
      children: [
        for (var i = 0; i < g.stages.length; i++)
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(right: i == g.stages.length - 1 ? 0 : 2),
              child: Column(
                children: [
                  Container(
                    height: 5,
                    decoration: BoxDecoration(
                      color: i <= g.idx
                          ? primary
                          : Theme.of(context)
                              .colorScheme
                              .onSurface
                              .withValues(alpha: 0.10),
                      borderRadius: BorderRadius.circular(3),
                    ),
                  ),
                  const SizedBox(height: 3),
                  Text(
                    g.stages[i].name,
                    maxLines: 1,
                    overflow: TextOverflow.clip,
                    style: TextStyle(
                      fontSize: 8,
                      color: i == g.idx ? primary : cloudHint(context),
                      fontWeight: i == g.idx ? FontWeight.w700 : FontWeight.w400,
                    ),
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }

  Widget _metricsGrid(CloudPlot plot, GrowthInfo g) {
    final harvestDate = (plot.plantedAt ?? DateTime.now()).add(Duration(days: g.cycle));
    return GridView(
      gridDelegate: adaptiveGridDelegate(
        context,
        childAspectRatio: 2.35,
        maxCrossAxisExtent: 420,
        spacing: 8,
      ),
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      children: [
        CloudMetricItem(
          icon: Icons.timelapse,
          label: '播种天数',
          value: '${g.day}',
          unit: '天',
          sub: '全周期 ${g.cycle} 天',
        ),
        CloudMetricItem(
          icon: Icons.flag_outlined,
          label: '距下一阶段',
          value: '${g.daysToNext}',
          unit: '天',
          sub: g.next?.name ?? '已到成熟期',
        ),
        CloudMetricItem(
          icon: Icons.event_outlined,
          label: '预计采收',
          value: CloudEngine.fmtDate(harvestDate),
          sub: '${g.daysLeft} 天后',
        ),
        CloudMetricItem(
          icon: Icons.scale_outlined,
          label: '亩产预估',
          value: '${g.crop.yield}',
          unit: 'kg',
          sub: '按本地均值',
        ),
      ],
    );
  }

  Widget _moistureCard(
    CloudFarmController c,
    CloudPlot plot,
    MoistureInfo m,
    WaterAdvice advice,
    GrowthInfo g,
    bool preview,
  ) {
    final tone = CloudEngine.toneColor(advice.tone);
    return CloudCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.water_drop_outlined,
                  size: 16, color: Theme.of(context).colorScheme.primary),
              const SizedBox(width: 5),
              const Text('墒情推断',
                  style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700)),
              const Spacer(),
              if (preview) ...[
                Text('第 ${g.day} 天',
                    style:
                        TextStyle(fontSize: 10, color: cloudHint(context))),
                const SizedBox(width: 8),
              ],
              CloudTag('AI 模型', color: Theme.of(context).colorScheme.primary),
            ],
          ),
          const SizedBox(height: 10),
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text('${m.value}',
                  style: const TextStyle(fontSize: 30, fontWeight: FontWeight.w700)),
              const Padding(
                padding: EdgeInsets.only(bottom: 5, left: 2),
                child: Text('%', style: TextStyle(fontSize: 12)),
              ),
              const SizedBox(width: 8),
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Text(
                  '阈值 ${c.state.settings.moistureThreshold}% · ${m.daysSince.floor()} 天未浇水',
                  style: TextStyle(fontSize: 10, color: cloudHint(context)),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Container(
            padding: const EdgeInsets.all(9),
            decoration: BoxDecoration(
              color: cloudSoft(tone, context, light: 0.10, dark: 0.20),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.auto_awesome, size: 13, color: tone),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(advice.text,
                      style: TextStyle(
                          fontSize: 10.5, height: 1.5, color: cloudSubtle(context))),
                ),
              ],
            ),
          ),
          const SizedBox(height: 10),
          for (final f in m.factors)
            Padding(
              padding: const EdgeInsets.only(bottom: 5),
              child: Row(
                children: [
                  SizedBox(
                    width: 72,
                    child: Text(f.label,
                        style:
                            TextStyle(fontSize: 10.5, color: cloudSubtle(context))),
                  ),
                  Expanded(
                    child: Text(f.note,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 10, color: cloudHint(context))),
                  ),
                  Text(
                    '${f.value >= 0 ? '+' : ''}${f.value.toStringAsFixed(1)}%',
                    style: TextStyle(
                      fontSize: 10.5,
                      fontWeight: FontWeight.w600,
                      color: f.value >= 0
                          ? Theme.of(context).colorScheme.primary
                          : const Color(0xFFD84343),
                    ),
                  ),
                ],
              ),
            ),
          const SizedBox(height: 4),
          SizedBox(
            width: double.infinity,
            child: OutlinedButton.icon(
              onPressed: () => _openWater(c, plot),
              icon: const Icon(Icons.water_drop_outlined, size: 15),
              label: const Text('记录灌溉', style: TextStyle(fontSize: 12)),
              style: OutlinedButton.styleFrom(
                minimumSize: const Size(0, 36),
                foregroundColor: Theme.of(context).colorScheme.primary,
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _modelCard(CloudPlot plot, CloudLocation location) {
    final size = CloudEngine.sizeM(plot.polygon);
    return CloudCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.view_in_ar_outlined,
                  size: 15, color: Theme.of(context).colorScheme.primary),
              const SizedBox(width: 5),
              const Text('1:1 云田建模',
                  style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700)),
              const Spacer(),
              CloudLinkButton(
                '地图',
                icon: Icons.map_outlined,
                onTap: () => _showMapSheet(plot),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              _modelItem('${plot.area.toStringAsFixed(1)} 亩', '面积'),
              _modelItem('${CloudEngine.perimeterM(plot.polygon)} m', '周长'),
              _modelItem(
                  '${size.width.round()}×${size.height.round()} m', '外接尺寸'),
              _modelItem('${plot.polygon.length} 点', '边界'),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            '${plot.buildSource} · 土壤 ${CloudSeed.soilOf(plot.soil).name} · ${CloudSeed.irrigationOf(plot.irrigation).name}',
            style: TextStyle(fontSize: 10, color: cloudHint(context)),
          ),
          const SizedBox(height: 7),
          Row(
            children: [
              Icon(Icons.place_outlined,
                  size: 12, color: Theme.of(context).colorScheme.primary),
              const SizedBox(width: 3),
              Expanded(
                child: Text(
                  location.name.isEmpty ? '位置未设置' : location.name,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                      fontSize: 10, color: cloudSubtle(context)),
                ),
              ),
              const SizedBox(width: 6),
              Text(
                cloudAccuracyText(location.accuracy),
                style: TextStyle(fontSize: 9.5, color: cloudHint(context)),
              ),
              const SizedBox(width: 8),
              Text(
                '${CloudEngine.fmtAgo(plot.lastCalibratedAt)}校准',
                style: TextStyle(fontSize: 9.5, color: cloudHint(context)),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _modelItem(String value, String label) {
    return Expanded(
      child: Column(
        children: [
          Text(value,
              style: const TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700)),
          const SizedBox(height: 1),
          Text(label, style: const TextStyle(fontSize: 9.5, color: Colors.grey)),
        ],
      ),
    );
  }

  Widget _actions(CloudFarmController c, CloudPlot plot) {
    final actions = [
      (Icons.water_drop_outlined, '浇水', () => _openWater(c, plot)),
      (Icons.science_outlined, '施肥', () => _openFert(c, plot)),
      (Icons.edit_note, '记录', () => _openNote(c, plot)),
      (Icons.tune, '校准', () => _openCalibrate(c, plot)),
    ];
    return Row(
      children: [
        for (final a in actions)
          Expanded(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 3),
              child: InkWell(
                onTap: a.$3,
                borderRadius: BorderRadius.circular(12),
                child: Container(
                  padding: const EdgeInsets.symmetric(vertical: 10),
                  decoration: BoxDecoration(
                    color: cloudCardColor(context),
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(
                        color: Theme.of(context)
                            .dividerColor
                            .withValues(alpha: 0.45)),
                  ),
                  child: Column(
                    children: [
                      Icon(a.$1,
                          size: 20, color: Theme.of(context).colorScheme.primary),
                      const SizedBox(height: 4),
                      Text(a.$2,
                          style: const TextStyle(
                              fontSize: 10.5, fontWeight: FontWeight.w600)),
                    ],
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }

  Widget _logs(CloudPlot plot) {
    if (plot.logs.isEmpty) {
      return CloudCard(
        child: Text('暂无农事记录',
            style: TextStyle(fontSize: 11, color: cloudHint(context))),
      );
    }
    return CloudCard(
      child: Column(
        children: [
          for (var i = 0; i < plot.logs.length; i++)
            IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Column(
                    children: [
                      Container(
                        width: 8,
                        height: 8,
                        margin: const EdgeInsets.only(top: 4),
                        decoration: BoxDecoration(
                          color: i == 0
                              ? Theme.of(context).colorScheme.primary
                              : cloudHint(context).withValues(alpha: 0.5),
                          shape: BoxShape.circle,
                        ),
                      ),
                      if (i != plot.logs.length - 1)
                        Expanded(
                          child: Container(
                            width: 1,
                            margin: const EdgeInsets.symmetric(vertical: 2),
                            color: Theme.of(context)
                                .dividerColor
                                .withValues(alpha: 0.6),
                          ),
                        ),
                    ],
                  ),
                  const SizedBox(width: 9),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Expanded(
                                child: Text(plot.logs[i].title,
                                    style: const TextStyle(
                                        fontSize: 11.5,
                                        fontWeight: FontWeight.w600)),
                              ),
                              Text(
                                '${CloudEngine.fmtMd(plot.logs[i].t)} ${plot.logs[i].t.hour.toString().padLeft(2, '0')}:${plot.logs[i].t.minute.toString().padLeft(2, '0')}',
                                style: TextStyle(
                                    fontSize: 9, color: cloudHint(context)),
                              ),
                            ],
                          ),
                          const SizedBox(height: 2),
                          Text(plot.logs[i].desc,
                              style: TextStyle(
                                  fontSize: 10,
                                  height: 1.45,
                                  color: cloudSubtle(context))),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  // ---------- 弹层 ----------
  void _showMapSheet(CloudPlot plot) {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => SizedBox(
        height: MediaQuery.of(ctx).size.height * 0.62,
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 14, 8, 8),
              child: Row(
                children: [
                  Text(plot.name,
                      style: const TextStyle(
                          fontSize: 15, fontWeight: FontWeight.w700)),
                  const SizedBox(width: 8),
                  CloudTag('${plot.area.toStringAsFixed(1)} 亩',
                      color: Theme.of(ctx).colorScheme.primary),
                  const Spacer(),
                  IconButton(
                    onPressed: () => Navigator.pop(ctx),
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
            ),
            Expanded(
              child: ClipRRect(
                borderRadius:
                    const BorderRadius.vertical(top: Radius.circular(12)),
                child: CloudFarmMap(
                  plots: [plot],
                  selectedId: plot.id,
                  zoom: 17,
                  center: centroidOf(plot.polygon),
                ),
              ),
            ),
            SafeArea(
              top: false,
              child: Padding(
                padding: const EdgeInsets.all(10),
                child: Text(
                  '边界 ${plot.polygon.length} 点 · 周长 ${CloudEngine.perimeterM(plot.polygon)}m · ${plot.buildSource}',
                  style: TextStyle(fontSize: 10, color: cloudHint(ctx)),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _openWater(CloudFarmController c, CloudPlot plot) {
    showModalBottomSheet(
      context: context,
      builder: (ctx) => _Sheet(
        title: '记录灌溉',
        subtitle:
            '${CloudSeed.irrigationOf(plot.irrigation).name} · 建议 15—18m³/亩',
        children: [
          Text(
            c.waterAdvice(plot).text,
            style: TextStyle(fontSize: 11.5, height: 1.55, color: cloudSubtle(ctx)),
          ),
          const SizedBox(height: 14),
          SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              onPressed: () {
                c.waterPlot(plot);
                Navigator.pop(ctx);
                _toast('灌溉已记录，墒情将同步更新');
              },
              icon: const Icon(Icons.check, size: 17),
              label: const Text('确认已灌溉'),
            ),
          ),
        ],
      ),
    );
  }

  void _openFert(CloudFarmController c, CloudPlot plot) {
    final controller = TextEditingController(text: plot.fertilizer);
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => Padding(
        padding:
            EdgeInsets.only(bottom: MediaQuery.of(ctx).viewInsets.bottom),
        child: _Sheet(
          title: '记录施肥',
          subtitle: '填写肥料与用量，写入农事记录',
          children: [
            TextField(
              controller: controller,
              autofocus: true,
              style: const TextStyle(fontSize: 13),
              decoration: const InputDecoration(hintText: '如：复合肥 15kg/亩'),
            ),
            const SizedBox(height: 14),
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                onPressed: () {
                  c.fertilizerPlot(plot, desc: controller.text);
                  Navigator.pop(ctx);
                  _toast('施肥已记录');
                },
                icon: const Icon(Icons.check, size: 17),
                label: const Text('确认已施肥'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _openNote(CloudFarmController c, CloudPlot plot) {
    final controller = TextEditingController();
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => Padding(
        padding:
            EdgeInsets.only(bottom: MediaQuery.of(ctx).viewInsets.bottom),
        child: _Sheet(
          title: '现场记录',
          subtitle: '记录长势、病虫害或农事操作',
          children: [
            TextField(
              controller: controller,
              autofocus: true,
              minLines: 3,
              maxLines: 5,
              style: const TextStyle(fontSize: 13),
              decoration: const InputDecoration(hintText: '如：叶片浓绿，密度均匀…'),
            ),
            const SizedBox(height: 14),
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                onPressed: () {
                  c.addNote(plot, controller.text);
                  Navigator.pop(ctx);
                  _toast('记录已保存');
                },
                icon: const Icon(Icons.check, size: 17),
                label: const Text('保存记录'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _openCalibrate(CloudFarmController c, CloudPlot plot) {
    var value = 0;
    final g = c.growth(plot);
    showModalBottomSheet(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) => _Sheet(
          title: '校准云田长势',
          subtitle: '拍照或巡田后，修正云田与实体的进度偏差',
          children: [
            Row(
              children: [
                Text('当前 ${g?.pct.round() ?? 0}%',
                    style: const TextStyle(fontSize: 12)),
                const Spacer(),
                Text(
                  '修正后 ${((g?.pct ?? 0) + value).clamp(0, 100).round()}%',
                  style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                      color: Theme.of(ctx).colorScheme.primary),
                ),
              ],
            ),
            Slider(
              value: value.toDouble(),
              min: -10,
              max: 10,
              divisions: 10,
              label: '${value >= 0 ? '+' : ''}$value%',
              onChanged: (v) => setSheet(() => value = v.round()),
            ),
            Text(
              '拍照比对可自动识别株高、叶色与密度；当前演示使用手动修正值。',
              style: TextStyle(fontSize: 10.5, height: 1.5, color: cloudHint(ctx)),
            ),
            const SizedBox(height: 14),
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                onPressed: () {
                  c.calibrate(plot, value);
                  Navigator.pop(ctx);
                  _toast('长势已校准');
                },
                icon: const Icon(Icons.sync, size: 17),
                label: const Text('确认校准'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _toast(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(text), duration: const Duration(seconds: 2)),
    );
  }
}

class _Sheet extends StatelessWidget {
  final String title;
  final String subtitle;
  final List<Widget> children;

  const _Sheet({
    required this.title,
    required this.subtitle,
    required this.children,
  });

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(18, 16, 18, 18),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(title,
                      style: const TextStyle(
                          fontSize: 16, fontWeight: FontWeight.w700)),
                ),
                IconButton(
                  onPressed: () => Navigator.pop(context),
                  icon: const Icon(Icons.close, size: 20),
                ),
              ],
            ),
            Text(subtitle,
                style: TextStyle(fontSize: 11, color: cloudHint(context))),
            const SizedBox(height: 14),
            ...children,
          ],
        ),
      ),
    );
  }
}

/// 把作物阶段名称映射到植株绘制形态（0 播种/发芽 … 7 成熟）
int _growthForm(String stageName) {
  if (stageName.contains('播种') ||
      stageName.contains('发芽') ||
      stageName.contains('下种')) {
    return 0;
  }
  if (stageName.contains('出苗')) return 1;
  if (stageName.contains('幼苗')) return 2;
  if (stageName.contains('莲座') ||
      stageName.contains('分蘖') ||
      stageName.contains('分枝')) {
    return 3;
  }
  if (stageName.contains('拔节') ||
      stageName.contains('蕾薹') ||
      stageName.contains('抽雄') ||
      stageName.contains('抽穗') ||
      stageName.contains('现蕾') ||
      stageName.contains('伸长')) {
    return 4;
  }
  if (stageName.contains('开花') ||
      stageName.contains('吐丝') ||
      stageName.contains('下针')) {
    return 5;
  }
  if (stageName.contains('结荚') ||
      stageName.contains('结铃') ||
      stageName.contains('结薯') ||
      stageName.contains('饱果') ||
      stageName.contains('灌浆') ||
      stageName.contains('鼓粒')) {
    return 6;
  }
  if (stageName.contains('吐絮') || stageName.contains('成熟')) return 7;
  return 2;
}

/// 实景底图上的透明植株层（照片 ↔ 模拟混合）
class _SceneOverlayPainter extends CustomPainter {
  /// 作物 id，决定植株形态（油菜 / 水稻 / 小麦 / 玉米 / 大豆 / 小白菜）
  final String cropId;
  /// 植株形态（0 种子 … 7 成熟），由当前阶段名称映射
  final int stageIdx;
  /// 当前阶段内进度 0—1，让植株随天数逐日长高
  final double inner;

  _SceneOverlayPainter({
    required this.cropId,
    required this.stageIdx,
    this.inner = 0.5,
  });

  @override
  void paint(Canvas canvas, Size size) {
    final grow = 0.72 + 0.28 * inner.clamp(0.0, 1.0);
    // 地面一层极淡的绿色雾，照片上更容易分辨叠加上来的模拟层
    final ground =
        Rect.fromLTWH(0, size.height * 0.5, size.width, size.height * 0.5);
    canvas.drawRect(
      ground,
      Paint()
        ..shader = LinearGradient(
          colors: [
            const Color(0xFF4C9B45).withValues(alpha: 0),
            const Color(0xFF4C9B45).withValues(alpha: 0.18),
          ],
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
        ).createShader(ground),
    );
    for (var i = 0; i < 8; i++) {
      _paintPlant(
        canvas,
        Offset(size.width * (0.04 + i * 0.13), size.height * 0.86),
        size.height * (0.55 + (i % 3) * 0.025) * grow,
        stageIdx,
        (((i * 37) % 11) - 5) * 0.014,
        cropId,
      );
    }
    for (var i = 0; i < 6; i++) {
      _paintPlant(
        canvas,
        Offset(size.width * (0.10 + i * 0.16), size.height * 0.98),
        size.height * (0.82 + (i % 2) * 0.05) * grow,
        stageIdx,
        (((i * 53) % 11) - 5) * 0.012,
        cropId,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _SceneOverlayPainter old) =>
      old.cropId != cropId ||
      old.stageIdx != stageIdx ||
      (old.inner - inner).abs() > 0.001;
}

/// 幼苗特写：单株放大 + 土壤剖面
class _CloseupPainter extends CustomPainter {
  final String cropId;
  final int stageIdx;

  _CloseupPainter({required this.cropId, required this.stageIdx});

  @override
  void paint(Canvas canvas, Size size) {
    final soilTop = size.height * 0.80;
    final skyRect = Rect.fromLTWH(0, 0, size.width, soilTop);
    canvas.drawRect(
      skyRect,
      Paint()
        ..shader = const LinearGradient(
          colors: [Color(0xFFEAF6EA), Color(0xFFF7FBF4)],
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
        ).createShader(skyRect),
    );

    final soilRect =
        Rect.fromLTWH(0, soilTop, size.width, size.height - soilTop);
    canvas.drawRect(
      soilRect,
      Paint()
        ..shader = const LinearGradient(
          colors: [Color(0xFF6B4D32), Color(0xFF4A3421)],
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
        ).createShader(soilRect),
    );
    final furrow = Paint()
      ..color = const Color(0xFF3F2E1D).withValues(alpha: 0.30)
      ..strokeWidth = 1;
    for (var i = 1; i <= 2; i++) {
      final y = soilTop + soilRect.height * i / 3;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), furrow);
    }

    final base = Offset(size.width * 0.5, soilTop + size.height * 0.04);
    final rootPaint = Paint()
      ..color = const Color(0xFF8A6A44).withValues(alpha: 0.55)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.1
      ..strokeCap = StrokeCap.round;
    for (final dx in [-14.0, -6.0, 6.0, 14.0]) {
      final path = Path()
        ..moveTo(base.dx, base.dy)
        ..quadraticBezierTo(
          base.dx + dx * 0.6,
          base.dy + size.height * 0.07,
          base.dx + dx,
          base.dy + size.height * 0.12,
        );
      canvas.drawPath(path, rootPaint);
    }

    _paintPlant(canvas, base, size.height * 1.10, stageIdx, 0, cropId);
  }

  @override
  bool shouldRepaint(covariant _CloseupPainter old) =>
      old.cropId != cropId || old.stageIdx != stageIdx;
}

/// 按作物分派植株画法：不同作物在相同生长阶段应有不同形态
void _paintPlant(Canvas canvas, Offset base, double unit, int stageIdx,
    double sway, String cropId) {
  switch (cropId) {
    case 'rice':
      _paintRice(canvas, base, unit, stageIdx, sway);
      break;
    case 'wheat':
    case 'highland_barley':
      // 青稞与小麦同属麦类，复用立穗 + 麦芒画法
      _paintWheat(canvas, base, unit, stageIdx, sway);
      break;
    case 'corn':
      _paintCorn(canvas, base, unit, stageIdx, sway);
      break;
    case 'soybean':
      _paintSoybean(canvas, base, unit, stageIdx, sway);
      break;
    case 'pakchoi':
      _paintPakchoi(canvas, base, unit, stageIdx, sway);
      break;
    case 'potato':
      _paintPotato(canvas, base, unit, stageIdx, sway);
      break;
    case 'peanut':
      _paintPeanut(canvas, base, unit, stageIdx, sway);
      break;
    case 'cotton':
      _paintCotton(canvas, base, unit, stageIdx, sway);
      break;
    case 'sorghum':
      _paintSorghum(canvas, base, unit, stageIdx, sway);
      break;
    case 'millet':
      _paintMillet(canvas, base, unit, stageIdx, sway);
      break;
    case 'sugarcane':
      _paintSugarcane(canvas, base, unit, stageIdx, sway);
      break;
    default:
      _paintRapeseed(canvas, base, unit, stageIdx, sway);
  }
}

/// 油菜：直立茎 + 宽叶，蕾薹起抽薹，花期为黄色花，结荚为角果
void _paintRapeseed(
    Canvas canvas, Offset base, double unit, int stageIdx, double sway) {
  final gold = stageIdx >= 7;
  final stemColor = gold ? const Color(0xFFB3924F) : const Color(0xFF3F8F3F);
  final leafColor = gold ? const Color(0xFFC0A052) : const Color(0xFF4C9B45);
  final leafColor2 = gold ? const Color(0xFFB8974A) : const Color(0xFF5FAE52);

  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway);

  if (stageIdx <= 0) {
    canvas.drawOval(
      Rect.fromCenter(
          center: const Offset(0, -1.5),
          width: unit * 0.11,
          height: unit * 0.06),
      Paint()..color = const Color(0xFF6B4D32),
    );
    canvas.drawPath(
      Path()
        ..moveTo(0, -3)
        ..quadraticBezierTo(
            unit * 0.02, -unit * 0.10, unit * 0.10, -unit * 0.14),
      Paint()
        ..color = const Color(0xFF8BC34A)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.3
        ..strokeCap = StrokeCap.round,
    );
    canvas.drawOval(
      Rect.fromCenter(
          center: Offset(unit * 0.11, -unit * 0.15),
          width: unit * 0.09,
          height: unit * 0.05),
      Paint()..color = const Color(0xFFA5D16A),
    );
  } else {
    final stemHeight = stageIdx == 1
        ? unit * 0.10
        : stageIdx == 2
            ? unit * 0.22
            : stageIdx == 3
                ? unit * 0.10
                : stageIdx == 4
                    ? unit * 0.52
                    : unit * 0.62;
    if (stageIdx != 3) {
      canvas.drawLine(
        Offset.zero,
        Offset(0, -stemHeight),
        Paint()
          ..color = stemColor
          ..strokeWidth = 2.2
          ..strokeCap = StrokeCap.round,
      );
    }
    if (stageIdx == 1 || stageIdx == 2) {
      _paintLeaf(canvas, Offset(0, -stemHeight * 0.9), -0.8, unit * 0.16,
          leafColor);
      _paintLeaf(canvas, Offset(0, -stemHeight * 0.9), 0.8, unit * 0.16,
          leafColor2);
      if (stageIdx == 2) {
        _paintLeaf(canvas, Offset(0, -stemHeight * 0.6), -0.35, unit * 0.13,
            leafColor2);
        _paintLeaf(canvas, Offset(0, -stemHeight * 0.6), 0.35, unit * 0.13,
            leafColor);
      }
    } else if (stageIdx == 3) {
      for (final a in [-1.2, -0.6, 0.0, 0.6, 1.2]) {
        _paintLeaf(
          canvas,
          const Offset(0, -2),
          a,
          unit * (a.abs() > 1 ? 0.20 : 0.25),
          a == 0 ? leafColor2 : leafColor,
        );
      }
    } else {
      _paintLeaf(canvas, Offset(0, -stemHeight * 0.25), -1.05, unit * 0.2,
          leafColor);
      _paintLeaf(canvas, Offset(0, -stemHeight * 0.5), 0.95, unit * 0.17,
          leafColor2);
      _paintLeaf(canvas, Offset(0, -stemHeight * 0.72), -0.8, unit * 0.13,
          leafColor);
      if (stageIdx == 4) {
        final budPaint = Paint()..color = const Color(0xFF8ECF72);
        canvas.drawOval(
          Rect.fromCenter(
              center: Offset(-unit * 0.03, -stemHeight - unit * 0.02),
              width: unit * 0.06,
              height: unit * 0.09),
          budPaint,
        );
        canvas.drawOval(
          Rect.fromCenter(
              center: Offset(unit * 0.02, -stemHeight - unit * 0.04),
              width: unit * 0.055,
              height: unit * 0.08),
          budPaint,
        );
      } else if (stageIdx == 5) {
        _paintFlower(canvas, Offset(-unit * 0.09, -stemHeight * 0.95),
            unit * 0.055);
        _paintFlower(canvas, Offset(unit * 0.08, -stemHeight * 1.05),
            unit * 0.05);
        _paintFlower(canvas, Offset(0, -stemHeight * 1.15), unit * 0.045);
      } else if (stageIdx >= 6) {
        final podColor =
            stageIdx >= 7 ? const Color(0xFFB3924F) : const Color(0xFF8BC34A);
        _paintPod(canvas, Offset(-unit * 0.05, -stemHeight * 0.85), -0.4,
            unit * 0.24, podColor);
        _paintPod(canvas, Offset(unit * 0.05, -stemHeight * 0.98), 0.35,
            unit * 0.26, podColor);
        _paintPod(canvas, Offset(-unit * 0.03, -stemHeight * 1.08), -0.3,
            unit * 0.23, podColor);
      }
    }
  }
  canvas.restore();
}

void _paintLeaf(
    Canvas canvas, Offset origin, double angle, double length, Color color) {
  canvas.save();
  canvas.translate(origin.dx, origin.dy);
  canvas.rotate(angle);
  final w = length * 0.46;
  final path = Path()
    ..moveTo(0, 0)
    ..cubicTo(-w, -length * 0.28, -w, -length * 0.92, 0, -length)
    ..cubicTo(w, -length * 0.92, w, -length * 0.28, 0, 0)
    ..close();
  canvas.drawPath(path, Paint()..color = color);
  canvas.restore();
}

void _paintFlower(Canvas canvas, Offset center, double radius) {
  canvas.save();
  canvas.translate(center.dx, center.dy);
  final petal = Paint()..color = const Color(0xFFFDD835).withValues(alpha: 0.96);
  for (var i = 0; i < 5; i++) {
    final angle = i * 72 * math.pi / 180;
    canvas.drawCircle(
      Offset(math.sin(angle) * radius, -math.cos(angle) * radius),
      radius * 0.62,
      petal,
    );
  }
  canvas.drawCircle(
      Offset.zero, radius * 0.4, Paint()..color = const Color(0xFFF7A600));
  canvas.restore();
}

void _paintPod(
    Canvas canvas, Offset center, double angle, double length, Color color) {
  canvas.save();
  canvas.translate(center.dx, center.dy);
  canvas.rotate(angle);
  canvas.drawOval(
    Rect.fromCenter(
      center: Offset(0, -length / 2),
      width: length * 0.30,
      height: length,
    ),
    Paint()..color = color,
  );
  canvas.restore();
}

// ---------------------------------------------------------------------------
// 各作物专属植株形态
// ---------------------------------------------------------------------------

/// 种子破土：所有作物共用，颜色随作物种子变化
void _paintSeed(Canvas canvas, Offset base, double unit, Color seedColor) {
  canvas.drawLine(
    Offset(base.dx, base.dy - 1),
    Offset(base.dx + unit * 0.05, base.dy - unit * 0.11),
    Paint()
      ..color = const Color(0xFF8BC34A)
      ..strokeWidth = 1.2
      ..strokeCap = StrokeCap.round,
  );
  canvas.drawOval(
    Rect.fromCenter(
      center: Offset(base.dx, base.dy - 2),
      width: unit * 0.10,
      height: unit * 0.055,
    ),
    Paint()..color = seedColor,
  );
  canvas.drawOval(
    Rect.fromCenter(
      center: Offset(base.dx + unit * 0.10, base.dy - unit * 0.13),
      width: unit * 0.08,
      height: unit * 0.045,
    ),
    Paint()..color = const Color(0xFFA5D16A),
  );
}

/// 细长叶片（水稻 / 小麦）：从基部抽出，带弯曲
void _paintBlade(
    Canvas canvas, Offset base, double height, double bend, Color color) {
  final path = Path()
    ..moveTo(base.dx, base.dy)
    ..quadraticBezierTo(base.dx + height * bend, base.dy - height * 0.55,
        base.dx + height * bend * 1.7, base.dy - height);
  canvas.drawPath(
    path,
    Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.0
      ..strokeCap = StrokeCap.round,
  );
}

Offset _quadPoint(Offset p0, Offset p1, Offset p2, double t) {
  final u = 1 - t;
  return Offset(
    u * u * p0.dx + 2 * u * t * p1.dx + t * t * p2.dx,
    u * u * p0.dy + 2 * u * t * p1.dy + t * t * p2.dy,
  );
}

/// 稻穗：抽穗后垂下，灌浆后结粒
void _paintRicePanicle(
    Canvas canvas, Offset top, double len, Color color, bool full) {
  final p1 = Offset(top.dx + len * 0.55, top.dy - len * 0.30);
  final p2 = Offset(top.dx + len * 1.05, top.dy + len * 0.28);
  canvas.drawPath(
    Path()
      ..moveTo(top.dx, top.dy)
      ..quadraticBezierTo(p1.dx, p1.dy, p2.dx, p2.dy),
    Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.4
      ..strokeCap = StrokeCap.round,
  );
  final n = full ? 7 : 4;
  for (var i = 0; i < n; i++) {
    final pt = _quadPoint(top, p1, p2, (i + 1) / (n + 1));
    canvas.drawOval(
      Rect.fromCenter(
        center: Offset(pt.dx, pt.dy + len * 0.04),
        width: len * 0.16,
        height: len * 0.30,
      ),
      Paint()..color = color,
    );
  }
}

/// 麦穗：直立穗 + 麦芒
void _paintWheatSpike(
    Canvas canvas, Offset top, double len, Color color, bool awned) {
  canvas.drawOval(
    Rect.fromCenter(
      center: Offset(top.dx, top.dy - len * 0.45),
      width: len * 0.38,
      height: len * 0.95,
    ),
    Paint()..color = color,
  );
  if (awned) {
    final awn = Paint()
      ..color = color.withValues(alpha: 0.85)
      ..strokeWidth = 0.9;
    for (final dx in [-0.18, -0.06, 0.06, 0.18]) {
      canvas.drawLine(
        Offset(top.dx + len * dx, top.dy - len * 0.85),
        Offset(top.dx + len * dx * 2.6, top.dy - len * 1.60),
        awn,
      );
    }
  }
}

/// 水稻：多分蘖、窄叶、抽穗后稻穗下垂
void _paintRice(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final gold = stage >= 7;
  final leaf = gold ? const Color(0xFFC9A94F) : const Color(0xFF4F9E48);
  final leaf2 = gold ? const Color(0xFFD8BE70) : const Color(0xFF73C061);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFFC9A227));
  } else {
    double h;
    if (stage == 1) {
      h = unit * 0.10;
    } else if (stage == 2) {
      h = unit * 0.22;
    } else if (stage == 3) {
      h = unit * 0.34;
    } else if (stage == 4) {
      h = unit * 0.50;
    } else if (stage == 5) {
      h = unit * 0.64;
    } else if (stage == 6) {
      h = unit * 0.78;
    } else {
      h = unit * 0.86;
    }
    final tillers = stage <= 2 ? 1 : (stage == 3 ? 3 : 5);
    for (var i = 0; i < tillers; i++) {
      final dx = (i - (tillers - 1) / 2) * unit * 0.05;
      final hh = h * (i == tillers ~/ 2 ? 1.0 : 0.86);
      _paintBlade(
          canvas, Offset(dx, 0), hh, (i.isEven ? -1 : 1) * 0.24, leaf);
      _paintBlade(canvas, Offset(dx + unit * 0.01, 0), hh * 0.92,
          (i.isEven ? 1 : -1) * 0.30, leaf2);
      if (stage >= 4) {
        _paintRicePanicle(canvas, Offset(dx, -hh),
            unit * (stage >= 6 ? 0.17 : 0.11), gold ? leaf : leaf2, stage >= 5);
      }
    }
  }
  canvas.restore();
}

/// 小麦：直立分蘖、窄叶，抽穗后立穗带芒
void _paintWheat(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final gold = stage >= 7;
  final leaf = gold ? const Color(0xFFC7A94F) : const Color(0xFF5A9E4B);
  final leaf2 = gold ? const Color(0xFFD9C078) : const Color(0xFF7BB863);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFFB98A3C));
  } else {
    double h;
    if (stage == 1) {
      h = unit * 0.11;
    } else if (stage == 2) {
      h = unit * 0.24;
    } else if (stage == 3) {
      h = unit * 0.38;
    } else if (stage == 4) {
      h = unit * 0.58;
    } else if (stage == 5) {
      h = unit * 0.70;
    } else if (stage == 6) {
      h = unit * 0.82;
    } else {
      h = unit * 0.90;
    }
    final tillers = stage <= 2 ? 1 : (stage == 3 ? 3 : 4);
    for (var i = 0; i < tillers; i++) {
      final dx = (i - (tillers - 1) / 2) * unit * 0.045;
      final hh = h * (i == tillers ~/ 2 ? 1.0 : 0.88);
      _paintBlade(canvas, Offset(dx, 0), hh, (i.isEven ? -1 : 1) * 0.14, leaf);
      _paintBlade(canvas, Offset(dx + unit * 0.01, 0), hh * 0.95,
          (i.isEven ? 1 : -1) * 0.18, leaf2);
      if (stage >= 4) {
        _paintWheatSpike(canvas, Offset(dx, -hh),
            unit * (stage >= 6 ? 0.15 : 0.10), gold ? leaf : leaf2, stage >= 5);
      }
    }
  }
  canvas.restore();
}

/// 玉米：单根粗壮茎、宽长带状叶，抽雄后顶生雄穗，灌浆后带雌穗
void _paintCorn(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final gold = stage >= 7;
  final leaf = gold ? const Color(0xFFBFA255) : const Color(0xFF4E9B45);
  final leaf2 = gold ? const Color(0xFFD3B96C) : const Color(0xFF69B455);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFFD9B24C));
  } else {
    double h;
    if (stage == 1) {
      h = unit * 0.14;
    } else if (stage == 2) {
      h = unit * 0.30;
    } else if (stage == 3) {
      h = unit * 0.48;
    } else if (stage == 4) {
      h = unit * 0.72;
    } else if (stage == 5) {
      h = unit * 0.86;
    } else if (stage == 6) {
      h = unit * 0.94;
    } else {
      h = unit * 0.98;
    }
    // 粗茎
    canvas.drawLine(
      Offset.zero,
      Offset(0, -h),
      Paint()
        ..color = gold ? const Color(0xFFA8894A) : const Color(0xFF4C8F3E)
        ..strokeWidth = 3.6
        ..strokeCap = StrokeCap.round,
    );
    // 交替伸出的长带状叶
    final leafCount = stage <= 1 ? 2 : (stage == 2 ? 3 : 5);
    for (var i = 0; i < leafCount; i++) {
      final y = -h * (0.22 + i * 0.14);
      final side = i.isEven ? -1.0 : 1.0;
      final len = unit * (0.22 + 0.04 * i) * (0.75 + 0.25 * (i / leafCount));
      canvas.drawPath(
        Path()
          ..moveTo(0, y)
          ..quadraticBezierTo(
              side * len * 0.55, y - len * 0.10, side * len, y - len * 0.34),
        Paint()
          ..color = i.isEven ? leaf : leaf2
          ..style = PaintingStyle.stroke
          ..strokeWidth = 3.2
          ..strokeCap = StrokeCap.round,
      );
    }
    // 抽雄：顶部雄穗
    if (stage >= 4) {
      final tassel = Paint()
        ..color = gold ? const Color(0xFFC8A75C) : const Color(0xFFC9C56B)
        ..strokeWidth = 1.2
        ..strokeCap = StrokeCap.round;
      for (final dx in [-0.05, 0.0, 0.05]) {
        canvas.drawLine(
          Offset(0, -h),
          Offset(unit * dx * 2.0, -h - unit * (stage >= 5 ? 0.12 : 0.07)),
          tassel,
        );
      }
    }
    // 灌浆：雌穗 + 花丝
    if (stage >= 6) {
      final cobCenter = Offset(unit * 0.06, -h * 0.52);
      canvas.drawOval(
        Rect.fromCenter(
          center: cobCenter,
          width: unit * 0.085,
          height: unit * 0.22,
        ),
        Paint()..color = gold ? const Color(0xFFD9BA62) : const Color(0xFFE5D98F),
      );
      final silk = Paint()
        ..color = gold ? const Color(0xFF9C7B3C) : const Color(0xFFC9A26B)
        ..strokeWidth = 1.0;
      for (final k in [-0.02, 0.0, 0.02]) {
        canvas.drawPath(
          Path()
            ..moveTo(cobCenter.dx + unit * k, cobCenter.dy - unit * 0.11)
            ..quadraticBezierTo(cobCenter.dx + unit * (k + 0.03),
                cobCenter.dy - unit * 0.18, cobCenter.dx + unit * (k + 0.05),
                cobCenter.dy - unit * 0.20),
          silk,
        );
      }
    }
  }
  canvas.restore();
}

/// 大豆：矮丛生、三出复叶、短荚，成熟转黄褐
void _paintSoybean(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final gold = stage >= 7;
  final leaf = gold ? const Color(0xFFB99A4E) : const Color(0xFF4C9445);
  final leaf2 = gold ? const Color(0xFFCCB063) : const Color(0xFF6DAF52);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFFC4B26A));
  } else {
    double h;
    if (stage == 1) {
      h = unit * 0.10;
    } else if (stage == 2) {
      h = unit * 0.20;
    } else if (stage == 3) {
      h = unit * 0.30;
    } else if (stage == 5) {
      h = unit * 0.42;
    } else if (stage == 6) {
      h = unit * 0.46;
    } else {
      h = unit * 0.48;
    }
    // 主茎
    canvas.drawLine(
      Offset.zero,
      Offset(0, -h),
      Paint()
        ..color = gold ? const Color(0xFF9C8244) : const Color(0xFF518C3D)
        ..strokeWidth = 2.4
        ..strokeCap = StrokeCap.round,
    );
    // 三出复叶：每节三片小叶
    final nodes = stage <= 1 ? 1 : (stage == 2 ? 2 : 3);
    for (var node = 0; node < nodes; node++) {
      final y = -h * (0.34 + node * 0.22);
      for (final a in [-0.85, 0.0, 0.85]) {
        _paintLeaf(
            canvas,
            Offset(0, y),
            a,
            unit * 0.11,
            a == 0 ? leaf2 : leaf);
      }
      if (stage >= 5) {
        final flower = Paint()
          ..color = gold ? const Color(0xFFD6C27A) : const Color(0xFFB49BD6);
        for (final dx in [-0.03, 0.03]) {
          canvas.drawCircle(Offset(unit * dx, y - unit * 0.06), 1.5, flower);
        }
      }
    }
    // 结荚：沿茎簇生短荚
    if (stage >= 6) {
      final podColor =
          gold ? const Color(0xFFB3924F) : const Color(0xFF8BBE5A);
      _paintPod(canvas, Offset(-unit * 0.03, -h * 0.58), -0.5, unit * 0.12, podColor);
      _paintPod(canvas, Offset(unit * 0.03, -h * 0.42), 0.5, unit * 0.12, podColor);
      _paintPod(canvas, Offset(-unit * 0.02, -h * 0.30), -0.4, unit * 0.10, podColor);
    }
  }
  canvas.restore();
}

/// 圆阔叶（小白菜等叶菜）
void _paintRoundLeaf(
    Canvas canvas, Offset base, double angle, double length, Color color) {
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(angle);
  final w = length * 0.62;
  final path = Path()
    ..moveTo(0, 0)
    ..cubicTo(-w, -length * 0.32, -w * 0.66, -length * 0.94, 0, -length)
    ..cubicTo(w * 0.66, -length * 0.94, w, -length * 0.32, 0, 0)
    ..close();
  canvas.drawPath(path, Paint()..color = color);
  canvas.restore();
}

/// 小白菜：贴地莲座叶丛，无高茎；成熟叶球紧凑
void _paintPakchoi(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final dark = const Color(0xFF3F8B3C);
  final mid = const Color(0xFF57A34A);
  final light = const Color(0xFF7CBF63);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway * 0.5);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFF9C7B3C));
  } else if (stage <= 2) {
    final leaves = stage == 1 ? 3 : 5;
    final len = unit * (stage == 1 ? 0.16 : 0.22);
    for (var i = 0; i < leaves; i++) {
      final angle = -1.1 + i * (2.2 / (leaves - 1));
      _paintRoundLeaf(canvas, Offset.zero, angle, len, i.isEven ? mid : light);
    }
  } else {
    // 莲座 / 成熟：外叶舒展，中心收紧
    final leaves = stage >= 7 ? 9 : 7;
    final len = unit * (stage >= 7 ? 0.34 : 0.30);
    for (var i = 0; i < leaves; i++) {
      final angle = -1.35 + i * (2.7 / (leaves - 1));
      final l = len * (0.80 + 0.20 * (1 - (angle.abs() / 1.35)));
      _paintRoundLeaf(
          canvas, Offset.zero, angle, l, i.isEven ? dark : mid);
    }
    if (stage >= 7) {
      // 叶球中心
      canvas.drawOval(
        Rect.fromCenter(
            center: Offset(0, -unit * 0.10),
            width: unit * 0.14,
            height: unit * 0.18),
        Paint()..color = const Color(0xFFA8D07E),
      );
    }
    // 若出现抽薹/开花，补一根短花茎
    if (stage == 4 || stage == 5) {
      canvas.drawLine(
        Offset.zero,
        Offset(0, -unit * 0.34),
        Paint()
          ..color = const Color(0xFF6FAF55)
          ..strokeWidth = 1.6,
      );
      if (stage == 5) {
        _paintFlower(canvas, Offset(0, -unit * 0.36), unit * 0.035);
      }
    }
  }
  canvas.restore();
}

/// 五瓣小花（马铃薯 / 花生 / 棉花等），花瓣与花心配色可指定
void _paintBloom(
    Canvas canvas, Offset center, double radius, Color petal, Color core) {
  canvas.save();
  canvas.translate(center.dx, center.dy);
  final paint = Paint()..color = petal;
  for (var i = 0; i < 5; i++) {
    final angle = i * 72 * math.pi / 180;
    canvas.drawCircle(
      Offset(math.sin(angle) * radius, -math.cos(angle) * radius),
      radius * 0.62,
      paint,
    );
  }
  canvas.drawCircle(Offset.zero, radius * 0.4, Paint()..color = core);
  canvas.restore();
}

/// 马铃薯：低矮丛生羽状复叶，现蕾开花在顶部，结薯期基部露出薯块
void _paintPotato(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final gold = stage >= 7;
  final leaf = gold ? const Color(0xFFBFA455) : const Color(0xFF4C9445);
  final leaf2 = gold ? const Color(0xFFD2BA6C) : const Color(0xFF6FB055);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway * 0.7);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFFD9C08A));
  } else {
    final h = stage == 1
        ? unit * 0.08
        : stage == 2
            ? unit * 0.17
            : stage == 3
                ? unit * 0.25
                : stage == 4
                    ? unit * 0.31
                    : stage == 5
                        ? unit * 0.34
                        : stage == 6
                            ? unit * 0.31
                            : unit * 0.25;
    canvas.drawLine(
      Offset.zero,
      Offset(0, -h),
      Paint()
        ..color = gold ? const Color(0xFF9A8244) : const Color(0xFF4F8D3D)
        ..strokeWidth = 2.2
        ..strokeCap = StrokeCap.round,
    );
    final nodes = stage <= 1 ? 1 : (stage == 2 ? 2 : 3);
    for (var node = 0; node < nodes; node++) {
      final y = -h * (0.28 + node * 0.27);
      for (final side in const [-1.0, 1.0]) {
        // 每侧 3 片小叶组成羽状复叶
        for (var k = 0; k < 3; k++) {
          _paintLeaf(
            canvas,
            Offset(unit * side * 0.02, y + unit * 0.025 * k),
            side * (1.0 + k * 0.16),
            unit * (0.115 - k * 0.02),
            k.isEven ? leaf : leaf2,
          );
        }
      }
    }
    if (stage >= 4 && stage <= 5) {
      // 现蕾 / 开花：顶部聚伞花序（白紫色）
      canvas.drawLine(
        Offset(0, -h),
        Offset(0, -h - unit * 0.09),
        Paint()
          ..color = gold ? const Color(0xFF9A8244) : const Color(0xFF5C9E48)
          ..strokeWidth = 1.3,
      );
      _paintBloom(canvas, Offset(-unit * 0.04, -h - unit * 0.10), unit * 0.032,
          const Color(0xFFF3EDF8), const Color(0xFFD9B44A));
      _paintBloom(canvas, Offset(unit * 0.035, -h - unit * 0.12), unit * 0.03,
          const Color(0xFFE8DCF2), const Color(0xFFD9B44A));
    }
    if (stage >= 6) {
      // 结薯：基部壅土开裂，露出薯块
      final tuber = Paint()
        ..color =
            stage >= 7 ? const Color(0xFFC9A96B) : const Color(0xFFDCC08A);
      for (final dx in const [-0.11, 0.0, 0.11]) {
        canvas.drawOval(
          Rect.fromCenter(
            center: Offset(unit * dx, unit * 0.02),
            width: unit * 0.17,
            height: unit * 0.09,
          ),
          tuber,
        );
      }
    }
  }
  canvas.restore();
}

/// 花生：匍匐矮丛羽状复叶，花后花针入土（下针），基部结荚
void _paintPeanut(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final gold = stage >= 7;
  final leaf = gold ? const Color(0xFFB99A4E) : const Color(0xFF4C9445);
  final leaf2 = gold ? const Color(0xFFCCB063) : const Color(0xFF6DAF52);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway * 0.8);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFFD8B08A));
  } else {
    final h = stage == 1
        ? unit * 0.07
        : stage == 2
            ? unit * 0.14
            : stage == 3
                ? unit * 0.21
                : stage == 4
                    ? unit * 0.27
                    : stage == 5
                        ? unit * 0.29
                        : stage == 6
                            ? unit * 0.28
                            : unit * 0.24;
    canvas.drawLine(
      Offset.zero,
      Offset(0, -h),
      Paint()
        ..color = gold ? const Color(0xFF9A8244) : const Color(0xFF518C3D)
        ..strokeWidth = 2.0
        ..strokeCap = StrokeCap.round,
    );
    final nodes = stage <= 1 ? 1 : (stage == 2 ? 2 : 3);
    for (var node = 0; node < nodes; node++) {
      final y = -h * (0.34 + node * 0.27);
      for (final side in const [-1.0, 1.0]) {
        // 羽状复叶：两对小圆叶
        for (var k = 0; k < 2; k++) {
          _paintRoundLeaf(
            canvas,
            Offset(unit * side * 0.02, y + unit * 0.02 * k),
            side * (1.05 - k * 0.1),
            unit * (0.095 - k * 0.015),
            k.isEven ? leaf : leaf2,
          );
        }
      }
      // 花：叶腋处黄色小花
      if (stage == 4 || stage == 5) {
        _paintBloom(canvas, Offset(-unit * 0.05, y - unit * 0.01), unit * 0.028,
            const Color(0xFFF5C842), const Color(0xFFE59A2F));
        _paintBloom(canvas, Offset(unit * 0.05, y + unit * 0.02), unit * 0.026,
            const Color(0xFFF5C842), const Color(0xFFE59A2F));
      }
    }
    // 下针：花针向下伸长入土，末端子房膨大
    if (stage == 5 || stage == 6) {
      final peg = Paint()
        ..color = gold ? const Color(0xFF9A8244) : const Color(0xFF6FA34E)
        ..strokeWidth = 1.1
        ..strokeCap = StrokeCap.round;
      for (final item in const [
        [-0.09, 0.55],
        [0.08, 0.62],
      ]) {
        final x = unit * item[0];
        final from = Offset(x, -h * item[1]);
        canvas.drawPath(
          Path()
            ..moveTo(from.dx, from.dy)
            ..quadraticBezierTo(x * 1.4, -h * 0.2, x * 1.7, unit * 0.03),
          peg,
        );
        canvas.drawOval(
          Rect.fromCenter(
            center: Offset(x * 1.7, unit * 0.03),
            width: unit * 0.035,
            height: unit * 0.05,
          ),
          Paint()
            ..color =
                gold ? const Color(0xFFB3924F) : const Color(0xFFB7CE7E),
        );
      }
    }
    // 结荚 / 饱果：基部荚果
    if (stage >= 6) {
      final podColor =
          stage >= 7 ? const Color(0xFFB3924F) : const Color(0xFFB7CE7E);
      _paintPod(canvas, Offset(-unit * 0.13, unit * 0.035), -1.2, unit * 0.11,
          podColor);
      _paintPod(canvas, Offset(unit * 0.12, unit * 0.03), 1.2, unit * 0.10,
          podColor);
    }
  }
  canvas.restore();
}

/// 棉花：直立茎 + 掌状裂叶，现蕾、开花，结铃后吐絮为白色棉絮
void _paintCotton(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final picked = stage >= 7;
  final leaf = picked ? const Color(0xFFA88E4C) : const Color(0xFF438C3C);
  final leaf2 = picked ? const Color(0xFFBFA45E) : const Color(0xFF5FA84F);
  final stemColor =
      picked ? const Color(0xFF8F7440) : const Color(0xFF4B7F38);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway * 0.8);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFF4A3A2A));
  } else {
    final h = stage == 1
        ? unit * 0.08
        : stage == 2
            ? unit * 0.16
            : stage == 3
                ? unit * 0.28
                : stage == 4
                    ? unit * 0.40
                    : stage == 5
                        ? unit * 0.55
                        : unit * 0.64;
    canvas.drawLine(
      Offset.zero,
      Offset(0, -h),
      Paint()
        ..color = stemColor
        ..strokeWidth = 2.8
        ..strokeCap = StrokeCap.round,
    );
    // 掌状裂叶 + 果枝上的蕾 / 花 / 铃 / 絮
    final leafNodes = stage <= 2 ? 1 : (stage == 3 ? 2 : 3);
    for (var node = 0; node < leafNodes; node++) {
      final y = -h * (0.25 + node * 0.24);
      for (final a in const [-0.85, 0.0, 0.85]) {
        _paintRoundLeaf(
          canvas,
          Offset(0, y),
          a,
          unit * (a == 0 ? 0.16 : 0.13),
          a == 0 ? leaf2 : leaf,
        );
      }
      if (stage >= 4) {
        final branchY = y - unit * 0.05;
        final bx = unit * (node.isEven ? 0.16 : -0.16);
        canvas.drawLine(
          Offset(0, y),
          Offset(bx, branchY),
          Paint()
            ..color = stemColor
            ..strokeWidth = 1.4,
        );
        if (stage == 4) {
          // 蕾
          canvas.drawOval(
            Rect.fromCenter(
                center: Offset(bx, branchY - unit * 0.005),
                width: unit * 0.045,
                height: unit * 0.06),
            Paint()..color = const Color(0xFF9BC46B),
          );
        } else if (stage == 5) {
          // 花：乳白花瓣 + 红褐花心
          _paintBloom(canvas, Offset(bx, branchY), unit * 0.036,
              const Color(0xFFF6EDC8), const Color(0xFFB5543B));
        } else if (stage == 6) {
          // 青铃
          canvas.drawCircle(Offset(bx, branchY), unit * 0.045,
              Paint()..color = const Color(0xFF7FAE57));
          canvas.drawCircle(Offset(bx, branchY - unit * 0.01),
              unit * 0.018, Paint()..color = const Color(0xFF5E8F42));
        } else {
          // 吐絮：裂开的棉桃 + 白色棉絮
          canvas.drawCircle(Offset(bx, branchY), unit * 0.042,
              Paint()..color = const Color(0xFF8C6E45));
          final cotton = Paint()..color = const Color(0xFFFBF8F2);
          canvas.drawCircle(Offset(bx - unit * 0.02, branchY - unit * 0.01),
              unit * 0.028, cotton);
          canvas.drawCircle(
              Offset(bx + unit * 0.022, branchY), unit * 0.026, cotton);
          canvas.drawCircle(Offset(bx, branchY - unit * 0.032),
              unit * 0.024, cotton);
        }
      }
    }
    // 主茎顶部蕾铃
    if (stage >= 4) {
      final tx = unit * (stage.isEven ? -0.1 : 0.1);
      final ty = -h - unit * 0.06;
      canvas.drawLine(
        Offset(0, -h),
        Offset(tx, ty),
        Paint()
          ..color = stemColor
          ..strokeWidth = 1.2,
      );
      if (stage == 4) {
        canvas.drawOval(
          Rect.fromCenter(
              center: Offset(tx, ty), width: unit * 0.04, height: unit * 0.055),
          Paint()..color = const Color(0xFF9BC46B),
        );
      } else if (stage == 5) {
        _paintBloom(canvas, Offset(tx, ty), unit * 0.034,
            const Color(0xFFF6EDC8), const Color(0xFFB5543B));
      } else if (stage == 6) {
        canvas.drawCircle(
            Offset(tx, ty), unit * 0.042, Paint()..color = const Color(0xFF7FAE57));
      } else {
        final cotton = Paint()..color = const Color(0xFFFBF8F2);
        canvas.drawCircle(
            Offset(tx, ty), unit * 0.038, Paint()..color = const Color(0xFF8C6E45));
        canvas.drawCircle(
            Offset(tx - unit * 0.012, ty - unit * 0.012),
            unit * 0.024,
            cotton);
        canvas.drawCircle(Offset(tx + unit * 0.014, ty + unit * 0.005),
            unit * 0.022, cotton);
      }
    }
  }
  canvas.restore();
}

/// 高粱：粗壮直茎、长披叶，抽穗后顶生穗，灌浆后穗转红褐
void _paintSorghum(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final gold = stage >= 7;
  final leaf = gold ? const Color(0xFFB6934A) : const Color(0xFF4E9B45);
  final leaf2 = gold ? const Color(0xFFC7A75C) : const Color(0xFF6BB254);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFFB9713C));
  } else {
    final h = stage == 1
        ? unit * 0.12
        : stage == 2
            ? unit * 0.26
            : stage == 3
                ? unit * 0.40
                : stage == 4
                    ? unit * 0.62
                    : stage == 5
                        ? unit * 0.74
                        : stage == 6
                            ? unit * 0.82
                            : unit * 0.86;
    canvas.drawLine(
      Offset.zero,
      Offset(0, -h),
      Paint()
        ..color = gold ? const Color(0xFFA8894A) : const Color(0xFF55913F)
        ..strokeWidth = 3.0
        ..strokeCap = StrokeCap.round,
    );
    final leafCount = stage <= 1 ? 2 : (stage == 2 ? 3 : 5);
    for (var i = 0; i < leafCount; i++) {
      final y = -h * (0.20 + i * 0.13);
      final side = i.isEven ? -1.0 : 1.0;
      final len = unit * (0.20 + 0.035 * i);
      canvas.drawPath(
        Path()
          ..moveTo(0, y)
          ..quadraticBezierTo(
              side * len * 0.55, y - len * 0.08, side * len, y - len * 0.30),
        Paint()
          ..color = i.isEven ? leaf : leaf2
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2.8
          ..strokeCap = StrokeCap.round,
      );
    }
    if (stage >= 4) {
      // 穗：抽穗期直立青穗，灌浆后转红褐
      final headColor = stage == 4
          ? const Color(0xFF9BBF62)
          : stage == 5
              ? const Color(0xFFC98B4E)
              : stage == 6
                  ? const Color(0xFFB06A3B)
                  : const Color(0xFF8E4A2A);
      final headH = unit * (stage >= 6 ? 0.20 : 0.15);
      final headW = unit * 0.075;
      final center = Offset(unit * 0.01, -h - headH * 0.45);
      canvas.drawOval(
        Rect.fromCenter(center: center, width: headW, height: headH),
        Paint()..color = headColor,
      );
      final grain = Paint()..color = headColor.withValues(alpha: 0.65);
      for (var k = 0; k < 4; k++) {
        final yy = center.dy - headH * 0.30 + headH * 0.20 * k;
        canvas.drawCircle(
            Offset(center.dx - headW * 0.22, yy), unit * 0.012, grain);
        canvas.drawCircle(
            Offset(center.dx + headW * 0.22, yy), unit * 0.012, grain);
      }
    }
  }
  canvas.restore();
}

/// 谷子：细秆窄叶，抽穗后顶生弯曲谷穗，成熟金黄低垂
void _paintMillet(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final gold = stage >= 7;
  final leaf = gold ? const Color(0xFFC2A33B) : const Color(0xFF5AA04A);
  final leaf2 = gold ? const Color(0xFFD6B95C) : const Color(0xFF7BBA60);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway);
  if (stage <= 0) {
    _paintSeed(canvas, Offset.zero, unit, const Color(0xFFD9B44A));
  } else {
    final h = stage == 1
        ? unit * 0.09
        : stage == 2
            ? unit * 0.20
            : stage == 3
                ? unit * 0.32
                : stage == 4
                    ? unit * 0.46
                    : stage == 5
                        ? unit * 0.54
                        : stage == 6
                            ? unit * 0.60
                            : unit * 0.62;
    final tillers = stage <= 2 ? 1 : (stage == 3 ? 2 : 3);
    for (var i = 0; i < tillers; i++) {
      final dx = (i - (tillers - 1) / 2) * unit * 0.10;
      final hh = h * (i == tillers ~/ 2 ? 1.0 : 0.86);
      _paintBlade(canvas, Offset(dx, 0), hh, (i.isEven ? -1 : 1) * 0.22, leaf);
      _paintBlade(canvas, Offset(dx + unit * 0.01, 0), hh * 0.9,
          (i.isEven ? 1 : -1) * 0.28, leaf2);
      if (stage >= 4) {
        // 谷穗：粗棒状，弯曲下垂
        final top = Offset(dx + unit * 0.015, -hh);
        final headColor = stage == 4
            ? const Color(0xFF9BBF62)
            : stage == 5
                ? const Color(0xFFC9A94F)
                : stage == 6
                    ? const Color(0xFFC7A33E)
                    : const Color(0xFFB08F2F);
        final len = unit * (stage >= 6 ? 0.16 : 0.11);
        final p1 = Offset(top.dx + len * 0.55, top.dy - len * 0.35);
        final p2 = Offset(top.dx + len * 0.85, top.dy + len * 0.18);
        canvas.drawPath(
          Path()
            ..moveTo(top.dx, top.dy)
            ..quadraticBezierTo(p1.dx, p1.dy, p2.dx, p2.dy),
          Paint()
            ..color = headColor
            ..style = PaintingStyle.stroke
            ..strokeWidth = 1.6
            ..strokeCap = StrokeCap.round,
        );
        final n = stage >= 6 ? 7 : 5;
        for (var k = 0; k < n; k++) {
          final pt = _quadPoint(top, p1, p2, (k + 1) / (n + 1));
          canvas.drawOval(
            Rect.fromCenter(
                center: pt, width: len * 0.26, height: len * 0.34),
            Paint()..color = headColor,
          );
        }
      }
    }
  }
  canvas.restore();
}

/// 甘蔗：多根带节蔗茎 + 长披叶，伸长期迅速拔高，成熟茎色加深
void _paintSugarcane(
    Canvas canvas, Offset base, double unit, int stage, double sway) {
  final ripe = stage >= 7;
  final stalk = ripe ? const Color(0xFF8F6F3A) : const Color(0xFF6FA24B);
  final stalk2 = ripe ? const Color(0xFFA5813F) : const Color(0xFF87B85C);
  final leaf = ripe ? const Color(0xFFA99144) : const Color(0xFF4E9B45);
  final leaf2 = ripe ? const Color(0xFFC0A858) : const Color(0xFF6FB255);
  canvas.save();
  canvas.translate(base.dx, base.dy);
  canvas.rotate(sway * 0.5);
  if (stage <= 0) {
    // 下种：蔗种段横卧土中，芽眼萌动
    canvas.drawOval(
      Rect.fromCenter(
          center: Offset(0, -2), width: unit * 0.20, height: unit * 0.05),
      Paint()..color = const Color(0xFF9C7B3C),
    );
    final bud = Paint()..color = const Color(0xFF6FA24B);
    canvas.drawCircle(Offset(-unit * 0.05, -2), 1.4, bud);
    canvas.drawCircle(Offset(unit * 0.05, -2), 1.4, bud);
  } else {
    final h = stage == 1
        ? unit * 0.08
        : stage == 2
            ? unit * 0.16
            : stage == 3
                ? unit * 0.30
                : stage == 4
                    ? unit * 0.58
                    : stage == 5
                        ? unit * 0.80
                        : unit * 0.92;
    final canes = stage <= 2 ? 1 : (stage == 3 ? 2 : 3);
    final nodePaint = Paint()
      ..color = ripe ? const Color(0xFF6E5227) : const Color(0xFF55853A)
      ..strokeWidth = 1.2;
    for (var i = 0; i < canes; i++) {
      final dx = (i - (canes - 1) / 2) * unit * 0.09;
      final hh = h * (i == canes ~/ 2 ? 1.0 : 0.88);
      final lean = (i - (canes - 1) / 2) * 0.05;
      // 蔗茎：略带倾斜的粗茎
      canvas.drawLine(
        Offset(dx, 0),
        Offset(dx + hh * lean, -hh),
        Paint()
          ..color = i.isEven ? stalk : stalk2
          ..strokeWidth = 4.2
          ..strokeCap = StrokeCap.round,
      );
      // 节
      for (var y = -hh * 0.18; y > -hh; y -= hh * 0.20) {
        final x = dx + (-y) * lean;
        canvas.drawLine(
            Offset(x - unit * 0.02, y), Offset(x + unit * 0.02, y), nodePaint);
      }
      // 长披叶：从节位向两侧甩出后下垂
      final leafCount = stage <= 2 ? 2 : 3;
      for (var k = 0; k < leafCount; k++) {
        final side = k.isEven ? -1.0 : 1.0;
        final y = -hh * (0.55 + k * 0.16);
        final x = dx + (-y) * lean;
        final len = unit * (0.22 + 0.03 * k);
        canvas.drawPath(
          Path()
            ..moveTo(x, y)
            ..quadraticBezierTo(x + side * len * 0.45, y - len * 0.35,
                x + side * len, y + len * 0.12),
          Paint()
            ..color = k.isEven ? leaf : leaf2
            ..style = PaintingStyle.stroke
            ..strokeWidth = 2.4
            ..strokeCap = StrokeCap.round,
        );
      }
    }
  }
  canvas.restore();
}
