import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../data/local_database.dart';
import '../services/broadcast_text_service.dart';
import '../services/voice_service.dart';

/// 一键播报悬浮按钮
///
/// - 点击：用 TTS 播报当前热更新文案（由 BroadcastTextService 轮询维护）
/// - 长按拖动：可移动到页面任意位置，松手记忆位置（按 pageKey 分页保存）
/// - 默认停在页面右下角；作为 Stack 的子级使用（内部返回 Positioned.fill）
class FloatingBroadcastButton extends StatefulWidget {
  final String pageKey;

  const FloatingBroadcastButton({super.key, required this.pageKey});

  @override
  State<FloatingBroadcastButton> createState() =>
      _FloatingBroadcastButtonState();
}

class _FloatingBroadcastButtonState extends State<FloatingBroadcastButton> {
  /// 按钮尺寸与图传角标按钮一致（图标18 + 内边距）
  static const double _size = 32;
  static const double _margin = 12;

  /// 相对页面的左上角位置（null = 默认右下角）
  Offset? _pos;
  Offset? _dragOrigin; // 长按开始时按钮位置（拖动基准）
  bool _dragging = false;

  @override
  void initState() {
    super.initState();
    final saved = LocalDatabase().get('broadcast_pos_${widget.pageKey}');
    if (saved != null) {
      final parts = saved.split(',');
      if (parts.length == 2) {
        final dx = double.tryParse(parts[0]);
        final dy = double.tryParse(parts[1]);
        if (dx != null && dy != null) _pos = Offset(dx, dy);
      }
    }
  }

  void _speak() {
    VoiceService.instance.speak(
      BroadcastTextService.instance.text,
      priority: VoicePriority.alert,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Positioned.fill(
      child: LayoutBuilder(builder: (context, constraints) {
        final area = constraints.biggest;
        var pos = _pos;
        pos ??= Offset(
            area.width - _size - _margin, area.height - _size - _margin);
        // 拖出边界时拉回页面内
        pos = Offset(
          pos.dx.clamp(0, (area.width - _size).clamp(0.0, double.infinity)),
          pos.dy.clamp(0, (area.height - _size).clamp(0.0, double.infinity)),
        );
        return Stack(
          children: [
            Positioned(
              left: pos.dx,
              top: pos.dy,
              child: GestureDetector(
                onLongPressStart: (_) {
                  HapticFeedback.mediumImpact();
                  _dragOrigin = pos;
                  setState(() => _dragging = true);
                },
                onLongPressMoveUpdate: (d) {
                  setState(() => _pos = _dragOrigin! + d.offsetFromOrigin);
                },
                onLongPressEnd: (_) {
                  setState(() => _dragging = false);
                  final p = _pos;
                  if (p != null) {
                    LocalDatabase().set('broadcast_pos_${widget.pageKey}',
                        '${p.dx.toStringAsFixed(1)},${p.dy.toStringAsFixed(1)}');
                  }
                },
                child: Material(
                  color: _dragging
                      ? Colors.green.withValues(alpha: 0.6)
                      : Colors.black45,
                  borderRadius: BorderRadius.circular(6),
                  child: InkWell(
                    borderRadius: BorderRadius.circular(6),
                    onTap: _dragging ? null : _speak,
                    child: SizedBox(
                      width: _size,
                      height: _size,
                      child: const Icon(
                        Icons.campaign,
                        color: Colors.white70,
                        size: 18,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        );
      }),
    );
  }
}
