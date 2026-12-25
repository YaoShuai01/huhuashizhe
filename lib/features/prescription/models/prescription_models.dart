import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/foundation.dart';

import '../../../data/local_database.dart';
import '../../../services/growth_record_store.dart';
import '../../../services/weather_service.dart';
import '../../cloud_farming/models/cloud_models.dart';
import '../../cloud_farming/services/cloud_engine.dart';
import '../../cloud_farming/services/cloud_farm_controller.dart';

/// 药剂条目（对应处方单“药剂处方”表）
class RxMedicine {
  final String name;
  final String ingredient;
  final String form; // 剂型：SC / WG / WP / ME / SL …
  final String regNo; // 农药登记证号
  final double dosePerMu;
  final String doseUnit; // g / ml
  final double total;
  final String totalUnit;
  final String note;

  const RxMedicine({
    required this.name,
    required this.ingredient,
    required this.form,
    required this.regNo,
    required this.dosePerMu,
    required this.doseUnit,
    required this.total,
    required this.totalUnit,
    required this.note,
  });

  Map<String, dynamic> toJson() => {
        'n': name,
        'i': ingredient,
        'f': form,
        'r': regNo,
        'd': dosePerMu,
        'du': doseUnit,
        't': total,
        'tu': totalUnit,
        'note': note,
      };

  factory RxMedicine.fromJson(Map<String, dynamic> json) => RxMedicine(
        name: '${json['n'] ?? ''}',
        ingredient: '${json['i'] ?? ''}',
        form: '${json['f'] ?? ''}',
        regNo: '${json['r'] ?? '—'}',
        dosePerMu: (json['d'] as num?)?.toDouble() ?? 0,
        doseUnit: '${json['du'] ?? 'ml'}',
        total: (json['t'] as num?)?.toDouble() ?? 0,
        totalUnit: '${json['tu'] ?? 'ml'}',
        note: '${json['note'] ?? ''}',
      );
}

/// 植保无人机作业处方单
class PrescriptionData {
  final String id; // 处方编号 YDS-RX-YYYYMMDD-XXX
  final String taskNo; // 作业编号 MYYYYMMDD-XXX
  final DateTime createdAt;
  final String sender; // 开具人 / 分享人
  final String contact; // 联系电话

  final String plotName;
  final String plotLocation;
  final String cropName;
  final String growthStage;
  final double area; // 亩
  final String areaNote;
  final String plantYear;

  final List<String> targets; // 防治对象
  final List<RxMedicine> meds;
  final double sprayVolume; // 亩施液量 L/亩
  final double totalVolume; // 总药量 L
  final int plannedTimes;
  final int intervalDays;
  final double singleVolume;
  final String mixWindow;

  final double flightHeight;
  final double flightSpeed;
  final double sprayWidth;
  final int waypoints;
  final int estimatedMinutes;
  final String routeMode;
  final String windCorrection;

  final double temp;
  final int humidity;
  final double windSpeed;
  final String windDir;
  final int rainProb;
  final String flyVerdict;

  final String weatherZone;
  final String climateDesc;
  final List<String> safetyNotes;
  final List<String> additionalNotes;

  /// 关联的病虫害记录（仅本机保存时使用，二维码中不传）
  final String? recordId;

  const PrescriptionData({
    required this.id,
    required this.taskNo,
    required this.createdAt,
    required this.sender,
    required this.contact,
    required this.plotName,
    required this.plotLocation,
    required this.cropName,
    required this.growthStage,
    required this.area,
    required this.areaNote,
    required this.plantYear,
    required this.targets,
    required this.meds,
    required this.sprayVolume,
    required this.totalVolume,
    required this.plannedTimes,
    required this.intervalDays,
    required this.singleVolume,
    required this.mixWindow,
    required this.flightHeight,
    required this.flightSpeed,
    required this.sprayWidth,
    required this.waypoints,
    required this.estimatedMinutes,
    required this.routeMode,
    required this.windCorrection,
    required this.temp,
    required this.humidity,
    required this.windSpeed,
    required this.windDir,
    required this.rainProb,
    required this.flyVerdict,
    required this.weatherZone,
    required this.climateDesc,
    required this.safetyNotes,
    required this.additionalNotes,
    this.recordId,
  });

  String get dateText =>
      '${createdAt.year}-${_two(createdAt.month)}-${_two(createdAt.day)}';

  String get dateTimeText =>
      '$dateText ${_two(createdAt.hour)}:${_two(createdAt.minute)}';

  /// 二维码载荷：只保留渲染处方单所需字段（短键以控制二维码体积）
  Map<String, dynamic> toQrJson() => {
        'v': 1,
        'id': id,
        'ts': createdAt.millisecondsSinceEpoch,
        'from': sender,
        'ct': contact,
        'plot': plotName,
        'loc': plotLocation,
        'crop': cropName,
        'stage': growthStage,
        'area': area,
        'tg': targets,
        // 二维码只写药剂名称，含量/剂型/登记证号/用量扫码端按本地规则库还原
        'med': meds.map((m) => m.name).toList(),
        'sv': sprayVolume,
        'fh': flightHeight,
        'fs': flightSpeed,
        'fw': sprayWidth,
        'temp': temp,
        'hum': humidity,
        'wind': windSpeed,
        'wd': windDir,
        'rain': rainProb,
        'verdict': flyVerdict,
        'zone': weatherZone,
      };

  /// 二维码载荷：紧凑二进制编码 + base64（比 JSON 体积小 60% 以上）
  ///
  /// 文本字段在写入前截断，把载荷压在 version 9/10（≤271 字节）以内，
  /// 避免地址过长把二维码顶到更高版本、模块变密而扫不出来。
  String toQrPayload() {
    final w = _RxBinWriter();
    w.u8(2);
    w.str(id);
    w.u32(createdAt.millisecondsSinceEpoch ~/ 1000);
    w.str(_clip(sender, 12));
    w.str(_clip(contact, 16));
    w.str(_clip(plotName, 20));
    w.str(_clip(plotLocation, 24));

    // 作物与生育期用本地索引表示
    var cropId = '';
    for (final id in CloudSeed.cropIds) {
      if (CloudSeed.crops[id]?.name == cropName) {
        cropId = id;
        break;
      }
    }
    w.u8(cropId.isEmpty ? 255 : CloudSeed.cropIds.indexOf(cropId));
    if (cropId.isEmpty) {
      w.str(cropName);
    } else {
      w.u8(_stageIndexOf(cropId));
    }
    if (cropId.isEmpty || _stageIndexOf(cropId) == 255) {
      w.str(growthStage);
    }

    w.u16((area * 10).round().clamp(0, 65535));
    w.u8(targets.length.clamp(0, 255));
    for (final t in targets) {
      w.str(t);
    }
    w.u8(meds.length.clamp(0, 255));
    for (final m in meds) {
      final idx = RxRecipeBook.indexOf(m.name);
      w.u8(idx);
      // 规则库里没有的药剂：索引 255 + 名称，扫码端不会静默丢掉这一行
      if (idx == 255) w.str(_clip(m.name, 60));
    }
    w.u8((sprayVolume * 10).round().clamp(0, 255));
    w.u8((flightHeight * 10).round().clamp(0, 255));
    w.u8((flightSpeed * 10).round().clamp(0, 255));
    w.u8((sprayWidth * 10).round().clamp(0, 255));
    w.i16((temp * 10).round().clamp(-32768, 32767));
    w.u8(humidity.clamp(0, 255));
    w.u8((windSpeed * 10).round().clamp(0, 255));
    w.str(windDir);
    w.u8(rainProb.clamp(0, 255));
    final zoneIdx =
        CloudSeed.zones.indexWhere((z) => z.name == weatherZone);
    w.u8(zoneIdx < 0 ? 255 : zoneIdx);
    if (zoneIdx < 0) w.str(weatherZone);
    return 'RXB2:${base64UrlEncode(w.take()).replaceAll('=', '')}';
  }

  static String _clip(String s, int max) =>
      s.length <= max ? s : s.substring(0, max);

  int _stageIndexOf(String cropId) {
    final stages = CloudSeed.crops[cropId]?.stages ?? const [];
    final i = stages.indexWhere((s) => s.name == growthStage);
    return i < 0 ? 255 : i;
  }

  Map<String, dynamic> toStorageJson() => {
        ...toQrJson(),
        'rid': recordId,
      };

  factory PrescriptionData.fromJson(Map<String, dynamic> json) {
    final rawMeds = (json['med'] as List?) ?? const [];
    final area = (json['area'] as num?)?.toDouble() ?? 0;
    final targets = List<String>.from(json['tg'] ?? const []);
    final interval = targets.any((t) => t.contains('霜霉')) ? 14 : 7;
    const times = 2;
    final sprayVolume = (json['sv'] as num?)?.toDouble() ?? 1.8;
    final totalVolume = sprayVolume * area;
    final flightSpeed = (json['fs'] as num?)?.toDouble() ?? 5.0;
    final sprayWidth = (json['fw'] as num?)?.toDouble() ?? 3.2;
    final wind = (json['wind'] as num?)?.toDouble() ?? 0;
    final temp = (json['temp'] as num?)?.toDouble() ?? 0;
    final rainProb = (json['rain'] as num?)?.toInt() ?? 0;
    final zone = '${json['zone'] ?? ''}';
    final id = '${json['id'] ?? ''}';
    final legacySafety = List<String>.from(json['safety'] ?? const []);
    final legacyNotes = List<String>.from(json['notes'] ?? const []);

    final meds = <RxMedicine>[];
    for (final raw in rawMeds) {
      if (raw is String) {
        final med = RxRecipeBook.byName(raw, area);
        if (med != null) meds.add(med);
      } else if (raw is Map) {
        meds.add(RxMedicine.fromJson(Map<String, dynamic>.from(raw)));
      }
    }

    return PrescriptionData(
      id: id,
      taskNo: '${json['task'] ?? _taskFromId(id)}',
      createdAt: DateTime.fromMillisecondsSinceEpoch(
          (json['ts'] as num?)?.toInt() ?? DateTime.now().millisecondsSinceEpoch),
      sender: '${json['from'] ?? '本机农户'}',
      contact: '${json['ct'] ?? '—'}',
      plotName: '${json['plot'] ?? ''}',
      plotLocation: '${json['loc'] ?? ''}',
      cropName: '${json['crop'] ?? '白菜'}',
      growthStage: '${json['stage'] ?? '生长中期'}',
      area: area,
      areaNote: '${json['an'] ?? (area > 0 ? '单地块作业' : '未关联田块')}',
      plantYear: '${json['yr'] ?? ''}',
      targets: targets,
      meds: meds,
      sprayVolume: sprayVolume,
      totalVolume: totalVolume,
      plannedTimes: (json['times'] as num?)?.toInt() ?? times,
      intervalDays: (json['int'] as num?)?.toInt() ?? interval,
      singleVolume: totalVolume / ((json['times'] as num?)?.toInt() ?? times),
      mixWindow: '${json['mix'] ?? '4 小时内'}',
      flightHeight: (json['fh'] as num?)?.toDouble() ?? 2.5,
      flightSpeed: flightSpeed,
      sprayWidth: sprayWidth,
      waypoints:
          (json['wp'] as num?)?.toInt() ?? math.max(4, (area * 1.2).round()),
      estimatedMinutes: (json['min'] as num?)?.toInt() ??
          ((area * 667) / (flightSpeed * sprayWidth * 60)).round() + 2,
      routeMode: '${json['route'] ?? '全自动航线'}',
      windCorrection:
          '${json['wc'] ?? (wind >= 2 ? '下风向 +0.3 m' : '0')}',
      temp: temp,
      humidity: (json['hum'] as num?)?.toInt() ?? 0,
      windSpeed: wind,
      windDir: '${json['wd'] ?? '—'}',
      rainProb: rainProb,
      flyVerdict: '${json['verdict'] ?? '需现场复核'}',
      weatherZone: zone,
      climateDesc: '${json['cl'] ?? PrescriptionBuilder.climateDescFor(zone)}',
      safetyNotes: legacySafety.isNotEmpty
          ? legacySafety
          : PrescriptionBuilder.safetyNotesFor(
              safeInterval: interval, temp: temp, rainProb: rainProb),
      additionalNotes: legacyNotes.isNotEmpty
          ? legacyNotes
          : PrescriptionBuilder.additionalNotesFor(
              safeInterval: interval, zoneName: zone),
      recordId: json['rid']?.toString(),
    );
  }

  static String _taskFromId(String id) {
    final m = RegExp(r'YDS-RX-(\d{8})-(\d+)').firstMatch(id);
    return m == null ? '' : 'M${m.group(1)}-${m.group(2)}';
  }

  /// 解析二维码文本；支持 RXB2 紧凑二进制、RXZ1 压缩 JSON 与明文 JSON
  static PrescriptionData? tryParse(String raw) {
    try {
      final text = raw.trim();
      if (text.startsWith('RXB2:')) {
        return _fromBinary(text.substring(5));
      }
      final decoded = text.startsWith('RXZ1:')
          ? utf8.decode(zlib.decode(base64Url.decode(text.substring(5))))
          : text;
      final map = jsonDecode(decoded);
      if (map is! Map) return null;
      final json = Map<String, dynamic>.from(map);
      if (json['v'] != 1 || (json['id']?.toString().isEmpty ?? true)) {
        return null;
      }
      return PrescriptionData.fromJson(json);
    } catch (e) {
      debugPrint('[Prescription] 二维码解析失败: $e');
      return null;
    }
  }

  static PrescriptionData? _fromBinary(String body) {
    final padded = body + '=' * ((4 - body.length % 4) % 4);
    final r = _RxBinReader(base64Url.decode(padded));
    if (r.u8() != 2) return null;
    final id = r.str();
    final ts = r.u32() * 1000;
    final sender = r.str();
    final contact = r.str();
    final plot = r.str();
    final loc = r.str();

    final cropIdx = r.u8();
    final cropId = cropIdx < CloudSeed.cropIds.length
        ? CloudSeed.cropIds[cropIdx]
        : '';
    final crop = cropId.isEmpty ? null : CloudSeed.crops[cropId];
    final cropName = crop?.name ?? r.str();
    final stageIdx = crop == null ? 255 : r.u8();
    final stages = crop?.stages ?? const [];
    final stageName = stageIdx < stages.length ? stages[stageIdx].name : r.str();

    final area = r.u16() / 10;
    final targetCount = r.u8();
    final targets = List.generate(targetCount, (_) => r.str());
    final medCount = r.u8();
    final meds = <RxMedicine>[];
    for (var i = 0; i < medCount; i++) {
      final idx = r.u8();
      if (idx == 255) {
        final name = r.str();
        if (name.isEmpty) continue;
        meds.add(RxRecipeBook.byName(name, area) ??
            RxMedicine(
              name: name,
              ingredient: '—',
              form: '—',
              regNo: '—',
              dosePerMu: 0,
              doseUnit: 'ml',
              total: 0,
              totalUnit: 'ml',
              note: '',
            ));
      } else {
        final med = RxRecipeBook.at(idx, area);
        if (med != null) meds.add(med);
      }
    }
    final sv = r.u8() / 10;
    final fh = r.u8() / 10;
    final fs = r.u8() / 10;
    final fw = r.u8() / 10;
    final temp = r.i16() / 10;
    final hum = r.u8();
    final wind = r.u8() / 10;
    final windDir = r.str();
    final rain = r.u8();
    final zoneIdx = r.u8();
    final zone = zoneIdx < CloudSeed.zones.length
        ? CloudSeed.zones[zoneIdx].name
        : r.str();

    final interval = targets.any((t) => t.contains('霜霉')) ? 14 : 7;
    final total = sv * area;
    return PrescriptionData(
      id: id,
      taskNo: _taskFromId(id),
      createdAt: DateTime.fromMillisecondsSinceEpoch(ts),
      sender: sender,
      contact: contact,
      plotName: plot,
      plotLocation: loc,
      cropName: cropName,
      growthStage: stageName,
      area: area,
      areaNote: area > 0 ? '单地块作业' : '未关联田块',
      plantYear: '',
      targets: targets,
      meds: meds,
      sprayVolume: sv,
      totalVolume: total,
      plannedTimes: 2,
      intervalDays: interval,
      singleVolume: total / 2,
      mixWindow: '4 小时内',
      flightHeight: fh,
      flightSpeed: fs,
      sprayWidth: fw,
      waypoints: math.max(4, (area * 1.2).round()),
      estimatedMinutes: ((area * 667) / (fs * fw * 60)).round() + 2,
      routeMode: '全自动航线',
      windCorrection: wind >= 2 ? '下风向 +0.3 m' : '0',
      temp: temp,
      humidity: hum,
      windSpeed: wind,
      windDir: windDir,
      rainProb: rain,
      flyVerdict: PrescriptionBuilder.flyVerdictFor(wind, temp, rain),
      weatherZone: zone,
      climateDesc: PrescriptionBuilder.climateDescFor(zone),
      safetyNotes: PrescriptionBuilder.safetyNotesFor(
          safeInterval: interval, temp: temp, rainProb: rain),
      additionalNotes: PrescriptionBuilder.additionalNotesFor(
          safeInterval: interval, zoneName: zone),
    );
  }

  static String _two(int v) => v.toString().padLeft(2, '0');
}

/// 紧凑二进制写入器（小端）
class _RxBinWriter {
  final BytesBuilder _b = BytesBuilder();

  void u8(int v) => _b.addByte(v & 0xFF);

  void u16(int v) {
    _b.addByte(v & 0xFF);
    _b.addByte((v >> 8) & 0xFF);
  }

  void i16(int v) => u16(v & 0xFFFF);

  void u32(int v) {
    _b.addByte(v & 0xFF);
    _b.addByte((v >> 8) & 0xFF);
    _b.addByte((v >> 16) & 0xFF);
    _b.addByte((v >> 24) & 0xFF);
  }

  void str(String s) {
    final bytes = utf8.encode(s);
    final n = math.min(bytes.length, 255);
    u8(n);
    _b.add(bytes.sublist(0, n));
  }

  Uint8List take() => _b.takeBytes();
}

class _RxBinReader {
  final Uint8List _data;
  int _pos = 0;

  _RxBinReader(this._data);

  int u8() => _pos < _data.length ? _data[_pos++] : 0;

  int u16() {
    final lo = u8();
    final hi = u8();
    return lo | (hi << 8);
  }

  int i16() {
    final v = u16();
    return v >= 0x8000 ? v - 0x10000 : v;
  }

  int u32() {
    final a = u8();
    final b = u8();
    final c = u8();
    final d = u8();
    return a | (b << 8) | (c << 16) | (d << 24);
  }

  String str() {
    final n = u8();
    if (_pos + n > _data.length) return '';
    final s = utf8.decode(_data.sublist(_pos, _pos + n), allowMalformed: true);
    _pos += n;
    return s;
  }
}

/// 单条药剂模板（亩用量固定，总量按面积计算）
class _MedSpec {
  final String name;
  final String ingredient;
  final String form;
  final String reg;
  final double dose;
  final String unit;
  final String note;

  const _MedSpec(this.name, this.ingredient, this.form, this.reg, this.dose,
      this.unit, this.note);
}

/// 药剂规则库：按模型类别给出飞防常用处方（登记证号与剂量为参考值）
class RxRecipeBook {
  static const _adjuvant = _MedSpec('飞防专用有机硅助剂', '聚醚改性硅氧烷', 'SL',
      '—', 10, 'ml', '抗飘移、促附着');
  static const _chlorantraniliprole = _MedSpec('200g/L 氯虫苯甲酰胺悬浮剂',
      '氯虫苯甲酰胺 200g/L', 'SC', 'PD20183512', 10, 'ml', '防治菜青虫，持效期长');
  static const _emamectin = _MedSpec('5% 甲氨基阿维菌素苯甲酸盐微乳剂', '甲维盐 5%',
      'ME', 'PD20096811', 10, 'ml', '复配增效，兼防小菜蛾');
  static const _azoxystrobin = _MedSpec('25% 嘧菌酯悬浮剂', '嘧菌酯 25%', 'SC',
      'PD20183512', 30, 'ml', '防治霜霉病，保护+治疗');
  static const _cymoxanil = _MedSpec('72% 霜脲·锰锌可湿性粉剂',
      '霜脲氰 8% + 代森锰锌 64%', 'WP', 'PD20096811', 100, 'g', '雨季前保护性喷施');
  static const _cyantraniliprole = _MedSpec('10% 溴氰虫酰胺悬浮剂', '溴氰虫酰胺 10%',
      'SC', 'PD20183512', 20, 'ml', '防治白菜螟，注意心叶着药');
  static const _emamectin15 = _MedSpec('5% 甲氨基阿维菌素苯甲酸盐微乳剂', '甲维盐 5%',
      'ME', 'PD20096811', 15, 'ml', '轮换用药，延缓抗性');
  static const _chlorothalonil = _MedSpec('75% 百菌清可湿性粉剂', '百菌清 75%', 'WP',
      'PD20096811', 100, 'g', '广谱保护性杀菌剂');

  static const List<_MedSpec> _all = [
    _chlorantraniliprole,
    _emamectin,
    _azoxystrobin,
    _cymoxanil,
    _cyantraniliprole,
    _emamectin15,
    _chlorothalonil,
    _adjuvant,
  ];

  static RxMedicine _toMedicine(_MedSpec spec, double area) => RxMedicine(
        name: spec.name,
        ingredient: spec.ingredient,
        form: spec.form,
        regNo: spec.reg,
        dosePerMu: spec.dose,
        doseUnit: spec.unit,
        total: spec.dose * area,
        totalUnit: spec.unit,
        note: spec.note,
      );

  /// 扫码端按药剂名称还原完整处方
  static RxMedicine? byName(String name, double area) {
    for (final spec in _all) {
      if (spec.name == name) return _toMedicine(spec, area);
    }
    return null;
  }

  static int indexOf(String name) {
    for (var i = 0; i < _all.length; i++) {
      if (_all[i].name == name) return i;
    }
    return 255;
  }

  static RxMedicine? at(int index, double area) =>
      index >= 0 && index < _all.length ? _toMedicine(_all[index], area) : null;

  /// [labelIndex] 白菜四分类：0 菜青虫 / 1 霜霉病 / 2 健康 / 3 螟危害
  static List<RxMedicine> medicinesFor(
      ProblemGroup group, double area, double sprayVolume) {
    final list = <RxMedicine>[];
    void add(_MedSpec spec) {
      if (list.any((m) => m.name == spec.name)) return;
      list.add(_toMedicine(spec, area));
    }

    final name = group.zhName;
    if (name.contains('菜青虫') || group.labelIndex == '0') {
      add(_chlorantraniliprole);
      add(_emamectin);
    } else if (name.contains('霜霉') || group.labelIndex == '1') {
      add(_azoxystrobin);
      add(_cymoxanil);
    } else if (name.contains('螟') || group.labelIndex == '3') {
      add(_cyantraniliprole);
      add(_emamectin15);
    } else if (!name.contains('健康')) {
      add(_chlorothalonil);
    }
    return list;
  }

  static RxMedicine adjuvant(double area) => _toMedicine(_adjuvant, area);
}

/// 根据病虫害记录 + 云种植田块 + 实时天气生成处方单
class PrescriptionBuilder {
  static PrescriptionData build({
    required GrowthRecord record,
    required CloudFarmController farm,
    required CloudPlot? plot,
    WeatherData? fallbackWeather,
  }) {
    final now = DateTime.now();
    final cloud = farm.state;
    final zone = CloudSeed.zoneFor(cloud.location);
    final climate = zone.climate;
    final weather = cloud.weather;

    final recordCrop = _cropNameFromRecord(record);
    // 防御性校验：传入田块的作物必须与记录作物一致，否则视为未关联田块
    if (plot != null) {
      final plotCrop =
          plot.cropId == null ? null : CloudSeed.crops[plot.cropId];
      if (recordCrop != '未识别作物' && plotCrop?.name != recordCrop) {
        plot = null;
      }
    }

    final growth = plot == null ? null : CloudEngine.growth(plot);
    final cropId = plot?.cropId;
    final crop = cropId == null ? null : CloudSeed.crops[cropId];

    final area = (plot?.area ?? 0).toDouble();
    final sprayVolume = _sprayVolumeFor(cropId);
    final plannedTimes = 2;
    final interval = _intervalFor(record);
    final totalVolume = sprayVolume * area;
    final singleVolume = totalVolume / plannedTimes;

    // 病虫害种类 → 药剂
    final problemGroups = record.problems
        .where((p) => !p.zhName.contains('健康'))
        .toList();
    final targets = problemGroups.isEmpty
        ? const ['未发现明显病虫害（预防性作业）']
        : problemGroups.map((p) => p.zhName).toList();

    final meds = <RxMedicine>[];
    for (final group in problemGroups) {
      meds.addAll(RxRecipeBook.medicinesFor(group, area, sprayVolume));
    }
    if (meds.isEmpty) {
      meds.addAll(RxRecipeBook.medicinesFor(
        ProblemGroup(
            labelIndex: '9', zhName: '预防性作业', desc: '本次未识别到病虫害'),
        area,
        sprayVolume,
      ));
    }
    meds.add(RxRecipeBook.adjuvant(area));

    final temp = weather?.temp ??
        fallbackWeather?.temperature ??
        20;
    final humidity = weather?.humidity ?? fallbackWeather?.humidity ?? 65;
    final wind = weather?.wind ?? fallbackWeather?.windSpeed ?? 2.0;
    final weatherWindDir = weather?.windDir;
    final windDir = (weatherWindDir != null && weatherWindDir.trim().isNotEmpty)
        ? weatherWindDir
        : (fallbackWeather == null
            ? '微风'
            : _windDirText(fallbackWeather.windDirection));
    final rainProb = weather?.rainProb ?? 0;
    final windSpeed = wind;

    final flightHeight = _flightHeightFor(cropId);
    final flightSpeed = wind > 3 ? 4.0 : 5.0;
    final sprayWidth = 3.2;
    final estimatedMinutes =
        ((area * 667) / (flightSpeed * sprayWidth * 60)).round() + 2;
    final waypoints = math.max(4, (area * 1.2).round());
    final safeInterval = math.max(interval, 7);

    final flyVerdict = _flyVerdict(wind, temp, rainProb);

    final safety = safetyNotesFor(
      safeInterval: safeInterval,
      temp: temp.toDouble(),
      rainProb: rainProb.toInt(),
    );
    final notes = additionalNotesFor(
      safeInterval: safeInterval,
      zoneName: zone.name,
    );

    final seq = (now.millisecondsSinceEpoch % 900) + 100;
    final date = _ymd(now);
    final id = 'YDS-RX-$date-$seq';
    final taskNo = 'M$date-$seq';

    return PrescriptionData(
      id: id,
      taskNo: taskNo,
      createdAt: now,
      sender: LocalDatabase().get('user_nickname')?.trim().isNotEmpty == true
          ? LocalDatabase().get('user_nickname')!.trim()
          : '本机农户',
      contact: LocalDatabase().get('user_phone') ?? '—',
      plotName: plot?.name ?? '',
      // 无匹配田块时不显示任何田块位置信息
      plotLocation: plot == null
          ? ''
          : (record.locationName.isNotEmpty
                  ? record.locationName
                  : cloud.location.name)
              .trim(),
      cropName: crop?.name ?? recordCrop,
      growthStage: growth?.stage.name ?? '未识别生育期',
      area: area,
      areaNote: plot == null
          ? '未关联田块'
          : (plot.polygon.isNotEmpty ? '单地块作业' : '按记录面积估算'),
      plantYear: plot == null ? '' : '${plot.plantedAt?.year ?? now.year} 年',
      targets: targets,
      meds: meds,
      sprayVolume: sprayVolume,
      totalVolume: totalVolume,
      plannedTimes: plannedTimes,
      intervalDays: safeInterval,
      singleVolume: singleVolume,
      mixWindow: '4 小时内',
      flightHeight: flightHeight,
      flightSpeed: flightSpeed,
      sprayWidth: sprayWidth,
      waypoints: waypoints,
      estimatedMinutes: estimatedMinutes,
      routeMode: '全自动航线',
      windCorrection: wind >= 2 ? '下风向 +0.3 m' : '0',
      temp: temp.toDouble(),
      humidity: humidity.toInt(),
      windSpeed: windSpeed,
      windDir: windDir,
      rainProb: rainProb.toInt(),
      flyVerdict: flyVerdict,
      weatherZone: zone.name,
      climateDesc:
          '${climate.zone} · ${climate.pattern}；年均温 ${climate.annualTemp}℃，年降水 ${climate.rainfall} mm，无霜期 ${climate.freezefreeText}',
      safetyNotes: safety,
      additionalNotes: notes,
      recordId: record.id,
    );
  }

  static String _ymd(DateTime d) =>
      '${d.year}${d.month.toString().padLeft(2, '0')}${d.day.toString().padLeft(2, '0')}';

  /// 安全作业须知（二维码不携带，扫码端按参数重新生成）
  static List<String> safetyNotesFor({
    required int safeInterval,
    required double temp,
    required int rainProb,
  }) {
    final safety = <String>[
      '风速持续大于 3 m/s，或降水、露水未干时禁止起飞作业。',
      '地块周边 50 m 内如有蜂场、鱼塘、水源地，须提前告知并留出隔离带。',
      '施药后 24 小时内在田块边界设置警示标识，禁止人畜进入。',
      '作业前检查喷头雾化、管路密封与空载试喷，确认流量与雾化正常。',
      '操作人员佩戴防护用品，作业结束后及时清洗，空药瓶集中回收。',
      '安全间隔期 $safeInterval 天，采收前须严格执行；本处方仅限本次作业，改期或换药需重新开具。',
    ];
    if (temp > 30) {
      safety.add('气温偏高，建议 09:00 前或 16:00 后作业，避免药液蒸发与药害。');
    }
    if (rainProb >= 60) {
      safety.add('未来 24 小时降雨概率 $rainProb%，建议推迟施药；施药后 4 小时内遇雨需补喷。');
    }
    return safety;
  }

  /// 补充说明（二维码不携带，扫码端按参数重新生成）
  static List<String> additionalNotesFor({
    required int safeInterval,
    required String zoneName,
  }) {
    final notes = <String>[
      '安全间隔期：采收前 $safeInterval 天停止使用本处方药剂，施药后 24 小时内禁止人畜进入地块。',
      '配药顺序：先加水至药箱 1/2，加入助剂，再加入主药剂，边加边搅拌；现混现用不超过 4 小时。',
      '建议与不同作用机理药剂轮换使用，避免抗性；雨季可加施保护性杀菌剂。',
      '作业后 6 小时内遇中雨以上降雨，雨停后按 70% 用量补喷一次。',
      '药剂登记证号与亩用量为参考值，购药时请以农药标签登记的作物与剂量为准。',
    ];
    final desc = climateDescFor(zoneName);
    if (desc.isNotEmpty) notes.add('当前属$zoneName，$desc');
    return notes;
  }

  /// 由气候区名称还原气候说明
  static String climateDescFor(String zoneName) {
    for (final zone in CloudSeed.zones) {
      if (zone.name == zoneName) {
        final c = zone.climate;
        return '${c.zone} · ${c.pattern}；年均温 ${c.annualTemp}℃，年降水 ${c.rainfall} mm，无霜期 ${c.frostFree} 天';
      }
    }
    return '';
  }

  /// 记录本身不带作物字段，按识别病名推断（当前模型为白菜四分类）
  static String _cropNameFromRecord(GrowthRecord record) {
    final text = record.problems.map((p) => p.zhName).join();
    if (text.contains('白菜')) return '白菜';
    return '未识别作物';
  }

  static String _windDirText(double degrees) {
    const dirs = ['北风', '东北风', '东风', '东南风', '南风', '西南风', '西风', '西北风'];
    final idx = ((degrees % 360) / 45).round() % 8;
    return dirs[idx];
  }

  static double _sprayVolumeFor(String? cropId) {
    switch (cropId) {
      case 'pakchoi':
        return 2.0;
      case 'rice':
      case 'wheat':
        return 1.5;
      case 'corn':
        return 2.2;
      case 'cotton':
      case 'rapeseed':
        return 2.0;
      default:
        return 1.8;
    }
  }

  static double _flightHeightFor(String? cropId) {
    switch (cropId) {
      case 'pakchoi':
        return 2.0;
      case 'rice':
        return 2.2;
      case 'corn':
        return 3.0;
      case 'cotton':
        return 2.8;
      default:
        return 2.5;
    }
  }

  static int _intervalFor(GrowthRecord record) {
    final text = record.problems.map((p) => p.zhName).join();
    if (text.contains('霜霉')) return 14;
    if (text.contains('菜青虫') || text.contains('螟')) return 7;
    return 7;
  }

  static String _flyVerdict(double wind, double temp, int rainProb) {
    if (wind > 3) return '不宜作业（风速 ${wind.toStringAsFixed(1)} m/s > 3 m/s）';
    if (rainProb >= 60) return '不宜作业（降雨概率 $rainProb%）';
    if (temp > 32) return '不宜作业（气温 ${temp.toStringAsFixed(0)}℃ 偏高）';
    if (temp < 5) return '不宜作业（气温 ${temp.toStringAsFixed(0)}℃ 偏低）';
    return '适宜作业（风速 ≤ 3 m/s）';
  }

  /// 扫码端按风速/气温/降雨还原适飞判定
  static String flyVerdictFor(double wind, double temp, int rainProb) =>
      _flyVerdict(wind, temp, rainProb);
}

/// 气候区无霜期文案（CloudClimate.frostFree 为天数）
extension on CloudClimate {
  String get freezefreeText => '$frostFree 天';
}
