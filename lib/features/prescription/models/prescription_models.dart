import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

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
        'task': taskNo,
        'ts': createdAt.millisecondsSinceEpoch,
        'from': sender,
        'ct': contact,
        'plot': plotName,
        'loc': plotLocation,
        'crop': cropName,
        'stage': growthStage,
        'area': area,
        'an': areaNote,
        'yr': plantYear,
        'tg': targets,
        'med': meds.map((m) => m.toJson()).toList(),
        'sv': sprayVolume,
        'tv': totalVolume,
        'times': plannedTimes,
        'int': intervalDays,
        'single': singleVolume,
        'mix': mixWindow,
        'fh': flightHeight,
        'fs': flightSpeed,
        'fw': sprayWidth,
        'wp': waypoints,
        'min': estimatedMinutes,
        'route': routeMode,
        'wc': windCorrection,
        'temp': temp,
        'hum': humidity,
        'wind': windSpeed,
        'wd': windDir,
        'rain': rainProb,
        'verdict': flyVerdict,
        'zone': weatherZone,
      };

  /// 二维码载荷：JSON 经 zlib 压缩 + base64，控制二维码体积
  String toQrPayload() {
    final raw = utf8.encode(jsonEncode(toQrJson()));
    final compressed = zlib.encode(raw);
    return 'RXZ1:${base64UrlEncode(compressed)}';
  }

  Map<String, dynamic> toStorageJson() => {
        ...toQrJson(),
        'rid': recordId,
      };

  factory PrescriptionData.fromJson(Map<String, dynamic> json) {
    final rawMeds = (json['med'] as List?) ?? const [];
    final area = (json['area'] as num?)?.toDouble() ?? 0;
    final interval = (json['int'] as num?)?.toInt() ?? 7;
    final temp = (json['temp'] as num?)?.toDouble() ?? 0;
    final rainProb = (json['rain'] as num?)?.toInt() ?? 0;
    final zone = '${json['zone'] ?? ''}';
    final legacySafety = List<String>.from(json['safety'] ?? const []);
    final legacyNotes = List<String>.from(json['notes'] ?? const []);
    return PrescriptionData(
      id: '${json['id'] ?? ''}',
      taskNo: '${json['task'] ?? ''}',
      createdAt: DateTime.fromMillisecondsSinceEpoch(
          (json['ts'] as num?)?.toInt() ?? DateTime.now().millisecondsSinceEpoch),
      sender: '${json['from'] ?? '本机农户'}',
      contact: '${json['ct'] ?? '—'}',
      plotName: '${json['plot'] ?? ''}',
      plotLocation: '${json['loc'] ?? ''}',
      cropName: '${json['crop'] ?? '白菜'}',
      growthStage: '${json['stage'] ?? '生长中期'}',
      area: area,
      areaNote: '${json['an'] ?? '单地块作业'}',
      plantYear: '${json['yr'] ?? ''}',
      targets: List<String>.from(json['tg'] ?? const []),
      meds: rawMeds
          .whereType<Map>()
          .map((e) => RxMedicine.fromJson(Map<String, dynamic>.from(e)))
          .toList(),
      sprayVolume: (json['sv'] as num?)?.toDouble() ?? 1.8,
      totalVolume: (json['tv'] as num?)?.toDouble() ?? 0,
      plannedTimes: (json['times'] as num?)?.toInt() ?? 2,
      intervalDays: interval,
      singleVolume: (json['single'] as num?)?.toDouble() ?? 0,
      mixWindow: '${json['mix'] ?? '4 小时内'}',
      flightHeight: (json['fh'] as num?)?.toDouble() ?? 2.5,
      flightSpeed: (json['fs'] as num?)?.toDouble() ?? 5.0,
      sprayWidth: (json['fw'] as num?)?.toDouble() ?? 3.2,
      waypoints: (json['wp'] as num?)?.toInt() ?? 0,
      estimatedMinutes: (json['min'] as num?)?.toInt() ?? 0,
      routeMode: '${json['route'] ?? '全自动航线'}',
      windCorrection: '${json['wc'] ?? '0'}',
      temp: temp,
      humidity: (json['hum'] as num?)?.toInt() ?? 0,
      windSpeed: (json['wind'] as num?)?.toDouble() ?? 0,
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

  /// 解析二维码文本；支持压缩载荷（RXZ1:）与早期明文 JSON
  static PrescriptionData? tryParse(String raw) {
    try {
      final text = raw.trim();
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

  static String _two(int v) => v.toString().padLeft(2, '0');
}

/// 药剂规则库：按模型类别给出飞防常用处方（登记证号与剂量为参考值）
class RxRecipeBook {
  /// [labelIndex] 白菜四分类：0 菜青虫 / 1 霜霉病 / 2 健康 / 3 螟危害
  static List<RxMedicine> medicinesFor(
      ProblemGroup group, double area, double sprayVolume) {
    final list = <RxMedicine>[];
    void add(String name, String ingredient, String form, String reg,
        double dose, String unit, String note) {
      if (list.any((m) => m.name == name)) return;
      final total = dose * area;
      list.add(RxMedicine(
        name: name,
        ingredient: ingredient,
        form: form,
        regNo: reg,
        dosePerMu: dose,
        doseUnit: unit,
        total: unit == 'g' ? total : total,
        totalUnit: unit == 'g' ? 'g' : 'ml',
        note: note,
      ));
    }

    final name = group.zhName;
    if (name.contains('菜青虫') || group.labelIndex == '0') {
      add('200g/L 氯虫苯甲酰胺悬浮剂', '氯虫苯甲酰胺 200g/L', 'SC', 'PD20183512',
          10, 'ml', '防治菜青虫，持效期长');
      add('5% 甲氨基阿维菌素苯甲酸盐微乳剂', '甲维盐 5%', 'ME', 'PD20096811', 10,
          'ml', '复配增效，兼防小菜蛾');
    } else if (name.contains('霜霉') || group.labelIndex == '1') {
      add('25% 嘧菌酯悬浮剂', '嘧菌酯 25%', 'SC', 'PD20183512', 30, 'ml',
          '防治霜霉病，保护+治疗');
      add('72% 霜脲·锰锌可湿性粉剂', '霜脲氰 8% + 代森锰锌 64%', 'WP', 'PD20096811',
          100, 'g', '雨季前保护性喷施');
    } else if (name.contains('螟') || group.labelIndex == '3') {
      add('10% 溴氰虫酰胺悬浮剂', '溴氰虫酰胺 10%', 'SC', 'PD20183512', 20, 'ml',
          '防治白菜螟，注意心叶着药');
      add('5% 甲氨基阿维菌素苯甲酸盐微乳剂', '甲维盐 5%', 'ME', 'PD20096811', 15,
          'ml', '轮换用药，延缓抗性');
    } else if (!name.contains('健康')) {
      // 未知病虫害：给出广谱保护性方案
      add('75% 百菌清可湿性粉剂', '百菌清 75%', 'WP', 'PD20096811', 100, 'g',
          '广谱保护性杀菌剂');
    }
    return list;
  }

  static RxMedicine adjuvant(double area) => RxMedicine(
        name: '飞防专用有机硅助剂',
        ingredient: '聚醚改性硅氧烷',
        form: 'SL',
        regNo: '—',
        dosePerMu: 10,
        doseUnit: 'ml',
        total: 10 * area,
        totalUnit: 'ml',
        note: '抗飘移、促附着',
      );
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
      plotLocation: (record.locationName.isNotEmpty
              ? record.locationName
              : cloud.location.name)
          .trim(),
      cropName: crop?.name ?? _cropNameFromRecord(record),
      growthStage: growth?.stage.name ?? '生长中期',
      area: area,
      areaNote: plot == null
          ? '未关联田块'
          : (plot.polygon.isNotEmpty ? '单地块作业' : '按记录面积估算'),
      plantYear: '${plot?.plantedAt?.year ?? now.year} 年',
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
}

/// 气候区无霜期文案（CloudClimate.frostFree 为天数）
extension on CloudClimate {
  String get freezefreeText => '$frostFree 天';
}
