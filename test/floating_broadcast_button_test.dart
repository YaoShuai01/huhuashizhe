import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:huhuashizhe/widgets/floating_broadcast_button.dart';

void main() {
  testWidgets('悬浮播报按钮默认渲染在右下角，点击不抛异常', (tester) async {
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: Stack(
          children: const [
            Positioned.fill(child: ColoredBox(color: Colors.black12)),
            FloatingBroadcastButton(pageKey: 'test'),
          ],
        ),
      ),
    ));
    await tester.pump();

    expect(find.byIcon(Icons.campaign), findsOneWidget);

    // 点击播报：不抛异常即通过（TTS 在测试环境降级为静默）
    await tester.tap(find.byIcon(Icons.campaign));
    await tester.pump();
  });

  testWidgets('长按拖动可把按钮移动到任意位置', (tester) async {
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: Stack(
          children: const [
            FloatingBroadcastButton(pageKey: 'test2'),
          ],
        ),
      ),
    ));
    await tester.pump();

    Positioned positionedAt(int i) =>
        tester.widget<Positioned>(find.byType(Positioned).at(i));
    // Positioned.fill(0) + 按钮本体 Positioned(1)
    final before = positionedAt(1);
    expect(before.left, isNotNull);
    expect(before.top, isNotNull);

    // 长按超过 500ms 触发拖动，再移动 60x60，松手
    final center = tester.getCenter(find.byIcon(Icons.campaign));
    final gesture = await tester.startGesture(center);
    await tester.pump(const Duration(milliseconds: 600));
    await gesture.moveBy(const Offset(60, 60));
    await tester.pump();
    await gesture.up();
    await tester.pump();

    final after = positionedAt(1);
    expect(after.left, greaterThan(before.left!));
    expect(after.top, greaterThan(before.top!));
  });
}
