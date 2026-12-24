import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_theme.dart';
import '../../../providers/weather_provider.dart';
import '../../../services/ai_chat_service.dart';
import '../../../services/ai_suggestion_worker.dart';
import '../../../services/growth_record_store.dart';
import '../../../services/voice_service.dart';
import '../../../services/ys_image_store.dart';
import '../../cloud_farming/models/cloud_models.dart';
import '../../cloud_farming/services/cloud_farm_controller.dart';
import '../../prescription/models/prescription_models.dart';
import '../../prescription/pages/prescription_page.dart';
import '../../prescription/services/prescription_store.dart';
import '../widgets/zoomable_image_viewer.dart';

/// 生长检测记录详情页
///
/// - 修改记录名称（时间字段不可修改）
/// - 删除记录
/// - 问题描述展示 + 全部采集图像缩略图（相册式交互：点看大图、下载存相册）
/// - AI处理建议 + 追问对话（历史永久保留）
class GrowthRecordDetailPage extends StatefulWidget {
  final String recordId;

  const GrowthRecordDetailPage({super.key, required this.recordId});

  @override
  State<GrowthRecordDetailPage> createState() => _GrowthRecordDetailPageState();
}

class _GrowthRecordDetailPageState extends State<GrowthRecordDetailPage> {
  final GrowthRecordStore _store = GrowthRecordStore();
  final YsImageStore _ysStore = YsImageStore();
  final Map<String, Uint8List?> _thumbCache = {};
  final ScrollController _chatScroll = ScrollController();
  GrowthRecord? _record;

  @override
  void initState() {
    super.initState();
    _record = _store.getById(widget.recordId);
  }

  @override
  void dispose() {
    _chatScroll.dispose();
    super.dispose();
  }

  void _reload() {
    setState(() => _record = _store.getById(widget.recordId));
  }

  // ==================== 名称编辑 / 删除 ====================

  Future<void> _rename() async {
    final record = _record!;
    final controller = TextEditingController(text: record.name);
    final newName = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('修改记录名称'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            TextField(
              controller: controller,
              autofocus: true,
              decoration: const InputDecoration(hintText: '请输入记录名称'),
            ),
            const SizedBox(height: 8),
            Text('时间：${record.timeText}（不可修改）',
                style:  TextStyle(fontSize: 12, color: context.palette.textHint)),
          ],
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(ctx), child: const Text('取消')),
          TextButton(
            onPressed: () => Navigator.pop(ctx, controller.text.trim()),
            child: const Text('确定'),
          ),
        ],
      ),
    );
    if (newName != null && newName.isNotEmpty && newName != record.name) {
      _store.rename(record.id, newName);
      _reload();
    }
  }

  void _confirmDelete() {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('删除确认'),
        content: Text('确定删除记录"${_record!.name}"吗？\n对应的全部采集图片将一并删除，删除后无法恢复。'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('取消')),
          TextButton(
            onPressed: () async {
              Navigator.pop(ctx);
              final paths =
                  _record!.problems.expand((p) => p.imagePaths).toList();
              await _ysStore.deleteRecordImages(_record!.id, paths);
              _store.delete(_record!.id);
              if (mounted) Navigator.pop(context, true);
            },
            child: const Text('删除', style: TextStyle(color: AppColors.error)),
          ),
        ],
      ),
    );
  }

  // ==================== 图片交互 ====================

  Future<Uint8List?> _loadImageBytes(String path) async {
    if (_thumbCache.containsKey(path)) return _thumbCache[path];
    try {
      final bytes = await _ysStore.readImageBytes(path);
      _thumbCache[path] = bytes;
      return bytes;
    } catch (e) {
      debugPrint('[GrowthDetail] 解密失败: $e');
      _thumbCache[path] = null;
      return null;
    }
  }

  Future<void> _downloadImage(String path) async {
    final ok = await _ysStore.exportToGallery(path);
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(ok ? '已保存到系统相册（Pictures/护花使者）' : '保存失败，请重试'),
        duration: const Duration(seconds: 2),
      ),
    );
  }

  // ==================== AI建议 ====================

  void _showAiDialog() {
    showDialog(
      context: context,
      barrierDismissible: false,
      builder: (_) => _AiSuggestionDialog(
        record: _record!,
        onReload: _reload,
        chatScroll: _chatScroll,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final record = _record;
    if (record == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('记录详情')),
        body: const Center(child: Text('记录不存在')),
      );
    }
    return Scaffold(
      appBar: AppBar(
        title: Text(record.name, style: const TextStyle(fontSize: 16)),
        actions: [
          IconButton(icon: const Icon(Icons.edit), onPressed: _rename),
          IconButton(
              icon: const Icon(Icons.delete_outline), onPressed: _confirmDelete),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          // 元信息
          Text(
            '${record.locationName} · ${record.timeText}',
            style:  TextStyle(fontSize: 12, color: context.palette.textHint),
          ),
          const SizedBox(height: 12),
          // 问题卡片（预警描述 + 采集图片）
          if (record.problems.isEmpty)
            Container(
              padding: const EdgeInsets.symmetric(vertical: 32),
              alignment: Alignment.center,
              child:  Text('本条记录没有采集到问题图像',
                  style: TextStyle(fontSize: 13, color: context.palette.textHint)),
            )
          else
            ...record.problems.map(_buildProblemCard),
          const SizedBox(height: 16),
          // 作业处方单按钮（病虫害种类下方、AI建议上方）
          _buildPrescriptionButton(record),
          const SizedBox(height: 12),
          // AI处理建议（放最后，完整展示）
          _buildAiCard(record),
          const SizedBox(height: 16),
        ],
      ),
    );
  }

  Widget _buildProblemCard(ProblemGroup problem) {
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      decoration: BoxDecoration(
        color: context.palette.surface,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: context.palette.surfaceVariant),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 8),
            child: Row(
              children: [
                const Icon(Icons.pest_control, color: AppColors.error, size: 20),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(problem.zhName,
                      style:  TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w600,
                          color: context.palette.textPrimary)),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 0, 14, 8),
            child: Text(problem.desc,
                style:  TextStyle(
                    fontSize: 13, color: context.palette.textSecondary, height: 1.4)),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 0, 14, 8),
            child: Text('共 ${problem.imagePaths.length} 张采集图',
                style:  TextStyle(fontSize: 12, color: context.palette.textHint)),
          ),
          // 缩略图网格（相册式交互）
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 0, 10, 12),
            child: GridView.builder(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                crossAxisCount: 3,
                crossAxisSpacing: 6,
                mainAxisSpacing: 6,
                childAspectRatio: 0.8,
              ),
              itemCount: problem.imagePaths.length,
              itemBuilder: (context, index) =>
                  _buildThumb(problem.imagePaths[index], problem.zhName, index),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildThumb(String path, String title, int index) {
    final bytes = _thumbCache[path];
    if (bytes == null && !_thumbCache.containsKey(path)) {
      _loadImageBytes(path).then((_) => mounted ? setState(() {}) : null);
    }
    return ClipRRect(
      borderRadius: BorderRadius.circular(8),
      child: Stack(
        fit: StackFit.expand,
        children: [
          bytes != null
              ? Image.memory(bytes, fit: BoxFit.cover)
              : Container(
                  color: context.palette.surfaceVariant,
                  child: const Center(
                    child: SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    ),
                  ),
                ),
          // 底部下载按钮
          Positioned(
            left: 0,
            right: 0,
            bottom: 0,
            child: Container(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [
                    Colors.transparent,
                    Colors.black.withValues(alpha: 0.55),
                  ],
                ),
              ),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.end,
                children: [
                  IconButton(
                    icon: const Icon(Icons.download_rounded,
                        color: Colors.white, size: 20),
                    constraints: const BoxConstraints(minWidth: 34, minHeight: 30),
                    padding: EdgeInsets.zero,
                    onPressed: bytes != null ? () => _downloadImage(path) : null,
                  ),
                ],
              ),
            ),
          ),
          // 整体点击 → 大图
          Positioned.fill(
            child: Material(
              color: Colors.transparent,
              child: InkWell(
                onTap: bytes != null
                    ? () => ZoomableImageViewer.show(
                          context,
                          imageBytes: bytes,
                          title: '$title · ${index + 1}',
                        )
                    : null,
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// 生成/查看处方单按钮（保持单按钮，不额外占版面）
  Widget _buildPrescriptionButton(GrowthRecord record) {
    final existing = PrescriptionStore.instance.mineForRecord(record.id);
    return SizedBox(
      width: double.infinity,
      child: ElevatedButton.icon(
        onPressed: () => _openPrescription(record),
        icon: Icon(
          existing == null
              ? Icons.receipt_long_outlined
              : Icons.description_outlined,
          size: 18,
        ),
        label: Text(existing == null ? '生成处方单' : '查看处方单',
            style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
        style: ElevatedButton.styleFrom(
          minimumSize: const Size(double.infinity, 46),
        ),
      ),
    );
  }

  Future<void> _openPrescription(GrowthRecord record) async {
    final existing = PrescriptionStore.instance.mineForRecord(record.id);
    if (existing != null) {
      await Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => PrescriptionPage(
            data: existing,
            onRegenerate: () => _regeneratePrescription(record, existing.id),
          ),
        ),
      );
      if (mounted) setState(() {});
      return;
    }

    final container = ProviderScope.containerOf(context, listen: false);
    final farm = container.read(cloudFarmProvider);
    final plots = _matchingPlots(record, farm);
    CloudPlot? plot;
    if (plots.length == 1) {
      plot = plots.first;
    } else if (plots.length > 1) {
      plot = await _pickPlot(plots);
      if (plot == null) return;
    }

    final weather = container.read(weatherProvider).valueOrNull;
    final data = PrescriptionBuilder.build(
      record: record,
      farm: farm,
      plot: plot,
      fallbackWeather: weather,
    );
    PrescriptionStore.instance.saveMine(data);
    if (!mounted) return;
    await Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => PrescriptionPage(
          data: data,
          onRegenerate: () => _regeneratePrescription(record, data.id),
        ),
      ),
    );
    if (mounted) setState(() {});
  }

  /// 只返回与记录作物一致的云种植田块；无法匹配时返回空列表
  List<CloudPlot> _matchingPlots(
      GrowthRecord record, CloudFarmController farm) {
    final text = record.problems.map((p) => p.zhName).join();
    final wantCropId = text.contains('白菜') ? 'pakchoi' : null;
    if (wantCropId == null) return const [];
    return farm.state.plots.where((p) => p.cropId == wantCropId).toList();
  }

  /// 重新生成：按当前田块、天气与病虫害覆盖旧处方
  Future<PrescriptionData?> _regeneratePrescription(
      GrowthRecord record, String oldId) async {
    final container = ProviderScope.containerOf(context, listen: false);
    final farm = container.read(cloudFarmProvider);
    final plots = _matchingPlots(record, farm);
    final weather = container.read(weatherProvider).valueOrNull;
    final data = PrescriptionBuilder.build(
      record: record,
      farm: farm,
      plot: plots.isNotEmpty ? plots.first : null,
      fallbackWeather: weather,
    );
    PrescriptionStore.instance.removeMine(oldId);
    PrescriptionStore.instance.saveMine(data);
    return data;
  }

  Future<CloudPlot?> _pickPlot(List<CloudPlot> plots) {
    return showModalBottomSheet<CloudPlot>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Padding(
              padding: EdgeInsets.fromLTRB(16, 4, 16, 8),
              child: Text('选择本次作业的田块（作物匹配）',
                  style:
                      TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
            ),
            for (final plot in plots)
              ListTile(
                leading: const Icon(Icons.crop_free,
                    color: AppColors.primary, size: 20),
                title: Text(
                  '${plot.name} · ${CloudSeed.crops[plot.cropId]?.name ?? '未知作物'}',
                  style: const TextStyle(fontSize: 14),
                ),
                subtitle: Text('${plot.area.toStringAsFixed(1)} 亩',
                    style: const TextStyle(fontSize: 11.5)),
                trailing: const Icon(Icons.chevron_right, size: 18),
                onTap: () => Navigator.pop(sheetContext, plot),
              ),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
  }

  Widget _buildAiCard(GrowthRecord record) {
    final hasAi = record.aiSuggestion != null &&
        record.aiSuggestion!.isNotEmpty &&
        record.chat.isNotEmpty;
    return Container(
      decoration: BoxDecoration(
        color: AppColors.primaryLight.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(
            color: AppColors.primary.withValues(alpha: 0.35), width: 1.2),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // 标题栏（浅色底，突出层级）
          Container(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 10),
            decoration: BoxDecoration(
              color: AppColors.primary.withValues(alpha: 0.08),
              borderRadius:
 const BorderRadius.vertical(top: Radius.circular(13)),
            ),
            child: Row(
              children: [
                const Icon(Icons.auto_awesome, color: AppColors.primary, size: 20),
                const SizedBox(width: 8),
                 Expanded(
                  child: Text('AI处理建议',
                      style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.bold,
                          color: context.palette.textPrimary)),
                ),
                if (record.aiPending && record.chat.isEmpty)
                  const Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      SizedBox(
                        width: 12,
                        height: 12,
                        child: CircularProgressIndicator(strokeWidth: 1.6),
                      ),
                      SizedBox(width: 6),
                      Text('生成中/待联网...',
                          style: TextStyle(fontSize: 11, color: AppColors.accent)),
                    ],
                  ),
              ],
            ),
          ),
          // 建议正文（完整展示，不截断；去除Markdown标记兼容旧数据）
          if (record.aiSuggestion != null && record.aiSuggestion!.isNotEmpty)
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 4),
              child: Text(
                record.chat.isNotEmpty
                    ? '${AiChatService.stripMarkdown(record.aiSuggestion ?? '')}\n\n（已有${record.chat.length}条追问对话，点击下方按钮查看完整对话）'
                    : AiChatService.stripMarkdown(record.aiSuggestion ?? ''),
                style:  TextStyle(
                    fontSize: 14, color: context.palette.textPrimary, height: 1.6),
              ),
            ),
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 8, 14, 12),
            child: SizedBox(
              width: double.infinity,
              child: ElevatedButton.icon(
                onPressed: _showAiDialog,
                icon: const Icon(Icons.chat_bubble_outline, size: 18),
                label: Text(hasAi ? '查看对话/继续追问' : '查看AI建议'),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// AI建议交互对话框：展示建议 + 追问对话（流式），历史永久保留
class _AiSuggestionDialog extends StatefulWidget {
  final GrowthRecord record;
  final VoidCallback onReload;
  final ScrollController chatScroll;

  const _AiSuggestionDialog({
    required this.record,
    required this.onReload,
    required this.chatScroll,
  });

  @override
  State<_AiSuggestionDialog> createState() => _AiSuggestionDialogState();
}

class _AiSuggestionDialogState extends State<_AiSuggestionDialog> {
  final TextEditingController _input = TextEditingController();
  final AiSuggestionWorker _aiWorker = AiSuggestionWorker();
  final GrowthRecordStore _store = GrowthRecordStore();
  late GrowthRecord _record;
  bool _streaming = false;
  String _streamBuffer = '';

  @override
  void initState() {
    super.initState();
    _record = _store.getById(widget.record.id) ?? widget.record;
    // 若建议尚未生成且在线，则立即生成
    if (_record.aiSuggestion == null && !_streaming) {
      _generateSuggestion();
    }
  }

  Future<void> _generateSuggestion() async {
    await _aiWorker.generateFor(_record.id);
    if (mounted) {
      setState(() {
        _record = _store.getById(_record.id) ?? _record;
      });
      widget.onReload();
      // 本次新生成的AI建议自动语音播报
      final suggestion = _record.aiSuggestion ?? '';
      if (suggestion.isNotEmpty) {
        unawaited(VoiceService.instance
            .speakAiReply(suggestion, key: 'pest-suggestion'));
      }
    }
  }

  /// 流式回答的待播语句缓冲
  final StringBuffer _speechBuffer = StringBuffer();

  /// 本轮流式回答对应消息的播放标识
  String? _streamSpeechKey;

  /// 边生成边播报：遇到句末标点或累计 40 字，就先读已经出现的内容
  void _speakStreamChunk(String chunk) {
    _speechBuffer.write(chunk);
    final text = _speechBuffer.toString();
    var cut = -1;
    for (var i = 0; i < text.length; i++) {
      if ('。！？；!?;\n'.contains(text[i])) cut = i;
    }
    if (cut < 0) {
      if (text.length < 40) return;
      _speechBuffer.clear();
      VoiceService.instance.speakAiStreamChunk(
        AiChatService.stripMarkdown(text),
        key: _streamSpeechKey,
      );
      return;
    }
    final ready = AiChatService.stripMarkdown(text.substring(0, cut + 1));
    _speechBuffer
      ..clear()
      ..write(text.substring(cut + 1));
    VoiceService.instance.speakAiStreamChunk(ready, key: _streamSpeechKey);
  }

  Future<void> _send() async {
    final question = _input.text.trim();
    if (question.isEmpty || _streaming) return;
    _input.clear();
    _speechBuffer.clear();
    // 保存本轮回答的消息标识，播报与消息下方按钮共用
    _streamSpeechKey = 'pest-chat-${_record.chat.length + 1}';
    setState(() {
      _streaming = true;
      _streamBuffer = '';
    });
    await for (final chunk in _aiWorker.askFollowUp(_record.id, question)) {
      if (!mounted) return;
      setState(() => _streamBuffer += chunk);
      _scrollChatToBottom();
      // 边出字边播报，不必等整段回答结束
      _speakStreamChunk(chunk);
    }
    if (mounted) {
      setState(() {
        _streaming = false;
        _streamBuffer = '';
        _record = _store.getById(_record.id) ?? _record;
      });
      widget.onReload();
      _scrollChatToBottom();
      // 播报流式末尾尚未成句的剩余内容
      final tail = _speechBuffer.toString().trim();
      _speechBuffer.clear();
      if (tail.isNotEmpty) {
        VoiceService.instance.speakAiStreamChunk(
          AiChatService.stripMarkdown(tail),
          key: _streamSpeechKey,
        );
      }
      _streamSpeechKey = null;
    }
  }

  void _scrollChatToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (widget.chatScroll.hasClients) {
        widget.chatScroll.animateTo(
          widget.chatScroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 200),
          curve: Curves.easeOut,
        );
      }
    });
  }

  @override
  void dispose() {
    // 关闭对话框时停止播报
    unawaited(VoiceService.instance.stop());
    _input.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final history = <Map<String, dynamic>>[];
    // 显示层统一去除Markdown标记（兼容历史已入库的带*数据）
    if (_record.aiSuggestion != null && _record.aiSuggestion!.isNotEmpty) {
      history.add({
        'role': 'assistant',
        'key': 'pest-suggestion',
        'content': AiChatService.stripMarkdown(_record.aiSuggestion!),
      });
    }
    for (var i = 0; i < _record.chat.length; i++) {
      final c = _record.chat[i];
      history.add({
        'role': c['role']?.toString() ?? 'user',
        'key': 'pest-chat-$i',
        'content':
 AiChatService.stripMarkdown(c['content']?.toString() ?? ''),
      });
    }
    if (_streaming && _streamBuffer.isNotEmpty) {
      history.add({
        'role': 'assistant',
        'content': '${AiChatService.stripMarkdown(_streamBuffer)}▌',
      });
    }

    return Dialog(
      backgroundColor: Colors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      insetPadding: const EdgeInsets.symmetric(horizontal: 20, vertical: 48),
      child: SizedBox(
        height: MediaQuery.of(context).size.height * 0.7,
        child: Column(
          children: [
            // 标题栏
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 14, 8, 8),
              child: Row(
                children: [
                  const Icon(Icons.auto_awesome,
                      color: AppColors.accent, size: 20),
                  const SizedBox(width: 8),
                  const Expanded(
                    child: Text('AI处理建议',
                        style: TextStyle(
                            fontSize: 16, fontWeight: FontWeight.w600)),
                  ),
                  IconButton(
                    icon: const Icon(Icons.close, size: 22),
                    onPressed: () => Navigator.pop(context),
                  ),
                ],
              ),
            ),
            const Divider(height: 1),
            // 对话历史
            Expanded(
              child: history.isEmpty
                  ? Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children:  [
                          CircularProgressIndicator(),
                          SizedBox(height: 10),
                          Text('正在生成AI处理建议...',
                              style: TextStyle(
                                  fontSize: 13, color: context.palette.textHint)),
                        ],
                      ),
                    )
                  : ListView.builder(
                      controller: widget.chatScroll,
                      padding: const EdgeInsets.all(14),
                      itemCount: history.length,
                      itemBuilder: (context, index) {
                        final msg = history[index];
                        final isAi = msg['role'] == 'assistant';
                        return _buildBubble(
                          msg['content']?.toString() ?? '',
                          isAi,
                          key: msg['key']?.toString(),
                        );
                      },
                    ),
            ),
            const Divider(height: 1),
            // 追问输入
            Padding(
              padding: EdgeInsets.only(
                left: 12,
                right: 12,
                top: 8,
                bottom: MediaQuery.of(context).viewInsets.bottom > 0
                    ? 8
                    : MediaQuery.of(context).padding.bottom + 8,
              ),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _input,
                      decoration: const InputDecoration(
                        hintText: '针对这条建议继续追问...',
                        isDense: true,
                        contentPadding:
 EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                      ),
                      onSubmitted: (_) => _send(),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: _streaming ? null : _send,
                    icon: const Icon(Icons.send, size: 20),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildBubble(String text, bool isAi, {String? key}) {
    return Align(
      alignment: isAi ? Alignment.centerLeft : Alignment.centerRight,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        constraints: BoxConstraints(
          maxWidth: MediaQuery.of(context).size.width * 0.62,
        ),
        decoration: BoxDecoration(
          color: isAi ? context.palette.surfaceVariant : AppColors.primary,
          borderRadius: BorderRadius.only(
            topLeft: const Radius.circular(12),
            topRight: const Radius.circular(12),
            bottomLeft: Radius.circular(isAi ? 12 : 2),
            bottomRight: Radius.circular(isAi ? 2 : 12),
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              text,
              style: TextStyle(
                fontSize: 13.5,
                height: 1.5,
                color: isAi ? context.palette.textPrimary : Colors.white,
              ),
            ),
            // AI回答下方：复制 / 播放暂停 / 喇叭（声音开关）
            if (isAi && key != null) _aiActions(key, text),
          ],
        ),
      ),
    );
  }

  /// 每条AI回答下方的操作按钮：复制、播放/暂停、喇叭
  Widget _aiActions(String key, String text) {
    return ValueListenableBuilder<String?>(
      valueListenable: VoiceService.instance.activeKey,
      builder: (context, activeKey, _) {
        return ValueListenableBuilder<bool>(
          valueListenable: VoiceService.instance.speaking,
          builder: (context, speaking, _) {
            return ValueListenableBuilder<bool>(
              valueListenable: VoiceService.instance.paused,
              builder: (context, paused, _) {
                final active = activeKey == key && speaking;
                final playing = active && !paused;
                final activeColor = const Color(0xFF1B9C4B);
                return Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    _aiActionIcon(
                      icon: Icons.copy_rounded,
                      tooltip: '复制',
                      onTap: () {
                        Clipboard.setData(ClipboardData(text: text));
                        ScaffoldMessenger.of(context).showSnackBar(
                          const SnackBar(
                            content: Text('已复制到剪贴板'),
                            duration: Duration(seconds: 1),
                            behavior: SnackBarBehavior.floating,
                            width: 160,
                          ),
                        );
                      },
                    ),
                    const SizedBox(width: 14),
                    _aiActionIcon(
                      icon: playing
                          ? Icons.pause_circle_filled_rounded
                          : Icons.play_circle_fill_rounded,
                      tooltip: playing
                          ? '暂停播放'
                          : (active ? '继续播放' : '播放'),
                      color: active ? activeColor : null,
                      onTap: () => VoiceService.instance
                          .toggleAiMessage(key, text),
                    ),
                    const SizedBox(width: 14),
                    ValueListenableBuilder<bool>(
                      valueListenable: VoiceService.instance.muted,
                      builder: (context, muted, _) => _aiActionIcon(
                        icon: muted
                            ? Icons.volume_off_rounded
                            : Icons.volume_up_rounded,
                        tooltip: muted ? '打开声音' : '关闭声音',
                        color: muted ? const Color(0xFFD9534F) : null,
                        onTap: VoiceService.instance.toggleMute,
                      ),
                    ),
                  ],
                );
              },
            );
          },
        );
      },
    );
  }

  Widget _aiActionIcon({
    required IconData icon,
    required String tooltip,
    required VoidCallback onTap,
    Color? color,
  }) {
    return Tooltip(
      message: tooltip,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(4),
        child: Padding(
          padding: const EdgeInsets.all(2),
          child: Icon(icon, size: 18, color: color ?? context.palette.textHint),
        ),
      ),
    );
  }
}
