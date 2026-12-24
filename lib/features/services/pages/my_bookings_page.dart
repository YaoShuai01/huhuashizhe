import 'package:flutter/material.dart';

import '../../../core/accessibility/elder_care_reader.dart';
import '../../../core/theme/app_theme.dart';
import '../../auth/data/auth_session.dart';
import '../data/booking_api.dart';
import '../data/booking_orders.dart';
import 'booking_page.dart';

/// 我的预约：查看自己下的飞防订单，可修改与删除
class MyBookingsPage extends StatefulWidget {
  const MyBookingsPage({super.key});

  @override
  State<MyBookingsPage> createState() => _MyBookingsPageState();
}

class _MyBookingsPageState extends State<MyBookingsPage> {
  final BookingOrderStore _store = BookingOrderStore.instance;

  @override
  void initState() {
    super.initState();
    _store.addListener(_onChanged);
    _refresh();
  }

  @override
  void dispose() {
    _store.removeListener(_onChanged);
    super.dispose();
  }

  void _onChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _refresh() async {
    try {
      await _store.refresh();
    } on BookingException catch (error) {
      if (!mounted) return;
      _toast(error.message);
    }
  }

  Future<void> _edit(BookingOrder order) async {
    await Navigator.of(context).push<bool>(
      MaterialPageRoute(builder: (_) => BookingPage(editing: order)),
    );
    if (mounted) setState(() {});
  }

  Future<void> _delete(BookingOrder order) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('删除预约'),
        content: Text(
          '删除后飞手将看不到这条订单，确定删除「${order.crop} ${_area(order.area)} 亩」这条预约吗？',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(dialogContext).pop(false),
            child: const Text('再想想'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: const Text('确定删除'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await _store.remove(order.id);
    } on BookingException catch (error) {
      if (!mounted) return;
      _toast(error.message);
      return;
    }
    if (mounted) _toast('预约已删除');
  }

  void _toast(String text) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(text)));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('我的预约')),
      body: ValueListenableBuilder(
        valueListenable: AuthSession.instance.user,
        builder: (context, account, _) {
          if (account == null) {
            return Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  '登录后可以查看、修改和删除自己下的飞防预约',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    fontSize: 14,
                    color: context.palette.textHint,
                  ),
                ),
              ),
            );
          }
          final orders = _store.myOrders;
          return RefreshIndicator(
            onRefresh: _refresh,
            child: orders.isEmpty
                ? ListView(
                    physics: const AlwaysScrollableScrollPhysics(),
                    children: [
                      const SizedBox(height: 120),
                      Center(
                        child: Text(
                          '还没有预约，去「服务 - 预约飞防」下单吧',
                          style: TextStyle(
                            fontSize: 14,
                            color: context.palette.textHint,
                          ),
                        ),
                      ),
                    ],
                  )
                : ListView.builder(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
                    itemCount: orders.length,
                    itemBuilder: (context, index) => _orderCard(orders[index]),
                  ),
          );
        },
      ),
    );
  }

  Widget _orderCard(BookingOrder order) {
    return ElderCareBlock(
      readText:
          '${order.crop}${_area(order.area)}亩，${order.address}，${order.time}，'
          '预估${_money(order.amount)}元，${order.accepted ? '飞手已接单' : '等待飞手接单'}',
      child: Card(
        margin: const EdgeInsets.only(bottom: 10),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      '${order.crop} · ${_area(order.area)} 亩',
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: context.palette.textPrimary,
                      ),
                    ),
                  ),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 8,
                      vertical: 3,
                    ),
                    decoration: BoxDecoration(
                      color: order.accepted
                          ? AppColors.primaryLight.withValues(alpha: 0.16)
                          : AppColors.accent.withValues(alpha: 0.14),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Text(
                      order.accepted
                          ? '已接单${order.acceptedByName.isEmpty ? '' : '·${order.acceptedByName}'}'
                          : '待接单',
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w600,
                        color: order.accepted
                            ? AppColors.primary
                            : AppColors.accent,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              _infoRow(Icons.place_outlined, order.address),
              const SizedBox(height: 4),
              _infoRow(Icons.schedule, order.time),
              const SizedBox(height: 4),
              _infoRow(
                Icons.person_outline,
                '${order.contactName} ${order.phone}',
              ),
              const SizedBox(height: 4),
              _infoRow(Icons.flight_takeoff, '指定飞手：${order.pilotName}'),
              const SizedBox(height: 4),
              _infoRow(Icons.payments_outlined, '预估费用：￥${_money(order.amount)}'),
              const SizedBox(height: 10),
              Row(
                mainAxisAlignment: MainAxisAlignment.end,
                children: [
                  OutlinedButton(
                    onPressed: () => _edit(order),
                    style: OutlinedButton.styleFrom(
                      minimumSize: const Size(88, 36),
                    ),
                    child: const Text('修改'),
                  ),
                  const SizedBox(width: 10),
                  TextButton.icon(
                    onPressed: () => _delete(order),
                    style: TextButton.styleFrom(
                      foregroundColor: AppColors.error,
                      minimumSize: const Size(88, 36),
                    ),
                    icon: const Icon(Icons.delete_outline, size: 18),
                    label: const Text('删除'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _infoRow(IconData icon, String text) {
    return Row(
      children: [
        Icon(icon, size: 15, color: context.palette.textHint),
        const SizedBox(width: 5),
        Expanded(
          child: Text(
            text,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: 12,
              color: context.palette.textSecondary,
            ),
          ),
        ),
      ],
    );
  }

  String _area(double area) => area == area.roundToDouble()
      ? area.toStringAsFixed(0)
      : area.toStringAsFixed(1);

  /// 金额固定两位小数
  String _money(double value) =>
      ((value * 100).round() / 100).toStringAsFixed(2);
}
