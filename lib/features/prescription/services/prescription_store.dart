import '../../../data/local_database.dart';
import '../models/prescription_models.dart';

/// 处方单本地存储：我生成的 + 别人分享给我的
class PrescriptionStore {
  PrescriptionStore._();

  static final PrescriptionStore instance = PrescriptionStore._();

  static const String mineKey = 'rx_mine_v1';
  static const String sharedKey = 'rx_shared_v1';

  final LocalDatabase _db = LocalDatabase();

  List<PrescriptionData> mine() => _db
      .getDataList(mineKey)
      .map((e) => PrescriptionData.fromJson(Map<String, dynamic>.from(e)))
      .toList();

  List<PrescriptionData> shared() => _db
      .getDataList(sharedKey)
      .map((e) => PrescriptionData.fromJson(Map<String, dynamic>.from(e)))
      .toList();

  PrescriptionData? mineForRecord(String recordId) {
    for (final item in mine()) {
      if (item.recordId == recordId) return item;
    }
    return null;
  }

  PrescriptionData? byId(String id) {
    for (final item in [...mine(), ...shared()]) {
      if (item.id == id) return item;
    }
    return null;
  }

  void saveMine(PrescriptionData data) {
    final list = _db.getDataList(mineKey);
    final json = data.toStorageJson();
    final index = list.indexWhere((e) => e['id'] == data.id);
    if (index >= 0) {
      json['createdAt'] = list[index]['createdAt'];
      list[index] = json;
    } else {
      list.insert(0, json);
    }
    _db.saveDataList(mineKey, list);
  }

  /// 添加别人分享的处方单，返回是否新增（重复扫码返回 false）
  bool addShared(PrescriptionData data) {
    final list = _db.getDataList(sharedKey);
    if (list.any((e) => e['id'] == data.id)) return false;
    list.insert(0, data.toStorageJson());
    _db.saveDataList(sharedKey, list);
    return true;
  }

  void removeShared(String id) {
    final list = _db.getDataList(sharedKey)
      ..removeWhere((e) => e['id'] == id);
    _db.saveDataList(sharedKey, list);
  }

  void removeMine(String id) {
    final list = _db.getDataList(mineKey)..removeWhere((e) => e['id'] == id);
    _db.saveDataList(mineKey, list);
  }
}
