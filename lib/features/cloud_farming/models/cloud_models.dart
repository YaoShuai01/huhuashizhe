import 'package:flutter/material.dart';

/// 云种植演示数据模型
/// 说明：气候、土壤、作物与阶段参数均为演示数据，后续可替换为真实数据源。

class CloudClimate {
  final double annualTemp;
  final int rainfall;
  final int frostFree;
  final int accumTemp;
  final String soil;
  final String pattern;
  final String zone;
  final String desc;

  const CloudClimate({
    required this.annualTemp,
    required this.rainfall,
    required this.frostFree,
    required this.accumTemp,
    required this.soil,
    required this.pattern,
    required this.zone,
    required this.desc,
  });
}

class CloudRegion {
  final String province;
  final String city;
  final String district;
  final String town;
  final String name;
  final String short;
  final double lat;
  final double lng;
  final double accuracy;
  final CloudClimate climate;

  const CloudRegion({
    required this.province,
    required this.city,
    required this.district,
    required this.town,
    required this.name,
    required this.short,
    required this.lat,
    required this.lng,
    required this.accuracy,
    required this.climate,
  });
}

/// 气候区：决定该地区推荐哪些作物、各作物适宜度与气候参考值
class ClimateZone {
  final String id;
  final String name;
  final List<String> provinces;
  final double latMin;
  final double latMax;
  final double lngMin;
  final double lngMax;
  final CloudClimate climate;
  /// 该区域主栽作物（对应“本地主栽”标签）
  final List<String> primary;
  /// 各作物在该区域的适宜度（0—100）
  final Map<String, int> scores;

  const ClimateZone({
    required this.id,
    required this.name,
    required this.provinces,
    required this.latMin,
    required this.latMax,
    required this.lngMin,
    required this.lngMax,
    required this.climate,
    required this.primary,
    required this.scores,
  });

  bool matchesName(String text) => provinces.any(text.contains);

  bool containsPoint(double lat, double lng) =>
      lat >= latMin && lat <= latMax && lng >= lngMin && lng <= lngMax;
}

class CloudWeatherDay {
  final String label;
  final String icon;
  final int hi;
  final int lo;
  final int rain;
  final double wind;

  const CloudWeatherDay({
    required this.label,
    required this.icon,
    required this.hi,
    required this.lo,
    required this.rain,
    required this.wind,
  });
}

class CloudWeather {
  final int temp;
  final int low;
  final String desc;
  final int humidity;
  final double wind;
  final String windDir;
  final int rainProb;
  final double pressure;
  final double visibility;
  final double soilTemp;
  final double rainLast3mm;
  final String sunrise;
  final String sunset;
  final List<CloudWeatherDay> forecast;

  const CloudWeather({
    required this.temp,
    required this.low,
    required this.desc,
    required this.humidity,
    required this.wind,
    required this.windDir,
    required this.rainProb,
    required this.pressure,
    required this.visibility,
    required this.soilTemp,
    required this.rainLast3mm,
    required this.sunrise,
    required this.sunset,
    required this.forecast,
  });
}

/// 真实预报日（中国天气网），最多保留 4 天用于云种植展示
class CloudForecastDay {
  final String label;
  final String date;
  final String desc;
  final int high;
  final int low;
  final int rain;
  final String icon;
  final String wind;

  const CloudForecastDay({
    required this.label,
    required this.date,
    required this.desc,
    required this.high,
    required this.low,
    required this.rain,
    this.icon = 'cloud',
    this.wind = '',
  });

  Map<String, dynamic> toJson() => {
        'label': label,
        'date': date,
        'desc': desc,
        'high': high,
        'low': low,
        'rain': rain,
        'icon': icon,
        'wind': wind,
      };

  factory CloudForecastDay.fromJson(Map<String, dynamic> json) =>
      CloudForecastDay(
        label: '${json['label'] ?? ''}',
        date: '${json['date'] ?? ''}',
        desc: '${json['desc'] ?? ''}',
        high: (json['high'] as num?)?.toInt() ?? 0,
        low: (json['low'] as num?)?.toInt() ?? 0,
        rain: (json['rain'] as num?)?.toInt() ?? 0,
        icon: '${json['icon'] ?? 'cloud'}',
        wind: '${json['wind'] ?? ''}',
      );
}

/// 中国天气网真实天气快照（实况 + 预报），持久化在 CloudState 中
class CloudWeatherSnapshot {
  final double temp;
  final int low;
  final String desc;
  final int humidity;
  final double wind;
  final String windDir;
  final int rainProb;
  final double? rainLast3mm;
  final List<CloudForecastDay> forecast;
  final DateTime? updatedAt;
  final String source;
  final bool offline;

  const CloudWeatherSnapshot({
    required this.temp,
    required this.low,
    required this.desc,
    required this.humidity,
    required this.wind,
    required this.windDir,
    required this.rainProb,
    this.rainLast3mm,
    this.forecast = const [],
    this.updatedAt,
    this.source = '中国天气网',
    this.offline = false,
  });

  int? forecastRainAt(int index) =>
      index >= 0 && index < forecast.length ? forecast[index].rain : null;

  CloudWeatherSnapshot copyWith({bool? offline}) => CloudWeatherSnapshot(
        temp: temp,
        low: low,
        desc: desc,
        humidity: humidity,
        wind: wind,
        windDir: windDir,
        rainProb: rainProb,
        rainLast3mm: rainLast3mm,
        forecast: forecast,
        updatedAt: updatedAt,
        source: source,
        offline: offline ?? this.offline,
      );

  Map<String, dynamic> toJson() => {
        'temp': temp,
        'low': low,
        'desc': desc,
        'humidity': humidity,
        'wind': wind,
        'windDir': windDir,
        'rainProb': rainProb,
        'rainLast3mm': rainLast3mm,
        'forecast': forecast.map((e) => e.toJson()).toList(),
        'updatedAt': updatedAt?.toIso8601String(),
        'source': source,
        'offline': offline,
      };

  factory CloudWeatherSnapshot.fromJson(Map<String, dynamic> json) {
    final rawForecast = (json['forecast'] as List?) ?? const [];
    return CloudWeatherSnapshot(
      temp: (json['temp'] as num?)?.toDouble() ?? 0,
      low: (json['low'] as num?)?.toInt() ?? 0,
      desc: '${json['desc'] ?? '未知'}',
      humidity: (json['humidity'] as num?)?.toInt() ?? 0,
      wind: (json['wind'] as num?)?.toDouble() ?? 0,
      windDir: '${json['windDir'] ?? '风向未知'}',
      rainProb: (json['rainProb'] as num?)?.toInt() ?? 0,
      rainLast3mm: (json['rainLast3mm'] as num?)?.toDouble(),
      forecast: rawForecast
          .whereType<Map>()
          .map((e) =>
              CloudForecastDay.fromJson(Map<String, dynamic>.from(e)))
          .toList(),
      updatedAt: DateTime.tryParse('${json['updatedAt']}'),
      source: '${json['source'] ?? '中国天气网'}',
      offline: json['offline'] == true,
    );
  }
}

class SoilInfo {
  final String key;
  final String name;
  final int base;
  final String desc;

  const SoilInfo(this.key, this.name, this.base, this.desc);
}

class IrrigationInfo {
  final String key;
  final String name;
  final int base;
  final String desc;

  const IrrigationInfo(this.key, this.name, this.base, this.desc);
}

class CropStage {
  final String name;
  final int s;
  final int e;
  final int sp;
  final int ep;
  final String tip;

  const CropStage({
    required this.name,
    required this.s,
    required this.e,
    required this.sp,
    required this.ep,
    required this.tip,
  });
}

class CropInfo {
  final String id;
  final String name;
  final String variety;
  final String season;
  final String sowWindow;
  final int cycle;
  final int density;
  final int yield;
  final String waterNeed;
  final int suitability;
  final String pattern;
  final String suitable;
  final String reason;
  final List<CropStage> stages;

  const CropInfo({
    required this.id,
    required this.name,
    required this.variety,
    required this.season,
    required this.sowWindow,
    required this.cycle,
    required this.density,
    required this.yield,
    required this.waterNeed,
    required this.suitability,
    required this.pattern,
    required this.suitable,
    required this.reason,
    required this.stages,
  });
}

class PlotLog {
  final DateTime t;
  final String type;
  final String title;
  final String desc;

  const PlotLog({
    required this.t,
    required this.type,
    required this.title,
    required this.desc,
  });

  Map<String, dynamic> toJson() => {
        't': t.toIso8601String(),
        'type': type,
        'title': title,
        'desc': desc,
      };

  factory PlotLog.fromJson(Map<String, dynamic> json) => PlotLog(
        t: DateTime.tryParse('${json['t']}') ?? DateTime.now(),
        type: '${json['type'] ?? 'note'}',
        title: '${json['title'] ?? ''}',
        desc: '${json['desc'] ?? ''}',
      );
}

class CloudPlot {
  final String id;
  String name;
  String? cropId;
  double area;
  DateTime? plantedAt;
  List<List<double>> polygon;
  String soil;
  String irrigation;
  String fertilizer;
  DateTime? lastWaterAt;
  DateTime? lastFertAt;
  DateTime? lastCalibratedAt;
  DateTime? lastPestAt;
  DateTime? lastSensedAt;
  String sync;
  String buildSource;
  List<PlotLog> logs;
  bool harvested;
  double pctOffset;
  /// 本机实景照片路径（拍照 / 相册选图后写入，旧数据为 null）
  String? photoPath;

  CloudPlot({
    required this.id,
    required this.name,
    required this.cropId,
    required this.area,
    required this.plantedAt,
    required this.polygon,
    required this.soil,
    required this.irrigation,
    required this.fertilizer,
    required this.lastWaterAt,
    required this.lastFertAt,
    required this.lastCalibratedAt,
    required this.lastPestAt,
    required this.lastSensedAt,
    this.sync = 'auto',
    required this.buildSource,
    required this.logs,
    this.harvested = false,
    this.pctOffset = 0,
    this.photoPath,
  });

  Map<String, dynamic> toJson() => {
        'id': id,
        'name': name,
        'cropId': cropId,
        'area': area,
        'plantedAt': plantedAt?.toIso8601String(),
        'polygon': polygon,
        'soil': soil,
        'irrigation': irrigation,
        'fertilizer': fertilizer,
        'lastWaterAt': lastWaterAt?.toIso8601String(),
        'lastFertAt': lastFertAt?.toIso8601String(),
        'lastCalibratedAt': lastCalibratedAt?.toIso8601String(),
        'lastPestAt': lastPestAt?.toIso8601String(),
        'lastSensedAt': lastSensedAt?.toIso8601String(),
        'sync': sync,
        'buildSource': buildSource,
        'logs': logs.map((e) => e.toJson()).toList(),
        'harvested': harvested,
        'pctOffset': pctOffset,
        'photoPath': photoPath,
      };

  factory CloudPlot.fromJson(Map<String, dynamic> json) {
    final rawPolygon = (json['polygon'] as List?) ?? const [];
    return CloudPlot(
      id: '${json['id']}',
      name: '${json['name'] ?? '田块'}',
      cropId: json['cropId'] as String?,
      area: (json['area'] as num?)?.toDouble() ?? 0,
      plantedAt: _date(json['plantedAt']),
      polygon: rawPolygon
          .map((e) => (e as List).map((v) => (v as num).toDouble()).toList())
          .toList(),
      soil: '${json['soil'] ?? 'loam'}',
      irrigation: '${json['irrigation'] ?? 'none'}',
      fertilizer: '${json['fertilizer'] ?? '未施肥'}',
      lastWaterAt: _date(json['lastWaterAt']),
      lastFertAt: _date(json['lastFertAt']),
      lastCalibratedAt: _date(json['lastCalibratedAt']),
      lastPestAt: _date(json['lastPestAt']),
      lastSensedAt: _date(json['lastSensedAt']),
      sync: '${json['sync'] ?? 'auto'}',
      buildSource: '${json['buildSource'] ?? 'GPS 圈地'}',
      logs: ((json['logs'] as List?) ?? const [])
          .map((e) => PlotLog.fromJson(Map<String, dynamic>.from(e as Map)))
          .toList(),
      harvested: json['harvested'] == true,
      pctOffset: (json['pctOffset'] as num?)?.toDouble() ?? 0,
      photoPath: json['photoPath'] is String
          ? (json['photoPath'] as String).trim()
          : null,
    );
  }

  static DateTime? _date(dynamic value) {
    if (value == null) return null;
    return DateTime.tryParse('$value');
  }
}

class CloudSettings {
  int moistureThreshold;
  int calibrateDays;
  int remindHour;
  bool autoSync;

  CloudSettings({
    this.moistureThreshold = 55,
    this.calibrateDays = 7,
    this.remindHour = 8,
    this.autoSync = true,
  });

  Map<String, dynamic> toJson() => {
        'moistureThreshold': moistureThreshold,
        'calibrateDays': calibrateDays,
        'remindHour': remindHour,
        'autoSync': autoSync,
      };

  factory CloudSettings.fromJson(Map<String, dynamic> json) => CloudSettings(
        moistureThreshold: (json['moistureThreshold'] as num?)?.toInt() ?? 55,
        calibrateDays: (json['calibrateDays'] as num?)?.toInt() ?? 7,
        remindHour: (json['remindHour'] as num?)?.toInt() ?? 8,
        autoSync: json['autoSync'] != false,
      );
}

class CloudChatMessage {
  final String role; // me / ai
  final String text;
  final DateTime t;

  const CloudChatMessage({required this.role, required this.text, required this.t});

  bool get isMe => role == 'me';

  Map<String, dynamic> toJson() => {
        'role': role,
        'text': text,
        't': t.toIso8601String(),
      };

  factory CloudChatMessage.fromJson(Map<String, dynamic> json) => CloudChatMessage(
        role: '${json['role'] ?? 'ai'}',
        text: '${json['text'] ?? ''}',
        t: DateTime.tryParse('${json['t']}') ?? DateTime.now(),
      );
}

/// 云种植位置（GPS / 手动 / 示例）
class CloudLocation {
  final double lat;
  final double lng;
  final String name;
  final double? accuracy;
  final String source; // gps / manual / seed
  final DateTime? updatedAt;

  const CloudLocation({
    required this.lat,
    required this.lng,
    this.name = '',
    this.accuracy,
    this.source = 'seed',
    this.updatedAt,
  });

  bool get isSeed => source == 'seed';

  bool get isManual => source == 'manual';

  bool get fromGps => source == 'gps';

  Map<String, dynamic> toJson() => {
        'lat': lat,
        'lng': lng,
        'name': name,
        'accuracy': accuracy,
        'source': source,
        'updatedAt': updatedAt?.toIso8601String(),
      };

  factory CloudLocation.fromJson(Map<String, dynamic> json) => CloudLocation(
        lat: (json['lat'] as num?)?.toDouble() ?? CloudSeed.region.lat,
        lng: (json['lng'] as num?)?.toDouble() ?? CloudSeed.region.lng,
        name: '${json['name'] ?? CloudSeed.region.short}',
        accuracy: (json['accuracy'] as num?)?.toDouble(),
        source: '${json['source'] ?? 'seed'}',
        updatedAt: DateTime.tryParse('${json['updatedAt']}'),
      );

  /// 无定位数据时的兜底：使用示例区域坐标（精度未知，UI 需标注示例位置）
  static CloudLocation seed() => CloudLocation(
        lat: CloudSeed.region.lat,
        lng: CloudSeed.region.lng,
        name: CloudSeed.region.short,
        accuracy: null,
        source: 'seed',
      );
}

class CloudState {
  int version;
  List<CloudPlot> plots;
  CloudSettings settings;
  Map<String, DateTime> snoozed;
  List<CloudChatMessage> chat;
  CloudLocation location;
  CloudWeatherSnapshot? weather;

  CloudState({
    this.version = 1,
    required this.plots,
    required this.settings,
    Map<String, DateTime>? snoozed,
    List<CloudChatMessage>? chat,
    CloudLocation? location,
    this.weather,
  })  : snoozed = snoozed ?? {},
        chat = chat ?? [],
        location = location ?? CloudLocation.seed();

  Map<String, dynamic> toJson() => {
        'version': version,
        'plots': plots.map((e) => e.toJson()).toList(),
        'settings': settings.toJson(),
        'snoozed': snoozed.map((k, v) => MapEntry(k, v.toIso8601String())),
        'chat': chat.map((e) => e.toJson()).toList(),
        'location': location.toJson(),
        'weather': weather?.toJson(),
      };

  factory CloudState.fromJson(Map<String, dynamic> json) {
    final rawPlots = (json['plots'] as List?) ?? const [];
    final rawSnoozed = (json['snoozed'] as Map?) ?? const {};
    final rawLocation = json['location'] as Map?;
    final rawWeather = json['weather'] as Map?;
    return CloudState(
      version: (json['version'] as num?)?.toInt() ?? 1,
      plots: rawPlots
          .map((e) => CloudPlot.fromJson(Map<String, dynamic>.from(e as Map)))
          .toList(),
      settings: CloudSettings.fromJson(
          Map<String, dynamic>.from((json['settings'] as Map?) ?? const {})),
      snoozed: rawSnoozed.map((k, v) => MapEntry(
            '$k',
            DateTime.tryParse('$v') ?? DateTime.now(),
          )),
      chat: ((json['chat'] as List?) ?? const [])
          .map((e) => CloudChatMessage.fromJson(Map<String, dynamic>.from(e as Map)))
          .toList(),
      location: rawLocation == null
          ? CloudLocation.seed()
          : CloudLocation.fromJson(Map<String, dynamic>.from(rawLocation)),
      weather: rawWeather == null
          ? null
          : CloudWeatherSnapshot.fromJson(
              Map<String, dynamic>.from(rawWeather)),
    );
  }
}

/// 演示静态数据（区域 / 天气 / 土壤 / 灌溉 / 作物 / 初始田块）
class CloudSeed {
  CloudSeed._();

  static const CloudRegion region = CloudRegion(
    province: '湖北省',
    city: '荆州市',
    district: '荆州区',
    town: '太湖港农场',
    name: '湖北省荆州市荆州区·太湖港农场',
    short: '荆州·太湖港',
    lat: 30.4072,
    lng: 112.1359,
    accuracy: 1.2,
    climate: CloudClimate(
      annualTemp: 16.8,
      rainfall: 1100,
      frostFree: 258,
      accumTemp: 5150,
      soil: '潮土 / 水稻土',
      pattern: '稻油轮作 · 一年两熟',
      zone: '北亚热带季风气候',
      desc: '四季分明，雨热同季，冬季温和，适合冬油菜安全越冬与中稻种植。',
    ),
  );

  /// 仅用于首次无网络时的占位展示，UI 必须明确标注“示例天气”，不得当作实测数据。
  static const CloudWeather weather = CloudWeather(
    temp: 26,
    low: 17,
    desc: '多云转晴',
    humidity: 72,
    wind: 2.6,
    windDir: '东南风',
    rainProb: 15,
    pressure: 1012,
    visibility: 12,
    soilTemp: 21.4,
    rainLast3mm: 6.5,
    sunrise: '06:42',
    sunset: '17:26',
    forecast: [
      CloudWeatherDay(label: '今天', icon: 'partly', hi: 26, lo: 17, rain: 15, wind: 2.6),
      CloudWeatherDay(label: '明天', icon: 'sun', hi: 27, lo: 18, rain: 5, wind: 2.1),
      CloudWeatherDay(label: '后天', icon: 'rain', hi: 22, lo: 16, rain: 65, wind: 3.4),
      CloudWeatherDay(label: '周五', icon: 'rain', hi: 20, lo: 15, rain: 80, wind: 4.0),
      CloudWeatherDay(label: '周六', icon: 'cloud', hi: 23, lo: 16, rain: 30, wind: 2.8),
      CloudWeatherDay(label: '周日', icon: 'partly', hi: 25, lo: 17, rain: 10, wind: 2.2),
      CloudWeatherDay(label: '周一', icon: 'sun', hi: 27, lo: 18, rain: 5, wind: 1.9),
    ],
  );

  static const Map<String, SoilInfo> soils = {
    'loam': SoilInfo('loam', '壤土', 62, '保水保肥均衡，适合油菜、蔬菜'),
    'clay': SoilInfo('clay', '黏土', 70, '保水强、透气差，注意防渍害'),
    'sandy': SoilInfo('sandy', '砂土', 46, '渗水快、保肥弱，需少量多次灌溉'),
    'paddy': SoilInfo('paddy', '水稻土', 74, '耕层深厚，稻油轮作区常见'),
  };

  static const Map<String, IrrigationInfo> irrigations = {
    'none': IrrigationInfo('none', '无灌溉', 0, '依赖自然降水'),
    'drip': IrrigationInfo('drip', '滴灌', 7, '节水，适合旱地经济作物'),
    'sprinkler': IrrigationInfo('sprinkler', '喷灌', 9, '均匀度高，可兼作降温'),
    'flood': IrrigationInfo('flood', '漫灌', 13, '水量大，注意排水防渍'),
    'rain': IrrigationInfo('rain', '人工降雨', 11, '集中补水，需关注天气窗口'),
  };

  static const List<String> cropIds = [
    'rapeseed',
    'rice',
    'wheat',
    'corn',
    'soybean',
    'pakchoi',
    'potato',
    'peanut',
    'cotton',
    'sorghum',
    'millet',
    'sugarcane',
    'highland_barley',
  ];

  /// 全国七大气候区：作物推荐、适宜度与气候参考值的依据
  static const List<ClimateZone> zones = [
    ClimateZone(
      id: 'northeast',
      name: '东北春麦区',
      provinces: ['黑龙江', '吉林', '辽宁'],
      latMin: 40,
      latMax: 54,
      lngMin: 115,
      lngMax: 135,
      climate: CloudClimate(
        annualTemp: 4.5,
        rainfall: 650,
        frostFree: 135,
        accumTemp: 2800,
        soil: '黑土',
        pattern: '一年一熟',
        zone: '中温带',
        desc: '无霜期短、热量一季有余两季不足，适合大豆、玉米、水稻与马铃薯。',
      ),
      primary: ['soybean', 'corn'],
      scores: {
        'rapeseed': 30, 'rice': 85, 'wheat': 55, 'corn': 92, 'soybean': 95,
        'pakchoi': 60, 'potato': 90, 'peanut': 20, 'cotton': 5, 'sorghum': 55,
        'millet': 45, 'sugarcane': 0, 'highland_barley': 10,
      },
    ),
    ClimateZone(
      id: 'north',
      name: '华北冬麦区',
      provinces: ['北京', '天津', '河北', '山东', '河南', '山西'],
      latMin: 32,
      latMax: 42,
      lngMin: 110,
      lngMax: 123,
      climate: CloudClimate(
        annualTemp: 12.5,
        rainfall: 620,
        frostFree: 200,
        accumTemp: 4200,
        soil: '潮土',
        pattern: '两年三熟·一年两熟',
        zone: '暖温带',
        desc: '冬小麦—夏玉米为主体，棉花、花生集中，灌溉依赖度高。',
      ),
      primary: ['wheat', 'corn'],
      scores: {
        'rapeseed': 45, 'rice': 40, 'wheat': 95, 'corn': 90, 'soybean': 70,
        'pakchoi': 78, 'potato': 70, 'peanut': 85, 'cotton': 88, 'sorghum': 70,
        'millet': 68, 'sugarcane': 0, 'highland_barley': 5,
      },
    ),
    ClimateZone(
      id: 'yangtze',
      name: '长江中下游',
      provinces: ['湖北', '湖南', '江西', '安徽', '江苏', '浙江', '上海'],
      latMin: 26,
      latMax: 34.5,
      lngMin: 103,
      lngMax: 123,
      climate: CloudClimate(
        annualTemp: 16.8,
        rainfall: 1100,
        frostFree: 258,
        accumTemp: 5150,
        soil: '水稻土 / 潮土',
        pattern: '稻油两熟·一年两熟',
        zone: '北亚热带',
        desc: '热量与降水充沛，稻油、稻麦轮作为主，春夏多雨需防渍害。',
      ),
      primary: ['rapeseed', 'rice'],
      scores: {
        'rapeseed': 95, 'rice': 93, 'wheat': 78, 'corn': 70, 'soybean': 72,
        'pakchoi': 88, 'potato': 68, 'peanut': 65, 'cotton': 80, 'sorghum': 35,
        'millet': 30, 'sugarcane': 15, 'highland_barley': 5,
      },
    ),
    ClimateZone(
      id: 'south',
      name: '华南双季稻区',
      provinces: ['广东', '广西', '海南', '福建', '台湾', '香港', '澳门'],
      latMin: 18,
      latMax: 26.5,
      lngMin: 105,
      lngMax: 122,
      climate: CloudClimate(
        annualTemp: 22.5,
        rainfall: 1600,
        frostFree: 340,
        accumTemp: 7000,
        soil: '红壤',
        pattern: '一年三熟',
        zone: '南亚热带',
        desc: '热量充足、雨热同期，双季稻与甘蔗为主，台风与暴雨风险高。',
      ),
      primary: ['rice', 'sugarcane'],
      scores: {
        'rapeseed': 35, 'rice': 95, 'wheat': 20, 'corn': 75, 'soybean': 55,
        'pakchoi': 85, 'potato': 50, 'peanut': 85, 'cotton': 30, 'sorghum': 25,
        'millet': 15, 'sugarcane': 92, 'highland_barley': 0,
      },
    ),
    ClimateZone(
      id: 'southwest',
      name: '西南山地',
      provinces: ['四川', '重庆', '贵州', '云南'],
      latMin: 21,
      latMax: 33,
      lngMin: 97,
      lngMax: 110,
      climate: CloudClimate(
        annualTemp: 17.5,
        rainfall: 1000,
        frostFree: 300,
        accumTemp: 5200,
        soil: '黄壤 / 紫色土',
        pattern: '一年两熟',
        zone: '中亚热带山地',
        desc: '垂直气候明显，玉米、马铃薯、水稻并存，坡耕地多、机械化难度大。',
      ),
      primary: ['corn', 'potato'],
      scores: {
        'rapeseed': 86, 'rice': 88, 'wheat': 58, 'corn': 90, 'soybean': 68,
        'pakchoi': 82, 'potato': 93, 'peanut': 58, 'cotton': 25, 'sorghum': 55,
        'millet': 40, 'sugarcane': 50, 'highland_barley': 25,
      },
    ),
    ClimateZone(
      id: 'northwest',
      name: '西北灌溉区',
      provinces: ['陕西', '甘肃', '宁夏', '新疆', '内蒙古'],
      latMin: 33,
      latMax: 49,
      lngMin: 73,
      lngMax: 115,
      climate: CloudClimate(
        annualTemp: 10.5,
        rainfall: 350,
        frostFree: 165,
        accumTemp: 3800,
        soil: '灰漠土 / 黄绵土',
        pattern: '一年一熟',
        zone: '温带大陆性',
        desc: '光照足、降水少，靠灌溉高产，棉花、小麦、玉米与马铃薯为主。',
      ),
      primary: ['wheat', 'cotton'],
      scores: {
        'rapeseed': 65, 'rice': 35, 'wheat': 90, 'corn': 86, 'soybean': 50,
        'pakchoi': 55, 'potato': 85, 'peanut': 45, 'cotton': 93, 'sorghum': 70,
        'millet': 78, 'sugarcane': 0, 'highland_barley': 20,
      },
    ),
    ClimateZone(
      id: 'qinghai_tibet',
      name: '青藏高原区',
      provinces: ['西藏', '青海'],
      latMin: 26,
      latMax: 40,
      lngMin: 78,
      lngMax: 103,
      climate: CloudClimate(
        annualTemp: 5.5,
        rainfall: 450,
        frostFree: 120,
        accumTemp: 1900,
        soil: '高山草甸土',
        pattern: '一年一熟',
        zone: '高原温带',
        desc: '海拔高、热量低，青稞与马铃薯为主，昼夜温差大、日照强。',
      ),
      primary: ['highland_barley', 'potato'],
      scores: {
        'rapeseed': 75, 'rice': 0, 'wheat': 62, 'corn': 15, 'soybean': 10,
        'pakchoi': 60, 'potato': 82, 'peanut': 0, 'cotton': 0, 'sorghum': 5,
        'millet': 15, 'sugarcane': 0, 'highland_barley': 92,
      },
    ),
  ];

  /// 依据定位名称（省/市）匹配气候区，匹配不到再按经纬度兜底
  static ClimateZone zoneFor(CloudLocation loc) {
    for (final z in zones) {
      if (z.matchesName(loc.name)) return z;
    }
    for (final z in zones) {
      if (z.containsPoint(loc.lat, loc.lng)) return z;
    }
    return zones.firstWhere((z) => z.id == 'yangtze');
  }

  static int scoreOf(String cropId, ClimateZone zone) =>
      zone.scores[cropId] ?? CloudSeed.crops[cropId]?.suitability ?? 60;

  static bool isPrimary(String cropId, ClimateZone zone) =>
      zone.primary.contains(cropId);

  static final Map<String, CropInfo> crops = {
    'rapeseed': const CropInfo(
      id: 'rapeseed',
      name: '油菜',
      variety: '中双11号',
      season: '秋播冬油菜',
      sowWindow: '9月下旬 — 10月中旬',
      cycle: 205,
      density: 24000,
      yield: 185,
      waterNeed: '中等',
      suitability: 96,
      pattern: '稻油轮作 · 一年两熟',
      suitable: '本地主栽',
      reason: '冬季温和可安全越冬，花期与本地春雨错峰，水稻土保水保肥。',
      stages: [
        CropStage(name: '播种', s: 0, e: 3, sp: 0, ep: 3, tip: '播种后保持土壤湿润，3—5 天吸胀萌动'),
        CropStage(name: '发芽', s: 3, e: 8, sp: 3, ep: 10, tip: '胚根突破种皮，墒情保持 60% 左右'),
        CropStage(name: '出苗', s: 8, e: 15, sp: 10, ep: 18, tip: '子叶展开，注意防治跳甲与蚜虫'),
        CropStage(name: '幼苗', s: 15, e: 62, sp: 18, ep: 38, tip: '间苗定苗，亩留苗 2—3 万株'),
        CropStage(name: '蕾薹', s: 62, e: 98, sp: 38, ep: 55, tip: '追施薹肥，亩施尿素 5—8kg'),
        CropStage(name: '开花', s: 98, e: 128, sp: 55, ep: 72, tip: '叶面喷硼防花而不实，重点防菌核病'),
        CropStage(name: '结荚', s: 128, e: 165, sp: 72, ep: 88, tip: '保持土壤湿润，防倒伏与蚜虫'),
        CropStage(name: '成熟', s: 165, e: 205, sp: 88, ep: 100, tip: '角果 70%—80% 变黄时适期收获'),
      ],
    ),
    'rice': const CropInfo(
      id: 'rice',
      name: '水稻',
      variety: '丰两优香1号',
      season: '一季中稻',
      sowWindow: '5月上旬 — 5月下旬',
      cycle: 140,
      density: 18000,
      yield: 620,
      waterNeed: '较高',
      suitability: 91,
      pattern: '稻油轮作 · 一年两熟',
      suitable: '本地主栽',
      reason: '雨热同季，水稻土保水保肥，中稻收获后可接茬冬油菜。',
      stages: [
        CropStage(name: '播种', s: 0, e: 3, sp: 0, ep: 3, tip: '晒种消毒，浅水湿润育秧'),
        CropStage(name: '发芽', s: 3, e: 8, sp: 3, ep: 10, tip: '保持秧板湿润，防止高温烧芽'),
        CropStage(name: '出苗', s: 8, e: 16, sp: 10, ep: 18, tip: '一叶一心，膜内温度不超过 35℃'),
        CropStage(name: '幼苗', s: 16, e: 40, sp: 18, ep: 32, tip: '三叶期追施断奶肥，防绵腐病'),
        CropStage(name: '分蘖', s: 40, e: 70, sp: 32, ep: 48, tip: '浅水促蘖，够苗及时晒田'),
        CropStage(name: '拔节', s: 70, e: 88, sp: 48, ep: 58, tip: '施穗肥，保持浅水层'),
        CropStage(name: '抽穗', s: 88, e: 102, sp: 58, ep: 68, tip: '破口期重点防稻曲病、螟虫'),
        CropStage(name: '灌浆', s: 102, e: 125, sp: 68, ep: 84, tip: '干湿交替，防早衰'),
        CropStage(name: '成熟', s: 125, e: 140, sp: 84, ep: 100, tip: '九成熟时收获，减少落粒'),
      ],
    ),
    'wheat': const CropInfo(
      id: 'wheat',
      name: '小麦',
      variety: '鄂麦596',
      season: '冬小麦',
      sowWindow: '10月中旬 — 11月上旬',
      cycle: 205,
      density: 22000,
      yield: 380,
      waterNeed: '中等',
      suitability: 88,
      pattern: '麦稻轮作 · 一年两熟',
      suitable: '适宜',
      reason: '越冬期温度适宜，春后降水匹配拔节与灌浆需求。',
      stages: [
        CropStage(name: '播种', s: 0, e: 3, sp: 0, ep: 3, tip: '精细整地，播深 3—5cm'),
        CropStage(name: '发芽', s: 3, e: 9, sp: 3, ep: 10, tip: '足墒播种，确保一播全苗'),
        CropStage(name: '出苗', s: 9, e: 18, sp: 10, ep: 18, tip: '查苗补种，防地下害虫'),
        CropStage(name: '分蘖', s: 18, e: 60, sp: 18, ep: 34, tip: '冬前促分蘖，旺长田块镇压'),
        CropStage(name: '拔节', s: 60, e: 95, sp: 34, ep: 50, tip: '追施拔节肥，防倒伏'),
        CropStage(name: '抽穗', s: 95, e: 120, sp: 50, ep: 62, tip: '扬花期防赤霉病'),
        CropStage(name: '开花', s: 120, e: 132, sp: 62, ep: 70, tip: '关注降水，抢晴喷药'),
        CropStage(name: '灌浆', s: 132, e: 175, sp: 70, ep: 88, tip: '叶面喷肥防早衰'),
        CropStage(name: '成熟', s: 175, e: 205, sp: 88, ep: 100, tip: '蜡熟末期及时收获'),
      ],
    ),
    'corn': const CropInfo(
      id: 'corn',
      name: '玉米',
      variety: '宜单629',
      season: '夏玉米',
      sowWindow: '6月上旬 — 6月下旬',
      cycle: 115,
      density: 3800,
      yield: 560,
      waterNeed: '较高',
      suitability: 79,
      pattern: '玉稻轮作 · 一年两熟',
      suitable: '可种',
      reason: '抽雄吐丝期与本地伏旱重叠，需配套灌溉，产量风险中等。',
      stages: [
        CropStage(name: '播种', s: 0, e: 3, sp: 0, ep: 3, tip: '抢墒播种，施足基肥'),
        CropStage(name: '发芽', s: 3, e: 8, sp: 3, ep: 10, tip: '土壤含水量保持 65% 左右'),
        CropStage(name: '出苗', s: 8, e: 15, sp: 10, ep: 18, tip: '三叶期间苗，防地老虎'),
        CropStage(name: '幼苗', s: 15, e: 35, sp: 18, ep: 32, tip: '蹲苗控旺，中耕除草'),
        CropStage(name: '拔节', s: 35, e: 60, sp: 32, ep: 46, tip: '大喇叭口期追施穗肥'),
        CropStage(name: '抽雄', s: 60, e: 72, sp: 46, ep: 58, tip: '需水临界期，干旱及时灌溉'),
        CropStage(name: '吐丝', s: 72, e: 82, sp: 58, ep: 68, tip: '人工辅助授粉，防花期高温'),
        CropStage(name: '灌浆', s: 82, e: 100, sp: 68, ep: 86, tip: '保绿叶防早衰，防玉米螟'),
        CropStage(name: '成熟', s: 100, e: 115, sp: 86, ep: 100, tip: '苞叶变黄后适期晚收'),
      ],
    ),
    'soybean': const CropInfo(
      id: 'soybean',
      name: '大豆',
      variety: '中豆41',
      season: '夏大豆',
      sowWindow: '6月上旬 — 6月中旬',
      cycle: 125,
      density: 15000,
      yield: 210,
      waterNeed: '中等',
      suitability: 82,
      pattern: '豆稻轮作 · 一年两熟',
      suitable: '适宜',
      reason: '生育期与本地光温匹配，注意花荚期排涝。',
      stages: [
        CropStage(name: '播种', s: 0, e: 3, sp: 0, ep: 3, tip: '接种根瘤菌，合理密植'),
        CropStage(name: '发芽', s: 3, e: 8, sp: 3, ep: 10, tip: '足墒播种，防烂种'),
        CropStage(name: '出苗', s: 8, e: 15, sp: 10, ep: 18, tip: '查苗补苗，防蚜虫'),
        CropStage(name: '幼苗', s: 15, e: 40, sp: 18, ep: 28, tip: '中耕培土，促根瘤形成'),
        CropStage(name: '分枝', s: 40, e: 60, sp: 28, ep: 40, tip: '控旺防倒，追施磷钾肥'),
        CropStage(name: '开花', s: 60, e: 75, sp: 40, ep: 54, tip: '花荚期保持土壤湿润'),
        CropStage(name: '结荚', s: 75, e: 95, sp: 54, ep: 72, tip: '防豆荚螟，雨后及时排涝'),
        CropStage(name: '鼓粒', s: 95, e: 112, sp: 72, ep: 88, tip: '叶面喷施磷酸二氢钾'),
        CropStage(name: '成熟', s: 112, e: 125, sp: 88, ep: 100, tip: '叶片脱落、籽粒归圆后收获'),
      ],
    ),
    'pakchoi': const CropInfo(
      id: 'pakchoi',
      name: '小白菜',
      variety: '上海青',
      season: '秋冬叶菜',
      sowWindow: '9月 — 11月，多茬播种',
      cycle: 58,
      density: 35000,
      yield: 1800,
      waterNeed: '较高',
      suitability: 86,
      pattern: '一年多熟 · 年 3—4 茬',
      suitable: '适宜',
      reason: '生育期短、复种指数高，本地秋冬温光适宜，注意菜青虫防治。',
      stages: [
        CropStage(name: '播种', s: 0, e: 2, sp: 0, ep: 3, tip: '浅播覆细土，保持畦面湿润'),
        CropStage(name: '发芽', s: 2, e: 5, sp: 3, ep: 10, tip: '早晚小水勤浇，防高温烧芽'),
        CropStage(name: '出苗', s: 5, e: 9, sp: 10, ep: 18, tip: '间苗去弱留壮'),
        CropStage(name: '幼苗', s: 9, e: 24, sp: 18, ep: 36, tip: '追施稀薄氮肥，防菜青虫'),
        CropStage(name: '莲座', s: 24, e: 42, sp: 36, ep: 72, tip: '保持土壤湿润，均衡追肥'),
        CropStage(name: '成熟', s: 42, e: 58, sp: 72, ep: 100, tip: '叶球紧实时分批采收'),
      ],
    ),
    'potato': const CropInfo(
      id: 'potato',
      name: '马铃薯',
      variety: '鄂马铃薯5号',
      season: '冬作 / 春作',
      sowWindow: '11月 — 次年2月',
      cycle: 100,
      density: 4500,
      yield: 2500,
      waterNeed: '中等',
      suitability: 88,
      pattern: '一年两熟（冬作区）',
      suitable: '适宜',
      reason: '生育期短、适应性强，丘陵旱地与稻后茬均可种植，需防晚疫病。',
      stages: [
        CropStage(name: '播种', s: 0, e: 4, sp: 0, ep: 4, tip: '切块拌种，芽眼朝上，覆土 8—10cm'),
        CropStage(name: '发芽', s: 4, e: 10, sp: 4, ep: 10, tip: '保持土壤湿润，防止烂种'),
        CropStage(name: '出苗', s: 10, e: 18, sp: 10, ep: 18, tip: '出苗后及时破膜引苗'),
        CropStage(name: '幼苗', s: 18, e: 32, sp: 18, ep: 28, tip: '中耕培土，追施提苗肥'),
        CropStage(name: '分枝', s: 32, e: 45, sp: 28, ep: 38, tip: '现蕾前培土，控制旺长'),
        CropStage(name: '现蕾', s: 45, e: 55, sp: 38, ep: 48, tip: '蕾期需水增加，重点防晚疫病'),
        CropStage(name: '开花', s: 55, e: 65, sp: 48, ep: 58, tip: '花期遇雨抢晴喷药，避免田间积水'),
        CropStage(name: '结薯', s: 65, e: 90, sp: 58, ep: 88, tip: '薯块膨大期保持均匀供水，防裂薯'),
        CropStage(name: '成熟', s: 90, e: 100, sp: 88, ep: 100, tip: '茎叶枯黄后及时收获，避免绿薯'),
      ],
    ),
    'peanut': const CropInfo(
      id: 'peanut',
      name: '花生',
      variety: '豫花22号',
      season: '春播',
      sowWindow: '4月 — 5月',
      cycle: 125,
      density: 9000,
      yield: 300,
      waterNeed: '中等',
      suitability: 82,
      pattern: '一年两熟 / 两年三熟',
      suitable: '适宜',
      reason: '适宜沙壤土，固氮养地，花针期怕旱、结荚期怕涝。',
      stages: [
        CropStage(name: '播种', s: 0, e: 4, sp: 0, ep: 4, tip: '足墒播种，播深 3—5cm'),
        CropStage(name: '发芽', s: 4, e: 10, sp: 4, ep: 10, tip: '地温稳定通过 15℃ 再播'),
        CropStage(name: '出苗', s: 10, e: 18, sp: 10, ep: 18, tip: '查苗补种，防地下害虫'),
        CropStage(name: '幼苗', s: 18, e: 32, sp: 18, ep: 28, tip: '清棵蹲苗，促根下扎'),
        CropStage(name: '开花', s: 32, e: 50, sp: 28, ep: 42, tip: '花针期保持土壤湿润，忌大水漫灌'),
        CropStage(name: '下针', s: 50, e: 65, sp: 42, ep: 54, tip: '结荚层保持疏松湿润，利于果针入土'),
        CropStage(name: '结荚', s: 65, e: 95, sp: 54, ep: 76, tip: '结荚期需水高峰，注意排涝'),
        CropStage(name: '饱果', s: 95, e: 115, sp: 76, ep: 92, tip: '叶面喷施磷酸二氢钾防早衰'),
        CropStage(name: '成熟', s: 115, e: 125, sp: 92, ep: 100, tip: '饱果率 70% 以上及时收获'),
      ],
    ),
    'cotton': const CropInfo(
      id: 'cotton',
      name: '棉花',
      variety: '鄂杂棉10号',
      season: '春播一熟',
      sowWindow: '4月中下旬',
      cycle: 200,
      density: 1200,
      yield: 250,
      waterNeed: '较高',
      suitability: 80,
      pattern: '一年一熟',
      suitable: '适宜',
      reason: '需光热充足，蕾铃期怕连阴雨，适合长江流域与西北灌溉区。',
      stages: [
        CropStage(name: '播种', s: 0, e: 5, sp: 0, ep: 5, tip: '营养钵育苗，播前晒种'),
        CropStage(name: '发芽', s: 5, e: 12, sp: 5, ep: 10, tip: '苗床温度控制在 25—30℃'),
        CropStage(name: '出苗', s: 12, e: 22, sp: 10, ep: 18, tip: '齐苗后通风炼苗，防立枯病'),
        CropStage(name: '幼苗', s: 22, e: 45, sp: 18, ep: 32, tip: '移栽后查苗补缺，追施提苗肥'),
        CropStage(name: '现蕾', s: 45, e: 70, sp: 32, ep: 46, tip: '蕾期控旺，注意盲蝽象防治'),
        CropStage(name: '开花', s: 70, e: 100, sp: 46, ep: 62, tip: '花铃期需水需肥高峰，重施花铃肥'),
        CropStage(name: '结铃', s: 100, e: 150, sp: 62, ep: 86, tip: '伏桃期防烂铃，及时整枝打顶'),
        CropStage(name: '吐絮', s: 150, e: 200, sp: 86, ep: 100, tip: '吐絮后抢晴采收，防雨淋霉变'),
      ],
    ),
    'sorghum': const CropInfo(
      id: 'sorghum',
      name: '高粱',
      variety: '晋杂22号',
      season: '春播',
      sowWindow: '4月 — 5月',
      cycle: 120,
      density: 8000,
      yield: 450,
      waterNeed: '较低',
      suitability: 74,
      pattern: '一年一熟',
      suitable: '适宜',
      reason: '耐旱耐涝耐盐碱，适合岗地与旱作区，注意防蚜虫与倒伏。',
      stages: [
        CropStage(name: '播种', s: 0, e: 4, sp: 0, ep: 4, tip: '地温稳定 12℃ 以上播种，播深 3—4cm'),
        CropStage(name: '发芽', s: 4, e: 10, sp: 4, ep: 10, tip: '足墒播种，确保一播全苗'),
        CropStage(name: '出苗', s: 10, e: 18, sp: 10, ep: 18, tip: '出苗后及时查补，防地下害虫'),
        CropStage(name: '幼苗', s: 18, e: 35, sp: 18, ep: 30, tip: '蹲苗控旺，中耕除草'),
        CropStage(name: '拔节', s: 35, e: 60, sp: 30, ep: 44, tip: '拔节期追施穗肥，适时灌溉'),
        CropStage(name: '抽穗', s: 60, e: 75, sp: 44, ep: 56, tip: '抽穗期需水临界期，防旱'),
        CropStage(name: '开花', s: 75, e: 85, sp: 56, ep: 66, tip: '花期防蚜虫，避免扬花期喷药'),
        CropStage(name: '灌浆', s: 85, e: 105, sp: 66, ep: 86, tip: '灌浆期保绿叶，防早衰'),
        CropStage(name: '成熟', s: 105, e: 120, sp: 86, ep: 100, tip: '籽粒变硬后及时收获，防鸟害'),
      ],
    ),
    'millet': const CropInfo(
      id: 'millet',
      name: '谷子',
      variety: '豫谷18号',
      season: '春播 / 夏播',
      sowWindow: '5月 — 6月',
      cycle: 100,
      density: 30000,
      yield: 350,
      waterNeed: '较低',
      suitability: 72,
      pattern: '一年一熟',
      suitable: '适宜',
      reason: '耐旱耐瘠，适合旱作梯田与丘陵岗地，谷子怕涝需起垄种植。',
      stages: [
        CropStage(name: '播种', s: 0, e: 4, sp: 0, ep: 4, tip: '浅播 2—3cm，播后镇压保墒'),
        CropStage(name: '发芽', s: 4, e: 9, sp: 4, ep: 9, tip: '保持表墒，防播后干旱'),
        CropStage(name: '出苗', s: 9, e: 16, sp: 9, ep: 16, tip: '出苗后及时间苗'),
        CropStage(name: '幼苗', s: 16, e: 32, sp: 16, ep: 28, tip: '中耕除草，防谷子钻心虫'),
        CropStage(name: '拔节', s: 32, e: 55, sp: 28, ep: 42, tip: '拔节期追肥，注意防倒伏'),
        CropStage(name: '抽穗', s: 55, e: 70, sp: 42, ep: 54, tip: '抽穗期遇旱及时补灌'),
        CropStage(name: '开花', s: 70, e: 80, sp: 54, ep: 64, tip: '开花期防鸟害与虫害'),
        CropStage(name: '灌浆', s: 80, e: 92, sp: 64, ep: 84, tip: '灌浆期保叶防早衰'),
        CropStage(name: '成熟', s: 92, e: 100, sp: 84, ep: 100, tip: '穗部变黄、籽粒变硬后收获'),
      ],
    ),
    'sugarcane': const CropInfo(
      id: 'sugarcane',
      name: '甘蔗',
      variety: '桂糖42号',
      season: '春植蔗',
      sowWindow: '2月 — 3月',
      cycle: 330,
      density: 5000,
      yield: 6000,
      waterNeed: '较高',
      suitability: 78,
      pattern: '一年一熟（宿根多年）',
      suitable: '适宜',
      reason: '热量需求高，华南主栽，伸长期需水肥充足，注意防台风倒伏。',
      stages: [
        CropStage(name: '下种', s: 0, e: 10, sp: 0, ep: 4, tip: '双芽苗下种，覆土 5cm，施足基肥'),
        CropStage(name: '发芽', s: 10, e: 25, sp: 4, ep: 10, tip: '保持土壤湿润，提高萌芽率'),
        CropStage(name: '出苗', s: 25, e: 45, sp: 10, ep: 18, tip: '查苗补苗，保证基本苗数'),
        CropStage(name: '分蘖', s: 45, e: 90, sp: 18, ep: 32, tip: '分蘖期追施氮肥，培土促根'),
        CropStage(name: '拔节', s: 90, e: 180, sp: 32, ep: 56, tip: '拔节期重施攻茎肥'),
        CropStage(name: '伸长', s: 180, e: 280, sp: 56, ep: 88, tip: '伸长期需水高峰，保持土壤湿润'),
        CropStage(name: '成熟', s: 280, e: 330, sp: 88, ep: 100, tip: '糖分积累后适期砍收'),
      ],
    ),
    'highland_barley': const CropInfo(
      id: 'highland_barley',
      name: '青稞',
      variety: '藏青2000',
      season: '春播',
      sowWindow: '3月 — 4月',
      cycle: 130,
      density: 18000,
      yield: 300,
      waterNeed: '较低',
      suitability: 70,
      pattern: '一年一熟',
      suitable: '适宜',
      reason: '耐寒耐瘠薄，高原主粮，抽穗后防倒伏与条锈病。',
      stages: [
        CropStage(name: '播种', s: 0, e: 4, sp: 0, ep: 4, tip: '顶凌播种，播深 4—5cm'),
        CropStage(name: '发芽', s: 4, e: 10, sp: 4, ep: 10, tip: '趁墒播种，确保出苗'),
        CropStage(name: '出苗', s: 10, e: 20, sp: 10, ep: 18, tip: '出苗后防霜冻'),
        CropStage(name: '分蘖', s: 20, e: 55, sp: 18, ep: 36, tip: '分蘖期追肥，防杂草'),
        CropStage(name: '拔节', s: 55, e: 80, sp: 36, ep: 50, tip: '拔节期灌溉，防倒伏'),
        CropStage(name: '抽穗', s: 80, e: 95, sp: 50, ep: 62, tip: '抽穗期重点防条锈病'),
        CropStage(name: '开花', s: 95, e: 105, sp: 62, ep: 70, tip: '扬花期避免喷药影响授粉'),
        CropStage(name: '灌浆', s: 105, e: 122, sp: 70, ep: 88, tip: '灌浆期防早衰与蚜虫'),
        CropStage(name: '成熟', s: 122, e: 130, sp: 88, ep: 100, tip: '蜡熟末期及时收获'),
      ],
    ),
  };

  static CropInfo? cropOf(String? id) => id == null ? null : crops[id];

  static SoilInfo soilOf(String key) => soils[key] ?? soils['loam']!;

  static IrrigationInfo irrigationOf(String key) =>
      irrigations[key] ?? irrigations['none']!;

  /// 初始演示状态：仅 1 个示例田块，其余田块由用户在本机自建
  static CloudState seedState() {
    final now = DateTime.now();
    DateTime ago(int days) => now.subtract(Duration(days: days));
    DateTime hoursAgo(int hours) => now.subtract(Duration(hours: hours));

    return CloudState(
      plots: [
        CloudPlot(
          id: 'p1',
          name: '示范田块1',
          cropId: 'rapeseed',
          area: 7.6,
          plantedAt: ago(45),
          polygon: [
            [30.4078000, 112.1365000],
            [30.4078000, 112.1374100],
            [30.4083300, 112.1374100],
            [30.4083300, 112.1365000],
          ],
          soil: 'loam',
          irrigation: 'drip',
          fertilizer: '复合肥（15-15-15）',
          lastWaterAt: ago(8),
          lastFertAt: ago(18),
          lastCalibratedAt: ago(2),
          lastPestAt: null,
          lastSensedAt: hoursAgo(2),
          buildSource: 'GPS 边界',
          logs: [
            PlotLog(t: ago(45), type: 'plant', title: '完成云种植建档', desc: '中双11号，7.6 亩，GPS 边界已按 1:1 建模'),
            PlotLog(t: ago(18), type: 'fert', title: '追施提苗肥', desc: '尿素 5kg/亩，人工撒施'),
            PlotLog(t: ago(8), type: 'water', title: '滴灌 15m³/亩', desc: 'AI 提醒后执行，墒情回升至 68%'),
            PlotLog(t: ago(2), type: 'sync', title: '实体长势校准', desc: '拍照比对，云田进度与实体偏差 -2%'),
          ],
        ),
      ],
      settings: CloudSettings(),
    );
  }
}

/// 作物图标（替代原型 SVG）
IconData cropGlyph(String? cropId) {
  switch (cropId) {
    case 'rapeseed':
      return Icons.local_florist;
    case 'rice':
    case 'wheat':
    case 'highland_barley':
      return Icons.grass;
    case 'corn':
    case 'sorghum':
    case 'millet':
      return Icons.energy_savings_leaf;
    case 'soybean':
    case 'peanut':
      return Icons.spa;
    case 'pakchoi':
      return Icons.eco;
    case 'potato':
      return Icons.grain;
    case 'cotton':
      return Icons.cloud_outlined;
    case 'sugarcane':
      return Icons.park;
    default:
      return Icons.add;
  }
}

Color cropColor(String? cropId) {
  switch (cropId) {
    case 'rapeseed':
      return const Color(0xFFD99B00);
    case 'rice':
      return const Color(0xFF4A8B3B);
    case 'wheat':
      return const Color(0xFFB58A32);
    case 'corn':
      return const Color(0xFFC9822A);
    case 'soybean':
      return const Color(0xFF6A9A3F);
    case 'pakchoi':
      return const Color(0xFF3D8B46);
    case 'potato':
      return const Color(0xFF9A7B4F);
    case 'peanut':
      return const Color(0xFFB08A3E);
    case 'cotton':
      return const Color(0xFF8FA6B8);
    case 'sorghum':
      return const Color(0xFFA8563C);
    case 'millet':
      return const Color(0xFFC2A33B);
    case 'sugarcane':
      return const Color(0xFF5D8F3F);
    case 'highland_barley':
      return const Color(0xFFB79A4B);
    default:
      return const Color(0xFF999999);
  }
}
