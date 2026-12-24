import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:huhuashizhe/data/local_database.dart';
import 'package:huhuashizhe/features/auth/data/auth_api.dart';
import 'package:huhuashizhe/features/auth/data/auth_session.dart';
import 'package:huhuashizhe/features/classroom/pages/classroom_page.dart';
import 'package:huhuashizhe/features/services/data/booking_api.dart';
import 'package:huhuashizhe/features/services/data/booking_orders.dart';
import 'package:huhuashizhe/features/services/data/pilot_roster.dart';
import 'package:huhuashizhe/features/services/pages/booking_page.dart';
import 'package:huhuashizhe/features/services/pages/booking_role_page.dart';
import 'package:huhuashizhe/features/services/pages/pilot_profile_page.dart';
import 'package:huhuashizhe/features/services/pages/pilot_workbench_page.dart';
import 'package:huhuashizhe/features/services/pages/services_page.dart';

/// 飞手列表来自服务器名册，测试里注入三位已登记的飞手（带定位，便于验证距离排序）
const List<PilotSummary> _testPilots = [
  PilotSummary(
    userId: 101,
    nickname: '李师傅',
    region: '监利市新沟镇',
    pricePerMu: 8,
    doneCount: 32,
    lat: 30.05,
    lng: 120.00,
  ),
  PilotSummary(
    userId: 102,
    nickname: '王师傅',
    region: '监利市朱河镇',
    pricePerMu: 7,
    doneCount: 20,
    lat: 30.02,
    lng: 120.00,
  ),
  PilotSummary(
    userId: 103,
    nickname: '赵师傅',
    region: '监利市尺八镇',
    pricePerMu: 6,
    doneCount: 15,
    lat: 30.01,
    lng: 120.00,
  ),
];

/// 假的预约接口：只做内存读写，验证历史订单补交逻辑
class _FakeBookingApi extends BookingApi {
  final List<BookingOrder> remote = <BookingOrder>[];

  @override
  Future<List<BookingOrder>> fetchOrders({int limit = 100}) async =>
      List<BookingOrder>.from(remote);

  @override
  Future<BookingOrder> create(BookingOrder order) async {
    final saved = order.copyWith(
      id: 'srv-${remote.length + 1}',
      userId: 7,
      ownerName: '老农户',
    );
    remote.insert(0, saved);
    return saved;
  }
}

void main() {
  setUp(() {
    // 组件测试不连真实服务器，订单与飞手名册都走本地数据
    BookingOrderStore.remoteEnabled = false;
    PilotRosterStore.remoteEnabled = false;
    PilotRosterStore.instance.debugSetPilots(_testPilots);
    // 注入农户定位，飞手距离才可计算
    BookingPage.debugMyLat = 30.00;
    BookingPage.debugMyLng = 120.00;
    AuthSession.instance.signOut();
    LocalDatabase().remove('booking_role');
    LocalDatabase().remove('booking_orders');
  });

  tearDown(() {
    BookingOrderStore.remoteEnabled = true;
    BookingOrderStore.instance.api = BookingApi();
    PilotRosterStore.remoteEnabled = true;
    PilotRosterStore.instance.debugSetPilots(const <PilotSummary>[]);
    BookingPage.debugMyLat = null;
    BookingPage.debugMyLng = null;
    AuthSession.instance.signOut();
  });

  testWidgets('服务页展示小课堂板块并可进入小课堂', (tester) async {
    final router = GoRouter(
      initialLocation: '/services',
      routes: [
        GoRoute(
          path: '/services',
          builder: (context, state) => const ServicesPage(),
        ),
        GoRoute(
          path: '/services/classroom',
          builder: (context, state) => const ClassroomPage(),
        ),
      ],
    );

    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();

    expect(find.text('社区'), findsOneWidget);
    expect(find.text('常用服务'), findsOneWidget);
    expect(find.text('小课堂'), findsOneWidget);

    await tester.tap(find.text('小课堂'));
    await tester.pumpAndSettle();

    // 进入小课堂页，标题仍为「小课堂」，并带返回按钮
    expect(find.text('小课堂'), findsOneWidget);
    expect(find.byType(BackButton), findsOneWidget);
  });

  testWidgets('服务页展示论坛板块并可进入论坛', (tester) async {
    final router = GoRouter(
      initialLocation: '/services',
      routes: [
        GoRoute(
          path: '/services',
          builder: (context, state) => const ServicesPage(),
        ),
        GoRoute(
          path: '/forum',
          builder: (context, state) =>
              const Scaffold(body: Text('论坛主页')),
        ),
      ],
    );

    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();

    expect(find.text('论坛'), findsOneWidget);

    await tester.ensureVisible(find.text('论坛'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('论坛'));
    await tester.pumpAndSettle();

    expect(find.text('论坛主页'), findsOneWidget);
  });

  testWidgets('服务页进入预约先选身份，农户端校验表单', (tester) async {
    final router = GoRouter(
      initialLocation: '/services',
      routes: [
        GoRoute(
          path: '/services',
          builder: (context, state) => const ServicesPage(),
        ),
        GoRoute(
          path: '/services/booking',
          builder: (context, state) => const BookingRolePage(),
        ),
        GoRoute(
          path: '/services/booking/farmer',
          builder: (context, state) => const BookingPage(),
        ),
        GoRoute(
          path: '/services/booking/pilot',
          builder: (context, state) => const PilotWorkbenchPage(),
        ),
      ],
    );

    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();

    expect(find.text('预约飞防'), findsOneWidget);
    await tester.tap(find.text('预约飞防'));
    await tester.pumpAndSettle();

    // 先出现身份选择
    expect(find.text('我是农户'), findsOneWidget);
    expect(find.text('我是飞手'), findsOneWidget);

    await tester.tap(find.text('我是农户'));
    await tester.pumpAndSettle();

    // 农户端包含飞手选择、作业信息与提交按钮
    expect(find.text('选择飞手'), findsOneWidget);
    expect(find.text('作业信息'), findsOneWidget);
    expect(find.text('李师傅'), findsOneWidget);

    await tester.dragUntilVisible(
      find.text('提交预约'),
      find.byType(ListView).last,
      const Offset(0, -300),
    );
    await tester.tap(find.text('提交预约'));
    await tester.pumpAndSettle();

    // 未填写必填项时给出提示，不弹出预约成功
    expect(find.text('请填写联系人'), findsOneWidget);
    expect(find.text('预约已提交'), findsNothing);
  });

  testWidgets('填写面积与单价后自动计算预估费用', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: BookingPage()));
    await tester.pumpAndSettle();

    await tester.dragUntilVisible(
      find.text('作业面积（亩）'),
      find.byType(ListView),
      const Offset(0, -200),
    );

    // 默认单价 8 元/亩，50 亩 → 400 元，固定两位小数
    await tester.enterText(
      find.widgetWithText(TextFormField, '作业面积（亩）'),
      '50',
    );
    await tester.pump();
    expect(find.text('￥400.00'), findsOneWidget);

    await tester.enterText(
      find.widgetWithText(TextFormField, '按亩单价（元/亩）'),
      '10',
    );
    await tester.pump();
    expect(find.text('￥500.00'), findsOneWidget);

    // 小数面积：4.5 亩 × 8 元/亩 → 36.00 元
    await tester.enterText(
      find.widgetWithText(TextFormField, '按亩单价（元/亩）'),
      '8',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, '作业面积（亩）'),
      '4.5',
    );
    await tester.pump();
    expect(find.text('￥36.00'), findsOneWidget);

    // 浮点误差场景：0.3 亩 × 8 元/亩 → 2.40 元，而不是 2.4000000004
    await tester.enterText(
      find.widgetWithText(TextFormField, '作业面积（亩）'),
      '0.3',
    );
    await tester.pump();
    expect(find.text('￥2.40'), findsOneWidget);
  });

  testWidgets('飞手列表来自服务器名册，可按距离/单价单向箭头排序', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: BookingPage()));
    await tester.pumpAndSettle();

    // 平台派单 + 三位已登记飞手，不再显示排行榜式的提示文字
    expect(find.text('平台派单'), findsOneWidget);
    expect(find.text('李师傅'), findsOneWidget);
    expect(find.textContaining('监利市新沟镇'), findsOneWidget);
    expect(find.textContaining('距你'), findsWidgets);
    expect(find.textContaining('暂无飞手'), findsNothing);
    expect(find.textContaining('已接'), findsNothing);

    // 默认按距离升序：最近的赵师傅在最前
    expect(
      tester.getTopLeft(find.text('赵师傅')).dy,
      lessThan(tester.getTopLeft(find.text('李师傅')).dy),
    );

    // 再点「距离」切成降序：最远的李师傅移到最前
    await tester.tap(find.byKey(const ValueKey('sort-距离')));
    await tester.pumpAndSettle();
    expect(
      tester.getTopLeft(find.text('李师傅')).dy,
      lessThan(tester.getTopLeft(find.text('赵师傅')).dy),
    );

    // 点「单价」按升序：6 元/亩的赵师傅在最前
    await tester.tap(find.byKey(const ValueKey('sort-单价')));
    await tester.pumpAndSettle();
    expect(
      tester.getTopLeft(find.text('赵师傅')).dy,
      lessThan(tester.getTopLeft(find.text('李师傅')).dy),
    );

    // 选中飞手后单价自动带出该飞手的报价
    await tester.tap(find.text('赵师傅'));
    await tester.pumpAndSettle();
    expect(
      tester.widget<TextFormField>(
        find.widgetWithText(TextFormField, '按亩单价（元/亩）'),
      ).controller?.text,
      '6',
    );
  });

  testWidgets('农户提交的订单会出现在飞手工作台并可接单', (tester) async {
    final router = GoRouter(
      initialLocation: '/services/booking',
      routes: [
        GoRoute(
          path: '/services/booking',
          builder: (context, state) => const BookingRolePage(),
        ),
        GoRoute(
          path: '/services/booking/farmer',
          builder: (context, state) => const BookingPage(),
        ),
        GoRoute(
          path: '/services/booking/pilot',
          builder: (context, state) => const PilotWorkbenchPage(),
        ),
      ],
    );

    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();

    // 农户填写并提交预约
    await tester.tap(find.text('我是农户'));
    await tester.pumpAndSettle();

    await tester.dragUntilVisible(
      find.text('作业面积（亩）'),
      find.byType(ListView).last,
      const Offset(0, -200),
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, '作业面积（亩）'),
      '60',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, '作业地点'),
      '监利市新沟镇',
    );

    await tester.dragUntilVisible(
      find.text('联系人'),
      find.byType(ListView).last,
      const Offset(0, -300),
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, '联系人'),
      '张叔',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, '手机号'),
      '13800002222',
    );

    await tester.dragUntilVisible(
      find.text('提交预约'),
      find.byType(ListView).last,
      const Offset(0, -300),
    );
    await tester.tap(find.text('提交预约'));
    await tester.pumpAndSettle();

    expect(find.text('预约已提交'), findsOneWidget);
    await tester.tap(find.text('我知道了'));
    await tester.pumpAndSettle();

    // 切换到飞手工作台，可以看到农户刚提交的订单
    await tester.tap(find.text('我是飞手'));
    await tester.pumpAndSettle();

    expect(find.text('飞手工作台'), findsOneWidget);
    expect(find.text('待接订单'), findsOneWidget);
    expect(find.text('油菜 · 60 亩'), findsOneWidget);
    expect(find.text('张叔 13800002222'), findsOneWidget);

    await tester.tap(find.text('接单').first);
    await tester.pumpAndSettle();

    // 接单前弹出确认框，提示 12 小时后取消需支付 2% 费用
    expect(find.text('确认接单'), findsOneWidget);
    expect(find.textContaining('2% 的接单费用'), findsOneWidget);

    // 确定按钮 5 秒倒计时内不可点击
    expect(find.text('确定接单（5）'), findsOneWidget);
    final disabled = tester.widget<FilledButton>(find.byType(FilledButton));
    expect(disabled.onPressed, isNull);

    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();

    await tester.tap(find.text('确定接单'));
    await tester.pumpAndSettle();

    // 订单从待接列表移入我的接单
    expect(find.text('1 单'), findsOneWidget);
    await tester.dragUntilVisible(
      find.text('我的接单'),
      find.byType(ListView),
      const Offset(0, -300),
    );
    expect(find.text('已接单'), findsOneWidget);
    expect(find.text('油菜 · 60 亩'), findsOneWidget);

    // 退出工作台后重新进入，已接订单不会丢失
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('飞手工作台'), findsNothing);

    await tester.tap(find.text('我是飞手'));
    await tester.pumpAndSettle();

    expect(find.text('飞手工作台'), findsOneWidget);
    expect(find.text('1 单'), findsOneWidget);
    await tester.dragUntilVisible(
      find.text('已接单'),
      find.byType(ListView),
      const Offset(0, -300),
    );
    expect(find.text('油菜 · 60 亩'), findsOneWidget);
  });

  testWidgets('飞手工作台不再内置预设订单', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: PilotWorkbenchPage()));
    await tester.pumpAndSettle();

    expect(find.text('油菜 · 60 亩'), findsNothing);
    expect(find.text('水稻 · 120 亩'), findsNothing);
    expect(find.text('暂无待接订单，农户提交预约后会显示在这里'), findsOneWidget);
  });

  testWidgets('作物类型选择其他时可自定义填写', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: BookingPage()));
    await tester.pumpAndSettle();

    expect(find.text('作物名称'), findsNothing);

    await tester.dragUntilVisible(
      find.text('其他'),
      find.byType(ListView),
      const Offset(0, -200),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('其他'));
    await tester.pumpAndSettle();

    // 选择其他后出现作物名称输入框，可自定义填写
    expect(find.text('作物名称'), findsOneWidget);
    await tester.enterText(
      find.widgetWithText(TextFormField, '作物名称'),
      '甘蔗',
    );
    await tester.pump();
    expect(find.text('甘蔗'), findsOneWidget);

    // 切回预设作物后输入框隐藏
    await tester.scrollUntilVisible(
      find.text('油菜'),
      -200,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('油菜'));
    await tester.pumpAndSettle();
    expect(find.text('作物名称'), findsNothing);
  });

  test('登录前在本机下的订单会自动补交到服务器，「我的预约」不会空白', () async {
    final legacy = BookingOrder(
      id: 'local-1',
      crop: '油菜',
      area: 30,
      unitPrice: 8,
      address: '监利市新沟镇',
      time: '2026年12月25日 上午',
      pilotName: '平台派单',
      contactName: '张叔',
      phone: '13800001111',
      createdAt: DateTime(2026, 12, 20),
    );
    // 模拟登录前留下的本地订单
    LocalDatabase().set('booking_orders', jsonEncode([legacy.toJson()]));
    AuthSession.instance.signIn(
      const AuthUser(
        id: 7,
        loginId: '12345678',
        nickname: '老农户',
        token: 'token',
      ),
    );
    final fake = _FakeBookingApi();
    BookingOrderStore.instance.api = fake;
    BookingOrderStore.remoteEnabled = true;

    await BookingOrderStore.instance.refresh();

    expect(fake.remote.length, 1, reason: '本机历史订单应补交到服务器');
    final mine = BookingOrderStore.instance.myOrders;
    expect(mine.length, 1);
    expect(mine.first.id, 'srv-1');
    expect(mine.first.userId, 7);
  });

  testWidgets('飞手工作台可进入资料页并保存资料', (tester) async {
    // 飞手资料要保存到账号名下，先登录
    AuthSession.instance.signIn(
      const AuthUser(
        id: 101,
        loginId: '12345678',
        nickname: '测试飞手',
        token: 'token',
      ),
    );
    final router = GoRouter(
      initialLocation: '/services/booking/pilot',
      routes: [
        GoRoute(
          path: '/services/booking/pilot',
          builder: (context, state) => const PilotWorkbenchPage(),
        ),
        GoRoute(
          path: '/services/booking/pilot/profile',
          builder: (context, state) => const PilotProfilePage(),
        ),
      ],
    );

    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();

    await tester.tap(find.text('飞手资料'));
    await tester.pumpAndSettle();

    expect(find.text('完善资料后可被更多农户找到'), findsOneWidget);

    // 必填项为空时保存会被拦截
    await tester.tap(find.text('保存资料'));
    await tester.pumpAndSettle();
    expect(find.text('请填写姓名'), findsOneWidget);

    final fields = find.byType(TextFormField);
    await tester.enterText(fields.at(0), '张师傅');
    await tester.enterText(fields.at(1), '13800001111');
    await tester.enterText(fields.at(2), '监利市新沟镇');
    await tester.enterText(fields.at(4), '8');
    await tester.enterText(fields.at(5), '3');

    await tester.scrollUntilVisible(
      find.text('保存资料'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('保存资料'));
    await tester.pumpAndSettle();

    // 返回工作台并展示已完善状态
    expect(find.text('已完善：张师傅 · 监利市新沟镇'), findsOneWidget);
  });

  testWidgets('记住身份后直接进入对应页面，可从右上角转换', (tester) async {
    LocalDatabase().set('booking_role', 'farmer');

    final router = GoRouter(
      initialLocation: '/services',
      routes: [
        GoRoute(
          path: '/services',
          builder: (context, state) => const ServicesPage(),
        ),
        GoRoute(
          path: '/services/booking',
          builder: (context, state) => const BookingRolePage(),
        ),
        GoRoute(
          path: '/services/booking/farmer',
          builder: (context, state) => const BookingPage(),
        ),
        GoRoute(
          path: '/services/booking/pilot',
          builder: (context, state) => const PilotWorkbenchPage(),
        ),
      ],
    );

    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();

    await tester.tap(find.text('预约飞防'));
    await tester.pumpAndSettle();

    // 不再经过身份选择，直接进入上次选择的农户页
    expect(find.text('选择飞手'), findsOneWidget);
    expect(find.text('身份转换'), findsOneWidget);

    await tester.tap(find.text('身份转换'));
    await tester.pumpAndSettle();
    expect(find.text('转换身份'), findsOneWidget);

    await tester.tap(find.text('我是飞手'));
    await tester.pumpAndSettle();

    expect(find.text('飞手工作台'), findsOneWidget);
    expect(find.text('身份转换'), findsOneWidget);
  });
}
