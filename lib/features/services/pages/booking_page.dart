import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';

import '../../../core/accessibility/elder_care_reader.dart';
import '../../../core/theme/app_theme.dart';
import '../../../services/gps_location_service.dart';
import '../../../services/voice_service.dart';
import '../../auth/data/auth_session.dart';
import '../data/booking_api.dart';
import '../data/booking_orders.dart';
import '../data/booking_role.dart';
import '../data/pilot_roster.dart';
import '../widgets/booking_role_switch.dart';

/// 飞防预约：使用者填写作业信息，预约飞手上门喷洒农药
class BookingPage extends StatefulWidget {
  const BookingPage({
    super.key,
    this.initialCrop,
    this.initialArea,
    this.initialLocation,
    this.editing,
  });

  final String? initialCrop;
  final String? initialArea;
  final String? initialLocation;

  /// 传入订单时进入「修改预约」模式
  final BookingOrder? editing;

  /// 测试用：注入农户定位，便于验证按距离排序
  @visibleForTesting
  static double? debugMyLat;

  @visibleForTesting
  static double? debugMyLng;

  @override
  State<BookingPage> createState() => _BookingPageState();
}

class _BookingPageState extends State<BookingPage> {
  static const List<String> _crops = ['油菜', '水稻', '小麦', '玉米', '果树', '其他'];
  static const String _otherCrop = '其他';
  static const List<String> _periods = ['上午', '下午'];

  /// 平台派单：没有指定飞手时由平台安排，保证农户随时能下单
  static const _PilotOption _dispatch = _PilotOption(
    name: '平台派单',
    region: '',
    price: 8,
  );

  final _formKey = GlobalKey<FormState>();
  final _areaCtrl = TextEditingController();
  final _priceCtrl = TextEditingController(text: '8');
  final _addressCtrl = TextEditingController();
  final _nameCtrl = TextEditingController();
  final _phoneCtrl = TextEditingController();
  final _noteCtrl = TextEditingController();
  final _cropCtrl = TextEditingController();

  final PilotRosterStore _roster = PilotRosterStore.instance;

  String _crop = _crops.first;
  String _period = _periods.first;
  _PilotOption _pilot = _dispatch;
  String _wantedPilotName = '';
  String _sortField = '距离';
  bool _distanceAscending = true;
  bool _priceAscending = true;
  DateTime _date = DateTime.now().add(const Duration(days: 1));

  /// 农户当前定位，用于计算飞手距离（定位失败时距离显示未知）
  double? _myLat;
  double? _myLng;

  /// 是否正在定位
  bool _locating = false;

  /// 定位是否失败，失败时提示手动填写
  bool _locateFailed = false;

  /// 平台派单固定在最前，其余按当前排序字段排列（距离未知的排最后）
  List<_PilotOption> get _pilotOptions {
    final pilots = _roster.pilots
        .map(
          (pilot) =>
              _PilotOption.fromSummary(pilot, myLat: _myLat, myLng: _myLng),
        )
        .toList();
    if (_sortField == '单价') {
      pilots.sort(
        (a, b) => _priceAscending
            ? a.price.compareTo(b.price)
            : b.price.compareTo(a.price),
      );
    } else {
      pilots.sort((a, b) {
        final left = a.distanceKm;
        final right = b.distanceKm;
        if (left == null && right == null) return 0;
        if (left == null) return 1;
        if (right == null) return -1;
        return _distanceAscending
            ? left.compareTo(right)
            : right.compareTo(left);
      });
    }
    return [_dispatch, ...pilots];
  }

  @override
  void initState() {
    super.initState();
    _myLat = BookingPage.debugMyLat;
    _myLng = BookingPage.debugMyLng;
    // 飞手列表来自服务器：新登记的飞手会自动出现在这里
    _roster.addListener(_onRosterChanged);
    _roster.refresh();
    final editing = widget.editing;
    if (editing != null) {
      _applyEditing(editing);
      return;
    }
    final crop = widget.initialCrop?.trim();
    if (crop != null && crop.isNotEmpty) {
      if (_crops.contains(crop)) {
        _crop = crop;
      } else {
        _crop = _otherCrop;
        _cropCtrl.text = crop;
      }
    }
    _areaCtrl.text = widget.initialArea?.trim() ?? '';
    _addressCtrl.text = widget.initialLocation?.trim() ?? '';
    if (_addressCtrl.text.isEmpty) {
      // 进入页面自动定位，省去老人手动填写作业地点
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _locateAddress();
      });
    }
  }

  @override
  void dispose() {
    _roster.removeListener(_onRosterChanged);
    _areaCtrl.dispose();
    _priceCtrl.dispose();
    _addressCtrl.dispose();
    _nameCtrl.dispose();
    _phoneCtrl.dispose();
    _noteCtrl.dispose();
    _cropCtrl.dispose();
    super.dispose();
  }

  /// 飞手名册变化（新登记飞手 / 服务器返回）时刷新列表
  void _onRosterChanged() {
    if (!mounted) return;
    setState(() {
      // 修改订单时飞手列表可能还没拉回来，列表到达后补上原来的飞手
      final wanted = _wantedPilotName;
      if (wanted.isNotEmpty && _pilot.name != wanted) {
        final matched =
            _roster.pilots.where((pilot) => pilot.nickname == wanted);
        if (matched.isNotEmpty) {
          _pilot = _PilotOption.fromSummary(matched.first);
          _wantedPilotName = '';
        }
      }
    });
  }

  /// 修改预约：把已有订单回填到表单
  void _applyEditing(BookingOrder order) {
    if (_crops.contains(order.crop)) {
      _crop = order.crop;
    } else {
      _crop = _otherCrop;
      _cropCtrl.text = order.crop;
    }
    _areaCtrl.text = _trimZero(order.area);
    _priceCtrl.text = _trimZero(order.unitPrice);
    _addressCtrl.text = order.address;
    _nameCtrl.text = order.contactName;
    _phoneCtrl.text = order.phone;
    _noteCtrl.text = order.note;
    if (order.pilotName == _dispatch.name || order.pilotName.isEmpty) {
      _pilot = _dispatch;
    } else {
      final matched = _roster.pilots
          .where((pilot) => pilot.nickname == order.pilotName)
          .map(_PilotOption.fromSummary);
      if (matched.isEmpty) {
        // 飞手列表还没拉回来，先记下名字，等列表到了再选中
        _pilot = _dispatch;
        _wantedPilotName = order.pilotName;
      } else {
        _pilot = matched.first;
      }
    }
    final match = RegExp(r'(\d{4})年(\d{1,2})月(\d{1,2})日\s*(上午|下午)?')
        .firstMatch(order.time);
    if (match != null) {
      _date = DateTime(
        int.parse(match.group(1)!),
        int.parse(match.group(2)!),
        int.parse(match.group(3)!),
      );
      final period = match.group(4);
      if (period == '上午' || period == '下午') _period = period!;
    }
  }

  /// 去掉多余的小数零，如 8.00 → 8、4.50 → 4.5
  static String _trimZero(double value) {
    final text = value.toStringAsFixed(2);
    if (text.endsWith('.00')) return text.substring(0, text.length - 3);
    if (text.endsWith('0')) return text.substring(0, text.length - 1);
    return text;
  }

  /// 定位获取作业地点：GPS 定位后逆地理编码成文字地址。
  /// 失败时保留输入框可手动填写，不影响提交。
  Future<void> _locateAddress() async {
    if (_locating) return;
    setState(() => _locating = true);
    String? address;
    try {
      final permission = await Permission.locationWhenInUse.request();
      if (permission.isGranted ||
          permission.isLimited ||
          permission.isProvisional) {
        var gps = await GpsLocationService.getCurrentLocation();
        if (gps == null) {
          // 首次授权后系统可能还没有定位结果，稍后再取一次
          await Future<void>.delayed(const Duration(seconds: 2));
          gps = await GpsLocationService.getCurrentLocation();
        }
        if (gps != null) {
          _myLat = gps.lat;
          _myLng = gps.lng;
          address =
              (await GpsLocationService.reverseGeocode(gps.lat, gps.lng))
                  ?.trim();
        }
      }
    } catch (_) {
      address = null;
    }
    if (!mounted) return;
    setState(() {
      _locating = false;
      final text = address;
      if (text != null && text.isNotEmpty) {
        _addressCtrl.text = text;
        _locateFailed = false;
      } else {
        _locateFailed = true;
      }
    });
  }

  /// 预估费用 = 作业面积 × 按亩单价，任一为空或非法时不显示
  double? get _estimatedCost {
    final area = double.tryParse(_areaCtrl.text.trim());
    final price = double.tryParse(_priceCtrl.text.trim());
    if (area == null || price == null || area <= 0 || price <= 0) {
      return null;
    }
    return area * price;
  }

  String get _estimatedText {
    final cost = _estimatedCost;
    if (cost == null) return '--';
    // 金额固定保留两位小数，先按分四舍五入，避免浮点误差
    final rounded = (cost * 100).round() / 100;
    return '￥${rounded.toStringAsFixed(2)}';
  }

  String get _dateText =>
      '${_date.year}年${_date.month}月${_date.day}日 $_period';

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: _date,
      firstDate: now,
      lastDate: now.add(const Duration(days: 30)),
      helpText: '选择作业日期',
    );
    if (picked != null) {
      setState(() => _date = picked);
    }
  }

  Future<void> _submit() async {
    final pilot = _pilot;
    if (!_formKey.currentState!.validate()) return;

    final editing = widget.editing;
    final me = AuthSession.instance.user.value;
    final order = BookingOrder(
      id: editing?.id ?? DateTime.now().microsecondsSinceEpoch.toString(),
      crop: _crop == _otherCrop ? _cropCtrl.text.trim() : _crop,
      area: double.parse(_areaCtrl.text.trim()),
      unitPrice: double.parse(_priceCtrl.text.trim()),
      address: _addressCtrl.text.trim(),
      time: _dateText,
      pilotName: pilot.name,
      contactName: _nameCtrl.text.trim(),
      phone: _phoneCtrl.text.trim(),
      note: _noteCtrl.text.trim(),
      createdAt: editing?.createdAt ?? DateTime.now(),
      accepted: editing?.accepted ?? false,
      acceptedAt: editing?.acceptedAt,
      userId: editing?.userId ?? me?.id ?? 0,
      ownerName: editing?.ownerName ?? me?.nickname ?? '',
    );

    // 写入共享订单存储：登录后保存到服务器，所有飞手都能看到这条订单
    try {
      if (editing != null) {
        await BookingOrderStore.instance.update(order);
      } else {
        await BookingOrderStore.instance.add(order);
      }
    } on BookingException catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(SnackBar(content: Text(error.message)));
      return;
    }
    if (!mounted) return;

    if (editing != null) {
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(const SnackBar(content: Text('预约已修改')));
      Navigator.of(context).pop(true);
      return;
    }

    // 提交成功后语音播报，方便不使用屏幕的老人确认下单结果
    VoiceService.instance.speak(
      '您已成功预约下单',
      dedupKey: 'booking_submitted',
      dedup: const Duration(seconds: 3),
    );

    showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('预约已提交'),
        content: Text(
          '飞手：${pilot.name}\n作业时间：$_dateText\n作业地点：${_addressCtrl.text.trim()}\n作业面积：${_areaCtrl.text.trim()} 亩\n按亩单价：${_priceCtrl.text.trim()} 元/亩\n预估费用：$_estimatedText\n\n订单已同步到飞手工作台，飞手确认后会电话联系你，请保持手机畅通。',
        ),
        actions: [
          TextButton(
            onPressed: () {
              Navigator.of(dialogContext).pop();
              Navigator.of(context).pop();
            },
            child: const Text('我知道了'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.editing == null ? '预约飞防' : '修改预约'),
        actions: [
          TextButton.icon(
            onPressed: () => showBookingRoleSwitch(
              context,
              currentRole: bookingRoleFarmer,
            ),
            style: TextButton.styleFrom(
              foregroundColor: AppColors.textOnPrimary,
              padding: const EdgeInsets.symmetric(horizontal: 8),
            ),
            icon: const Icon(Icons.swap_horiz, size: 18),
            label: const Text(
              '身份转换',
              style: TextStyle(fontSize: 14),
            ),
          ),
        ],
      ),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
          children: [
            _banner(),
            const SizedBox(height: 20),
            _sectionTitle('选择飞手'),
            const SizedBox(height: 10),
            _pilotList(),
            const SizedBox(height: 20),
            _sectionTitle('作业信息'),
            const SizedBox(height: 10),
            _card(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '作物类型',
                    style: TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w600,
                      color: context.palette.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: _crops.map(_cropChip).toList(),
                  ),
                  if (_crop == _otherCrop) ...[
                    const SizedBox(height: 12),
                    TextFormField(
                      controller: _cropCtrl,
                      decoration: const InputDecoration(
                        labelText: '作物名称',
                        hintText: '请填写作物名称，如：甘蔗',
                      ),
                      validator: (value) {
                        if (_crop != _otherCrop) return null;
                        if (value == null || value.trim().isEmpty) {
                          return '请填写作物名称';
                        }
                        return null;
                      },
                    ),
                  ],
                  const SizedBox(height: 16),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: TextFormField(
                          controller: _areaCtrl,
                          keyboardType:
                              const TextInputType.numberWithOptions(
                            decimal: true,
                          ),
                          inputFormatters: [
                            FilteringTextInputFormatter.allow(
                              RegExp(r'[0-9.]'),
                            ),
                          ],
                          onChanged: (_) => setState(() {}),
                          decoration: const InputDecoration(
                            labelText: '作业面积（亩）',
                            hintText: '例如 50',
                          ),
                          validator: (value) {
                            if (value == null || value.trim().isEmpty) {
                              return '请填写作业面积';
                            }
                            final area = double.tryParse(value.trim());
                            if (area == null || area <= 0) {
                              return '请填写正确的面积';
                            }
                            return null;
                          },
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: TextFormField(
                          controller: _priceCtrl,
                          keyboardType:
                              const TextInputType.numberWithOptions(
                            decimal: true,
                          ),
                          inputFormatters: [
                            FilteringTextInputFormatter.allow(
                              RegExp(r'[0-9.]'),
                            ),
                          ],
                          onChanged: (_) => setState(() {}),
                          decoration: const InputDecoration(
                            labelText: '按亩单价（元/亩）',
                            hintText: '例如 8',
                          ),
                          validator: (value) {
                            if (value == null || value.trim().isEmpty) {
                              return '请填写单价';
                            }
                            final price = double.tryParse(value.trim());
                            if (price == null || price <= 0) {
                              return '请填写正确的单价';
                            }
                            return null;
                          },
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 14,
                      vertical: 12,
                    ),
                    decoration: BoxDecoration(
                      color: AppColors.accent.withValues(alpha: 0.1),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Row(
                      children: [
                        const Icon(
                          Icons.payments_outlined,
                          size: 20,
                          color: AppColors.accent,
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            '预估费用',
                            style: TextStyle(
                              fontSize: 15,
                              color: context.palette.textPrimary,
                            ),
                          ),
                        ),
                        Text(
                          _estimatedText,
                          style: const TextStyle(
                            fontSize: 20,
                            fontWeight: FontWeight.w700,
                            color: AppColors.accent,
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: _addressCtrl,
                    decoration: InputDecoration(
                      labelText: '作业地点',
                      hintText: '点击右侧按钮自动定位',
                      suffixIcon: IconButton(
                        tooltip: '自动定位',
                        onPressed: _locating ? null : _locateAddress,
                        icon: Icon(
                          _locating ? Icons.location_searching : Icons.my_location,
                          color: _locating
                              ? AppColors.textSecondary
                              : AppColors.primary,
                        ),
                      ),
                    ),
                    validator: (value) {
                      if (value == null || value.trim().isEmpty) {
                        return '请填写作业地点，或点击定位自动获取';
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 6),
                  Row(
                    children: [
                      Icon(
                        _locateFailed
                            ? Icons.info_outline
                            : Icons.check_circle_outline,
                        size: 14,
                        color: _locateFailed
                            ? AppColors.accent
                            : AppColors.primary,
                      ),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          _locating
                              ? '正在定位，请稍候…'
                              : _locateFailed
                                  ? '定位失败，请手动填写作业地点'
                                  : '已自动定位，地点不准确可直接修改',
                          style: TextStyle(
                            fontSize: 12,
                            color: context.palette.textHint,
                          ),
                        ),
                      ),
                      TextButton(
                        onPressed: _locating ? null : _locateAddress,
                        style: TextButton.styleFrom(
                          padding: const EdgeInsets.symmetric(horizontal: 6),
                          minimumSize: const Size(0, 32),
                          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                        ),
                        child: const Text(
                          '重新定位',
                          style: TextStyle(fontSize: 13),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(height: 20),
            _sectionTitle('预约时间'),
            const SizedBox(height: 10),
            _card(
              child: Column(
                children: [
                  InkWell(
                    borderRadius: BorderRadius.circular(8),
                    onTap: _pickDate,
                    child: Padding(
                      padding: const EdgeInsets.symmetric(vertical: 6),
                      child: Row(
                        children: [
                          const Icon(
                            Icons.event_outlined,
                            size: 20,
                            color: AppColors.primary,
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Text(
                              '${_date.year}年${_date.month}月${_date.day}日',
                              style: TextStyle(
                                fontSize: 16,
                                color: context.palette.textPrimary,
                              ),
                            ),
                          ),
                          const Text(
                            '修改日期',
                            style: TextStyle(
                              fontSize: 14,
                              color: AppColors.primary,
                            ),
                          ),
                          Icon(
                            Icons.chevron_right,
                            size: 18,
                            color: context.palette.textHint,
                          ),
                        ],
                      ),
                    ),
                  ),
                  const Divider(height: 20),
                  Row(
                    children: [
                      Text(
                        '作业时段',
                        style: TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w600,
                          color: context.palette.textPrimary,
                        ),
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Wrap(
                          spacing: 8,
                          children: _periods.map(_periodChip).toList(),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(height: 20),
            _sectionTitle('联系方式'),
            const SizedBox(height: 10),
            _card(
              child: Column(
                children: [
                  TextFormField(
                    controller: _nameCtrl,
                    decoration: const InputDecoration(
                      labelText: '联系人',
                      hintText: '请填写称呼',
                    ),
                    validator: (value) {
                      if (value == null || value.trim().isEmpty) {
                        return '请填写联系人';
                      }
                      return null;
                    },
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: _phoneCtrl,
                    keyboardType: TextInputType.phone,
                    maxLength: 11,
                    inputFormatters: [
                      FilteringTextInputFormatter.digitsOnly,
                    ],
                    decoration: const InputDecoration(
                      labelText: '手机号',
                      hintText: '用于飞手联系你',
                      counterText: '',
                    ),
                    validator: (value) {
                      final text = value?.trim() ?? '';
                      if (!RegExp(r'^1\d{10}$').hasMatch(text)) {
                        return '请填写正确的 11 位手机号';
                      }
                      return null;
                    },
                  ),
                ],
              ),
            ),
            const SizedBox(height: 20),
            _sectionTitle('备注（选填）'),
            const SizedBox(height: 10),
            _card(
              child: TextFormField(
                controller: _noteCtrl,
                maxLines: 3,
                maxLength: 100,
                decoration: const InputDecoration(
                  hintText: '例如：地块在村东头，有电线杆，请注意飞行安全',
                  border: InputBorder.none,
                  counterText: '',
                ),
              ),
            ),
            const SizedBox(height: 24),
            SizedBox(
              height: 48,
              child: ElevatedButton(
                onPressed: _submit,
                child: Text(
                  widget.editing == null ? '提交预约' : '保存修改',
                  style: TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ),
            const SizedBox(height: 10),
            Text(
              '提交后飞手会电话与你确认作业时间与价格，请勿重复预约。',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 14, color: context.palette.textHint),
            ),
          ],
        ),
      ),
    );
  }

  Widget _banner() {
    return ElderCareBlock(
      readText: '无人机植保预约。专业飞手、上门作业、按亩计价。',
      child: Container(
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            colors: [AppColors.primary, AppColors.primaryLight],
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
          ),
          borderRadius: BorderRadius.circular(16),
        ),
        child: Row(
          children: [
            Container(
              width: 46,
              height: 46,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.2),
                borderRadius: BorderRadius.circular(12),
              ),
              child: const Icon(
                Icons.flight_takeoff,
                size: 26,
                color: Colors.white,
              ),
            ),
            const SizedBox(width: 14),
            const Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '无人机植保预约',
                    style: TextStyle(
                      fontSize: 19,
                      fontWeight: FontWeight.w600,
                      color: Colors.white,
                    ),
                  ),
                  SizedBox(height: 4),
                  Text(
                    '专业飞手 · 上门作业 · 按亩计价',
                    style: TextStyle(fontSize: 14, color: Colors.white70),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _sectionTitle(String title) {
    return Text(
      title,
      style: TextStyle(
        fontSize: 16,
        fontWeight: FontWeight.w600,
        color: context.palette.textPrimary,
      ),
    );
  }

  Widget _card({required Widget child}) {
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(padding: const EdgeInsets.all(16), child: child),
    );
  }

  Widget _pilotList() {
    final pilots = _pilotOptions;
    return Card(
      margin: EdgeInsets.zero,
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          // 排序：距离、单价各一个箭头，点击同一字段可切换升降序
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 2, 6, 2),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.end,
              children: [
                _sortButton(
                  label: '距离',
                  ascending: _distanceAscending,
                  onTap: () => _toggleSort('距离'),
                ),
                const SizedBox(width: 10),
                _sortButton(
                  label: '单价',
                  ascending: _priceAscending,
                  onTap: () => _toggleSort('单价'),
                ),
              ],
            ),
          ),
          for (var i = 0; i < pilots.length; i++) ...[
            const Divider(height: 1, indent: 58, endIndent: 14),
            _pilotRow(pilots[i]),
          ],
        ],
      ),
    );
  }

  /// 切换排序：点首次切换字段，再点同一字段则反转方向
  void _toggleSort(String label) {
    setState(() {
      if (label == '距离') {
        if (_sortField == '距离') {
          _distanceAscending = !_distanceAscending;
        } else {
          _sortField = '距离';
        }
      } else {
        if (_sortField == '单价') {
          _priceAscending = !_priceAscending;
        } else {
          _sortField = '单价';
        }
      }
    });
  }

  Widget _sortButton({
    required String label,
    required bool ascending,
    required VoidCallback onTap,
  }) {
    final active = _sortField == label;
    final color = active ? AppColors.primary : context.palette.textHint;
    return InkWell(
      key: ValueKey('sort-$label'),
      borderRadius: BorderRadius.circular(8),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 4),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              label,
              style: TextStyle(
                fontSize: 14,
                fontWeight: active ? FontWeight.w600 : FontWeight.w400,
                color: color,
              ),
            ),
            const SizedBox(width: 2),
            Icon(
              ascending ? Icons.arrow_upward : Icons.arrow_downward,
              size: 14,
              color: color,
            ),
          ],
        ),
      ),
    );
  }

  /// 选中飞手：同步带上该飞手的按亩报价，预估费用按实际单价计算
  void _selectPilot(_PilotOption pilot) {
    setState(() {
      _pilot = pilot;
      _wantedPilotName = '';
      if (pilot.price > 0) {
        _priceCtrl.text = _trimZero(pilot.price);
      }
    });
  }

  Widget _pilotRow(_PilotOption pilot) {
    final selected = pilot.name == _pilot.name;
    final distance = pilot.distanceKm;
    final detail = pilot.isDispatch
        ? '平台按订单就近安排飞手 · 默认 ${pilot.price.toStringAsFixed(0)} 元/亩'
        : '${pilot.region.isEmpty ? '未填写服务区域' : pilot.region} · '
              '${distance == null ? '距离未知' : '距你 ${distance.toStringAsFixed(1)} km'} · '
              '${pilot.price.toStringAsFixed(0)} 元/亩';
    return ElderCareBlock(
      readText: '飞手${pilot.name}，$detail',
      child: Material(
        color: selected
            ? AppColors.primaryLight.withValues(alpha: 0.08)
            : Colors.transparent,
        child: InkWell(
          onTap: () => _selectPilot(pilot),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
            child: Row(
              children: [
                Container(
                  width: 36,
                  height: 36,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: AppColors.primaryLight.withValues(alpha: 0.16),
                    shape: BoxShape.circle,
                  ),
                  child: Icon(
                    pilot.isDispatch
                        ? Icons.support_agent
                        : Icons.person_outline,
                    size: 18,
                    color: AppColors.primary,
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Text(
                            pilot.name,
                            style: TextStyle(
                              fontSize: 16,
                              fontWeight: FontWeight.w600,
                              color: context.palette.textPrimary,
                            ),
                          ),
                          if (pilot.isDispatch) ...[
                            const SizedBox(width: 6),
                            Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 6,
                                vertical: 1,
                              ),
                              decoration: BoxDecoration(
                                color: AppColors.accent.withValues(alpha: 0.14),
                                borderRadius: BorderRadius.circular(4),
                              ),
                              child: const Text(
                                '推荐',
                                style: TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w600,
                                  color: AppColors.accent,
                                ),
                              ),
                            ),
                          ],
                        ],
                      ),
                      const SizedBox(height: 3),
                      Text(
                        detail,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 14,
                          color: context.palette.textHint,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                Icon(
                  selected
                      ? Icons.check_circle
                      : Icons.radio_button_unchecked,
                  size: 20,
                  color: selected ? AppColors.primary : context.palette.textHint,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _cropChip(String crop) {
    final selected = crop == _crop;
    return ChoiceChip(
      label: Text(crop),
      selected: selected,
      onSelected: (_) => setState(() => _crop = crop),
      labelStyle: TextStyle(
        fontSize: 15,
        color: selected ? AppColors.textOnPrimary : context.palette.textSecondary,
      ),
      selectedColor: AppColors.primary,
      backgroundColor: context.palette.surfaceVariant,
      side: BorderSide.none,
      showCheckmark: false,
    );
  }

  Widget _periodChip(String period) {
    final selected = period == _period;
    return ChoiceChip(
      label: Text(period),
      selected: selected,
      onSelected: (_) => setState(() => _period = period),
      labelStyle: TextStyle(
        fontSize: 15,
        color: selected ? AppColors.textOnPrimary : context.palette.textSecondary,
      ),
      selectedColor: AppColors.primary,
      backgroundColor: context.palette.surfaceVariant,
      side: BorderSide.none,
      showCheckmark: false,
    );
  }
}

/// 可预约的飞手选项：平台派单 + 服务器名册里的真实飞手
class _PilotOption {
  const _PilotOption({
    required this.name,
    required this.region,
    required this.price,
    this.droneModel = '',
    this.doneCount = 0,
    this.years = 0,
    this.distanceKm,
  });

  final String name;
  final String region;
  final double price;
  final String droneModel;
  final int doneCount;
  final int years;

  /// 距农户的距离（公里），双方任一方没有定位时为 null
  final double? distanceKm;

  /// 平台派单是没有具体账号的兜底选项
  bool get isDispatch => name == '平台派单';

  factory _PilotOption.fromSummary(
    PilotSummary pilot, {
    double? myLat,
    double? myLng,
  }) {
    final lat = pilot.lat;
    final lng = pilot.lng;
    final distance = (myLat == null || myLng == null || lat == null || lng == null)
        ? null
        : _distanceKm(myLat, myLng, lat, lng);
    return _PilotOption(
      name: pilot.nickname,
      region: pilot.region,
      price: pilot.pricePerMu,
      droneModel: pilot.droneModel,
      doneCount: pilot.doneCount,
      years: pilot.years,
      distanceKm: distance,
    );
  }

  /// 两点间球面距离（公里），haversine 公式
  static double _distanceKm(
    double lat1,
    double lng1,
    double lat2,
    double lng2,
  ) {
    const earthRadiusKm = 6371.0;
    double rad(double degree) => degree * pi / 180;
    final dLat = rad(lat2 - lat1);
    final dLng = rad(lng2 - lng1);
    final sinLat = sin(dLat / 2);
    final sinLng = sin(dLng / 2);
    final h =
        sinLat * sinLat +
        cos(rad(lat1)) * cos(rad(lat2)) * sinLng * sinLng;
    return earthRadiusKm * 2 * asin(h > 1 ? 1 : h);
  }
}
