import 'package:flutter/foundation.dart';
import 'package:permission_handler/permission_handler.dart';

import '../../../services/gps_location_service.dart';
import '../../auth/data/auth_session.dart';
import 'booking_api.dart';

/// 农户可选的飞手（来自服务器名册，新登记的飞手会自动出现）
class PilotSummary {
  const PilotSummary({
    required this.userId,
    required this.nickname,
    this.region = '',
    this.droneModel = '',
    this.pricePerMu = 0,
    this.years = 0,
    this.doneCount = 0,
    this.lat,
    this.lng,
  });

  final int userId;
  final String nickname;

  /// 服务区域，如「监利市新沟镇」
  final String region;
  final String droneModel;

  /// 按亩报价（元/亩）
  final double pricePerMu;
  final int years;

  /// 已接单数
  final int doneCount;

  /// 登记定位（可能为空，农户端按距离排序时用到）
  final double? lat;
  final double? lng;

  factory PilotSummary.fromJson(Map<String, dynamic> json) => PilotSummary(
    userId: (json['userId'] as num?)?.toInt() ?? 0,
    nickname: '${json['nickname'] ?? ''}',
    region: '${json['region'] ?? ''}',
    droneModel: '${json['droneModel'] ?? ''}',
    pricePerMu: (json['pricePerMu'] as num?)?.toDouble() ?? 0,
    years: (json['years'] as num?)?.toInt() ?? 0,
    doneCount: (json['doneCount'] as num?)?.toInt() ?? 0,
    lat: (json['lat'] as num?)?.toDouble(),
    lng: (json['lng'] as num?)?.toDouble(),
  );
}

/// 本人的飞手资料（真实姓名与电话只用于本人查看）
class PilotProfile {
  const PilotProfile({
    required this.name,
    required this.phone,
    required this.region,
    required this.droneModel,
    required this.pricePerMu,
    required this.years,
    this.lat,
    this.lng,
  });

  final String name;
  final String phone;
  final String region;
  final String droneModel;
  final double pricePerMu;
  final int years;

  /// 保存资料时的定位，用于农户端按距离排序
  final double? lat;
  final double? lng;

  Map<String, dynamic> toRequestJson() => {
    'realName': name,
    'phone': phone,
    'region': region,
    'droneModel': droneModel,
    'pricePerMu': pricePerMu,
    'years': years,
    if (lat != null && lng != null) 'lat': lat,
    if (lat != null && lng != null) 'lng': lng,
  };

  factory PilotProfile.fromJson(Map<String, dynamic> json) => PilotProfile(
    name: '${json['realName'] ?? ''}',
    phone: '${json['phone'] ?? ''}',
    region: '${json['region'] ?? ''}',
    droneModel: '${json['droneModel'] ?? ''}',
    pricePerMu: (json['pricePerMu'] as num?)?.toDouble() ?? 0,
    years: (json['years'] as num?)?.toInt() ?? 0,
    lat: (json['lat'] as num?)?.toDouble(),
    lng: (json['lng'] as num?)?.toDouble(),
  );
}

/// 飞手名册存储：农户端读列表，飞手端登记与维护自己的资料。
class PilotRosterStore extends ChangeNotifier {
  PilotRosterStore._();

  static final PilotRosterStore instance = PilotRosterStore._();

  /// 测试时置为 false，避免真实网络请求
  static bool remoteEnabled = true;

  BookingApi? _apiOverride;

  BookingApi get _api => _apiOverride ??= BookingApi();

  @visibleForTesting
  set api(BookingApi value) => _apiOverride = value;

  List<PilotSummary> _pilots = const <PilotSummary>[];
  PilotProfile? _myProfile;
  bool _loading = false;

  /// 已登记的飞手（新登记的会自动带上）
  List<PilotSummary> get pilots => _pilots;

  /// 本人的飞手资料，未填写时为 null
  PilotProfile? get myProfile => _myProfile;

  bool get loading => _loading;

  bool get _canUseRemote =>
      remoteEnabled && AuthSession.instance.user.value != null;

  /// 测试注入飞手列表
  @visibleForTesting
  void debugSetPilots(List<PilotSummary> pilots) {
    _pilots = pilots;
    notifyListeners();
  }

  /// 拉取飞手名册；未登录或失败时保留现有列表
  Future<void> refresh() async {
    if (!_canUseRemote) return;
    _loading = true;
    notifyListeners();
    try {
      _pilots = await _api.fetchPilots();
    } on BookingException {
      // 网络异常时保留上次结果，不打断下单
    } finally {
      _loading = false;
      notifyListeners();
    }
  }

  /// 登记为飞手：进入飞手工作台时调用，新注册的账号会立即出现在农户的飞手列表里。
  /// 同时上报当前定位，农户端才能按距离排序。
  Future<void> registerSelf() async {
    if (!_canUseRemote) return;
    final location = await currentLocation();
    try {
      await _api.registerAsPilot(lat: location?.lat, lng: location?.lng);
    } on BookingException {
      // 登记失败不阻塞接单
    }
  }

  /// 取当前定位（无权限或失败时返回 null，不影响主流程）
  Future<GpsLocation?> currentLocation() async {
    // 测试环境没有定位插件，直接返回空
    if (!remoteEnabled) return null;
    try {
      final permission = await Permission.locationWhenInUse.request();
      if (!permission.isGranted &&
          !permission.isLimited &&
          !permission.isProvisional) {
        return null;
      }
      return await GpsLocationService.getCurrentLocation();
    } catch (_) {
      return null;
    }
  }

  /// 读取本人的飞手资料
  Future<void> loadMyProfile() async {
    if (!_canUseRemote) return;
    try {
      _myProfile = await _api.fetchMyPilotProfile();
    } on BookingException {
      // 保留现有资料
    }
    notifyListeners();
  }

  /// 保存本人的飞手资料
  Future<void> saveMyProfile(PilotProfile profile) async {
    if (!_canUseRemote) {
      _myProfile = profile;
      notifyListeners();
      return;
    }
    _myProfile = await _api.savePilotProfile(profile);
    notifyListeners();
  }
}
