import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/theme/app_theme.dart';
import '../../auth/data/auth_session.dart';
import '../data/booking_api.dart';
import '../data/pilot_roster.dart';

/// 飞手资料填写页：保存后农户下单时就能选到你
class PilotProfilePage extends StatefulWidget {
  const PilotProfilePage({super.key});

  @override
  State<PilotProfilePage> createState() => _PilotProfilePageState();
}

class _PilotProfilePageState extends State<PilotProfilePage> {
  final _formKey = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _phone = TextEditingController();
  final _region = TextEditingController();
  final _droneModel = TextEditingController();
  final _price = TextEditingController();
  final _years = TextEditingController();

  bool _saving = false;

  PilotRosterStore get _store => PilotRosterStore.instance;

  @override
  void initState() {
    super.initState();
    _fill(_store.myProfile);
    // 从服务器读回已保存的资料
    _store.loadMyProfile().then((_) {
      if (!mounted) return;
      _fill(_store.myProfile);
    });
  }

  /// 把资料回填到表单（只在输入框为空时覆盖，避免冲掉用户正在改的内容）
  void _fill(PilotProfile? profile) {
    if (profile == null) return;
    setState(() {
      if (_name.text.isEmpty) _name.text = profile.name;
      if (_phone.text.isEmpty) _phone.text = profile.phone;
      if (_region.text.isEmpty) _region.text = profile.region;
      if (_droneModel.text.isEmpty) _droneModel.text = profile.droneModel;
      if (_price.text.isEmpty && profile.pricePerMu > 0) {
        _price.text = _trimZero(profile.pricePerMu);
      }
      if (_years.text.isEmpty && profile.years > 0) {
        _years.text = '${profile.years}';
      }
    });
  }

  static String _trimZero(double value) {
    final text = value.toStringAsFixed(2);
    if (text.endsWith('.00')) return text.substring(0, text.length - 3);
    if (text.endsWith('0')) return text.substring(0, text.length - 1);
    return text;
  }

  @override
  void dispose() {
    _name.dispose();
    _phone.dispose();
    _region.dispose();
    _droneModel.dispose();
    _price.dispose();
    _years.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    if (!AuthSession.instance.isLoggedIn) {
      _toast('请先登录后再保存飞手资料');
      return;
    }
    setState(() => _saving = true);
    // 带上当前定位，农户端才能按距离排序；取不到时保留上次坐标
    final location = await _store.currentLocation();
    final previous = _store.myProfile;
    final profile = PilotProfile(
      name: _name.text.trim(),
      phone: _phone.text.trim(),
      region: _region.text.trim(),
      droneModel: _droneModel.text.trim(),
      pricePerMu: double.parse(_price.text.trim()),
      years: int.parse(_years.text.trim()),
      lat: location?.lat ?? previous?.lat,
      lng: location?.lng ?? previous?.lng,
    );
    try {
      await _store.saveMyProfile(profile);
    } on BookingException catch (error) {
      if (!mounted) return;
      setState(() => _saving = false);
      _toast(error.message);
      return;
    }
    if (!mounted) return;
    setState(() => _saving = false);
    _toast('飞手资料已保存，农户下单时可以选择你');
    Navigator.of(context).pop();
  }

  void _toast(String text) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(text)));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('飞手资料')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
          children: [
            Text(
              '完善资料后可被更多农户找到',
              style: TextStyle(fontSize: 13, color: context.palette.textHint),
            ),
            const SizedBox(height: 16),
            _field(
              controller: _name,
              label: '姓名',
              hint: '请填写真实姓名',
              requiredMessage: '请填写姓名',
            ),
            const SizedBox(height: 14),
            _field(
              controller: _phone,
              label: '手机号',
              hint: '用于农户联系',
              keyboardType: TextInputType.phone,
              inputFormatters: [
                FilteringTextInputFormatter.digitsOnly,
                LengthLimitingTextInputFormatter(11),
              ],
              validator: (value) {
                final text = value?.trim() ?? '';
                if (text.isEmpty) return '请填写手机号';
                if (text.length != 11) return '手机号应为 11 位';
                return null;
              },
            ),
            const SizedBox(height: 14),
            _field(
              controller: _region,
              label: '服务区域',
              hint: '如：监利市新沟镇',
              requiredMessage: '请填写服务区域',
            ),
            const SizedBox(height: 14),
            _field(
              controller: _droneModel,
              label: '无人机机型（选填）',
              hint: '如：大疆 T50',
            ),
            const SizedBox(height: 14),
            _field(
              controller: _price,
              label: '每亩报价（元）',
              hint: '如：8',
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              inputFormatters: [
                FilteringTextInputFormatter.allow(RegExp(r'[0-9.]')),
              ],
              validator: (value) {
                final text = value?.trim() ?? '';
                if (text.isEmpty) return '请填写每亩报价';
                final price = double.tryParse(text);
                if (price == null || price <= 0) return '请输入正确的报价';
                return null;
              },
            ),
            const SizedBox(height: 14),
            _field(
              controller: _years,
              label: '从业年限',
              hint: '如：3',
              keyboardType: TextInputType.number,
              inputFormatters: [FilteringTextInputFormatter.digitsOnly],
              validator: (value) {
                final text = value?.trim() ?? '';
                if (text.isEmpty) return '请填写从业年限';
                if (int.tryParse(text) == null) return '请输入数字';
                return null;
              },
            ),
            const SizedBox(height: 28),
            SizedBox(
              height: 46,
              child: FilledButton(
                onPressed: _saving ? null : _submit,
                child: Text(_saving ? '保存中…' : '保存资料'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _field({
    required TextEditingController controller,
    required String label,
    String? hint,
    TextInputType? keyboardType,
    List<TextInputFormatter>? inputFormatters,
    String? requiredMessage,
    String? Function(String?)? validator,
  }) {
    return TextFormField(
      controller: controller,
      keyboardType: keyboardType,
      inputFormatters: inputFormatters,
      validator: validator ??
          (requiredMessage == null
              ? null
              : (value) =>
                  (value?.trim() ?? '').isEmpty ? requiredMessage : null),
      decoration: InputDecoration(
        labelText: label,
        hintText: hint,
      ),
    );
  }
}
