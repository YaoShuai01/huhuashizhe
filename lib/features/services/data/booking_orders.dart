import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../../../data/local_database.dart';
import '../../auth/data/auth_session.dart';
import 'booking_api.dart';

/// 农户预约飞防订单。
///
/// 一份订单同时被两端读取：农户端看进度，飞手端在“待接/已接”列表工作。
/// 订单本身不可变，接单/取消通过 [copyWith] 生成新对象，便于对比状态变化。
class BookingOrder {
  const BookingOrder({
    required this.id,
    required this.crop,
    required this.area,
    required this.unitPrice,
    required this.address,
    required this.time,
    required this.pilotName,
    required this.contactName,
    required this.phone,
    required this.createdAt,
    this.note = '',
    this.accepted = false,
    this.acceptedAt,
    this.userId = 0,
    this.ownerName = '',
    this.acceptedByName = '',
  });

  final String id;
  final String crop;

  /// 作业面积（亩）
  final double area;

  /// 按亩单价（元/亩）
  final double unitPrice;
  final String address;

  /// 作业时间，如「2026年11月24日 上午」
  final String time;

  /// 农户指定的飞手
  final String pilotName;
  final String contactName;
  final String phone;
  final String note;
  final DateTime createdAt;

  /// 是否已被飞手接单
  final bool accepted;
  final DateTime? acceptedAt;

  /// 下单账号 id（0 表示本地未登录时下的单）
  final int userId;

  /// 下单人昵称
  final String ownerName;

  /// 接单飞手昵称
  final String acceptedByName;

  /// 预估费用 = 面积 × 单价
  double get amount => area * unitPrice;

  BookingOrder copyWith({
    String? id,
    String? crop,
    double? area,
    double? unitPrice,
    String? address,
    String? time,
    String? pilotName,
    String? contactName,
    String? phone,
    String? note,
    bool? accepted,
    DateTime? acceptedAt,
    bool clearAcceptedAt = false,
    int? userId,
    String? ownerName,
    String? acceptedByName,
  }) {
    return BookingOrder(
      id: id ?? this.id,
      crop: crop ?? this.crop,
      area: area ?? this.area,
      unitPrice: unitPrice ?? this.unitPrice,
      address: address ?? this.address,
      time: time ?? this.time,
      pilotName: pilotName ?? this.pilotName,
      contactName: contactName ?? this.contactName,
      phone: phone ?? this.phone,
      note: note ?? this.note,
      createdAt: createdAt,
      accepted: accepted ?? this.accepted,
      acceptedAt: clearAcceptedAt ? null : (acceptedAt ?? this.acceptedAt),
      userId: userId ?? this.userId,
      ownerName: ownerName ?? this.ownerName,
      acceptedByName: acceptedByName ?? this.acceptedByName,
    );
  }

  /// 下单 / 修改时提交给服务端的字段
  Map<String, dynamic> toRequestJson() => {
        'crop': crop,
        'area': area,
        'unitPrice': unitPrice,
        'address': address,
        'time': time,
        'pilotName': pilotName,
        'contactName': contactName,
        'phone': phone,
        'note': note,
      };

  Map<String, dynamic> toJson() => {
        'id': id,
        'crop': crop,
        'area': area,
        'unitPrice': unitPrice,
        'address': address,
        'time': time,
        'pilotName': pilotName,
        'contactName': contactName,
        'phone': phone,
        'note': note,
        'createdAt': createdAt.toIso8601String(),
        'accepted': accepted,
        'acceptedAt': acceptedAt?.toIso8601String(),
        'userId': userId,
        'ownerName': ownerName,
        'acceptedByName': acceptedByName,
      };

  factory BookingOrder.fromJson(Map<String, dynamic> json) {
    final acceptedAt = json['acceptedAt'];
    return BookingOrder(
      id: '${json['id'] ?? ''}',
      crop: '${json['crop'] ?? ''}',
      area: _toDouble(json['area']),
      unitPrice: _toDouble(json['unitPrice']),
      address: '${json['address'] ?? ''}',
      time: '${json['time'] ?? ''}',
      pilotName: '${json['pilotName'] ?? ''}',
      contactName: '${json['contactName'] ?? ''}',
      phone: '${json['phone'] ?? ''}',
      note: '${json['note'] ?? ''}',
      createdAt: DateTime.tryParse('${json['createdAt'] ?? ''}') ??
          DateTime.now(),
      accepted: json['accepted'] == true,
      acceptedAt:
          acceptedAt is String ? DateTime.tryParse(acceptedAt) : null,
      userId: (json['userId'] as num?)?.toInt() ?? 0,
      ownerName: '${json['ownerName'] ?? ''}',
      acceptedByName: '${json['acceptedByName'] ?? ''}',
    );
  }

  static double _toDouble(dynamic value) {
    if (value is num) return value.toDouble();
    return double.tryParse('$value') ?? 0;
  }
}

/// 预约订单共享存储：农户提交、飞手接单都读写同一份数据。
///
/// 设计要点：
/// - 登录后订单保存在服务器，所有农户与飞手看到同一份订单；
/// - 本地 [LocalDatabase] 只做缓存与离线兜底（未登录 / 断网时仍可演示）；
/// - 继承 [ChangeNotifier]，任一端接单/取消后另一端刷新即可看到最新状态。
class BookingOrderStore extends ChangeNotifier {
  BookingOrderStore._();

  static final BookingOrderStore instance = BookingOrderStore._();

  static const String storageKey = 'booking_orders';

  /// 测试时置为 false，避免真实网络请求
  static bool remoteEnabled = true;

  BookingApi? _apiOverride;

  BookingApi get _api => _apiOverride ??= BookingApi();

  /// 测试可注入假接口
  @visibleForTesting
  set api(BookingApi value) => _apiOverride = value;

  /// 全部订单，最新的在前
  List<BookingOrder> get orders {
    final raw = LocalDatabase().get(storageKey);
    if (raw == null || raw.isEmpty) return <BookingOrder>[];
    try {
      final list = jsonDecode(raw) as List<dynamic>;
      return list
          .whereType<Map<String, dynamic>>()
          .map(BookingOrder.fromJson)
          .toList();
    } catch (_) {
      return <BookingOrder>[];
    }
  }

  List<BookingOrder> get pending =>
      orders.where((order) => !order.accepted).toList();

  List<BookingOrder> get acceptedOrders =>
      orders.where((order) => order.accepted).toList();

  /// 当前登录账号下的订单（未登录时只看本地下的单）
  List<BookingOrder> get myOrders {
    final me = AuthSession.instance.user.value;
    final userId = me?.id ?? 0;
    return orders.where((order) => order.userId == userId).toList();
  }

  bool get _canUseRemote =>
      remoteEnabled && AuthSession.instance.user.value != null;

  /// 从服务器拉取全部订单并写入本地缓存；失败时保留现有缓存
  Future<void> refresh() async {
    if (!_canUseRemote) return;
    final me = AuthSession.instance.user.value;
    if (me == null) return;
    // 登录前在本机下的单（userId == 0）先补交到服务器，
    // 这样换设备、重装或换账号后「我的预约」不会一片空白
    for (final legacy in orders.where((order) => order.userId <= 0).toList()) {
      try {
        final saved = await _api.create(
          legacy.copyWith(userId: me.id, ownerName: me.nickname),
        );
        _save([
          saved,
          ...orders.where((order) => order.id != legacy.id),
        ]);
      } on BookingException {
        // 单条补交失败不影响其它订单
      }
    }
    final remote = await _api.fetchOrders();
    _save(remote);
  }

  /// 农户下单：先写服务器（所有人可见），失败抛 [BookingException]
  Future<void> add(BookingOrder order) async {
    if (_canUseRemote) {
      final saved = await _api.create(order);
      _save([saved, ...orders.where((item) => item.id != saved.id)]);
      return;
    }
    _save([order, ...orders]);
  }

  /// 农户修改自己的订单
  Future<void> update(BookingOrder order) async {
    if (_canUseRemote) {
      final saved = await _api.update(order);
      _replace(saved);
      return;
    }
    _replace(order);
  }

  /// 农户删除自己的订单
  Future<void> remove(String id) async {
    if (_canUseRemote) {
      await _api.delete(id);
    }
    _save(orders.where((order) => order.id != id).toList());
  }

  /// 飞手接单：记录接单时间，订单从“待接”移入“已接”
  Future<void> accept(String id) async {
    if (_canUseRemote) {
      _replace(await _api.accept(id));
      return;
    }
    final list = orders;
    final index = list.indexWhere((order) => order.id == id);
    if (index < 0) return;
    list[index] = list[index]
        .copyWith(accepted: true, acceptedAt: DateTime.now());
    _save(list);
  }

  /// 取消接单：回到待接状态并清空接单时间
  Future<void> cancel(String id) async {
    if (_canUseRemote) {
      _replace(await _api.cancel(id));
      return;
    }
    final list = orders;
    final index = list.indexWhere((order) => order.id == id);
    if (index < 0) return;
    list[index] =
        list[index].copyWith(accepted: false, clearAcceptedAt: true);
    _save(list);
  }

  void _replace(BookingOrder order) {
    _save(
      orders
          .map((item) => item.id == order.id ? order : item)
          .toList(),
    );
  }

  void _save(List<BookingOrder> list) {
    LocalDatabase().set(
      storageKey,
      jsonEncode(list.map((order) => order.toJson()).toList()),
    );
    notifyListeners();
  }
}
